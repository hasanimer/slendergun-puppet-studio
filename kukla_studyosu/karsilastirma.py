# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Karşılaştırma videosu: üstte yapay zekâ sonucu, altta Blender sahnesi.

Arka plandaki ayrı bir Blender sürecinde çalışır:

    blender -b --factory-startup --python karsilastirma.py -- \
        --ust sonuc.mp4 --alt kukla.mp4 --cikti karsilastirma.mp4

Her kareden sonra stdout'a "ILERLEME 0.42" yazar. Hata olursa stderr'e tek
satırlık Türkçe bir ileti yazıp sıfırdan farklı kodla çıkar.
"""

import argparse
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

import blf
import bpy
import imbuf
import numpy as np

EN = 1080
BOY = 1916
PENCERE_EN = 944
PENCERE_ARASI = 108     # alt başlık bu boşluğa yazılır
UST_ALT_PAY = 130       # dikey videolarda pencerelerin üstünde ve altında kalan en az boşluk
KAYMA = 4               # pencereler, alttaki başlık yüzünden ortanın biraz altında durur
EN_KUCUK_PENCERE = 160

KOSE = 28
KENAR = 3.2
KENAR_RENGI = (0xE5, 0x4A, 0x1B)

ZEMIN_Y = (0, 190, 900, 1200, 1500)     # BOY yüksekliğindeki karede
ZEMIN_GRI = (31, 31, 18, 16, 15)
NOKTA_ILK = (56, 30)
NOKTA_ADIM = (59.6, 56.6)
NOKTA_YARICAP = 1.7
NOKTA_OPAKLIK = 0.33
NOKTA_SOLMA = (575, 1860)               # noktalar bu aralıkta aşağı doğru kaybolur

FONT = Path(__file__).parent / "varlik" / "Syne-Bold.ttf"
YAZI_PUNTO = 40
YAZI_TABANI = 50        # pencerenin altından yazının taban çizgisine
YAZI_RENKLERI = ((0xE0, 0x7A, 0x5A), (0xEE, 0xC6, 0xC0), (0xF3, 0xF0, 0xEE))
YAZI_DURAKLARI = (0, 0.45, 1)
NOT_PUNTO = 28
NOT_TABANI = 32         # karenin altından
NOT_RENGI = (0xC8, 0xC5, 0xC2)
HARF_ARALIGI = -0.06    # punto cinsinden
ORNEK = 4               # yazı bu kat büyük çizilip küçültülür


class Pencere(NamedTuple):
    """Karedeki video penceresi; piksel, başlangıç sol üst köşe."""
    x: int
    y: int
    en: int
    boy: int
    yazi: str = ""


def yerlesim(oran, adet=2, boy=BOY):
    """En/boy oranı `oran` olan `adet` pencereyi alt alta dizer."""
    yer = (boy - 2 * UST_ALT_PAY - (adet - 1) * PENCERE_ARASI) / adet
    if yer < EN_KUCUK_PENCERE:
        raise ValueError(f"Video yüksekliği {adet} pencere için çok küçük: {boy}")
    p_boy = min(PENCERE_EN / oran, yer)
    p_en, p_boy = 2 * round(p_boy * oran / 2), 2 * round(p_boy / 2)
    ust = (boy - adet * p_boy - (adet - 1) * PENCERE_ARASI) // 2 + KAYMA
    return [Pencere((EN - p_en) // 2, ust + i * (p_boy + PENCERE_ARASI), p_en, p_boy)
            for i in range(adet)]


def cerceve_ciz(pencereler, boy=BOY, not_metni=""):
    """Zemini, kenarlıkları ve yazıları çizer; pencerelerin içi saydam kalır.

    Sonuç (boy, EN, 4) boyutlu uint8 RGBA'dır: ilk satır üstte, alfa çarpılmamış.
    """
    renk = _zemin(boy)
    for i, p in enumerate(pencereler):
        yon = 1 if i % 2 == 0 else -1
        _yazi_bas(renk, p.yazi, YAZI_PUNTO, p.y + p.boy + YAZI_TABANI, YAZI_RENKLERI[::yon],
                  YAZI_DURAKLARI if yon == 1 else [1 - d for d in YAZI_DURAKLARI[::-1]])
    _yazi_bas(renk, not_metni, NOT_PUNTO, boy - NOT_TABANI, (NOT_RENGI,), (0,))

    alfa = np.ones((boy, EN, 1))
    for p in pencereler:
        uzaklik = _kenara_uzaklik(p, boy)[..., None]
        kenar = np.clip(KENAR / 2 + 0.5 - np.abs(uzaklik), 0, 1)
        zemin = alfa * np.clip(uzaklik + 0.5, 0, 1) * (1 - kenar)
        alfa = kenar + zemin
        renk = (kenar * KENAR_RENGI + zemin * renk) / np.maximum(alfa, 1e-6)
    return np.concatenate((renk, alfa * 255), axis=2).round().astype(np.uint8)


def _zemin(boy):
    """Koyu dikey geçiş ve soluk nokta ızgarası, (boy, EN, 3) kayan noktalı."""
    y, x = np.ogrid[0.5:boy, 0.5:EN]
    oranli_y = y * BOY / boy
    gri = np.interp(oranli_y, ZEMIN_Y, ZEMIN_GRI)
    dx, dy = ((eksen - ilk + adim / 2) % adim - adim / 2
              for eksen, ilk, adim in zip((x, y), NOKTA_ILK, NOKTA_ADIM))
    nokta = np.clip(NOKTA_YARICAP + 0.5 - np.hypot(dx, dy), 0, 1)
    nokta = nokta * NOKTA_OPAKLIK * np.interp(oranli_y, NOKTA_SOLMA, (1, 0))
    return np.repeat((gri + (255 - gri) * nokta)[..., None], 3, axis=2)


def _kenara_uzaklik(p, boy):
    """Piksel merkezlerinin yuvarlak köşeli pencere kenarına uzaklığı; içeride eksi."""
    y, x = np.ogrid[0.5:boy, 0.5:EN]
    dx = np.abs(x - p.x - p.en / 2) - p.en / 2 + KOSE
    dy = np.abs(y - p.y - p.boy / 2) - p.boy / 2 + KOSE
    return np.hypot(np.maximum(dx, 0), np.maximum(dy, 0)) + np.minimum(np.maximum(dx, dy), 0) - KOSE


def _yazi_bas(renk, metin, punto, taban, renkler, duraklar):
    """Metni, taban çizgisi `taban` satırına gelecek biçimde yatayda ortalar."""
    if not metin.strip():
        return
    maske, cikinti = _yazi_maskesi(metin, punto)
    if maske.shape[1] > PENCERE_EN:
        maske, cikinti = _yazi_maskesi(metin, punto * PENCERE_EN / maske.shape[1])
    h, w, _ = maske.shape
    x, y = (EN - w) // 2, taban - cikinti
    konum = np.linspace(0, 1, w)
    gecis = np.stack([np.interp(konum, duraklar, kanal) for kanal in zip(*renkler)], axis=1)
    renk[y:y + h, x:x + w] += (gecis - renk[y:y + h, x:x + w]) * maske


def _yazi_maskesi(metin, punto):
    """Yazının (h, w, 1) örtme maskesi ve maskenin taban çizgisi üstünde kalan satır sayısı."""
    font = blf.load(str(FONT))
    blf.size(font, punto * ORNEK)
    blf.color(font, 1, 1, 1, 1)
    pay = math.ceil(punto / 2)
    ust = math.ceil(punto * 1.2)
    # blf harf aralığı bilmez: her harf, kern dahil kendi ilerlemesiyle ayrı ayrı konur.
    x, yerler = pay * ORNEK, []
    for i in range(len(metin)):
        cift = metin[i:i + 2]
        yerler.append(x)
        x += blf.dimensions(font, cift)[0] - blf.dimensions(font, cift[1:])[0]
        if " " not in cift:
            x += HARF_ARALIGI * punto * ORNEK
    w, h = math.ceil(x / ORNEK) + pay, ust + pay
    tuval = imbuf.new((w * ORNEK, h * ORNEK))
    with blf.bind_imbuf(font, tuval):
        for harf, x in zip(metin, yerler):
            blf.position(font, x, pay * ORNEK, 0)
            blf.draw_buffer(font, harf)
    with tuval.with_buffer() as tampon:
        ortme = np.array(tampon)[::-1, :, 3] / 255
    tuval.free()
    blf.unload(str(FONT))
    maske = ortme.reshape(h, ORNEK, w, ORNEK).mean(axis=(1, 3))
    dolu = np.flatnonzero(maske.any(axis=0))
    return maske[:, dolu[0]:dolu[-1] + 1, None], ust


def _png_yaz(piksel, yol):
    goruntu = imbuf.new((piksel.shape[1], piksel.shape[0]))
    with goruntu.with_buffer(write=True) as tampon:
        np.asarray(tampon)[:] = piksel[::-1]
    imbuf.write(goruntu, filepath=str(yol))
    goruntu.free()


def _video_ekle(seritler, yol, kanal):
    if not yol.is_file():
        raise ValueError(f"Video bulunamadı: {yol}")
    serit = seritler.new_movie(yol.stem, str(yol), kanal, 1, fit_method='ORIGINAL')
    if not serit.fps:
        raise ValueError(f"Video okunamadı: {yol}")
    return serit


def _pencereye_oturt(serit, p, boy):
    """Videoyu oranını bozmadan pencereyi dolduracak kadar büyütür, taşan kenarları kırpar."""
    en0, boy0 = serit.elements[0].orig_width, serit.elements[0].orig_height
    olcek = max(p.en / en0, p.boy / boy0)
    serit.transform.scale_x = serit.transform.scale_y = olcek
    serit.transform.offset_x = p.x + p.en / 2 - EN / 2
    serit.transform.offset_y = boy / 2 - p.y - p.boy / 2
    serit.crop.min_x = serit.crop.max_x = int((en0 - p.en / olcek) / 2)
    serit.crop.min_y = serit.crop.max_y = int((boy0 - p.boy / olcek) / 2)


def _gercek_hizda_oynat(seritler, serit, kanal, kare_hizi, toplam):
    """Videoyu çıktının kare hızına uyarlar; kısa kalırsa son karesi `toplam` kareye dek durur."""
    son, hiz = serit.content_duration - 1, serit.fps / kare_hizi
    serit.right_handle = 1 + toplam
    if abs(hiz - 1) < 1e-3:
        return
    # Blender'ın kendi hız ayarı kare atlayıp tekrar ettiği için gösterilecek kareler tek tek yazılır.
    # Omni 30 karelik hareketin her 5. karesini atıp 24 kare verir; .2 payı, tekrar edilen kareyi atılanın yerine getirir.
    etki = seritler.new_effect(serit.name + " hız", 'SPEED', kanal, 1, length=toplam, input1=serit)
    etki.speed_control, etki.use_frame_interpolate = 'FRAME_NUMBER', False
    for k in range(toplam):
        etki.speed_frame_number = min(son, int(k * hiz + .2 + 1e-6))
        etki.keyframe_insert("speed_frame_number", frame=1 + k)


def olustur(ust, alt, cikti, yazi_ust, yazi_alt, boy=BOY, not_metni="", gecici=None):
    """Karşılaştırma videosunu açık sahnenin video düzenleyicisinde kurar ve MP4 olarak yazar."""
    ust, alt, cikti = (Path(yol).resolve() for yol in (ust, alt, cikti))
    boy = boy // 2 * 2      # H.264 yuv420p çift sayı ister
    sahne = bpy.context.scene
    seritler = sahne.sequence_editor_create().strips
    videolar = [_video_ekle(seritler, yol, kanal) for kanal, yol in enumerate((ust, alt), 1)]

    kare_hizi = min(60, max(24, *(v.fps for v in videolar)))
    toplam = max(1, round(max(v.content_duration / v.fps for v in videolar) * kare_hizi))
    ayar = sahne.render
    ayar.resolution_x, ayar.resolution_y, ayar.resolution_percentage = EN, boy, 100
    ayar.fps = round(kare_hizi)
    ayar.fps_base = ayar.fps / kare_hizi
    ayar.dither_intensity = 0
    sahne.frame_start, sahne.frame_end = 1, toplam
    # Renkler dönüştürülmeden geçsin.
    sahne.view_settings.view_transform = 'Standard'
    sahne.sequencer_colorspace_settings.name = 'sRGB'

    ilk = videolar[0].elements[0]
    pencereler = [p._replace(yazi=yazi) for p, yazi
                  in zip(yerlesim(ilk.orig_width / ilk.orig_height, boy=boy), (yazi_ust, yazi_alt))]
    for kanal, (video, p) in enumerate(zip(videolar, pencereler), 3):
        _pencereye_oturt(video, p, boy)
        _gercek_hizda_oynat(seritler, video, kanal, kare_hizi, toplam)
    ses = seritler.new_sound("Ses", str(ust), 6, 1)
    sesli = ses.sound.channels != 'INVALID'
    if not sesli:
        seritler.remove(ses)

    ayar.image_settings.media_type = 'VIDEO'
    video = ayar.ffmpeg
    video.format, video.codec, video.constant_rate_factor = 'MPEG4', 'H264', 'HIGH'
    video.audio_codec = 'AAC' if sesli else 'NONE'
    bpy.app.handlers.render_write.append(
        lambda sahne, _: print(f"ILERLEME {sahne.frame_current / toplam:.2f}", flush=True))

    # Yarım kalan bir işlem eski çıktıyı bozmasın diye video önce geçici klasöre yazılır.
    with tempfile.TemporaryDirectory(dir=gecici, ignore_cleanup_errors=True) as gecici:
        cerceve = Path(gecici, "cerceve.png")
        _png_yaz(cerceve_ciz(pencereler, boy, not_metni), cerceve)
        serit = seritler.new_image("Çerçeve", str(cerceve), 5, 1, fit_method='ORIGINAL')
        serit.right_handle = 1 + toplam
        ayar.filepath = str(Path(gecici, "video.mp4"))
        bpy.ops.render.render(animation=True)
        try:
            cikti.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(ayar.filepath, cikti)
        except PermissionError:
            raise ValueError(f"Dosya yazılamadı, başka bir programda açık olabilir: {cikti}") from None


class _Secenekler(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(f"Komut satırı seçenekleri geçersiz: {message}")


def _komut_satiri():
    secenekler = _Secenekler()
    secenekler.add_argument("--ust", required=True)
    secenekler.add_argument("--alt", required=True)
    secenekler.add_argument("--cikti", required=True)
    secenekler.add_argument("--yazi_ust", default="Motion Transfer (Hareket aktarımı) / AI sonucu")
    secenekler.add_argument("--yazi_alt", default="Blender (3B Modelleme ve İskeletlendirme)")
    secenekler.add_argument("--boy", type=int, default=BOY)
    secenekler.add_argument("--not_metni", default="")
    secenekler.add_argument("--gecici", help="yarım videonun yazılacağı klasör")
    ayrac = sys.argv.index("--") if "--" in sys.argv else len(sys.argv)
    olustur(**vars(secenekler.parse_args(sys.argv[ayrac + 1:])))


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        _komut_satiri()
    except Exception as hata:
        sys.exit("Karşılaştırma videosu oluşturulamadı. " + " ".join(str(hata).split()))
