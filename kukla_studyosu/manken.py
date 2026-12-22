# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Mankenin sahneye eklenmesi, fotoğraftaki kişiye oturtulması ve hazır hareketler."""

import json
import math
import random
from pathlib import Path

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Quaternion, Vector

from . import cozum

VARLIK = Path(__file__).parent / "varlik" / "kukla.blend"
KOLEKSIYON = "Kuklalar"
YANLAR = (".L", ".R")
ON, YUKARI = Vector((0, -1, 0)), Vector((0, 0, 1))
DENETIMLER = ("K_kok", "K_govde", "K_bas", "K_el.L", "K_el.R", "K_dirsek.L", "K_dirsek.R", "K_ayak.L", "K_ayak.R",
              "K_diz.L", "K_diz.R")

# Hazır hareketin hangi denetimleri oynattığı. Aynı kanaldaki yeni hareket, süren eskisini keser.
KANAL = {"KAMERA": "bas", "EVET": "bas", "HAYIR": "bas", "SALLA_L": "kol.L", "SALLA_R": "kol.R", "GULUMSE": "yuz", "SASIR": "yuz",
         "SAKIN": "yuz", "KIRP": "goz", "TEKKIRP": "goz", "FOTO": "hepsi"}
VIDEO = {k: f"VIDEO.{k}" for k in ("bas", "yuz", "goz")}     # videodan aktarılan hareketin kaydı; istemde adıyla anılmaz
KANAL.update({ad: k for k, ad in VIDEO.items()})
BAS_SALLA = {"EVET": ((1, 0, 0), 13), "HAYIR": ((0, 1, 0), 16)}
YUZ = ("gulumseme", "dis_goster", "agiz_ac", "dudak_buz", "kas_kaldir", "kas_cat", "uzgun", "goz_kis")
GOZ = ("goz_kapat_L", "goz_kapat_R")
EN_COK_BAS, EN_HIZLI_BAS = math.radians(80), math.radians(600)      # boynun dönebildiği açı; saniyedeki en hızlı dönüş
IFADE = {"GULUMSE": {**dict.fromkeys(YUZ, 0), "gulumseme": .85, "dis_goster": .55, "goz_kis": .25},
         "SASIR": {**dict.fromkeys(YUZ, 0), "kas_kaldir": 1, "agiz_ac": .45},
         "SAKIN": dict.fromkeys((*YUZ, *GOZ, "bakis_x", "bakis_y"), 0)}


# ------------------------------------------------------------------ sahne
def kuklalar(sahne):
    k = sahne.collection.children.get(KOLEKSIYON)
    return sorted((o for o in k.all_objects if saglam(o)), key=lambda o: o.name) if k else []


def saglam(o):
    """Gövdesi yerinde bir manken mi? (Shift+D ile çoğaltılan iskeletin gövdesi olmaz.)"""
    return o.type == "ARMATURE" and "olcut" in o and any(c.type == "MESH" and "tel" not in c for c in o.children)


def govde(isk):
    return next(o for o in isk.children if o.type == "MESH" and "tel" not in o)


def parmaklar(isk):
    return [b.name for b in isk.pose.bones if b.name.startswith(tuple(cozum.PARMAK))]


def sahipsizler(sahne):
    """İskeleti silinmiş manken gövdeleri ve telleri."""
    k = sahne.collection.children.get(KOLEKSIYON)
    return [o for o in k.all_objects if o.type == "MESH" and o.parent is None
            and ("tel" in o or (o.data.shape_keys and "kadin" in o.data.shape_keys.key_blocks))] if k else []


def sahipsizleri_sil(sahne):
    for o in sahipsizler(sahne):
        veri = o.data
        bpy.data.objects.remove(o)
        if not veri.users:
            bpy.data.meshes.remove(veri)


def ekle(sahne, ad):
    """Varlık dosyasından bağımsız bir manken kopyası ekler."""
    kok = sahne.collection.children.get(KOLEKSIYON)
    if not kok:
        kok = bpy.data.collections.get(KOLEKSIYON) or bpy.data.collections.new(KOLEKSIYON)
        sahne.collection.children.link(kok)
    with bpy.data.libraries.load(str(VARLIK)) as (_, hedef):
        hedef.collections = ["Kukla"]
    paket = hedef.collections[0]
    isk = next(o for o in paket.objects if o.type == "ARMATURE")
    for o in list(paket.objects):
        kok.objects.link(o)
    bpy.data.collections.remove(paket)
    isk.name = isk.data.name = ad
    g = govde(isk)
    g.name = g.data.name = ad + " gövde"
    next(o for o in isk.children if "tel" in o).name = ad + " tel"
    kameraya_bagla(isk, sahne.camera)
    return isk


def kameraya_bagla(isk, kamera):
    isk.pose.bones["H_bas"].constraints["Kameraya don"].target = kamera


def sil(isk):
    for o in [*isk.children, isk]:
        veri, eylem = o.data, o.animation_data and o.animation_data.action
        bpy.data.objects.remove(o)
        if not veri.users:
            (bpy.data.meshes if isinstance(veri, bpy.types.Mesh) else bpy.data.armatures).remove(veri)
        if eylem and not eylem.users:
            bpy.data.actions.remove(eylem)


def iskelet(isk):
    kemik = isk.data.bones
    e = {b.name: b.head_local for b in kemik}
    e.update({b.name + "_uc": b.tail_local for b in kemik if b.name[-3:] in ("3.L", "3.R")})
    return cozum.Iskelet(e, {k: list(v) for k, v in isk["olcut"].items()})


# ------------------------------------------------------------------ duruş yazma
def fark_yaz(isk, ad, M, Mp):
    """Kemiğe, iskelet uzayında dinlenmeden M kadar farklı duruş verir (Mp: ebeveynin farkı)."""
    r = isk.data.bones[ad].matrix_local
    isk.pose.bones[ad].matrix_basis = r.inverted() @ Mp.inverted() @ M @ r


def fark_oku(isk, ad):
    b = isk.pose.bones[ad]
    return b.matrix @ b.bone.matrix_local.inverted()


def foto_uzayi(kamera):
    """Çözücünün eksenlerinden (+Y'ye bakan kamera) sahneye geçiş."""
    return kamera.matrix_world.normalized() @ Matrix.Rotation(math.radians(-90), 4, "X")


def gevsek_parmak(isk, y):
    """Fotoğrafta görülemeyen ele doğal, hafif kıvrık parmaklar verir."""
    for i, ad in enumerate(("isaret", "orta", "yuzuk", "serce")):
        for k, aci in enumerate((12 + 4 * i, 22 + 3 * i, 12)):
            isk.pose.bones[f"{ad}{k + 1}{y}"].matrix_basis = Matrix.Rotation(math.radians(aci), 4, "X")
    for k in (2, 3):
        isk.pose.bones[f"basparmak{k}{y}"].matrix_basis = Matrix.Rotation(math.radians(12), 4, "X")


def uygula(isk, kamera, s, kisi):
    """cozum.coz sonucunu mankene işler."""
    olcu = iskelet(isk)
    K, o = foto_uzayi(kamera), s["olcek"]
    K3 = K.to_3x3()
    kemik = isk.data.bones
    don = lambda R: K3 @ Matrix(np.asarray(R).tolist())
    nokta = lambda ad: K @ Vector(s["nokta"][ad])

    Rk = don(s["Rk"])
    sol = Rk.col[0]
    yaw = Matrix.Rotation(math.atan2(sol.y, sol.x), 3, "Z")
    kalca = kemik["K_kok"].head_local
    isk.matrix_world = Matrix.LocRotScale(nokta("kalca") - yaw @ kalca * o, yaw, Vector((o,) * 3))
    ters = isk.matrix_world.inverted()

    def fark(ad, konum, R):
        return ters @ Matrix.Translation(konum) @ (R.to_4x4() @ Matrix.Scale(o, 4)) @ Matrix.Translation(-kemik[ad].head_local)

    kok = fark("K_kok", nokta("kalca"), Rk)
    gogus = fark("omurga3", nokta("omurga3"), don(s["Rgogus"]))
    fark_yaz(isk, "K_kok", kok, Matrix())
    fark_yaz(isk, "K_govde", fark("K_govde", nokta("kalca"), don(s["Rgogus"])), kok)
    fark_yaz(isk, "K_bas", fark("K_bas", nokta("boyun"), don(s["Rb"])), gogus)
    isk.pose.bones["K_bas"].scale = (s["bas_olcek"],) * 3

    for y in YANLAR:
        R, parmaklar = cozum.el_duzeni(kisi, olcu, s, y)
        el = fark("K_el" + y, nokta("el" + y), don(R))
        fark_yaz(isk, "K_el" + y, el, gogus)
        if not parmaklar:
            gevsek_parmak(isk, y)
        for ad, Rp in parmaklar.items():
            b = kemik[ad]
            onceki = parmaklar.get(b.parent.name, R)
            r = b.matrix_local.to_3x3()
            isk.pose.bones[ad].matrix_basis = (r.inverted() @ Matrix((np.asarray(onceki).T @ Rp).tolist()) @ r).to_4x4()
        ayak = np.asarray(cozum.en_kisa(s["Rk"] @ (olcu.e["ayak" + y] - olcu.e["baldir" + y]), s["yon"]["baldir" + y])) @ s["Rk"]
        fark_yaz(isk, "K_ayak" + y, fark("K_ayak" + y, nokta("ayak" + y), don(ayak)), kok)
        for ust, alt, uc, pol, ebeveyn, Rust, varsayilan in (
                ("ustkol", "onkol", "el", "K_dirsek", gogus, s["Rgogus"], (0, .6, -.8)),
                ("uyluk", "baldir", "ayak", "K_diz", kok, s["Rk"], (0, -1, 0))):
            a, m, c = (np.asarray(s["nokta"][k + y]) for k in (ust, alt, uc))
            eks = cozum.birim(c - a)
            disa = (m - a) - eks * ((m - a) @ eks)
            pay = np.clip((np.linalg.norm(disa) / (np.linalg.norm(m - a) + 1e-9) - .05) / .15, 0, 1)
            yedek = Rust @ np.array(varsayilan, float)
            yedek = cozum.birim(yedek - eks * (yedek @ eks))
            yon = cozum.birim(cozum.birim(disa) * pay + yedek * (1 - pay))
            uzak = (kemik[pol + y].head_local - kemik[alt + y].head_local).length * o
            fark_yaz(isk, pol + y, ters @ Matrix.Translation(K @ Vector(m + yon * uzak)) @ Matrix.Scale(o, 4)
                     @ Matrix.Translation(-kemik[pol + y].head_local), ebeveyn)
            b = isk.pose.bones[pol + y]
            b.rotation_quaternion, b.scale = (1, 0, 0, 0), (1, 1, 1)
    for ad, deger in cozum.ifade(kisi).items():
        isk.pose.bones["K_bas"][ad] = deger
    isk.update_tag()


# ------------------------------------------------------------------ anahtar kareler
def yollar(b):
    yol = [] if b.name.startswith("K_bas") else ["location"]
    if not b.name.startswith(("K_dirsek", "K_diz")):
        yol.append("rotation_quaternion")
    return yol + [f'["{k}"]' for k in b.keys() if isinstance(b[k], float)]


def anahtarla(isk, kare, kemikler=DENETIMLER):
    """Denetimlerin şu anki hâlini anahtar kare olarak yazar."""
    for ad in kemikler:
        b, parmak = isk.pose.bones[ad], ad.startswith(tuple(cozum.PARMAK))
        for yol in ["rotation_quaternion"] if parmak else yollar(b):
            b.keyframe_insert(yol, frame=kare, group="Parmaklar" if parmak else ad)


def egriler(isk):
    """Mankenin eylemindeki bütün F-eğrileri (katmanlı eylemlerde de)."""
    v = isk.animation_data
    if not v or not v.action:
        return []
    return [fc for k in v.action.layers for st in k.strips for b in st.channelbags if b.slot == v.action_slot for fc in b.fcurves]


def kanal_egrileri(isk, kanal):
    def uyar(yol):
        if yol.endswith('["sabit"]'):       # elin nereye bağlı olduğu harekete dahil değil
            return False
        if kanal == "hepsi":
            return True
        if kanal == "bas":
            return yol.endswith(('"K_bas"].rotation_quaternion', '"K_govde"].rotation_quaternion', '["bakis_x"]', '["bakis_y"]'))
        if kanal in ("yuz", "goz"):
            return yol.endswith(tuple(f'["{k}"]' for k in (YUZ if kanal == "yuz" else GOZ)))
        return kanal[-2:] + '"]' in yol and yol.startswith(tuple(f'pose.bones["{k}' for k in ("K_el", "K_dirsek", *cozum.PARMAK)))

    return [fc for fc in egriler(isk) if uyar(fc.data_path)]


def anahtar_sil(fc, ilk, son):
    """ilk'ten sonraki, son dahil anahtarları siler."""
    for p in reversed([p for p in fc.keyframe_points if ilk < p.co.x <= son]):
        fc.keyframe_points.remove(p, fast=True)
    fc.update()


# Eklenen hazır hareketlerin kaydı: [tür, ilk kare, son kare]. İstem metni ve üst üste binen hareketler buna bakar.
def hareketler(isk):
    """Anahtarları hâlâ duran hazır hareketler."""
    return [h for h in json.loads(isk.get("hareketler", "[]"))
            if any(h[1] < p.co.x <= h[2] for fc in kanal_egrileri(isk, KANAL[h[0]]) for p in fc.keyframe_points)]


def hareketleri_yaz(isk, liste):
    isk["hareketler"] = json.dumps(sorted(liste, key=lambda h: h[1]))


def cakisanlar(isk, kanal, kare, son):
    return [h for h in hareketler(isk) if (kanal == "hepsi" or KANAL[h[0]] in (kanal, "hepsi")) and h[1] <= son and h[2] > kare]


def yer_ac(isk, kanal, kare, son, govde=True, video=True):
    """Yeni harekete yer açar: denetimler 'kare'deki hâlinde kalır, süren hareketlerin gerisi silinir.

    govde=False: baş kanalında gövdenin anahtarlarına dokunulmaz. video=False: videodan aktarılan hareket sonradan sürer.
    Bu kareden sonra başlayıp da tümüyle silinen hareketleri döndürür.
    """
    kesilen = [h for h in cakisanlar(isk, kanal, kare, son) if video or h[0] not in VIDEO.values()]
    for fc in kanal_egrileri(isk, kanal):
        govdede = '"K_govde"' in fc.data_path
        if govdede and not govde:
            continue
        deger = fc.evaluate(kare)       # videodan aktarılan hareket gövdeyi çevirmez: onun gerisindeki gövde anahtarları kalır
        anahtar_sil(fc, kare, max([son, *(h[2] for h in kesilen if not (govdede and h[0] in VIDEO.values()))]))
        fc.keyframe_points.insert(kare, deger)
    hareketleri_yaz(isk, [h for h in hareketler(isk) if h not in kesilen] + [[h[0], h[1], kare] for h in kesilen if h[1] < kare])
    return [h for h in kesilen if h[1] >= kare]


def zamani_olcekle(isk, oran):
    """Kare hızı değişince hareketler aynı saniyede kalsın diye anahtarları kaydırır."""
    yeni = lambda x: 1 + (x - 1) * oran
    for fc in egriler(isk):
        for p in fc.keyframe_points:
            p.handle_left.x, p.co.x, p.handle_right.x = yeni(p.handle_left.x), yeni(p.co.x), yeni(p.handle_right.x)
        fc.update()
        for m in fc.modifiers:
            if m.type == "FNGENERATOR":
                m.phase_multiplier /= oran
                m.phase_offset = -m.phase_multiplier
    if "hareketler" in isk:
        hareketleri_yaz(isk, [[h[0], round(yeni(h[1])), round(yeni(h[2]))] for h in json.loads(isk["hareketler"])])


def kaydirac(isk, kare, **deger):
    b = isk.pose.bones["K_bas"]
    for ad, d in deger.items():
        b[ad] = float(d)
        b.keyframe_insert(f'["{ad}"]', frame=kare, group="K_bas")


def kare_oku(sahne, kare):
    sahne.frame_set(kare)


def ayni_yon(q, onceki):
    """q ile -q aynı dönüştür; ara karelerde baş ters taraftan dolanmasın diye öncekine yakın olanı seçer."""
    return -q if q.dot(onceki) < 0 else q


def bas_farki(isk, on, yukari=YUKARI):
    """Yüzü 'on' yönüne (iskelet uzayı) çeviren baş yönelimi."""
    y = -on.normalized()
    x = y.cross(yukari).normalized()
    return Matrix((x, y, x.cross(y))).transposed()


def bas_dondur(isk, R, gogus):
    r = isk.data.bones["K_bas"].matrix_local.to_3x3()
    q = (r.inverted() @ gogus.inverted() @ R @ r).to_quaternion()
    b = isk.pose.bones["K_bas"]
    b.rotation_quaternion = ayni_yon(q, b.rotation_quaternion)


def goz_yeri(isk):
    """İki gözün ortası (dünya)."""
    return isk.matrix_world @ ((isk.pose.bones["goz.L"].head + isk.pose.bones["goz.R"].head) * .5)


def kameraya_bak(sahne, isk, kare, sure):
    """Başı (gerekirse gövdeyi de) kameraya çevirir."""
    kare_oku(sahne, kare)
    anahtarla(isk, kare, ("K_bas", "K_govde"))
    P = isk.pose.bones
    goz = goz_yeri(isk)
    on = (isk.matrix_world.inverted().to_3x3() @ (sahne.camera.matrix_world.translation - goz)).normalized()
    gogus = fark_oku(isk, "omurga3").to_3x3().normalized()
    kok = fark_oku(isk, "K_kok").to_3x3().normalized()
    g_on = gogus @ ON
    aci = math.atan2(g_on.cross(on).z, g_on.xy.dot(on.xy))
    if abs(aci) > math.radians(50):  # boyun tek başına yetmez: gövde kalan kısmı döner
        ek = Matrix.Rotation(math.copysign(min(abs(aci) - math.radians(50), math.radians(40)), aci), 3, "Z")
        r = isk.data.bones["K_govde"].matrix_local.to_3x3()
        gogus = ek @ gogus
        q = (r.inverted() @ kok.inverted() @ gogus @ r).to_quaternion()
        P["K_govde"].rotation_quaternion = ayni_yon(q, P["K_govde"].rotation_quaternion)
    # yukarı-aşağı bakışın yarısını gözler üstlenir; baş fazla eğilince yüz sert görünür
    bas_on = Vector((on.x, on.y, on.z * .5)).normalized()
    v = gogus.transposed() @ bas_on
    donus = math.atan2(v.x, -v.y)
    if abs(donus) > math.radians(70):   # sırtı dönük kişide baş omuzdan geriye dönmesin
        sinir, yatay = math.copysign(math.radians(70), donus), math.hypot(v.x, v.y)
        bas_on = gogus @ Vector((math.sin(sinir) * yatay, -math.cos(sinir) * yatay, v.z))
    goz_y = max(-20, min(20, math.degrees(math.asin(on.z) - math.asin(bas_on.z))))
    bas_dondur(isk, bas_farki(isk, bas_on, (YUKARI * 3 + fark_oku(isk, "bas").to_3x3() @ YUKARI).normalized()), gogus)
    anahtarla(isk, kare + sure, ("K_govde",))
    P["K_bas"].keyframe_insert("rotation_quaternion", frame=kare + sure, group="K_bas")
    kaydirac(isk, kare + sure, bakis_x=0, bakis_y=goz_y)
    return kare + sure


def ifade_ver(sahne, isk, kare, sure, hedef):
    yer_ac(isk, "yuz", kare, kare + sure)
    kare_oku(sahne, kare)
    b = isk.pose.bones["K_bas"]
    kaydirac(isk, kare, **{k: b[k] for k in hedef})
    kaydirac(isk, kare + sure, **hedef)
    return kare + sure


def goz_kirp(sahne, isk, kare, fps, gozler="LR"):
    kare_oku(sahne, kare)
    b, n = isk.pose.bones["K_bas"], max(2, round(.1 * fps))
    tut = n if len(gozler) == 2 else round(.35 * fps)
    son = kare + tut + round(1.5 * n)
    ilk, bitis, acik = max(sahne.frame_start, kare - 2 * n), son + 2 * n, {}
    for ad in (f"goz_kapat_{g}" for g in gozler):
        fc = next((fc for fc in egriler(isk) if fc.data_path.endswith(f'["{ad}"]')), None)
        # yakındaki başka bir kırpmanın ortasına denk gelirse kapalı göz "açık" sanılmasın
        acik[ad] = min(fc.evaluate(k) for k in range(ilk, bitis + 1)) if fc else b[ad]
        if fc:
            anahtar_sil(fc, ilk, bitis)
    for k, deger in ((kare, acik), (kare + n, dict.fromkeys(acik, 1)), (kare + tut, dict.fromkeys(acik, 1)), (son, acik)):
        kaydirac(isk, k, **deger)
    return son


def bas_salla(sahne, isk, kare, fps, eksen, derece, tekrar=2):
    """Evet (X ekseni) ya da hayır (Y ekseni) hareketi; başın o sırada yaptığı dönüşün üstüne biner."""
    b, adim = isk.pose.bones["K_bas"], max(3, round(.2 * fps))
    aci = [0] + [a for _ in range(tekrar) for a in ((1, -.35) if eksen[0] else (1, -1))] + [0, 0]
    son = kare + (len(aci) - 2) * adim
    if any(h[0] in BAS_SALLA for h in cakisanlar(isk, "bas", kare, son)):
        yer_ac(isk, "bas", kare, son, video=False)
    kare_oku(sahne, kare)
    b.keyframe_insert("rotation_quaternion", frame=kare, group="K_bas")
    egri = sorted((fc for fc in egriler(isk) if fc.data_path.endswith('"K_bas"].rotation_quaternion')), key=lambda fc: fc.array_index)
    sik = sum(kare < p.co.x <= son for p in egri[0].keyframe_points) > (son - kare) // 2     # canlı kayıt ya da videodan
    kareler = sorted({*range(kare, son + 1, 1 if sik else max(1, adim // 3)), *range(kare, son + 1, adim)})
    temel = [Quaternion([fc.evaluate(k) for fc in egri]).normalized() for k in kareler]
    for fc in egri:         # arada kalan eski anahtar başı sallanmadığı yere çekip titretir
        anahtar_sil(fc, kare, son)
    onceki = temel[0]
    for k, q in zip(kareler, temel):
        i, x = divmod((k - kare) / adim, 1)
        a = aci[int(i)] + (aci[int(i) + 1] - aci[int(i)]) * (.5 - .5 * math.cos(math.pi * x))
        onceki = b.rotation_quaternion = ayni_yon(q @ Quaternion(eksen, math.radians(derece * a)), onceki)
        b.keyframe_insert("rotation_quaternion", frame=k, group="K_bas")
    return son


def kol_gotur(sahne, isk, y, kare, son, bas, hedef):
    """Eli omzun çevresinde bir yay üzerinde taşır; düz çizgide giderse el omza değer, dirsek bir karede ters döner.

    bas, hedef: (el konumu, el dönüşü, dirsek konumu), kemiklerin kendi kanallarında. Hesap göğse bağlı eksenlerde
    yapılır; bu sırada gövde de dönebilir.
    """
    P, kemik = isk.pose.bones, isk.data.bones
    el, dirsek, omuz = P["K_el" + y], P["K_dirsek" + y], kemik["ustkol" + y].head_local
    r_el = fark_oku(isk, "omurga3").inverted() @ P["E_el" + y].matrix @ kemik["E_el" + y].matrix_local.inverted() @ kemik["K_el" + y].matrix_local
    r_dirsek = kemik["K_dirsek" + y].matrix_local
    s = 1 if y == ".L" else -1
    v0, v1 = (r_el @ Vector(k[0]) - omuz for k in (bas, hedef))
    p0, p1 = (r_dirsek @ Vector(k[2]) - omuz for k in (bas, hedef))
    q0, ara, disari = Quaternion(bas[1]), Vector((.55 * s, -.75, -.15)), Vector((s, .4, -.6))
    q1 = ayni_yon(Quaternion(hedef[1]), q0)

    def an(u):
        yon = (v0.normalized() * (1 - u) ** 2 + ara * u * (1 - u) + v1.normalized() * u * u).normalized()
        dik = [(v - yon * v.dot(yon)) for v in (p0, p1)]
        a, b = ((v if v.length > 1e-3 else disari - yon * disari.dot(yon)).normalized() for v in dik)
        return yon, a, math.atan2(yon.dot(a.cross(b)), a.dot(b))

    yon, a, aci = an(.5)
    ters = abs(aci) > 2 and (Quaternion(yon, aci / 2) @ a).dot(disari) < 0     # dirsek öbür yandan dolaşsın
    isaret = math.copysign(1, aci)
    adim = max(1, round(sahne.render.fps / 15))
    for k in (*range(kare + adim, son - adim // 2, adim), son):
        x = (k - kare) / (son - kare)
        u = x * x * (3 - 2 * x)
        yon, a, aci = an(u)
        if abs(aci) > 2 and math.copysign(1, aci) != isaret:    # yarım dönüşün iki yanında işaret atlamasın
            aci += isaret * 2 * math.pi
        aci -= isaret * 2 * math.pi * ters
        uzunluk = v0.length * (1 - u) + v1.length * u
        el.location = r_el.inverted() @ (omuz + yon * uzunluk)
        el.rotation_quaternion = q0.slerp(q1, u)
        dirsek.location = r_dirsek.inverted() @ (omuz + yon * uzunluk * .5 + Quaternion(yon, aci * u) @ a * .5)
        if k == son:
            el.location, el.rotation_quaternion, dirsek.location = hedef[0], q1, hedef[2]
        el.keyframe_insert("location", frame=k, group=el.name)
        el.keyframe_insert("rotation_quaternion", frame=k, group=el.name)
        dirsek.keyframe_insert("location", frame=k, group=dirsek.name)


def kol_durumu(isk, y):
    P = isk.pose.bones
    return P["K_el" + y].location.copy(), P["K_el" + y].rotation_quaternion.copy(), P["K_dirsek" + y].location.copy()


def el_salla(sahne, isk, kare, fps, yan, tekrar=3):
    """Eli başın yanına kaldırır, avucu kameraya döndürüp sallar."""
    kalk, sallan = round(.55 * fps), max(4, round(.22 * fps))
    son = kare + kalk + 2 * tekrar * sallan
    yer_ac(isk, "kol." + yan, kare, son)
    kare_oku(sahne, kare)
    P, y = isk.pose.bones, "." + yan
    el, dirsek = P["K_el" + y], P["K_dirsek" + y]
    parmak = [b for b in P if b.name.startswith(tuple(cozum.PARMAK)) and b.name.endswith(y)]
    anahtarla(isk, kare, ("K_el" + y, "K_dirsek" + y))
    for b in parmak:
        b.keyframe_insert("rotation_quaternion", frame=kare, group="Parmaklar")
    basta = kol_durumu(isk, y)
    gogus = fark_oku(isk, "omurga3")
    omuz = P["ustkol" + y].head
    s = 1 if yan == "L" else -1
    dunya_ters = isk.matrix_world.inverted()
    on = (dunya_ters @ sahne.camera.matrix_world.translation - omuz).normalized()
    disa = (gogus.to_3x3().normalized() @ Vector((s, 0, 0)))
    disa = (disa - on * disa.dot(on) * .7).normalized()
    boy = isk.data.bones["ustkol" + y].length + isk.data.bones["onkol" + y].length
    kemik = isk.data.bones
    yer = lambda ad: np.array(kemik[ad + y].head_local)
    dinlenme = Matrix(cozum.cerceve(yer("orta1") - yer("el"), yer("isaret1") - yer("serce1")).tolist())
    cizelge, kamera = bpy.context.evaluated_depsgraph_get(), sahne.camera.matrix_world.translation

    def el_yeri(acik, yuksek):
        return omuz + disa * boy * acik + on * boy * (.22 + .4 * max(0, .42 - acik)) + YUKARI * boy * yuksek

    def tasma(yer):         # sallanan elin iki ucundan kadraj dışına en çok taşanı
        x = [world_to_camera_view(sahne, sahne.camera, isk.matrix_world @ (el_yeri(*yer) + YUKARI * boy * .2 + disa * boy * k)).x
             for k in (-.16, .42 if yer[0] > .3 else .28)]
        return max(0, .02 - min(x), max(x) - .98)

    def acikta(yer):        # önünde başka manken yok
        el_ = isk.matrix_world @ (el_yeri(*yer) + YUKARI * boy * .2)
        carpti, nokta, _, _, nesne, _ = sahne.ray_cast(cizelge, kamera, (el_ - kamera).normalized(), distance=(el_ - kamera).length)
        return not carpti or nesne.parent is None or nesne.parent.name == isk.name

    # başın yanı kadraja sığmıyorsa el, yüzü kapatmadan omzun önünde sallanır
    yerler = ((.42, .18), (.36, .18), (.3, .18), (.25, .18), (.12, -.1), (0, -.1), (-.12, -.1), (-.25, -.1), (-.38, -.1))
    sigan = [k for k in yerler if not tasma(k)] or [min(yerler, key=tasma)]
    acik, yuksek = next((k for k in sigan if acikta(k)), sigan[0])

    def duruma_getir(egim):
        kol = (YUKARI * math.cos(egim) + disa * math.sin(egim)).normalized()
        konum = el_yeri(acik, yuksek) + (kol - YUKARI) * boy * (.42 if acik > .3 else .25)
        # parmaklar yukarı, başparmak gövdeye doğru: avuç kameraya bakar
        R = Matrix(cozum.cerceve(np.array(kol), np.array(-disa)).tolist()) @ dinlenme.inverted()
        r = kemik["K_el" + y].matrix_local
        ebeveyn = P["E_el" + y].matrix @ kemik["E_el" + y].matrix_local.inverted()
        M = Matrix.Translation(konum) @ R.to_4x4() @ Matrix.Translation(-r.translation)
        el.matrix_basis = r.inverted() @ ebeveyn.inverted() @ M @ r

    # el gövdenin önündeyken dirsek aşağıda durur; yoksa bilek dik açıyla kırılır
    kutup = omuz + (disa * .75 - YUKARI * .6 if acik > .2 else on * .15 - YUKARI * 1.2 + disa * .1) * boy
    fark_yaz(isk, "K_dirsek" + y, Matrix.Translation(gogus.inverted() @ kutup - kemik["K_dirsek" + y].head_local), Matrix())
    dirsek.rotation_quaternion = (1, 0, 0, 0)
    for b in parmak:
        b.rotation_quaternion = (1, 0, 0, 0)
        b.keyframe_insert("rotation_quaternion", frame=kare + kalk, group="Parmaklar")
    eski = basta[1]
    for i in range(2 * tekrar + 1):
        ice = -14 if acik > .3 else 0  # el yüze yakınken içeri savrulup yüzü kapatmasın
        duruma_getir(math.radians(4 + (20 if i % 2 else ice) * (i < 2 * tekrar)))
        eski = el.rotation_quaternion = ayni_yon(el.rotation_quaternion.copy(), eski)
        if i:
            anahtarla(isk, kare + kalk + i * sallan, ("K_el" + y,))
        else:
            kol_gotur(sahne, isk, y, kare, kare + kalk, basta, kol_durumu(isk, y))
    return son


def foto_durusu(sahne, isk, kare, sure):
    """İlk karedeki (fotoğraftaki) duruşa döner."""
    yer_ac(isk, "hepsi", kare, kare + sure)
    kare_oku(sahne, kare)
    kume = {}
    for fc in kanal_egrileri(isk, "hepsi"):
        kume.setdefault(fc.data_path, []).append(fc)
    ilk = {yol: [fc.evaluate(sahne.frame_start) for fc in sorted(k, key=lambda fc: fc.array_index)] for yol, k in kume.items()}
    for y in YANLAR:
        yol = [f'pose.bones["{k}{y}"].{o}' for k, o in (("K_el", "location"), ("K_el", "rotation_quaternion"), ("K_dirsek", "location"))]
        if all(k in ilk for k in yol) and isk.pose.bones["K_el" + y]["sabit"] < .5:
            basta = kol_durumu(isk, y)
            if (basta[0] - Vector(ilk[yol[0]])).length > .03:
                kol_gotur(sahne, isk, y, kare, kare + sure, basta, [ilk.pop(k) for k in yol])
    for yol, deger in ilk.items():
        egri = sorted(kume[yol], key=lambda fc: fc.array_index)
        if yol.endswith("rotation_quaternion"):
            deger = ayni_yon(Quaternion(deger), Quaternion([fc.evaluate(kare) for fc in egri]))
        for fc, x in zip(egri, deger):
            fc.keyframe_points.insert(kare + sure, x)
    return kare + sure


def hareket_ekle(sahne, isk, tur, kare, sure):
    """Hazır hareketi 'kare'den başlatır, bittiği kareyi döndürür. sure: geçiş süresi (kare)."""
    f, yeniden = sahne.render.fps, []
    if tur == "KAMERA":
        yeniden = [h for h in yer_ac(isk, "bas", kare, kare + sure) if h[0] in BAS_SALLA]
        son = kameraya_bak(sahne, isk, kare, sure)
    elif tur in BAS_SALLA:
        son = bas_salla(sahne, isk, kare, f, *BAS_SALLA[tur])
    elif tur in IFADE:
        son = ifade_ver(sahne, isk, kare, max(2, sure // 2) if tur == "SASIR" else sure, IFADE[tur])
    elif tur in ("KIRP", "TEKKIRP"):
        son = goz_kirp(sahne, isk, kare, f, "LR" if tur == "KIRP" else "L")
    elif tur == "FOTO":
        son = foto_durusu(sahne, isk, kare, sure)
    else:
        son = el_salla(sahne, isk, kare, f, tur[-1])
    yeni = [[tur, kare, son]] + [[h[0], h[1], bas_salla(sahne, isk, h[1], f, *BAS_SALLA[h[0]])] for h in yeniden]
    hareketleri_yaz(isk, hareketler(isk) + yeni)
    return son


def boyun_acisi(q):
    aci = q.normalized().to_axis_angle()[1]
    return min(aci, 2 * math.pi - aci)


def boyun_siniri(q, sinir, onceki):
    """Başı boynun dönebildiği açıda tutar. İstenen yön tam arkaya yaklaşınca baş bir karede öbür omza atlamasın diye
    önceki karedeki yanında kalır."""
    q, aci = ayni_yon(q.normalized(), Quaternion()), boyun_acisi(q)
    if aci <= sinir:
        return q
    eksen = Vector(q[1:]).normalized()
    if onceki and aci > math.radians(120) and eksen.dot(Vector(ayni_yon(onceki, Quaternion())[1:])) < 0:
        eksen = -eksen
    return Quaternion(eksen, sinir)


def videodan(sahne, isk, kare, veri, aynen):
    """Videodan okunan baş ve yüz hareketini 'kare'den başlayarak yazar, bittiği kareyi döndürür. Gövde ve kollar değişmez.

    veri: yuz_izi.egriler'in çıktısı. aynen: baş kameraya göre videodaki yöne döner; değilse mankenin o anki duruşundan,
    videodaki kişinin döndüğü kadar döner.
    """
    son, f = kare + len(veri["bas"]) - 1, sahne.render.fps
    for kanal in ("bas", "yuz", "goz"):
        for h in cakisanlar(isk, kanal, kare, son):
            yer_ac(isk, kanal, max(kare, h[1]), h[2], govde=h[0] in ("KAMERA", "FOTO"))     # gövdeyi yalnız bu ikisi çevirir
    kare_oku(sahne, kare)
    b, r = isk.pose.bones["K_bas"], isk.data.bones["K_bas"].matrix_local.to_3x3()
    q0, R = b.rotation_quaternion.normalized(), [Matrix(x) for x in veri["bas"]]
    if aynen:
        ters, foto = isk.matrix_world.to_3x3().normalized().inverted(), foto_uzayi(sahne.camera)

        def onune():        # başın eksenlerinde, yüzü kameraya çeviren dönüş
            isin = Matrix(cozum.en_kisa((0, 1, 0), foto.inverted() @ goz_yeri(isk)).tolist())
            return r.inverted() @ fark_oku(isk, "omurga3").to_3x3().normalized().inverted() @ ters @ foto.to_3x3() @ isin

        govdede = any(p.co.x > kare for fc in egriler(isk) if '"K_govde"' in fc.data_path or '"K_kok"' in fc.data_path
                      for p in fc.keyframe_points)
        on, Q = onune(), []
        for i, x in enumerate(R):
            if i and govdede:       # gövde de dönüyorsa baş ondan bağımsız kalsın
                kare_oku(sahne, kare + i)
                on = onune()
            Q.append((on @ x @ r).to_quaternion())
        kare_oku(sahne, kare)
    else:
        Q = [q0 @ (r.inverted() @ R[0].transposed() @ x @ r).to_quaternion() for x in R]
    yumusak = lambda i, sure: (lambda u: u * u * (3 - 2 * u))(min(1, i / max(1, round(sure * f))))
    onceki, donus, yan = q0, [], None
    for i, q in enumerate(Q):
        q = yan = boyun_siniri(q, max(EN_COK_BAS, boyun_acisi(q0)), yan)
        q = q0.slerp(ayni_yon(q, q0), yumusak(i, .5)) if aynen else q
        hiz = boyun_acisi(onceki.rotation_difference(q)) * f / EN_HIZLI_BAS
        onceki = ayni_yon(onceki.slerp(ayni_yon(q, onceki), 1 / hiz) if hiz > 1 else q, onceki)
        donus.append(onceki)
    deger = {}
    for ad, x in {**veri["yuz"], "goz_kis": np.zeros(len(R))}.items():      # önceki gülümsemenin kıstığı gözler açılsın
        x, bas = np.asarray(x), float(b[ad])
        if ad.startswith("bakis"):
            sinir = 30 if ad == "bakis_x" else 20
            x = np.clip(x if aynen else bas + x - np.median(x[:max(1, round(.5 * f))]), -sinir, sinir)
        gecis = np.array([yumusak(i, .3) for i in range(len(x))])
        deger[ad] = bas + (x - bas) * gecis
    b.keyframe_insert("rotation_quaternion", frame=kare, group="K_bas")
    kaydirac(isk, kare, **{ad: b[ad] for ad in deger})
    yol = 'pose.bones["K_bas"]'
    for fc in egriler(isk):
        if fc.data_path == yol + ".rotation_quaternion":
            x = [q[fc.array_index] for q in donus]
        elif fc.data_path.startswith(yol + '["') and fc.data_path[len(yol) + 2:-2] in deger:
            x = deger[fc.data_path[len(yol) + 2:-2]]
        else:
            continue
        anahtar_sil(fc, kare, son)
        for i, d in enumerate(x):
            fc.keyframe_points.insert(kare + i, d, options={"FAST"})
        fc.update()
    hareketleri_yaz(isk, hareketler(isk) + [[ad, kare, son] for ad in VIDEO.values()])
    return son


def canlilik(sahne, isk, tohum):
    """Hafif nefes ve doğal göz kırpma ekler; var olan hareketin üstüne biner."""
    fps, rast = sahne.render.fps, random.Random(tohum)
    anahtarli = {fc.data_path for fc in egriler(isk)}
    yol = 'pose.bones["K_govde"].rotation_quaternion'
    if yol not in anahtarli:
        isk.pose.bones["K_govde"].keyframe_insert("rotation_quaternion", frame=sahne.frame_start, group="K_govde")
    for fc in egriler(isk):
        if fc.data_path == yol and fc.array_index == 1 and not any(m.type == "FNGENERATOR" for m in fc.modifiers):
            m = fc.modifiers.new("FNGENERATOR")
            m.use_additive = True
            m.amplitude = .006
            m.phase_multiplier = 2 * math.pi / (rast.uniform(3., 3.8) * fps)
            m.phase_offset = -sahne.frame_start * m.phase_multiplier
    kare = sahne.frame_start + round(rast.uniform(.5, 2) * fps)
    while kare < sahne.frame_end - fps // 2:
        if not any("goz_kapat" in fc.data_path and any(abs(p.co.x - kare) < fps * .5 for p in fc.keyframe_points) for fc in egriler(isk)):
            goz_kirp(sahne, isk, kare, fps)
        kare += round(rast.uniform(2.2, 4.5) * fps)


def derinlik(isk, kamera, oran):
    """Mankeni kameradan uzaklaştırırken büyütür: fotoğraftaki yeri ve boyu değişmez, önde/arkada olması değişir."""
    c = kamera.matrix_world.translation
    isk.location = c + (isk.location - c) * oran
    isk.scale = isk.scale * oran
