# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Fotoğraftaki kişilerin gövde, yüz ve el noktalarını bulan bağımsız komut satırı aracı.

Blender'ın python.exe'siyle ayrı bir süreç olarak çalışır; böylece MediaPipe çökerse
Blender etkilenmez. bpy'yi hiç içe aktarmaz.

Tek geçişli çoklu poz, üst üste binen kişilerde zayıf kaldığı için iş dörde bölünür:
  1. Örtüşen pencerelerde yüz ve poz aranır, bulgular kafa tohumlarında toplanır.
  2. Her tohumun çevresi, öteki kafalar boyanarak birkaç ölçekte ve aynalı olarak
     yeniden taranır; uyuşan sonuçların ortalaması kişinin gövdesi olur.
  3. Doğrulanmayan ve aynı kişiye düşen adaylar elenir, kalanların yüzü çözülür.
  4. Eller aranır ve kollarla birlikte sahiplerine dağıtılır; yan yana duranların
     kolları böylece birbirine karışmaz.
"""

import argparse
import ctypes
import json
import os
import sys
import types
from ctypes import wintypes

import numpy as np

CALISMA_BOYU = 2000        # bundan uzun fotoğraflar tam sayı katıyla küçültülür
EN_KUCUK_KAFA = 0.04       # görüntü boyuna oranla
KAFA_YUZ = 1.3             # kafa yüksekliği / yüz ağının boyu
YUZ_GOZ_AGIZ = 2.5         # yüz ağının boyu / poz noktalarındaki göz-ağız uzaklığı
BOYA_YARICAPI = 0.9        # öteki kafalar boyanırken, yüz boyuna oranla
YUZ_FOV = np.radians(63)   # yüz modelinin varsaydığı dikey görüş açısı

# Kol başına MediaPipe taraf adı, omuz ve dirsekten parmaklara poz noktaları.
KOLLAR = {"elL": ("Left", 11, [13, 15, 17, 19, 21]),
          "elR": ("Right", 12, [14, 16, 18, 20, 22])}
# Kişi başına poz kesitleri: yüz boyuna göre kenar, kenara göre aşağı kayma.
KESITLER = [(3, 0.2), (3.5, 0.35), (5, 0.2), (5, 0.35), (6, 0.2), (7.5, 0.35), (9, 0.2)]
# Boydan fotoğraflarda ayrıca bakılır: dar kesitler ayakta duran kişinin bacaklarını dışarıda bırakır.
BOY_KESITLERI = [(10, 0.35), (12, 0.35)]
BACAK, DIZ = slice(23, 33), [25, 26]       # poz noktalarında kalçadan ayak ucuna; dizler
# Aynalı kesitte sol ve sağ noktalar yer değiştirir.
AYNA = [0, 4, 5, 6, 1, 2, 3, 8, 7, 10, 9] + [i + (1 if i % 2 else -1) for i in range(11, 33)]


def ilerle(oran):
    print(f"ILERLEME {oran:.2f}", flush=True)


# --------------------------------------------------------------------------- görüntü

def kucult(foto):
    """Görüntüyü çalışma boyuna indirir; (görüntü, küçültme katı) döndürür."""
    kat = -(-max(foto.shape[:2]) // CALISMA_BOYU)
    if kat == 1:
        return foto, 1
    boy, en = (n // kat for n in foto.shape[:2])
    blok = foto[:boy * kat, :en * kat].reshape(boy, kat, en, kat, 3)
    return blok.mean((1, 3)).round().astype(np.uint8), kat


def kes(foto, merkez, kenar):
    """Merkez çevresinden kare kesit alır, taşan yerler siyah kalır; (kesit, sol üst köşe)."""
    kenar = max(32, int(round(kenar)))
    x, y = (int(round(m - kenar / 2)) for m in merkez)
    boy, en = foto.shape[:2]
    kesit = np.zeros((kenar, kenar, 3), np.uint8)
    x0, x1, y0, y1 = max(0, x), min(en, x + kenar), max(0, y), min(boy, y + kenar)
    if x0 < x1 and y0 < y1:
        kesit[y0 - y:y1 - y, x0 - x:x1 - x] = foto[y0:y1, x0:x1]
    return kesit, np.array([x, y], float)


def pencereler(foto, oranlar):
    """Görüntüyü yarı yarıya örtüşen kare pencerelerle tarar."""
    boy, en = foto.shape[:2]
    for oran in oranlar:
        kenar = max(boy, en) * oran

        def merkezler(uzunluk):
            if kenar >= uzunluk:
                return [uzunluk / 2]
            adet = int(np.ceil((uzunluk - 0.7 * kenar) / (0.5 * kenar))) + 1
            return np.linspace(0.35 * kenar, uzunluk - 0.35 * kenar, adet)

        for y in merkezler(boy):
            for x in merkezler(en):
                yield kes(foto, (x, y), kenar)


def kafalari_boya(foto, haric, kafalar):
    """Bir kişiye bakarken öteki kafaları düz renge boyar; model hedefe kilitlenir."""
    boyali = foto.copy()
    for kafa in kafalar:
        if kafa is haric:
            continue
        r = BOYA_YARICAPI * kafa["boy"]
        x0, y0 = np.maximum(0, kafa["merkez"] - r).astype(int)
        x1, y1 = np.maximum(0, kafa["merkez"] + r).astype(int) + 1
        parca = boyali[y0:y1, x0:x1]
        if not parca.size:
            continue
        yy, xx = np.mgrid[y0:y0 + parca.shape[0], x0:x0 + parca.shape[1]]

        def icinde(k, yaricap):
            return np.hypot(xx - k["merkez"][0], yy - k["merkez"][1]) < yaricap * k["boy"]

        parca[icinde(kafa, BOYA_YARICAPI) & ~icinde(haric, 0.7)] = (110, 100, 95)
    return boyali


# --------------------------------------------------------------------------- modeller

class Modeller:
    """MediaPipe görevlerini yükler; sonuçları görüntü pikseline çevrilmiş dizilerle verir."""

    def __init__(self, klasor, video=False):
        """video: her karede bir kişi izlenir; az yüz aranır, eller ve kalabalık pozu yüklenmez."""
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.mp = mp

        def yukle(gorev, dosya, **ayar):
            yol = os.path.join(klasor, dosya)
            if not os.path.isfile(yol):
                raise FileNotFoundError(f"model dosyası yok: {yol}")
            # Yol yerine içerik verilir: MediaPipe, Türkçe harfli klasörlerdeki dosyayı açamıyor.
            with open(yol, "rb") as f:
                temel = BaseOptions(model_asset_buffer=f.read(), cpu_num_threads=4)
            secenek = getattr(vision, gorev + "Options")(base_options=temel, **ayar)
            return getattr(vision, gorev).create_from_options(secenek)

        self._yuz = yukle("FaceLandmarker", "face_landmarker.task", num_faces=3 if video else 12,
                          min_face_detection_confidence=0.3, min_face_presence_confidence=0.8,
                          output_face_blendshapes=True,
                          output_facial_transformation_matrixes=True)
        self._poz = {adet: yukle("PoseLandmarker", "pose_landmarker_heavy.task", num_poses=adet,
                                 min_pose_detection_confidence=0.1,
                                 min_pose_presence_confidence=0.5) for adet in ((2,) if video else (2, 4))}
        if video:
            return
        self._el = yukle("HandLandmarker", "hand_landmarker.task", num_hands=4,
                         min_hand_detection_confidence=0.2, min_hand_presence_confidence=0.5)

    def _goruntu(self, kesit):
        return self.mp.Image(image_format=self.mp.ImageFormat.SRGB,
                             data=np.ascontiguousarray(kesit))

    def poz(self, kesit, kose, adet, ayna=False):
        """En çok adet (2 ya da 4) kişi için [(33x3 x, y, görünürlük), (33x3 metre)]."""
        kenar = kesit.shape[0]
        sonuc = self._poz[adet].detect(self._goruntu(kesit[:, ::-1] if ayna else kesit))
        cikti = []
        for noktalar, dunya in zip(sonuc.pose_landmarks, sonuc.pose_world_landmarks):
            g2 = np.array([(p.x, p.y, p.visibility) for p in noktalar])
            g3 = np.array([(p.x, p.y, p.z) for p in dunya])
            if ayna:
                g2, g3 = g2[AYNA], g3[AYNA]
                g2[:, 0] = 1 - g2[:, 0]
                g3[:, 0] *= -1
            g2[:, :2] = g2[:, :2] * kenar + kose
            cikti.append((g2, g3))
        return cikti

    def yuz(self, kesit, kose):
        """Kesitteki yüzler: nokta (478x3 piksel), matris (4x4), ifade ve kesit kenarı."""
        kenar = kesit.shape[0]
        sonuc = self._yuz.detect(self._goruntu(kesit))
        cikti = []
        for noktalar, matris, ifade in zip(sonuc.face_landmarks,
                                           sonuc.facial_transformation_matrixes,
                                           sonuc.face_blendshapes):
            n = np.array([(p.x, p.y, p.z) for p in noktalar]) * kenar
            n[:, :2] += kose
            alt, ust = n[:, :2].min(0), n[:, :2].max(0)
            cikti.append({"nokta": n, "matris": np.array(matris),
                          "kose": kose, "kenar": kenar,
                          "ifade": {i.category_name: i.score for i in ifade},
                          "merkez": (alt + ust) / 2, "boy": (ust - alt).max()})
        return cikti

    def el(self, kesit, kose):
        """Kesitteki eller: n2 (21x2 piksel), n3 (21x3 metre), kişiye göre taraf ve güveni."""
        sonuc = self._el.detect(self._goruntu(kesit))
        cikti = []
        for n2, n3, taraf in zip(sonuc.hand_landmarks, sonuc.hand_world_landmarks,
                                 sonuc.handedness):
            cikti.append({"n2": np.array([(p.x, p.y) for p in n2]) * kesit.shape[0] + kose,
                          "n3": np.array([(p.x, p.y, p.z) for p in n3]),
                          "taraf": taraf[0].category_name, "guven": taraf[0].score})
        return cikti


# --------------------------------------------------------------------------- kişiler

def kafa_olcusu(g2):
    """Poz noktalarından kafanın merkezi ve yüz boyu."""
    goz, agiz = g2[[2, 5], :2].mean(0), g2[[9, 10], :2].mean(0)
    return g2[:11, :2].mean(0), YUZ_GOZ_AGIZ * uzaklik(goz, agiz)


def uzaklik(a, b):
    return float(np.hypot(*(np.asarray(a)[:2] - np.asarray(b)[:2])))


def ayni_kafa(kafa, merkez, boy):
    buyuk, kucuk = max(kafa["boy"], boy), min(kafa["boy"], boy)
    return uzaklik(kafa["merkez"], merkez) < 0.5 * buyuk and buyuk < 2 * kucuk


def tohum_bul(m, foto):
    """Pencerelerdeki yüz ve poz bulgularını oylayıp kafa adaylarına indirger."""
    bulgular = []
    for kesit, kose in pencereler(foto, (1, 0.7, 0.5, 0.35)):
        bulgular += [("yuz", y["merkez"], y["boy"]) for y in m.yuz(kesit, kose)]
    for kesit, kose in pencereler(foto, (1, 0.7, 0.5)):
        bulgular += [("poz", *kafa_olcusu(g2)) for g2, _ in m.poz(kesit, kose, 4)]

    kumeler = []
    for tur, merkez, boy in bulgular:
        for k in kumeler:
            if ayni_kafa(k, merkez, boy):
                break
        else:
            k = {"yuz": [], "poz": []}
            kumeler.append(k)
        k[tur].append((*merkez, boy))
        # Yüz ağı kafayı poz noktalarından daha kesin ölçer; varsa yalnız o kullanılır.
        orta = np.median(k["yuz"] or k["poz"], axis=0)
        k["merkez"], k["boy"] = orta[:2], orta[2]

    esik = EN_KUCUK_KAFA * foto.shape[0] / KAFA_YUZ
    kumeler = [k for k in kumeler
               if k["boy"] >= esik and (len(k["yuz"]) >= 2 or len(k["poz"]) >= 4)]
    # Yüzü görünmeyen aday, daha çok oy almış bir kafanın üstündeyse onun hayaletidir.
    return [k for k in kumeler if k["yuz"] or not any(
        o is not k and len(o["yuz"]) + len(o["poz"]) >= len(k["poz"])
        and uzaklik(o["merkez"], k["merkez"]) < max(o["boy"], k["boy"]) for o in kumeler)]


def poz_coz(m, foto, kafa, kafalar):
    """Tek kişinin pozunu birçok kesitte çözer, uyuşan gövdelerin ortalamasını alır.

    Kafa sözlüğüne bulunma (kafanın doğrulandığı kesit oranı), destek (gövdelerin uyuşma
    oranı), g2, g3 ve kol seçimi için bütün çözümler (c2, c3) yazılır.
    """
    boyali = kafalari_boya(foto, kafa, kafalar)
    boy = kafa["boy"]

    def coz(kesitler):
        cozumler = []
        for olcek, kayma in kesitler:
            kesit, kose = kes(boyali, kafa["merkez"] + (0, kayma * olcek * boy), olcek * boy)
            for ayna in (False, True):
                uyan = [p for p in m.poz(kesit, kose, 2, ayna)
                        if ayni_kafa(kafa, *kafa_olcusu(p[0]))]
                if uyan:
                    cozumler.append(min(uyan, key=lambda p: uzaklik(
                        kafa_olcusu(p[0])[0], kafa["merkez"])))
        return cozumler

    cozumler = coz(KESITLER)
    kafa["bulunma"] = len(cozumler) / (2 * len(KESITLER))
    if not cozumler:
        return
    c2, c3 = (np.array(c) for c in zip(*cozumler))
    omuz = c2[:, [11, 12], :2]
    fark = np.linalg.norm(omuz[:, None] - omuz[None], axis=3).mean(2) / boy
    uyum = fark < 0.35
    esas = (uyum.sum(1) - fark.mean(1)).argmax()
    yakin = fark[esas] < 0.2
    kafa.update(destek=uyum[esas].sum() / (2 * len(KESITLER)), c2=c2, c3=c3,
                g2=c2[yakin].mean(0), g3=c3[yakin].mean(0))
    if foto.shape[0] < kafa["merkez"][1] + 5 * boy:
        return
    # Fotoğraf uyluktan aşağı iniyor: dizleri gören geniş kesit varsa bacaklar ondan alınır.
    # Ayaklar kalçanın belirgin altında değilse görülen, öndeki başka birinin kolu ya da bacağıdır.

    def boydan(g2):
        return (g2[DIZ, 2].min() > 0.6 and (g2[[27, 28], 1] - g2[[23, 24], 1]).min() > 1.5 * boy
                and max(uzaklik(g2[i], kafa["g2"][i]) for i in (11, 12)) < 0.35 * boy)

    genis = [c for c in coz(BOY_KESITLERI) if boydan(c[0])]
    if len(genis) > 1:
        g2, g3 = (np.array(c) for c in zip(*genis))
        kafa["g2"][BACAK], kafa["g3"][BACAK] = g2[:, BACAK].mean(0), g3[:, BACAK].mean(0)
        kafa.update(c2=np.concatenate([c2, g2]), c3=np.concatenate([c3, g3]))


def kisileri_coz(m, foto, en_cok, adim):
    """Kişileri bulur, pozlarını çözer; tutarsız ve yinelenen adayları eler."""
    kafalar = tohum_bul(m, foto)
    adim()

    def onem(k):
        return k["boy"] * min(1, (len(k["yuz"]) + len(k["poz"])) / 4)

    # Öndeki büyük kişiler öncelikli; elenecekler için birkaç yedek aday bırakılır.
    kafalar.sort(key=onem, reverse=True)
    adaylar = kafalar[:en_cok + 2]
    while True:
        for k in adaylar:
            if "bulunma" not in k:
                poz_coz(m, foto, k, kafalar)
        kotu = [k for k in adaylar if k["bulunma"] < 0.4]
        if not kotu:
            break
        # Sahte kafa boyanınca komşunun kolu kapanmış olabilir; komşular yeniden çözülür.
        adaylar, kafalar = ([k for k in liste if not any(k is z for z in kotu)]
                            for liste in (adaylar, kafalar))
        for k in adaylar:
            if any(uzaklik(k["merkez"], z["merkez"]) < 4 * k["boy"] for z in kotu):
                del k["bulunma"]

    kisiler = []
    for k in adaylar:
        if k["destek"] < 0.25:      # kafası var ama gövdesi kalabalığın arkasında
            continue
        omuz = k["g2"][[11, 12], :2].mean(0)
        if not any(uzaklik(k["merkez"], o["merkez"]) < 1.2 * o["boy"]
                   and uzaklik(omuz, o["g2"][[11, 12], :2].mean(0)) < 0.35 * o["boy"]
                   for o in kisiler):
            kisiler.append(k)
    return kisiler[:en_cok], kafalar


# --------------------------------------------------------------------------- yüz ve eller

def yuz_coz(m, foto, kisi, kafalar):
    """Kişinin yüz ağını, öteki kafalar boyanmış yakın kesitte arar."""
    boyali = kafalari_boya(foto, kisi, kafalar)
    for olcek in (2, 1.5, 3):
        uyan = [y for y in m.yuz(*kes(boyali, kisi["merkez"], olcek * kisi["boy"]))
                if ayni_kafa(kisi, y["merkez"], y["boy"])]
        if uyan:
            return min(uyan, key=lambda y: uzaklik(y["merkez"], kisi["merkez"]))
    return None


def tam_kare_matris(yuz, foto):
    """Kesitin kamerasına göre verilen yüz matrisini tüm fotoğrafın kamerasına taşır."""
    boy, en = foto.shape[:2]
    odak = 0.5 / np.tan(YUZ_FOV / 2)      # kenar uzunluğu cinsinden
    matris = yuz["matris"].copy()
    x, y, z = matris[:3, 3]
    izdusum = yuz["kose"] + yuz["kenar"] * (0.5 + odak * np.array([x, -y]) / -z)
    z *= boy / yuz["kenar"]
    sapma = (izdusum - (en / 2, boy / 2)) / (odak * boy)
    matris[:3, 3] = -z * sapma[0], z * sapma[1], z
    return matris


def benek_rengi(foto, nokta, yaricap):
    """Noktanın çevresindeki ortanca renk; nokta kare dışındaysa en yakın kenardan alınır."""
    boy, en = foto.shape[:2]
    x, y = np.clip(nokta[:2], 0, (en - 1, boy - 1)).astype(int)
    r = max(1, int(yaricap))
    return np.median(foto[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1], axis=(0, 1))


class Kol:
    """Bir kişinin tek kolu: kesitlerden gelen aday çözümler ve aralarındaki uzlaşma."""

    def __init__(self, foto, kisi, ad):
        self.kisi, self.ad, self.el = kisi, ad, None
        self.taraf, self.omuz, self.noktalar = KOLLAR[ad]
        self.adaylar = kisi["c2"][:, self.noktalar[:2]]        # dirsek ve bilek
        gorunurluk = self.adaylar[:, :, 2].mean(1)
        self.agirlik = ((0.4 + 0.6 * gorunurluk) * (0.3 + 0.7 * self.renk_uyumu(foto))
                        / len(self.adaylar))
        fark = self.adaylar[:, None, :, :2] - self.adaylar[None, :, :, :2]
        self.fark = np.linalg.norm(fark, axis=3).max(2) / kisi["boy"]
        self.puan = (self.fark < 0.35) @ self.agirlik + 0.05 * gorunurluk

    def renk_uyumu(self, foto):
        """Dirsek ile üst kolun renk benzerliği (0..1); başkasının koluna sapan aday düşük kalır."""
        uyum = []
        for omuz, dirsek in zip(self.kisi["c2"][:, self.omuz, :2], self.adaylar[:, 0, :2]):
            yol = [benek_rengi(foto, omuz + t * (dirsek - omuz), 0.1 * self.kisi["boy"])
                   for t in (0.15, 0.3, 0.45, 0.6, 1)]
            uyum.append(np.exp(-np.linalg.norm(np.median(yol[:4], axis=0) - yol[4]) / 80))
        return np.array(uyum)

    def ele_uyan(self, el):
        """Bileği bu ele değen ve ön kolu elin yönüyle çelişmeyen adaylar."""
        dirsek, bilek = self.adaylar[:, 0, :2], self.adaylar[:, 1, :2]
        on_kol, avuc = bilek - dirsek, el["n2"][9] - el["n2"][0]
        acik = np.linalg.norm(on_kol, axis=1) * np.linalg.norm(avuc)
        yakin = np.linalg.norm(bilek - el["n2"][0], axis=1) < 0.5 * self.kisi["boy"]
        return yakin & (on_kol @ avuc > -0.2 * acik)

    def yerlestir(self, izinli):
        """İzinli adayların en güçlüsünü, yakınlarıyla ortalayıp kişinin pozuna işler."""
        gizli = not izinli.any()        # her aday başkasının eline gidiyor: kol görünmüyor
        if gizli:
            izinli = ~izinli
        esas = np.where(izinli, self.puan, -1).argmax()
        yakin, uyan = (izinli & (self.fark[esas] < esik) for esik in (0.15, 0.35))
        c2, c3 = self.kisi["c2"][yakin].mean(0), self.kisi["c3"][yakin].mean(0)
        g2, g3 = self.kisi["g2"], self.kisi["g3"]
        g2[self.noktalar] = c2[self.noktalar]
        # Kesitlerin azı bu kolda birleşiyorsa kol tahmindir; modelin kendi güveni yanıltır.
        g2[self.noktalar, 2] = (self.kisi["c2"][uyan][:, self.noktalar, 2].mean(0)
                                * min(1, 2 * uyan.sum() / izinli.sum()))
        g3[self.noktalar] = g3[self.omuz] + c3[self.noktalar] - c3[self.omuz]
        if gizli:
            self.gizle()

    def gizle(self):
        g2 = self.kisi["g2"]
        g2[self.noktalar, 2] = np.minimum(g2[self.noktalar, 2], 0.1)


def ayni_el(a, b):
    """İki bulgu aynı elin mi? Kenetli ellerin ortası çakışsa da bilekleri ayrıdır."""
    en = max(np.ptp(el["n2"], axis=0).max() for el in (a, b))
    return (uzaklik(a["n2"].mean(0), b["n2"].mean(0)) < 0.4 * en
            and uzaklik(a["n2"][0], b["n2"][0]) < 0.7 * en)


def elleri_bul(m, foto, kollar):
    """Kolların uçlarında el arar, her bulguyu kendi ortasından yeniden çözer.

    Aynı elin farklı çözümleri birlikte kalır; hangisinin geçerli olduğuna eşleme karar verir.
    """
    eller = []
    for kol in kollar:
        boy = kol.kisi["boy"]
        avuc = kol.kisi["g2"][kol.noktalar[2:], :2].mean(0)
        for olcek in (1.4, 1.8, 2.3, 3, 3.8):
            for kaba in m.el(*kes(foto, avuc, olcek * boy)):
                en = np.ptp(kaba["n2"], axis=0).max()
                if not 0.35 * boy < en < 2 * boy or any(
                        kaba["taraf"] == e["taraf"]
                        and np.abs(kaba["n2"] - e["n2"]).mean() < 0.05 * en for e in eller):
                    continue
                ince = [e for e in m.el(*kes(foto, kaba["n2"].mean(0), 2.5 * en))
                        if ayni_el(kaba, e)]
                # Yakın kesitte doğrulanmayan el, ancak ilk bulgu çok güçlüyse kabul edilir.
                if ince or kaba["guven"] > 0.95:
                    eller.append(max(ince, key=lambda e: e["guven"], default=kaba))
    return eller


def ustunde(nokta, kisi):
    """Nokta, kişinin kafasının ya da gövde dörtgeninin üstünde mi?"""
    if uzaklik(nokta, kisi["merkez"]) < 0.8 * kisi["boy"]:
        return True
    kose = kisi["g2"][[11, 12, 24, 23], :2]
    kenar, yol = np.roll(kose, -1, axis=0) - kose, nokta - kose
    yon = kenar[:, 0] * yol[:, 1] - kenar[:, 1] * yol[:, 0]
    return (yon > 0).all() or (yon < 0).all()


def kollari_coz(m, foto, kisiler):
    """Her eli tek bir kola verir; komşusunun eline uzanmış kolları kendi yerine çeker."""
    kollar = [Kol(foto, kisi, ad) for kisi in kisiler for ad in KOLLAR]
    for kol in kollar:
        kol.yerlestir(np.ones(len(kol.adaylar), bool))
    eller = elleri_bul(m, foto, kollar)

    eslesme = []
    for kol in kollar:
        for el in eller:
            taraf = el["guven"] if el["taraf"] == kol.taraf else 1 - el["guven"]
            puan = kol.ele_uyan(el) @ kol.agirlik * (0.3 + 0.7 * taraf)
            if puan > 0.25 * kol.agirlik.sum():
                eslesme.append((puan, kol, el))
    alinan = []
    for puan, kol, el in sorted(eslesme, key=lambda e: -e[0]):
        if kol.el is None and not any(ayni_el(el, a) for a in alinan):
            kol.el = el
            alinan.append(el)

    tutulan = []        # (kişi, noktalar): sahibi belli eller ve bilekler
    for kol in sorted(kollar, key=lambda k: (k.el is None, -k.puan.max())):
        kisi, boy = kol.kisi, kol.kisi["boy"]
        kisi[kol.ad] = kol.el
        if kol.el:
            kol.yerlestir(kol.ele_uyan(kol.el))
            # El modeli bileği pozdan daha kesin bulur; eli görünen kolun bileği de görünür.
            bilek = kisi["g2"][kol.noktalar[1]]
            bilek[:] = *kol.el["n2"][0], max(bilek[2], 0.9)
            tutulan.append((kisi, kol.el["n2"]))
            continue
        izinli = np.ones(len(kol.adaylar), bool)
        for sahip, noktalar in tutulan:
            if sahip is not kisi:
                yol = kol.adaylar[:, None, 1, :2] - noktalar
                izinli &= np.linalg.norm(yol, axis=2).min(1) > 0.35 * boy
        kol.yerlestir(izinli)
        dirsek, bilek = kisi["g2"][kol.noktalar[:2]]
        # Daha büyük görünen kişi öndedir; onun üstüne düşen elsiz kol arkada kalmıştır.
        if any(o["boy"] > 1.05 * boy and (ustunde(dirsek[:2], o) or ustunde(bilek[:2], o))
               for o in kisiler):
            kol.gizle()
        elif bilek[2] > 0.5:
            tutulan.append((kisi, bilek[None, :2]))


# --------------------------------------------------------------------------- çıktı

def yuvarla(dizi, basamak):
    return np.round(np.asarray(dizi, float), basamak).tolist()


def kisi_json(kisi, foto, kat):
    """Kişiyi özgün fotoğrafın pikselleriyle JSON sözlüğüne çevirir."""
    boy, en = foto.shape[:2]
    g2 = kisi["g2"].copy()
    # Kare dışında kalan nokta fotoğrafta görünemez.
    disarida = ((g2[:, :2] < 0) | (g2[:, :2] > (en, boy))).any(1)
    g2[disarida, 2] = np.minimum(g2[disarida, 2], 0.1)
    # Kutu eklemlerin biraz dışına taşar ki omuz kalınlığı, saç ve şapka da içinde kalsın.
    pay, gorunen = 0.25 * kisi["boy"], g2[g2[:, 2] > 0.5, :2]
    kose = np.vstack([gorunen - pay, gorunen + pay,
                      kisi["merkez"] - kisi["boy"] * np.array([0.8, 1.2]),
                      kisi["merkez"] + 0.8 * kisi["boy"],
                      *(kisi[ad]["n2"] for ad in KOLLAR if kisi[ad])])
    kutu = np.clip([kose.min(0), kose.max(0)], 0, (en, boy))
    yuz = kisi["yuz_agi"]
    sonuc = {
        "kutu": yuvarla(kutu.ravel() * kat, 1),
        "guven": round(float(0.5 * kisi["destek"] + 0.5 * g2[11:15, 2].mean()), 3),
        "govde2": yuvarla(g2 * (kat, kat, 1), 3),
        "govde3": yuvarla(kisi["g3"], 4),
        "yuz": yuz and {
            "nokta": yuvarla(yuz["nokta"] * kat, 2),
            "matris": yuvarla(tam_kare_matris(yuz, foto).ravel(), 5),
            "ifade": {ad: round(float(puan), 4) for ad, puan in yuz["ifade"].items()}},
    }
    for ad in KOLLAR:
        el = kisi[ad]
        sonuc[ad] = el and {"n2": yuvarla(el["n2"] * kat, 2), "n3": yuvarla(el["n3"], 5),
                            "guven": round(float(el["guven"]), 3)}
    return sonuc


def algila(m, ozgun, en_cok):
    foto, kat = kucult(ozgun)
    ilerle(0.1)
    kisiler, kafalar = kisileri_coz(m, foto, en_cok, lambda: ilerle(0.35))
    ilerle(0.75)
    for kisi in kisiler:
        kisi["yuz_agi"] = yuz_coz(m, foto, kisi, kafalar)
    ilerle(0.85)
    kollari_coz(m, foto, kisiler)
    ilerle(0.98)
    kisiler.sort(key=lambda k: k["merkez"][0])
    return {"surum": 1, "en": ozgun.shape[1], "boy": ozgun.shape[0],
            "kisiler": [kisi_json(k, foto, kat) for k in kisiler]}


def foto_oku(yol):
    try:
        foto = np.load(yol)
    except (OSError, ValueError, EOFError) as hata:
        raise ValueError(f"girdi .npy olarak okunamadı: {yol}") from hata
    if foto.dtype != np.uint8 or foto.ndim != 3 or foto.shape[2] != 3:
        raise ValueError("girdi uint8 RGB HxWx3 dizisi değil")
    return foto


def paketi_hazirla(paket):
    """MediaPipe'ı içe aktarılabilir kılar.

    cv2 ve matplotlib yalnız çizim yardımcılarında geçer; görevler onları kullanmaz.
    """
    sys.path.insert(0, paket)
    for ad in ("cv2", "matplotlib", "matplotlib.pyplot"):
        sys.modules[ad] = types.ModuleType(ad)
    sys.modules["matplotlib"].pyplot = sys.modules["matplotlib.pyplot"]


def agi_kapat():
    """Bu sürecin internete çıkmasını engeller: MediaPipe, Google'a kullanım istatistiği yollamak ister.

    Yalnız bu sürecin belleğindeki gönderme işlevleri başarısız dönecek biçimde değiştirilir; sistem ayarına dokunulmaz.
    """
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetProcAddress.restype = ctypes.c_void_p
    k.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    k.VirtualProtect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    gonder = [f"{ad}{ek}" for ad in ("HttpSendRequest", "HttpSendRequestEx", "InternetOpenUrl") for ek in "AW"]
    for dll, adlar, kod in (("wininet", gonder, b"\x31\xc0\xc3"),                                      # return 0
                            ("ws2_32", ("connect", "WSAConnect"), b"\xb8\xff\xff\xff\xff\xc3")):      # return -1
        for ad in adlar:
            adres, eski = k.GetProcAddress(ctypes.WinDLL(dll)._handle, ad.encode()), wintypes.DWORD()
            if not adres or not k.VirtualProtect(adres, len(kod), 0x40, ctypes.byref(eski)):
                raise OSError("ağ erişimi kapatılamadı")
            ctypes.memmove(adres, kod, len(kod))
            k.VirtualProtect(adres, len(kod), eski.value, ctypes.byref(eski))


def main():
    # MediaPipe'ın C++ günlükleri stderr'i doldurur; orada yalnız kendi hata satırımız kalsın.
    hata_akisi = os.fdopen(os.dup(2), "w", encoding="utf-8")
    p = argparse.ArgumentParser(description="Fotoğraftaki kişilerin poz, yüz ve el noktalarını bulur.")
    p.add_argument("--girdi", required=True, help="uint8 RGB HxWx3 .npy")
    p.add_argument("--cikti", required=True, help="yazılacak .json")
    p.add_argument("--modeller", required=True, help=".task dosyalarının klasörü")
    p.add_argument("--paket", required=True, help="mediapipe, absl ve flatbuffers klasörü")
    p.add_argument("--en_cok", type=int, default=8, help="en çok kişi sayısı")
    a = p.parse_args()
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
    try:
        foto = foto_oku(a.girdi)
        agi_kapat()
        paketi_hazirla(a.paket)
        sonuc = algila(Modeller(a.modeller), foto, a.en_cok)
        with open(a.cikti, "w", encoding="utf-8") as f:
            json.dump(sonuc, f, ensure_ascii=False)
    except Exception as hata:
        neden = (f"Python paketi eksik: {hata.name}" if isinstance(hata, ModuleNotFoundError)
                 else " ".join(str(hata).split()))
        print(f"Algılama başarısız: {neden}", file=hata_akisi, flush=True)
        sys.exit(1)
    ilerle(1)


if __name__ == "__main__":
    main()
