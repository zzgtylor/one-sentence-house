"""Blender -b -t 4 --python-exit-code 1 -P render.py -- RUN_DIR [--check-only]"""

import argparse
import json
import os
import random
import sys
from math import atan2, cos, pi, radians, sin, sqrt
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_checks import PRIMARY, SECONDARY, THIRD, validate_scene

parser = argparse.ArgumentParser()
parser.add_argument("directory", type=Path)
parser.add_argument("--check-only", action="store_true")
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
out = args.directory.resolve()
plan = json.loads((out / "after.json").read_text(encoding="utf-8"))
D = next(w["a"][0] for w in plan["walls"] if w["id"] == "divider")
H, T = plan["wallHeight"], plan["thickness"]
W = plan["width"]
rooms = {r["id"]: r["rect"] for r in plan["rooms"]}
bath_west = rooms["bath"][0]
compact = plan.get("bedrooms", 2) == 1
entry = next(op for w in plan["walls"] for op in w["openings"] if op["id"] == "entry")
random.seed(47)
rnd = random.uniform
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = int(os.environ.get("HOUSE_SAMPLES", "4"))
scene.cycles.max_bounces = 3
scene.cycles.use_light_tree = False
scene.render.use_persistent_data = True
scene.cycles.diffuse_bounces = 2
scene.cycles.glossy_bounces = 2
scene.cycles.use_denoising = True
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.05
scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
scene.render.resolution_percentage = int(os.environ.get("HOUSE_SIZE", "100"))
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.image_settings.compression = 20
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.world = bpy.data.worlds.new("Diffuse sky")
if bpy.app.version < (5, 0):
    scene.world.use_nodes = True
bg = scene.world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.89, 0.94, 1, 1)
bg.inputs[1].default_value = 0.65


def layer(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


def pigment(s):
    return tuple((int(s[j : j + 2], 16) / 255.0) ** 2.2 for j in [0, 2, 4]) + (1,)


def mat(name, hex, rough=0.57, metal=0, grain=None):
    m = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0):
        m.use_nodes = True
    n = m.node_tree.nodes
    link = m.node_tree.links.new
    p = n["Principled BSDF"]
    c = pigment(hex)
    m.diffuse_color = c
    p.inputs["Base Color"].default_value = c
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    if grain:
        co = n.new("ShaderNodeTexCoord")
        v = n.new("ShaderNodeVectorMath")
        v.operation = "MULTIPLY"
        v.inputs[1].default_value = grain
        link(co.outputs["Object"], v.inputs[0])
        noise = n.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1
        noise.inputs["Detail"].default_value = 4
        noise.inputs["Roughness"].default_value = 0.68
        link(v.outputs[0], noise.inputs[0])
        ramp = n.new("ShaderNodeValToRGB")
        for i, amt in enumerate([0.65, 1.27]):
            e = ramp.color_ramp.elements[i]
            e.position = [0.23, 0.77][i]
            e.color = tuple(a * amt for a in c[:3]) + (1,)
        link(noise.outputs[0], ramp.inputs[0])
        link(ramp.outputs[0], p.inputs["Base Color"])
        bump = n.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.25
        bump.inputs["Distance"].default_value = 0.002
        link(noise.outputs[0], bump.inputs["Height"])
        link(bump.outputs[0], p.inputs["Normal"])
    return m


wall = mat("Warm plaster", "f1ece1")
chalk = mat("Porcelain", "fffbf3", 0.27)
cream = mat("Cotton", "f5ead5", grain=(110, 110, 110))
sand = mat("Basket weave", "d6b890", grain=(95, 95, 95))
linen = mat("Boucle", "e5d7be", grain=(130, 130, 130))
sage = mat("Lichen linen", "829680", grain=(55, 55, 55))
forest = mat("Eucalyptus velvet", "3f6255", grain=(80, 80, 80))
clay = mat("Oxide", "bd6545", grain=(55, 55, 55))
bronze = mat("Burnished brass", "c99551", 0.29, 0.67)
black = mat("Blackened steel", "2c3533", 0.33, 0.43)
dark = mat("Warm graphite", "403632")
walnut = mat("American walnut", "8b5c3b", 0.42, 0, (3, 72, 53))
oak = mat("Natural oak", "c19160", 0.48, 0, (3, 63, 40))
stone = mat("Travertine", "ded2b9", 0.29, 0, (6, 12, 14))
green = mat("Glazed celadon", "709389", 0.28)
leaves = [mat("Leaf", h) for h in ["405e32", "73944b", "344c27", "58773a", "30563b"]]
water = mat("Clear glass", "afdbdd", 0.1)
nt = water.node_tree
mix = nt.nodes.new("ShaderNodeMixShader")
mix.inputs[0].default_value = 0.13
nt.links.new(nt.nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[1])
nt.links.new(nt.nodes["Principled BSDF"].outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs[0])
screen = mat("Smoked glass", "162126", 0.18, 0.24)
ground = mat("Ivory cyclorama", "d7d2c8")


def obj(name, mesh, pos, m=None, group=None):
    o = bpy.data.objects.new(name, mesh)
    (group or room).objects.link(o)
    o.location = pos
    if m:
        mesh.materials.append(m)
    return o


def mesh(name, verts, faces, pos, m, b=0, z=0, group=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    o = obj(name, data, pos, m, group)
    o.rotation_euler.z = z
    if b > 0:
        bevel = o.modifiers.new("Soft arris", "BEVEL")
        bevel.width = b
        bevel.segments = 5 if b > 0.025 else 2
        bevel.harden_normals = True
        o.modifiers.new("Smooth edges", "WEIGHTED_NORMAL")
    return o


def box(n, x, y, z, w, d, h, m, b=0.008, a=0, group=None):
    verts = [
        (i * w / 2, j * d / 2, k * h / 2)
        for k in [-1, 1]
        for i, j in [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    ]
    return mesh(
        n,
        verts,
        [
            (3, 2, 1, 0),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (1, 2, 6, 5),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
        ],
        (x, y, z),
        m,
        min(b, w * 0.495, h * 0.495, d * 0.495),
        a,
        group,
    )


def lathe(n, x, y, z, profile, m, N=32, sy=1):
    verts = [
        (r * cos(2 * pi * i / N), sy * r * sin(2 * pi * i / N), h)
        for r, h in profile
        for i in range(N)
    ]
    faces = [
        (j * N + i, j * N + (i + 1) % N, (j + 1) * N + (i + 1) % N, (j + 1) * N + i)
        for j in range(len(profile) - 1)
        for i in range(N)
    ]
    o = mesh(n, verts, faces, (x, y, z), m)
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def cyl(n, x, y, z, r, h, m, top=None, sy=1):
    top = top or r
    b = min(0.006, h * 0.28, r * 0.15)
    return lathe(
        n,
        x,
        y,
        z,
        [
            (0, -h / 2),
            (r - b, -h / 2),
            (r, -h / 2 + b),
            (top, h / 2 - b),
            (top - b, h / 2),
            (0, h / 2),
        ],
        m,
        40,
        sy,
    )


def ball(n, x, y, z, w, d, h, m, a=0):
    o = lathe(
        n,
        x,
        y,
        z,
        [(w * 0.5 * sin(i * pi / 14), -h * 0.5 * cos(i * pi / 14)) for i in range(15)],
        m,
        20,
        d / w,
    )
    o.rotation_euler.z = a
    return o


def rod(p, q, r, m, name="Detail"):
    v = Vector(q) - Vector(p)
    o = cyl(name, *((Vector(p) + Vector(q)) / 2), r, v.length, m)
    o.rotation_euler = v.to_track_quat("Z", "Y").to_euler()
    return o


def plant(x, y, z, s=1, m=clay):
    cyl("Ceramic pot", x, y, z + 0.155 * s, 0.135 * s, 0.31 * s, m, 0.186 * s)
    cyl("Soil", x, y, z + 0.309 * s, 0.165 * s, 0.012 * s, dark)
    for i in range(19):
        a = i * 2.4
        r = s * rnd(0.12, 0.4)
        h = s * rnd(0.47, 1.1)
        end = (x + r * cos(a), y + r * sin(a), z + h)
        rod((x, y, z + 0.27 * s), end, 0.004 * s, leaves[i % 5])
        leaf = ball("Ficus", *end, 0.32 * s, 0.139 * s, 0.035 * s, leaves[i % 5], a)
        leaf.rotation_euler.y = rnd(-0.88, 0.35)


def books(x, y, z, s=1):
    for i, m in enumerate([clay, cream, forest]):
        box(
            "Book",
            x,
            y,
            z + s * (0.017 + 0.034 * i),
            0.31 * s,
            0.212 * s,
            0.034 * s,
            m,
            0.003,
            i * 0.17,
        )
        box(
            "Pages",
            x,
            y,
            z + s * (0.017 + 0.034 * i),
            0.305 * s,
            0.214 * s,
            0.023 * s,
            cream,
            0.001,
            i * 0.17,
        )


room = layer("01  /  Foundation and finishes")
box("Studio", W / 2, 4, -0.47, 200, 200, 0.1, ground, 0)
box("Shadow gap", W / 2, 4, -0.344, W - 0.14, 7.84, 0.15, dark, 0.03)
box("Plinth", W / 2, 4, -0.172, W + 0.2, 8.2, 0.242, wall, 0.022)
box("Subfloor", W / 2, 4, -0.036, W + 0.13, 8.13, 0.045, wall, 0)
planks = [
    mat("White oak", h, 0.55, 0, (2, 86, 43))
    for h in ["d2a777", "d4ab80", "d9b087", "cea578", "d8ac79"]
]
for j in range(40):
    x = 0
    while x < W - 0.002:
        stop = min(W, x + (rnd(0.4, 2) if x == 0 else rnd(1.5, 2.3)))
        box(
            "Floorboard",
            (x + stop) / 2,
            0.1 + j * 0.2,
            -0.008,
            stop - x - 0.0015,
            0.1985,
            0.016,
            random.choice(planks),
            0.0007,
        )
        x = stop
for i in range(4):
    for j in range(8):
        dx = (D - bath_west) / 4
        box(
            "Stone tile",
            bath_west + dx * (i + 0.5),
            4.25 + j * 0.5,
            0.006,
            dx - 0.004,
            0.496,
            0.012,
            stone,
            0.002,
        )

room = layer("02  /  Cutaway")
upper = layer("03  /  Restore full walls")
upper.hide_render = True
upper.hide_viewport = True


def build_wall(w):
    name = w["id"]
    x, y = w["a"]
    vx, vy = w["b"][0] - x, w["b"][1] - y
    a = atan2(vy, vx)
    length = sqrt(vx * vx + vy * vy)
    cut = {
        "south": 0.79,
        "hall": 0.94,
        "east": 1.44,
        "west": 2.18,
        "main-bath": 1.82,
        "third-main": 1.82,
        "divider": 1.75,
    }.get(name, H)

    def strip(n, u, v, lo, hi, m, depth=T, offset=0, b=0.004):
        if hi <= lo or v <= u:
            return
        t = (u + v) * 0.5
        for low, high, g in [(lo, min(cut, hi), room), (max(cut, lo), hi, upper)]:
            if high > low + 0.00001:
                box(
                    n if g == room else n + " full",
                    x + t * cos(a) - offset * sin(a),
                    y + t * sin(a) + offset * cos(a),
                    (low + high) / 2,
                    v - u,
                    depth,
                    high - low,
                    m,
                    b,
                    a,
                    g,
                )

    prev = -T / 2 if name in ["south", "north"] else T / 2
    for op in sorted(w["openings"], key=lambda e: e["at"]):
        u, v = op["at"] - op["width"] / 2, op["at"] + op["width"] / 2
        id = op["id"]
        lo = op["sill"]
        hi = lo + op["height"]
        strip(name, prev, u, 0, H, wall)
        strip(name, u, v, 0, lo, wall)
        strip(name, u, v, hi, H, wall)
        if lo:
            # Cabinet backs sit directly against the kitchen wall.
            sill_depth = T if id == "kitchen" else 0.205
            strip(id + " sill", u, v, lo, lo + 0.04, oak, sill_depth)
            strip(id + " rail", u, v, lo + 0.04, lo + 0.07, black, 0.082)
            strip(id + " top", u, v, hi - 0.045, hi, black, 0.082)
            strip(id + " pane", u, v, lo + 0.07, hi - 0.045, water, 0.011)
            count = max(2, round(op["width"] / 0.87))
            for i in range(count + 1):
                t = u + 0.023 + (v - u - 0.046) * i / count
                strip(
                    id + " frame",
                    t - 0.02,
                    t + 0.02,
                    lo + 0.07,
                    hi - 0.045,
                    black,
                    0.081,
                )
        else:
            for t in [u, v]:
                strip(id + " jamb", t - 0.032, t + 0.032, 0, hi, walnut, 0.177)
            strip(id + " lintel", u, v, hi - 0.065, hi, walnut, 0.177)
            strip(id + " threshold", u, v, 0, 0.017, bronze, 0.175)
        prev = v
    strip(
        name,
        prev,
        length + (T / 2 if name in ["south", "north"] else -T / 2),
        0,
        H,
        wall,
    )


for wall_spec in plan["walls"]:
    build_wall(wall_spec)


def rug(x, y, w, d, m):
    box("Woven rug", x, y, 0.019, w, d, 0.034, m, 0.016)
    for i in [-1, 1]:
        for j in [0.06, 0.095]:
            box(
                "Weft",
                x,
                y + i * (d * 0.5 - j),
                0.037,
                w - 0.08,
                0.014,
                0.003,
                sand,
                0.001,
            )
        for j in range(round(d / 0.03)):
            box(
                "Fringe",
                x + i * (w * 0.5 + 0.023),
                y - d / 2 + 0.02 + j * 0.03,
                0.015,
                0.052,
                0.009,
                0.009,
                m,
                0,
            )


def lamp(x, y, z):
    cyl("Lamp foot", x, y, z + 0.018, 0.097, 0.036, bronze)
    cyl("Lamp", x, y, z + 0.12, 0.018, 0.22, bronze)
    ball("Opal", x, y, z + 0.268, 0.224, 0.224, 0.225, chalk)


def bed(x, y, w, a, quilt, accent):
    def item(n, u, v, z, width, depth, h, m, b=0.02, rot=0):
        return box(
            n,
            x + u * cos(a) - v * sin(a),
            y + u * sin(a) + v * cos(a),
            z,
            width,
            depth,
            h,
            m,
            b,
            a + rot,
        )

    item("Recessed base", 0, 0, 0.126, w - 0.19, 1.84, 0.25, dark)
    item("Walnut frame", 0, 0, 0.247, w + 0.12, 2.11, 0.19, walnut, 0.044)
    item("Headboard", 0, 1.017, 0.525, w + 0.17, 0.134, 1.05, walnut, 0.043)
    item("Upholstery", 0, 0.939, 0.63, w + 0.07, 0.076, 0.72, sand, 0.036)
    item("Mattress", 0, -0.012, 0.41, w, 2, 0.29, cream, 0.12)
    item("Duvet", 0, -0.334, 0.56, w + 0.075, 1.45, 0.232, quilt, 0.113)
    item("Turn down", 0, 0.257, 0.677, w + 0.079, 0.304, 0.103, cream, 0.05)
    item("Throw", 0, -0.726, 0.696, w + 0.097, 0.442, 0.06, accent, 0.026)
    for i in range(9):
        item(
            "Fold", 0, -0.885 + 0.036 * i, 0.729, w + 0.07, 0.018, 0.012, accent, 0.006
        )
    for i in [-1, 1]:
        item(
            "Pillow",
            i * w * 0.243,
            0.638,
            0.651,
            w * 0.46,
            0.476,
            0.203,
            cream,
            0.098,
            i * 0.041,
        )
        item(
            "Cushion",
            i * w * 0.184,
            0.45,
            0.776,
            w * 0.34,
            0.323,
            0.171,
            quilt,
            0.084,
            -i * 0.09,
        )


def sleeping_room(name):
    # A full-size 2 m mattress fits even in the 2.875 m west bedroom.
    # Use narrower side tables there, and keep the foot of the bed clear.
    left, _, right, _ = rooms[name]
    width = right - left
    spacious = width >= 4.4
    center = (left + right) / 2 - (0.25 if spacious else 0)
    rug(center, 6.03, min(2.91, width - 0.32), 2.57, linen)
    if name == "main":
        bed(center, 6.77, 1.8, 0, cream, forest)
    else:
        bed(center, 6.77, 1.5, 0, sand, clay)
    table_width, offset = (0.51, 1.315) if width >= 3.5 else (0.28, 1.15)
    for side in (-1, 1):
        x = center + side * offset
        box("Bedside table", x, 7.46, 0.264, table_width, 0.45, 0.48, walnut, 0.029)
        box("Drawer", x, 7.225, 0.371, table_width - 0.036, 0.02, 0.205, oak)
        lamp(x, 7.4, 0.508)
    plant(left + 0.49, 4.68, 0, 1.16)
    if spacious:
        for i in range(4):
            box(
                "Wardrobe", right - 0.37, 5.43 + i * 0.61, 1.04, 0.566, 0.603, 2.08, oak
            )
            box(
                "Pull",
                right - 0.675,
                5.43 + i * 0.61,
                0.957,
                0.033,
                0.023,
                0.37,
                bronze,
            )
        box("Bench", center, 5.214, 0.241, 1.43, 0.44, 0.344, walnut, 0.054)
        box("Bench cushion", center, 5.214, 0.432, 1.46, 0.461, 0.133, sand, 0.066)
        books(center - 0.39, 5.23, 0.5, 0.8)


if not compact:
    room = layer(PRIMARY)
    sleeping_room("main")
if "third" in rooms:
    room = layer(THIRD)
    sleeping_room("third")

# The east bedroom always has a writing desk under the east-facing window.
room = layer(PRIMARY if compact else SECONDARY)
rug(D + 1.42, 6.64, 2.32, 2.02, sand)
bed(D + 1.19, 6.78, 1.5 if compact else 1.32, pi / 2, sage, clay)
cyl("Nightstand", D + 0.48, 5.67, 0.263, 0.229, 0.525, walnut)
lamp(D + 0.48, 5.67, 0.527)
plant(W - 0.500, 7.42, 0, 1.03, cream)
box("Writing desk", W - 0.430, 5.51, 0.732, 0.638, 1.88, 0.068, oak, 0.018)
for y in [4.63, 6.39]:
    box("Trestle", W - 0.430, y, 0.35, 0.54, 0.07, 0.7, walnut)
box("Laptop", W - 0.490, 5.5, 0.786, 0.25, 0.386, 0.028, dark)
box("Display", W - 0.357, 5.5, 0.922, 0.022, 0.382, 0.27, black, 0.008)
box("Panel", W - 0.371, 5.5, 0.922, 0.007, 0.355, 0.239, green)
for j in range(5):
    box("Keycaps", W - 0.500 + j * 0.023, 5.5, 0.802, 0.013, 0.318, 0.003, black, 0)
books(W - 0.500, 6.11, 0.766, 0.92)
plant(W - 0.320, 4.835, 0.766, 0.39)
lamp(W - 0.296, 6.308, 0.766)
box("Desk pad", W - 0.547, 5.082, 0.77, 0.23, 0.191, 0.007, cream, 0.002, 0.06)
rod((W - 0.642, 5.02, 0.785), (W - 0.490, 5.06, 0.785), 0.007, black)


def chair(x, y, a, m):
    def p(u, v, z):
        return (x + u * cos(a) - v * sin(a), y + u * sin(a) + v * cos(a), z)

    for i in [-1, 1]:
        for j in [-1, 1]:
            rod(
                p(i * 0.215, j * 0.207, 0.022),
                p(i * 0.165, j * 0.162, 0.43),
                0.022,
                walnut,
                "Chair support",
            )
        rod(
            p(i * 0.17, 0.162, 0.426),
            p(i * 0.214, 0.225, 0.819),
            0.022,
            walnut,
            "Chair support",
        )
    box("Seat", x, y, 0.43, 0.478, 0.459, 0.096, m, 0.047, a)
    box("Chair back", *p(0, 0.237, 0.761), 0.494, 0.067, 0.167, walnut, 0.033, a)


chair(W - 0.986, 5.48, pi / 2, forest)

room = layer("06  /  Bathroom")
for i in range(9):
    box(
        "Slatted shower floor",
        (bath_west + D) / 2,
        6.655 + i * 0.14,
        0.048,
        D - bath_west - 0.22,
        0.129,
        0.055,
        walnut,
    )
box("Shower screen", bath_west + 0.410, 6.578, 1.017, 0.66, 0.019, 2, water)
for x in [bath_west + 0.085, bath_west + 0.741]:
    box("Shower jamb", x, 6.578, 1.02, 0.026, 0.026, 2.01, bronze)
box("Shower rail", bath_west + 0.410, 6.578, 2.015, 0.68, 0.035, 0.028, bronze)
rod(
    (bath_west + 0.142, 7.225, 0.966),
    (bath_west + 0.142, 7.225, 2.203),
    0.016,
    bronze,
    "Shower pipe",
)
rod(
    (bath_west + 0.142, 7.225, 2.203),
    (bath_west + 0.576, 7.225, 2.203),
    0.016,
    bronze,
    "Shower pipe",
)
cyl("Rain shower", bath_west + 0.576, 7.225, 2.171, 0.143, 0.037, bronze)
vanity_y = 5.739
box("Vanity", bath_west + 0.326, vanity_y, 0.53, 0.489, 1.359, 0.55, walnut)
box("Marble", bath_west + 0.330, vanity_y, 0.852, 0.51, 1.392, 0.098, stone)
lathe(
    "Vessel",
    bath_west + 0.360,
    vanity_y + 0.081,
    0.897,
    [
        (0, 0),
        (0.125, 0.005),
        (0.195, 0.117),
        (0.195, 0.151),
        (0.178, 0.151),
        (0.16, 0.113),
        (0.076, 0.041),
        (0, 0.041),
    ],
    chalk,
    48,
    1.29,
)
cyl("Tap", bath_west + 0.330, vanity_y + 0.440, 1.014, 0.019, 0.253, bronze)
rod(
    (bath_west + 0.330, vanity_y + 0.441, 1.134),
    (bath_west + 0.330, vanity_y + 0.281, 1.134),
    0.017,
    bronze,
    "Spout",
)
plant(bath_west + 0.307, vanity_y - 0.477, 0.902, 0.364, green)
ball("WC", D - 0.41, 5.877, 0.236, 0.555, 0.382, 0.401, chalk)
cyl("Lid", D - 0.4, 5.877, 0.459, 0.268, 0.072, chalk, sy=0.76)
box("Cistern", D - 0.16, 5.877, 0.451, 0.162, 0.417, 0.815, chalk, 0.039)
cyl("Flush", D - 0.167, 5.877, 0.869, 0.031, 0.011, black)
box("Bath mat", (D + bath_west) / 2, 6.048, 0.027, 0.503, 0.83, 0.028, cream)

room = layer("07  /  Lounge")
# Keep the sofa on the west side of the entrance and a clear route to
# the north-side doors. Only the wider plans have room for the TV unit.
west_width = rooms.get("third", rooms["main"])[2]
lounge_shift = min(max(0, (W - 10) / 5), max(0, west_width - 4.4))
sofa_x = (entry["at"] - entry["width"] / 2) / 2 if compact else 2.128
seats, pitch = (2, 0.756) if compact else (3, 0.887)
rug(sofa_x, 2.13, 1.87 if compact else 3.45, 2.53, linen)
for i in range(seats):
    x = sofa_x + (i - (seats - 1) / 2) * pitch
    box("Sofa base", x, 0.88, 0.22, pitch + 0.013, 0.941, 0.302, sand, 0.086)
    box("Sofa seat", x, 0.97, 0.424, pitch + 0.012, 0.846, 0.237, cream, 0.111)
    back = box("Sofa back", x, 0.54, 0.689, pitch + 0.003, 0.319, 0.692, linen, 0.143)
    back.rotation_euler.x = 0.14
for i in [-1, 1]:
    box(
        "Arm",
        sofa_x + i * (0.834 if compact else 1.405),
        0.879,
        0.457,
        0.242,
        0.945,
        0.619,
        linen,
        0.111,
    )
    cushion = box(
        "Scatter cushion",
        sofa_x + i * (0.50 if compact else 1.08),
        0.812,
        0.754,
        0.485,
        0.212,
        0.457,
        clay if i < 0 else forest,
        0.101,
        -i * 0.24,
    )
    cushion.rotation_euler.x = 0.234
    cushion.rotation_euler.y = 0.22 * i
if compact:
    cyl("Pedestal", sofa_x, 2.13, 0.184, 0.21, 0.368, walnut, 0.16)
    cyl("Coffee table", sofa_x, 2.13, 0.368, 0.42, 0.067, walnut)
    books(sofa_x - 0.12, 2.03, 0.403, 0.76)
    plant(sofa_x + 0.14, 2.24, 0.404, 0.37, green)
else:
    for x, y, r, z, m in [
        (2.08, 2.134, 0.542, 0.368, walnut),
        (2.768, 2.39, 0.295, 0.458, stone),
    ]:
        cyl("Pedestal", x, y, z * 0.5, r * 0.61, z, walnut, r * 0.494)
        cyl("Coffee table", x, y, z, r, 0.067, m)
    books(1.936, 2.03, 0.403, 0.83)
    plant(2.242, 2.276, 0.404, 0.398, green)
    cyl("Cup", 2.786, 2.425, 0.55, 0.072, 0.12, clay)
    cyl("Tea", 2.786, 2.425, 0.61, 0.061, 0.004, dark)
    if west_width >= 4.4:
        box("Media console", 1.644, 3.674, 0.262, 2.78, 0.452, 0.422, walnut, 0.025)
        for i in range(5):
            box("Cabinet", 0.547 + i * 0.548, 3.439, 0.274, 0.537, 0.038, 0.36, oak)
        for i in range(15):
            box("Fluting", 0.31 + i * 0.033, 3.411, 0.278, 0.016, 0.026, 0.343, walnut)
        box("Television", 1.694, 3.678, 1.06, 1.802, 0.077, 1.019, black, 0.023)
        box("Screen", 1.694, 3.635, 1.06, 1.743, 0.01, 0.974, screen)
        for x in [1.194, 2.194]:
            box("Stand", x, 3.639, 0.514, 0.1, 0.23, 0.086, black)
        books(2.836, 3.645, 0.475, 0.806)
        plant(0.479, 3.596, 0.476, 0.53, cream)
    if W >= 10:
        plant(4.46, 0.625, 0, 1.26, clay)
    a = 0.81
    cyl("Reading chair", 0.813, 2.44, 0.298, 0.421, 0.426, forest)
    for i in range(17):
        t = 0.11 + i * 0.132
        x = 0.813 - 0.373 * sin(t)
        y = 2.44 + 0.373 * cos(t)
        box("Barrel chair", x, y, 0.524, 0.108, 0.136, 0.647, forest, 0.053, t)
    ball("Lumbar pillow", 0.67, 2.551, 0.656, 0.498, 0.233, 0.331, sand, a)

    for piece in room.objects:
        piece.location.x += lounge_shift

room = layer("08  /  Dining room")
if compact:
    cx, cy = entry["at"] + 0.90, 1.77
    radius, reach, setting = 0.455, 0.735, 0.245
    angles = (-pi / 2, pi / 2)
else:
    cx, cy = 7.213 + (W - 10) * 0.72, 1.842
    radius, reach, setting = 0.736, 0.998, 0.493
    angles = [pi * i / 2 + 0.247 for i in range(4)]
cyl("Table foot", cx, cy, 0.373, 0.329, 0.72, walnut, 0.227)
for i in range(32):
    t = i * pi / 16
    rod(
        (cx + 0.326 * cos(t), cy + 0.326 * sin(t), 0.043),
        (cx + 0.227 * cos(t), cy + 0.227 * sin(t), 0.721),
        0.018,
        walnut,
    )
cyl("Dining table", cx, cy, 0.757, radius, 0.079, oak)
for t in angles:
    chair(cx + cos(t) * reach, cy + sin(t) * reach, t - pi / 2, sage)
    x, y = cx + setting * cos(t), cy + setting * sin(t)
    cyl("Place mat", x, y, 0.802, 0.196, 0.009, walnut)
    cyl("Plate", x, y, 0.821, 0.144, 0.031, chalk)
    cyl("Side plate", x, y, 0.842, 0.094, 0.02, green)
    for v in [-1, 1]:
        qx, qy = x + v * 0.177 * sin(t), y - v * 0.177 * cos(t)
        rod(
            (qx - 0.084 * cos(t), qy - 0.084 * sin(t), 0.815),
            (qx + 0.084 * cos(t), qy + 0.084 * sin(t), 0.815),
            0.008,
            bronze,
        )
plant(cx, cy, 0.801, 0.24 if compact else 0.509, cream)
if not compact:
    plant(W - 1.189, 0.561, 0, 0.891)

room = layer("09  /  Kitchen")
box("Kitchen plinth", W - 0.354, 1.594, 0.432, 0.509, 2.921, 0.824, dark)
for i in range(5):
    y = 0.434 + i * 0.58
    box("Kitchen cabinet", W - 0.398, y, 0.48, 0.612, 0.573, 0.791, forest)
    box("Pull", W - 0.731, y, 0.796, 0.036, 0.29, 0.021, bronze)
box("Worktop", W - 0.413, 1.589, 0.907, 0.674, 2.961, 0.093, stone, 0.019)
box("Induction", W - 0.423, 0.679, 0.969, 0.473, 0.696, 0.034, screen)
for y, r in [(0.495, 0.138), (0.856, 0.112)]:
    cyl("Cooktop", W - 0.427, y, 0.988, r, 0.004, black)
cyl("Saucepan", W - 0.428, 0.499, 1.043, 0.133, 0.115, clay)
cyl("Lid", W - 0.428, 0.499, 1.111, 0.135, 0.033, bronze)
cyl("Knob", W - 0.428, 0.499, 1.143, 0.028, 0.035, black)
box("Sink", W - 0.437, 1.998, 0.962, 0.431, 0.678, 0.023, black)
box("Basin", W - 0.437, 1.998, 0.976, 0.368, 0.605, 0.011, dark)
cyl("Faucet", W - 0.173, 1.997, 1.119, 0.021, 0.331, bronze)
rod((W - 0.173, 1.997, 1.278), (W - 0.362, 1.997, 1.278), 0.021, bronze)
box("Cutting board", W - 0.499, 1.349, 0.976, 0.298, 0.385, 0.038, oak, 0.019, 0.16)
for i in range(3):
    ball(
        "Fruit",
        W - 0.500 + rnd(-0.08, 0.08),
        1.246 + i * 0.09,
        1.052,
        0.124,
        0.118,
        0.123,
        clay if i == 1 else sage,
    )
plant(W - 0.443, 2.772, 0.956, 0.49, cream)
fridge = layer("09b  /  Tall unit")
room = fridge
box("Tall unit", W - 0.430, 3.486, 1.086, 0.692, 0.803, 2.172, walnut, 0.023)
for x, h, z in [(W - 0.799, 0.74, 0.433), (W - 0.799, 1.313, 1.48)]:
    box("Fridge", x, 3.486, z, 0.077, 0.765, h, green, 0.014)
    box("Handle", x - 0.063, 3.213, z, 0.046, 0.028, h * 0.44, bronze)

room = layer("10  /  Light and cameras")


def aim(o, target):
    o.rotation_euler = (Vector(target) - o.location).to_track_quat("-Z", "Y").to_euler()


def light(n, kind, pos, power, size, color):
    d = bpy.data.lights.new(n, kind)
    d.energy = power
    d.color = color
    if kind == "SUN":
        d.angle = radians(size)
    else:
        d.shape = "DISK"
        d.size = size
    o = obj(n, d, pos)
    aim(o, (W / 2, 4, 0))


light("Winter sun", "SUN", (W / 2 - 9, -3, 12), 2.53, 9, (1, 0.86, 0.68))
light("Skylight", "AREA", (W / 2 - 2, -2, 10), 994, 7, (1, 0.945, 0.846))
light("Bounce", "AREA", (W + 2, 7, 7), 628, 6, (0.814, 0.926, 1))


def camera(n, target, offset, scale):
    d = bpy.data.cameras.new(n)
    d.type = "ORTHO"
    d.ortho_scale = scale
    o = obj(n, d, Vector(target) + Vector(offset))
    aim(o, target)
    return o


# At 16:9 the depth limits the frame on narrow homes. On wide plans
# allow for both the width and the hero camera's oblique viewing angle.
hero_scale = max(17.37 + (W - 10) * 0.185, (W + 1.27) / 0.895)
overhead_scale = 15.87 if W == 10 else max(16.25, (W + 0.2) / 0.895)
cameras = [
    camera("hero", (W / 2, 4, 1.23), (2.61, -20, 18), hero_scale),
    camera("overhead", (W / 2, 4, 0), (0, 0, 20), overhead_scale),
    camera(
        "detail",
        ((D + W) / 2, 6.035, 0.739),
        (-2.14, -16, 18),
        max(5.794, W - D + 0.85),
    ),
]
scene.camera = cameras[0]
scene.render.filepath = "//hero.png"
validate_scene(plan)
if not args.check_only:
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "house.blend"), compress=True)
    for cam in cameras:
        scene.camera = cam
        fridge.hide_render = cam.name == "detail"
        scene.render.filepath = str(out / (cam.name + ".png"))
        bpy.ops.render.render(write_still=True)
