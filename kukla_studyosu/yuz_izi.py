# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Videodan kare kare okunan baş yönü ve yüz ifadesini düzgün eğrilere çevirir (yalnız numpy, bpy yok).

Yüz ağı baş yaklaşık 45 dereceden çok dönünce kopar: önce doygunlaşır, sonra birkaç karede rastgele yönler verir.
Oralarda baş yönü gövde pozundan alınır; iki modelin arasındaki sabit fark, yüzün iyi göründüğü karelerden ölçülür.
"""

import numpy as np

import cozum

EN_HIZLI_DONUS = 600        # derece/saniye; bundan hızlı sıçrayan yön okuma hatasıdır
EN_COK_KOPUK = 35           # derece; gövde pozu komşu karelerden bundan çok ayrılıyorsa yanlıştır
EN_KISA_PARCA = .2          # saniye
YUZ_SINIRI = (35, 45)       # yana dönüş arttıkça yüz ağından gövde pozuna geçilen aralık (derece)
IFADE_SINIRI = 32           # bundan çok dönük yüzde gülümseme sönmüş, göz kapanmış sanılır: ifade okunmaz
KAS_ARALIGI = (.3, .85)     # kaş puanı gülerken de oynar: bundan küçük değişim sayılmaz
KAFA_EGIMI = cozum.don([-.05, 0, 0])     # yüz ağının düz duran başı, mankeninkine göre bu kadar öne eğiktir
GOZ_ARALIGI = (.25, .55)    # göz açıklığı / kişinin kendi açık gözü: altı kapalı, üstü açık


def aci(R):
    return np.degrees(np.linalg.norm(cozum.don_vektoru(R), axis=-1))


def yana(R):
    """Yüzün kameraya göre yana dönüşü (derece)."""
    return np.degrees(np.arctan2(-R[..., 0, 1], R[..., 1, 1]))


def yan_aci(F, iyi):
    """Güvenilir karelerde yüzün yana dönüşünün büyüklüğü; ötekilerde 0."""
    return np.where(iyi, np.abs(yana(np.where(iyi[:, None, None], F, np.eye(3)))), 0)


def dizi(okuma, ad):
    """Okumaların 'yuz' ya da 'poz' yönleri tek dizide; olmayan okuma nan'dır."""
    return np.array([np.full((3, 3), np.nan) if o[ad] is None else o[ad] for o in okuma])


def ortalama(R):
    """Bir dönüş kümesinin ortalaması."""
    return dik(np.sum(R, 0))


def dik(M):
    """En yakın dönüş matrisi (toplu çalışır)."""
    u, _, vt = np.linalg.svd(M)
    u[..., -1] *= np.sign(np.linalg.det(u @ vt))[..., None]
    return u @ vt


def guvenilir(R, dt):
    """Yüz ağının inanılır kareleri: sıçrama ya da boşlukla ayrılan kısa parçalar ve parçaların kopuş kareleri atılır."""
    parcalar, iyi = [], np.zeros(len(R), bool)
    for i in np.flatnonzero(~np.isnan(R[:, 0, 0])):
        if parcalar and parcalar[-1][-1] == i - 1 and aci(R[i - 1].T @ R[i]) <= EN_HIZLI_DONUS * dt:
            parcalar[-1].append(i)
        else:
            parcalar.append([i])
    for p in [p for p in parcalar if len(p) * dt >= EN_KISA_PARCA] or sorted(parcalar, key=len)[-1:]:
        ilk, son = p[0], p[-1]
        if len(p) > 3:
            ilk, son = ilk + (ilk > 0), son - (son < len(R) - 1)
        iyi[ilk:son + 1] = True
    return iyi


def tutarli(P, dt):
    """Gövde pozunun saniyenin sekizde biri içindeki komşularından kopuk okumalarını atar."""
    P, var = P.copy(), np.flatnonzero(~np.isnan(P[:, 0, 0]))
    kopuk = []
    for i in var:
        yakin = P[var[np.abs(var - i) * dt < .13]]
        fark = aci(yakin[:, None].swapaxes(-1, -2) @ yakin[None])
        orta = yakin[fark.sum(1).argmin()]
        if len(yakin) > 2 and aci(orta.T @ P[i]) > EN_COK_KOPUK:
            kopuk.append(i)
    P[kopuk] = np.nan
    return P


def bas_yonleri(F, P, iyi, dt):
    """Yüz ağı (F) ile gövde pozunu (P) birleştirir; ikisinin de olmadığı kareler nan kalır."""
    P = tutarli(P, dt)
    var, yan = ~np.isnan(P[:, 0, 0]), yan_aci(F, iyi)
    ortak = iyi & var & (yan < 30)
    ortak = ortak if ortak.any() else iyi & var
    if ortak.any():
        P = P @ ortalama(P[ortak].swapaxes(1, 2) @ F[ortak])
    R = np.where(iyi[:, None, None], F, P)
    for i in np.flatnonzero(iyi & var & (yan > YUZ_SINIRI[0])):
        R[i] = F[i] @ cozum.kismi(F[i].T @ P[i], min(1, (yan[i] - YUZ_SINIRI[0]) / (YUZ_SINIRI[1] - YUZ_SINIRI[0])))
    return R


def doldur(x, var):
    """Okunmayan karelere komşularının arasını yazar; baştaki ve sondaki boşlukta en yakın değer kalır."""
    i = np.arange(len(x))
    return np.stack([np.interp(i, i[var], s[var]) for s in x.reshape(len(x), -1).T], 1).reshape(x.shape)


def yumusat(t, x, genislik, hedef):
    """Her hedef anında çevredeki karelere ağırlıklı bir parabol oturtur: titremeyi alır, hareketin tepesini törpülemez."""
    x, cikan = np.asarray(x, float), []
    duz = x.reshape(len(x), -1)
    genislik = np.maximum(np.interp(hedef, t, np.broadcast_to(genislik, t.shape)), .8 * (t[1] - t[0]))
    for h, g in zip(hedef, genislik):
        d = (t - h) / g
        yakin = np.abs(d) < 3.5
        d, w = d[yakin], np.exp(-.5 * d[yakin] ** 2)[:, None]
        cikan.append(np.linalg.lstsq(np.stack([np.ones_like(d), d, d * d], 1) * w, duz[yakin] * w, rcond=None)[0][0])
    return np.array(cikan).reshape(len(hedef), *x.shape[1:])


def goz_acikligi(n):
    """Sol ve sağ gözün kapak aralığı / eni. Yüz dönünce bozulmasın diye üç boyutlu ölçülür."""
    en = lambda a, b: np.linalg.norm(n[a] - n[b])
    return [(en(386, 374) + en(385, 380)) / 2 / en(263, 362), (en(159, 145) + en(158, 153)) / 2 / en(33, 133)]


def egriler(okuma, video_fps, fps, adet):
    """Okunan karelerden sahnenin kare hızında en çok 'adet' karelik eğriler.

    okuma: kare başına {"yuz": 3x3 ya da None, "ifade": {...}, "goz": [sol, sağ], "poz": 3x3 ya da None}
    """
    n, dt = len(okuma), 1 / video_fps
    F, P, t = dizi(okuma, "yuz"), dizi(okuma, "poz"), np.arange(n) * dt
    hedef = np.arange(min(adet, int(t[-1] * fps + 1e-6) + 1)) / fps
    iyi = guvenilir(F, dt)
    R = bas_yonleri(F, P, iyi, dt)
    var = ~np.isnan(R[:, 0, 0])
    bas = dik(yumusat(t, doldur(R, var), np.where(iyi, .045, .09), hedef)) @ KAFA_EGIMI

    acik = iyi & (yan_aci(F, iyi) < IFADE_SINIRI)
    acik = acik if acik.any() else iyi
    ifade = [cozum.ifade({"yuz": o}) if a else None for o, a in zip(okuma, acik)]
    al = lambda ad, var=acik: doldur(np.array([i[ad] if i else 0. for i in ifade]), var)
    goz = np.array([o["goz"] if a else (0., 0.) for o, a in zip(okuma, acik)])
    kendi = np.clip(np.percentile(goz[acik], 75, axis=0), .15, .6)
    kapali = 1 - np.clip((goz / kendi - GOZ_ARALIGI[0]) / (GOZ_ARALIGI[1] - GOZ_ARALIGI[0]), 0, 1)
    fark = np.clip((kapali[:, ::-1] - kapali - .4) / .3, 0, 1)
    kapali = kapali * (1 - .8 * fark)       # tek göz kırpılırken öteki de kısılır: mankende hangisinin kırpıldığı belli olsun
    kapali[~acik] = 0       # görünmeyen göz açık sayılır: yarım kalan kırpma dönüş boyunca sürmesin
    bakan = acik & (kapali.max(1) < .4)     # kapanan kapak, aşağı bakış sanılır
    yuz = {}
    for ad in ("gulumseme", "agiz_ac", "dis_goster", "dudak_buz", "kas_kaldir", "kas_cat", "uzgun"):
        x = al(ad)
        if ad.startswith("kas_"):           # kaşın duruşu kişiden kişiye değişir: kendi dinlenme hâline göre ölçülür
            dip = np.percentile(x[acik], 20)
            x = np.clip((x - dip - KAS_ARALIGI[0]) / (KAS_ARALIGI[1] - KAS_ARALIGI[0]), 0, 1)
        yuz[ad] = np.clip(yumusat(t, x, .04, hedef), 0, 1)
    for i, ad in enumerate(("goz_kapat_L", "goz_kapat_R")):
        yuz[ad] = np.clip(yumusat(t, kapali[:, i], .025, hedef), 0, 1)
    for ad in ("bakis_x", "bakis_y"):
        yuz[ad] = yumusat(t, al(ad, bakan if bakan.any() else acik), .06, hedef)
    return {"bas": bas, "yuz": yuz, "gorulen": float(iyi.mean()), "tahmin": float((~var).mean())}
