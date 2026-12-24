"""Generate a jewel city in Blender 4.3 with NumPy, Pillow and SciPy.
blender -b -t 1 -P art/arcology.py
Pass -- 720 /path/to/preview.webp for a smaller render.
Pass -- --layers to export raise.webp and raise-small.webp for the city reveal.
The 2 × 2 atlases contain the base, district, landmarks, and transit in row order.
"""

import math
import random
import sys
import tempfile
from math import cos, hypot, pi, sin
from pathlib import Path

import bpy
import numpy as np
from PIL import Image
from scipy import ndimage

options = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
layers = options == ["--layers"]
size = 960 if layers else int(options[0]) if options else 2304
target = (
    Path(options[1])
    if len(options) > 1
    else Path(__file__).resolve().parents[1] / "public/art/arcology.webp"
)
rng = random.Random(813)
r, u, choose = rng.random, rng.uniform, rng.choice
az = math.radians(32)
s, c = sin(az), cos(az)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 3 if size < 1024 else 8
scene.cycles.max_bounces = 0
scene.cycles.use_denoising = False
scene.render.resolution_x = size
scene.render.resolution_y = size
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = "OPEN_EXR"
scene.render.image_settings.color_depth = "32"
scene.render.image_settings.color_mode = "RGBA"
scene.render.threads_mode = "FIXED"
scene.render.threads = 1
bpy.ops.object.camera_add(
    location=(30 * s * c, -30 * c * c, 30 * s), rotation=(pi / 2 - az, 0, az)
)
cam = scene.camera = bpy.context.object
cam.data.type = "ORTHO"
cam.data.ortho_scale = 12
material = bpy.data.materials.new("Architectural lighting")
material.use_nodes = True
material.cycles.emission_sampling = "NONE"
nodes = material.node_tree.nodes
links = material.node_tree.links
emission = nodes.new("ShaderNodeEmission")
attr = nodes.new("ShaderNodeAttribute")
attr.attribute_name = "tint"
links.new(attr.outputs["Color"], emission.inputs[0])
links.new(emission.outputs[0], nodes["Material Output"].inputs[0])
verts, faces, colors = [], [], []
parts = []
secondary = False


def surface(points, color):
    # Warm reflections on the district facing the setting sun.
    x, y, z = points[0]
    depth = max(0, (6 - z + s * x - c * y) / 10)
    exposure = min(1.0, max(0.0, (0.45 + (c * y - s * x) * 0.15 + z * 0.13))) ** 2
    sky = (155, 74, 128)
    color = tuple(
        (1.05 - 0.26 * depth) * v + exposure * lamp * (1.0 - min(v / 225, 1.0)) * 0.39
        for v, lamp in zip(color, sky)
    )
    if secondary:
        # Keep distant office lights softer than the six foreground faces.
        color = tuple(0.717 * v + h for v, h in zip(color, (2, 4, 11)))
    k = len(verts)
    verts.extend(points)
    faces.append(tuple(range(k, len(verts))))
    colors.append(color)


def bake():
    mesh = bpy.data.meshes.new("Arcology")
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new("City", mesh)
    scene.collection.objects.link(obj)
    parts.append(obj)
    mesh.materials.append(material)
    tint = mesh.color_attributes.new(name="tint", type="FLOAT_COLOR", domain="FACE")
    linear = np.ones((len(faces), 4), dtype=np.float32)
    linear[:, :3] = np.power(
        np.maximum(0, np.array(colors, dtype=np.float32)) / 255, 2.2
    )
    tint.data.foreach_set("color", linear.ravel())
    mesh.update()
    print("Baked", len(faces), "panels", flush=True)
    colors.clear()
    verts.clear()
    faces.clear()


def rgb(a, k):
    return tuple(v * k for v in a)


def mix(a, b, f):
    return tuple(i + (j - i) * f for i, j in zip(a, b))


def plane(x, y, z):
    return c * x + s * y, s * (s * x - c * y) - c * z


def xy(u, v):
    return c * u + s * v, s * u - c * v


def wall(a, b, z0, z1, tint):
    surface([(*a, z0), (*b, z0), (*b, z1), (*a, z1)], tint)


def rect(x, y, w, d, k=0):
    a = x - w / 2
    b = x + w / 2
    f = y - d / 2
    g = y + d / 2
    if not k:
        return [(a, f), (b, f), (b, g), (a, g)]
    return [
        (a + k, f),
        (b - k, f),
        (b, f + k),
        (b, g - k),
        (b - k, g),
        (a + k, g),
        (a, g - k),
        (a, f + k),
    ]


def disk(x, y, w, d, n=24):
    return [
        (x + cos(i * 2 * pi / n) * w / 2, y + sin(i * 2 * pi / n) * d / 2)
        for i in range(n)
    ]


def sides(pts):
    for a, b in zip(pts, pts[1:] + pts[:1]):
        dx = b[0] - a[0]
        dy = b[1] - a[1]
        l = hypot(dx, dy)
        if l < 0.00001 or dx * c + dy * s < 0:
            continue
        yield a, b, dx, dy, l


def block(pts, z, h, col, lit=False):
    for a, b, dx, dy, l in sides(pts):
        level = 1 if lit else 0.91 - 0.29 * dy / l + 0.36 * abs(dy * dx) / (l * l)
        wall(a, b, z, z + h, rgb(col, level))
    surface(
        [(*a, z + h) for a in pts],
        col if lit else mix(rgb(col, 1.56), (230, 153, 222), 0.16),
    )


def box(x, y, z, w, d, h, col, k=0, lit=False):
    block(rect(x, y, w, d, k), z, h, col, lit)


def ring(x, y, radius, w, z, h, col, count=120):
    for i in range(count):
        a, b = i * 2 * pi / count, (i + 1) * 2 * pi / count

        def p(t, d):
            return x + cos(t) * (radius + d), y + sin(t) * (radius + d)

        surface(
            [
                (*p(a, -w / 2), z),
                (*p(a, w / 2), z),
                (*p(b, w / 2), z),
                (*p(b, -w / 2), z),
            ],
            col,
        )
        wall(p(a, w / 2), p(b, w / 2), z - h, z, rgb(col, 0.79))
        wall(p(a, -w / 2), p(b, -w / 2), z - h, z, rgb(col, 0.65))


def route(a, b, w, z, h, col):
    x, y = a
    dx, dy = b[0] - x, b[1] - y
    l = hypot(dx, dy)
    px, py = -dy / l * w / 2, dx / l * w / 2
    aa = (x + px, y + py)
    bb = (b[0] + px, b[1] + py)
    cc = (b[0] - px, b[1] - py)
    dd = (x - px, y - py)
    surface([(*a, z) for a in (aa, bb, cc, dd)], col)
    wall(aa, bb, z - h, z, rgb(col, 0.7))
    wall(cc, dd, z - h, z, rgb(col, 0.7))


metal = (44, 53, 92)
ink = (10, 13, 35)
panel = (25, 28, 58)
ice = (103, 204, 360)
mint = (84, 420, 336)
gold = (462, 257, 72)
plum = (275, 141, 498)
pink = (468, 82, 189)
warm = (414, 201, 101)
window = [warm, ice, (300, 214, 177), (99, 145, 250), (252, 177, 128), (220, 229, 290)]
colorset = [gold, mint, ice, plum, pink]
# The foundation is a stack of cantilevered decks with clamps on the edges.
for z, w, k, h, t in [
    (-2.46, 3.8, 0.55, 0.44, ink),
    (-2.16, 4.5, 0.51, 0.22, metal),
    (-2.02, 5.22, 0.44, 0.49, panel),
    (-1.68, 6.18, 0.54, 0.73, ink),
    (-1.22, 7.36, 0.63, 0.36, metal),
    (-1.04, 7.55, 0.65, 0.52, ink),
    (-0.78, 7.70, 0.69, 0.08, ice),
    (-0.69, 7.86, 0.7, 0.47, panel),
    (-0.29, 8, 0.74, 0.12, metal),
    (-0.18, 7.97, 0.74, 0.038, mint),
    (-0.14, 8, 0.74, 0.14, panel),
]:
    box(0, 0, z, w, w, h, t, k)
for level, (w, b, h) in enumerate(
    [
        (3.78, -2.58, 0.44),
        (5.21, -2.05, 0.44),
        (6.16, -1.7, 0.67),
        (7.55, -1.25, 0.48),
        (7.84, -0.73, 0.54),
    ]
):
    for flip in range(2):

        def edge(a, b, z, d, wid, thick, col, cut=0, flip=flip):
            if flip:
                box(b, a, z, wid, d, thick, col, cut)
            else:
                box(a, -b, z, d, wid, thick, col, cut)

        count = round(w * 2.7)
        for i in range(count):
            spacing = (w - 1.08) / count
            x = spacing * (i - (count - 1) * 0.5)
            y = w * 0.5
            z = b + u(-0.1, 0.05)
            wid = u(0.08, 0.27)
            ht = h * u(0.68, 1.25)
            edge(x, y, z, spacing * 0.89, wid, ht, choose([ink, metal, panel]), 0.033)
            edge(x, y + wid * 0.5, z + 0.02, spacing * 0.69, 0.03, ht * 0.78, ink)
            for j in range(4):
                edge(
                    x,
                    y + wid * 0.5 + 0.021,
                    z + 0.08 + 0.066 * j,
                    spacing * 0.61,
                    0.018,
                    0.023,
                    choose([panel, ink, metal, metal, ice, gold])
                    if r() < 0.5
                    else metal,
                )
            if i % 4 == 0:
                edge(x, y, z - 0.18, 0.14, 0.12, 0.17, panel)
                edge(x, y, z - 0.135, 0.145, 0.125, 0.035, mint)
            if i % 3 == 1:
                edge(
                    x,
                    y + wid * 0.5 + 0.016,
                    z + 0.12,
                    0.033,
                    0.04,
                    ht * 0.7,
                    choose(colorset),
                )
# Corner antigravity pods and round cooling ports.
for x, y in [
    (-3.29, -3.29),
    (3.29, -3.29),
    (3.29, 3.29),
    (-3.29, 3.29),
    (0, -3.49),
    (3.49, 0),
    (1.54, -3.32),
]:
    z0 = u(-2.01, -1.62)
    for dz, w, h, tc in [
        (0, 0.45, 0.25, panel),
        (0.03, 0.46, 0.046, mint),
        (0.23, 0.71, 0.12, metal),
        (0.36, 0.6, 0.51, ink),
        (0.44, 0.62, 0.034, ice),
        (0.73, 0.88, 0.15, panel),
        (0.82, 0.83, 0.3, metal),
        (1, 0.92, 0.07, mint),
    ]:
        block(disk(x, y, w, w), z0 + dz, h, tc)
    for j in range(10):
        a, b = x + 0.31 * cos(j * pi * 0.2), y + 0.31 * sin(j * pi * 0.2)
        box(a, b, z0 + 0.35, 0.067, 0.067, 0.37, metal)
    for z, w, h, col in [
        (-0.83, 0.85, 0.67, panel),
        (-0.21, 0.93, 0.12, metal),
        (-0.13, 0.97, 0.07, plum),
        (-0.07, 0.91, 0.12, panel),
    ]:
        block(disk(x, y, w, w), z, h, col)


# Lit offices on curved or chamfered facades.
def offices(pts, z, top, accent, hero=False):
    base = choose([(18, 27, 64), (23, 29, 69), (21, 33, 66), (32, 34, 81)])
    density = u(0.085, 0.29)
    floors = max(round((top - z) / (0.081 if hero else 0.067)), 1)
    for a, b, dx, dy, l in sides(pts):

        def at(t, q=0.0, a=a, dx=dx, dy=dy, l=l):
            return a[0] + t * dx + q * dy / l, a[1] + t * dy - q * dx / l

        shade = 0.85 - 0.31 * dy / l
        wall(a, b, z, top, rgb(base, shade))
        cols = max(round(l / (0.076 if hero else 0.062)), 1)
        lamps = [choose(window), choose(window), choose(window)]
        for row in range(floors):
            q = row / floors
            z0 = z + (top - z) * q
            dz = (top - z) / floors
            glow = 0.09 + 0.46 * q**2
            tint = mix(
                rgb(base, shade),
                (114, 174, 255) if dy > 0 else (255, 125, 155),
                glow * 0.74 * shade,
            )
            wall(at(0, 0.001), at(1, 0.001), z0, z0 + 0.83 * dz, tint)
            for i in range(cols):
                light = choose(lamps) if r() < density else rgb(tint, u(0.47, 1.52))
                wall(
                    at((i + 0.1) / cols, 0.002),
                    at((i + 0.89) / cols, 0.002),
                    z0 + 0.05 * dz,
                    z0 + 0.65 * dz,
                    rgb(light, u(0.68, 1.24)),
                )
            if hero and row % 8 == 0:
                wall(at(0, 0.003), at(1, 0.003), z0, z0 + 0.018, accent)
        if hero or r() < 0.23:
            for t in (0, 0.955):
                wall(at(t, 0.004), at(t + 0.041, 0.004), z, top, metal)
                if hero:
                    wall(at(t, 0.005), at(t + 0.02, 0.005), z, top, accent)
    surface([(*a, top) for a in pts], metal)


def skyscraper(x, y, w, d, h):
    accent = choose(colorset)
    cylinder = r() < 0.17
    cuts = choose([0.05, 0.17, 0.27])

    def shape(w, d):
        return disk(x, y, w, d, 16) if cylinder else rect(x, y, w, d, min(w, d) * cuts)

    lo = 0.015
    if h > 1 and r() < 0.7:
        hi = h * u(0.33, 0.8)
        offices(shape(w, d), lo, hi, accent)
        block(shape(w * 1.04, d * 1.04), hi, 0.052, panel)
        block(shape(w * 1.045, d * 1.045), hi + 0.02, 0.021, accent, True)
        w *= 0.84
        d *= 0.84
        lo = hi + 0.05
    offices(shape(w, d), lo, h, accent)
    block(shape(w * 1.01, d * 1.01), h, 0.055, panel)
    if r() < 0.46:
        block(shape(w * 1.015, d * 1.015), h + 0.024, 0.022, accent, True)
    block(shape(w * 0.85, d * 0.85), h + 0.055, 0.02, metal)
    for j in range(2):
        box(x + (j - 0.5) * w * 0.33, y, h + 0.068, w * 0.27, d * 0.61, 0.056, panel)
        box(x + (j - 0.5) * w * 0.33, y, h + 0.127, w * 0.24, d * 0.55, 0.014, metal)
    if h > 1 and r() < 0.67:
        ht = u(0.23, 0.65)
        box(x, y, h + 0.05, 0.027, 0.027, ht, metal)
        box(x, y, h + ht, 0.038, 0.038, 0.068, pink)


# Street grid, scale, service lights.
for i in range(-5, 6):
    for axis in (0, 1):
        for d in (-0.033, 0.033):
            q = i * 0.7 + d
            a, b = ((q, -3.76), (q, 3.76)) if axis else ((-3.76, q), (3.76, q))
            route(a, b, 0.012, 0.018, 0.012, choose([warm, ice, mint, metal]))
if layers:
    bake()
pads = [
    (0, -1.26, 2.55, 1.42, mint),
    (-3.35, 1.12, 5, 1.12, gold),
    (3.35, 0.76, 5, 1.12, plum),
]
secondary = True
for i in range(12):
    for j in range(12):
        x, y = (i - 5.5) * 0.64, (j - 5.5) * 0.64
        if abs(x) + abs(y) > 6.61:
            continue
        uu, v = plane(x, y, 0)
        if any(hypot(uu - a, v / s - b) < w * 0.78 for a, b, t, w, _ in pads):
            continue
        if hypot(uu, v / s - 2.37) < 1.17:
            continue
        if abs(uu) < 1 and v < 0:
            continue
        if abs(uu) < 0.66 and v < 1.6:
            continue
        ht = u(0.33, 1.58) if v < 0.4 else u(0.19, 0.73)
        if v < -0.25 and abs(uu) > 1.2 and abs(uu) < 2.57:
            ht *= u(1.11, 1.96)
        ht = min(ht, (v + 3.46) / c)
        if ht > 0.115:
            skyscraper(x, y, u(0.34, 0.55), u(0.32, 0.54), ht)

if layers:
    bake()

secondary = False
# Three landmark towers with exposed illuminated structural frames.
for idx, (a, b, roof, w, accent) in enumerate(pads):
    x, y = xy(a, b)
    top = (6 + s * b - roof) / c

    def rim(k, x=x, y=y, w=w):
        return rect(x, y, k * w, k * w, 0.11 * k * w)

    block(rim(0.97), 0.02, 0.76, panel)
    offices(rim(1.02), 0.12, 0.68, accent, True)
    block(rim(1.08), 0.67, 0.11, metal)
    block(rim(1.09), 0.72, 0.035, accent, True)
    offices(rim(0.78), 0.78, top - 0.155, accent, True)
    for side in (-1, 1):
        for other in (-1, 1):
            xx, yy = x + 0.357 * w * side, y + 0.357 * w * other
            box(xx, yy, 0.74, 0.116, 0.116, top - 0.83, metal, 0.027)
            box(xx, yy, 0.75, 0.128, 0.124, top - 0.97, rgb(accent, 0.64), 0.034)
            box(xx, yy, 0.77, 0.13, 0.127, top - 1, panel, 0.046)
    for k, color, dz, h in [
        (0.89, ink, -0.22, 0.13),
        (1, metal, -0.16, 0.116),
        (1.02, accent, -0.101, 0.049),
        (1, panel, -0.05, 0.05),
        (0.91, accent, 0, 0.01),
        (0.86, ink, 0.01, 0.01),
        (0.8, metal, 0.02, 0.02),
    ]:
        block(rim(k), top + dz, h, color, color == accent)
bake()

# Station plaza and elevated maglev line.
ax, ay = xy(0, 2.39)
for radius, z, h, color in [
    (0.97, 0.02, 0.22, panel),
    (0.92, 0.24, 0.055, mint),
    (0.88, 0.29, 0.12, ink),
    (0.74, 0.41, 0.035, ice),
    (0.69, 0.44, 0.03, panel),
]:
    block(disk(ax, ay, radius * 2, radius * 2, 48), z, h, color)
for j in range(4):
    ring(ax, ay, 0.31 + 0.105 * j, 0.025, 0.5, 0.02, choose([mint, ice, gold]))
for j in range(24):
    t = j * pi / 12
    block(
        disk(ax + 0.77 * cos(t), ay + 0.77 * sin(t), 0.047, 0.047, 8),
        0.407,
        0.025,
        mint,
    )
block(disk(ax, ay, 0.49, 0.49, 24), 0.484, 0.053, ice)
block(disk(ax, ay, 0.42, 0.42, 24), 0.534, 0.081, mint)
block(disk(ax, ay, 0.38, 0.38, 24), 0.608, 0.097, metal)
# The left spoke is a proposal. Draw it live when the owner tries the change.
for x, y in [xy(3.35, 0.76), xy(0, -1.26)]:
    for i in [0.33, 0.65]:
        xx = ax + (x - ax) * i
        yy = ay + (y - ay) * i
        box(xx, yy, 0.012, 0.116, 0.116, 0.67, metal, 0.03)
        box(xx, yy, 0.53, 0.128, 0.128, 0.04, gold, 0.03)
    route((ax, ay), (x, y), 0.25, 0.78, 0.13, panel)
    route((ax, ay), (x, y), 0.19, 0.79, 0.023, mint)
    route((ax, ay), (x, y), 0.138, 0.8, 0.019, metal)
for t in range(18):
    a = 2 * pi * t / 18
    x, y = cos(a), sin(a)
    route((x * 3.54, y * 3.54), (x * 5.26, y * 5.26), 0.125, 0.57, 0.11, metal)
    block(disk(x * 3.72, y * 3.72, 0.14, 0.14, 10), 0, 0.54, panel)
    route((x * 3.54, y * 3.54), (x * 5.26, y * 5.26), 0.039, 0.575, 0.016, ice)
    block(disk(x * 5.22, y * 5.22, 0.16, 0.16, 10), 0.3, 0.54, panel)
    block(disk(x * 5.22, y * 5.22, 0.17, 0.17, 10), 0.42, 0.09, mint)
for rad, w, z, h, col in [
    (5.23, 0.25, 0.75, 0.1, panel),
    (5.23, 0.32, 0.8, 0.06, metal),
    (5.23, 0.305, 0.823, 0.029, ink),
    (5.12, 0.034, 0.84, 0.042, mint),
    (5.23, 0.019, 0.84, 0.015, ice),
    (5.36, 0.039, 0.85, 0.051, gold),
]:
    ring(0, 0, rad, w, z, h, col, 200)
bake()


def render(pods):
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "arcology.exr")
        bpy.ops.render.render(write_still=True)
        layer = bpy.data.images.load(scene.render.filepath)
        out = np.empty(size * size * 4, dtype=np.float32)
        layer.pixels.foreach_get(out)
        frame = out.reshape(size, size, 4)[::-1]
    strip = frame[:, :, :3].copy()
    alpha = frame[:, :, 3:]
    peaks = np.maximum(strip - 0.41, 0)
    for k, v in [(1.6, 0.45), (4, 0.32), (12, 0.25), (36, 0.18)]:
        strip += (
            ndimage.gaussian_filter(peaks, (k * size / 1440, k * size / 1440, 0)) * v
        )
    if pods:
        # Sky spill and pool of light below the antigravity pods.
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) * 12 / size
        for i, j in [
            (-3.29, -3.29),
            (3.29, -3.29),
            (3.29, 3.29),
            (-3.29, 3.29),
            (0, -3.49),
            (3.49, 0),
            (1.54, -3.32),
        ]:
            dx, dy = plane(i, j, -1.69)
            depth = yy - (dy + 6)
            jet = np.exp(-np.maximum(0, depth) * 3) * np.clip(depth * 8, 0, 1)
            halo = jet * np.exp(-(((xx - (dx + 6)) / 0.145) ** 2))
            strip += (
                halo[:, :, None]
                * np.array([0.01, 0.75, 0.98], dtype=np.float32)
                * (1 - alpha)
            )
    f = np.clip(strip, 0, 1) ** (1 / 2.2)
    a = np.maximum(alpha, f.max(axis=2, keepdims=True))
    # Fall off to zero at the texture boundary. A faint edge on a small
    # ring becomes a visible vertical seam as the camera enters the city.
    yy, xx = np.ogrid[-1 : 1 : complex(0, size), -1 : 1 : complex(0, size)]
    edge = np.clip((1 - np.maximum(np.abs(xx), np.abs(yy))) * 11.8, 0, 1)
    edge = edge * edge * (3 - 2 * edge)
    rgba = np.concatenate([f / np.maximum(a, 0.001), a * edge[:, :, None]], axis=2)
    return Image.fromarray(np.uint8(np.clip(rgba * 255 + 0.5, 0, 255)))


if layers:
    atlas = Image.new("RGBA", (1280, 1280))
    for index in range(len(parts)):
        # Previously built sections punch out any hidden portions of this layer.
        # This lets the ring disappear behind the towers in a source-over draw.
        for n, part in enumerate(parts):
            part.hide_render = n > index
            part.is_holdout = n < index
        tile = render(index == 0).resize((640, 640), Image.Resampling.LANCZOS)
        atlas.paste(tile, (index % 2 * 640, index // 2 * 640))
    atlas.save(target.with_name("raise.webp"), quality=82, method=5)
    atlas.resize((640, 640), Image.Resampling.LANCZOS).save(
        target.with_name("raise-small.webp"), quality=78, method=5
    )
else:
    render(True).save(target, quality=91, method=4)
