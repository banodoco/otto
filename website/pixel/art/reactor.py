"""Generate the floating carrier for the third world.

Run from website/ with Blender 4.3, Pillow, NumPy and SciPy.
blender -b --factory-startup --threads 2 -P art/reactor.py
An optional pair of arguments after -- sets the size and destination.
"""

import math
import random
import sys
import tempfile
from math import cos, radians, sin, tau
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from PIL import Image
from scipy import ndimage

args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
size = int(args[0]) if args else 1440
target = (
    Path(args[1])
    if len(args) > 1
    else Path(__file__).resolve().parents[1] / "public/art/reactor.webp"
)
rng = random.Random(1422)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.samples = 5 if size < 1000 else 14
sc.cycles.use_denoising = False
sc.cycles.max_bounces = 0
sc.cycles.use_adaptive_sampling = False
sc.render.resolution_x = sc.render.resolution_y = size
sc.render.resolution_percentage = 100
sc.render.film_transparent = True
sc.render.image_settings.file_format = "OPEN_EXR"
sc.render.image_settings.color_depth = "32"
sc.render.image_settings.color_mode = "RGBA"
sc.render.threads_mode = "FIXED"
sc.render.threads = 2
sc.render.filter_size = 1.15
angle = radians(32)
direction = Vector((sin(angle) * cos(angle), -(cos(angle) ** 2), sin(angle)))
bpy.ops.object.camera_add(location=direction * 26)
sc.camera = bpy.context.object
sc.camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
sc.camera.data.type = "ORTHO"
sc.camera.data.ortho_scale = 12

# Vertex lighting in a cool palette. Bright lamps have a separate HDR range.
mat = bpy.data.materials.new("Carrier")
mat.use_nodes = True
mat.cycles.emission_sampling = "NONE"
nodes, links = mat.node_tree.nodes, mat.node_tree.links
emission = nodes.new("ShaderNodeEmission")
attribute = nodes.new("ShaderNodeAttribute")
attribute.attribute_name = "finish"
links.new(attribute.outputs["Color"], emission.inputs[0])
links.new(emission.outputs[0], nodes["Material Output"].inputs[0])
verts, faces, colours = [], [], []
ink = (13, 17, 40)
iron = (32, 40, 77)
navy = (49, 61, 106)
slate = (75, 93, 145)
steel = (123, 148, 190)
ice = (190, 226, 240)
cyan = (34, 363, 493)
azure = (39, 153, 254)
blue = (43, 89, 232)
violet = (184, 92, 357)
pink = (427, 52, 166)
gold = (456, 215, 48)
amber = (253, 135, 31)
bulb = (393, 515, 547)


def mult(c, k):
    return tuple(n * k for n in c)


def face(p, c):
    k = len(verts)
    verts.extend(p)
    faces.append(tuple(range(k, k + len(p))))
    colours.append(c)


def trim(x, y, w, d, r, rot=0):
    u, v = w * 0.5, d * 0.5
    points = (
        [
            (-u + r, -v),
            (u - r, -v),
            (u, -v + r),
            (u, v - r),
            (u - r, v),
            (-u + r, v),
            (-u, v - r),
            (-u, -v + r),
        ]
        if r
        else [(-u, -v), (u, -v), (u, v), (-u, v)]
    )
    return [
        (x + dx * cos(rot) - dy * sin(rot), y + dx * sin(rot) + dy * cos(rot))
        for dx, dy in points
    ]


def circle(x, y, r, n=48, rot=0):
    return [
        (x + r * cos(a * tau / n + rot), y + r * sin(a * tau / n + rot))
        for a in range(n)
    ]


def top(points, z, c):
    face([(x, y, z) for x, y in points], c)


def shell(p, q, low, high, c, shade=True):
    for i, ((x, y), (X, Y)) in enumerate(zip(p, q)):
        a, b = p[i - 1]
        A, B = q[i - 1]
        light = 0.81 + 0.25 * (x - a) / math.hypot(x - a, y - b)
        if max(c) > 240 or not shade:
            light = 1
        face([(a, b, low), (x, y, low), (X, Y, high), (A, B, high)], mult(c, light))


def block(x, y, z, w, d, h, c, r=0, rot=0, taper=1):
    p = trim(x, y, w, d, r, rot)
    q = trim(x, y, w * taper, d * taper, r * taper, rot) if taper != 1 else p
    if h:
        shell(p, q, z, z + h, c)
    top(q, z + h, mult(c, 1.22 if h and max(c) < 230 else 1))


def cylinder(x, y, z, r, h, c, taper=1, n=36):
    p = circle(x, y, r, n)
    q = circle(x, y, r * taper, n)
    shell(p, q, z, z + h, c)
    top(q, z + h, c)


def ring(x, y, z, a, b, c, n=64, start=0, span=tau):
    for i in range(n):
        low, high = start + i * span / n, start + (i + 1) * span / n
        face(
            [
                (x + r * cos(t), y + r * sin(t), z)
                for r, t in ((a, low), (a, high), (b, high), (b, low))
            ],
            c,
        )


def line(x, y, z, x2, y2, w, c):
    block(
        (x + x2) * 0.5,
        (y + y2) * 0.5,
        z,
        math.hypot(x2 - x, y2 - y),
        w,
        0,
        c,
        0,
        math.atan2(y2 - y, x2 - x),
    )


def plate(r, z, h, c, cut=0.16, taper=1):
    block(0, 0, z, r * 2, r * 2, h, c, r * cut, 0, taper)


def wall_panel(angle, t, offset, z, w, d, h, c, r=0, taper=1):
    block(
        t * cos(angle) + offset * sin(angle),
        t * sin(angle) - offset * cos(angle),
        z,
        w,
        d,
        h,
        c,
        r,
        angle,
        taper,
    )


def reactor():
    # A central toroidal power core, surrounded by segmented radiation shields.
    top(circle(0.04, -0.08, 1.58, 64), 0.03, ink)
    for r, z, c in [
        (1.56, 0.034, ink),
        (1.49, 0.045, steel),
        (1.42, 0.06, iron),
        (1.20, 0.07, ink),
        (0.96, 0.08, blue),
        (0.86, 0.09, cyan),
        (0.79, 0.10, iron),
        (0.72, 0.12, ink),
        (0.5, 0.13, blue),
        (0.39, 0.15, cyan),
        (0.29, 0.17, bulb),
    ]:
        cylinder(0, 0, z, r, 0.008, c, n=64)
    for i in range(24):
        a = i * tau / 24
        ring(0, 0, 0.074, 1.4, 1.22, slate if i % 2 else navy, 4, a, 0.24)
        if i % 3 == 0:
            ring(0, 0, 0.078, 1.39, 1.26, gold, 2, a, 0.065)
    ring(0, 0, 0.095, 1.14, 1.10, cyan)
    for i in range(12):
        a = i * tau / 12
        ring(0, 0, 0.14, 0.735, 0.585, steel if i % 3 else cyan, 6, a, 0.43)
        ring(0, 0, 0.091, 1.48, 1.43, azure, 4, a, 0.33)


def pad(x, y):
    h = 0.33 if (x < 0 and y > 0) or y > 2 else 0
    if h:
        top(trim(x + 0.08, y - 0.18, 2.1, 2.06, 0.22), 0.021, ink)
        block(x, y, 0.02, 1.94, 1.94, 0.27, iron, 0.21)
        block(x, y, 0.29, 1.88, 1.88, 0.038, cyan, 0.2)
        block(x, y, 0.33, 1.91, 1.91, 0.026, slate, 0.21)
    # Recessed docking well, with a bright interrupted outline.
    for radius, z, c in [
        (0.94, 0.027, ink),
        (0.86, 0.029, steel),
        (0.82, 0.031, iron),
        (0.72, 0.033, navy),
    ]:
        top(trim(x, y, radius * 2, radius * 2, 0.18), z + h, c)
    for i in range(4):
        a = i * tau / 4
        ring(x, y, h + 0.035, 0.61, 0.565, steel, 7, a + 0.18, 0.9)
        line(
            x + 0.79 * cos(a) - 0.31 * sin(a),
            y + 0.79 * sin(a) + 0.31 * cos(a),
            h + 0.04,
            x + 0.79 * cos(a) + 0.31 * sin(a),
            y + 0.79 * sin(a) - 0.31 * cos(a),
            0.048,
            cyan,
        )
    ring(x, y, h + 0.036, 0.33, 0.31, slate)
    ring(x, y, h + 0.036, 0.16, 0.12, azure, n=8)


def deck():
    # Deep bevels establish the silhouette even on small displays.
    for r, z, h, c, cut, taper in [
        (2.18, -3.15, 0.85, iron, 0.45, 1.24),
        (2.78, -2.36, 0.1, violet, 0.35, 1),
        (2.87, -2.26, 0.28, iron, 0.35, 1),
        (2.97, -2.12, 0.28, navy, 0.35, 1.12),
        (3.4, -1.92, 0.1, ink, 0.25, 1),
        (3.4, -1.82, 0.38, slate, 0.24, 1.08),
        (3.65, -1.46, 0.63, ink, 0.23, 1),
        (3.74, -0.85, 0.29, iron, 0.17, 1.06),
        (3.93, -0.62, 0.11, cyan, 0.16, 1),
        (4, -0.54, 0.21, navy, 0.16, 1),
        (4.02, -0.34, 0.1, steel, 0.17, 1),
        (3.94, -0.24, 0.19, navy, 0.16, 1),
        (3.96, -0.065, 0.055, iron, 0.16, 1),
    ]:
        plate(r, z, h, c, cut, taper)
    for n in range(4):
        a = n * tau / 4

        def wall(t, off, z, w, d, h, c, r=0, taper=1, a=a):
            wall_panel(a, t, off, z, w, d, h, c, r, taper)

        # Recessed service road below the main deck. Traffic and light bars.
        for z, c in [(-1.69, azure), (-1.53, ink), (-1.455, pink), (-0.98, steel)]:
            wall(0, 3.69, z, 5.58, 0.075, 0.037, c)
        for j in range(39):
            t = (j - 19) * 0.143
            wall(t, 3.67, -1.34, 0.093, 0.045, 0.244, iron)
            for k in range(3):
                lit = rng.choice([cyan, gold, pink, blue, steel, iron, iron])
                wall(t, 3.705, -1.3 + 0.067 * k, 0.084, 0.013, 0.04, lit)
        for t in [-2.64, -1.65, -0.70, 0.70, 1.65, 2.64]:
            wall(t, 3.72, -1.75, 0.39, 0.45, 0.93, navy, 0.06, 0.72)
            wall(t, 3.918, -1.65, 0.18, 0.063, 0.76, ink)
            wall(t, 3.951, -1.59, 0.065, 0.018, 0.56, azure)
        # Armoured carrier skirts with docking ports.
        for j in range(-4, 5):
            t = j * 0.66
            wall(t, 3.96, -0.72, 0.60, 0.21, 0.51, iron, 0.04)
            wall(t, 4.047, -0.66, 0.56, 0.14, 0.42, slate, 0.025)
            wall(t, 4.117, -0.58, 0.38, 0.04, 0.18, ink)
            wall(t, 4.142, -0.53, 0.32, 0.022, 0.064, cyan if abs(j) != 3 else gold)
            if j % 2 == 0:
                wall(t, 3.926, -0.22, 0.55, 0.25, 0.24, steel, 0.023)
                wall(t, 3.94, 0.022, 0.42, 0.122, 0.01, navy)
        for t in (-3.05, 3.05):
            wall(t, 3.81, -0.71, 0.55, 0.63, 0.79, steel, 0.08, 0.92)
            wall(t, 3.81, 0.08, 0.42, 0.46, 0.045, ink, 0.045)
            wall(t, 3.81, 0.126, 0.31, 0.32, 0.02, pink, 0.02)
        # Banked, upward sloping plates on the lower hull.
        for j in range(-2, 3):
            t = j * 0.84
            wall(t, 2.61, -2.71, 0.68, 0.37, 0.71, slate, 0.042, 1.16)
            wall(t, 2.852, -2.65, 0.5, 0.215, 0.53, iron, 0.025)
            for k in range(4):
                wall(
                    t,
                    2.96,
                    -2.56 + k * 0.092,
                    0.31,
                    0.024,
                    0.044,
                    azure if j % 2 else violet,
                )
    # Landing deck with a fine panel grid, runways, and teal signal paths.
    for i in range(8):
        for j in range(8):
            x, y = i - 3.5, j - 3.5
            if abs(x) + abs(y) > 6.9:
                continue
            c = mult(navy, rng.uniform(0.96, 1.22))
            top(trim(x * 0.96, y * 0.96, 0.935, 0.935, 0.08), 0.004, c)
            for side in (-1, 1):
                line(
                    x * 0.96 + 0.24 * side,
                    y * 0.96 - 0.405,
                    0.008,
                    x * 0.96 + 0.36 * side,
                    y * 0.96 - 0.405,
                    0.021,
                    slate,
                )
    for n in range(4):
        a = n * tau / 4
        for t in (-3.06, 3.06):
            wall_panel(a, t, 3.055, 0.006, 1.09, 1.06, 0.02, navy, 0.14)
            for j in range(6):
                wall_panel(a, t, 2.89 + j * 0.09, 0.027, 0.75, 0.052, 0.008, ink)
        wall_panel(a, 0, 3.676, 0.01, 5.83, 0.083, 0.012, ink)
        wall_panel(a, 0, 3.677, 0.022, 5.71, 0.03, 0.004, cyan)
        for j in range(-14, 15):
            wall_panel(
                a,
                j * 0.19,
                3.47,
                0.012,
                0.09,
                0.19,
                0.008,
                amber if abs(j) < 5 else steel,
            )
    for x, y in [
        (-2.76, -1.72),
        (-2.65, 1.13),
        (0.15, 2.875),
        (2.76, 1.72),
        (2.65, -1.13),
        (-0.15, -2.875),
    ]:
        for i, (w, hue) in enumerate([(0.53, ink), (0.32, blue), (0.09, cyan)]):
            line(0, 0, 0.016 + i * 0.004, x, y, w, hue)
        pad(x, y)
    reactor()


def aerial(x, y, h):
    block(x, y, 0, 0.43, 0.48, 0.41, iron, 0.05)
    block(x, y, 0.41, 0.42, 0.46, 0.042, pink, 0.05)
    block(x, y, 0.452, 0.33, 0.41, 0.36, slate, 0.04, 0.0, 0.61)
    cylinder(x, y, 0.802, 0.105, h * 0.56, navy, 0.6, n=8)
    cylinder(x, y, 0.82, 0.035, h, steel, 0.8, n=8)
    for dz, c, r in [
        (0.4, cyan, 0.105),
        (0.76, iron, 0.082),
        (0.81, gold, 0.06),
        (1, pink, 0.052),
    ]:
        cylinder(x, y, 0.82 + h * dz, r, 0.067, c, n=8)


thrusters = []


def engine(x, y, z, k):
    for dz, r, h, c, t in [
        (0, 0.58, 0.21, iron, 0.85),
        (0.08, 0.635, 0.10, cyan, 1),
        (0.18, 0.63, 0.1, iron, 1),
        (0.28, 0.65, 0.31, slate, 1.12),
        (0.59, 0.745, 0.1, ink, 1),
        (0.68, 0.75, 0.095, azure, 1),
        (0.77, 0.76, 0.14, navy, 1),
        (0.91, 0.76, 0.5, iron, 0.91),
        (1.41, 0.7, 0.07, cyan, 1),
        (1.48, 0.65, 0.12, slate, 0.92),
    ]:
        cylinder(x, y, z + dz * k, r * k, h * k, c, t, n=16)
    for n in range(16):
        a = n * tau / 16
        block(
            x + 0.753 * k * cos(a),
            y + 0.753 * k * sin(a),
            z + 0.9 * k,
            0.06 * k,
            0.106 * k,
            0.42 * k,
            steel,
            0.0,
            a,
        )
    thrusters.append((x, y, z, k))


deck()
for x, y, h in [
    (-3.77, -2.79, 1.53),
    (-3.58, -3.14, 0.65),
    (3.59, 2.69, 1.1),
    (3.36, 3.18, 0.52),
    (-3.57, 3.24, 0.64),
]:
    aerial(x, y, h)
for x, y in [(-2.67, -2.67), (2.67, -2.67), (2.67, 2.67), (-2.67, 2.67)]:
    engine(x, y, -3.03, 1.05)
for x, y in [(-1.6, -1.6), (1.6, -1.6), (1.6, 1.6)]:
    engine(x, y, -3.70, 0.69)


def render():
    mesh = bpy.data.meshes.new("Landing bays")
    mesh.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new("Platform", mesh)
    sc.collection.objects.link(ob)
    mesh.materials.append(mat)
    attr = mesh.color_attributes.new(name="finish", type="FLOAT_COLOR", domain="FACE")
    linear = np.ones((len(colours), 4), dtype=np.float32)
    linear[:, :3] = np.power(np.array(colours, dtype=np.float32) / 255, 2.2)
    attr.data.foreach_set("color", linear.ravel())
    mesh.update()
    with tempfile.TemporaryDirectory() as folder:
        sc.render.filepath = str(Path(folder) / "reactor.exr")
        bpy.ops.render.render(write_still=True)
        layer = bpy.data.images.load(sc.render.filepath)
        out = np.empty(size * size * 4, dtype=np.float32)
        layer.pixels.foreach_get(out)
        return out.reshape(size, size, 4)[::-1]


def finish(buffer):
    frame = buffer[:, :, :3]
    alpha = buffer[:, :, 3:4]
    # Plumes fade in screen space below each engine, behind the hull.
    tx = (np.arange(size, dtype=np.float32) / size - 0.5)[None, :] * 12
    ty = (np.arange(size, dtype=np.float32) / size - 0.5)[:, None] * 12
    beam = np.zeros((size, size, 3), dtype=np.float32)
    for x, y, z, k in thrusters:
        u = x * cos(angle) + y * sin(angle)
        v = (x * sin(angle) - y * cos(angle)) * sin(angle) - z * cos(angle)
        dx, dy = (tx - u) / k, (ty - v) / k
        f = np.maximum(0, dy)
        a = np.exp(
            -((dx / (0.48 + 0.18 * f)) ** 2) * 1.6 - 2.67 * f - dy.clip(max=0) ** 2 * 22
        )
        b = np.exp(-((dx / 0.21) ** 2) * 1.7 - 3.25 * f - dy.clip(max=0) ** 2 * 22)
        beam[:] += a[..., None] * (0.04, 1.8, 4) + b[..., None] * (1.1, 1.5, 2)
    frame += beam * (1 - alpha)
    peaks = np.maximum(0, frame - 0.88)
    glare = np.zeros_like(frame)
    for r, strength in [(2, 0.75), (7, 0.68), (17, 0.4), (30, 0.23)]:
        s = r * size / 1440
        glare += ndimage.gaussian_filter(peaks, (s, s, 0), mode="constant") * strength
    frame += glare
    tail = np.clip(5.96 - np.abs(ty), 0, 1) * np.clip(5.96 - np.abs(tx), 0, 1)
    frame *= tail[..., None] ** 3
    frame = np.minimum(1, frame) ** (1 / 2.2)
    # Keep the exported bloom straight-alpha for ordinary browser compositing.
    alpha = np.maximum(alpha, np.max(frame, axis=2, keepdims=True))
    frame /= np.maximum(0.001, alpha)
    data = np.dstack([frame, alpha])
    out = Image.fromarray(np.uint8(np.clip(data * 255 + 0.5, 0, 255)))
    out.save(target, quality=94, method=6)


finish(render())
