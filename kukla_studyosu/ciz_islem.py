# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Arka plan Blender'ında çalışır: sahnenin temiz (halkasız, telsiz) hareket videosunu çizer.

blender -b kopya.blend --python ciz_islem.py -- cikti.mp4 [TUVAL_EN TUVAL_BOY RESIM_EN RESIM_BOY]

Ölçüler verilirse sahne, siyah kenarlı daha büyük bir karenin ortasına çizilir.
"""

import math
import sys

import bpy

sahne = bpy.context.scene
CIKTI, *OLCU = sys.argv[sys.argv.index("--") + 1:]
ZEMIN, TEN = .045, .42


def ilerleme(sahne, *_):
    n = sahne.frame_end - sahne.frame_start + 1
    print(f"ILERLEME {(sahne.frame_current - sahne.frame_start + 1) / n:.3f}", flush=True)


for nesne in sahne.objects:
    # yalnız mankenler görünür: kullanıcının sahnesindeki başka şeyler videoya girmesin
    nesne.hide_render = not (nesne.type == "MESH" and nesne.parent and "olcut" in nesne.parent and "tel" not in nesne)
# kullanıcının sahne ayarları videoyu değiştirmesin
katman = bpy.context.view_layer
for k in sahne.view_layers:
    k.use = k == katman
for k in [bpy.data.collections.get("Kuklalar")]:
    k.hide_render = k.hide_viewport = False
    for c in katman.layer_collection.children:
        if c.collection == k:
            c.exclude = c.hide_viewport = False
for isaret in sahne.timeline_markers:
    isaret.camera = None
sahne.camera = next((o for o in sahne.objects if o.type == "CAMERA" and o.name.startswith("Kukla kamerası")), sahne.camera)
sahne.use_preview_range, sahne.frame_step = False, 1
for m in bpy.data.materials:
    if m.name.startswith("Kukla_Ten"):
        m.diffuse_color = (TEN, TEN, TEN, 1)
if not sahne.world:
    sahne.world = bpy.data.worlds.new("Zemin")
sahne.world.color = (ZEMIN,) * 3

r = sahne.render
r.engine = "BLENDER_WORKBENCH"
r.film_transparent = r.use_compositing = r.use_sequencer = r.use_stamp = r.use_border = False
r.use_multiview = r.use_single_layer = False
r.resolution_percentage = r.frame_map_old = r.frame_map_new = 100
r.pixel_aspect_x = r.pixel_aspect_y = r.fps_base = 1
if OLCU:
    W, H, w, h = map(int, OLCU)
    kam = sahne.camera.data
    kam.sensor_fit = "VERTICAL"
    kam.angle = 2 * math.atan(math.tan(kam.angle / 2) * H / h)
    r.resolution_x, r.resolution_y = W, H
    r.use_border, r.use_crop_to_border = True, False    # sınırın dışı siyah kalır
    r.border_min_x, r.border_max_x = .5 - w / W / 2, .5 + w / W / 2
    r.border_min_y, r.border_max_y = .5 - h / H / 2, .5 + h / H / 2
g = sahne.display.shading
g.light, g.color_type, g.show_cavity, g.cavity_type = "STUDIO", "MATERIAL", True, "BOTH"
g.show_shadows = g.show_object_outline = g.show_xray = g.show_backface_culling = False
sahne.display.render_aa = "16"
sahne.view_settings.view_transform = "Standard"
sahne.view_settings.look = "None"
sahne.view_settings.use_curve_mapping = False
sahne.view_settings.exposure, sahne.view_settings.gamma = 0, 1

im = r.image_settings
im.media_type = "VIDEO"
im.color_management = "FOLLOW_SCENE"
im.file_format = "FFMPEG"
r.ffmpeg.format, r.ffmpeg.codec = "MPEG4", "H264"
r.ffmpeg.constant_rate_factor, r.ffmpeg.ffmpeg_preset = "HIGH", "GOOD"
r.ffmpeg.audio_codec = "NONE"
r.use_file_extension = False
r.filepath = CIKTI
bpy.app.handlers.render_post.append(ilerleme)
bpy.ops.render.render(animation=True)
