# Blender 5.3+ Photorealistic & Cinema Production Recipes

Copy-paste-ready Python (`bpy`) patterns verified on **Blender 5.3.1** (NVIDIA OptiX GPU & EEVEE 5.3 Raytraced GI).

---

## 1. Linear RGB Color Helper & AgX Setup

Always convert intuitive sRGB colors (`0..1`) into Linear RGB before plugging into Blender nodes:

```python
def srgb(r, g, b, a=1.0):
    def c(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return (c(r), c(g), c(b), a)
```

Recommended color management for theatrical contrast:
```python
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Punchy"
scene.view_settings.exposure = 0.25  # 0.20..0.35 depending on night/day
```

---

## 2. Cycles OptiX + 180° Optical Motion Blur + Persistent GPU Data

```python
def configure_cycles_optix(scene, samples=38, motion_blur=True):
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
    scene.cycles.volume_bounces = 0        # Single-scatter keeps volumetrics 3x faster & cleaner
    scene.cycles.volume_step_rate = 1.8
    scene.cycles.transparent_max_bounces = 8
    scene.render.use_persistent_data = True
    scene.render.use_motion_blur = motion_blur
    scene.render.motion_blur_shutter = 0.50
```

---

## 3. Blender 5.3 GPU Compositor (Fog Glow Halation + Subtle Lens Dispersion)

```python
def setup_cinema_compositor(scene):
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
    for k, v in [("Threshold", 1.25), ("Strength", 0.36), ("Size", 0.70), ("Smoothness", 0.85)]:
        if k in glare.inputs:
            glare.inputs[k].default_value = v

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
```

---

## 4. Wet Displaced Cobblestones + Mirror Puddles + Animated Raindrop Ripples

Key shader idea: blend Voronoi cobblestone domes (`Roughness 0.18..0.44`) with a low-frequency
noise puddle mask (`From Min 0.42 -> From Max 0.54`). Inside puddles, drop `Roughness` to
`0.008`, flatten stone bump to zero, and inject expanding concentric sine rings driven by
a keyframed `ShaderNodeValue` (`RipplePhase = t * 14.0`):

```python
# Inside WetCobblePuddles node tree (uses Object coordinates on a subdivided road grid):
# 1) Stone Voronoi (DISTANCE_TO_EDGE, Scale 1.75, Mapping Scale (4.8, 6.8, 1.0))
# 2) Puddle Mask: Noise (Scale 0.24, Detail 5) -> MapRange (0.42..0.54 -> 0..1)
# 3) Ripples: Voronoi F1 (Scale 1.75, Randomness 0.94) -> sin(dist * 46 - RipplePhase)
#    multiplied by MapRange(dist: 0..0.44 -> 0.24..0.0)
# 4) Mix(Factor=PuddleMask, A=StoneHeight, B=RippleHeight) -> Bump(Strength=0.85, Dist=0.036)
# 5) Mix(Factor=PuddleMask, A=StoneRough(0.18..0.44), B=0.008) -> Roughness & Coat Roughness
# 6) Coat Weight = 1.0, Specular IOR Level = 0.72
```

---

## 5. Crystal 3D Refractive Raindrops & Glass Light Visibility Rules

1. Merge static window droplets (`350–450` flattened icospheres, `y_scale = 0.42`,
   `z_scale = 1.15..1.75`) into **one single `bmesh`** so BVH traversal stays instant.
2. Assign pure refractive water shader:
   `IOR = 1.333`, `Transmission Weight = 1.0`, `Roughness = 0.004`, `Coat Weight = 1.0`.
3. **CRITICAL VISIBILITY FLAGS:**
   - Glass pane & raindrop meshes: `obj.visible_shadow = False` (lets sunlight & headlights stream inside).
   - Exterior area/fill lights visible through glass:
     ```python
     light_obj.visible_camera = False
     light_obj.visible_transmission = False  # Prevents white glowing billboard behind window glass!
     ```

---

## 6. True 3D Volumetric Mist & Animated Rising Coffee Steam

- **Street Mist Domain:** Bounded cube over the street with `ShaderNodeVolumePrincipled`:
  `Color = srgb(0.45, 0.66, 0.92)`, `Density = 0.0125`, `Anisotropy = 0.80` (strong forward
  Mie scattering creates dramatic volumetric headlight cones & streetlamp halos).
- **Rising Volumetric Steam:** Small domain cube (`0.14 × 0.14 × 0.28m`) directly above cup.
  Scroll `Generated` coordinates along `-Z` (`Location.z = -t * 0.45`) into 3D `Noise(Scale=5.2)`
  multiplied by radial falloff `(1 - r²/0.22)` and vertical taper `(Z: 0.04..0.96 -> 1..0)`
  times `4.2` into `Principled Volume -> Density`.

---

## 7. Hybrid Cycles OptiX ↔ Blender 5.3 EEVEE Raytraced GI Parity

When rendering long multi-scene films, batch EEVEE RT (`BLENDER_EEVEE`) and Cycles (`CYCLES`)
separately and run this parity sync on engine switch:

```python
def sync_materials_for_engine(engine_name):
    is_cycles = (engine_name == "CYCLES")
    for m in bpy.data.materials:
        if not m.use_nodes or not m.node_tree:
            continue
        bsdf = m.node_tree.nodes.get("Principled BSDF")
        if not bsdf:
            continue
        if "WindowGlass" in m.name:
            bsdf.inputs["Transmission Weight"].default_value = 0.95 if is_cycles else 0.0
            bsdf.inputs["Alpha"].default_value = 0.04 if is_cycles else 0.07
        elif "EyeCornea" in m.name:
            bsdf.inputs["Transmission Weight"].default_value = 1.0 if is_cycles else 0.0
            bsdf.inputs["Alpha"].default_value = 1.0 if is_cycles else 0.05
        elif "Curtain" in m.name:
            bsdf.inputs["Transmission Weight"].default_value = 0.25 if is_cycles else 0.0
            bsdf.inputs["Alpha"].default_value = 0.86 if is_cycles else 0.90
```

EEVEE 5.3 fast raytraced GI settings (`~1.0–1.5s/frame` Full HD on RTX 4060):
```python
scene.render.engine = "BLENDER_EEVEE"
ee = scene.eevee
ee.use_raytracing = True
ee.ray_tracing_options.resolution_scale = "2"
ee.taa_render_samples = 10
ee.use_shadows = True
ee.shadow_ray_count = 1
ee.shadow_step_count = 6
```

Exclude inactive environment collections via `LayerCollection.exclude = True` instead of
per-object `hide_render` to skip BVH/shadow evaluation completely.

---

## 8. Analytic 2-Bone IK & Zero-Foot-Skating Walk Math

```python
import math
from mathutils import Vector

def solve_2bone_ik(start, target, len1, len2, pole_dir):
    diff = target - start
    dist = max(abs(len1 - len2) + 0.008, min((len1 + len2) * 0.996, diff.length))
    direction = diff.normalized() if diff.length > 1e-6 else Vector((0, 0, -1))
    cos_a = max(-1.0, min(1.0, (len1 * len1 + dist * dist - len2 * len2) / (2.0 * len1 * dist)))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    bend = pole_dir - direction * pole_dir.dot(direction)
    bend = bend.normalized() if bend.length > 1e-6 else Vector((0, -1, 0))
    return start + direction * (len1 * cos_a) + bend * (len1 * sin_a)
```

For upright, poised walking with **0.00 mm foot skating**:
1. Plan discrete `(t_land, t_lift, world_xy)` foot plants (`~0.48–0.52m` stride).
2. Lock foot XY during stance while articulating ankle pitch (`-0.20 rad` heel-strike → `0.0`
   flat → `+0.24 rad` toe-off).
3. Compute exact inverted-pendulum hip height from horizontal distance `d` to each planted foot:
   `hip_z = min(hip_z_cap, ankle_z + hip_offset + sqrt(max_leg_reach**2 - d**2)) - 0.004`.
   This keeps the stance leg tall and elegant at mid-stance and dips naturally ONLY as much
   as leg geometry demands during double support.
