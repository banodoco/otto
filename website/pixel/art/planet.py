"""Bake the twelve depth planes of the voxel planet and its six districts.
Requires Blender 4.3 with NumPy, Pillow and SciPy.
blender -b -t 1 -P art/planet.py
Pass -- 720 /path/to/preview.webp for a smaller render.
Pass -- close for the higher-detail view of the amber district.
"""

import json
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
detail = bool(options and options[0] == "close")
size = 1664 if detail else int(options[0]) if options else 944
target = (
    Path(options[1])
    if len(options) > 1
    else Path(__file__).resolve().parents[1] / "public/art/planet.webp"
)
if detail:
    target = target.with_name("district.webp")
rng = random.Random(813)
r, u, choose = rng.random, rng.uniform, rng.choice
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 2 if size < 820 else 4
scene.cycles.max_bounces = 0
scene.cycles.use_denoising = False
scene.render.resolution_x = size * 4
scene.render.resolution_y = size * 3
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
cam.data.ortho_scale = 48
if detail:
    # The approach has a fixed viewing angle until the road is in view.
    # This inset covers the part of the sphere that fills the viewport.
    cam.data.ortho_scale = 6.4
    cam.location.x = -2.37
    cam.location.z = 80
    cam.location.y = 0.39
    scene.render.resolution_x = size
    scene.render.resolution_y = size * 3 // 4
    scene.render.threads = 2
    scene.cycles.samples = 8
    yaw, pitch, bank = 0.129, -0.075, 0.043
    A, B, C, D, E, F = cos(yaw), sin(yaw), cos(pitch), sin(pitch), cos(bank), sin(bank)
    matrix = [
        E * A + F * D * B,
        F * A - E * D * B,
        -F * C,
        E * C,
        E * B - F * D * A,
        F * B + E * D * A,
    ]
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
# Keep each building intact so its roof and windows always move together.
depth_layer = 0


def layer(z):
    return min(11, max(0, round((z + 0.75) / 0.55)))


def surface(points, color):
    k = len(verts)
    offset_x = 12 * (depth_layer % 4 - 1.5)
    offset_y = 12 * (1 - depth_layer // 4)
    for x, y, z in points:
        if detail:
            u, v, w, q, j, l = matrix
            h = depth_layer * 0.55 - 0.75
            # Keep each building on the same height layer as the atlas.
            # Flip vertical coordinates for the browser's canvas projection.
            verts.append(
                (u * x - w * y + j * h, -v * x + q * y - l * h, z + depth_layer * 5)
            )
        else:
            verts.append((x + offset_x, y + offset_y, z))
    # More relief on the night side. Leave hot windows and roof lights legible.
    shadow = min(1, max(0, (x - 0.78 * y + 1.6) / 6.7))
    strength = max(0, 1.0 - (max(color) - 156) / 121)
    color = rgb(color, 1 - 0.48 * shadow * min(1.0, strength))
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
    (-0.62, -0.52, 0.40, ice),
    (-0.73, 0.09, 0.43, (255, 219, 72)),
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
            depth_layer = layer(z * 4.52)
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
            depth_layer = layer(z * (base + 0.67 * ht))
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
                surface(tile(0.08, 0, 0.674, 0.051, top + 0.032), rgb(accent, 1.31))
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


# On six summits the footprint of a whole complex resolves into one
# of the original characters. Work in a local tangent frame, with the
# illuminated windows of each face looking out into space.
model = Path(__file__).resolve().parents[1] / "src/pieces.json"
pieces = json.loads(model.read_text())


def district(piece, x, y, accent):
    global depth_layer, block_count, front_count
    h = sqrt(1 - x * x - y * y)
    normal = norm(x, y, h)
    U = norm(h, 0, -x)
    V = norm(-x * y, x * x + h * h, -h * y)
    z = 5.28
    depth_layer = layer(z * h)
    a = 0.43
    width = max(i for i, j in piece["cells"]) + 1

    def vertex(i, j, k):
        return tuple(v * k + a * (di * i + dj * j) for v, di, dj in zip(normal, U, V))

    def rect(cx, cy, w, d, r, tint):
        surface(
            [
                vertex(cx + i * w, cy + j * d, r)
                for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
            ],
            tint,
        )

    def row(cx, cy, w, lo, hi, tint):
        for i, j, l, m in [
            (-1, -1, 1, -1),
            (1, -1, 1, 1),
            (1, 1, -1, 1),
            (-1, 1, -1, -1),
        ]:
            surface(
                [
                    vertex(cx + u * w, cy + v * w, t)
                    for u, v, t in [(i, j, lo), (i, j, hi), (l, m, hi), (l, m, lo)]
                ],
                rgb(tint, 0.8 if i > 0 else 1),
            )

    for ix, iy in piece["cells"]:
        u = ix - (width - 1) * 0.5
        v = 0.5 - iy
        row(u, v, 0.49, 4.52, z, rgb(accent, 0.3))
        for j in range(6):
            row(u, v, 0.492, 4.575 + j * 0.102, 4.597 + j * 0.102, rgb(accent, 0.98))
        row(u, v, 0.493, z - 0.107, z - 0.091, rgb(accent, 1.46))
        rect(u, v, 0.5, 0.5, z, (6, 17, 48))
        rect(u, v, 0.466, 0.466, z + 0.006, rgb(accent, 1.33))
        rect(u, v, 0.381, 0.381, z + 0.011, rgb(accent, 0.47))
        rect(u, v, 0.351, 0.351, z + 0.016, rgb(accent, 0.719))
        rect(u - 0.04, v + 0.26, 0.25, 0.022, z + 0.023, rgb(accent, 1.5))
        block_count += 1
        front_count += 1
    fx, fy = piece["eye"][0] - width * 0.5, 1 - piece["eye"][1]
    rect(fx, fy, 0.615, 0.431, z + 0.026, rgb(accent, 1.72))
    rect(fx, fy, 0.567, 0.369, z + 0.031, (4, 9, 36))
    for i in [-0.226, 0.226]:
        rect(fx + i, fy, 0.088, 0.211, z + 0.037, rgb(accent, 1.91))


# Same order as the six figures. Their capitals are the endpoints of
# the courier routes in src/planet.js.
for i, (x, y, tint) in enumerate(
    [
        (-0.418, 0.655, mint),
        (-0.731, 0.203, (255, 215, 70)),
        (0.518, 0.595, lilac),
        (-0.608, -0.436, ice),
        (0.615, -0.462, rose),
        (-0.099, -0.74, (255, 147, 55)),
    ]
):
    district(pieces[i], x, y, tint)
bake()
print("Raised blocks", block_count, "Front hemisphere", front_count, flush=True)

with tempfile.TemporaryDirectory() as folder:
    scene.render.filepath = str(Path(folder) / "planet.exr")
    bpy.ops.render.render(write_still=True)
    layer = bpy.data.images.load(scene.render.filepath)
    nx, ny = scene.render.resolution_x, scene.render.resolution_y
    out = np.empty(nx * ny * 4, dtype=np.float32)
    layer.pixels.foreach_get(out)
    frame = out.reshape(ny, nx, 4)[::-1]


def process(tile):
    linear = tile[:, :, :3].copy()
    alpha = tile[:, :, 3:]
    peaks = np.maximum(linear - 0.50, 0)
    for k, v in [(1.4, 0.42), (3.8, 0.28), (12, 0.23), (27, 0.12)]:
        linear += (
            ndimage.gaussian_filter(peaks, (k * size / 1440, k * size / 1440, 0)) * v
        )
    f = np.clip(linear, 0, 1) ** (1 / 2.2)
    a = np.maximum(alpha, f.max(axis=2, keepdims=True))
    # Quantize the faint edge of the bloom, where alpha entropy otherwise
    # dominates the per-layer payload.
    rgb = f / np.maximum(a, 0.001)
    a = np.where(a < 0.032, 0, np.round(a * 31) / 31)
    if detail:
        grid_y, grid_x = np.ogrid[-1 : 1 : complex(0, ny), -1 : 1 : complex(0, nx)]
        edge = np.clip((1 - np.maximum(np.abs(grid_x), np.abs(grid_y))) * 6, 0, 1)
        a *= (edge * edge * (3 - 2 * edge))[:, :, None]
    rgba = np.concatenate([rgb, a], axis=2)
    return Image.fromarray(np.uint8(np.clip(rgba * 255 + 0.5, 0, 255)))


if detail:
    patch = process(frame)
    patch.save(target, quality=87, method=5)
    patch.resize((960, 720), Image.Resampling.LANCZOS).save(
        target.with_name("district-small.webp"), quality=85, method=5
    )
else:
    atlas = Image.new("RGBA", (size * 4, size * 3))
    for i in range(12):
        x, y = i % 4 * size, i // 4 * size
        atlas.paste(process(frame[y : y + size, x : x + size]), (x, y))
    atlas.save(target, quality=86, method=5)
    phone = size * 9 // 16
    atlas.resize((4 * phone, 3 * phone), Image.Resampling.LANCZOS).save(
        target.with_name(target.stem + "-small.webp"), quality=79, method=5
    )
