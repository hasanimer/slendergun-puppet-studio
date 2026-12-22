# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mankenlerin hareketlerinden Kling ve Omni için İngilizce istem metni üretir."""

import math
import re

import numpy as np
from mathutils import Vector

from . import manken

SIRA = {1: ["the person"], 2: ["the person on the left", "the person on the right"],
        3: ["the person on the left", "the person in the middle", "the person on the right"]}
SAYI = ("", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")


def kisi_adlari(sahne):
    """Soldan sağa sıralı mankenler ve istemdeki adları."""
    kam = sahne.camera.matrix_world.inverted()

    def yatay(isk):
        p = kam @ isk.matrix_world @ isk.pose.bones["bas"].head
        return p.x / max(-p.z, 1e-3)

    kisiler = sorted(manken.kuklalar(sahne), key=yatay)
    n = len(kisiler)
    adlar = SIRA.get(n) or [f"the {SAYI[min(i, 8)]} person from the left" for i in range(1, n + 1)]
    return [(isk, f"{ad} ({isk.kukla_tanim.strip()})" if isk.kukla_tanim.strip() else ad) for isk, ad in zip(kisiler, adlar)]


def izle(sahne, kisiler):
    """Videoyu tarar: (kareler, {manken: ölçüm dizisi}). Sütunlar aşağıdaki adlarla okunur."""
    kam = sahne.camera.matrix_world
    ters = kam.to_3x3().normalized().transposed()
    kareler = list(range(sahne.frame_start, sahne.frame_end + 1, max(1, sahne.render.fps // 12)))
    iz = {isk: [] for isk, _ in kisiler}
    for k in kareler:
        sahne.frame_set(k)
        for isk, _ in kisiler:
            P, W = isk.pose.bones, isk.matrix_world
            yuz = ((W @ P["bas"].matrix).to_3x3() @ P["bas"].bone.matrix_local.to_3x3().inverted() @ Vector((0, -1, 0))).normalized()
            v, b = ters @ yuz, P["K_bas"]
            satir = [math.degrees(yuz.angle(kam.translation - W @ P["bas"].head)), math.degrees(math.atan2(v.x, v.z)),
                     math.degrees(math.asin(max(-1, min(1, v.y)))), *(b[ad] for ad in IFADE)]
            for y in (".L", ".R"):
                fark = W @ P["el" + y].head - W @ P["ustkol" + y].head
                satir += [fark.z, (ters @ fark).x]
            iz[isk].append(satir)
    return kareler, {isk: np.array(d) for isk, d in iz.items()}


IFADE = ("gulumseme", "agiz_ac", "kas_kaldir", "goz_kapat_L", "goz_kapat_R", "uzgun", "kas_cat")
ACI, YATAY, DIKEY, GULUS, AGIZ, KAS, GOZ_L, GOZ_R = range(8)
EL = {"L": 10, "R": 12}         # el yüksekliği; bir sonraki sütun ekrandaki yatay yeri
YAN = {"L": "left", "R": "right"}
# "sol göz" kişinin mi bakanın mı solu belli olsun: resimdeki yanı da yazılır
GOZ = {"left": "left eye (the eye on the right side of the picture)", "right": "right eye (the eye on the left side of the picture)"}


def hazir_olaylar(isk, d, sira, f, son_kare):
    """Düğmeyle eklenmiş hareketler: (kare, eylem). Görüntüde bir şey değiştirmeyenler atlanır."""
    for tur, ilk, son in manken.hareketler(isk):
        if ilk >= son_kare:
            continue
        a, b, sure = d[sira(ilk)], d[sira(son)], (min(son, son_kare) - ilk) / f
        ifade = lambda x: x[GULUS:GULUS + len(IFADE)].max()
        eylem = None
        if tur == "KAMERA" and a[ACI] - d[sira(ilk):sira(son) + 1, ACI].min() > 8:
            eylem = "turns the head and looks straight into the camera"
        elif tur == "GULUMSE" and b[GULUS] - a[GULUS] > .25:
            eylem = "breaks into a warm smile showing the teeth"
        elif tur == "SASIR" and b[KAS] - a[KAS] > .25:
            eylem = "raises the eyebrows and opens the mouth in surprise"
        elif tur == "SAKIN" and ifade(a) - ifade(b) > .25:
            eylem = "lets the face relax"
        elif tur in ("EVET", "HAYIR") and sure > .5:
            eylem = "nods" if tur == "EVET" else "shakes the head"
        elif tur == "KIRP":
            eylem = "blinks"
        elif tur == "TEKKIRP":
            eylem = f"winks with the {GOZ['left']}"
        elif tur.startswith("SALLA"):
            y, sallar = tur[-1], sure > .9
            kalkar = d[sira(ilk + .6 * f), EL[y]] - a[EL[y]] > .12
            bitis = f"side to side in wide, even swings until {(min(son, son_kare) - 1) / f:.1f}s"
            eylem = {(1, 1): f"raises the {YAN[y]} hand and waves it {bitis}", (1, 0): f"raises the {YAN[y]} hand",
                     (0, 1): f"waves the {YAN[y]} hand {bitis}"}.get((kalkar, sallar))
        elif tur == "FOTO" and (np.abs(a - b)[:3].max() > 8 or np.abs(a - b)[3:].max() > .15):
            eylem = "returns to the pose in the photo"
        if eylem:
            yield ilk, eylem


def elle_olaylar(d, adim, f):
    """Elle ya da canlı kayıtla yapılmış hareketleri eğrilerden okur: (ölçüm sırası, kanal, eylem)."""
    sallama = sorted([(*g, "nods") for g in salinimlar(d[:, DIKEY], 8, f / adim)]
                     + [(*g, "shakes the head") for g in salinimlar(d[:, YATAY], 8, f / adim)], key=lambda g: -g[2])
    kalan = []
    for i, j, _, eylem in sallama:      # aynı anda iki eksende de sallanıyorsa güçlü olanı yazılır
        if eylem == "nods" and np.ptp(d[i:j + 1, YATAY]) > 2 * np.ptp(d[i:j + 1, DIKEY]):
            continue                    # baş çok dönerken biraz inip kalkıyorsa sallanma değil dönüştür
        if all(j <= a or i >= b for a, b in kalan):
            kalan.append((i, j))
            yield i, "bas", eylem
    for i in yukselis(-d[:, ACI], 12, -14):
        if not any(a - 2 <= i <= b for a, b in kalan):
            yield i, "bas", "turns the head and looks straight into the camera"
    for i in yukselis(d[:, ACI], 12, 20):
        if not any(a - 2 <= i <= b for a, b in kalan):
            j = i + int(d[i:i + round(1.2 * f / adim) + 1, ACI].argmax())
            yana, dik = (d[j, YATAY] - d[i, YATAY] + 180) % 360 - 180, d[j, DIKEY] - d[i, DIKEY]
            yon = f"towards the {'right' if yana > 0 else 'left'} side of the picture" if abs(yana) >= abs(dik) else "up" if dik > 0 else "down"
            yield i, "bas", f"turns the head about {5 * round(max(abs(yana), abs(dik)) / 5)} degrees {yon}"
    for i in yukselis(d[:, GULUS], .3, .5):
        if d[i, GULUS] < .45:       # zaten gülen yüzün gülümsemesi biraz oynayınca yeniden gülmüş sayılmaz
            yield i, "yuz", "breaks into a warm smile showing the teeth"
    for i in yukselis(d[:, KAS], .4, .5):
        yield i, "yuz", "raises the eyebrows in surprise"
    for i in yukselis(d[:, AGIZ], .3, .35):
        yield i, "yuz", "opens the mouth"
    for sutun, oteki, yan in ((GOZ_L, GOZ_R, "left"), (GOZ_R, GOZ_L, "right")):
        for i in yukselis(d[:, sutun], .5, .7):
            bas = i + int((d[i:, sutun] > .7).argmax())
            acilan = np.flatnonzero(d[bas:, sutun] <= .7)
            son = bas + int(acilan[0]) if len(acilan) else len(d)
            if son - bas > 1 and d[bas:son, oteki].mean() < .4:     # iki göz birlikte ya da bir an kapanıyorsa sıradan kırpmadır
                yield i, "goz", f"winks with the {GOZ[yan]}"
    for y, sutun in EL.items():
        sallanan = salinimlar(d[:, sutun + 1], .025, f / adim)
        for i in yukselis(d[:, sutun], .12, -.2):
            g = next((g for g in sallanan if i - 2 <= g[0] <= i + 2 * f / adim), None)
            if g:
                sallanan.remove(g)
            yield i, "kol." + y, f"raises the {YAN[y]} hand" + (" and waves it" if g else "")
        for i, *_ in sallanan:
            if d[i, sutun] > -.25:
                yield i, "kol." + y, f"waves the {YAN[y]} hand"


def olaylar(sahne, kisiler):
    """(saniye, kişi, eylem) listesi."""
    f, (kareler, iz) = sahne.render.fps, izle(sahne, kisiler)
    ilk, adim, cikan = kareler[0], max(1, sahne.render.fps // 12), []
    sira = lambda kare: int(np.clip(round((kare - ilk) / adim), 0, len(kareler) - 1))
    for isk, ad in kisiler:
        d, hazir = iz[isk], [h for h in manken.hareketler(isk) if h[0] not in manken.VIDEO.values()]
        liste = list(hazir_olaylar(isk, d, sira, f, sahne.frame_end))
        for i, kanal, eylem in elle_olaylar(d, adim, f):
            kare = kareler[i]
            if not any(manken.KANAL[h[0]] in (kanal, "hepsi") and h[1] - .5 * f <= kare <= h[2] + .25 * f for h in hazir):
                liste.append((kare, eylem))
        cikan += [((kare - ilk) / f, ad, eylem) for kare, eylem in liste]
    return sorted(cikan)


def salinimlar(x, fark, hiz):
    """Değerin en az üç kez üst üste gidip geldiği yerler: [(başı, sonu, genliği)]. hiz: saniyedeki ölçüm sayısı."""
    uc, yon, dip, tepe = [0], 0, 0, 0
    for i in range(1, len(x)):
        if not yon:         # ilk gidiş, o ana kadarki en alçak ya da en yüksek yerden başlar
            dip, tepe = min(dip, i, key=x.__getitem__), max(tepe, i, key=x.__getitem__)
            uc = [tepe if dip == i else dip]
        e = x[i] - x[uc[-1]]
        if yon and e * yon >= 0:
            uc[-1] = i
        elif abs(e) >= fark:
            uc.append(i)
            yon = 1 if e > 0 else -1
    if len(uc) > 1:     # ilk gidişin başı, değerin yerinden oynadığı andır
        uc[0] = max(i for i in range(uc[1]) if abs(x[i] - x[uc[0]]) < .2 * fark)
    gruplar, grup = [], uc[:1]
    for a, b in zip(uc, uc[1:]):
        if b - a > .9 * hiz:
            gruplar.append(grup)
            grup = [b]
        else:
            grup.append(b)
    return [(g[0], g[-1], float(np.abs(np.diff(x[g])).mean() / fark)) for g in [*gruplar, grup] if len(g) > 3]


def yukselis(x, fark, esik):
    """Değerin en az 'fark' kadar artıp 'esik'i geçtiği hareketlerin başladığı yerler."""
    yer, dip, dip_i, tepe, hazir = [], x[0], 0, x[0], True
    for i, v in enumerate(x):
        if hazir:
            if v <= dip + .05 * fark:
                dip, dip_i = min(v, dip), i
            elif v - dip >= fark and v > esik:
                yer.append(dip_i)
                hazir, tepe = False, v
        else:
            tepe = max(tepe, v)
            if tepe - v >= .6 * fark:
                hazir, dip, dip_i = True, v, i
    return yer


def birlestir(liste, herkes):
    """Aynı anda aynı şeyi yapanları tek cümlede toplar."""
    grup = []
    for t, ad, eylem in liste:
        g = next((g for g in grup if g[2] == eylem and abs(g[0] - t) < .6 and ad not in g[1]), None)
        if g:
            g[1].append(ad)
        else:
            grup.append([t, [ad], eylem])
    cumle = []
    for t, adlar, eylem in grup:
        kim = "everyone" if len(adlar) == herkes > 1 else ", ".join(adlar[:-1]) + (" and " if adlar[1:] else "") + adlar[-1]
        if 1 < len(adlar) < herkes:
            kim += " each"
            eylem = re.sub(r"^(\w+?)s\b", lambda m: m[1], eylem).replace(" looks ", " look ").replace(" waves ", " wave ").replace(" opens ", " open ")
        cumle.append(f"{t:.1f}s: {kim} {eylem}.")
    return cumle


def yaz(sahne, omni=False, kenar=""):
    """omni: video düzenleme istemi yazar. kenar: karedeki siyah kenarların yeri, örneğin "left and right"."""
    simdi = sahne.frame_current
    kisiler = kisi_adlari(sahne)
    satirlar = birlestir(olaylar(sahne, kisiler), len(kisiler))
    sahne.frame_set(simdi)
    n = len(kisiler)
    sure = (sahne.frame_end - sahne.frame_start + 1) / sahne.render.fps
    metin = [
        "Animate the reference photo. Keep every face, hairstyle, outfit, the background, the lighting and the framing exactly as in the photo.",
        "Use the reference video only for body movement, head direction, facial expression, hand position and timing. "
        "Ignore its colours, materials and background."]
    kaynak = "reference"
    if omni:
        kaynak = "input"
        metin = [
            "Edit the input video so that it looks like the reference image has come to life. Replace each grey mannequin with the matching person "
            "from the reference image, and replace the empty dark backdrop with the location, lighting and colours of the reference image.",
            "Keep every face, hairstyle, outfit and carried object exactly as in the reference image; anyone else in that image stays in place. "
            "Keep the body movement, head direction, facial expression, hand position, timing, framing and camera of the input video exactly. "
            "Every motion keeps the size and speed it has in the input video: do not exaggerate, shorten, speed up or fade it."]
        if kenar:
            metin.append(f"The image and the video both have plain black bars at the {kenar} edges. Leave those bars plain black.")
    if n > 1:
        eslesme = "; ".join(f"the {SAYI[min(i, 8)]} mannequin from the left is {ad}" for i, (_, ad) in enumerate(kisiler, 1))
        metin.append(f"In the {kaynak} video, {eslesme}. Each person performs only the motion of their own mannequin.")
    else:
        metin.append(f"The grey mannequin in the {kaynak} video stands for the person in the photo.")
    if satirlar:
        metin.append("Timing: " + " ".join(satirlar))
    metin.append(f"Static camera, one continuous {round(sure, 1):g}-second shot, exactly {n} moving {'person' if n == 1 else 'people'}, natural skin and cloth motion. "
                 "No mannequin, grey figure, wireframe or ring ever appears.")
    return "\n".join(metin)
