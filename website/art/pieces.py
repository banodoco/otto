"""Bake the three generations of Otto's cast into registered transparent atlases.
blender -b -t 2 -P art/pieces.py -- 2 3 4
"""

import json
import random
import sys
from math import radians as rad
from pathlib import Path

import bpy as b

root = Path(__file__).resolve().parents[1]
pieces = json.loads((root / "src/pieces.json").read_text())
b.ops.wm.read_factory_settings(use_empty=True)
S = b.context.scene
S.render.engine = "CYCLES"
S.cycles.samples = 15
S.cycles.max_bounces = 3
S.cycles.use_denoising = False
S.render.resolution_percentage = 100
S.render.film_transparent = True
S.render.image_settings.file_format = "WEBP"
S.render.image_settings.color_mode = "RGBA"
S.render.image_settings.quality = 95
S.render.resolution_x = 1728
S.render.resolution_y = 920
S.view_settings.view_transform = "AgX"
S.view_settings.look = "AgX - Medium High Contrast"
S.world = b.data.worlds.new("Sky")
S.world.color = (0.43, 0.46, 0.66)
cam = b.data.cameras.new("Orthographic")
cam.type = "ORTHO"
cam.ortho_scale = 12
camera = b.data.objects.new("Camera", cam)
S.collection.objects.link(camera)
camera.location = (0, -24, 0)
camera.rotation_euler = (rad(90), 0, 0)
S.camera = camera


def light(pos, rgb, power, size):
    data = b.data.lights.new("Softbox", "AREA")
    data.energy = power
    data.shape = "DISK"
    data.size = size
    data.color = rgb
    ob = b.data.objects.new("Softbox", data)
    S.collection.objects.link(ob)
    ob.location = pos
    ob.rotation_euler = (-ob.location).to_track_quat("-Z", "Y").to_euler()


light((-6, -6, 9), (1, 0.95, 0.9), 1600, 5)
light((7, -3, 3), (0.48, 0.72, 1), 700, 4)
light((2, 6, 6), (0.6, 0.9, 1), 2000, 4)
light((0, 2, -7), (0.7, 0.39, 1), 550, 4)


def mat(c, m=0, r=0.32, emit=0):
    a = b.data.materials.new("finish")
    a.use_nodes = True
    p = a.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (*c, 1)
    p.inputs["Roughness"].default_value = r
    p.inputs["Metallic"].default_value = m
    if emit:
        p.inputs["Emission Color"].default_value = (*c, 1)
        p.inputs["Emission Strength"].default_value = emit
    return a


def rgb(h):
    return [(v / 255.0) ** 2.4 for v in bytes.fromhex(h[1:])]


cache = {}


def box(x, y, z, w, d, h, material, bevel=0, steps=2):
    k = (w, d, h, material, bevel, steps)
    if k not in cache:
        b.ops.mesh.primitive_cube_add(size=1)
        ob = b.context.object
        ob.dimensions = (w, d, h)
        b.ops.object.transform_apply(location=False, rotation=False, scale=True)
        if bevel:
            mod = ob.modifiers.new("Fillet", "BEVEL")
            mod.width = bevel
            mod.segments = steps
            mod.harden_normals = True
            b.ops.object.modifier_apply(modifier=mod.name)
            normal = ob.modifiers.new("Normal", "WEIGHTED_NORMAL")
            normal.keep_sharp = True
            b.ops.object.modifier_apply(modifier=normal.name)
        ob.data.materials.append(material)
        cache[k] = ob.data
    else:
        ob = b.data.objects.new("Block", cache[k])
        S.collection.objects.link(ob)
    ob.parent = group
    ob.location = (x, y, z)


def tint(c, mix=0):
    return [v * (1 - mix) + mix for v in c]


black = mat((0.002, 0.004, 0.014), 0.2, 0.22)
steel = mat((0.055, 0.084, 0.144), 0.73, 0.26)
alum = mat((0.49, 0.55, 0.72), 0.74, 0.27)
mid = mat((0.018, 0.027, 0.059), 0.64, 0.26)
glass = mat((0.008, 0.014, 0.04), 0.27, 0.14)
pane = mat((0.028, 0.051, 0.095), 0.61, 0.14)
warm = mat((1, 0.52, 0.17), 0, 0.38, 4)
ice = mat((0.71, 0.89, 1), 0, 0.28, 4)
ruby = mat((1, 0.023, 0.02), 0, 0.2, 6)
for level in map(int, sys.argv[sys.argv.index("--") + 1 :]):
    random.seed(95)
    groups = []
    for i, piece in enumerate(pieces):
        group = b.data.objects.new("Agent", None)
        S.collection.objects.link(group)
        groups.append(group)
        group.location = (i % 3 * 4 - 4, 0, (1 - i // 3 * 2) * 920 / 1728 * 3)
        sign = [-1, 1, -1, 1, 1, -1][i]
        pitch = rad(20 if level == 2 else 16 if level == 3 else 14)
        yaw = rad((24 if level == 2 else 18 if level == 3 else 22) * sign)
        from mathutils import Euler

        group.rotation_euler = Euler((pitch, 0, yaw), "ZXY").to_matrix().to_euler()
        c = rgb(piece["color"])
        c = [x**1.25 for x in c]
        body = mat(c, 0.10 if level == 2 else 0.28, 0.33, 0.13)
        bright = mat(tint(c, 0.03), 0.35, 0.24, 0.31)
        edge = mat(c, 0.55, 0.18, 0.04)
        neon = mat(c, 0, 0.26, 3)
        glow = mat(tint(c, 0.38), 0, 0.24, 5)
        cells = piece["cells"]
        width = 1 + max(x for x, y in cells)
        fx = piece["eye"][0] - width * 0.5
        fz = 1 - piece["eye"][1]
        for j, k in cells:
            x = j + 0.5 - width * 0.5
            z = 0.5 - k
            if level == 2:
                box(x, 0, z, 0.998, 0.9, 0.998, body, 0.072, 1)
                continue
            if level == 3:
                box(x, 0, z, 0.978, 0.96, 0.978, edge, 0.116, 5)
                box(x, -0.069, z, 0.976, 0.688, 0.976, bright, 0.09, 4)
                box(x, -0.43, z, 0.91, 0.139, 0.91, body, 0.069, 4)
                box(x, -0.495, z, 0.79, 0.026, 0.79, bright, 0.012)
                for side in (-1, 1):
                    box(x + 0.47 * side, -0.01, z, 0.06, 0.6, 0.62, steel, 0.025)
                    box(x + 0.502 * side, -0.01, z, 0.012, 0.39, 0.39, mid, 0.005)
                    for dz in range(3):
                        box(
                            x + 0.514 * side,
                            -0.01,
                            z + dz * 0.092 - 0.092,
                            0.016,
                            0.28,
                            0.036,
                            neon,
                            0.007,
                        )
                    box(x, -0.51, z + 0.33 * side, 0.5, 0.018, 0.024, edge, 0.006)
                for tx in (-0.316, 0.316):
                    box(x + tx, -0.51, z - 0.328, 0.044, 0.018, 0.044, alum, 0.006)
                box(x, -0.503, z + 0.33, 0.243, 0.03, 0.025, glow, 0.01)
                box(x, -0.03, z + 0.47, 0.61, 0.49, 0.068, edge, 0.032)
                for ii in range(4):
                    box(x - 0.15 + 0.1 * ii, -0.03, z + 0.505, 0.058, 0.32, 0.015, mid)
            else:
                # The exact same cell now houses seven lit storeys.
                box(x, 0, z, 0.982, 1, 0.98, mid, 0.035)
                box(x, 0, z, 0.998, 1.02, 0.715, pane, 0.012)
                for dz in [-0.415, 0.415]:
                    box(x, 0, z + dz, 1, 1.036, 0.14, body, 0.02)
                    box(x, 0, z + dz - 0.02, 1.022, 1.052, 0.023, neon, 0.006)
                for row in range(7):
                    y = z - 0.3 + row * 0.1
                    box(x, 0, y - 0.045, 1.01, 1.03, 0.026, steel)
                    for col in range(9):
                        a = x + col * 0.105 - 0.42
                        m = random.choices(
                            [pane, glass, bright, warm, neon, ice], [25, 32, 8, 7, 9, 5]
                        )[0]
                        box(a, -0.516, y, 0.073, 0.018, 0.057, m)
                        if col % 3 == 0:
                            box(a - 0.05, -0.523, y, 0.014, 0.018, 0.097, body)
                        if [j - sign, k] not in cells:
                            box(
                                x - sign * 0.507,
                                col * 0.105 - 0.42,
                                y,
                                0.016,
                                0.067,
                                0.052,
                                m,
                            )
                for side in [-1, 1]:
                    box(x + 0.46 * side, -0.53, z, 0.055, 0.05, 0.97, body, 0.01)
                    box(x + 0.46 * side, -0.557, z, 0.015, 0.007, 0.57, neon)
                if [j, k - 1] not in cells:
                    for m in range(4):
                        xx = x + (m % 2 - 0.5) * 0.4
                        yy = (m // 2 - 0.5) * 0.4
                        h = random.uniform(0.07, 0.24)
                        box(xx, yy, z + 0.48 + h / 2, 0.345, 0.33, h, steel, 0.014)
                        box(xx, yy, z + 0.48 + h, 0.31, 0.294, 0.022, bright)
                    if j == 0 or j == width - 1:
                        h = 0.33 + random.random() * 0.14
                        box(x, 0.09, z + 0.5 + h / 2, 0.022, 0.021, h, alum)
                        box(x, 0.09, z + 0.5 + h, 0.032, 0.033, 0.031, ruby)
        if level == 2:
            box(fx, -0.449, fz, 0.84, 0.025, 0.66, body, 0.012)
            for s in [-1, 1]:
                box(fx + s * 0.186, -0.476, fz, 0.139, 0.058, 0.34, black, 0.026, 2)
        else:
            box(fx, -0.513, fz, 1.08, 0.18, 0.716, edge, 0.083, 5)
            box(fx, -0.584, fz, 1.002, 0.116, 0.651, alum, 0.056, 4)
            box(fx, -0.621, fz, 0.967, 0.102, 0.626, black, 0.05, 5)
            box(fx, -0.658, fz, 0.859, 0.067, 0.528, glass, 0.032, 5)
            for s in [-1, 1]:
                box(fx + s * 0.18, -0.692, fz, 0.124, 0.025, 0.277, neon, 0.012, 4)
                box(fx + s * 0.18, -0.707, fz, 0.089, 0.009, 0.246, glow, 0.004)
    S.render.filepath = str(root / f"public/art/pieces{level}.webp")
    b.ops.render.render(write_still=True)
    for group in groups:
        for obj in group.children:
            b.data.objects.remove(obj, do_unlink=True)
        b.data.objects.remove(group, do_unlink=True)
