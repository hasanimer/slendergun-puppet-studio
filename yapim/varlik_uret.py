# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Google GNM v4 verisinden (Apache 2.0) kukla.blend varlığını üretir. Yalnız geliştirme sırasında çalışır.

blender -b --factory-startup --python varlik_uret.py -- gnm_body.npz gnm_openxr_head.npz kukla.blend
"""
import math
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

BEDEN, YUZ, CIKTI = sys.argv[sys.argv.index("--") + 1:][:3]
D = np.load(BEDEN)
F = np.load(YUZ)


def metin(dizi):
    return [str(x) for x in dizi]


def cevir(v):
    """GNM (Y yukarı, +Z ön) -> Blender (Z yukarı, -Y ön)."""
    v = np.asarray(v, float)
    return np.stack([v[..., 0], -v[..., 2], v[..., 1]], -1)


V = cevir(D["template_vertex_positions"])
EKLEM = metin(D["joint_names"])
KONUM = {n: Vector(p) for n, p in zip(EKLEM, cevir(D["template_joint_positions"]))}
YON = {n: [Vector(c) for c in cevir(m.T)] for n, m in zip(EKLEM, D["bone_aligned_template_joint_orientations"])}
GRUP = dict(zip(metin(D["vertex_group_names"]), D["vertex_groups"] > 0))
YGRUP = dict(zip(metin(F["vertex_group_names"]), F["vertex_groups"] > 0))
QUAD = D["quads"][~GRUP["eye_exteriors"][D["quads"]].all(1)]  # saydam kornea irisi örtmesin


# ---------------------------------------------------------------- ifade modeli -> beden köşe eşlemesi
def yuz_eslemesi():
    H = cevir(F["template_vertex_positions"])
    H = H + V[GRUP["left_eye"]].mean(0) - H[YGRUP["left_eye"]].mean(0)
    bas = np.where(GRUP["head"])[0]
    agac = KDTree(len(bas))
    for i in bas:
        agac.insert(V[i], int(i))
    agac.balance()
    es = np.full(len(H), -1)
    for i, p in enumerate(H):
        _, j, u = agac.find(p)
        if u < 2e-6:
            es[i] = j
    v, c = np.unique(es[es >= 0], return_counts=True)
    es[np.isin(es, v[c > 1])] = -1  # üst üste binen köşeler komşuluktan çözülür
    kenar = {}
    for q in D["quads"][GRUP["head"][D["quads"]].all(1)].tolist():
        for k in range(4):
            kenar.setdefault((q[k], q[(k + 1) % 4]), q)
    bekleyen, ilerledi = F["quads"].tolist(), True
    while ilerledi:
        kalan, ilerledi = [], False
        for q in bekleyen:
            for k in range(4):
                a, b = int(es[q[k]]), int(es[q[(k + 1) % 4]])
                r = kenar.get((a, b))
                if r:
                    s = r.index(a)
                    for n in range(4):
                        x = q[(k + n) % 4]
                        if es[x] < 0:
                            es[x], ilerledi = r[(s + n) % 4], True
                    break
            else:
                kalan.append(q)
        bekleyen = kalan
    assert (es >= 0).all() and len(set(es.tolist())) == len(es), "yüz eşlemesi eksik"
    return es


ESLEME = yuz_eslemesi()
# Beden yapısı: GNM'nin ortalaması yarı kadın yarı erkektir. Temel manken nötr-erkek, kadın beden ve kilo kaydırıcıyla gelir.
KIMLIK = metin(D["identity_names"])
YAPI = {ad: cevir(D["vertex_identity_basis"][KIMLIK.index(ad)]) for ad in ("body_000", "body_001")}
V = V - 1.5 * YAPI["body_001"]
KONUM = {n: Vector(p) for n, p in zip(EKLEM, cevir(D["template_joint_positions"]
                                                   - 1.5 * D["joint_identity_basis"][KIMLIK.index("body_001")]))}
BASTA = sum(D["skinning_weights"][i] for i, n in enumerate(EKLEM) if n == "head" or n.endswith("_eye"))
BEDEN_SEKLI = {"kadin": YAPI["body_001"] * 3. * (1 - BASTA)[:, None], "kilo": YAPI["body_000"] * 1.8 * (1 - BASTA)[:, None]}
AU = dict(zip(metin(F["expression_names"]), cevir(F["expression_basis"])))


def au(**agirlik):
    """Adlı yüz kaslarını (sol+sağ birlikte ya da tek tek) toplayıp beden köşelerine taşır."""
    t = np.zeros_like(V)
    for ad, w in agirlik.items():
        for tam in ([ad] if ad in AU else [ad + "_l", ad + "_r"]):
            t[ESLEME] += AU[tam] * w
    return t


IFADE = {  # şekil anahtarı: köşe kayması
    "gulumseme": au(lip_corner_puller=.8, cheek_raiser=.55, dimpler=.25, lip_stretcher=.15),
    "dis_goster": au(upper_lip_raiser=.55, lower_lip_depressor=.6, lip_stretcher=.2),
    "agiz_ac": au(jaw_drop=.85),
    "dudak_buz": au(lip_pucker=.9),
    "kas_kaldir": au(inner_brow_raiser=1., outer_brow_raiser=1., upper_lid_raiser=.4),
    "kas_cat": au(brow_lowerer=1., lid_tightener=.4),
    "uzgun": au(lip_corner_depressor=1., inner_brow_raiser=.8, chin_raiser_b=.3),
    "goz_kapat.L": au(eyes_closed_l=1.),
    "goz_kapat.R": au(eyes_closed_r=1.),
    "goz_kis": au(cheek_raiser=.6, lid_tightener=1.),
    "kapak_asagi": au(eyes_look_down=1.),
    "kapak_yukari": au(eyes_look_up=1.),
}
for t in IFADE.values():
    t[GRUP["eyes"]] = 0  # göz küresini kemik döndürür


# ---------------------------------------------------------------- kaşlar (GNM'de yok; alına oturan ince şerit)
def kaslar():
    deri = [tuple(q) for q in QUAD[GRUP["skin_exterior"][QUAD].all(1) & GRUP["head"][QUAD].all(1)].tolist()]
    yuzey = BVHTree.FromPolygons([tuple(p) for p in V], deri)
    kose, yuz, kaynak = [], [], []
    N = 14
    for yan, goz in ((1, KONUM["left_eye"]), (-1, KONUM["right_eye"])):
        ilk = len(V) + len(kose)
        for i in range(N + 1):
            u = i / N
            x = goz.x + yan * (-.0195 + .046 * u)
            z = goz.z + .0195 + .0085 * math.sin(math.pi * min(1, u * 1.05) ** 1.25) - .003 * u
            en = .0033 * (1 - .75 * u ** 2) * min(1, .55 + 3 * u)
            for k in (-1, 0, 1):
                p, normal, idx, _ = yuzey.ray_cast(Vector((x, -.5, z + k * en)), Vector((0, 1, 0)))
                kose.append(p + normal * (.0006 if k else .0016))
                kaynak.append(min(deri[idx], key=lambda j: (Vector(V[j]) - p).length_squared))
        for i in range(N):
            for k in range(2):
                a, b = ilk + 3 * i + k, ilk + 3 * i + 3 + k
                yuz.append((a, b, b + 1, a + 1) if yan > 0 else (a, a + 1, b + 1, b))
    return np.array(kose), np.array(yuz), np.array(kaynak)


KAS_V, KAS_Q, KAS_K = kaslar()


# ---------------------------------------------------------------- yüz ölçütleri (fotoğraftaki yüz noktalarının mankendeki yerleri)
def olcutler():
    deri = [tuple(q) for q in QUAD[GRUP["skin_exterior"][QUAD].all(1) & GRUP["head"][QUAD].all(1)].tolist()]
    goz_q = [tuple(q) for q in QUAD[GRUP["eyes"][QUAD].all(1)].tolist()]
    noktalar = [tuple(p) for p in V]
    d_yuzey, g_yuzey = BVHTree.FromPolygons(noktalar, deri), BVHTree.FromPolygons(noktalar, goz_q)

    def isin(x, z, yuzey=d_yuzey):
        p = yuzey.ray_cast(Vector((x, -.5, z)), Vector((0, 1, 0)))[0]
        return p if p else Vector((x, 9, z))

    zg = KONUM["left_eye"].z
    o = {"burun": min((isin(0, z) for z in np.arange(zg - .07, zg - .01, .0005)), key=lambda p: p.y),
         "burun_koku": isin(0, zg + .002)}
    cene = V[GRUP["chin_region"] & (abs(V[:, 0]) < .004)]
    o["cene"] = Vector(cene[cene[:, 2].argmin()])
    dudak = V[GRUP["upper_lip"]]
    kulak = V[GRUP["ears"]]
    for y, yon, goz in ((".L", 1, KONUM["left_eye"]), (".R", -1, KONUM["right_eye"])):
        acik = [Vector((x, 0, z)) for x in np.arange(goz.x - .025, goz.x + .025, .0004)
                for z in np.arange(goz.z - .01, goz.z + .006, .0008) if isin(x, z).y > goz.y + .01]
        ic, dis = min(acik, key=lambda p: p.x * yon), max(acik, key=lambda p: p.x * yon)
        o["goz_ic" + y], o["goz_dis" + y] = isin(ic.x - yon * .001, ic.z), isin(dis.x + yon * .001, dis.z)
        o["goz" + y] = isin(goz.x, goz.z, g_yuzey)
        o["agiz" + y] = Vector(dudak[(dudak[:, 0] * yon).argmax()])
        yk = kulak[kulak[:, 0] * yon > 0]
        o["kulak" + y] = Vector((yk[:, 0].mean(), yk[:, 1].min() + .008, yk[:, 2].mean()))
    return {k: [round(float(c), 5) for c in p] for k, p in o.items()}


OLCUT = olcutler()
print("DENETIM olcutler", OLCUT)
TUM_V = np.vstack([V, KAS_V])
TUM_Q = np.vstack([QUAD, KAS_Q])

# ---------------------------------------------------------------- iskelet
AD = {"hips": "kalca", "spine_1": "omurga1", "spine_2": "omurga2", "spine_3": "omurga3", "neck": "boyun",
      "head": "bas", "eye": "goz", "shoulder": "kopru", "arm": "ustkol", "elbow": "onkol", "hand": "el",
      "leg": "uyluk", "knee": "baldir", "foot": "ayak", "toe_base": "ayakucu"}
AD.update({f"hand_{g}_{i}": f"{t}{i}" for g, t in (("thumb", "basparmak"), ("index", "isaret"), ("middle", "orta"),
                                                  ("ring", "yuzuk"), ("pinky", "serce")) for i in range(1, 5)})


def tr(ad):
    yan, _, kalan = ad.partition("_")
    if yan in ("left", "right"):
        return AD[kalan] + (".L" if yan == "left" else ".R")
    return AD[ad]


sahne = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
arm = bpy.data.armatures.new("Kukla_Iskelet")
isk = bpy.data.objects.new("Kukla_Iskelet", arm)
sahne.collection.objects.link(isk)
bpy.context.view_layer.objects.active = isk
bpy.ops.object.mode_set(mode="EDIT")
eb = arm.edit_bones
UZUN = {"bas": .2, "goz": .03, "el": .085, "ayakucu": .07}


def kemik(ad, bas, yon_y, yon_z, boy, ebeveyn=None, deform=False):
    b = eb.new(ad)
    b.head = bas
    b.tail = bas + yon_y.normalized() * boy
    b.align_roll(yon_z)
    b.parent = eb.get(ebeveyn) if ebeveyn else None
    b.use_deform = deform
    return b


EBEVEYN = {n: (EKLEM[p] if p >= 0 else None) for n, p in zip(EKLEM, D["joint_parent_indices"])}
for n in EKLEM:
    if n.endswith("_4"):
        continue
    s = -1 if n.startswith("left") else 1
    y, z = YON[n][2] * s, YON[n][0] * s
    if n.endswith("_eye"):
        y, z = Vector((0, -1, 0)), Vector((0, 0, 1))
    cocuk = [c for c in EKLEM if EBEVEYN[c] == n]
    t = tr(n)
    boy = UZUN.get(t.split(".")[0]) or (KONUM[cocuk[0]] - KONUM[n]).length
    kemik(t, KONUM[n], y, z, boy, tr(EBEVEYN[n]) if EBEVEYN[n] else None, deform=True)

YUKARI, ON = Vector((0, 0, 1)), Vector((0, -1, 0))
kalca = KONUM["hips"]
kemik("K_kok", kalca, YUKARI, ON, .25)
kemik("K_govde", kalca, YUKARI, ON, .2, "K_kok")
eb["kalca"].parent = eb["K_kok"]


def kopya(ad, kaynak, ebeveyn, deform=False, kayma=0.):
    k = eb[kaynak]
    return kemik(ad, k.head + k.y_axis * k.length * kayma, k.y_axis, k.z_axis, k.length * (.25 if deform else 1),
                 ebeveyn, deform)


b = kopya("K_bas", "bas", "omurga3")
kaydir = KONUM["neck"] - b.head
b.head, b.tail = b.head + kaydir, b.tail + kaydir
merkez = V[GRUP["skin_exterior"] & (V[:, 2] > 1.5)]
kemik("H_bas", Vector((0, merkez[:, 1].min() * .5 + merkez[:, 1].max() * .5, 1.605)), YUKARI, ON, .1, "bas")

POL = {}
for y in (".L", ".R"):
    for ust, alt, uc, hedef, pol, ara in (("ustkol", "onkol", "el", "K_el", "K_dirsek", .45),
                                          ("uyluk", "baldir", "ayak", "K_ayak", "K_diz", .55)):
        a, m, c = eb[ust + y].head, eb[alt + y].head, eb[uc + y].head
        eks = (c - a).normalized()
        disa = ((m - a) - eks * (m - a).dot(eks)).normalized()
        if ust == "ustkol":
            kemik("E_el" + y, c, YUKARI, ON, .05)
            kopya(hedef + y, uc + y, "E_el" + y)
        else:
            kopya(hedef + y, uc + y, "K_kok")
        kemik(pol + y, m + disa * ara, YUKARI, ON, .06, "omurga3" if ust == "ustkol" else "K_kok")
        # kutup açısı: dinlenme duruşu bozulmasın
        taban, p = eb[ust + y], m + disa * ara
        izd = (c - a).cross(p - a).cross(taban.y_axis)
        aci = taban.x_axis.angle(izd)
        POL[alt + y] = aci if taban.x_axis.cross(izd).dot(taban.y_axis) < 0 else -aci
        eb[ust + y].use_deform = False
        kopya("D_" + ust + y, ust + y, eb[ust + y].parent.name, True)
        for i in (1, 2, 3):
            kopya(f"B_{ust}{i}{y}", ust + y, "D_" + ust + y, True, i / 4)
            kopya(f"B_{alt}{i}{y}", alt + y, alt + y, True, i / 4)
bpy.ops.object.mode_set(mode="OBJECT")

# ---------------------------------------------------------------- ağ
ag = bpy.data.meshes.new("Kukla_Govde")
ag.from_pydata(TUM_V.tolist(), [], TUM_Q.tolist())
ag.polygons.foreach_set("use_smooth", [True] * len(TUM_Q))
gov = bpy.data.objects.new("Kukla_Govde", ag)
sahne.collection.objects.link(gov)
gov.parent = isk

MALZEME = [("Kukla_Ten", .33, None), ("Kukla_Goz", .75, "scleras"), ("Kukla_Iris", .06, "irises"),
           ("Kukla_Bebek", .004, "pupils"), ("Kukla_Dis", .78, "teeth"), ("Kukla_Agiz", .09, "mouth_sock"),
           ("Kukla_Agiz", .09, "gums"), ("Kukla_Agiz", .09, "tongue"), ("Kukla_Kas", .012, None)]
yuva, sira = {}, np.zeros(len(TUM_Q), int)
for ad, g, grup in MALZEME:
    if ad not in yuva:
        m = bpy.data.materials.new(ad)
        m.diffuse_color = (g, g, g, 1)
        m.roughness, m.specular_intensity = (.15, .8) if ad in ("Kukla_Iris", "Kukla_Bebek") else (.55, .35)
        yuva[ad] = len(yuva)
        ag.materials.append(m)
    if grup:
        sira[:len(QUAD)][GRUP[grup][QUAD].all(1)] = yuva[ad]
sira[len(QUAD):] = yuva["Kukla_Kas"]
ag.polygons.foreach_set("material_index", sira.tolist())

W = D["deformation_rig/skinning_weights"]
for i, n in enumerate(metin(D["deformation_rig/joint_names"])):
    if n.rsplit("_", 1)[0].endswith("_twist"):
        govde, no = n.split("_twist_")
        ust = tr(govde)
        ad = f"B_{ust[:-2]}{no}{ust[-2:]}"
    else:
        ad = tr(n) if not n.endswith("_4") else None
        if ad and ad.split(".")[0] in ("ustkol", "uyluk"):
            ad = "D_" + ad
    kose = np.where(W[i] > 1e-4)[0]
    if ad is None:
        assert not len(kose), n
        continue
    vg = gov.vertex_groups.new(name=ad)
    for k in kose:
        vg.add([int(k)], float(W[i, k]), "REPLACE")
gov.vertex_groups["bas"].add(list(range(len(V), len(TUM_V))), 1., "REPLACE")
mod = gov.modifiers.new("Iskelet", "ARMATURE")
mod.object = isk
mod.use_deform_preserve_volume = False

gov.shape_key_add(name="Temel", from_mix=False)
for ad, t in {**IFADE, **BEDEN_SEKLI}.items():
    k = gov.shape_key_add(name=ad, from_mix=False)
    k.data.foreach_set("co", (TUM_V + np.vstack([t, t[KAS_K]])).astype(np.float32).ravel())
    k.slider_min, k.slider_max = (0, 1) if ad == "kadin" else (-1, 1) if ad == "kilo" else (-1, 1.5)
    k.value = 0


# ---------------------------------------------------------------- halkalar
def sekil(ad, noktalar, kenarlar):
    m = bpy.data.meshes.new(ad)
    m.from_pydata(noktalar, kenarlar, [])
    o = bpy.data.objects.new(ad, m)
    sahne.collection.objects.link(o)
    return o


def cember(n=72, eksen=(0, 1)):
    p = [[0., 0., 0.] for _ in range(n)]
    for i in range(n):
        p[i][eksen[0]], p[i][eksen[1]] = math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)
    return p, [(i, (i + 1) % n) for i in range(n)]


S_CEMBER = sekil("S_cember", *cember())
uc = [cember(24, e) for e in ((0, 1), (1, 2), (0, 2))]
S_KURE = sekil("S_kure", sum((c[0] for c in uc), []), [(a + 24 * j, b + 24 * j) for j, c in enumerate(uc) for a, b in c[1]])
S_KUTU = sekil("S_kutu", [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [(0, 1), (1, 2), (2, 3), (3, 0)])

P = isk.pose.bones
D90 = math.pi / 2


def halka(ad, sek, olcek, donus=(0, 0, 0), kayma=(0, 0, 0), yer=None, kalin=1.6):
    b = P[ad]
    b.custom_shape = sek
    b.use_custom_shape_bone_size = False
    b.custom_shape_scale_xyz = olcek
    b.custom_shape_rotation_euler = donus
    b.custom_shape_translation = kayma
    b.custom_shape_wire_width = kalin
    if yer:
        b.custom_shape_transform = P[yer]
    r = b.color
    r.palette = "CUSTOM"
    r.custom.normal, r.custom.select, r.custom.active = (.78, .78, .76), (1, .82, .12), (1, .82, .12)


halka("K_bas", S_CEMBER, (.215,) * 3, yer="H_bas", kalin=2)
halka("K_govde", S_CEMBER, (.33, .25, .3), (D90, 0, 0), (0, .02, .02), yer="omurga3", kalin=2)
halka("K_kok", S_KUTU, (.34, .3, .3), (D90, 0, 0))
for y in (".L", ".R"):
    halka("K_el" + y, S_CEMBER, (.075,) * 3, (D90, 0, 0), kalin=1.6)
    halka("K_dirsek" + y, S_KURE, (.03,) * 3)
    halka("K_ayak" + y, S_CEMBER, (.11,) * 3, (D90, 0, 0))
    halka("K_diz" + y, S_KURE, (.035,) * 3)
    halka("kopru" + y, S_CEMBER, (.05,) * 3, (D90, 0, 0), (0, .16, 0))


# ---------------------------------------------------------------- bağlar
def kisit(kemik_adi, tur, hedef, **ayar):
    c = P[kemik_adi].constraints.new(tur)
    c.target, c.subtarget = isk, hedef
    for k, v in ayar.items():
        setattr(c, k, v)
    return c


def surucu(sahip, yol, ifade, degiskenler, indeks=-1):
    fc = sahip.driver_add(yol, indeks) if indeks >= 0 else sahip.driver_add(yol)
    d = fc.driver
    d.type, d.expression = "SCRIPTED", ifade
    for ad, kaynak in degiskenler.items():
        v = d.variables.new()
        v.name = ad
        if isinstance(kaynak, tuple):  # kemiğin kendi ekseni çevresindeki burulması
            v.type = "TRANSFORMS"
            h = v.targets[0]
            h.id, h.bone_target = isk, kaynak[0]
            h.transform_type, h.rotation_mode, h.transform_space = "ROT_Y", "SWING_TWIST_Y", "LOCAL_SPACE"
        else:
            v.type = "SINGLE_PROP"
            v.targets[0].id, v.targets[0].data_path = isk, kaynak


YEREL = dict(target_space="LOCAL_OWNER_ORIENT", owner_space="LOCAL")
POZ = dict(target_space="POSE", owner_space="POSE")
kisit("kalca", "COPY_LOCATION", "K_govde", **POZ)
for i, pay in ((1, 1 / 3), (2, 1 / 3), (3, 1 / 3)):
    kisit(f"omurga{i}", "COPY_ROTATION", "K_govde", influence=pay, **YEREL)
kisit("boyun", "COPY_ROTATION", "K_bas", influence=.4, **YEREL)
kisit("bas", "COPY_ROTATION", "K_bas", **POZ)
kisit("bas", "COPY_SCALE", "K_bas", target_space="LOCAL", owner_space="LOCAL")
c = P["H_bas"].constraints.new("COPY_ROTATION")
c.name = "Kameraya don"  # hedef kamera eklentide atanır

KAYDIRAC = [  # ad, en az, en çok, açıklama
    ("gulumseme", 0, 1.2, "Gülümseme"), ("dis_goster", 0, 1.2, "Dişleri göster"), ("agiz_ac", 0, 1, "Ağzı aç"),
    ("dudak_buz", 0, 1, "Dudak büz"), ("kas_kaldir", 0, 1, "Kaş kaldır"), ("kas_cat", 0, 1, "Kaş çat"),
    ("uzgun", 0, 1, "Üzgün"), ("goz_kis", 0, 1, "Göz kıs"), ("goz_kapat_L", 0, 1, "Sol gözü kapat"),
    ("goz_kapat_R", 0, 1, "Sağ gözü kapat"), ("bakis_x", -35, 35, "Bakış: sağa/sola (derece)"),
    ("bakis_y", -25, 25, "Bakış: yukarı/aşağı (derece)")]
for ad, az, cok, acik in KAYDIRAC:
    P["K_bas"][ad] = 0.
    P["K_bas"].id_properties_ui(ad).update(min=az, max=cok, soft_min=az, soft_max=cok, description=acik, default=0.)


def ozellik(ad, kemik_adi="K_bas"):
    return f'pose.bones["{kemik_adi}"]["{ad}"]'


for ad in IFADE:
    kb = ag.shape_keys.key_blocks[ad]
    if ad == "kapak_asagi":
        surucu(kb, "value", "max(0, -b / 25)", {"b": ozellik("bakis_y")})
    elif ad == "kapak_yukari":
        surucu(kb, "value", "max(0, b / 25)", {"b": ozellik("bakis_y")})
    elif ad.startswith("goz_kapat"):
        # bakış aşağıyken kapak zaten inmiştir; toplam 1'i aşmasın
        surucu(kb, "value", "a * (1 - 0.45 * max(0, -b / 25))", {"a": ozellik(ad.replace(".", "_")), "b": ozellik("bakis_y")})
    else:
        surucu(kb, "value", "a", {"a": ozellik(ad)})

for y in (".L", ".R"):
    P["goz" + y].rotation_mode = "YXZ"
    surucu(P["goz" + y], "rotation_euler", "a * 0.0174533", {"a": ozellik("bakis_y")}, 0)
    surucu(P["goz" + y], "rotation_euler", "a * 0.0174533", {"a": ozellik("bakis_x")}, 2)
    P["K_el" + y]["sabit"] = 0.
    P["K_el" + y].id_properties_ui("sabit").update(min=0., max=1., default=0., description="El yerinde sabit kalsın (gövdeyle gitmesin)")
    c = P["E_el" + y].constraints.new("ARMATURE")
    for hedef in ("omurga3", "K_kok"):
        t = c.targets.new()
        t.target, t.subtarget = isk, hedef
    surucu(c.targets[0], "weight", "1 - s", {"s": ozellik("sabit", "K_el" + y)})
    surucu(c.targets[1], "weight", "s", {"s": ozellik("sabit", "K_el" + y)})
    for ust, alt, uc_, hedef, pol in (("ustkol", "onkol", "el", "K_el", "K_dirsek"), ("uyluk", "baldir", "ayak", "K_ayak", "K_diz")):
        kisit(alt + y, "IK", hedef + y, pole_target=isk, pole_subtarget=pol + y, pole_angle=POL[alt + y], chain_count=2,
              use_stretch=False, iterations=200)
        kisit(uc_ + y, "COPY_ROTATION", hedef + y, **POZ)
        kisit("D_" + ust + y, "DAMPED_TRACK", alt + y, track_axis="TRACK_Y")
        for i in (1, 2, 3):
            for govde, kaynak in ((ust, ust), (alt, uc_)):
                b = P[f"B_{govde}{i}{y}"]
                b.rotation_mode = "XYZ"
                surucu(b, "rotation_euler", f"t * {i / 4}", {"t": (kaynak + y,)}, 1)

for b in P:
    if b.name == "K_bas":
        b.lock_location = (True,) * 3
    if b.name.startswith(("K_dirsek", "K_diz")):
        b.lock_rotation, b.lock_scale, b.lock_rotation_w = (True,) * 3, (True,) * 3, True
    if b.name.startswith(("K_el", "K_ayak", "K_govde")):
        b.lock_scale = (True,) * 3

PARMAK = ("basparmak", "isaret", "orta", "yuzuk", "serce")
KOL = {"Halkalar": lambda n: n.startswith(("K_bas", "K_govde", "K_el")),
       "Ayrintilar": lambda n: n.startswith(("K_dirsek", "K_diz", "K_ayak", "K_kok", "kopru")),
       "Parmaklar": lambda n: n.startswith(PARMAK), "Iskelet": lambda n: True}
for ad in KOL:
    arm.collections.new(ad).is_visible = ad == "Halkalar"
for b in arm.bones:
    arm.collections[next(ad for ad, f in KOL.items() if f(b.name))].assign(b)

isk["olcut"] = OLCUT
arm.display_type = "WIRE"
arm.show_bone_custom_shapes = True
isk.show_in_front = True
gov.hide_select = True
gov.color = (.33, .33, .33, 1)


# ---------------------------------------------------------------- seyrek tel örgüsü
def tel_kenarlari(aralik=.0085, aralik_beden=.021):
    """Yoğun ağdan, aralarında yaklaşık eşit boşluk kalan kenar döngülerini seçer."""
    kn = np.sort(np.stack([QUAD, np.roll(QUAD, -1, 1)], 2).reshape(-1, 2), 1)
    kenar, ters = np.unique(kn, axis=0, return_inverse=True)
    ters = ters.reshape(-1, 4)  # her yüzün 4 kenarı (sırayla)
    komsu = [[] for _ in kenar]  # kenar -> (karşı kenar, aradaki uzaklık)
    orta = V[kenar].mean(1)
    for f in ters.tolist():
        for i in range(4):
            a, b = f[i], f[(i + 2) % 4]
            komsu[a].append((b, float(np.linalg.norm(orta[a] - orta[b]))))
    derece = np.bincount(kenar.ravel(), minlength=len(V))
    kose_kenar = [[] for _ in range(len(V))]
    for i, (a, b) in enumerate(kenar.tolist()):
        kose_kenar[a].append(i)
        kose_kenar[b].append(i)
    yan = [set() for _ in kenar]  # aynı yüzdeki komşu kenarlar: düz devam eden kenar bunlardan değildir
    for f in ters.tolist():
        for i in range(4):
            yan[f[i]].update((f[i - 1], f[(i + 1) % 4]))
    sinif = np.full(len(kenar), -1)
    dongu = []
    for bas in range(len(kenar)):
        if sinif[bas] >= 0:
            continue
        no, uye = len(dongu), [bas]
        sinif[bas] = no
        for uc in kenar[bas].tolist():
            e, v = bas, uc
            while derece[v] == 4:
                sonraki = [k for k in kose_kenar[v] if k != e and k not in yan[e]]
                if len(sonraki) != 1 or sinif[sonraki[0]] >= 0:
                    break
                e = sonraki[0]
                sinif[e] = no
                uye.append(e)
                v = int(kenar[e][0] + kenar[e][1] - v)
        dongu.append(uye)
    sinir = np.where(GRUP["head"][kenar].all(1), aralik, aralik_beden)
    el = (GRUP["left_hand"] | GRUP["right_hand"])[kenar].all(1)
    sinir[el] = aralik * .8
    secili = np.zeros(len(kenar), bool)
    for uye in sorted(dongu, key=len, reverse=True):
        yakin = 0
        for e in uye:
            for ilk, _ in komsu[e]:
                onceki, simdi, yol = e, ilk, 0.
                yol = float(np.linalg.norm(orta[e] - orta[ilk]))
                while yol < sinir[e] and not secili[simdi]:
                    ileri = [k for k, _ in komsu[simdi] if k != onceki]
                    if not ileri:
                        break
                    onceki, simdi = simdi, ileri[0]
                    yol += float(np.linalg.norm(orta[onceki] - orta[simdi]))
                if secili[simdi] and yol < sinir[e]:
                    yakin += 1
                    break
        if len(uye) > 3 and yakin < .3 * len(uye):
            secili[uye] = True
    gizli = GRUP["eyes"] | ~GRUP["skin_exterior"]
    secili &= ~gizli[kenar].any(1)
    return {tuple(k) for k in kenar[secili].tolist()}


tel_k = tel_kenarlari()
oz = ag.attributes.new("tel", "BOOLEAN", "EDGE")
oz.data.foreach_set("value", [tuple(sorted(e.vertices)) in tel_k for e in ag.edges])
print("DENETIM tel kenari", len(tel_k), "/", len(ag.edges))

grup = bpy.data.node_groups.new("Kukla_Tel", "GeometryNodeTree")
grup.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
yeni = lambda tip: grup.nodes.new(tip)
bilgi, normal, olcek, kaydir, ozn, degil, sil_, cikis = (yeni(t) for t in (
    "GeometryNodeObjectInfo", "GeometryNodeInputNormal", "ShaderNodeVectorMath", "GeometryNodeSetPosition",
    "GeometryNodeInputNamedAttribute", "FunctionNodeBooleanMath", "GeometryNodeDeleteGeometry", "NodeGroupOutput"))
bilgi.transform_space = "RELATIVE"
bilgi.inputs["Object"].default_value = gov
olcek.operation = "SCALE"
olcek.inputs["Scale"].default_value = .0007
ozn.data_type = "BOOLEAN"
ozn.inputs["Name"].default_value = "tel"
degil.operation = "NOT"
sil_.domain, sil_.mode = "EDGE", "EDGE_FACE"
bag = grup.links.new
bag(bilgi.outputs["Geometry"], kaydir.inputs["Geometry"])
bag(normal.outputs[0], olcek.inputs[0])
bag(olcek.outputs["Vector"], kaydir.inputs["Offset"])
bag(kaydir.outputs[0], sil_.inputs["Geometry"])
bag(next(s for s in ozn.outputs if s.enabled and s.name == "Attribute"), degil.inputs[0])
bag(degil.outputs[0], sil_.inputs["Selection"])
bag(sil_.outputs[0], cikis.inputs[0])
tel = bpy.data.objects.new("Kukla_Tel", bpy.data.meshes.new("Kukla_Tel"))
sahne.collection.objects.link(tel)
tel.parent = isk
tel.modifiers.new("Tel", "NODES").node_group = grup
tel["tel"] = True
tel.hide_select = tel.hide_render = True
tel.display_type = "WIRE"

kol = bpy.data.collections.new("Kukla")
for o in (isk, gov, tel):
    kol.objects.link(o)
bpy.data.libraries.write(CIKTI, {kol, S_CEMBER, S_KURE, S_KUTU}, fake_user=True, compress=True)

# ---------------------------------------------------------------- denetim: dinlenme duruşu bozulmamalı
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
son = gov.evaluated_get(dg).data
p = np.empty(len(son.vertices) * 3, np.float32)
son.vertices.foreach_get("co", p)
fark = np.linalg.norm(p.reshape(-1, 3) - TUM_V, axis=1)
print(f"DENETIM dinlenme sapmasi ort {fark.mean() * 1000:.3f} mm, en cok {fark.max() * 1000:.3f} mm; kose {len(TUM_V)}, yuz {len(TUM_Q)}")
gecersiz = [f"{b.name}:{c.name}" for b in P for c in b.constraints if not c.is_valid]
print("DENETIM gecersiz kisit", gecersiz)
print("DENETIM gecersiz surucu", [fc.data_path for i in (isk, ag.shape_keys) for fc in i.animation_data.drivers if not fc.driver.is_valid])
