---
name: blender-cinema-production
description: >-
  End-to-end photorealistic & stylized cinema production workflow in Blender 5.3+
  (Cycles OptiX, EEVEE Raytraced GI, 180-degree optical motion blur, volumetric
  lighting/steam/rain, GPU Compositor Fog Glow, analytic 2-bone IK, and FFmpeg NVENC
  stereo audio mastering). Use whenever creating, upgrading, look-deving, or rendering
  cinematic 3D shots, short films, architectural/rain/vehicle showcases, or physics-driven
  animations via Blender Python (`bpy`).
---

# Blender 5.3+ Cinema Production Skill

Build theatrical, live-action-grade or stylized feature-film 3D renders entirely from
Blender Python (`bpy`) with **Cycles OptiX**, **EEVEE 5.3 Raytraced GI**, **180° Optical
Motion Blur**, **True 3D Volumetrics**, and **Blender 5.3 GPU Compositor**.

---

## Core Cinematography Principles (Follow Before Coding Geometry)

1. **Chiaroscuro Over Flat Lighting:** Never flood a scene evenly. Anchor every shot on a
   two-temperature color script (e.g., cool nocturnal blue-slate shadows `6500K` vs.
   focused `2200K–2500K` sodium-amber/tungsten pools and crimson neon accents). Use narrow
   `SPOT` cones instead of omni `POINT` bombs in foggy/rainy scenes so shadows stay deep.
2. **Depth Layering & Rack Focus:** Always compose three physical depth layers:
   - *Foreground* (`0.7–1.2m` from lens): tactile frame anchor (weathered oak sill,
     refractive rain-beaded glass, steaming ceramic cup, tarnished brass) rendered with
     shallow `f/1.6–f/2.2` optics.
   - *Midground* (`5–12m`): hero moving subject + wet reflective/displaced ground surface
     with specular highlights and dynamic reflections.
   - *Background* (`12m+`): real 3D recessed interiors behind mullions (hanging filaments,
     shelves, silhouettes—**never flat glowing emissive rectangles**) receding into
     anisotropic volumetric mist.
3. **Avoid the "Primitive Toy Human" Trap:** Pure-code spheres/cylinders look plastic on
   close-up human faces. For photorealism, lean on hard-surface/environmental craft (wet
   stone, glass refraction, vehicles, volumetrics, cloth) OR load real high-poly sculpted
   meshes / rigged puppets (`kukla.blend`, MPFB2, CC0 assets) and frame characters with
   dramatic rim lighting or silhouettes.
4. **Never Render Full Sequences Blind:** Always ship a `--preview` mode that renders
   **3–16 strategic keyframes** (opening bokeh, hero action midpoint, climax/reflection)
   and visually inspect every frame before launching a multi-minute render.

---

## Mandatory 4-Stage Production Workflow

### Stage 1 — Starter Setup & Look-Dev Blocking
1. Start from [scripts/cinema_starter.py](./scripts/cinema_starter.py) to initialize
   **Blender 5.3 Cycles OptiX**, **AgX - Punchy**, **180° Optical Motion Blur**, and the
   **GPU Compositor (`Fog Glow` + subtle `Lensdist`)**.
2. Build procedural PBR shaders using verified Linear RGB conversions (`srgb()`), AO dirt
   masks, wet clearcoat roughness contrast, and micro-bump/displacement from
   [references/blender53_recipes.md](./references/blender53_recipes.md).
3. Keep each distinct world/environment in its own `Collection` so unused worlds are
   excluded via `LayerCollection.exclude = True` (gives a **2–3× GPU speedup** over
   per-object `hide_render`).

### Stage 2 — 3-Keyframe Look-Dev Inspection (`--preview`)
1. Run Blender headless in `--preview` mode (`~30–45s` on RTX GPU):
   ```powershell
   & "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --python your_shot.py -- --preview
   ```
2. Visually inspect all preview PNGs at high resolution and verify:
   - No blown-out area-light billboards visible behind glass panes.
   - True 3D depth inside storefronts/windows and crisp specular puddle reflections.
   - Proper `AgX` contrast (rich darks, glowing emissives, zero pastel washout).
   - Flush trim/parts on lofted `Subsurf` vehicles and natural framing/headroom.
3. Fix every visual defect and re-verify `--preview` before committing to full rendering.

### Stage 3 — Physics, Biomechanics & Cinematography Bake
1. **Camera & Rack Focus:** Animate smooth slider/dolly drift (`smootherstep` + subtle
   organic sine breathing) and explicit `cam.data.dof.focus_distance` rack focus pulls
   across foreground → hero midground → foreground.
2. **Real Motion Blur:** Keyframe ALL moving objects (car chassis, exact no-slip wheels
   `rad = dist / R`, falling rain sheets, sliding drops, camera) across `frame 0..N+1`
   so Cycles computes accurate sub-frame motion vectors (`shutter = 0.50`).
3. **Character & Cloth Motion:** Never guess limb Euler signs—use analytic 2-bone IK
   (`solve_2bone_ik`), ground-locked footstep plants with inverted-pendulum hip height,
   and baked Blender `CLOTH` (`PinTop` + `WIND`/`TURBULENCE`) for curtains/fabric. See
   [references/blender53_recipes.md](./references/blender53_recipes.md).

### Stage 4 — Resumable Render, Audio Mastering & Verification
1. **Resumable Frame Output:** Skip existing PNGs > 4 KB on restart so long renders are
   100% crash-proof. For multi-scene films, batch **all EEVEE RT frames first**, then
   **all Cycles OptiX frames** (one GPU warmup per engine) using `sync_materials_for_engine`.
2. **Zero-Cost Cinema Audio:** Generate synchronized 48 kHz stereo ambience (rain bed,
   glass droplet impulses, thunder, Doppler-shifted moving subjects) via
   [scripts/synth_cinema_audio.py](./scripts/synth_cinema_audio.py) or mux existing stems.
3. **Final Encoding & Verification:** Encode PNGs + stereo WAV via FFmpeg NVENC (`bt709`,
   `yuv420p`, `h264_nvenc -cq 14..15`, `aac 256k`, `+faststart`), then verify exact frame
   count/duration/streams with `ffprobe` AND visually inspect the finished MP4 frames/audio.

---

## Critical Blender 5.3+ Rules & Pitfalls

| Pitfall in Blender 5.3 | Verified Fix |
| :--- | :--- |
| Washed-out pastel colors in Python shaders | Convert all intuitive sRGB colors to Linear RGB via `srgb(r, g, b)` before assigning to Principled BSDF or ColorRamps. |
| `TypeError` on `Thin Wall` socket | `bsdf.inputs["Thin Wall"].default_value` requires a **boolean** (`True`/`False`), NOT `1.0`. |
| Area lights appear as giant white rectangles behind glass panes | `light_obj.visible_camera = False` is NOT enough behind glass! **Always also set `light_obj.visible_transmission = False`** so Cycles transmission rays pass through cleanly. |
| Glass blocks sunlight / headlight cones from reaching interior | Set `glass_obj.visible_shadow = False` on architectural glass & 3D raindrops. |
| `ShaderNodeTexSky` blows out interior by 3+ stops | Blender 5.3 uses `sky_type = 'MULTIPLE_SCATTERING'` outputting physical luminance (~30×). Balance World Background `Strength` at `~0.04–0.06` with interior area lights (`20–95W`) under `AgX - Punchy`. |
| Compositor node tree API in Blender 5.3 | Create `ng = bpy.data.node_groups.new("Comp", "CompositorNodeTree")`, add output socket `ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")`, assign `scene.compositing_node_group = ng`, connect `CompositorNodeRLayers` → `CompositorNodeGlare` (`inputs["Type"] = "Fog Glow"`) → `CompositorNodeLensdist` → `NodeGroupOutput`. |
| EEVEE 5.3 refractive glass/cornea artifacts in Hybrid renders | In EEVEE (`BLENDER_EEVEE`, `use_raytracing = True`, `resolution_scale = '2'`), set glass/cornea `Transmission Weight = 0.0`, `Alpha = 0.05..0.08`, and disable volumetric boxes. Restore full `Transmission` when switching to `CYCLES`. |
| Character facing `-Y` limb rotation confusion | Use exact vector-based `solve_2bone_ik()` + `to_track_quat("-Z", "Y")` instead of hand-tuned Euler angles. |

---

## Included Reference & Scripts

- **Verified PBR, Volumetrics, IK & Compositor Recipes:** [references/blender53_recipes.md](./references/blender53_recipes.md)
- **Runnable Blender 5.3 Cinema Starter Template:** [scripts/cinema_starter.py](./scripts/cinema_starter.py)
- **Procedural 48 kHz Stereo Rain & Doppler Audio Generator:** [scripts/synth_cinema_audio.py](./scripts/synth_cinema_audio.py)
