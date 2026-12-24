"""Generate the twilight city plate. Run in Blender 4.3 with NumPy, Pillow and SciPy.

    blender -b --factory-startup -t 2 -P art/city.py
    blender -b --factory-startup -t 2 -P art/city.py -- 1024 /path/to/preview.webp

The buildings, bridges, street lights, cars and mechanical equipment are meshes.
Facade lighting is baked onto faces and rendered in linear light with Cycles.
The mountains, cloud banks, atmospheric perspective and lens glow are procedural.
"""

import math
import random
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from PIL import Image
from scipy import ndimage

args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
width = int(args[0]) if args else 2304
height = round(width * 5 / 8)
target = (
    Path(args[1]) if len(args) > 1 else Path(__file__).resolve().parents[1] / "public/art/city.webp"
)
rng = random.Random(778)
illum = random.Random(116393)
detail = random.Random(61329)
r, uniform, pick = rng.random, rng.uniform, rng.choice
camera_z, horizon, vanish = 91, 0.563, 0.68
rng_np = np.random.default_rng(413)
if not bpy.app.background:
    raise SystemExit("Render from the command line in background mode.")
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 4 if width < 1300 else 12
scene.cycles.use_denoising = False
scene.cycles.max_bounces = 0
scene.cycles.use_adaptive_sampling = False
scene.render.resolution_x, scene.render.resolution_y = width, height
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = "OPEN_EXR"
scene.render.image_settings.color_depth = "32"
scene.render.image_settings.color_mode = "RGBA"
scene.render.threads_mode = "FIXED"
scene.render.threads = 2
scene.render.filter_size = 1.15
bpy.ops.object.camera_add(location=(0, 0, camera_z), rotation=(math.pi / 2, 0, 0))
scene.camera = bpy.context.object
lens = scene.camera.data
lens.lens, lens.sensor_width = 18, 36
lens.shift_x, lens.shift_y = 0.5 - vanish, (horizon - 0.5) * height / width
lens.clip_end = 5500

material = bpy.data.materials.new("City lights")
material.use_nodes = True
material.cycles.emission_sampling = "NONE"
nodes, links = material.node_tree.nodes, material.node_tree.links
emission = nodes.new("ShaderNodeEmission")
attribute = nodes.new("ShaderNodeAttribute")
attribute.attribute_name = "baked"
links.new(attribute.outputs["Color"], emission.inputs[0])
links.new(emission.outputs[0], nodes["Material Output"].inputs[0])


# Colours are in display units, but lights can extend well above 255 for bloom.
def mul(c, v):
    return tuple(i * v for i in c)


def mix(c, d, f):
    return tuple(i + (j - i) * f for i, j in zip(c, d))


verts, faces, colors = [], [], []


def panel(a, b, c, d, color):
    i = len(verts)
    verts.extend((a, b, c, d))
    faces.append((i, i + 1, i + 2, i + 3))
    colors.append(color)


def flush():
    print("Creating mesh", len(faces), flush=True)
    mesh = bpy.data.meshes.new("District")
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new("District", mesh)
    scene.collection.objects.link(obj)
    mesh.materials.append(material)
    attr = mesh.color_attributes.new(name="baked", type="FLOAT_COLOR", domain="FACE")
    linear = np.empty((len(faces), 4), dtype=np.float32)
    linear[:, :3] = np.power(np.maximum(0, np.array(colors, dtype=np.float32)) / 255, 2.2)
    linear[:, 3] = 1.0
    attr.data.foreach_set("color", linear.ravel())
    mesh.update()
    verts.clear()
    faces.clear()
    colors.clear()


def wall(a, b, z0, z1, color, bias=0):
    ax, ay = a
    bx, by = b
    if bias:
        ax, ay = ax * (1 - bias), ay * (1 - bias)
        bx, by = bx * (1 - bias), by * (1 - bias)
    panel((ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1), color)


def box(x, y, z, w, d, h, color):
    a, b = x - w / 2, x + w / 2
    u, v = y - d / 2, y + d / 2
    wall((a, u), (b, u), z, z + h, color)
    side = b if x < 0 else a
    wall((side, u), (side, v), z, z + h, mul(color, 1.42))
    if z + h < camera_z:
        panel((a, u, z + h), (b, u, z + h), (b, v, z + h), (a, v, z + h), mul(color, 1.75))


def perspective(y, x):
    # Scattering is stronger in the direction of the sunset.
    edge = math.exp(-(((x / y - 0.02) * 3.9) ** 2))
    t = 1 - math.exp(-((y / 655) ** 1.39))
    return t, mix((76, 68, 150), (184, 92, 139), edge)


palettes = [
    (80, 250, 232),
    (130, 184, 255),
    (112, 142, 255),
    (213, 158, 253),
    (255, 107, 110),
    (255, 169, 102),
    (254, 117, 185),
]
bulbs = [
    (255, 204, 147),
    (255, 173, 104),
    (238, 202, 162),
    (116, 209, 255),
    (124, 151, 248),
    (174, 203, 255),
    (255, 145, 98),
]
steel = [(13, 17, 45), (24, 23, 56), (19, 21, 54), (12, 17, 44), (27, 29, 60)]


def terrace(x, y, z, w, d, base):
    # Roof structures and the light strips below their handrails.
    for _ in range(illum.randint(1, 3)):
        dx, dy = w * illum.uniform(-0.34, 0.34), d * illum.uniform(-0.28, 0.28)
        bx, by = x + dx, y + dy
        strip = illum.choice([(155, 211, 255), (255, 167, 90), (187, 143, 242)])
        for k in range(4):
            box(bx - 1.6 + k, by, z, 0.82, 1.3, 1.15, mul(base, 0.75))
            box(bx - 1.6 + k, by, z + 1.15, 0.42, 0.86, 0.1, mul(base, 0.59))
        if illum.random() < 0.54:
            box(bx, by - 0.68, z + 0.28, 3.8, 0.28, 0.16, mul(strip, 0.63))
        if illum.random() < 0.33:
            mast = illum.uniform(3.4, 9.1)
            box(bx, by, z, 0.24, 0.31, mast, mul(base, 0.52))
            for n in range(3):
                box(bx, by, z + mast - 1.32 * n, 0.94, 0.62, 0.28, mul(base, 1.26))


def tower(x, y, z, w, d, landmark=False):
    haze, air = perspective(y, x)
    light = pick(palettes)
    lamp = pick(bulbs)
    shell = pick(steel)
    shading = uniform(0.68, 1.12)

    def tint(c):
        return mix(c, air, haze)

    base = tint(mul(shell, shading))
    roof = tint(mul(shell, 1.8))
    accent = tint(mul(light, uniform(1.05, 2.45)))
    far = y > 780
    style = rng.randrange(6)
    trim = landmark or r() < 0.16
    cut = min(w, d) * pick([0, 0, 0.08, 0.16, 0.22])
    if y > 480:
        # Keep the centre of the valley open to the sunset.
        z *= 1 - 0.65 * math.exp(-(((x / y - 0.02) * 6) ** 2))
    depth = z
    extent = rng.randint(2, 4) if landmark else pick([1, 1, 1, 1, 2, 2, 3])
    lo = 0
    for level in range(extent):
        top = z if level == extent - 1 else lo + (z - lo) * uniform(0.55, 0.93)
        a, b, u, v = x - w / 2, x + w / 2, y - d / 2, y + d / 2
        k = min(cut, w * 0.28, d * 0.28)
        pts = [
            (a + k, u),
            (b - k, u),
            (b, u + k),
            (b, v - k),
            (b - k, v),
            (a + k, v),
            (a, v - k),
            (a, u + k),
        ]
        for idx, (p, q) in enumerate(zip(pts, pts[1:] + pts[:1])):
            dx, dy = q[0] - p[0], q[1] - p[1]
            length = math.hypot(dx, dy)
            if length == 0 or p[1] * dx - p[0] * dy < 0:
                continue
            glass = tint(mul(shell, shading * (0.8 + 0.7 * abs(dy) / length)))
            wall(p, q, lo, top, glass)

            def pos(t, p=p, dx=dx, dy=dy):
                return (p[0] + dx * t, p[1] + dy * t)

            if landmark or (length > 9 and y < 350):
                # Grazing sky reflections on the crown.
                for j in range(23):
                    v0, v1 = j / 23, (j + 1) / 23
                    wall(
                        p,
                        q,
                        lo + (top - lo) * v0,
                        lo + (top - lo) * v1,
                        mul(glass, 0.56 + 0.77 * v0**2),
                        0.00003,
                    )
                if landmark and length > 7:
                    c = tint((78, 106, 213))
                    for f in (0.011, 0.989):
                        wall(pos(f), pos(f + 0.008), lo, top, c, 0.00047)
            if trim:
                wall(p, q, top - 2.8, top, mul(base, 0.56), 0.00021)
                wall(p, q, top - 1.85, top - 1.18, accent, 0.0003)
                wall(p, q, top - 0.78, top - 0.65, accent, 0.0003)
                if style % 2 == 0 and length > 7:
                    wall(pos(0.035), pos(0.053), lo, top, accent, 0.00032)
            if y > 1500:
                continue
            n = max(1, round(length / (2.31 if y < 510 else 4.2)))
            m = max(1, round((top - lo) / uniform(3.75, 4.6)))
            step = (top - lo) / m
            if idx % 2 != 0 and k < 2:
                continue
            density = uniform(0.075, 0.38)
            reflection = (1 - abs(x) / y) * 0.38 if x * dy < 0 else 0.03
            skyshine = mix((137, 136, 218), (255, 139, 92), reflection * 2.35)
            gloss = detail.uniform(0.34, 2)
            grilles = detail.choice([1, 3, 5, 6])
            if y < 620 and length > 4:
                for j in range(0, n, grilles):
                    wall(
                        pos(j / n), pos(min(1, (j + 0.23) / n)), lo, top, mul(glass, 0.57), 0.00041
                    )
                wall(p, q, top - 0.24, top, mul(roof, 0.86), 0.0005)
                for i in range(1, m, detail.choice([2, 4, 6])):
                    wall(
                        p, q, lo + step * i - 0.35, lo + step * i + 0.06, mul(glass, 1.35), 0.00054
                    )
            if y < 460 and length > 9 and m > 10 and detail.random() < 0.13:
                # Abstract neon inset running down a few storeys.
                left = detail.choice([0.08, 0.72])
                c = tint(detail.choice(palettes))
                j = detail.randint(5, 9)
                wall(
                    pos(left),
                    pos(left + 0.19),
                    top - step * j,
                    top - step * 1.6,
                    mul(c, 0.31),
                    0.00065,
                )
                for i in range(4, j * 2):
                    end = top - step * i * 0.5
                    wall(
                        pos(left + 0.018),
                        pos(left + detail.uniform(0.07, 0.16)),
                        end,
                        end + 0.67,
                        mul(c, 1.5),
                        0.0007,
                    )

            slats = style in (1, 4)
            if slats:
                for j in range(n):
                    wall(
                        pos((j + 0.08) / n), pos((j + 0.3) / n), lo, top, mul(glass, 0.80), 0.00005
                    )
            for i in range(m):
                z0 = lo + step * i
                if z0 < camera_z - 0.56 * y or (far and r() < 0.6):
                    continue
                floor = uniform(0.42, 1.75)
                if style == 0 or (style == 5 and i % 3 == 0):
                    wall(p, q, z0, z0 + step * 0.25, mul(glass, 0.72), 0.00009)
                if style == 2 and r() < 0.13:
                    wall(
                        pos(0.07),
                        pos(0.93),
                        z0 + 0.3 * step,
                        z0 + 0.56 * step,
                        tint(mul(lamp, uniform(0.25, 1.5))),
                        0.0002,
                    )
                    continue
                for j in range(n):
                    on = r() < density * floor
                    if not on and (far or r() < 0.21):
                        continue
                    if on:
                        c = mul(lamp if r() < 0.85 else pick(bulbs), uniform(0.25, 1.1) * floor)
                    else:
                        # Slanted glass catching the pink light above the surrounding roofs.
                        amt = max(0, min(0.68, (z0 - 20) / 170 * reflection * gloss))
                        amt *= detail.uniform(0.5, 1.5)
                        c = mix(mul(shell, uniform(0.58, 1.33)), skyshine, amt)
                    pad = 0.19 if slats else 0.08
                    bottom = z0 + (0.23 if slats else 0.35) * step
                    upper = z0 + (0.89 if slats else 0.72) * step
                    left, right = pos((j + pad) / n), pos((j + 1 - pad) / n)
                    wall(left, right, bottom, upper, tint(c), 0.0002)
                    if on and y < 520:
                        wall(
                            left,
                            right,
                            bottom,
                            upper - 0.58 * (upper - bottom),
                            tint(mul(c, 0.62)),
                            0.00025,
                        )
                        if detail.random() < 0.5:
                            wall(
                                pos((j + 0.46) / n),
                                pos((j + 0.53) / n),
                                bottom,
                                upper,
                                glass,
                                0.00026,
                            )
            if length > 13 and y < 600 and style >= 4:
                for j in range(1, n, 3):
                    wall(pos(j / n - 0.04), pos(j / n + 0.03), lo, top, base, 0.0004)
        if top < camera_z:
            for p, q in zip(pts, pts[1:] + pts[:1]):
                panel((*p, top), (*q, top), (x, y, top), (x, y, top), roof)
            if y < 420:
                terrace(x, y, top, w, d, base)
            for p, q in zip(pts, pts[1:] + pts[:1]):
                wall(p, q, top, top + 0.55, base)
                wall(p, q, top + 0.55, top + 0.66, mul(roof, 1.35))
            for _ in range(detail.randrange(4, 12)):
                px = x + w * detail.uniform(-0.31, 0.31)
                py = y + d * detail.uniform(-0.29, 0.29)
                box(px, py, top, 1.75, 2.4, 0.9, mul(base, 0.75))
                for dy in (-0.6, -0.3, 0, 0.3, 0.6):
                    box(px, py + dy, top + 0.9, 1.4, 0.15, 0.13, base)
            for _ in range(rng.randrange(1, 6)):
                box(
                    x + w * uniform(-0.28, 0.28),
                    y + d * uniform(-0.25, 0.25),
                    top,
                    w * uniform(0.11, 0.38),
                    d * uniform(0.15, 0.43),
                    uniform(0.6, 3),
                    base,
                )
        lo = top
        w, d = w * uniform(0.58, 0.93), d * uniform(0.61, 0.91)
    if landmark or (depth > 77 and r() < 0.43):
        for j in range(rng.randint(1, 4)):
            ant = uniform(5, 28 if landmark else 15)
            px = x + w * uniform(-0.34, 0.34)
            box(px, y, z, 0.41, 0.41, ant, base)
            box(px, y, z, 1.7, 1.7, ant * 0.22, base)
            for dz in range(3, round(ant), 4):
                box(px, y, z + dz, 1.0, 1.0, 0.51, mul(base, 1.31))
            if j == 0 or r() < 0.34:
                box(px, y, z + ant, 0.95, 0.95, 0.9, tint((580, 58, 87)))


# Carriageways are modelled in road coordinates then projected into world space.
def route(y):
    return -42 + 76 * math.sin(y * 0.0119 - 2.32) + 0.041 * y


def crossing(x):
    return 183 + 20 * math.sin(0.018 * x)


def road(z, transverse=False):
    def at(t, dx, dz=0):
        return (t, crossing(t) + dx, z + dz) if transverse else (route(t) + dx, t, z + dz)

    def stripe(a, b, left, right, dz, color):
        panel(at(a, left, dz), at(a, right, dz), at(b, right, dz), at(b, left, dz), color)

    for t in range(-430, 210, 4) if transverse else range(75, 1200, 4):
        x, y, _ = at(t, 0)
        fog, air = perspective(y, x)

        def tint(c, air=air, fog=fog):
            return mix(c, air, fog)

        stripe(t, t + 4, -13, 13, 0, tint((34, 34, 73)))
        for lane in (-10, -6, -2, 2, 6, 10):
            base = (700, 85, 55) if lane < 0 else (403, 518, 730)
            for n in (-0.58, 0.58):
                c = mul(base, detail.uniform(0.42, 0.71))
                stripe(t, t + 4, lane + n - 0.129, lane + n + 0.129, 0.18, tint(c))
        for edge in (-13, 13):
            panel(
                at(t, edge, 0.96),
                at(t + 4, edge, 0.96),
                at(t + 4, edge, -3),
                at(t, edge, -3),
                tint((14, 17, 43)),
            )
            for dz in (-1.6, -0.3):
                panel(
                    at(t, edge, dz + 0.13),
                    at(t + 4, edge, dz + 0.13),
                    at(t + 4, edge, dz),
                    at(t, edge, dz),
                    tint((44, 47, 83)),
                )
            stripe(t, t + 4, edge - 0.25, edge + 0.25, 0.98, tint((202, 131, 244)))
        for lane in (-8, -4, 4, 8):
            stripe(t, t + 2, lane - 0.10, lane + 0.10, 0.06, tint((155, 150, 198)))
        stripe(t, t + 4, -0.23, 0.23, 0.1, tint((98, 100, 152)))
        if t % 20 < 4:
            box(x, y, -5, 3, 5, z + 4, tint((19, 20, 47)))
            for edge in (-12.7, 12.7):
                x0, y0, _ = at(t, edge)
                box(x0, y0, z, 0.18, 0.18, 4.2, tint((28, 32, 63)))
                box(x0, y0, z + 4.2, 0.6, 0.6, 0.4, tint((600, 385, 238)))
        for lane in (-10, -6, -2, 2, 6, 10):
            if r() > 0.24:
                continue
            hot = lane < 0
            c = tint((700, 102, 70) if hot else (443, 590, 770))
            x0, y0, _ = at(t, lane)
            box(
                x0,
                y0,
                z + 0.1,
                3.8 if transverse else 1.85,
                1.85 if transverse else 3.8,
                1.3,
                tint((38, 39, 68)),
            )
            for n in (-0.6, 0.6):
                stripe(t - 2, t, lane + n - 0.21, lane + n + 0.21, 1.41, c)
                stripe(t - 6, t - 2, lane + n - 0.24, lane + n + 0.24, 0.15, mul(c, 0.56))


panel((-5000, 0, -1), (5000, 0, -1), (5000, 4000, -1), (-5000, 4000, -1), (18, 18, 42))
road(27)
road(13, True)
# Distinct skyline anchors of different heights.
for x, y, z, w in [
    (-285, 332, 200, 50),
    (-142, 455, 179, 34),
    (93, 293, 180, 43),
    (144, 360, 219, 35),
    (151, 246, 145, 35),
    (48, 540, 191, 28),
    (-457, 428, 241, 54),
    (-80, 722, 227, 37),
]:
    tower(x, y, z, w, w * 0.78, True)
flush()
for start, stop, step in [(52, 332, 29), (332, 690, 36), (690, 1130, 47), (1130, 2480, 63)]:
    for y0 in range(start, stop, step):
        for x0 in range(round(-1.45 * y0) - 42, round(0.78 * y0) + 48, step):
            x = x0 + uniform(-0.06, 0.06) * step
            y = y0 + uniform(-0.06, 0.06) * step
            w, d = uniform(0.5, 0.91) * step, uniform(0.49, 0.91) * step
            if abs(x - route(y)) < w * 0.6 + 17 or abs(y - crossing(x)) < d * 0.6 + 16:
                continue
            if y < 240:
                z = uniform(17, 68)
                if y < 150:
                    z = min(z, uniform(30, 55))
            elif y < 660:
                z = uniform(28, 78) + (r() ** 5) * 103
            else:
                z = uniform(63, 142) + (r() ** 5) * 176
            if z < camera_z - y * 0.6:
                continue
            if x < route(y) and 120 < y < 390 and abs(x - route(y)) < 0.63 * y:
                z = min(z, (route(y) - x) * 0.21 + 17)
            if x > route(y) and y < 230:
                z = min(z, 22 + 0.24 * (x - route(y)))
            tower(x, y, z, w, d)
        if len(faces) > 95000:
            flush()
    if faces:
        flush()


# Service lanes and smaller buildings under the expressway.
for y in range(150, 460, 10):
    x = route(y)
    if abs(y - crossing(x)) < 16:
        continue
    for side in (-1, 1):
        cx = x + side * illum.uniform(14, 24)
        h = illum.uniform(4.5, 10.5)
        box(cx, y, 0, 9.0, 8.0, h, (22, 26, 54))
        c = illum.choice([(170, 120, 255), (229, 104, 75), (131, 193, 245)])
        for j in range(4):
            if illum.random() < 0.75:
                box(
                    cx - 3 + j * 2, y - 4.0, h - 2.0, 1.4, 0.4, 1.2, mul(c, illum.uniform(0.3, 1.7))
                )
        box(cx, y - 4.0, h - 0.57, 9.0, 0.25, 0.25, mul(c, 0.7))
        if illum.random() < 0.68:
            box(cx, y, h, 3.2, 2.4, 1.8, (21, 23, 45))
    for j in (-5.6, 5.6):
        box(x + j, y, 0, 0.65, 6.0, 0.12, (189, 93, 125))
flush()


def render():
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "lights.exr")
        bpy.ops.render.render(write_still=True)
        layer = bpy.data.images.load(scene.render.filepath)
        out = np.empty(width * height * 4, dtype=np.float32)
        layer.pixels.foreach_get(out)
        return out.reshape(height, width, 4)[::-1]


def noise(h, w):
    # Coherent noise, always generated at the final aspect.
    data = rng_np.normal(size=(h, w)).astype(np.float32)
    return ndimage.zoom(data, (height / h, width / w), order=3)


def sky():
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, width, dtype=np.float32)[None, :]
    glow = np.exp(-(((x - 0.69) / 0.34) ** 2))
    # Backlit banks of high clouds.
    n = sum(noise(17 * k, 5 * k) / (k**0.78) for k in (1, 2, 4, 8, 16, 32))
    n += 0.47 * noise(49, 8) + 0.22 * noise(137, 19)
    n += np.exp(-(((y - 0.375) / 0.094) ** 2)) * 0.49
    clouds = np.clip((n - 0.51) * 0.65, 0, 1)
    sky_levels = np.array([0, 0.13, 0.25, 0.34, 0.405, 0.455, 0.48, 0.52, 0.56, 0.63, 1])
    colors = np.array(
        [
            [8, 10, 26],
            [18, 19, 51],
            [43, 39, 101],
            [100, 73, 155],
            [174, 101, 175],
            [252, 127, 153],
            [255, 153, 129],
            [255, 194, 147],
            [248, 156, 128],
            [180, 122, 143],
            [60, 53, 92],
        ]
    )
    backdrop = np.array(
        [np.interp(y, sky_levels, c) for c in colors.T], dtype=np.float32
    ).transpose(1, 2, 0)
    sky = backdrop * (0.5 + 0.5 * glow[..., None])
    sky += (1 - glow[..., None]) * np.array([2, 10, 39], dtype=np.float32)
    sky += (0.45 * glow * np.exp(-(((y - 0.505) / 0.064) ** 2)))[..., None] * [88, 59, 25]
    shade = (0.2 + 0.6 * np.clip(y / 0.43, 0, 1))[..., None]
    sky *= 1 - clouds[..., None] * np.array([0.63, 0.43, 0.18]) * shade
    lips = np.clip(ndimage.sobel(n, axis=0) * -1.0, 0, 1)
    fire = (clouds * lips * glow * np.exp(-(((y - 0.39) / 0.094) ** 2)))[..., None]
    sky += fire * [126, 56, 33]
    sx, sy = 0.681, 0.481
    radius = np.sqrt(((x - sx) * 1.6) ** 2 + (y - sy) ** 2)
    sky += np.exp(-radius[..., None] * 16.4) * [98, 66, 34]
    sky += np.clip((0.025 - radius[..., None]) * height, 0, 1) * [255, 133, 138]
    for start, amp, tone in [
        (0.493, 0.03, [210, 102, 140]),
        (0.515, 0.026, [140, 74, 134]),
        (0.545, 0.029, [89, 55, 121]),
    ]:
        ridge = sum(
            ndimage.zoom(rng_np.uniform(-1, 1, size=k), width / k) / (k / 13) ** 0.85
            for k in (13, 26, 52, 104, 208, 416, 832)
        )
        line = start + amp * ridge[None, :] - 0.055 * (1 - glow)
        fog = np.clip((y - line) * 15, 0, 0.92)[..., None]
        mountain = np.array(tone) * (0.58 + 0.42 * glow[..., None])
        mountain = mountain * (1 - fog) + fog * np.array([198, 118, 164]) * (
            0.75 + 0.25 * glow[..., None]
        )
        mountain += np.exp(-radius[..., None] * 26.0) * [82, 46, 16]
        sky = np.where((y > line)[..., None], mountain, sky)
    # Fine stars and dust in the darker sky.
    for _ in range(530):
        px, py = detail.randrange(width), detail.randrange(int(height * 0.37))
        star = detail.uniform(8, 118) * (1 - (py / height / 0.37) ** 2)
        sky[py, px, :] += star
        if width > 1500 and star > 50:
            sky[py + 1, px, :] += star * 0.44
            sky[py, px - 1, :] += star * 0.32
    return (np.clip(sky, 0, 255).astype(np.float32) / 255) ** 2.2


def finish(layer):
    frame = layer[:, :, :3] + (1 - layer[:, :, 3:]) * sky()
    peaks = np.maximum(0.0, frame - 0.26)
    # A thin streak of light around the brightest lamps.
    frame += ndimage.gaussian_filter(np.maximum(0, frame - 1.2), (1, width * 0.009, 0)) * 0.21
    for radius, strength in [(1.4, 0.41), (5, 0.29), (20, 0.28)]:
        blur = ndimage.gaussian_filter(peaks, (radius * width / 1600, radius * width / 1600, 0))
        frame += strength * blur
    frame = np.maximum(0, frame) ** (1 / 2.2)
    y = np.linspace(0, 1, height, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, width, dtype=np.float32)[None, :]
    haze = np.exp(-(((y - 0.53) / 0.08) ** 2) - ((x - 0.69) / 0.134) ** 2)
    frame += haze[..., None] * np.array([0.133, 0.075, 0.002])
    halo = np.exp(-(((y - 0.481) / 0.094) ** 2) - ((x - 0.681) / 0.06) ** 2)
    frame += halo[..., None] * np.array([0.138, 0.061, 0.003])
    vignette = np.clip(1.0 - 0.78 * (x - 0.53) ** 2 - 0.56 * (y - 0.52) ** 2, 0.66, 1)
    frame *= vignette[..., None]
    frame += rng_np.normal(0, 0.0036, (height, width, 1)).astype(np.float32)
    image = Image.fromarray(np.uint8(np.clip(frame * 255 + 0.5, 0, 255)))
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, quality=88, method=6)


finish(render())
