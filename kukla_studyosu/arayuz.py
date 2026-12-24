# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""3B görünümün yan panelindeki "Kukla" sekmesi."""

from pathlib import Path

import bpy

from . import ceviri, islemler, manken, surec
from .ceviri import T

YUZ = (("gulumseme", "Gülümseme"), ("dis_goster", "Dişler"), ("agiz_ac", "Ağız"), ("dudak_buz", "Dudak büz"),
       ("kas_kaldir", "Kaş kaldır"), ("kas_cat", "Kaş çat"), ("uzgun", "Üzgün"), ("goz_kis", "Göz kıs"))
SIMGE = {"KAMERA": "HIDE_OFF", "GULUMSE": "HEART", "SALLA_R": "VIEW_PAN", "SALLA_L": "VIEW_PAN", "EVET": "CHECKMARK", "HAYIR": "X",
         "KIRP": "HIDE_ON", "TEKKIRP": "HIDE_ON", "SASIR": "ERROR", "SAKIN": "LOOP_BACK", "FOTO": "IMAGE_DATA"}


class Panel:
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", islemler.SEKME


class KUKLA_PT_foto(Panel, bpy.types.Panel):
    bl_label = "1. Fotoğraf"

    def draw_header_preset(self, baglam):
        self.layout.prop_menu_enum(islemler.tercih(baglam), "dil", text=ceviri.dil, translate=False)

    def draw(self, baglam):
        y, a = self.layout, islemler.ayar(baglam)
        y.operator("kukla.foto", icon="IMAGE_DATA", text=Path(a.foto).name if a.foto else T("Fotoğraf seç"), translate=False)
        if a.foto:
            y.prop(a, "saydamlik", slider=True)
            s = y.row(align=True)
            s.prop(a, "sure")
            s.prop(a, "kare_hizi", text="")
            y.prop(a, "fov")
            if baglam.region_data and baglam.region_data.view_perspective != "CAMERA":
                y.operator("view3d.view_camera", icon="CAMERA_DATA", text=T("Fotoğraf görünümüne dön"), translate=False)
        p = surec.calisan()
        if p:
            s = y.row(align=True)
            s.progress(factor=p.oran, text=T("{ad}… %{oran}", ad=p.ad, oran=round(p.oran * 100)), translate=False)
            s.operator("kukla.durdur", text="", icon="X")
        elif a.durum:
            yaz(y.box(), baglam, ceviri.ileti(a.durum))


class KUKLA_PT_kisiler(Panel, bpy.types.Panel):
    bl_label = "2. Kişiler"

    @classmethod
    def poll(cls, baglam):
        return bool(islemler.ayar(baglam).foto)

    def draw(self, baglam):
        y = self.layout
        kisiler, secili = manken.kuklalar(baglam.scene), islemler.aktif_kukla(baglam)
        s = y.row(align=True)
        s.operator("kukla.algila", icon="VIEWZOOM", text=T("Yeniden algıla") if kisiler else T("Kişileri algıla"), translate=False)
        s.operator("kukla.ekle", icon="ADD", text=T("Elle ekle"), translate=False)
        for isk in kisiler:
            s = y.row(align=True)
            s.operator("kukla.sec", text=isk.name, icon="OUTLINER_OB_ARMATURE", depress=isk == secili, translate=False).ad = isk.name
            s.prop(isk, "kukla_tanim", text="", placeholder=T("ör. red hat"), translate=False)
        if not secili:
            return
        k = y.box().column(align=True)
        s = k.row(align=True)
        s.operator("kukla.tasi", icon="ARROW_LEFTRIGHT", text=T("Taşı"), translate=False)
        s.operator("kukla.derinlik", icon="TRIA_DOWN", text=T("Öne"), translate=False).oran = .93
        s.operator("kukla.derinlik", icon="TRIA_UP", text=T("Arkaya"), translate=False).oran = 1 / .93
        s.operator("kukla.sil", icon="TRASH", text="")
        s = k.row(align=True)
        s.prop(secili, "kukla_boy", slider=True)
        s.prop(secili, "kukla_bas", slider=True)
        k.prop(secili, "kukla_kadin", slider=True)
        k.prop(secili, "kukla_kilo", slider=True)
        s = k.row(align=True)
        for ad in ("kukla_halka", "kukla_ayrinti", "kukla_parmak"):
            s.prop(secili, ad, toggle=True)


class KUKLA_PT_hareket(Panel, bpy.types.Panel):
    bl_label = "3. Hareket"

    @classmethod
    def poll(cls, baglam):
        return bool(manken.kuklalar(baglam.scene))

    def draw(self, baglam):
        y, a, isk = self.layout, islemler.ayar(baglam), islemler.aktif_kukla(baglam)
        s = y.row(align=True)
        s.prop(a, "kime", expand=True)
        izgara = y.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        for tur, ad, _ in islemler.HAREKETLER:
            izgara.operator("kukla.hareket", text=T(ad), icon=SIMGE[tur], translate=False).tur = tur
        izgara.operator("kukla.canlilik", icon="FORCE_WIND")
        y.prop(a, "hiz")
        if not isk:
            y.label(text=T("Yüz ve kayıt için bir manken seçin."), icon="INFO", translate=False)
            return
        k = y.box().column(align=True)
        s = k.row(align=True)
        kemik = baglam.active_pose_bone
        for ad, metin in (("K_bas", T("Baş")), ("K_govde", T("Gövde")), ("K_el.R", T("Sağ el")), ("K_el.L", T("Sol el"))):
            o = s.operator("kukla.sec", text=metin, depress=bool(kemik and kemik.name == ad), translate=False)
            o.ad, o.halka = isk.name, ad
        if kemik and kemik.name in ("K_bas", "K_govde"):
            k.label(text=T("Çevirmek: R, R    Yana yatırmak: R"), icon="INFO", translate=False)
        s = k.row(align=True)
        s.operator("kukla.canli", icon="REC")
        s.operator("kukla.video", icon="FILE_MOVIE")
        s = k.row(align=True)
        for yan, metin in (("R", T("Sağ eli sabitle")), ("L", T("Sol eli sabitle"))):
            s.operator("kukla.sabitle", text=metin, icon="PINNED" if isk.pose.bones["K_el." + yan]["sabit"] > .5 else "UNPINNED", translate=False).yan = yan
        b = isk.pose.bones["K_bas"]
        k = y.column(align=True)
        for ad, metin in YUZ:
            k.prop(b, f'["{ad}"]', text=T(metin), slider=True, translate=False)
        s = k.row(align=True)
        s.prop(b, '["goz_kapat_R"]', text=T("Sağ göz"), slider=True, translate=False)
        s.prop(b, '["goz_kapat_L"]', text=T("Sol göz"), slider=True, translate=False)
        k.prop(b, '["bakis_x"]', text=T("Bakış yatay"), slider=True, translate=False)
        k.prop(b, '["bakis_y"]', text=T("Bakış dikey"), slider=True, translate=False)
        s = y.row(align=True)
        s.operator("kukla.anahtar", icon="KEY_HLT")
        s.operator("kukla.temizle", icon="TRASH")


class KUKLA_PT_kling(Panel, bpy.types.Panel):
    bl_label = "4. Yapay zekâ videosu"

    @classmethod
    def poll(cls, baglam):
        return bool(manken.kuklalar(baglam.scene))

    def draw(self, baglam):
        y, a = self.layout, islemler.ayar(baglam)
        y.prop(a, "klasor")
        y.operator("kukla.paket", icon="PACKAGE")
        if a.paket:
            k = y.box().column(align=True)
            tek = len(manken.kuklalar(baglam.scene)) == 1
            yaz(k, baglam, T("Kling'de {bolum} bölümünü açın. Fotoğrafı görsel, hareket videosunu referans video olarak yükleyip istemi "
                             "yapıştırın.", bolum="Motion Control" if tek else T("Omni (çoklu referans)")))
            s = k.row(align=True)
            s.operator("kukla.istem_kopyala", icon="COPYDOWN")
            s.operator("kukla.ac", icon="FILE_FOLDER", text=T("Klasörü aç"), translate=False).yol = a.paket
            k.operator("wm.url_open", icon="URL", text=T("Kling'i aç"), translate=False).url = "https://kling.ai"
        y.separator()
        if bpy.app.online_access:
            y.operator("kukla.omni", icon="WORLD")
        else:
            yaz(y, baglam, T("Google Omni ile doğrudan üretim için Blender'ın internet erişimine izin verin (Allow Online Access)."))
            y.operator("screen.userpref_show", icon="PREFERENCES", text=T("İzin ayarını aç"), translate=False).section = "SYSTEM"
        if a.omni:
            y.operator("kukla.ac", icon="PLAY", text=T("Omni videosunu aç"), translate=False).yol = a.omni


class KUKLA_PT_sonuc(Panel, bpy.types.Panel):
    bl_label = "5. Karşılaştırma videosu"

    @classmethod
    def poll(cls, baglam):
        return bool(manken.kuklalar(baglam.scene))

    def draw(self, baglam):
        y, a = self.layout, islemler.ayar(baglam)
        y.prop(a, "yazi_ust", text=T("Üst"), translate=False)
        y.prop(a, "yazi_alt", text=T("Alt"), translate=False)
        y.prop(a, "yz_notu")
        yaz(y, baglam, T("Görüntü çizilirken Blender yarım dakika kadar yanıt vermez."))
        y.operator("kukla.karsilastir", icon="SEQ_STRIP_DUPLICATE", text=T("Kling sonucunu seç ve birleştir"), translate=False)
        if a.omni:
            s = y.row()
            s.operator_context = "EXEC_DEFAULT"
            s.operator("kukla.karsilastir", icon="SEQ_STRIP_DUPLICATE", text=T("Omni videosuyla birleştir"), translate=False).filepath = a.omni
        if a.sonuc:
            y.operator("kukla.ac", icon="PLAY", text=T("Videoyu aç"), translate=False).yol = a.sonuc


def yaz(y, baglam, metin):
    """Uzun metni panel genişliğine göre satırlara böler."""
    k, sigan, satir = y.column(align=True), max(18, int(baglam.region.width / (7.2 * baglam.preferences.system.ui_scale))), ""
    for kelime in metin.split():
        if satir and len(satir) + len(kelime) + 1 > sigan:
            k.label(text=satir, translate=False)
            satir = kelime
        else:
            satir = f"{satir} {kelime}".strip()
    k.label(text=satir, translate=False)


SINIFLAR = (KUKLA_PT_foto, KUKLA_PT_kisiler, KUKLA_PT_hareket, KUKLA_PT_kling, KUKLA_PT_sonuc)


def kaydet():
    for s in SINIFLAR:
        ceviri.sinif_kaydet(s)


def kaldir():
    for s in reversed(SINIFLAR):
        bpy.utils.unregister_class(s)
