# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Ayarlar ve düğmelerin yaptığı işler."""

import json
import math
import re
import shutil
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

import bpy
import numpy as np
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty)
from bpy_extras import view3d_utils
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Vector

from . import ceviri, cozum, istem, manken, surec, vertex_islem
from .ceviri import T, sayi

BURASI = Path(__file__).parent
VIDEO_UZANTI = "*.mp4;*.mov;*.m4v;*.webm;*.mkv;*.avi"
FOTO_UZANTI = "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff"
KAMERA_YUKSEK = 1.45


# ------------------------------------------------------------------ ortak yardımcılar
def ayar(baglam):
    return baglam.scene.kukla


def tercih(baglam):
    return baglam.preferences.addons[__package__].preferences


def fps(sahne):
    return sahne.render.fps


MESGUL = "Başka bir iş sürüyor. Bitmesini bekleyin ya da durdurun."


def aktif_kukla(baglam):
    o = baglam.object
    if o and o.type == "MESH" and o.parent:
        o = o.parent
    return o if o and o.type == "ARMATURE" and "olcut" in o else None


def hedefler(baglam):
    if ayar(baglam).kime == "HERKES":
        return manken.kuklalar(baglam.scene)
    k = aktif_kukla(baglam)
    return [k] if k else []


def etkinlestir(baglam, isk, kemik="K_bas"):
    """Mankeni etkinleştirir. Hepsi birlikte poz kipine girer; böylece herkesin halkası doğrudan tıklanabilir."""
    if baglam.object and baglam.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    herkes = manken.kuklalar(baglam.scene)
    for o in baglam.view_layer.objects:
        o.select_set(o in herkes)
    baglam.view_layer.objects.active = isk
    bpy.ops.object.mode_set(mode="POSE")
    for o in herkes:
        kemik_sec(o, [kemik] if o == isk else [])


def kemik_sec(isk, adlar):
    for b in isk.pose.bones:
        b.select = b.name in adlar
    isk.data.bones.active = isk.data.bones[adlar[0]] if adlar else None


def cikti_klasoru(baglam):
    a = ayar(baglam)
    k = Path(bpy.path.abspath(a.klasor)) if a.klasor else Path.home() / "Videos" / "Kukla Stüdyosu"
    k = k / (Path(a.foto).stem or "adsiz")
    k.mkdir(parents=True, exist_ok=True)
    return k


def duzenlemeden_cik(baglam):
    """Düzenleme kipinde mankenler dinlenme duruşunda görünür; hareketi okumadan ya da yazmadan önce poz kipine dönülür."""
    kisiler = manken.kuklalar(baglam.scene)
    if any(o.mode == "EDIT" for o in kisiler):
        etkinlestir(baglam, aktif_kukla(baglam) or kisiler[0])


def gorunumler(baglam):
    for pencere in baglam.window_manager.windows:
        for alan in pencere.screen.areas:
            if alan.type == "VIEW_3D":
                bolge = next(r for r in alan.regions if r.type == "WINDOW")
                yield pencere, alan, bolge, alan.spaces.active


def duraksat(baglam):
    if baglam.screen and baglam.screen.is_animation_playing:
        bpy.ops.screen.animation_cancel(restore_frame=False)


# ------------------------------------------------------------------ sahne hazırlığı
def boyut(en, boy):
    """Videonun boyutu: fotoğrafın oranında, kısa kenar 1080, uzun kenar en çok 1920, çift sayılar."""
    k = min(1080 / min(en, boy), 1920 / max(en, boy))
    return [2 * round(x * k / 2) for x in (en, boy)]


def arka_plan(sahne):
    kam = sahne.camera
    return kam.data.background_images[0] if kam and kam.data.background_images else None


def fov_uygula(sahne):
    kam, r = sahne.camera, sahne.render
    kam.data.sensor_fit = "VERTICAL"
    kam.data.angle = sahne.kukla.fov
    kam.data.lens_unit = "FOV"


def fov_degisti(self, baglam):
    sahne = self.id_data
    kisiler = manken.kuklalar(sahne)
    if sahne.camera and self.foto:
        # mankenlerin fotoğraftaki yeri korunsun: uzaklık yeni açıya göre ölçeklenir
        k = math.tan(sahne.camera.data.angle / 2) / math.tan(self.fov / 2)
        c, on = sahne.camera.matrix_world.translation, sahne.camera.matrix_world.to_3x3() @ Vector((0, 0, -1))
        for isk in kisiler:
            yuz = isk.matrix_world @ isk.pose.bones["bas"].head
            isk.location = isk.location + on * (yuz - c).dot(on) * (k - 1)
        fov_uygula(sahne)


def sure_degisti(self, baglam):
    s = self.id_data
    oran = int(self.kare_hizi) * s.render.fps_base / s.render.fps
    if abs(oran - 1) > 1e-6:        # hareketler aynı saniyede kalsın
        for isk in manken.kuklalar(s):
            manken.zamani_olcekle(isk, oran)
        s.frame_current = max(1, round(1 + (s.frame_current - 1) * oran))
    s.render.fps, s.render.fps_base = int(self.kare_hizi), 1
    s.frame_start, s.frame_end = 1, round(self.sure * s.render.fps)


def saydamlik_degisti(self, baglam):
    ap = arka_plan(self.id_data)
    if ap:
        ap.alpha = self.saydamlik


def resim_ac(yol):
    """Fotoğrafı açar. Blender telefonların döndürme bilgisini (EXIF) okumaz; öyleyse dik çevrilmiş kopyası dosyaya gömülür."""
    import OpenImageIO as oiio
    kaynak = oiio.ImageBuf(yol)
    if kaynak.has_error or kaynak.orientation in (0, 1):
        resim = bpy.data.images.load(yol, check_existing=True)
        resim.reload()              # aynı adla yeniden kaydedilmiş olabilir
        return resim
    dik = oiio.ImageBufAlgo.reorient(kaynak)
    jpeg = Path(yol).suffix.lower() in (".jpg", ".jpeg")
    if jpeg:
        dik.specmod().attribute("Compression", "jpeg:95")
    gecici = Path(tempfile.mkdtemp(prefix="kukla_"))
    try:
        kopya = gecici / (Path(yol).stem + (".jpg" if jpeg else ".png"))
        if not dik.write(str(kopya)):
            raise RuntimeError(T("Fotoğraf dik çevrilemedi."))
        resim = bpy.data.images.load(str(kopya))
        resim.pack()
    finally:
        shutil.rmtree(gecici, ignore_errors=True)
    return resim


def foto_kur(baglam, yol):
    sahne, a = baglam.scene, ayar(baglam)
    resim = resim_ac(yol)
    if not all(resim.size):
        raise RuntimeError(T("Bu dosya fotoğraf olarak açılamadı."))
    if a.foto != yol:               # önceki fotoğrafın istemi ve videoları yenisininmiş gibi görünmesin
        a.istem = a.paket = a.sonuc = a.omni = ""
        a.durum = "Mankenler önceki fotoğrafa ait. “Yeniden algıla” ile yenileyin." if manken.kuklalar(sahne) else ""
    a.foto = yol
    kam = sahne.camera
    if not kam or not kam.name.startswith("Kukla kamerası"):
        kam = bpy.data.objects.new("Kukla kamerası", bpy.data.cameras.new("Kukla kamerası"))
        sahne.collection.objects.link(kam)
        sahne.camera = kam
    kam.matrix_world = Matrix.Translation((0, 0, KAMERA_YUKSEK)) @ Matrix.Rotation(math.pi / 2, 4, "X")
    kam.hide_select = True
    kam.lock_location = kam.lock_rotation = (True,) * 3
    kam.data.show_background_images = True
    kam.data.background_images.clear()
    ap = kam.data.background_images.new()
    ap.image, ap.alpha, ap.display_depth, ap.frame_method = resim, a.saydamlik, "BACK", "STRETCH"
    kam.data.clip_start, kam.data.clip_end = .02, 200
    sahne.render.resolution_x, sahne.render.resolution_y = boyut(*resim.size)
    sahne.render.resolution_percentage = 100
    sahne.render.pixel_aspect_x = sahne.render.pixel_aspect_y = 1
    fov_uygula(sahne)
    sure_degisti(a, baglam)
    sahne.frame_set(1)
    sahne.sync_mode = "FRAME_DROP"          # yavaş bilgisayarda da hareket gerçek hızında oynasın
    t = sahne.tool_settings                 # halka ve kaydıraç değişiklikleri kendiliğinden kaydolsun
    t.use_keyframe_insert_auto, t.auto_keying_mode, t.use_keyframe_insert_keyingset = True, "ADD_REPLACE_KEYS", False
    for ad in ("Cube", "Light"):  # Blender'ın boş açılış sahnesinden kalanlar fotoğrafı kapatmasın
        o = baglam.view_layer.objects.get(ad)
        if o and not o.animation_data and len(sahne.objects) < 6:
            o.hide_set(True)
            o.hide_render = True
    for *_, uzay in gorunumler(baglam):
        gorunum_kur(uzay)


def gorunum_kur(uzay):
    uzay.region_3d.view_perspective = "CAMERA"
    uzay.region_3d.view_camera_zoom, uzay.region_3d.view_camera_offset = 14, (.06, 0)  # sağda panele yer kalsın
    g = uzay.shading
    g.type, g.light, g.color_type = "SOLID", "STUDIO", "MATERIAL"
    g.background_type = "THEME"
    o = uzay.overlay
    o.show_overlays = o.show_bones = o.show_extras = True
    o.show_cursor = o.show_relationship_lines = o.show_object_origins = o.show_outline_selected = False
    uzay.show_region_ui = True


# ------------------------------------------------------------------ 1. fotoğraf
class KUKLA_OT_foto(bpy.types.Operator, ImportHelper):
    """Canlandırılacak fotoğrafı aç"""
    bl_idname = "kukla.foto"
    bl_label = "Fotoğraf seç"
    bl_options = {"REGISTER", "UNDO"}
    filter_glob: StringProperty(default=FOTO_UZANTI, options={"HIDDEN"})

    @classmethod
    def poll(cls, baglam):
        p = surec.calisan()
        return p is None or p.nazik         # Omni beklenirken yeni fotoğrafa geçilebilir

    def execute(self, baglam):
        duzenlemeden_cik(baglam)
        try:
            foto_kur(baglam, self.filepath)
        except (OSError, RuntimeError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


# ------------------------------------------------------------------ 2. kişiler
def kutuphane():
    """MediaPipe'ı eklentinin kendi klasörüne açar; Blender'ın Python'una dokunmaz."""
    hedef = Path(bpy.utils.extension_path_user(__package__, path="kutuphane", create=True))
    tamam = hedef / "tamam.txt"
    tekerler = sorted((BURASI / "wheels").glob("*.whl"))
    imza = "\n".join(t.name for t in tekerler)
    if not tamam.exists() or tamam.read_text(encoding="utf-8") != imza:
        shutil.rmtree(hedef, ignore_errors=True)
        hedef.mkdir(parents=True, exist_ok=True)
        for t in tekerler:
            with zipfile.ZipFile(t) as z:
                z.extractall(hedef)
        tamam.write_text(imza, encoding="utf-8")
    return hedef


def foto_dizisi(resim):
    en, boy = resim.size
    p = np.empty(en * boy * resim.channels, np.float32)
    resim.pixels.foreach_get(p)
    p = p.reshape(boy, en, resim.channels)[::-1]
    p = np.repeat(p[..., :1], 3, 2) if resim.channels < 3 else p[..., :3]
    if resim.is_float:
        p = np.where(p <= .0031308, 12.92 * p, 1.055 * np.maximum(p, 1e-6) ** (1 / 2.4) - .055)
    return (np.clip(p, 0, 1) * 255 + .5).astype(np.uint8)


def kisileri_yerlestir(baglam, kayit):
    sahne, a = baglam.scene, ayar(baglam)
    if baglam.object and baglam.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for isk in manken.kuklalar(sahne):
        manken.sil(isk)
    manken.sahipsizleri_sil(sahne)
    sahne.frame_set(sahne.frame_start)
    en, boy, kotu, cozumler = kayit["en"], kayit["boy"], [], []
    kisiler = []
    for i, kisi in enumerate(kayit["kisiler"], 1):
        isk = manken.ekle(sahne, T("Kişi {i}", i=i))
        kisiler.append(isk)
        s = cozum.coz(kisi, manken.iskelet(isk), en, boy, a.fov)
        manken.uygula(isk, sahne.camera, s, kisi)
        cozumler.append(s)
        hata = np.mean([s["hata"][k] for k in s["hata"] if k in cozum.POZ_YUZ or k in cozum.YUZ_NOKTA or k.startswith("ustkol")])
        if hata > .22 * s["yuz_boy"]:
            kotu.append(isk.name)
        manken.anahtarla(isk, sahne.frame_start, (*manken.DENETIMLER, *manken.parmaklar(isk)))
    baglam.view_layer.update()
    for isk, oran in zip(kisiler, cozum.derinlik_sirasi(kayit["kisiler"], cozumler)):
        manken.derinlik(isk, sahne.camera, oran)
    if kisiler:
        etkinlestir(baglam, kisiler[0])
    return len(kisiler), kotu


class KUKLA_OT_algila(bpy.types.Operator):
    """Fotoğraftaki kişileri bul ve her birine bir manken yerleştir (var olan mankenlerin yerine geçer)"""
    bl_idname = "kukla.algila"
    bl_label = "Kişileri algıla"

    @classmethod
    def poll(cls, baglam):
        return bool(ayar(baglam).foto) and not surec.calisan()

    def invoke(self, baglam, olay):
        if manken.kuklalar(baglam.scene):
            return baglam.window_manager.invoke_confirm(self, olay, title=T("Mankenler yenilensin mi?"), confirm_text=T("Yenile"),
                                                        message=T("Şimdiki mankenler ve hareketleri silinip baştan yerleştirilecek."), translate=False)
        return self.execute(baglam)

    def execute(self, baglam):
        ap, a = arka_plan(baglam.scene), ayar(baglam)
        if not ap or not ap.image:
            self.report({"ERROR"}, T("Önce fotoğraf seçin."))
            return {"CANCELLED"}
        gecici = Path(tempfile.mkdtemp(prefix="kukla_"))
        np.save(gecici / "foto.npy", foto_dizisi(ap.image))
        sahne_adi, foto_yolu = baglam.scene.name, a.foto
        a.durum = ""

        def bitti(kod, hata):
            sahne = bpy.data.scenes.get(sahne_adi)
            try:
                if sahne and (sahne.kukla.foto != foto_yolu or bpy.context.scene != sahne):
                    sahne.kukla.durum = "Bu sırada fotoğraf ya da sahne değişti. Kişileri yeniden algılayın."
                    return
                if kod or not sahne:
                    sahne and setattr(sahne.kukla, "durum", hata or "Kişi algılama tamamlanamadı.")
                    return
                kayit = json.loads((gecici / "sonuc.json").read_text(encoding="utf-8"))
                adet, kotu = kisileri_yerlestir(bpy.context, kayit)
                sahne.kukla.durum = (f"{adet} kişi yerleştirildi." if adet else "Kişi bulunamadı. Mankeni elle ekleyebilirsiniz.") + (
                    f" Elle düzeltilmeli: {', '.join(kotu)}." if kotu else "")
                bpy.ops.ed.undo_push(message=T("Kişileri algıla"))
            finally:
                shutil.rmtree(gecici, ignore_errors=True)

        surec.baslat(T("Kişiler aranıyor"), [surec.python_yolu(), "-I", BURASI / "algila_islem.py", "--girdi", gecici / "foto.npy",
                                          "--cikti", gecici / "sonuc.json", "--modeller", BURASI / "varlik" / "modeller",
                                          "--paket", kutuphane()], bitti, gecici=gecici)
        return {"FINISHED"}


class KUKLA_OT_ekle(bpy.types.Operator):
    """Kadrajın ortasına yeni bir manken ekle"""
    bl_idname = "kukla.ekle"
    bl_label = "Manken ekle"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        return bool(ayar(baglam).foto and baglam.scene.camera)

    def execute(self, baglam):
        sahne = baglam.scene
        sahne.frame_set(sahne.frame_start)
        var = {o.name for o in manken.kuklalar(sahne)}
        isk = manken.ekle(sahne, T("Kişi {i}", i=next(i for i in range(1, 100) if not {f"Kişi {i}", f"Person {i}"} & var)))
        isk.location = manken.foto_uzayi(sahne.camera) @ Vector((0, 1.1 / math.tan(ayar(baglam).fov / 2) * .75, -1.35))
        baglam.view_layer.update()
        manken.anahtarla(isk, sahne.frame_start)
        etkinlestir(baglam, isk)
        return {"FINISHED"}


class KUKLA_OT_sil(bpy.types.Operator):
    """Seçili mankeni sil"""
    bl_idname = "kukla.sil"
    bl_label = "Mankeni sil"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        return aktif_kukla(baglam) is not None

    def execute(self, baglam):
        isk = aktif_kukla(baglam)
        bpy.ops.object.mode_set(mode="OBJECT")
        manken.sil(isk)
        kalan = manken.kuklalar(baglam.scene)
        if kalan:
            etkinlestir(baglam, kalan[0])
        return {"FINISHED"}


class KUKLA_OT_sec(bpy.types.Operator):
    """Bu mankeni seç"""
    bl_idname = "kukla.sec"
    bl_label = "Mankeni seç"
    bl_options = {"REGISTER", "UNDO"}
    ad: StringProperty(options={"HIDDEN"})
    halka: StringProperty(default="K_bas", options={"HIDDEN"})

    def execute(self, baglam):
        isk = baglam.scene.objects.get(self.ad) or aktif_kukla(baglam)
        if not isk:
            return {"CANCELLED"}
        etkinlestir(baglam, isk, self.halka)
        return {"FINISHED"}


class KUKLA_OT_tasi(bpy.types.Operator):
    """Mankeni fareyle taşı: başı imleci izler. Tıklayınca yerine oturur, Esc vazgeçer"""
    bl_idname = "kukla.tasi"
    bl_label = "Mankeni taşı"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        return aktif_kukla(baglam) is not None and baglam.area is not None and baglam.area.type == "VIEW_3D"

    def invoke(self, baglam, olay):
        self.isk, self.alan = aktif_kukla(baglam), baglam.area
        self.bolge = next(r for r in self.alan.regions if r.type == "WINDOW")
        self.yer0 = self.isk.location.copy()
        self.bas0 = self.isk.matrix_world @ self.isk.pose.bones["bas"].head
        baglam.window_manager.modal_handler_add(self)
        baglam.workspace.status_text_set(T("Taşıma: mankenin başı imleci izler.  Tıklama ya da Enter = bırak,  Esc = vazgeç"))
        return {"RUNNING_MODAL"}

    def modal(self, baglam, olay):
        if olay.type == "MOUSEMOVE":
            x, y = olay.mouse_x, olay.mouse_y
            ustunde = [r.type for r in self.alan.regions if r.x <= x < r.x + r.width and r.y <= y < r.y + r.height]
            if ustunde == ["WINDOW"]:       # imleç paneldeyken manken yerinde bekler
                self.isk.location = self.yer0 + view3d_utils.region_2d_to_location_3d(
                    self.bolge, self.alan.spaces.active.region_3d, (x - self.bolge.x, y - self.bolge.y), self.bas0) - self.bas0
            return {"RUNNING_MODAL"}
        birak = olay.type in {"LEFTMOUSE", "RET", "NUMPAD_ENTER"} and olay.value == "PRESS"
        vazgec = olay.type in {"ESC", "RIGHTMOUSE"}
        if not birak and not vazgec:
            return {"RUNNING_MODAL"}
        baglam.workspace.status_text_set(None)
        if vazgec:
            self.isk.location = self.yer0
        return {"CANCELLED"} if vazgec else {"FINISHED"}


class KUKLA_OT_derinlik(bpy.types.Operator):
    """Mankeni öne ya da arkaya al. Fotoğraftaki yeri ve boyu değişmez"""
    bl_idname = "kukla.derinlik"
    bl_label = "Derinlik"
    bl_options = {"REGISTER", "UNDO"}
    oran: FloatProperty(name="Oran", default=.93, min=.5, max=2)

    @classmethod
    def poll(cls, baglam):
        return aktif_kukla(baglam) is not None and baglam.scene.camera is not None

    def execute(self, baglam):
        manken.derinlik(aktif_kukla(baglam), baglam.scene.camera, self.oran)
        return {"FINISHED"}


# ------------------------------------------------------------------ 3. hareket
HAREKETLER = [
    ("KAMERA", "Kameraya bak", "Başını, gerekirse gövdesini de kameraya çevirir"),
    ("GULUMSE", "Gülümse", "Dişleri görünen bir gülümseme"),
    ("SALLA_R", "Sağ el salla", "Kişinin kendi sağ elini kaldırıp sallar"),
    ("SALLA_L", "Sol el salla", "Kişinin kendi sol elini kaldırıp sallar"),
    ("EVET", "Evet", "Başını aşağı yukarı sallar"),
    ("HAYIR", "Hayır", "Başını iki yana sallar"),
    ("KIRP", "Göz kırp", "İki gözünü kapatıp açar"),
    ("TEKKIRP", "Tek göz kırp", "Sol gözünü kırpar"),
    ("SASIR", "Şaşır", "Kaşlarını kaldırıp ağzını aralar"),
    ("SAKIN", "Yüzü gevşet", "Yüz ifadesini sıfırlar"),
    ("FOTO", "Fotoğraf duruşu", "İlk karedeki duruşa geri döner"),
]


class KUKLA_OT_hareket(bpy.types.Operator):
    """Hareketi zaman çizgisindeki kareden başlat"""
    bl_idname = "kukla.hareket"
    bl_label = "Hareket ekle"
    bl_options = {"REGISTER", "UNDO"}
    tur: EnumProperty(name="Hareket", items=HAREKETLER)

    @classmethod
    def description(cls, baglam, oz):
        return T("{hareket}. Zaman çizgisindeki kareden başlar", hareket=T(next(h[2] for h in HAREKETLER if h[0] == oz.tur)))

    @classmethod
    def poll(cls, baglam):
        return bool(hedefler(baglam))

    def execute(self, baglam):
        duraksat(baglam)
        duzenlemeden_cik(baglam)
        sahne, kisiler = baglam.scene, hedefler(baglam)
        f, ilk = fps(sahne), sahne.frame_current
        s = max(2, round(ayar(baglam).hiz * f))
        son = ilk
        for i, isk in enumerate(kisiler):
            kare = ilk + round(i * .12 * f) * (len(kisiler) > 1)  # herkes aynı anda robot gibi dönmesin
            son = max(son, manken.hareket_ekle(sahne, isk, self.tur, kare, s))
        sahne.frame_set(min(son, sahne.frame_end))
        if son > sahne.frame_end:
            self.report({"WARNING"}, T("Hareketin sonu videonun süresini aşıyor. Süreyi uzatın ya da daha önceki bir kareden başlatın."))
        return {"FINISHED"}


ARAYUZ_KAYDIRAC = (*manken.YUZ, *manken.GOZ, "bakis_x", "bakis_y")


class KUKLA_OT_anahtar(bpy.types.Operator):
    """Mankenin şu anki bütün duruşunu, parmaklarını ve ifadesini bu kareye sabitle"""
    bl_idname = "kukla.anahtar"
    bl_label = "Duruşu kaydet"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        return bool(hedefler(baglam))

    def execute(self, baglam):
        for isk in hedefler(baglam):
            manken.anahtarla(isk, baglam.scene.frame_current, (*manken.DENETIMLER, *manken.parmaklar(isk)))
        return {"FINISHED"}


class KUKLA_OT_temizle(bpy.types.Operator):
    """Hareketleri sil, fotoğraftaki duruş kalsın"""
    bl_idname = "kukla.temizle"
    bl_label = "Hareketleri sil"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        return bool(hedefler(baglam))

    def execute(self, baglam):
        sahne = baglam.scene
        for isk in hedefler(baglam):
            for fc in manken.egriler(isk):
                deger = fc.evaluate(sahne.frame_start)
                for m in list(fc.modifiers):
                    fc.modifiers.remove(m)
                fc.keyframe_points.clear()
                fc.keyframe_points.insert(sahne.frame_start, deger)
            manken.hareketleri_yaz(isk, [])
        sahne.frame_set(sahne.frame_start)
        return {"FINISHED"}


class KUKLA_OT_canlilik(bpy.types.Operator):
    """Hafif nefes alma ve doğal göz kırpma ekle"""
    bl_idname = "kukla.canlilik"
    bl_label = "Canlılık ekle"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        return bool(hedefler(baglam))

    def execute(self, baglam):
        kare = baglam.scene.frame_current
        for i, isk in enumerate(hedefler(baglam)):
            manken.canlilik(baglam.scene, isk, i)
        baglam.scene.frame_set(kare)
        return {"FINISHED"}


class KUKLA_OT_sabitle(bpy.types.Operator):
    """Eli olduğu yerde tut (masada, birinin omzunda) ya da yeniden gövdeyle birlikte hareket ettir"""
    bl_idname = "kukla.sabitle"
    bl_label = "Eli sabitle"
    bl_options = {"REGISTER", "UNDO"}
    yan: StringProperty(default="L", options={"HIDDEN"})

    @classmethod
    def poll(cls, baglam):
        return aktif_kukla(baglam) is not None

    def execute(self, baglam):
        isk, sahne = aktif_kukla(baglam), baglam.scene
        ad = "K_el." + self.yan
        b = isk.pose.bones[ad]
        yol = f'pose.bones["{ad}"]'
        yeni = 0. if b["sabit"] > .5 else 1.
        # el anahtarları yeni ebeveyne göre yeniden yazılır, böylece hareket yerinde kalır
        kareler = sorted({round(p.co.x) for fc in manken.egriler(isk) if fc.data_path.startswith(yol) for p in fc.keyframe_points}
                         | {sahne.frame_start})
        simdi, durus = sahne.frame_current, {}
        for k in kareler:
            sahne.frame_set(k)
            durus[k] = b.matrix.copy()
        for fc in manken.egriler(isk):
            if fc.data_path == yol + '["sabit"]':
                fc.keyframe_points.clear()
        b["sabit"] = yeni
        b.keyframe_insert('["sabit"]', frame=sahne.frame_start, group=ad)
        for k in kareler:
            sahne.frame_set(k)
            b.matrix = durus[k]
            manken.anahtarla(isk, k, (ad,))
        sahne.frame_set(simdi)
        return {"FINISHED"}


class KUKLA_OT_canli(bpy.types.Operator):
    """Kukla oynatır gibi: kayıt boyunca fareyi hareket ettir, seçili halka onu izlesin"""
    bl_idname = "kukla.canli"
    bl_label = "Canlı kayıt"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, baglam):
        k = aktif_kukla(baglam)
        b = baglam.active_pose_bone
        return k is not None and k.mode == "POSE" and b is not None and b.name.startswith(("K_bas", "K_govde", "K_el"))

    def invoke(self, baglam, olay):
        sahne = baglam.scene
        if sahne.frame_current >= sahne.frame_end:
            sahne.frame_set(sahne.frame_start)
        duraksat(baglam)
        self.isk, self.ad = aktif_kukla(baglam), baglam.active_pose_bone.name
        self.bolge = next(r for r in baglam.area.regions if r.type == "WINDOW")
        self.uzay = baglam.area.spaces.active
        b, v = self.isk.pose.bones[self.ad], self.isk.animation_data
        baglam.view_layer.update()
        self.yedek = v.action.copy() if v and v.action else None
        self.ilk_kare = self.kare = self.son_kare = sahne.frame_current
        self.ebeveyn0 = self.ebeveyn()
        self.durus0 = b.matrix.copy()
        self.konum_mu = self.ad.startswith("K_el")
        self.yollar = ("location",) if self.konum_mu else ("rotation_quaternion",)
        for yol in self.yollar:
            b.keyframe_insert(yol, frame=self.ilk_kare, group=self.ad)
        self.fare0 = self.fare = self.yumusak = Vector((olay.mouse_x, olay.mouse_y))
        self.t0 = time.perf_counter()
        self.sayac = baglam.window_manager.event_timer_add(1 / fps(sahne), window=baglam.window)
        baglam.window_manager.modal_handler_add(self)
        baglam.workspace.status_text_set(T("Kayıt: fareyi oynatın.  Tıklama ya da Enter = bitir,  Esc = vazgeç"))
        baglam.window.cursor_modal_set("SCROLL_XY")
        return {"RUNNING_MODAL"}

    def ebeveyn(self):
        b = self.isk.pose.bones[self.ad].parent
        return b.matrix @ b.bone.matrix_local.inverted()

    def modal(self, baglam, olay):
        if olay.type == "MOUSEMOVE":
            self.fare = Vector((olay.mouse_x, olay.mouse_y))
        elif olay.type in {"ESC", "RIGHTMOUSE"}:
            self.vazgec()
            return self.bitir(baglam, {"CANCELLED"})
        elif olay.type in {"LEFTMOUSE", "RET", "NUMPAD_ENTER", "SPACE"} and olay.value == "PRESS":
            return self.bitir(baglam, {"FINISHED"})
        elif olay.type == "TIMER":
            sahne = baglam.scene
            kare = self.ilk_kare + int((time.perf_counter() - self.t0) * fps(sahne))
            if kare > self.kare:
                self.kare = min(kare, sahne.frame_end)
                self.yumusak = self.yumusak.lerp(self.fare, .45)
                sahne.frame_set(self.kare)
                self.oynat(baglam, self.yumusak - self.fare0)
                if self.kare >= sahne.frame_end:
                    return self.bitir(baglam, {"FINISHED"})
        return {"RUNNING_MODAL"}

    def oynat(self, baglam, d):
        b = self.isk.pose.bones[self.ad]
        P = self.ebeveyn()
        M = P @ self.ebeveyn0.inverted() @ self.durus0
        ters = self.isk.matrix_world.inverted()
        if self.konum_mu:
            r3 = self.uzay.region_3d
            yer = self.isk.matrix_world @ M.translation
            iz = view3d_utils.location_3d_to_region_2d(self.bolge, r3, yer) or Vector((0, 0))
            M.translation = ters @ view3d_utils.region_2d_to_location_3d(self.bolge, r3, iz + d, yer)
        else:
            k = .006 if self.ad == "K_bas" else .004
            kam = baglam.scene.camera.matrix_world.to_3x3().normalized()
            sinir = (1.2, .65) if self.ad == "K_bas" else (.6, .5)
            yatay, dikey = (max(-s, min(s, x * k)) for x, s in zip(d, sinir))
            D = Matrix.Rotation(-dikey, 3, kam.col[0]) @ Matrix.Rotation(yatay, 3, kam.col[1] if self.ad == "K_bas" else -kam.col[2])
            D = (ters.to_3x3().normalized() @ D @ self.isk.matrix_world.to_3x3().normalized()).to_4x4()
            yer = M.translation.copy()
            M = Matrix.Translation(yer) @ D @ Matrix.Translation(-yer) @ M
        r = b.bone.matrix_local
        yeni = r.inverted() @ P.inverted() @ M
        if self.konum_mu:
            b.location = yeni.translation
        else:
            q = yeni.to_quaternion()
            b.rotation_quaternion = -q if q.dot(b.rotation_quaternion) < 0 else q
        for fc in manken.egriler(self.isk):     # yalnız üstünden geçilen eski anahtarlar silinir, sonrakiler kalır
            if fc.data_path in [f'pose.bones["{self.ad}"].{y}' for y in self.yollar]:
                manken.anahtar_sil(fc, self.son_kare, self.kare)
        for yol in self.yollar:
            b.keyframe_insert(yol, frame=self.kare, group=self.ad)
        self.son_kare = self.kare

    def vazgec(self):
        v = self.isk.animation_data
        if v and v.action:
            simdiki = v.action
            v.action = self.yedek
            if self.yedek:
                v.action_slot = self.yedek.slots[0]
            bpy.data.actions.remove(simdiki)
            self.yedek = None

    def bitir(self, baglam, sonuc):
        baglam.window_manager.event_timer_remove(self.sayac)
        baglam.workspace.status_text_set(None)
        baglam.window.cursor_modal_restore()
        if self.yedek:
            bpy.data.actions.remove(self.yedek)
        if sonuc == {"FINISHED"}:       # üstüne kayıt yapılan hazır hareket artık istemde adıyla anılmasın
            kanal = "kol" + self.ad[-2:] if self.konum_mu else "bas"
            uzeri = manken.cakisanlar(self.isk, kanal, self.ilk_kare, self.kare)
            manken.hareketleri_yaz(self.isk, [h for h in manken.hareketler(self.isk) if h not in uzeri or h[0] in manken.VIDEO.values()])
        baglam.scene.frame_set(self.ilk_kare if sonuc == {"CANCELLED"} else self.kare)
        return sonuc


class KUKLA_OT_video(bpy.types.Operator, ImportHelper):
    """Bir videodaki kişinin baş ve yüz hareketini seçili mankene aktar. Zaman çizgisindeki kareden başlar.
Video bilgisayarınızda okunur, hiçbir yere gönderilmez"""
    bl_idname = "kukla.video"
    bl_label = "Videodan aktar"
    filter_glob: StringProperty(default=VIDEO_UZANTI, options={"HIDDEN"})
    bas: FloatProperty(name="Videoda başlangıç (sn)", description="Videonun başındaki bu kadar saniye atlanır", default=0, min=0,
                       soft_max=60, step=10, precision=1)
    yon: EnumProperty(name="Baş yönü", items=[
        ("DURUS", "Şimdiki duruştan", "Manken şimdiki duruşundan başlar, videodaki kişi ne kadar dönerse o kadar döner"),
        ("AYNEN", "Videodaki gibi", "Videodaki kişi kameraya bakınca manken de kameraya bakar")])
    ayna: BoolProperty(name="Sağı solu çevir", description="Video ayna gibi çekilmişse ya da manken öteki yana dönsün istiyorsanız açın")

    @classmethod
    def poll(cls, baglam):
        return aktif_kukla(baglam) is not None and not surec.calisan()

    def draw(self, baglam):
        y = self.layout
        y.prop(self, "bas")
        y.label(text=T("Baş yönü"), translate=False)
        y.prop(self, "yon", text="")
        y.prop(self, "ayna")

    def engel(self, baglam):
        """Aktarmaya engel bir durum varsa iletisi. Dosya penceresi açıkken sahne değişebilir: onaylanınca yeniden bakılır."""
        sahne = baglam.scene
        if surec.calisan():
            return T(MESGUL)
        if aktif_kukla(baglam) not in manken.kuklalar(sahne):
            return T("Önce bir manken seçin.")
        if not sahne.camera:
            return T("Sahnede kamera yok.")
        if sahne.frame_end - max(sahne.frame_current, sahne.frame_start) + 1 < fps(sahne) / 2:
            return T("Zaman çizgisinde yer kalmadı. Hareketin başlayacağı daha önceki bir kareye gidin.")

    def invoke(self, baglam, olay):
        engel = self.engel(baglam)
        if engel:
            self.report({"ERROR"}, engel)
            return {"CANCELLED"}
        return ImportHelper.invoke(self, baglam, olay)

    def execute(self, baglam):
        sahne, a, isk = baglam.scene, ayar(baglam), aktif_kukla(baglam)
        engel = self.engel(baglam) or (None if Path(self.filepath).is_file() else T("Video bulunamadı."))
        if engel:
            self.report({"ERROR"}, engel)
            return {"CANCELLED"}
        duraksat(baglam)
        f, ilk = fps(sahne), max(sahne.frame_current, sahne.frame_start)
        adet = sahne.frame_end - ilk + 1
        gecici, sahne_adi, kisi, aynen = Path(tempfile.mkdtemp(prefix="kukla_")), sahne.name, isk.name, self.yon == "AYNEN"
        a.durum = ""

        def bitti(kod, hata):
            s = bpy.data.scenes.get(sahne_adi)
            try:
                if not s or kod:
                    s and setattr(s.kukla, "durum", hata or "Videodan hareket okunamadı.")
                    return
                isk = next((o for o in manken.kuklalar(s) if o.name == kisi), None)
                if not isk or not s.camera or bpy.context.scene != s or fps(s) != f:
                    s.kukla.durum = "Bu sırada manken, sahne ya da kare hızı değişti. Videoyu yeniden aktarın."
                    return
                duraksat(bpy.context)
                duzenlemeden_cik(bpy.context)
                veri = json.loads((gecici / "yuz.json").read_text(encoding="utf-8"))
                try:
                    son = manken.videodan(s, isk, ilk, veri, aynen)
                except Exception:
                    traceback.print_exc()
                    s.kukla.durum = "Hareket mankene aktarılamadı. Yarım kaldıysa Ctrl+Z ile geri alın."
                    bpy.ops.ed.undo_push(message=T("Videodan aktar"))
                    return
                s.frame_set(ilk)
                s.kukla.durum = f"{kisi}: videodan {f'{(son - ilk) / f:.1f}'.replace(".", ",")} saniyelik hareket aktarıldı." + (
                    f" Yüz videonun %{round(100 - 100 * veri['gorulen'])} kadarında iyi görünmedi, oraları kontrol edin."
                    if veri["gorulen"] < .75 else "")
                bpy.ops.ed.undo_push(message=T("Videodan aktar"))
            finally:
                shutil.rmtree(gecici, ignore_errors=True)

        komut = [bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "--python", BURASI / "video_islem.py", "--",
                 "--girdi", self.filepath, "--cikti", gecici / "yuz.json", "--modeller", BURASI / "varlik" / "modeller",
                 "--paket", kutuphane(), "--bas", round(self.bas, 3), "--fps", f, "--adet", adet]
        surec.baslat(T("Videodaki hareket okunuyor"), komut + ["--ayna"] * self.ayna, bitti, gecici=gecici)
        return {"FINISHED"}


# ------------------------------------------------------------------ 4. Kling paketi
def foto_kopyala(baglam, hedef):
    """Fotoğrafı videoyla aynı yönde ve Kling'in kabul edeceği boyda (10 MB'tan küçük PNG ya da JPEG) yazar."""
    kaynak, resim, sinir = Path(ayar(baglam).foto), arka_plan(baglam.scene).image, 10_000_000
    gomulu = resim.packed_file
    if gomulu and gomulu.size < sinir:
        yol = hedef / ("foto.png" if gomulu.data[:4] == b"\x89PNG" else "foto.jpg")
        yol.write_bytes(gomulu.data)
    elif not gomulu and kaynak.suffix.lower() in (".png", ".jpg", ".jpeg") and kaynak.exists() and kaynak.stat().st_size < sinir:
        yol = hedef / ("foto" + kaynak.suffix.lower())
        if kaynak != yol:
            shutil.copyfile(kaynak, yol)
    else:
        yol, d = hedef / "foto.jpg", foto_dizisi(resim)
        kat = math.ceil(max(d.shape[:2]) / 3800)
        while True:
            boy, en = (n // kat for n in d.shape[:2])
            resim_yaz(d[:boy * kat, :en * kat].reshape(boy, kat, en, kat, 3).mean((1, 3)), yol)
            if yol.stat().st_size < sinir:
                break
            kat += 1
    if (hedef / "istem.txt").exists():      # aynı klasördeki önceki paketten başka uzantılı fotoğraf kalmasın
        for eski in (hedef / f"foto{u}" for u in (".png", ".jpg", ".jpeg")):
            if eski not in (yol, kaynak):
                eski.unlink(missing_ok=True)
    return yol


def resim_yaz(d, yol, tuval=None):
    """RGB diziyi PNG ya da JPEG yazar. tuval (en, boy, resim eni, resim boyu) verilirse resmi siyah karenin ortasına oturtur."""
    resim = bpy.data.images.new("kukla_gecici", d.shape[1], d.shape[0])
    try:
        rgba = np.ones((*d.shape[:2], 4), np.float32)
        rgba[..., :3] = d[::-1] / 255
        resim.pixels.foreach_set(rgba.ravel())
        if tuval:
            W, H, w, h = tuval
            resim.scale(w, h)
            kucuk, buyuk = np.empty(w * h * 4, np.float32), np.zeros((H, W, 4), np.float32)
            resim.pixels.foreach_get(kucuk)
            x, y = (W - w) // 2, (H - h) // 2
            buyuk[y:y + h, x:x + w] = kucuk.reshape(h, w, 4)
            buyuk[..., 3] = 1
            resim.scale(W, H)
            resim.pixels.foreach_set(buyuk.ravel())
        resim.filepath_raw, resim.file_format = str(yol), "PNG" if yol.suffix == ".png" else "JPEG"
        resim.save(quality=92)
    finally:
        bpy.data.images.remove(resim)


def hareket_ciz(gecici, bitti, *olcu):
    """Sahnenin kopyasını arka plandaki ayrı bir Blender'a çizdirir: gecici/hareket.mp4."""
    bpy.ops.wm.save_as_mainfile(filepath=str(gecici / "sahne.blend"), copy=True, compress=False)
    surec.baslat(T("Hareket videosu çiziliyor"), [bpy.app.binary_path, "-b", "--factory-startup", gecici / "sahne.blend",
                                               "--python-exit-code", "1", "--python", BURASI / "ciz_islem.py", "--",
                                               gecici / "hareket.mp4", *olcu], bitti, gecici=gecici)


class KUKLA_OT_paket(bpy.types.Operator):
    """Kling'e yüklenecek fotoğrafı, hareket videosunu ve istemi hazırla"""
    bl_idname = "kukla.paket"
    bl_label = "Kling paketini hazırla"

    @classmethod
    def poll(cls, baglam):
        return bool(ayar(baglam).foto and manken.kuklalar(baglam.scene)) and not surec.calisan()

    def execute(self, baglam):
        duraksat(baglam)
        duzenlemeden_cik(baglam)
        sahne, a = baglam.scene, ayar(baglam)
        sahne_adi = sahne.name
        try:
            klasor = cikti_klasoru(baglam)
            foto_kopyala(baglam, klasor)
            a.istem = istem.yaz(sahne)
            (klasor / "istem.txt").write_text(a.istem, encoding="utf-8")
        except (OSError, RuntimeError) as e:
            self.report({"ERROR"}, T("Çıktı klasörüne yazılamadı: {e}", e=e))
            return {"CANCELLED"}
        gecici = Path(tempfile.mkdtemp(prefix="kukla_"))
        a.durum = ""

        def bitti(kod, hata):
            s = bpy.data.scenes.get(sahne_adi)
            tamam = not kod and (gecici / "hareket.mp4").exists()
            try:
                if tamam:
                    shutil.move(gecici / "hareket.mp4", klasor / "hareket.mp4")
            except OSError:
                tamam, hata = False, "hareket.mp4 yazılamadı; dosya başka bir programda açık olabilir."
            shutil.rmtree(gecici, ignore_errors=True)
            if s:
                s.kukla.paket = str(klasor) if tamam else s.kukla.paket
                s.kukla.durum = "Kling paketi hazır." if tamam else (hata or "Hareket videosu çizilemedi.")

        hareket_ciz(gecici, bitti)
        return {"FINISHED"}


class KUKLA_OT_istem_kopyala(bpy.types.Operator):
    """İstem metnini panoya kopyala"""
    bl_idname = "kukla.istem_kopyala"
    bl_label = "İstemi kopyala"

    def execute(self, baglam):
        baglam.window_manager.clipboard = ayar(baglam).istem or istem.yaz(baglam.scene)
        self.report({"INFO"}, T("İstem kopyalandı."))
        return {"FINISHED"}


class KUKLA_OT_ac(bpy.types.Operator):
    """Dosyayı ya da klasörü aç"""
    bl_idname = "kukla.ac"
    bl_label = "Aç"
    yol: StringProperty(options={"HIDDEN"})

    def execute(self, baglam):
        if not Path(self.yol).exists():
            self.report({"ERROR"}, T("Bulunamadı; silinmiş ya da taşınmış olabilir."))
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=self.yol)
        return {"FINISHED"}


class KUKLA_OT_durdur(bpy.types.Operator):
    """Süren işi durdur"""
    bl_idname = "kukla.durdur"
    bl_label = "Durdur"

    def execute(self, baglam):
        if surec.durdur():
            ayar(baglam).durum = "Durduruldu."
        return {"FINISHED"}


# ------------------------------------------------------------------ 4. Google Omni ile üretim
def omni_tuvali(sahne):
    """Omni yalnız 16:9 ve 9:16 üretir: (tuval eni, tuval boyu, ortasındaki resmin eni, boyu)."""
    en, boy = sahne.render.resolution_x, sahne.render.resolution_y
    W, H = (1280, 720) if en >= boy else (720, 1280)
    k = min(W / en, H / boy)
    w, h = (2 * round(x * k / 2) for x in (en, boy))
    return (W, H, w, h) if W - w > 12 or H - h > 12 else (W, H, W, H)


def durum_yaz(sahne_adi, metin, **alanlar):
    s = bpy.data.scenes.get(sahne_adi)
    if s:
        for ad, deger in {"durum": metin, **alanlar}.items():
            setattr(s.kukla, ad, deger)


def omni_gonder(sahne_adi, klasor, *secenek):
    """Hazır dosyaları Omni'ye yollar (ya da --surdur ile eski üretimi alır), gelen videoyu kırpıp fotoğraf klasörüne koyar."""
    ham, gecici, foto_yolu = klasor / "ham.mp4", klasor / "kirpik.mp4", bpy.data.scenes[sahne_adi].kukla.foto

    def geldi(kod, metin):
        if kod:
            return durum_yaz(sahne_adi, metin or "Omni üretimi tamamlanamadı.")

        def kirpildi(kod, _):
            hedef = next(y for i in range(1, 10000) if not (y := klasor.parent / f"omni{f'_{i}' if i > 1 else ''}.mp4").exists())
            tamam = not kod and gecici.exists()
            shutil.move(gecici if tamam else ham, hedef)
            for artik in (ham, klasor / "is.json"):
                artik.unlink(missing_ok=True)
            s = bpy.data.scenes.get(sahne_adi)
            ayni = s and s.kukla.foto == foto_yolu      # beklerken başka fotoğrafa geçilmiş olabilir
            durum_yaz(sahne_adi, metin + ("" if tamam else " Siyah kenarları kırpılamadı.")
                      + ("" if ayni else f" Yeri: {hedef}"),
                      **({"omni": str(hedef)} if ayni else {}))

        surec.baslat(T("Video kırpılıyor"), [bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "--python",
                                          BURASI / "kirp_islem.py", "--", ham, gecici,
                                          *(klasor / "olcu.txt").read_text().split()], kirpildi)

    surec.baslat(T("Omni video üretiyor"), [surec.python_yolu(), "-I", BURASI / "vertex_islem.py", "--klasor", klasor, *secenek],
                 geldi, nazik=True)


class KUKLA_OT_omni(bpy.types.Operator):
    """Fotoğrafı ve hareket videosunu Google'ın Omni modeline gönderip videoyu üret. Önce ücreti gösterip onayınızı ister"""
    bl_idname = "kukla.omni"
    bl_label = "Omni ile üret (ücretli)"
    yeni: BoolProperty(name="Onu bırak, yeni üretim başlat (ücretli)", options={"SKIP_SAVE"})
    onay = yarim = False

    @classmethod
    def poll(cls, baglam):
        return bool(ayar(baglam).foto and manken.kuklalar(baglam.scene)) and not surec.calisan() and bpy.app.online_access

    def invoke(self, baglam, olay):
        t = tercih(baglam)
        try:
            self.yarim = (cikti_klasoru(baglam) / "omni" / "is.json").is_file()
            t.vertex_proje = t.vertex_proje or vertex_islem.gcloud("config", "get-value", "project")
        except vertex_islem.Hata as e:
            self.report({"ERROR"}, ceviri.ileti(str(e)))
            return {"CANCELLED"}
        except OSError as e:
            self.report({"ERROR"}, T("Çıktı klasörü açılamadı: {e}", e=e))
            return {"CANCELLED"}
        self.onay = True
        return baglam.window_manager.invoke_props_dialog(self, width=440, title=T("Google Omni ile üretim"), confirm_text=T("Başlat"),
                                                         cancel_default=True, translate=False)

    def draw(self, baglam):
        y, t, a = self.layout, tercih(baglam), ayar(baglam)
        if self.yarim:
            y.label(text=T("Bu fotoğraf için başlatılmış bir üretim var."), icon="INFO", translate=False)
            y.prop(self, "yeni")
            if not self.yeni:
                y.label(text=T("Başlat'a basınca onun sonucu alınır, yeniden ücret alınmaz."), translate=False)
                return
        y.prop(t, "vertex_proje")
        y.prop(t, "vertex_cozunurluk")
        k = y.box().column(align=True)
        dolar = sayi(vertex_islem.tahmin(a.sure, t.vertex_cozunurluk), 2)
        k.label(text=T("Tahmini ücret: {dolar} dolar + vergi ({sure} saniye, {cozunurluk})", dolar=dolar, sure=f"{a.sure:g}",
                       cozunurluk=t.vertex_cozunurluk), icon="INFO", translate=False)
        k.label(text=T("Google Cloud faturanıza yansır; sonucu beğenmeseniz de ücretlidir."), translate=False)
        k = y.column(align=True)
        k.label(text=T("Google'a gönderilecekler: fotoğraf, manken videosu, istem metni."), translate=False)
        k.label(text=T("Google tanınmış kişileri ve çocukları içeren fotoğrafları reddedebilir."), translate=False)
        if len(manken.kuklalar(baglam.scene)) > 2:
            k.label(text=T("Üç ve daha çok kişide yüz benzerliği bozulabilir."), translate=False)

    def execute(self, baglam):
        if not self.onay:
            self.report({"ERROR"}, T("Ücretli üretim yalnız onay penceresinden başlatılır."))
            return {"CANCELLED"}
        duzenlemeden_cik(baglam)
        sahne, a, t = baglam.scene, ayar(baglam), tercih(baglam)
        try:
            klasor, sahne_adi = cikti_klasoru(baglam) / "omni", sahne.name
        except OSError as e:
            self.report({"ERROR"}, T("Çıktı klasörü açılamadı: {e}", e=e))
            return {"CANCELLED"}
        if self.yarim and not self.yeni:
            a.durum = ""
            omni_gonder(sahne_adi, klasor, "--surdur")
            return {"FINISHED"}
        proje, cozunurluk = t.vertex_proje.strip(), t.vertex_cozunurluk
        if not re.fullmatch(r"[a-z0-9][a-z0-9.:-]+", proje):
            self.report({"ERROR"}, T("Google Cloud proje kimliğini yazın, örneğin: video-projem-123456"))
            return {"CANCELLED"}
        duraksat(baglam)
        olcu = W, H, w, h = omni_tuvali(sahne)
        try:
            klasor.mkdir(exist_ok=True)
            resim_yaz(foto_dizisi(arka_plan(sahne).image), klasor / "foto.png", [x * 3 // 2 for x in olcu])
            (klasor / "olcu.txt").write_text(" ".join(map(str, olcu)))
            (klasor / "istem.txt").write_text(istem.yaz(sahne, omni=True, kenar="left and right" if w < W else "top and bottom" if h < H else ""),
                                              encoding="utf-8")
        except (OSError, RuntimeError) as e:
            self.report({"ERROR"}, T("Dosyalar yazılamadı: {e}", e=e))
            return {"CANCELLED"}
        gecici = Path(tempfile.mkdtemp(prefix="kukla_"))
        a.durum = ""

        def cizildi(kod, hata):
            try:
                if kod:
                    return durum_yaz(sahne_adi, hata or "Hareket videosu çizilemedi. Google'a bir şey gönderilmedi.")
                shutil.move(gecici / "hareket.mp4", klasor / "hareket.mp4")
            except OSError:
                return durum_yaz(sahne_adi, "Hareket videosu yazılamadı. Google'a bir şey gönderilmedi.")
            finally:
                shutil.rmtree(gecici, ignore_errors=True)
            omni_gonder(sahne_adi, klasor, "--proje", proje, "--cozunurluk", cozunurluk)

        hareket_ciz(gecici, cizildi, *olcu)
        return {"FINISHED"}


# ------------------------------------------------------------------ 5. karşılaştırma videosu
def oynayan_halkalar(sahne):
    """Her karede hangi halkaların oynadığını bulur; görünüm videosunda onlar sarı yanar."""
    izlenen = ("K_bas", "K_govde", "K_el.L", "K_el.R")
    kisiler, onceki, hiz = manken.kuklalar(sahne), {}, {}
    for kare in range(sahne.frame_start, sahne.frame_end + 1):
        sahne.frame_set(kare)
        for isk in kisiler:
            for ad in izlenen:
                b = isk.pose.bones[ad]
                deger = np.array([*b.location, *b.rotation_quaternion] + ([b[k] * .15 for k in ARAYUZ_KAYDIRAC[:4]] if ad == "K_bas" else []))
                if (isk.name, ad) in onceki:
                    hiz[isk.name, ad, kare] = float(np.abs(deger - onceki[isk.name, ad]).max())
                onceki[isk.name, ad] = deger
    tut = fps(sahne) // 5
    return lambda isk, kare: [ad for ad in izlenen if any(hiz.get((isk.name, ad, k), 0) > .004 for k in range(kare - tut, kare + tut + 1))]


class KUKLA_OT_karsilastir(bpy.types.Operator, ImportHelper):
    """Kling'den indirdiğiniz videoyu seçin; Blender görüntüsüyle alt alta birleştirilir"""
    bl_idname = "kukla.karsilastir"
    bl_label = "Kling sonucunu seç"
    filter_glob: StringProperty(default=VIDEO_UZANTI, options={"HIDDEN"})

    @classmethod
    def poll(cls, baglam):
        return bool(ayar(baglam).foto and manken.kuklalar(baglam.scene)) and not surec.calisan() and baglam.area is not None

    def execute(self, baglam):
        a, ust = ayar(baglam), Path(self.filepath)
        for engel, ileti in ((surec.calisan(), T(MESGUL)), (not ust.is_file(), T("Video bulunamadı.")),
                             (not manken.kuklalar(baglam.scene), T("Önce bir manken ekleyin.")),
                             (not any(gorunumler(baglam)), T("Önce bir 3B görünüm açın."))):
            if engel:
                self.report({"ERROR"}, ileti)
                return {"CANCELLED"}
        duraksat(baglam)
        duzenlemeden_cik(baglam)
        try:
            klasor = cikti_klasoru(baglam)
            cikti = klasor / "karsilastirma.mp4"
            gorunum_ciz(baglam, klasor / "blender_gorunumu.mp4")
        except (OSError, RuntimeError) as e:
            self.report({"ERROR"}, T("Blender görüntüsü çizilemedi: {e}", e=e))
            return {"CANCELLED"}
        sahne_adi, gecici = baglam.scene.name, tempfile.mkdtemp(prefix="kukla_")
        a.durum = ""

        def bitti(kod, hata):
            shutil.rmtree(gecici, ignore_errors=True)
            s = bpy.data.scenes.get(sahne_adi)
            if s:
                s.kukla.sonuc = str(cikti) if not kod else s.kukla.sonuc
                s.kukla.durum = "Karşılaştırma videosu hazır." if not kod else (hata or "Karşılaştırma videosu oluşturulamadı.")

        komut = [bpy.app.binary_path, "-b", "--factory-startup", "--python-exit-code", "1", "--python", BURASI / "karsilastirma.py",
                 "--", "--ust", ust, "--alt", klasor / "blender_gorunumu.mp4", "--yazi_ust", a.yazi_ust, "--yazi_alt", a.yazi_alt,
                 "--cikti", cikti, "--gecici", gecici]
        if a.yz_notu:
            komut += ["--not_metni", T("Üst görüntü yapay zekâ ile üretilmiştir.")]
        surec.baslat(T("Karşılaştırma hazırlanıyor"), komut, bitti, gecici=gecici)
        return {"FINISHED"}


def gorunum_ciz(baglam, yol):
    """3B görünümü telleri ve halkalarıyla videoya çizer (referans videodaki alt pencere)."""
    sahne, r = baglam.scene, baglam.scene.render
    pencere, alan, bolge, uzay = max(gorunumler(baglam), key=lambda g: g[1].width * g[1].height)
    im, ff = r.image_settings, r.ffmpeg
    saklanan = [(n, {k: getattr(n, k) for k in ozellikler}) for n, ozellikler in (
        (r, ("filepath", "use_file_extension", "use_stamp", "film_transparent", "use_border", "resolution_percentage", "use_multiview")),
        (im, ("media_type", "file_format")), (ff, ("format", "codec", "constant_rate_factor", "ffmpeg_preset", "audio_codec")),
        (uzay.shading, ("type", "light", "color_type")),
        (uzay.overlay, ("show_floor", "show_axis_x", "show_axis_y", "show_cursor", "show_extras", "show_bones", "show_overlays", "show_text")),
        (uzay.region_3d, ("view_perspective",)), (sahne, ("use_preview_range", "frame_step", "frame_current")))]
    secim = {isk: ([b.name for b in isk.pose.bones if b.select], isk.data.bones.active and isk.data.bones.active.name)
             for isk in manken.kuklalar(sahne)}
    aktif = aktif_kukla(baglam) or next(iter(secim))
    ap = arka_plan(sahne)
    oynayan = oynayan_halkalar(sahne)

    def yak(s, *_):
        for isk in secim:
            kemik_sec(isk, oynayan(isk, s.frame_current))

    try:
        etkinlestir(baglam, aktif)
        if ap:
            ap.show_background_image = False
        o = uzay.overlay
        o.show_overlays = o.show_floor = o.show_extras = o.show_bones = True
        o.show_axis_x = o.show_axis_y = o.show_cursor = o.show_text = False
        uzay.region_3d.view_perspective = "CAMERA"
        g = uzay.shading
        g.type, g.light, g.color_type = "SOLID", "STUDIO", "MATERIAL"
        sahne.use_preview_range, sahne.frame_step = False, 1
        r.use_border, r.resolution_percentage, r.use_multiview = False, 100, False
        im.media_type, im.file_format = "VIDEO", "FFMPEG"
        ff.format, ff.codec, ff.constant_rate_factor, ff.ffmpeg_preset, ff.audio_codec = "MPEG4", "H264", "HIGH", "GOOD", "NONE"
        r.filepath, r.use_file_extension, r.use_stamp, r.film_transparent = str(yol), False, False, False
        bpy.app.handlers.frame_change_pre.append(yak)
        with baglam.temp_override(window=pencere, area=alan, region=bolge):
            bpy.ops.render.opengl(animation=True, view_context=True)
    finally:
        if yak in bpy.app.handlers.frame_change_pre:
            bpy.app.handlers.frame_change_pre.remove(yak)
        if ap:
            ap.show_background_image = True
        for n, deger in saklanan:
            for k, d in deger.items():
                if k == "frame_current":
                    n.frame_set(d)
                else:
                    setattr(n, k, d)
        if aktif in secim:
            etkinlestir(baglam, aktif)
        for isk, (adlar, etkin) in secim.items():
            kemik_sec(isk, adlar)
            isk.data.bones.active = isk.data.bones.get(etkin or "")


# ------------------------------------------------------------------ ayarlar
SEKME = "Kukla"


def dili_degistir():
    """Eklentiyi seçilen dilde yeniden kaydeder; sahnedeki ayarlar ve mankenler durur."""
    from . import register, unregister
    if not hasattr(bpy.types.Scene, "kukla"):
        return None         # bu arada eklenti kapatılmış
    if surec.calisan() or any(o.bl_idname.startswith("KUKLA_OT") for w in bpy.context.window_manager.windows for o in w.modal_operators):
        return .5           # süren iş bitince
    eski = ceviri.T(SEKME)
    acik = [(alan, b) for w in bpy.context.window_manager.windows for alan in w.screen.areas if alan.type == "VIEW_3D"
            for b in alan.regions if b.type == "UI" and b.active_panel_category == eski]
    unregister()
    register()
    for pencere in bpy.context.window_manager.windows:
        for alan in pencere.screen.areas:
            alan.tag_redraw()
    if acik and ceviri.T(SEKME) != eski:
        bpy.app.timers.register(lambda: sekmeyi_ac(acik), first_interval=.1)
    return None


def sekmeyi_ac(acik):
    """Sekmenin adı dille değişir; açık olduğu yerlerde yeni adıyla yeniden açar. Önce yeni sekmelerin çizilmiş olması gerekir."""
    for _, bolge in acik:
        try:
            bolge.active_panel_category = ceviri.T(SEKME)
        except (TypeError, AttributeError, ReferenceError):
            pass            # yan panel kapatılmış ya da henüz çizilmemiş


def dil_degisti(self, baglam):
    # Sınıf kendi ayarı değişirken kaldırılamaz; işlem bitince yapılır.
    baglam.preferences.is_dirty = True
    if not bpy.app.timers.is_registered(dili_degistir):
        bpy.app.timers.register(dili_degistir, first_interval=.05, persistent=True)


class KuklaTercih(bpy.types.AddonPreferences):
    bl_idname = __package__
    dil: EnumProperty(name="Dil / Language", description="Eklentinin arayüz dili", items=ceviri.SECENEKLER, update=dil_degisti)
    vertex_proje: StringProperty(name="Google projesi", description="Ücretin yazılacağı projenin kimliği (Project ID)")
    vertex_cozunurluk: EnumProperty(name="Çözünürlük", default="720p", items=[
        ("360p", "360p", "Ucuz deneme"), ("720p", "720p", "Standart"), ("1080p", "1080p", "Yüksek")])

    def draw(self, baglam):
        self.layout.prop(self, "dil")
        self.layout.prop(self, "vertex_proje")
        self.layout.prop(self, "vertex_cozunurluk")


class KuklaAyar(bpy.types.PropertyGroup):
    foto: StringProperty(name="Fotoğraf")
    saydamlik: FloatProperty(name="Fotoğraf", description="Arkadaki fotoğrafın görünürlüğü", default=.75, min=0, max=1,
                             subtype="FACTOR", update=saydamlik_degisti)
    fov: FloatProperty(name="Görüş açısı", description="Fotoğrafı çeken merceğin dikey görüş açısı. Emin değilseniz değiştirmeyin",
                       default=math.radians(35), min=math.radians(10), max=math.radians(90), subtype="ANGLE", update=fov_degisti)
    sure: FloatProperty(name="Süre (sn)", description="Kling 3 ile 10 saniye arasında hareket videosu ister", default=5, min=3, max=10,
                        step=50, precision=1, update=sure_degisti)
    kare_hizi: EnumProperty(name="Kare hızı", items=[("24", "24", "Sinema"), ("30", "30", "Standart"), ("60", "60", "Akıcı")], default="30",
                            update=sure_degisti)
    kime: EnumProperty(name="Kime", items=[("SECILI", "Seçili kişi", "Yalnız seçili mankene uygula"),
                                           ("HERKES", "Herkes", "Bütün mankenlere uygula")])
    hiz: FloatProperty(name="Geçiş (sn)", description="Hazır hareketlerin geçiş süresi", default=.6, min=.1, max=3, step=10, precision=1)
    klasor: StringProperty(name="Klasör", description="Boş bırakılırsa Videolar › Kukla Stüdyosu", subtype="DIR_PATH")
    yazi_ust: StringProperty(name="Üst yazı", default="Motion Transfer (Hareket aktarımı) / AI sonucu")
    yazi_alt: StringProperty(name="Alt yazı", default="Blender (3B Modelleme ve İskeletlendirme)")
    yz_notu: BoolProperty(name="“Yapay zekâ ile üretilmiştir” notu", default=True)
    durum: StringProperty()     # hep Türkçe durur, çizilirken ceviri.ileti ile çevrilir
    istem: StringProperty()
    paket: StringProperty()
    sonuc: StringProperty()
    omni: StringProperty()


def sekil_ozelligi(anahtar, **k):
    """Gövde biçimini Türkçe açıklamalı bir kaydıraca bağlar."""
    def oku(isk):
        return manken.govde(isk).data.shape_keys.key_blocks[anahtar].value if manken.saglam(isk) else 0.

    def yaz(isk, deger):
        if manken.saglam(isk):
            manken.govde(isk).data.shape_keys.key_blocks[anahtar].value = deger

    return FloatProperty(min=0, max=1, subtype="FACTOR", get=oku, set=yaz, **k)


def takim_ozelligi(takim, **k):
    """Halka takımını göster/gizle düğmesi."""
    def oku(isk):
        return isk.data.collections[takim].is_visible if manken.saglam(isk) else False

    def yaz(isk, deger):
        if manken.saglam(isk):
            isk.data.collections[takim].is_visible = deger

    return BoolProperty(get=oku, set=yaz, **k)


NESNE_OZELLIK = {
    "kukla_kadin": sekil_ozelligi("kadin", name="Kadın beden", description="Omuz, bel ve göğüs biçimini kadın bedenine yaklaştırır"),
    "kukla_kilo": sekil_ozelligi("kilo", name="Kilo", description="Gövdeyi, kolları ve bacakları kalınlaştırır"),
    "kukla_halka": takim_ozelligi("Halkalar", name="Halkalar", description="Baş, gövde, el ve ayak halkalarını göster"),
    "kukla_ayrinti": takim_ozelligi("Ayrintilar", name="Dirsek, diz", description="Dirsek ve dizin baktığı yönü ayarlayan noktaları göster"),
    "kukla_parmak": takim_ozelligi("Parmaklar", name="Parmaklar", description="Parmakları tek tek döndürmek için denetimlerini göster"),
    "kukla_tanim": StringProperty(name="Tanım",
                                  description="Yapay zekânın kişiyi ayırt etmesi için kısa İngilizce tarif, örneğin: man with a red hat"),
}


def boy_oku(isk):
    return isk.scale.x


def boy_yaz(isk, deger):
    """Yüz fotoğraftaki yerinde kalacak biçimde bütün mankeni ölçekler."""
    bas = isk.matrix_world @ isk.pose.bones["bas"].head if "olcut" in isk else isk.location.copy()
    isk.location = bas + (isk.location - bas) * (deger / isk.scale.x)
    isk.scale = (deger,) * 3


def bas_oku(isk):
    return isk.pose.bones["K_bas"].scale.x if "olcut" in isk else 1.


def bas_yaz(isk, deger):
    if "olcut" in isk:
        isk.pose.bones["K_bas"].scale = (deger,) * 3


NESNE_OZELLIK |= {
    "kukla_boy": FloatProperty(name="Boy", description="Mankenin boyu. Yüz yerinde kalır", min=.2, max=4, soft_min=.5, soft_max=1.6,
                               step=1, precision=2, get=boy_oku, set=boy_yaz),
    "kukla_bas": FloatProperty(name="Baş boyu", description="Başın gövdeye göre büyüklüğü", min=.4, max=2.5, soft_min=.7, soft_max=1.5,
                               step=1, precision=2, get=bas_oku, set=bas_yaz),
}

SINIFLAR = (KuklaTercih, KuklaAyar, KUKLA_OT_foto, KUKLA_OT_algila, KUKLA_OT_ekle, KUKLA_OT_sil, KUKLA_OT_sec, KUKLA_OT_tasi,
            KUKLA_OT_derinlik, KUKLA_OT_hareket, KUKLA_OT_anahtar, KUKLA_OT_temizle, KUKLA_OT_canlilik, KUKLA_OT_sabitle, KUKLA_OT_canli,
            KUKLA_OT_video, KUKLA_OT_paket, KUKLA_OT_istem_kopyala, KUKLA_OT_ac, KUKLA_OT_durdur, KUKLA_OT_omni, KUKLA_OT_karsilastir)


@bpy.app.handlers.persistent
def dosya_degisiyor(*_):
    surec.birak()


def _sahipsiz_temizle():
    manken.sahipsizleri_sil(bpy.context.scene)


@bpy.app.handlers.persistent
def sahne_degisti(sahne, *_):
    """Manken X ya da Delete ile silinince yalnız iskeleti gider; gövdesi fotoğrafın önünde kalmasın."""
    if manken.sahipsizler(sahne) and not bpy.app.timers.is_registered(_sahipsiz_temizle):
        bpy.app.timers.register(_sahipsiz_temizle, first_interval=.01)


def secili_dil():
    """Kayıtlı dil seçimi; okumak için ayar sınıfının geçici olarak kaydedilmesi gerekir."""
    bpy.utils.register_class(KuklaTercih)
    try:
        eklenti = bpy.context.preferences.addons.get(__package__)
        return eklenti.preferences.dil if eklenti and eklenti.preferences else "OTOMATIK"
    finally:
        bpy.utils.unregister_class(KuklaTercih)


def kaydet():
    ceviri.dili_sec(secili_dil())
    for s in SINIFLAR:
        ceviri.sinif_kaydet(s)
    for ad, ozellik in NESNE_OZELLIK.items():
        setattr(bpy.types.Object, ad, ceviri.ozellik(ozellik))
    bpy.app.handlers.depsgraph_update_post.append(sahne_degisti)
    bpy.types.Scene.kukla = PointerProperty(type=KuklaAyar)
    bpy.app.handlers.load_pre.append(dosya_degisiyor)


def kaldir():
    surec.birak()
    bpy.app.handlers.load_pre.remove(dosya_degisiyor)
    bpy.app.handlers.depsgraph_update_post.remove(sahne_degisti)
    for ad in NESNE_OZELLIK:
        delattr(bpy.types.Object, ad)
    del bpy.types.Scene.kukla
    for s in reversed(SINIFLAR):
        bpy.utils.unregister_class(s)
