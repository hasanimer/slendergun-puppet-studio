# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Arka plan Blender'ında çalışır: bir videodaki kişinin baş yönünü ve yüz ifadesini okuyup sahnenin kare hızına çevirir.

blender -b --factory-startup --python video_islem.py -- --girdi video.mp4 --cikti yuz.json --modeller klasör --paket klasör
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
import OpenImageIO as oiio

sys.path.insert(0, str(Path(__file__).parent))
import algila_islem as algila  # noqa: E402
import cozum  # noqa: E402
import yuz_izi  # noqa: E402

EN_UZUN = 1280              # kareler bundan büyükse küçültülerek okunur
EN_HIZLI = 30               # saniyede bundan çok kare okunmaz
OLCEKLER = (2, 3, 5)        # yüzün son yeri çevresinde aranan kesitler, yüz boyuna oranla
BOY_FARKI = 1.4             # bir karede bundan çok büyüyen ya da küçülen yüz başkasınındır
POZ_FARKI = 40              # yüz ağı ile gövde pozu aynı başta bundan çok ayrışmaz (derece)
YENIDEN = .5                # saniye; yüzü bundan uzun görünmeyen kişi, kadrajın başka yerinde ve başka boyda da aranır
AYAR_KARESI = 8             # iki modelin farkı, yüzün iyi göründüğü bu kadar karede ölçülür


def kareleri_yaz(yol, klasor, bas, sure):
    """Videonun istenen bölümünü JPEG karelere ayırır; (kare dosyaları, saniyedeki kare) döndürür."""
    sahne = bpy.context.scene
    serit = sahne.sequence_editor_create().strips.new_movie("Video", yol, 1, 1, fit_method="ORIGINAL")
    if not serit.fps:
        raise ValueError("bu dosya video olarak açılamadı")
    ilk, adim = 1 + round(bas * serit.fps), max(1, round(serit.fps / EN_HIZLI))
    if (serit.content_duration - ilk) // adim < 3:
        sure = f"{serit.content_duration / serit.fps:.1f}".replace(".", ",")
        raise ValueError("video çok kısa" if not bas else f"video {sure} saniye sürüyor, seçilen başlangıçtan sonra yeterli görüntü kalmıyor")
    r, e = sahne.render, serit.elements[0]
    r.resolution_x, r.resolution_y = e.orig_width, e.orig_height
    r.resolution_percentage = min(100, max(1, round(100 * EN_UZUN / max(e.orig_width, e.orig_height))))
    r.fps = max(1, round(serit.fps))
    r.fps_base = r.fps / serit.fps
    r.dither_intensity = 0
    sahne.view_settings.view_transform = "Standard"
    sahne.sequencer_colorspace_settings.name = "sRGB"
    sahne.frame_step = adim
    bpy.context.preferences.system.memory_cache_limit = 512     # MB; okunan kareler bellekte birikmesin
    sahne.frame_start, sahne.frame_end = ilk, min(serit.content_duration, ilk + int(np.ceil(sure * serit.fps)))
    r.image_settings.file_format, r.image_settings.quality = "JPEG", 95
    r.filepath = os.path.join(klasor, "k_######")
    son = max(1, sahne.frame_end - ilk)
    bpy.app.handlers.render_write.append(lambda s, _: algila.ilerle(.4 * (s.frame_current - ilk) / son))
    bpy.ops.render.render(animation=True)
    return sorted(Path(klasor).glob("k_*.jpg")), serit.fps / sahne.frame_step


def kare_oku(yol, ayna):
    dosya = oiio.ImageInput.open(str(yol))
    kare = dosya.read_image("uint8")
    dosya.close()
    return kare[:, ::-1, :3] if ayna else kare[..., :3]


def ayni_boy(yuz, son):
    return 1 / BOY_FARKI < yuz["boy"] / son["boy"] < BOY_FARKI


def yakinda(m, kare, son, olcekler=OLCEKLER):
    """İzlenen yüzü son görüldüğü yerin çevresinde arar."""
    for olcek in olcekler:
        uyan = [y for y in m.yuz(*algila.kes(kare, son["merkez"], olcek * son["boy"]))
                if ayni_boy(y, son) and algila.uzaklik(y["merkez"], son["merkez"]) < son["boy"]]
        if uyan:
            return min(uyan, key=lambda y: algila.uzaklik(y["merkez"], son["merkez"]))
    return None


def her_yerde(m, kare):
    """Bütün karedeki yüzler, büyükten küçüğe. Çanta ya da duvar da yüz sanılabilir; gerçek yüzü birkaç pencere ve her
    boydaki kesit bulur, ötekiler atılır."""
    kumeler = []
    for kesit, kose in algila.pencereler(kare, (1, .7, .5, .35)):
        for y in m.yuz(kesit, kose):
            kume = next((k for k in kumeler if algila.ayni_kafa(k[0], y["merkez"], y["boy"])), None)
            if kume:
                kume.append(y)
            else:
                kumeler.append([y])
    yuzler = []
    for k in kumeler:
        orta = {ad: np.median([y[ad] for y in k], 0) for ad in ("merkez", "boy")}
        kesitler = [yakinda(m, kare, orta, (olcek,)) for olcek in OLCEKLER] if len(k) > 1 else [None]
        if all(kesitler):
            yuzler.append(kesitler[0])      # okunan yön kesite de bağlıdır: hep en dar kesitten okunur
    return sorted(yuzler, key=lambda y: -y["boy"])


def ana_kisi(m, oku, n, aralik):
    """Videonun dört yerinde görülen en büyük yüz (oralarda yoksa bulunan ilk yüz):
    (kare sırası, o karedeki yüzler, videoda başkası var mı)."""
    secilen, kalabalik = None, False
    for i in sorted({0, n // 4, n // 2, 3 * n // 4}):
        yuzler = her_yerde(m, oku(i))
        kalabalik |= len(yuzler) > 1
        if yuzler and (not secilen or yuzler[0]["boy"] > 1.1 * secilen[1][0]["boy"]):
            secilen = i, yuzler
    for i in range(0, n, aralik):
        if secilen:
            break
        yuzler = her_yerde(m, oku(i))
        secilen, kalabalik = (i, yuzler) if yuzler else None, len(yuzler) > 1
    if not secilen:
        raise ValueError("yüz bulunamadı. Yüzün yakından ve önden göründüğü bir video seçin")
    return *secilen, kalabalik


def tanidik(yuz, baskalari):
    """Yüz izlenmeyen kişilerden birininse onun yerini günceller, True verir."""
    for b in baskalari:
        if ayni_boy(yuz, b) and algila.uzaklik(yuz["merkez"], b["merkez"]) < 1.5 * b["boy"]:
            b.update(merkez=yuz["merkez"], boy=yuz["boy"])
            return True
    return False


def yeniden_bul(m, kare, son, baskalari, sure, poz_var):
    """Kaybedilen kişiyi bütün karede arar. sure: yüzün görülmediği saniye."""
    yuzler = [y for y in her_yerde(m, kare) if not tanidik(y, baskalari)]
    uzak = lambda y: algila.uzaklik(y["merkez"], son["merkez"])
    yakin = [y for y in yuzler if ayni_boy(y, son) and uzak(y) < 3 * son["boy"]]
    if yakin:
        return min(yakin, key=uzak)
    if sure < YENIDEN:
        return None
    # kadraja başka yerden girmiş ya da çekim değişmiş olabilir; gövde pozu başı hâlâ izliyorsa yüz onun üstünde aranır
    return next((y for y in yuzler if not poz_var or sure > 4 * YENIDEN or uzak(y) < max(y["boy"], son["boy"])), None)


def poz_oku(m, kare, son):
    """İzlenen başın gövde pozundan okunan yönünü verir ve yerini günceller; bulunamazsa None."""
    # yakın çekimde gövde görünmez: geniş kesitte model şaşırır, yalnız başı alan kesit her kadrajda tutarlıdır
    kesit, kose = algila.kes(kare, son["merkez"] + (0, .1 * son["boy"]), 2.5 * son["boy"])
    yonler, yerler, boylar = {}, [], []
    for ayna in (False, True):
        uyan = [(*algila.kafa_olcusu(g2), g3) for g2, g3 in m.poz(kesit, kose, 2, ayna)]
        # kadrajın kenarında kesilen başta model yönü uydurur
        uyan = [u for u in uyan if algila.uzaklik(u[0], son["merkez"]) < .7 * son["boy"]
                and np.all((u[0] > .35 * son["boy"]) & (u[0] < np.array(kare.shape[1::-1]) - .35 * son["boy"]))]
        if uyan:
            merkez, boy, g3 = min(uyan, key=lambda u: algila.uzaklik(u[0], son["merkez"]))
            yonler[ayna] = cozum.poz_yonu(cozum.mp_dunya(g3))
            yerler.append(merkez)
            boylar.append(boy)
    if not yonler:
        return None
    son["merkez"] = np.mean(yerler, 0)
    # kişi başı dönükken yaklaşıp uzaklaşabilir: yüz boyu, pozun ölçtüğü boyla birlikte değişir
    oran = son.setdefault("oran", son["boy"] / np.mean(boylar))
    son["boy"] = float(son["boy"] + oran * np.mean(boylar)) / 2
    R = yuz_izi.ortalama(list(yonler.values()))
    yan = float(yuz_izi.yana(R))
    iyisi = yonler.get(yan > 0, R)      # model, resmin soluna dönük yüzü daha doğru okur: sağa dönükte aynadaki seçilir
    return R @ cozum.kismi(R.T @ iyisi, min(1, abs(yan) / 30))


def izle(m, kareler, dt, ayna):
    """Aynı kişinin başını bütün karelerde izler; yuz_izi.egriler'in beklediği okumaları döndürür."""
    n, aralik, biten = len(kareler), max(1, round(.2 / dt)), 0      # bütün kareyi taramak uzun sürer: arada bir yapılır
    oku = lambda i: kare_oku(kareler[i], ayna)
    ilk, yuzler, kalabalik = ana_kisi(m, oku, n, aralik)
    okuma, yerler = [None] * n, [None] * n
    for sira in (range(ilk, n), range(ilk - 1, -1, -1)):        # kişinin iyi göründüğü kareden ileriye, sonra geriye
        son, onceki = {ad: yuzler[0][ad] for ad in ("merkez", "boy")}, cozum.yuz_yonu(yuzler[0]["matris"])
        baskalari, yuzsuz = [{ad: y[ad] for ad in ("merkez", "boy")} for y in yuzler[1:]], 0
        for i in sira:
            kare, poz = oku(i), None
            yuz = yakinda(m, kare, son)
            yon = cozum.yuz_yonu(yuz["matris"]) if yuz else None
            if not yuz or onceki is None or yuz_izi.aci(onceki.T @ yon) > yuz_izi.EN_HIZLI_DONUS * dt:
                # yana dönük başta yüz ağı kopar ya da uydurur: başın yerini gövde pozu tutar
                poz = poz_oku(m, kare, son)
                if yuz and (poz is None or yuz_izi.aci(poz.T @ yon) > POZ_FARKI):
                    yuz = None
            if not yuz and yuzsuz % aralik == 0 and (poz is None or abs(yuz_izi.yana(poz)) < 45):
                yuz = yeniden_bul(m, kare, son, baskalari, yuzsuz * dt, poz is not None)
                yon = cozum.yuz_yonu(yuz["matris"]) if yuz else None
                if yuz and poz is not None and yuz_izi.aci(poz.T @ yon) > POZ_FARKI:
                    if algila.uzaklik(yuz["merkez"], son["merkez"]) < son["boy"]:
                        yuz = None
                    else:
                        poz = None      # poz boş bir yeri izliyormuş
            elif kalabalik and yuz and biten % round(1.5 / dt) == 0:      # yanındakiler sonradan onunla karışmasın
                baskalari += [{ad: y[ad] for ad in ("merkez", "boy")} for y in her_yerde(m, kare)
                              if algila.uzaklik(y["merkez"], yuz["merkez"]) > .5 * yuz["boy"] and not tanidik(y, baskalari)]
            yuzsuz = 0 if yuz else yuzsuz + 1
            onceki = yon if yuz else None
            if yuz:
                son = {"merkez": yuz["merkez"], "boy": yuz["boy"]}
            okuma[i] = {"yuz": onceki, "ifade": yuz and yuz["ifade"], "goz": yuz and yuz_izi.goz_acikligi(yuz["nokta"]), "poz": poz}
            yerler[i], biten = dict(son), biten + 1
            algila.ilerle(.4 + .45 * biten / n)

    # yüz ağının güvenilmediği ya da zorlandığı karelerde gövde pozu da okunur
    F = yuz_izi.dizi(okuma, "yuz")
    iyi = yuz_izi.guvenilir(F, dt)
    yan = yuz_izi.yan_aci(F, iyi)
    eksik = {i for i, o in enumerate(okuma) if o["poz"] is None and yerler[i] and (not iyi[i] or yan[i] > yuz_izi.YUZ_SINIRI[0] - 5)}
    if eksik or any(o["poz"] is not None for o in okuma):
        duz = np.flatnonzero(iyi & (yan < 30))
        eksik |= set(duz[np.linspace(0, len(duz) - 1, AYAR_KARESI).astype(int)].tolist()) if len(duz) else set()
    for k, i in enumerate(sorted(eksik)):
        okuma[i]["poz"] = poz_oku(m, kare_oku(kareler[i], ayna), yerler[i])
        algila.ilerle(.85 + .15 * (k + 1) / len(eksik))
    return okuma


def main():
    # MediaPipe'ın günlükleri stderr'i doldurur; orada yalnız kendi hata satırımız kalsın.
    hata_akisi = os.fdopen(os.dup(2), "w", encoding="utf-8")
    p = argparse.ArgumentParser()
    for ad in ("girdi", "cikti", "modeller", "paket"):
        p.add_argument("--" + ad, required=True)
    p.add_argument("--bas", type=float, default=0, help="videoda başlanacak saniye")
    p.add_argument("--fps", type=float, default=30, help="sahnenin kare hızı")
    p.add_argument("--adet", type=int, default=300, help="en çok yazılacak sahne karesi")
    p.add_argument("--ayna", action="store_true", help="görüntüyü sağdan sola çevirir")
    a = p.parse_args(sys.argv[sys.argv.index("--") + 1:])
    os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
    try:
        algila.agi_kapat()
        algila.paketi_hazirla(a.paket)
        with tempfile.TemporaryDirectory(dir=Path(a.cikti).parent, ignore_cleanup_errors=True) as gecici:
            kareler, video_fps = kareleri_yaz(a.girdi, gecici, a.bas, a.adet / a.fps)
            okuma = izle(algila.Modeller(a.modeller, video=True), kareler, 1 / video_fps, a.ayna)
        sonuc = yuz_izi.egriler(okuma, video_fps, a.fps, a.adet)
        sonuc["bas"] = algila.yuvarla(sonuc["bas"], 6)
        sonuc["yuz"] = {ad: algila.yuvarla(x, 4) for ad, x in sonuc["yuz"].items()}
        with open(a.cikti, "w", encoding="utf-8") as f:
            json.dump(sonuc, f)
    except Exception as hata:
        neden = f"Python paketi eksik: {hata.name}" if isinstance(hata, ModuleNotFoundError) else " ".join(str(hata).split())
        print(f"Videodan hareket okunamadı: {neden}.", file=hata_akisi, flush=True)
        try:
            os.rmdir(bpy.app.tempdir)       # _exit Blender'ın boş geçici klasörünü bırakır
        except OSError:
            pass
        os._exit(1)
    algila.ilerle(1)


main()
