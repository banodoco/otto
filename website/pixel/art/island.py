"""Rebuild the low-poly island with blender -b --factory-startup -t 2 -P art/island.py.
For a quick test append -- 640 /path/to/preview.webp.
Use -- --neighbors to bake four outlying terraces in a single atlas.
Use -- --dry for the moment before Blue releases the waterfall.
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
batch = args == ["--neighbors"]
dry = args == ["--dry"]
size = 640 if batch else 768 if dry else int(args[0]) if args else 1440
out = args[1] if len(args) > 1 else str(root / "public/art/island.webp")
if batch:
    out = str(root / "public/art/neighbors.webp")
if dry:
    out = str(root / "public/art/bedrock.webp")
b.ops.wm.read_factory_settings(use_empty=True)
S = b.context.scene
S.render.engine = "CYCLES"
S.cycles.samples = 12 if size > 700 and not dry else 8
S.cycles.max_bounces = 1
S.cycles.use_denoising = False
S.render.resolution_percentage = 100
S.render.film_transparent = True
S.render.image_settings.file_format = "WEBP"
S.render.image_settings.color_mode = "RGBA"
S.render.image_settings.quality = 85 if batch or dry else 93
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
bank = (len(verts), len(faces), len(cols))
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


if dry:
    # Preserve the sequence of random choices so both landscapes register.
    del verts[bank[0] :]
    del faces[bank[1] :]
    del cols[bank[2] :]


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
# The old bridge holds a socket for the file. The floor is shared by
# the first six actors, on the same axis as the freestanding highway.
for i in range(12):
    x = -1.27 + i * 0.226
    z = 0.083 + 0.109 * sin(pi * i / 11)
    box(x, -0.17, z, 0.219, 1.15, 0.095, "8d4038", "ffa753")
    if i in (0, 11):
        for side in [-0.59, 0.59]:
            column(x, side - 0.17, z - 0.1, 0.072, 0.46, "803f33", "ffc56b", 6)
            column(x, side - 0.17, z + 0.19, 0.081, 0.07, "f8db93")

# A many-sided stone foundation, with brass inlay and a beam of sunlight.
for z, radius, height, paint, top in [
    (0.025, 1.061, 0.154, "703a34", "dd8235"),
    (0.179, 0.990, 0.095, "c97527", "ffeb99"),
    (0.274, 0.901, 0.144, "775139", "ffad38"),
    (0.418, 0.979, 0.068, "d88b2f", "ffe98f"),
    (0.486, 0.841, 0.064, "faad21", "b76628"),
    (0.550, 0.689, 0.043, "ffca42", "fffbbb"),
]:
    column(0, 0, z, radius, height, paint, top, 12, 1, pi / 12)

for j in range(12):
    a0 = tau*j/12
    x, y = 0.898*cos(a0), 0.898*sin(a0)
    column(x, y, 0.227, 0.056, 0.226, "ffdc56", "fffebb", 5)

# The six clearings are given separate approaches to the bridge.
for x, y in [(-3.33, .54), (-2.47, -2.54), (.292, -3.1), (2.53,-1.62), (3.40,1.15), (1.121,3.54)]:
    for t in (0.392, 0.529, 0.674, 0.81):
        u, v = x * t, y * t
        if abs(u-river(v)) < .925:
            continue
        column(u, v, .03, .154+t*.035, .063, "bd8e42", "ffdb70", 8)
    if abs(x-river(y)) > .728:
        column(x, y, .001, .721, .018, "70c43a", "c4df5e", 10)
        column(x, y, .019, .620, .012, "8abf43", "8ccc42", 10)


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
    (-3.50, 0.68, 0.661),
    (2.53, 3.46, 1.44),
    (3.13, 3.19, 2.45),
    (3.53, 2.82, 1.047),
    (-3.70, -1.36, 1.034),
    (-3.52, -2.72, 0.51),
    (3.57, -1.99, 1.06),
    (3.40, -2.65, 0.63),
    (2.68, -3.47, 0.53),
]:
    if not dry:
        pine(x, y, 0, h)
    else:
        pick(range(3))
for x, y, s in [
    (-2.53, -3.59, .93),
    (-2.16, -3.53, 0.64),
    (1.78, -3.54, 0.9),
    (1.42, -3.36, 0.62),
    (3.71, -.67, .67),
    (-3.68, -.42, .69),
    (2.48, -3.02, .72),
]:
    shroom(x, y, s)
for j in range(215):
    x = uni(-3.78, 3.78)
    y = uni(-3.8, 3.82)
    if x*x+y*y < 1.36 or abs(y - trail(x)) < 0.5 or abs(x - river(y)) < 0.8:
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


def neighbors():
    # Several distinct outposts share the meadow's light and materials.
    # Place them in a camera-aligned 2 × 2 atlas.
    global verts, faces, cols
    verts, faces, cols = [], [], array("f")
    random.seed(47)

    def terrace(x, y, z, w, d, h):
        join(
            rect(x, y, z + 0.10, w, d),
            rect(x, y, z + 0.26, w * 1.03, d * 1.03),
            "318953",
        )
        join(
            rect(x, y, z + 0.26, w * 1.03, d * 1.03),
            rect(x, y, z + 0.48, w, d),
            "58c937",
        )
        face("72ce34", *rect(x, y, z + 0.48, w, d))
        above = rect(x, y, z + 0.10, w, d)
        for i in range(3):
            lower = rect(
                x, y, z - h * (i + 1) / 3, w * (0.91 - 0.17 * i), d * (0.91 - 0.18 * i)
            )
            join(lower, above, ["8e4a4b", "79455b", "573961"][i])
            above = lower
        for i in range(14):
            xx = x + uni(-0.33, 0.33) * w
            yy = y + uni(-0.34, 0.34) * d
            column(
                xx, yy, z - uni(0.82, 1.35) * h, 0.065, 1.66, "423163", None, 5, 7.85
            )

    def fall(x, y, z, s):
        for i in range(9):
            h = uni(1.29, 2.4) * s
            box(
                x + i * s * 0.06,
                y,
                z - h,
                0.064 * s,
                0.165 * s,
                h,
                pick(["21d0ff", "17cdfa", "72f7ff", "44d9ff"]),
                "d6ffff",
            )

    def house(x, y, z, s=1):
        col = pick(["ff7041", "ff8844", "c9607a", "ff8143"])
        box(x, y, z, 1.07 * s, 1.1 * s, 1.08 * s, "ffe0ab")
        above = rect(x, y, z + 1.05 * s, 1.32 * s, 1.32 * s)
        join(above, rect(x, y, z + 1.81 * s, 0.29 * s, 0.26 * s), col)
        box(x - 0.17 * s, y - 0.55 * s, z, 0.34 * s, 0.09 * s, 0.65 * s, "803a37")
        box(
            x + 0.25 * s,
            y - 0.557 * s,
            z + 0.55 * s,
            0.23 * s,
            0.09 * s,
            0.29 * s,
            "fff8bd",
        )
        box(
            x + 0.38 * s,
            y - 0.23 * s,
            z + 1.18 * s,
            0.21 * s,
            0.24 * s,
            0.6 * s,
            "67385b",
        )

    for i in range(4):
        offset = len(verts)
        w = [5.7, 6.6, 6.0, 6.8][i]
        terrace(0, 0, -0.52, w, 5.08, 2.58)
        terrace(-1.07, 0.64, 0.41, 3.54, 2.98, 1.76)
        if i % 2 == 0:
            terrace(1.57, -1.23, 0.12, 2.41, 2.65, 1.74)
            fall(0.67, -2.62, 0.63, 1.61)
        else:
            box(0, -1.77, 0.04, 1.68, 1.6, 0.063, "25ddec", "58efff")
            fall(-0.79, -2.66, 0.08, 2.11)
        for k in range(12):
            x = uni(-2.41, 2.15)
            y = uni(-0.86, 1.81)
            if x > 1.0 and y < 0.22:
                continue
            if (i == 1 or i == 3) and x < 1 and x > -1.67:
                continue
            h = 0.86 if x < 0.75 else 0.39
            pine(x, y, h, uni(0.6, 2.1))
        if i == 1:
            # Beacon
            x, y = -0.79, 0.65
            for j in range(4):
                column(
                    x,
                    y,
                    0.88 + 0.53 * j,
                    0.58 - j * 0.041,
                    0.55,
                    "fff2da" if j % 2 == 0 else "ff6957",
                    None,
                    9,
                    0.93,
                )
            column(x, y, 3.0, 0.62, 0.135, "653d4f")
            column(x, y, 3.14, 0.381, 0.46, "fff5a6")
            column(x, y, 3.6, 0.72, 0.56, "ef5542", None, 8, 0.12)
        elif i == 3:
            for x, y, s in [
                (-1.5, 0.9, 1.29),
                (-0.49, -0.13, 0.97),
                (-1.98, -0.6, 0.73),
            ]:
                house(x, y, 0.86, s)
        elif i == 2:
            house(1.82, -0.77, 0.61, 1.08)
        else:
            pine(0.22, 0.62, 0.93, 2.43)
        pine(-1.92, -1.66, 0, 1.22)
        column(-0.67, -1.49, 0.02, 0.56, 0.11, "26d9fb", "50ecff", 7)
        for j in range(3):
            shroom(-2.25 + j * 0.45, -1.99, 0.56)
        shift = camera.rotation_euler.to_matrix() @ Vector(
            (6 * (i % 2 * 2 - 1), 6 * (1 - 2 * (i // 2)), 0)
        )
        for k in range(offset, len(verts)):
            verts[k] = Vector(verts[k]) + shift
    cam.ortho_scale = 24


if batch:
    neighbors()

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
