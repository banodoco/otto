"""Rebuild the low-poly island with blender -b --factory-startup -t 2 -P art/island.py.
For a quick test append -- 640 /path/to/preview.webp.
"""

import random
import sys
from array import array
from math import cos, pi, radians, sin, tau
from pathlib import Path

import bpy as b
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
root = Path(__file__).resolve().parents[1]
size = int(args[0]) if args else 1440
out = args[1] if len(args) > 1 else str(root / "public/art/island.webp")
b.ops.wm.read_factory_settings(use_empty=True)
S = b.context.scene
S.render.engine = "CYCLES"
S.cycles.samples = 12 if size > 700 else 2
S.cycles.max_bounces = 1
S.cycles.use_denoising = False
S.render.resolution_percentage = 100
S.render.film_transparent = True
S.render.image_settings.file_format = "WEBP"
S.render.image_settings.color_mode = "RGBA"
S.render.image_settings.quality = 93
S.render.resolution_x = size
S.render.resolution_y = size
S.view_settings.view_transform = "Standard"
S.world = b.data.worlds.new("Sky")
S.world.color = (0.41, 0.51, 0.73)
cam = b.data.cameras.new("Orthographic")
cam.type = "ORTHO"
cam.ortho_scale = 12
camera = b.data.objects.new("Camera", cam)
S.collection.objects.link(camera)
a = radians(32)
camera.location = Vector((sin(a) * cos(a), -(cos(a) ** 2), sin(a))) * 24
camera.rotation_euler = (-camera.location).to_track_quat("-Z", "Y").to_euler()
S.camera = camera


def sun(name, loc, rgb, power):
    data = b.data.lights.new(name, "SUN")
    data.energy = power
    data.angle = 0.075
    data.color = rgb
    ob = b.data.objects.new(name, data)
    S.collection.objects.link(ob)
    ob.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()


sun("peach", (-6, -5, 9), (1, 0.85, 0.58), 2.69)
sun("pink", (3, 5, 4), (1, 0.51, 0.47), 1.69)
random.seed(47)
r = random.random
uni = random.uniform
pick = random.choice
verts = []
faces = []
cols = array("f")


def face(c, *points):
    idx = len(verts)
    verts.extend(points)
    faces.append(tuple(range(idx, idx + len(points))))
    rgb = tuple((u / 255) ** 2.2 for u in bytes.fromhex(c))
    cols.extend((*rgb, 1.0) * len(points))


def join(a, d, c):
    for i in range(len(a)):
        face(c if isinstance(c, str) else pick(c), a[i - 1], a[i], d[i], d[i - 1])


def disk(x, y, z, rx, ry, n=8, ang=0):
    return [
        (x + rx * cos(i * tau / n + ang), y + ry * sin(i * tau / n + ang), z)
        for i in range(n)
    ]


def column(x, y, z, rad, h, c, top=None, n=7, k=1, ang=0):
    a = disk(x, y, z, rad, rad, n, ang)
    d = disk(x, y, z + h, rad * k, rad * k, n, ang)
    join(a, d, c)
    face(top or c, *d)
    face(c, *a[::-1])


def rect(x, y, z, w, d):
    return [
        (x + w * i * 0.5, y + d * j * 0.5, z)
        for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    ]


def box(x, y, z, w, d, h, c, top=None):
    a = rect(x, y, z, w, d)
    k = rect(x, y, z + h, w, d)
    join(a, k, c)
    face(top or c, *k)
    face(c, *a[::-1])


def point(t, angle):
    x, y, z = t
    return (x * cos(angle) - y * sin(angle), x * sin(angle) + y * cos(angle), z)


def rim(z, rad, offset=0.23):
    return [
        point(p, j * pi / 2)
        for j in range(4)
        for p in [(-rad + offset, -rad, z), (rad - offset, -rad, z)]
    ]


# A grassy lip over a checkered escarpment.
join(rim(-0.14, 4.05), rim(0, 4), "7fd834")
join(rim(-0.36, 3.98), rim(-0.14, 4.05), "4aba42")
join(rim(-0.45, 3.91), rim(-0.36, 3.98), "289048")
face("73cd3e", *rim(0, 4))
join(rim(-1.78, 3.75), rim(-0.45, 3.96), "71384b")
for side in range(4):
    angle = side * pi / 2
    for i in range(12):
        start = -3.74 + i * 0.62
        for row in range(2):
            col = ("db803f", "b05238", "b95a43", "923b42")[(i + row) % 2 + row * 2]
            lower = -1.07 - row * 0.62
            upper = -0.45 - row * 0.62
            y = -3.98 + row * 0.085
            tile = [
                (start, y + 0.085, lower),
                (start + 0.62, y + 0.085, lower),
                (start + 0.62, y, upper),
                (start, y, upper),
            ]
            face(col, *[point(p, angle) for p in tile])
        if r() < 0.65:
            x, y, z = point((start + 0.31, -3.96, -0.41), angle)
            column(x * 0.99, y * 0.99, -0.63, 0.184, 0.39, "289547", None, 5, 1.18)
# Angular suspended crags in a sequence of cooling colours.
ring = rim(-1.655, 3.86, 0.38)


def divide(ring):
    return [
        tuple(x + (y - x) * j / n for x, y in zip(p, q))
        for i, p in enumerate(ring)
        for q in [ring[(i + 1) % len(ring)]]
        for n in [7 if i % 2 == 0 else 1]
        for j in range(n)
    ]


ring = divide(ring)
for z, s, col in [
    (-2.2, 0.9, ["904453", "a04e53", "743b52"]),
    (-2.95, 0.74, ["733c59", "57385b", "633654"]),
    (-3.48, 0.5, ["58365f", "44325c", "362849"]),
    (-4.05, 0.25, ["39274c", "282341", "50305e"]),
]:
    below = [
        (x * s + uni(-0.13, 0.13), y * s + uni(-0.13, 0.13), z + uni(-0.27, 0.27))
        for x, y, _ in divide(rim(z, 3.87, 0.38))
    ]
    for j in range(len(ring)):
        face(pick(col), below[j - 1], below[j], ring[j])
        face(pick(col), below[j - 1], ring[j], ring[j - 1])
    ring = below
face("2b2144", *ring[::-1])
for i in range(28):
    x = uni(-2.1, 2.1)
    y = uni(-2.1, 2.1)
    column(x, y, -4.37 + r(), 0.047, 1.76, "42264d", None, 5, 9)


# Cut a meandering blue ribbon through the meadow.
def river(y):
    return 0.166 * y + 0.67 * sin((y - 0.15) * 0.71) + 0.03


for step in range(32):
    y = -4 + step * 0.25
    d = river(y + 0.25)
    x = river(y)
    for i, (l, h, c) in enumerate(
        [
            (-0.84, 0.84, "49c355"),
            (-0.76, 0.76, "ffd976"),
            (-0.67, 0.67, "92fbed"),
            (-0.56, 0.56, "15d8e6"),
            (-0.39, 0.42, "15bfe4"),
        ]
    ):
        z = 0.012 + i * 0.008
        face(
            c, (x + l, y, z), (x + h, y, z), (d + h, y + 0.25, z), (d + l, y + 0.25, z)
        )
    for j in range(2):
        px = x + uni(-0.47, 0.47)
        face(
            pick(["b3fffe", "56edff", "46d8f8"]),
            *rect(px, y + r() * 0.22, 0.056, uni(0.05, 0.28), 0.026),
        )
# A curled lip and a curtain of foaming water, dispersing into sky below.
X = river(-4)
for i in range(17):
    x = X - 0.68 + i * 0.08
    color = pick(["21ccef", "0fb2ef", "5bf1fc", "32e5fc", "67ffff"])
    if i in (0, 16):
        color = "bfffff"
    end = uni(-4.26, -3.21)
    line = [
        (-3.92, 0.06),
        (-4.12, 0.06),
        (-4.3, -0.08),
        (-4.43, -0.35),
        (-4.48, -1.15),
        (-4.58, end),
    ]
    for j in range(len(line) - 1):
        ya, za = line[j]
        yd, zd = line[j + 1]
        face(
            color if j > 1 else "a7ffff",
            (x, yd, zd),
            (x + 0.081, yd, zd),
            (x + 0.081, ya, za),
            (x, ya, za),
        )
    for j in range(2):
        box(
            x + uni(-0.3, 0.3),
            uni(-4.68, -4.56),
            end + uni(-0.25, 1.3),
            0.046,
            0.048,
            uni(0.11, 0.38),
            pick(["adfaff", "2ad7fb", "e7feff"]),
        )


# Winding path to a wooden bridge.
def trail(x):
    return 0.54 * sin(x * 1.63) - 0.38 + x * 0.22


for i in range(40):
    x = -4 + i * 0.2
    y = trail(x)
    d = trail(x + 0.2)
    if -0.96 < x < 0.54:
        continue
    for j, (w, c) in enumerate([(0.44, "c7ca4e"), (0.38, "ffd267")]):
        z = 0.065 + 0.006 * j
        face(c, (x, y - w, z), (x + 0.2, d - w, z), (x + 0.2, d + w, z), (x, y + w, z))
    for u in range(2):
        face("fff3ab", *rect(x + 0.1, y + uni(-0.27, 0.27), 0.08, 0.085, 0.064))
for i in range(10):
    x = -1.39 + i * 0.23
    z = 0.083 + 0.12 * sin(pi * i / 9)
    box(x, -0.61, z, 0.223, 0.89, 0.095, "8d4038", "ffa753")
    if i in (1, 5, 8):
        for side in [-0.44, 0.44]:
            column(x, side - 0.61, z - 0.1, 0.066, 0.46, "803f33", "ffc56b", 6)
            column(x, side - 0.61, z + 0.19, 0.071, 0.07, "f8db93")


def pine(x, y, z, h):
    column(x, y, z, 0.075 * h, 0.42 * h, "86432d", "a34b28", 6, 0.79)
    colors = pick(
        [
            ["218e45", "3dc453", "91dc43"],
            ["0e7957", "17ad61", "50dd74"],
            ["128457", "25bf68", "68e863"],
        ]
    )
    for j in range(3):
        column(
            x,
            y,
            z + h * (0.12 + j * 0.209),
            h * (0.29 - 0.053 * j),
            h * (0.46 + j * 0.02),
            colors[j],
            None,
            7,
            0.011,
            0.1 + 0.26 * j,
        )


def shroom(x, y, s):
    column(x, y, 0, s * 0.13, s * 0.44, "fff4a8", None, 8, 0.75)
    for za, zb, ra, rb, color in [
        (0.29, 0.375, 0.25, 0.35, "ffe995"),
        (0.375, 0.54, 0.35, 0.29, "ff2c31"),
        (0.54, 0.65, 0.29, 0.15, "ff5244"),
    ]:
        column(x, y, za * s, ra * s, s * (zb - za), color, None, 9, rb / ra)
    face("ffffd2", *disk(x, y, 0.651 * s, 0.106 * s, 0.106 * s))
    for j in range(7):
        a = j * tau / 7
        xx = x + s * 0.32 * cos(a)
        yy = y + s * 0.32 * sin(a)
        column(xx, yy, s * 0.44, s * 0.047, s * 0.076, "fffbe1", None, 6, 0.83)


for x, y, h in [
    (-3.45, 3.2, 2.38),
    (-2.51, 3.43, 1.59),
    (-3.34, 2, 1.76),
    (-3.47, 1.23, 1.08),
    (-1.85, 3.53, 0.95),
    (1.85, 3.55, 1.3),
    (2.86, 3.13, 2.26),
    (3.36, 2.26, 1.58),
    (3.21, 1.44, 0.95),
    (-3.43, -2.05, 1.72),
    (-3.3, -3.11, 1.09),
    (3.52, -2.31, 0.86),
    (3.34, -3.15, 1.45),
    (2.55, -3.47, 0.83),
]:
    pine(x, y, 0, h)
for x, y, s in [
    (-2.58, -3.37, 1),
    (-2.16, -3.53, 0.64),
    (1.78, -3.54, 0.9),
    (1.42, -3.36, 0.62),
    (3.35, 0.8, 0.86),
    (-3.25, 0.25, 1.1),
    (2.89, -1.44, 0.82),
]:
    shroom(x, y, s)
for j in range(215):
    x = uni(-3.78, 3.78)
    y = uni(-3.8, 3.82)
    if abs(y - trail(x)) < 0.5 or abs(x - river(y)) < 0.8:
        continue
    for k in range(3):
        dx = uni(-0.12, 0.12)
        dy = uni(-0.123, 0.123)
        face(
            pick(["4eac3b", "bcee42", "7fce32", "5fc03a"]),
            (x + dx, y + dy, 0),
            (x + dx + 0.046, y + dy, 0.001),
            (x + dx + 0.018, y + dy - 0.02, uni(0.08, 0.2)),
        )
    if r() < 0.23:
        column(
            x,
            y,
            0.05,
            0.083,
            0.074,
            pick(["ffd831", "ff684a", "fffdce", "fff27b"]),
            None,
            5,
            0.65,
        )


# Floating collectible rings
def ring(x, y, z):
    profiles = []
    for j in range(15):
        t = tau * j / 14
        points = []
        for k in range(7):
            h = k * tau / 7
            radius = 0.22 + 0.055 * sin(h)
            points.append(
                (x + radius * cos(t), y + 0.061 * cos(h), z + radius * sin(t))
            )
        profiles.append(points)
    for i in range(14):
        join(profiles[i], profiles[i + 1], "fffde4" if i in (3, 4) else "ffc31a")


for i in range(3):
    ring(-2.39 + i * 0.69, 3.55, 2.15 + 0.26 * sin(i * pi / 2))

mesh = b.data.meshes.new("Island")
mesh.from_pydata(verts, [], faces)
attr = mesh.color_attributes.new(name="palette", type="FLOAT_COLOR", domain="CORNER")
attr.data.foreach_set("color", cols)
mesh.update()
obj = b.data.objects.new("Valley", mesh)
S.collection.objects.link(obj)
m = b.data.materials.new("Tints")
m.use_nodes = True
nodes = m.node_tree.nodes
links = m.node_tree.links
nodes.clear()
p = nodes.new("ShaderNodeVertexColor")
p.layer_name = "palette"
d = nodes.new("ShaderNodeBsdfDiffuse")
e = nodes.new("ShaderNodeEmission")
e.inputs["Strength"].default_value = 0.21
add = nodes.new("ShaderNodeAddShader")
links.new(p.outputs[0], d.inputs[0])
links.new(p.outputs[0], e.inputs[0])
links.new(d.outputs[0], add.inputs[0])
links.new(e.outputs[0], add.inputs[1])
links.new(add.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs[0])
mesh.materials.append(m)
S.render.filepath = out
b.ops.render.render(write_still=True)
