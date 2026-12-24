"""Generate a voxel city planet in Blender 4.3 with NumPy, Pillow and SciPy.
blender -b -t 1 -P art/planet.py
Pass -- 720 /path/to/preview.webp for a smaller render.
"""

import math
import random
import sys
import tempfile
from math import cos, sin, sqrt
from pathlib import Path

import bpy
import numpy as np
from PIL import Image
from scipy import ndimage

options = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
size = int(options[0]) if options else 1440
target = (
    Path(options[1])
    if len(options) > 1
    else Path(__file__).resolve().parents[1] / "public/art/planet.webp"
)
rng = random.Random(813)
r, u, choose = rng.random, rng.uniform, rng.choice
az = math.radians(32)
s, c = sin(az), cos(az)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 2 if size < 1024 else 5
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
bpy.ops.object.camera_add(location=(0, 0, 30), rotation=(0, 0, 0))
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


def surface(points, color):
    k = len(verts)
    verts.extend(points)
    faces.append(tuple(range(k, len(verts))))
    colors.append(color)


def bake():
    mesh = bpy.data.meshes.new("Planet")
    mesh.from_pydata(verts, [], faces)
    scene.collection.objects.link(bpy.data.objects.new("City", mesh))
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


# Cube-sphere map with neighborhoods selected in curved coordinates.
def norm(x, y, z):
    k = 1 / sqrt(x * x + y * y + z * z)
    return x * k, y * k, z * k


def globe(face, x, y):
    px, py, pz = [(x, y, 1), (x, y, -1), (x, 1, y), (x, -1, y), (1, x, y), (-1, x, y)][
        face
    ]
    a, b, d = norm(
        px * sqrt(1 - 0.5 * (py * py + pz * pz) + py * py * pz * pz / 3),
        py * sqrt(1 - 0.5 * (px * px + pz * pz) + px * px * pz * pz / 3),
        pz * sqrt(1 - 0.5 * (px * px + py * py) + px * px * py * py / 3),
    )
    a, d = 0.95106 * a + 0.30902 * d, -0.30902 * a + 0.95106 * d
    b, d = 0.96126 * b - 0.27564 * d, 0.27564 * b + 0.96126 * d
    return 0.93969 * a - 0.34202 * b, 0.34202 * a + 0.93969 * b, d


mint = (67, 255, 190)
ice = (39, 197, 255)
rose = (255, 79, 137)
lilac = (162, 112, 255)
gold = (255, 172, 49)
ocean = (13, 34, 80)
anchors = [
    (-0.47, 0.73, 0.42, mint),
    (0.51, 0.68, 0.39, lilac),
    (0.68, 0.21, 0.38, ice),
    (0.54, -0.48, 0.46, rose),
    (-0.04, -0.73, 0.37, gold),
    (-0.62, -0.52, 0.40, mint),
    (-0.73, 0.09, 0.43, ice),
    (0.02, 0.07, 0.45, lilac),
    (0.08, -0.32, 0.32, ice),
]


def field(x, y, z):
    # Coasts and channels interrupt the regular city grid.
    X = x + 0.076 * sin(7 * y + 2 * x) + 0.036 * sin(21 * y + 7 * x + 1.5)
    Y = y + 0.07 * cos(9 * x + 2 * y) + 0.045 * sin(15 * x + 6 * y)
    districts = sorted(
        (((X - a) ** 2 + (Y - b) ** 2) / w**2, tuple(color))
        for a, b, w, color in anchors
    )
    (d, tint), (d2, _) = districts[:2]
    height = 0.88 - d + 0.16 * cos(x * 27 + y * 13) + 0.12 * sin(y * 34 - x * 21)
    if d2 - d < 0.28 and d > 0.26:
        height = -1
    if z < 0.18:
        height = max(height, 0.31 + 0.28 * cos(x * 31 + y * 14))
    return height, tint


def transport(x, y, z):
    wave1 = y + 0.19 * x + 0.21 * cos(x * 3.65 - z * 1.6) + 0.18
    wave2 = x - 0.19 * y - 0.15 * sin(y * 4.92 + z * 2.7) + 0.40
    wave3 = x + 0.21 * y + 0.14 * cos(y * 5.2 + z) + 0.12 - 0.56
    return min(abs(wave1), abs(wave2), abs(wave3))


N = 42
block_count = 0
front_count = 0
for face in range(6):
    for i in range(N):
        for j in range(N):
            p, q = (i + 0.5) * 2 / N - 1, (j + 0.5) * 2 / N - 1
            x, y, z = globe(face, p, q)
            if z < -0.54:
                continue
            region, accent = field(x, y, z)
            coast = transport(x, y, z) < 0.039
            if coast:
                region = -1

            def tile(a, b, w, d, h, face=face, p=p, q=q):
                return [
                    rgb(globe(face, p + aa / N, q + bb / N), h)
                    for aa, bb in [
                        (a - w, b - d),
                        (a + w, b - d),
                        (a + w, b + d),
                        (a - w, b + d),
                    ]
                ]

            irradiance = 0.54 + 0.43 * y - 0.26 * x + 0.14 * z
            rim = max(0, 1 - z) ** 3
            shade = mix((8, 13, 48), ocean, 0.29 + irradiance * 0.67)
            water = mix(shade, (31, 143, 225), 0.25 * rim + 0.07 * u(0, 1))
            if region < 0 and z > 0.18:
                surface(tile(0, 0, 1, 1, 4.52), water)
                if r() < 0.24:
                    surface(tile(0, 0, 0.79, 0.05, 4.527), rgb(accent, 0.68))
                continue
            surface(tile(0, 0, 1, 1, 4.52), shade)
            block_count += 1
            if z >= 0:
                front_count += 1
            strength = 0.87 if region > 0 else 0.48
            ht = 0.096 + max(0, region) * 0.24 + r() ** 3 * 0.25
            landmark = r() < 0.089 and not coast
            if landmark:
                ht += u(0.15, 0.55)
            if z < 0.3:
                ht += r() ** 5 * 0.39
            if coast:
                ht = 0.052
            ht = min(ht, 1.12)
            base = 4.52
            top = base + ht
            w = u(0.77, 0.98)
            d = u(0.76, 0.98)
            corners = tile(0, 0, w, d, top)
            bottom = tile(0, 0, w, d, base)
            color = rgb(accent, strength * (0.26 + 0.41 * irradiance) * u(0.6, 1.43))
            if r() < 0.27:
                color = mix(color, (25, 29, 60), 0.62)
            if landmark:
                color = rgb(accent, 1.08)
            if r() < 0.056:
                color = rgb(accent, 1.31)
            color = mix(color, ice, 0.13 * rim)
            surface(corners, color)
            if r() < 0.72:
                surface(
                    tile(0, 0, w * 0.71, d * 0.72, top + 0.011),
                    rgb(color, u(0.42, 0.93)),
                )
                if r() < 0.44:
                    surface(
                        tile(0.08, 0.35, w * 0.52, 0.075, top + 0.021),
                        rgb(choose([accent, (253, 213, 167)]), u(0.9, 1.62)),
                    )
            if landmark and r() < 0.48:
                surface(tile(0, 0, w * 0.84, d * 0.84, top + 0.027), (9, 14, 40))
                for side in [-0.29, 0.29]:
                    surface(tile(side, 0, 0.096, 0.31, top + 0.032), rgb(accent, 1.88))
            for k in range(4):
                t = (k + 1) % 4
                a, b, c0, d0 = bottom[k], bottom[t], corners[t], corners[k]
                if (a[2] + b[2]) < (bottom[(k + 2) % 4][2] + bottom[(k + 3) % 4][2]):
                    continue
                wallcolor = mix((7, 13, 39), color, 0.29 if k % 2 == 0 else 0.55)
                surface([a, b, c0, d0], wallcolor)

                def patch(left, right, lo, hi, col, a=a, b=b, d0=d0, c0=c0):
                    aa = mix(a, b, left)
                    bb = mix(a, b, right)
                    cc = mix(d0, c0, right)
                    dd = mix(d0, c0, left)
                    surface(
                        [
                            (*v[:2], v[2] + 0.002)
                            for v in [
                                mix(aa, dd, lo),
                                mix(bb, cc, lo),
                                mix(bb, cc, hi),
                                mix(aa, dd, hi),
                            ]
                        ],
                        col,
                    )

                if landmark or ht > 0.38:
                    patch(0, 1, 0.83, 0.88, rgb(accent, 1.15))
                    if landmark:
                        patch(0.03, 0.12, 0.04, 0.99, accent)
                    for m in range(1, round(ht * 9)):
                        a0 = m / (ht * 11)
                        if r() < 0.67:
                            patch(
                                u(0.05, 0.4),
                                u(0.54, 0.91),
                                a0,
                                a0 + 0.023 / ht,
                                rgb(
                                    choose([accent, (255, 205, 147), ice]),
                                    u(0.74, 1.66),
                                ),
                            )
                elif r() < 0.23:
                    patch(0.15, 0.88, 0.62, 0.75, rgb(accent, 1.14))
    if faces:
        bake()


# Larger, named buildings break the fine roof texture into neighborhoods.
def tower(x, y, accent, w=0.237, z=5.29):
    h = sqrt(max(0.02, 1 - x * x - y * y))
    normal = norm(x, y, h)
    U = norm(h, 0, -x)
    V = norm(-x * y, x * x + h * h, -h * y)

    def a(i, j, k):
        return tuple(v * k + w * (di * i + dj * j) for v, di, dj in zip(normal, U, V))

    def cap(rad, height, col):
        surface(
            [
                a(i * rad, j * rad, height)
                for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            ],
            col,
        )

    def block(rad, lo, hi, col):
        for i, j, t, l in [
            (1, -1, 1, 1),
            (-1, 1, -1, -1),
            (1, 1, -1, 1),
            (-1, -1, 1, -1),
        ]:
            surface(
                [
                    a(i * rad, j * rad, lo),
                    a(i * rad, j * rad, hi),
                    a(t * rad, l * rad, hi),
                    a(t * rad, l * rad, lo),
                ],
                col,
            )
        cap(rad, hi, col)

    block(1, 4.52, z, rgb(accent, 0.24))
    for k in range(1, 7):
        block(1.02, 4.52 + 0.103 * k, 4.545 + 0.103 * k, rgb(accent, 0.72))
    block(1.06, z - 0.19, z - 0.094, accent)
    block(1.09, z - 0.088, z, rgb(accent, 0.81))
    cap(0.94, z + 0.003, rgb(accent, 1.38))
    cap(0.8, z + 0.006, (7, 12, 39))
    for i in [-0.31, 0.31]:
        surface(
            [
                a(i + j, k, z + 0.01)
                for j, k in [
                    (-0.112, -0.35),
                    (0.112, -0.35),
                    (0.112, 0.35),
                    (-0.112, 0.35),
                ]
            ],
            rgb(accent, 2.1),
        )


for x, y, tint, w in [
    (-0.666, -0.173, ice, 0.267),
    (0.58, 0.19, ice, 0.274),
    (0.475, -0.573, rose, 0.277),
    (-0.245, -0.62, gold, 0.262),
    (-0.653, 0.447, mint, 0.258),
    (0.512, 0.625, lilac, 0.272),
    (-0.118, 0.787, mint, 0.23),
]:
    tower(x, y, tint, w)
    block_count += 1
    front_count += 1
print("Raised blocks", block_count, "Front hemisphere", front_count, flush=True)


# Inlaid light rail threading through the continents.
def line(which, t, k, off=0):
    a = cos(t)
    h = sin(t)
    d = (
        -0.19 * a - 0.21 * cos(a * 3.65 - h * 1.6) - 0.18
        if which == 0
        else 0.19 * a + 0.15 * sin(a * 4.92 + h * 2.7) - 0.4
        if which == 1
        else -0.21 * a - 0.14 * cos(a * 5.2 + h) + 0.44
    )
    for _ in range(4):
        R = sqrt(max(0.002, 1 - d * d))
        x, z = a * R, h * R
        d = (
            -0.19 * x - 0.21 * cos(x * 3.65 - z * 1.6) - 0.18
            if which == 0
            else 0.19 * x + 0.15 * sin(x * 4.92 + z * 2.7) - 0.4
            if which == 1
            else -0.21 * x - 0.14 * cos(x * 5.2 + z) + 0.44
        )
    return rgb(norm(x, d + off, z) if which == 0 else norm(d + off, x, z), k + 0.11)


for idx, glint in enumerate([gold, mint, rose]):
    for t0 in range(-20, 335):
        t = t0 * 0.01
        for radius, width, offset, col in [
            (4.68, 0.017, 0, (7, 12, 39)),
            (4.69, 0.004, 0.009, rgb(glint, 2.1)),
            (4.69, 0.002, -0.009, rgb(ice, 2.2)),
            (
                4.7,
                0.0025,
                0,
                rgb((255, 235, 194), 1.6) if r() < 0.32 else (56, 75, 124),
            ),
        ]:
            surface(
                [
                    line(idx, v, radius, d + offset)
                    for v, d in [
                        (t, -width),
                        (t, width),
                        (t + 0.01, width),
                        (t + 0.01, -width),
                    ]
                ],
                col,
            )
bake()

with tempfile.TemporaryDirectory() as folder:
    scene.render.filepath = str(Path(folder) / "planet.exr")
    bpy.ops.render.render(write_still=True)
    layer = bpy.data.images.load(scene.render.filepath)
    out = np.empty(size * size * 4, dtype=np.float32)
    layer.pixels.foreach_get(out)
    frame = out.reshape(size, size, 4)[::-1]
linear = frame[:, :, :3].copy()
alpha = frame[:, :, 3:]
# The nearest violet district is in shadow beneath a floating station.
yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) * 12 / size - 6
d2 = (xx / 2.1) ** 2 + ((yy + 0.96) / 1.92) ** 2
shade = np.exp(-0.69 * d2**1.61)[..., None]
linear = (
    linear * (1 - 0.89 * shade)
    + np.array([0.002, 0.003, 0.014], dtype=np.float32) * shade
)
peaks = np.maximum(linear - 0.55, 0)
for k, v in [(1.5, 0.34), (4, 0.28), (12, 0.15), (32, 0.16)]:
    linear += ndimage.gaussian_filter(peaks, (k * size / 1440, k * size / 1440, 0)) * v
rho = np.hypot(xx, yy)
haze = (
    np.exp(-(((rho - 4.72) / 0.52) ** 2)) * 0.21
    + np.exp(-(((rho - 4.76) / 0.15) ** 2)) * 0.33
)
rim = np.maximum(0, (xx - yy) / 7)[..., None]
air = np.array([0.04, 0.47, 1.3]) * (1 - rim) + np.array([0.97, 0.23, 0.95]) * rim
# A single star lights the upper left rim. The equator slips into indigo.
shadow = np.clip((xx + yy + 3.1) / 9.6, 0, 1)
linear = linear * (1 - 0.63 * shadow[:, :, None]) + np.minimum(0.1, peaks) * 0.42
linear += air * haze[..., None] * (1 - alpha * 0.68)
ray = np.exp(-(((xx + 3.03) / 1.82) ** 2 + ((yy + 3.61) / 1.37) ** 2))
linear += (
    ray[..., None]
    * np.array([0.093, 0.16, 0.29])
    * (0.29 + np.exp(-(((rho - 4.89) / 0.42) ** 2)))[..., None]
)
f = np.clip(linear, 0, 1) ** (1 / 2.2)
a = np.maximum(alpha, f.max(axis=2, keepdims=True))
rgba = np.concatenate([f / np.maximum(a, 0.001), a], axis=2)
# Feather atmospheric scatter before reaching the edges of the texture.
edge = np.clip((5.98 - rho) / 0.65, 0, 1)
rgba[:, :, 3] *= edge * edge * (3 - 2 * edge)
Image.fromarray(np.uint8(np.clip(rgba * 255 + 0.5, 0, 255))).save(
    target, quality=90, method=4
)
