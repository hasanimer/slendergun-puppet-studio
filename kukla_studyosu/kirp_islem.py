# SPDX-FileCopyrightText: 2026 hasanimer
# SPDX-License-Identifier: GPL-3.0-or-later

"""Arka plan Blender'ında çalışır: Omni sonucunun siyah kenarlarını atar, videoyu fotoğrafın oranına döndürür.

blender -b --factory-startup --python kirp_islem.py -- ham.mp4 cikti.mp4 TUVAL_EN TUVAL_BOY RESIM_EN RESIM_BOY
"""

import shutil
import sys

import bpy

ham, cikti, *olcu = sys.argv[sys.argv.index("--") + 1:]
W, H, w, h = map(int, olcu)
sahne = bpy.context.scene
seritler = sahne.sequence_editor_create().strips
video = seritler.new_movie("Video", ham, 1, 1, fit_method="ORIGINAL")
if not video.fps:
    sys.exit(f"Omni'nin gönderdiği video okunamadı: {ham}")
en, boy = video.elements[0].orig_width, video.elements[0].orig_height
if (w, h) == (W, H) or abs(en / boy - W / H) > .03:     # kenar yok ya da Omni başka oranda video yollamış
    shutil.copyfile(ham, cikti)
    sys.exit(0)

r = sahne.render
r.resolution_x, r.resolution_y, r.resolution_percentage = 2 * round(en * w / W / 2), 2 * round(boy * h / H / 2), 100
r.fps = round(video.fps)
r.fps_base = r.fps / video.fps
r.dither_intensity = 0
sahne.frame_start, sahne.frame_end = 1, video.content_duration
sahne.view_settings.view_transform = "Standard"
sahne.sequencer_colorspace_settings.name = "sRGB"
ses = seritler.new_sound("Ses", ham, 2, 1)
sesli = ses.sound.channels != "INVALID"
if not sesli:
    seritler.remove(ses)
r.image_settings.media_type = "VIDEO"
f = r.ffmpeg
f.format, f.codec, f.constant_rate_factor, f.audio_codec = "MPEG4", "H264", "HIGH", "AAC" if sesli else "NONE"
r.use_file_extension, r.filepath = False, cikti
bpy.app.handlers.render_write.append(lambda s, _: print(f"ILERLEME {s.frame_current / s.frame_end:.2f}", flush=True))
bpy.ops.render.render(animation=True)
