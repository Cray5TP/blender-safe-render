"""Procedural demo scene for safe_render.py (no external assets): a ring of spheres orbiting a
displaced ground, one sun, one camera. Every frame is different, so duplicate frames are detectable.
Build + render:  python safe_render.py --blender BLENDER --build examples/demo_scene.py --out out --end 48 --engine CYCLES --device CPU
Cost per frame is set by DEMO_SAMPLES / DEMO_RES (environment variables)."""
import math
import os

import bpy

SAMPLES = int(os.environ.get("DEMO_SAMPLES", "48"))
RES = int(os.environ.get("DEMO_RES", "480"))
N_FRAMES = int(os.environ.get("DEMO_FRAMES", "96"))

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = False
sc.cycles.seed = 1  # fixed seed: the same frame renders to the same pixels every time
sc.render.resolution_x, sc.render.resolution_y = RES, RES * 9 // 16
sc.render.resolution_percentage = 100
sc.frame_start, sc.frame_end = 1, N_FRAMES


def material(name, rgb, rough=0.4):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    return m


bpy.ops.mesh.primitive_plane_add(size=14)
ground = bpy.context.object
ground.data.materials.append(material("ground", (0.12, 0.13, 0.16), 0.8))
sub = ground.modifiers.new("sub", "SUBSURF")
sub.subdivision_type = "SIMPLE"
sub.levels = sub.render_levels = 6
tex = bpy.data.textures.new("clouds", "CLOUDS")
tex.noise_scale = 1.2
disp = ground.modifiers.new("disp", "DISPLACE")
disp.texture, disp.strength = tex, 0.6

for i in range(9):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.55, segments=48, ring_count=24)
    s = bpy.context.object
    s.data.materials.append(material(f"m{i}", (0.2 + 0.08 * i % 1, 0.45, 0.9 - 0.08 * i % 1), 0.25))
    for f in range(1, N_FRAMES + 1):
        a = 2 * math.pi * (i / 9 + f / N_FRAMES)
        s.location = (3.2 * math.cos(a), 3.2 * math.sin(a), 0.9 + 0.4 * math.sin(3 * a))
        s.keyframe_insert("location", frame=f)

w = bpy.data.worlds.new("w"); w.color = (0.05, 0.07, 0.12); sc.world = w
bpy.ops.object.light_add(type="SUN", rotation=(math.radians(50), 0, math.radians(30)))
bpy.context.object.data.energy = 4
bpy.ops.object.camera_add(location=(0, -9, 5.5), rotation=(math.radians(62), 0, 0))
sc.camera = bpy.context.object
