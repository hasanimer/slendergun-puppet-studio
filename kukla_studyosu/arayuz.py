# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""3B görünümün yan panelindeki "Kukla" sekmesi."""

from pathlib import Path

import bpy

from . import islemler, manken, surec

YUZ = (("gulumseme", "Gülümseme"), ("dis_goster", "Dişler"), ("agiz_ac", "Ağız"), ("dudak_buz", "Dudak büz"),
       ("kas_kaldir", "Kaş kaldır"), ("kas_cat", "Kaş çat"), ("uzgun", "Üzgün"), ("goz_kis", "Göz kıs"))
SIMGE = {"KAMERA": "HIDE_OFF", "GULUMSE": "HEART", "SALLA_R": "VIEW_PAN", "SALLA_L": "VIEW_PAN", "EVET": "CHECKMARK", "HAYIR": "X",
         "KIRP": "HIDE_ON", "TEKKIRP": "HIDE_ON", "SASIR": "ERROR", "SAKIN": "LOOP_BACK", "FOTO": "IMAGE_DATA"}


class Panel:
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Kukla"


class KUKLA_PT_foto(Panel, bpy.types.Panel):
    bl_label = "1. Fotoğraf"

    def draw(self, baglam):
        y, a = self.layout, islemler.ayar(baglam)
        y.operator("kukla.foto", icon="IMAGE_DATA", text=Path(a.foto).name if a.foto else "Fotoğraf seç")
        if a.foto:
            y.prop(a, "saydamlik", slider=True)
            s = y.row(align=True)
            s.prop(a, "sure")
            s.prop(a, "kare_hizi", text="")
            y.prop(a, "fov")
            if baglam.region_data and baglam.region_data.view_perspective != "CAMERA":
                y.operator("view3d.view_camera", icon="CAMERA_DATA", text="Fotoğraf görünümüne dön")
        p = surec.calisan()
        if p:
            s = y.row(align=True)
            s.progress(factor=p.oran, text=f"{p.ad}… %{p.oran * 100:.0f}")
            s.operator("kukla.durdur", text="", icon="X")
        elif a.durum:
            yaz(y.box(), baglam, a.durum)


class KUKLA_PT_kisiler(Panel, bpy.types.Panel):
    bl_label = "2. Kişiler"

    @classmethod
    def poll(cls, baglam):
        return bool(islemler.ayar(baglam).foto)

    def draw(self, baglam):
        y = self.layout
        kisiler, secili = manken.kuklalar(baglam.scene), islemler.aktif_kukla(baglam)
        s = y.row(align=True)
        s.operator("kukla.algila", icon="VIEWZOOM", text="Yeniden algıla" if kisiler else "Kişileri algıla")
        s.operator("kukla.ekle", icon="ADD", text="Elle ekle")
        for isk in kisiler:
            s = y.row(align=True)
            s.operator("kukla.sec", text=isk.name, icon="OUTLINER_OB_ARMATURE", depress=isk == secili).ad = isk.name
            s.prop(isk, "kukla_tanim", text="", placeholder="ör. red hat")
        if not secili:
            return
        k = y.box().column(align=True)
        s = k.row(align=True)
        s.operator("kukla.tasi", icon="ARROW_LEFTRIGHT", text="Taşı")
        s.operator("kukla.derinlik", icon="TRIA_DOWN", text="Öne").oran = .93
        s.operator("kukla.derinlik", icon="TRIA_UP", text="Arkaya").oran = 1 / .93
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
            izgara.operator("kukla.hareket", text=ad, icon=SIMGE[tur]).tur = tur
        izgara.operator("kukla.canlilik", icon="FORCE_WIND")
        y.prop(a, "hiz")
        if not isk:
            y.label(text="Yüz ve kayıt için bir manken seçin.", icon="INFO")
            return
        k = y.box().column(align=True)
        s = k.row(align=True)
        kemik = baglam.active_pose_bone
        for ad, metin in (("K_bas", "Baş"), ("K_govde", "Gövde"), ("K_el.R", "Sağ el"), ("K_el.L", "Sol el")):
            o = s.operator("kukla.sec", text=metin, depress=bool(kemik and kemik.name == ad))
            o.ad, o.halka = isk.name, ad
        if kemik and kemik.name in ("K_bas", "K_govde"):
            k.label(text="Çevirmek: R, R    Yana yatırmak: R", icon="INFO")
        s = k.row(align=True)
        s.operator("kukla.canli", icon="REC")
        s.operator("kukla.video", icon="FILE_MOVIE")
        s = k.row(align=True)
        for yan, metin in (("R", "Sağ eli sabitle"), ("L", "Sol eli sabitle")):
            s.operator("kukla.sabitle", text=metin, icon="PINNED" if isk.pose.bones["K_el." + yan]["sabit"] > .5 else "UNPINNED").yan = yan
        b = isk.pose.bones["K_bas"]
        k = y.column(align=True)
        for ad, metin in YUZ:
            k.prop(b, f'["{ad}"]', text=metin, slider=True)
        s = k.row(align=True)
        s.prop(b, '["goz_kapat_R"]', text="Sağ göz", slider=True)
        s.prop(b, '["goz_kapat_L"]', text="Sol göz", slider=True)
        k.prop(b, '["bakis_x"]', text="Bakış yatay", slider=True)
        k.prop(b, '["bakis_y"]', text="Bakış dikey", slider=True)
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
            yaz(k, baglam, "Kling'de " + ("Motion Control" if tek else "Omni (çoklu referans)") +
                " bölümünü açın. Fotoğrafı görsel, hareket videosunu referans video olarak yükleyip istemi yapıştırın.")
            s = k.row(align=True)
            s.operator("kukla.istem_kopyala", icon="COPYDOWN")
            s.operator("kukla.ac", icon="FILE_FOLDER", text="Klasörü aç").yol = a.paket
            k.operator("wm.url_open", icon="URL", text="Kling'i aç").url = "https://kling.ai"
        y.separator()
        if bpy.app.online_access:
            y.operator("kukla.omni", icon="WORLD")
        else:
            yaz(y, baglam, "Google Omni ile doğrudan üretim için Blender'ın internet erişimine izin verin (Allow Online Access).")
            y.operator("screen.userpref_show", icon="PREFERENCES", text="İzin ayarını aç").section = "SYSTEM"
        if a.omni:
            y.operator("kukla.ac", icon="PLAY", text="Omni videosunu aç").yol = a.omni


class KUKLA_PT_sonuc(Panel, bpy.types.Panel):
    bl_label = "5. Karşılaştırma videosu"

    @classmethod
    def poll(cls, baglam):
        return bool(manken.kuklalar(baglam.scene))

    def draw(self, baglam):
        y, a = self.layout, islemler.ayar(baglam)
        y.prop(a, "yazi_ust", text="Üst")
        y.prop(a, "yazi_alt", text="Alt")
        y.prop(a, "yz_notu")
        yaz(y, baglam, "Görüntü çizilirken Blender yarım dakika kadar yanıt vermez.")
        y.operator("kukla.karsilastir", icon="SEQ_STRIP_DUPLICATE", text="Kling sonucunu seç ve birleştir")
        if a.omni:
            s = y.row()
            s.operator_context = "EXEC_DEFAULT"
            s.operator("kukla.karsilastir", icon="SEQ_STRIP_DUPLICATE", text="Omni videosuyla birleştir").filepath = a.omni
        if a.sonuc:
            y.operator("kukla.ac", icon="PLAY", text="Videoyu aç").yol = a.sonuc


def yaz(y, baglam, metin):
    """Uzun metni panel genişliğine göre satırlara böler."""
    k, sigan, satir = y.column(align=True), max(18, int(baglam.region.width / (7.2 * baglam.preferences.system.ui_scale))), ""
    for kelime in metin.split():
        if satir and len(satir) + len(kelime) + 1 > sigan:
            k.label(text=satir)
            satir = kelime
        else:
            satir = f"{satir} {kelime}".strip()
    k.label(text=satir)


SINIFLAR = (KUKLA_PT_foto, KUKLA_PT_kisiler, KUKLA_PT_hareket, KUKLA_PT_kling, KUKLA_PT_sonuc)


def kaydet():
    for s in SINIFLAR:
        bpy.utils.register_class(s)


def kaldir():
    for s in reversed(SINIFLAR):
        bpy.utils.unregister_class(s)
