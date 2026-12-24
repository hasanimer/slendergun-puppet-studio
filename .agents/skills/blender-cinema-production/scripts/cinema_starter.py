"""
Blender 5.3+ Cinema Starter Template (Cycles OptiX + 180-deg Motion Blur + GPU Compositor + AgX).
Drop in your 3D assets/animation inside `build_scene()` and `animate_frame()`, then run:
  blender -b --python cinema_starter.py -- --check      # 2-second API smoke test (no render)
  blender -b --python cinema_starter.py -- --preview    # 3 hero look-dev keyframes
  blender -b --python cinema_starter.py                 # Resumable 240-frame Full HD render + NVENC MP4
"""
import os
import sys
import math
import time
import subprocess
import bpy
from mathutils import Vector

OUT_DIR = os.path.abspath("./_cinema_frames")
os.makedirs(OUT_DIR, exist_ok=True)


def srgb(r, g, b, a=1.0):
    """Convert intuitive 0..1 sRGB color into physically accurate Blender Linear RGB."""
    def c(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return (c(r), c(g), c(b), a)


def smootherstep(a, b, x):
    u = max(0.0, min(1.0, (x - a) / max(1e-6, b - a)))
    return u * u * u * (u * (u * 6.0 - 15.0) + 10.0)


def lerp(a, b, u):
    return a + (b - a) * u


def setup_cycles_optix(scene, samples=38, total_frames=240, motion_blur=True):
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.refresh_devices()
    prefs.compute_device_type = "OPTIX"
    for d in prefs.devices:
        d.use = (d.type == "OPTIX")
    scene.cycles.device = "GPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.026
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPTIX"
    scene.cycles.use_animated_seed = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 8
    scene.cycles.volume_bounces = 0
    scene.cycles.volume_step_rate = 1.8
    scene.cycles.transparent_max_bounces = 8

    scene.render.use_motion_blur = motion_blur
    scene.render.motion_blur_shutter = 0.50
    scene.render.use_persistent_data = True
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1080
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Punchy"
    scene.view_settings.exposure = 0.25


def setup_cinema_compositor(scene):
    """Blender 5.3 GPU Compositor: optical Fog Glow halation + subtle 35mm lens dispersion."""
    scene.render.use_compositing = True
    ng = bpy.data.node_groups.new("CinemaComp", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    scene.compositing_node_group = ng
    nodes, links = ng.nodes, ng.links

    rl = nodes.new("CompositorNodeRLayers")
    go = nodes.new("NodeGroupOutput")

    glare = nodes.new("CompositorNodeGlare")
    try:
        glare.inputs["Type"].default_value = "Fog Glow"
    except Exception:
        pass
    for k, v in [("Threshold", 1.25), ("Strength", 0.35), ("Size", 0.70), ("Smoothness", 0.85)]:
        if k in glare.inputs:
            try:
                glare.inputs[k].default_value = v
            except Exception:
                pass

    lens = nodes.new("CompositorNodeLensdist")
    if "Distortion" in lens.inputs:
        lens.inputs["Distortion"].default_value = -0.008
    if "Dispersion" in lens.inputs:
        lens.inputs["Dispersion"].default_value = 0.0032
    if "Fit" in lens.inputs:
        lens.inputs["Fit"].default_value = True

    links.new(rl.outputs["Image"], glare.inputs["Image"])
    links.new(glare.outputs["Image"], lens.inputs["Image"])
    links.new(lens.outputs["Image"], go.inputs["Image"])


def encode_nvenc_mp4(frame_dir, out_mp4, audio_wav=None, fps=24, cq=14):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-v", "warning", "-framerate", str(fps), "-i", os.path.join(frame_dir, "f_%04d.png")]
    if audio_wav and os.path.exists(audio_wav):
        cmd += ["-i", audio_wav, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "256k"]
    cmd += [
        "-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(cq), "-b:v", "0",
        "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-movflags", "+faststart", out_mp4,
    ]
    subprocess.run(cmd, check=True)


def build_demo_scene(scene):
    """Minimal chiaroscuro wet-stage placeholder — replace with your hero environment & subjects."""
    world = scene.world or bpy.data.worlds.new("NoirWorld")
    scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    wo = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = srgb(0.035, 0.08, 0.15)
    bg.inputs["Strength"].default_value = 0.50
    nt.links.new(bg.outputs["Background"], wo.inputs["Surface"])

    # Wet glossy floor plane
    bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0, 4, 0))
    fl = bpy.context.active_object
    m_fl = bpy.data.materials.new("WetFloor")
    bsdf = m_fl.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = srgb(0.04, 0.05, 0.06)
    bsdf.inputs["Roughness"].default_value = 0.06
    bsdf.inputs["Coat Weight"].default_value = 1.0
    fl.data.materials.append(m_fl)

    # Focused warm amber rim spotlight (chiaroscuro!)
    ld = bpy.data.lights.new("WarmKeySpot", "SPOT")
    ld.energy = 1200.0
    ld.color = (1.0, 0.66, 0.26)
    ld.spot_size = math.radians(42.0)
    ld.spot_blend = 0.60
    lo = bpy.data.objects.new("WarmKeySpot", ld)
    lo.location = (-2.4, 5.2, 3.6)
    lo.rotation_euler = (Vector((0, 4.0, 0.5)) - lo.location).to_track_quat("-Z", "Y").to_euler()
    lo.visible_camera = False
    lo.visible_transmission = False
    scene.collection.objects.link(lo)

    # Cinema prime camera with rack-focus DoF
    cd = bpy.data.cameras.new("CinemaPrime")
    cd.sensor_width = 36.0
    cd.lens = 38.0
    cd.dof.use_dof = True
    cd.dof.aperture_fstop = 2.0
    cd.dof.aperture_blades = 9
    cam = bpy.data.objects.new("CinemaPrime", cd)
    cam.location = Vector((0.0, 0.0, 1.15))
    cam.rotation_euler = (Vector((0.0, 5.0, 0.85)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    return cam


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    setup_cycles_optix(scene, samples=38, total_frames=240, motion_blur=True)
    setup_cinema_compositor(scene)
    cam = build_demo_scene(scene)

    for f in range(0, 242):
        t = (f - 1) / 24.0
        cam.location.x = lerp(-0.18, 0.18, smootherstep(0.0, 10.0, t))
        cam.data.dof.focus_distance = lerp(1.2, 5.0, smootherstep(1.8, 3.6, t))
        cam.keyframe_insert("location", frame=f)
        cam.data.dof.keyframe_insert("focus_distance", frame=f)

    if "--check" in args:
        print("CINEMA_STARTER_OK: Blender", bpy.app.version_string, "| Engine:", scene.render.engine, "| Comp:", scene.compositing_node_group.name)
        return

    is_preview = "--preview" in args
    frames = [24, 115, 185] if is_preview else list(range(1, 241))
    t0 = time.time()
    for idx, f in enumerate(frames, 1):
        out_png = os.path.join(OUT_DIR, f"prev_{f:04d}.png" if is_preview else f"f_{f:04d}.png")
        if not is_preview and os.path.exists(out_png) and os.path.getsize(out_png) > 4096:
            continue
        scene.frame_set(f)
        scene.render.filepath = out_png
        bpy.ops.render.render(write_still=True)
        print(f"Frame {f:3d} ({idx}/{len(frames)}, {time.time() - t0:.1f}s)", flush=True)


if __name__ == "__main__":
    main()
