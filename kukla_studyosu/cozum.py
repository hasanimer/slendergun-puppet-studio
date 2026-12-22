# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Fotoğrafta bulunan kişiye manken iskeletini oturtan çözücü (yalnız numpy, bpy yok).

Dünya eksenleri: X sağ, Y kameradan uzağa, Z yukarı; kamera başlangıçta ve +Y'ye bakar.
Dönüşler "dinlenme duruşundan farktır": dünya_noktası = R @ (dinlenme_noktası - eklem) + eklem_konumu.
"""

import numpy as np

YANLAR = (".L", ".R")
YUKARI = np.array([0., 0., 1.])

# manken ölçütü -> yüz ağındaki nokta / gövde pozundaki nokta
YUZ_NOKTA = {"burun": 1, "burun_koku": 168, "cene": 152, "goz_dis.L": 263, "goz_dis.R": 33, "goz_ic.L": 362,
             "goz_ic.R": 133, "agiz.L": 291, "agiz.R": 61}
POZ_YUZ = {"burun": 0, "goz.L": 2, "goz.R": 5, "agiz.L": 9, "agiz.R": 10}
KULAK = {"kulak.L": 7, "kulak.R": 8}
EKLEM = {"ustkol.L": 11, "ustkol.R": 12, "onkol.L": 13, "onkol.R": 14, "el.L": 15, "el.R": 16, "uyluk.L": 23,
         "uyluk.R": 24, "baldir.L": 25, "baldir.R": 26, "ayak.L": 27, "ayak.R": 28}
UZUV = [(p + y, q + y, r + y) for y in YANLAR for p, q, r in (("ustkol", "onkol", "el"), ("uyluk", "baldir", "ayak"))]
PARMAK = {"basparmak": 1, "isaret": 5, "orta": 9, "yuzuk": 13, "serce": 17}


# ------------------------------------------------------------------ dönüş yardımcıları (toplu çalışır)
def birim(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def don(v):
    """Dönüş vektöründen matris."""
    v = np.asarray(v, float)
    aci = np.linalg.norm(v, axis=-1)[..., None, None]
    x, y, z = np.moveaxis(v, -1, 0)
    o = np.zeros_like(x)
    K = np.stack([np.stack([o, -z, y], -1), np.stack([z, o, -x], -1), np.stack([-y, x, o], -1)], -2)
    kucuk = aci < 1e-6
    a = np.where(kucuk, 1., aci)
    return np.eye(3) + np.where(kucuk, 1., np.sin(a) / a) * K + np.where(kucuk, .5, (1 - np.cos(a)) / a ** 2) * (K @ K)


def don_vektoru(R):
    """Matristen dönüş vektörü."""
    iz = np.clip((np.trace(R, axis1=-2, axis2=-1) - 1) / 2, -1, 1)
    aci = np.arccos(iz)
    v = np.stack([R[..., 2, 1] - R[..., 1, 2], R[..., 0, 2] - R[..., 2, 0], R[..., 1, 0] - R[..., 0, 1]], -1)
    s = np.sin(aci)
    normal = v * np.where(s > 1e-4, aci / np.maximum(2 * s, 1e-9), .5)[..., None]
    if np.all(iz > -.999):
        return normal
    eksen = np.sqrt(np.maximum((np.diagonal(R, axis1=-2, axis2=-1) + 1) / 2, 0))
    k = eksen.argmax(-1)
    isaret = np.sign(np.take_along_axis(R + np.swapaxes(R, -1, -2), k[..., None, None], -1)[..., 0])
    isaret = np.where(isaret == 0, 1, isaret)
    return np.where((iz > -.999)[..., None], normal, birim(eksen * isaret) * aci[..., None])


def kismi(R, pay):
    return don(don_vektoru(R) * pay)


def en_kisa(a, b):
    """a yönünü b yönüne götüren en kısa dönüş."""
    a, b = birim(np.asarray(a, float)), birim(np.asarray(b, float))
    c = np.cross(a, b)
    s, k = np.linalg.norm(c), float(a @ b)
    if s < 1e-8:
        dik = birim(np.cross(a, [1, 0, 0] if abs(a[0]) < .9 else [0, 1, 0]))
        return np.eye(3) if k > 0 else don(dik * np.pi)
    return don(c / s * np.arctan2(s, k))


def cerceve(ana, yan):
    """Ana yöne tam, yan yöne olabildiğince oturan dik eksen takımı (sütunlar: yan, ana, dik)."""
    y = birim(ana)
    x = birim(yan - y * (yan @ y))
    return np.stack([x, y, np.cross(x, y)], 1)


def mp_dunya(v):
    """MediaPipe eksenleri (x sağ, y aşağı, z uzağa) -> dünya."""
    v = np.asarray(v, float)
    return np.stack([v[..., 0], v[..., 2], -v[..., 1]], -1)


# ------------------------------------------------------------------ iskeletin ileri hesabı
class Iskelet:
    """Dinlenme ölçüleri. eklem: {kemik: baş noktası}, olcut: {yüz ölçütü: nokta}."""

    def __init__(self, eklem, olcut):
        self.e = {k: np.asarray(v, float) for k, v in eklem.items()}
        self.olcut = {k: np.asarray(v, float) for k, v in olcut.items()}

    def boy(self, a, b):
        return np.linalg.norm(self.e[b] - self.e[a])

    def hesapla(self, t, Rk, Rg, Rb, kb, yon):
        """Parametrelerden (toplu olabilir) bütün eklem ve yüz noktalarını bulur."""
        e, n = self.e, {}
        cevir = lambda R, a, b: np.einsum("...ij,j->...i", R, e[b] - e[a])
        n["kalca"], R = t, Rk
        konum = t
        for i, onceki in ((1, "kalca"), (2, "omurga1"), (3, "omurga2")):
            konum = konum + cevir(R, onceki, f"omurga{i}")
            R = Rk @ kismi(Rg, i / 3)
            n[f"omurga{i}"] = konum
        n["boyun"] = konum + cevir(R, "omurga3", "boyun")
        Rn = R @ kismi(np.swapaxes(R, -1, -2) @ Rb, .4)
        n["bas"] = n["boyun"] + cevir(Rn, "boyun", "bas")
        for ad, p in self.olcut.items():
            n[ad] = n["bas"] + np.einsum("...ij,j->...i", Rb, p - e["bas"]) * kb[..., None]
        for (a, b, c) in UZUV:
            n[a] = n["omurga3"] + cevir(R, "omurga3", a) if a.startswith("ustkol") else t + cevir(Rk, "kalca", a)
            n[b] = n[a] + yon[a] * self.boy(a, b)
            n[c] = n[b] + yon[b] * self.boy(b, c)
        return n, R


# ------------------------------------------------------------------ çözücü
def _govde_yonu(L, a, b, ust, alt):
    """Sol-sağ ve alt-üst noktalardan gövde yönelimi (dinlenmede sol=+X, yukarı=+Z)."""
    yukari = birim(ust - alt)
    sol = birim((a - b) - yukari * ((a - b) @ yukari))
    return np.stack([sol, np.cross(yukari, sol), yukari], 1)


def yuz_yonu(matris):
    """Yüz ağının matrisinden başın yönü. Yüz, başın ortalandığı bir kesitte çözülür: yön, başa bakan ışına göredir."""
    C = np.array([[1., 0, 0], [0, 0, -1], [0, 1, 0]])
    u, _, vt = np.linalg.svd(np.asarray(matris, float).reshape(4, 4)[:3, :3])
    return C @ (u @ vt) @ C.T


def poz_yonu(L):
    """Gövde pozunun kulak ve burun noktalarından başın yönü."""
    sol = birim(L[7] - L[8])
    on = L[0] - (L[7] + L[8]) / 2
    on = birim(on - sol * (on @ sol))
    # burun kulak hizasının altında kalır: ön yön yaklaşık 12 derece yukarı kaldırılır
    R = np.stack([sol, -on, np.cross(sol, -on)], 1)
    return R @ don([-.21, 0, 0])


def _bas_yonu(kisi, L, isin):
    if kisi.get("yuz"):
        merkez = np.asarray(kisi["yuz"]["nokta"], float)[:, :2].mean(0)
        return en_kisa([0, 1, 0], isin(merkez)) @ yuz_yonu(kisi["yuz"]["matris"]), .2
    return poz_yonu(L), .3


def coz(kisi, isk, en, boy, fov, olcek=1., tur=40):
    """Bir kişinin algılama kaydına iskeleti oturtur.

    kisi: algila_islem.py çıktısındaki kayıt; fov: dikey görüş açısı (radyan). Dönen değerler dünya eksenindedir.
    """
    f = boy / 2 / np.tan(fov / 2)
    g2, L = np.asarray(kisi["govde2"], float), mp_dunya(kisi["govde3"])
    gor = np.clip(g2[:, 2], 0, 1)
    pay = .04 * max(en, boy)
    icinde = (g2[:, 0] > -pay) & (g2[:, 0] < en + pay) & (g2[:, 1] > -pay) & (g2[:, 1] < boy + pay)
    gor = np.where(icinde, gor, gor * .15)
    # Poz modeli, başkasının arkasında kalan kolu da uydurup havaya kaldırır. Kalkık bir el fotoğrafta gerçekten
    # görünüyorsa el modeli de onu bulur; bulmadıysa kol sarkık kabul edilir (kenetlenmiş eller dışında).
    for no, el, oteki in ((11, "elL", 16), (12, "elR", 15)):
        dirsek, bilek = no + 2, no + 4
        kenetli = kisi.get("elR" if el == "elL" else "elL") and np.linalg.norm(g2[bilek, :2] - g2[oteki, :2]) < .4 * np.linalg.norm(g2[11, :2] - g2[12, :2])
        if not kisi.get(el) and not kenetli and g2[bilek, 1] < g2[dirsek, 1] + .15 * np.linalg.norm(g2[bilek, :2] - g2[dirsek, :2]):
            gor[[dirsek, bilek]] *= .05

    # kişiye bakan ışına göre düzelt: poz modeli kişiyi kadrajın ortasındaymış gibi görür
    isina = lambda p: birim(np.array([(p[0] - en / 2) / f, 1., -(p[1] - boy / 2) / f]))
    isin = isina((g2[11, :2] + g2[12, :2]) / 2)
    L = L @ en_kisa([0, 1, 0], isin).T

    omuz, kalca = (L[11] + L[12]) / 2, (L[23] + L[24]) / 2
    kalca_gor = float(min(gor[23], gor[24]))
    Rgogus = _govde_yonu(L, L[11], L[12], omuz, kalca)
    if kalca_gor > .5:
        Rk0, rk_s = _govde_yonu(L, L[23], L[24], omuz, kalca), .25
    else:  # kalça görünmüyor: gövdeyi göğüsten al, dik durmaya yakın tut
        Rk0, rk_s = Rgogus, .3
    Rb0, rb_s = _bas_yonu(kisi, L, isina)

    hedef, agirlik = {}, {}
    if kisi.get("yuz"):
        y2 = np.asarray(kisi["yuz"]["nokta"], float)[:, :2]
        hedef.update({k: y2[i] for k, i in YUZ_NOKTA.items()})
        agirlik.update({k: 1. for k in YUZ_NOKTA})
        yuz_boy = np.linalg.norm(y2[10] - y2[152])
    else:
        hedef.update({k: g2[i, :2] for k, i in POZ_YUZ.items()})
        agirlik.update({k: .7 * max(.3, gor[i]) for k, i in POZ_YUZ.items()})
        yuz_boy = 2.6 * np.linalg.norm((g2[2, :2] + g2[5, :2] - g2[9, :2] - g2[10, :2]) / 2)
    hedef.update({k: g2[i, :2] for k, i in KULAK.items()})
    agirlik.update({k: .4 * gor[i] for k, i in KULAK.items()})
    s_yuz = max(2., .05 * yuz_boy)
    s_govde = max(3., .11 * yuz_boy)
    for k, i in EKLEM.items():
        hedef[k] = g2[i, :2]
        agirlik[k] = gor[i] ** 2 * (.5 if k.startswith("uyluk") else 1.)
    adlar = [k for k in hedef if agirlik[k] > .02]
    H = np.array([hedef[k] for k in adlar])
    sig = np.array([(s_govde if k in EKLEM else s_yuz) / np.sqrt(agirlik[k]) for k in adlar])

    # uzuv yönleri için ön bilgi: görünürse poz modeli, görünmezse aşağı sarkan kol/bacak
    d0, d_s = {}, {}
    for a, b, c in UZUV:
        for p, q in ((a, b), (b, c)):
            i, j = EKLEM[p], EKLEM[q]
            guven = float(min(gor[i], gor[j]))
            if a.startswith("uyluk") and kalca_gor > .5:
                guven = max(guven, .35)     # diz kadraj dışında kalsa da oturan kişinin bacağı öne uzansın
            yon = birim(L[j] - L[i])
            if guven < .35:
                sarkan = Rgogus @ np.array([.16 if p.endswith(".L") else -.16, -.12, -1.]) if a.startswith("ustkol") else -YUKARI
                yon = birim(yon * guven + birim(sarkan) * (.35 - guven))
            d0[p], d_s[p] = yon, .3 + .4 * (1 - guven)
    uz = list(d0)

    def ac(P):
        t = P[..., :3]
        Rk, Rg, Rb = don(P[..., 3:6]) @ Rk0, don(P[..., 6:9]), don(P[..., 9:12]) @ Rb0
        yon = {k: np.einsum("...ij,j->...i", don(P[..., 13 + 3 * i:16 + 3 * i]), d0[k]) for i, k in enumerate(uz)}
        return t, Rk, Rg, Rb, np.exp(P[..., 12]), yon

    def izdusum(p):
        y = np.maximum(p[..., 1], .05)
        return np.stack([f * p[..., 0] / y + en / 2, -f * p[..., 2] / y + boy / 2], -1)

    n_uz = 3 * len(uz)
    bogus_s = .3 if kalca_gor > .5 else .15

    def govdeye_giren(n, R):
        """Dirsek, ön kol ortası ve bileğin göğüs kafesinin içine ne kadar girdiği (0: dışarıda)."""
        giren = []
        for y in YANLAR:
            for p in (n["onkol" + y], (n["onkol" + y] + n["el" + y]) / 2, n["el" + y]):
                x, d, z = np.moveaxis(np.einsum("...ji,...j->...i", R, p - n["omurga3"]), -1, 0)
                giren.append(np.maximum(0, 1 - np.sqrt((x / .2) ** 2 + ((d + .03) / .165) ** 2 + 1e-9)) / .12 * (z < .12))
        return np.stack(giren, -1)

    def artik(P):
        t, Rk, Rg, Rb, kb, yon = ac(P)
        n, Rgg = isk.hesapla(t, Rk, Rg, Rb, kb, yon)
        nokta = np.stack([n[k] for k in adlar], -2) * olcek + t[..., None, :] * (1 - olcek)
        fark = (izdusum(nokta) - H) / sig[:, None]
        dik = Rk[..., :, 2] - YUKARI
        bas = don_vektoru(np.swapaxes(Rgg, -1, -2) @ Rb)
        parca = [P[..., 3:6] / rk_s, P[..., 6:9] / bogus_s, don_vektoru(np.swapaxes(Rgogus, -1, -2) @ Rgg) / .25,
                 P[..., 9:12] / rb_s, P[..., 12:13] / .07, bas / 1.2, govdeye_giren(n, Rgg), dik / (.8 if kalca_gor > .5 else .3),
                 P[..., 13:13 + n_uz] / np.repeat([d_s[k] for k in uz], 3)]
        return fark, np.concatenate(parca, -1)

    # başlangıç: gövde bükülmemişken konumu doğrusal en küçük karelerle bul
    P = np.zeros(13 + n_uz)
    n, _ = isk.hesapla(*ac(P))
    iv = np.stack([(H[:, 0] - en / 2) / f, -(H[:, 1] - boy / 2) / f], 1)
    Q = np.array([n[k] for k in adlar]) * olcek
    w = 1 / sig
    A = np.concatenate([np.stack([w, -iv[:, 0] * w, 0 * w], 1), np.stack([0 * w, -iv[:, 1] * w, w], 1)])
    b = np.concatenate([(iv[:, 0] * Q[:, 1] - Q[:, 0]) * w, (iv[:, 1] * Q[:, 1] - Q[:, 2]) * w])
    P[:3] = np.linalg.lstsq(A, b, rcond=None)[0]
    if not .15 < P[1] < 60:
        P[:3] = isin * (.24 * olcek * f / max(yuz_boy, 4))

    def maliyet(fark, on):
        u = (fark ** 2).sum(-1)
        return (9 * np.log1p(u / 9)).sum(-1) + (on ** 2).sum(-1)  # Cauchy: tek tük yanlış nokta sürüklemesin

    lam, eps = 1e-2, 1e-4
    fark, on = artik(P)
    m = maliyet(fark, on)
    for _ in range(tur):
        ff, oo = artik(P + eps * np.eye(len(P)))
        cw = np.sqrt(1 / (1 + (fark ** 2).sum(-1) / 9))
        r = np.concatenate([(fark * cw[:, None]).ravel(), on])
        J = np.concatenate([((ff - fark) / eps * cw[:, None]).reshape(len(P), -1), (oo - on) / eps], 1).T
        JJ, Jr = J.T @ J, J.T @ r
        while lam < 1e7:
            aday = P - np.linalg.solve(JJ + lam * np.diag(np.diag(JJ) + 1e-6), Jr)
            f2, o2 = artik(aday)
            m2 = maliyet(f2, o2)
            if m2 < m and aday[1] > .1:
                break
            lam *= 4
        else:
            break
        bitti = m - m2 < 1e-5 * m
        P, fark, on, m, lam = aday, f2, o2, m2, max(lam / 5, 1e-7)
        if bitti:
            break

    t, Rk, Rg, Rb, kb, yon = ac(P)
    n, Rgg = isk.hesapla(t, Rk, Rg, Rb, kb, yon)
    n = {k: t + (v - t) * olcek for k, v in n.items()}
    piksel = np.linalg.norm(izdusum(np.array([n[k] for k in adlar])) - H, axis=1)
    return {"t": t, "Rk": Rk, "Rg": Rg, "Rb": Rb, "Rgogus": Rgg, "bas_olcek": float(kb), "olcek": olcek, "nokta": n,
            "yon": yon, "gor": {k: float(gor[i]) for k, i in EKLEM.items()}, "isin": en_kisa([0, 1, 0], isin),
            "hata": dict(zip(adlar, piksel)), "yuz_boy": float(yuz_boy)}


def derinlik_sirasi(kisiler, cozumler, bosluk=.3):
    """Üst üste binen kişileri önden arkaya dizer; her kişi için kameradan uzaklık çarpanı döndürür.

    Kalabalık fotoğraflarda omzu aşağıda ve yüzü büyük olan öndedir. Bir kişinin görünen eli ötekinin gövdesi
    üstündeyse el sahibi kesinlikle öndedir.
    """
    n = len(kisiler)
    g = [np.asarray(k["govde2"], float) for k in kisiler]
    omuz = [(p[11, :2] + p[12, :2]) / 2 for p in g]
    en = [max(np.linalg.norm(p[11, :2] - p[12, :2]), 1.3 * s["yuz_boy"]) for p, s in zip(g, cozumler)]
    sira = sorted(range(n), key=lambda i: -(omuz[i][1] + .5 * cozumler[i]["yuz_boy"]))

    def eli_ustunde(a, b):
        for el, no in (("elL", 15), ("elR", 16)):
            d = g[a][no, :2] - omuz[b]
            if kisiler[a].get(el) and abs(d[0]) < .5 * en[b] and -.1 * en[b] < d[1] < 1.3 * en[b]:
                return True
        return False

    for a in range(n):
        for b in range(n):
            if a != b and eli_ustunde(a, b) and not eli_ustunde(b, a) and sira.index(a) > sira.index(b):
                sira.remove(a)
                sira.insert(sira.index(b), a)
    uzak = [float(s["nokta"]["omurga3"][1]) for s in cozumler]
    yeni = list(uzak)
    for no, i in enumerate(sira):
        for j in sira[:no]:
            if abs(omuz[i][0] - omuz[j][0]) < .55 * (en[i] + en[j]):
                yeni[i] = max(yeni[i], yeni[j] + bosluk)
    return [y / u for y, u in zip(yeni, uzak)]


# ------------------------------------------------------------------ eller, ayaklar, yüz ifadesi
def el_duzeni(kisi, isk, s, yan):
    """Elin dünya yönelimi ve parmak dönüşleri: (R, {parmak kemiği: dünya ekseninde dönüş farkı})."""
    e, no = isk.e, 11 if yan == ".L" else 12
    kol = "onkol" + yan
    temel = en_kisa(s["Rgogus"] @ (e["el" + yan] - e[kol]), s["yon"][kol]) @ s["Rgogus"]
    dinlenme = cerceve(e["orta1" + yan] - e["el" + yan], e["isaret1" + yan] - e["serce1" + yan])
    kayit = kisi.get("elL" if yan == ".L" else "elR")
    if not kayit:
        L = mp_dunya(kisi["govde3"]) @ s["isin"].T
        bilek, serce, isaret = L[no + 4], L[no + 6], L[no + 8]
        orta = (serce + isaret) / 2 - bilek
        if s["gor"]["el" + yan] < .5 or np.linalg.norm(np.cross(orta, isaret - serce)) < 5e-4:
            return temel, {}
        R = cerceve(orta, isaret - serce) @ dinlenme.T
        return kismi(R @ temel.T, .7) @ temel, {}
    N = mp_dunya(kayit["n3"]) @ s["isin"].T
    R = cerceve(N[9] - N[0], N[5] - N[17]) @ dinlenme.T
    parmak = {}
    for ad, i in PARMAK.items():
        onceki = R
        for k in range(3):
            kemik = f"{ad}{k + 1}{yan}"
            uc = f"{ad}{k + 2}{yan}" if k < 2 else kemik + "_uc"
            yon0 = onceki @ (e[uc] - e[kemik])
            fark = don_vektoru(en_kisa(yon0, N[i + k + 1] - N[i + k]))
            aci = np.linalg.norm(fark)
            onceki = don(fark * min(1., (1.7 if ad != "basparmak" else 1.) / max(aci, 1e-6))) @ onceki
            parmak[kemik] = onceki
    return R, parmak


def ifade(kisi):
    """Yüz ağının ifade puanlarını manken kaydıraçlarına çevirir."""
    if not kisi.get("yuz"):
        return {}
    p = kisi["yuz"]["ifade"]
    o = lambda *ad: sum(p.get(a, 0.) for a in ad) / len(ad)
    kirp = lambda x, a, b: float(np.clip((x - a) / (b - a), 0, 1))
    return {"gulumseme": kirp(o("mouthSmileLeft", "mouthSmileRight"), .15, .95), "agiz_ac": kirp(o("jawOpen"), .05, .9),
            "dis_goster": .8 * kirp(o("mouthUpperUpLeft", "mouthUpperUpRight"), .15, .8),
            "dudak_buz": .7 * kirp(o("mouthPucker"), .6, 1), "kas_kaldir": kirp(o("browInnerUp"), .3, 1),
            "kas_cat": kirp(o("browDownLeft", "browDownRight"), .2, .9),
            "uzgun": .7 * kirp(o("mouthFrownLeft", "mouthFrownRight"), .15, .8),
            "goz_kapat_L": kirp(o("eyeBlinkLeft"), .55, .95), "goz_kapat_R": kirp(o("eyeBlinkRight"), .55, .95),
            "bakis_x": float(np.clip(30 * (o("eyeLookOutLeft", "eyeLookInRight") - o("eyeLookInLeft", "eyeLookOutRight")), -30, 30)),
            "bakis_y": float(np.clip(22 * (o("eyeLookUpLeft", "eyeLookUpRight") - o("eyeLookDownLeft", "eyeLookDownRight")), -20, 20))}
