"""ガラスの外の日本の街を作り、日差しと影を焼いて public/city.glb と public/textures/city.webp に書き出す。

blender -b --factory-startup -P scripts/build_street.py -- 写真素材のフォルダー public

写真素材（Poly Haven、CC0）: asphalt_floor・concrete_floor_02・brick_wall_13・brick_floor_003 の diff（1k）。
座標は Blender（Z が上）。画面側では (x, y, z) が (x, z, -y) になる。店はビルの 3 階で、床が z = 0。
"""
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

SOURCE, OUT = (os.path.abspath(p) for p in sys.argv[sys.argv.index("--") + 1:][:2])
SIZE = 4096
SAMPLES = 384
GROUND = -7.2
FLOOR = 3.2
CENTER = Vector((0, 2.35, 0))  # 店の中心
HALF = (6.7, 5.45)  # 店の外形の半分
PAVE, ROAD = 2.6, 8.0

random.seed(21)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
FONT = bpy.data.fonts.load(r"C:\Windows\Fonts\YuGothB.ttc")

NAMES = ["喫茶こもれび", "らーめん一番星", "居酒屋ほたる", "あおば歯科", "ひばり書房", "カラオケ歌丸", "すずらん薬局",
         "学習塾青空", "焼肉まる福", "クリーニング白雪", "中華龍門", "そば処たかせ", "不動産みのり", "美容室はな"]
SIGNS = ["#b3242c", "#1d4f91", "#1f6b45", "#e8a900", "#f1eee4", "#2a2a30", "#cf5a22"]

materials = {}


def linear(color):
    value = color.lstrip("#")
    return tuple((int(value[i:i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4))


def pattern(name):
    """写真の目地や凹凸だけを残した、明るい灰色の絵。汚れのむらは弱める。"""
    if name in bpy.data.images:
        return bpy.data.images[name]
    source = bpy.data.images.load(f"{SOURCE}/{name}.jpg")
    w, h = source.size
    px = np.empty(w * h * 4, dtype=np.float32)
    source.pixels.foreach_get(px)
    lum = px.reshape(h, w, 4)[..., :3].mean(-1)
    flat = np.clip(0.9 + (lum - lum.mean()) * 0.6, 0, 1)
    image = bpy.data.images.new(name, w, h)
    image.pixels.foreach_set(np.dstack([flat, flat, flat, np.ones_like(flat)]).astype(np.float32).ravel())
    bpy.data.images.remove(source)
    return image


def material(color, photo=None, scale=2.0, glow=0.0):
    key = (color, photo, scale, glow)
    if key in materials:
        return materials[key]
    mat = bpy.data.materials.new(f"m{len(materials)}")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 1
    bsdf.inputs["Specular IOR Level"].default_value = 0
    rgb = (*linear(color), 1)
    bsdf.inputs["Base Color"].default_value = rgb
    if photo:  # 写真の明暗を、指定の色に掛ける
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = pattern(photo)
        uv = nodes.new("ShaderNodeUVMap")
        uv.uv_map = "map"
        stretch = nodes.new("ShaderNodeMapping")
        stretch.inputs["Scale"].default_value = (1 / scale, 1 / scale, 1)
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 1
        mix.inputs[7].default_value = tuple(min(1, c * 1.25) for c in rgb[:3]) + (1,)
        links.new(uv.outputs["UV"], stretch.inputs["Vector"])
        links.new(stretch.outputs["Vector"], tex.inputs["Vector"])
        links.new(tex.outputs["Color"], mix.inputs[6])
        links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    if glow:
        bsdf.inputs["Emission Color"].default_value = rgb
        bsdf.inputs["Emission Strength"].default_value = glow
    materials[key] = mat
    return mat


objects = []


def add(bm, mat, smooth=False):
    mesh = bpy.data.meshes.new("s")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(mat)
    for p in mesh.polygons:
        p.use_smooth = smooth
    obj = bpy.data.objects.new("s", mesh)
    scene.collection.objects.link(obj)
    objects.append(obj)
    return obj


def box(mat, center, size, angle=0.0, bevel=0.0):
    # 長い帯は切り分ける。1 枚が長いと、焼く絵の縮尺がそれで決まってしまう
    axis = max(range(2), key=lambda i: size[i])
    if size[axis] > 8 and not angle and not bevel:
        n = math.ceil(size[axis] / 6)
        step = Vector((0, 0, 0))
        step[axis] = size[axis] / n
        piece = list(size)
        piece[axis] = size[axis] / n
        for i in range(n):
            box(mat, Vector(center) + step * (i - (n - 1) / 2), piece)
        return None
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=2, affect="EDGES", profile=0.5)
    if angle:
        bmesh.ops.rotate(bm, matrix=Matrix.Rotation(angle, 3, "Z"), verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    return add(bm, mat)


def text(mat, body, center, size, angle, vertical=False, limit=None):
    """angle の向き（-Y が 0）を向いた立体の文字。"""
    curve = bpy.data.curves.new("t", "FONT")
    curve.body = "\n".join("｜" if c == "ー" else c for c in body) if vertical else body
    curve.font = FONT
    curve.size = size
    curve.space_line = 0.95
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    curve.resolution_u = 2
    obj = bpy.data.objects.new("t", curve)
    scene.collection.objects.link(obj)
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(obj)
    width = max((v.co.x for v in mesh.vertices), default=0) - min((v.co.x for v in mesh.vertices), default=0)
    squeeze = min(1, limit / width) if limit and width else 1
    mesh.transform(Matrix.Translation(center) @ Matrix.Rotation(angle, 4, "Z")
                   @ Matrix.Rotation(math.pi / 2, 4, "X") @ Matrix.Diagonal((squeeze, 1, 1, 1)))
    mesh.materials.append(mat)
    out = bpy.data.objects.new("s", mesh)
    scene.collection.objects.link(out)
    objects.append(out)


WINDOWS = [material(c) for c in ("#33424f", "#465a69", "#5d7385", "#27313a", "#8798a3", "#cfc8b4", "#e9d9a8")]
FRAME = material("#4b4f52")
WHITE = material("#e6e4de")
METAL = material("#b9bcbc")
DARK = material("#3a3a3c")


def building(front, angle, width, depth):
    """front は前面の中央（地面）、angle は前面が向く角度（0 で -Y を向く）。"""
    turn = Matrix.Rotation(angle, 3, "Z")

    def at(x, y, z):  # x は幅の向き、y は奥行き（正が奥）
        return front + turn @ Vector((x, y, z))

    def part(mat, x, y, z, w, d, h, bevel=0.0):
        box(mat, at(x, y, z), (w, d, h), angle, bevel)

    floors = 3 + int(random.random() ** 1.5 * 6)
    height = floors * FLOOR
    style = random.choice(("tile", "tile", "plain", "band", "balcony"))
    if style == "tile":
        wall = material(random.choice(("#a9745a", "#c2a988", "#8d6a58", "#d8d0c0")), "red_brick_03", 2.2)
    else:
        wall = material(random.choice(("#d9d5ca", "#c6c0b2", "#aab0b4", "#e3ddcd", "#8f9598")), "plaster_grey_04", 3.0)
    part(wall, 0, depth / 2 + 0.2, height / 2, width, depth - 0.4, height)  # 本体（窓の奥の面）
    bays = 1 if style == "band" else max(2, int(width / 1.9))
    pitch = width / bays
    pier = 0.12 if style == "band" else 0.45
    for i in range(bays + 1):  # 柱型。窓を奥まらせる
        x = -width / 2 + pitch * i
        x = max(-width / 2 + pier / 2, min(width / 2 - pier / 2, x))
        part(wall, x, 0.1, height / 2, pier, 0.2, height)
    for level in range(1, floors):
        base = level * FLOOR
        part(wall, 0, 0.115, base + 0.45, width - 0.02, 0.17, 0.9)  # 腰壁
        part(wall, 0, 0.115, base + FLOOR - 0.2, width - 0.02, 0.17, 0.4)
        part(METAL, 0, -0.03, base + 0.91, width - 0.1, 0.08, 0.05)  # 窓台
        for i in range(bays):
            x = -width / 2 + pitch * (i + 0.5)
            w = pitch - pier
            part(random.choice(WINDOWS), x, 0.19, base + 1.85, w, 0.02, 1.9)
            for k in range(1, max(2, int(w / 0.9))):
                part(FRAME, x - w / 2 + w * k / max(2, int(w / 0.9)), 0.17, base + 1.85, 0.05, 0.04, 1.9)
            part(FRAME, x, 0.17, base + 2.35, w, 0.04, 0.05)
            if style == "balcony":
                part(METAL, x, -0.45, base + 1.05, w + 0.1, 0.05, 0.08)
                for k in range(int(w / 0.18)):
                    part(METAL, x - w / 2 + 0.18 * k + 0.09, -0.45, base + 0.55, 0.025, 0.025, 1.0)
            elif random.random() < 0.18:  # 室外機
                part(WHITE, x + w * 0.25, -0.18, base + 0.5, 0.7, 0.28, 0.5, 0.03)
                part(DARK, x + w * 0.25, -0.33, base + 0.5, 0.3, 0.01, 0.34)
        if style == "balcony":
            part(wall, 0, -0.22, base + 0.04, width, 0.55, 0.12)
    # 屋上
    part(material("#8d8a83", "plaster_grey_04", 3), 0, depth / 2, height + 0.25, width + 0.16, depth + 0.16, 0.5)
    part(METAL, random.uniform(-0.25, 0.25) * width, depth * 0.5, height + 1.1, 1.8, 1.5, 1.2, 0.08)
    if random.random() < 0.5:
        part(WHITE, -width * 0.3, depth * 0.35, height + 1.35, 1.1, 1.1, 1.7, 0.3)
    for k in range(int(width / 0.9) + 1):
        part(METAL, -width / 2 + k * 0.9, 0.05, height + 1.0, 0.05, 0.05, 1.0)
    part(METAL, 0, 0.05, height + 1.5, width, 0.05, 0.05)
    # 1 階の店
    n = random.randrange(len(NAMES))
    color = SIGNS[n % len(SIGNS)]
    ink = material("#222222" if color in ("#f1eee4", "#e8a900") else "#ffffff")
    part(material("#2e2b29"), 0, 0.15, 1.35, width - 0.5, 0.05, 2.7)
    part(material("#ffd9a0", glow=0.5), 0, 0.11, 1.3, width - 1.0, 0.02, 2.3)
    for k in range(int(width - 1) + 1):
        part(FRAME, -width / 2 + 0.5 + k * (width - 1) / max(1, int(width - 1)), 0.08, 1.3, 0.07, 0.06, 2.4)
    part(material(color), 0, -0.08, 3.0, width - 0.3, 0.16, 0.8, 0.02)
    text(ink, NAMES[n], at(0, -0.17, 3.0), 0.5, angle, limit=width - 0.8)
    part(material(color), 0, -0.45, 2.52, width - 0.4, 0.75, 0.07)  # ひさし
    for k in range(int(width / 0.6)):
        part(WHITE if k % 2 else material(color), -width / 2 + 0.5 + k * 0.6, -0.83, 2.38, 0.55, 0.03, 0.25)
    # 袖看板（道へ直角に張り出し、両面に縦書き）
    if random.random() < 0.85 and height > 9:
        m = random.randrange(len(NAMES))
        name, color = NAMES[m], SIGNS[(m + 2) % len(SIGNS)]
        ink = material("#222222" if color in ("#f1eee4", "#e8a900") else "#ffffff")
        size = 0.52
        tall = min(height - 4.2, len(name) * size * 0.98 + 0.3)
        size = min(size, (tall - 0.3) / len(name) / 0.98)
        x = (width / 2 - 0.45) * random.choice((-1, 1))
        z = 3.9 + tall / 2
        part(material(color), x, -0.55, z, 0.2, 0.8, tall, 0.025)
        for side in (-1, 1):
            text(ink, name, at(x + side * 0.11, -0.55, z), size, angle + side * math.pi / 2, vertical=True)
        for dz in (-tall / 3, tall / 3):
            part(DARK, x, -0.1, z + dz, 0.06, 0.2, 0.06)


# ---- 地面 ----
ASPHALT = material("#6d6e72", "asphalt_floor", 3.0)
PAVING = material("#b5a99a", "square_brick_paving", 1.6)
LINE = material("#e8e6de")


def ring(mat, inner, width, z, reach=60):
    x, y = HALF[0] + inner, HALF[1] + inner
    for s in (-1, 1):
        box(mat, (0, CENTER.y + s * (y + width / 2), z - 0.1), (reach * 2, width, 0.2))
        box(mat, (s * (x + width / 2), CENTER.y, z - 0.1), (width, y * 2, 0.2))


ring(PAVING, 0, PAVE, GROUND + 0.15)
ring(ASPHALT, PAVE, ROAD, GROUND)
ring(PAVING, PAVE + ROAD, PAVE, GROUND + 0.15)
ring(material("#8b877e", "plaster_grey_04", 4), PAVE * 2 + ROAD, 30, GROUND)  # 建物の下と、その先
EDGE = (HALF[0] + PAVE, HALF[1] + PAVE)
for s in (-1, 1):
    road_y = CENTER.y + s * (EDGE[1] + ROAD / 2)
    road_x = s * (EDGE[0] + ROAD / 2)
    for t in range(-40, 41, 5):
        if abs(t) > EDGE[0] + 3:
            box(LINE, (t, road_y, GROUND + 0.01), (2.6, 0.15, 0.02))
        if abs(t) > EDGE[1] + 3:
            box(LINE, (road_x, CENTER.y + t, GROUND + 0.01), (0.15, 2.6, 0.02))
    for i in range(9):  # 横断歩道
        box(LINE, (-2.6 + i * 0.65, road_y, GROUND + 0.01), (0.42, ROAD - 1, 0.02))
        box(LINE, (road_x, CENTER.y - 2.6 + i * 0.65, GROUND + 0.01), (ROAD - 1, 0.42, 0.02))
    for t in (-1, 1):  # ガードレール
        for k in range(12):
            box(WHITE, (t * (5 + k), CENTER.y + s * (EDGE[1] - 0.15), GROUND + 0.55), (0.07, 0.07, 0.8))
            box(WHITE, (s * (EDGE[0] - 0.15), CENTER.y + t * (5 + k * 0.5), GROUND + 0.55), (0.07, 0.07, 0.8))
        box(WHITE, (t * 10.5, CENTER.y + s * (EDGE[1] - 0.15), GROUND + 0.9), (11.2, 0.05, 0.28))
        box(WHITE, (s * (EDGE[0] - 0.15), CENTER.y + t * 7.8, GROUND + 0.9), (0.05, 5.8, 0.28))

# 店が入るビルの、下の階
lower = material("#a9745a", "red_brick_03", 2.2)
box(lower, (0, CENTER.y, (GROUND - 0.2) / 2), (HALF[0] * 2, HALF[1] * 2, -GROUND - 0.2))

# ---- 向かいの雑居ビル ----
BACK = PAVE * 2 + ROAD
for s in (-1, 1):
    for along, length, away in (("x", 40, HALF[1] + BACK), ("y", 26, HALF[0] + BACK)):
        t = -length
        while t < length:
            width, depth = random.uniform(4.5, 8.5), random.uniform(7, 10)
            mid = t + width / 2
            if along == "x":
                building(Vector((mid, CENTER.y + s * away, GROUND)), 0 if s > 0 else math.pi, width, depth)
            else:
                building(Vector((s * away, CENTER.y + mid, GROUND)), s * math.pi / 2, width, depth)
            t += width + 0.3
# 遠くの高いビル
for i in range(60):
    a, r, h, w = random.uniform(0, math.tau), random.uniform(55, 80), random.uniform(16, 40), random.uniform(6, 13)
    p = Vector((math.cos(a) * r, CENTER.y + math.sin(a) * r, GROUND + h / 2))
    wall = material(random.choice(("#bcbfc2", "#cfc9bb", "#9aa3aa", "#b0a18d")))
    box(wall, p, (w, w, h), a)
    for k in range(int(h / FLOOR)):
        box(WINDOWS[1], (p.x, p.y, GROUND + FLOOR * k + 1.8), (w + 0.06, w + 0.06, 1.3), a)

# ---- 電柱と電線 ----
POLE = material("#948f85", "plaster_grey_04", 2)
for s in (-1, 1):
    y = CENTER.y + s * (HALF[1] + PAVE + ROAD + 0.5)
    for x in range(-36, 37, 12):
        box(POLE, (x, y, GROUND + 5.5), (0.28, 0.28, 11), bevel=0.1)
        for h in (10.6, 9.8):
            box(DARK, (x, y, GROUND + h), (0.1, 1.5, 0.1))
        box(METAL, (x + 0.36, y, GROUND + 9), (0.45, 0.45, 0.9), bevel=0.12)
    for dy in (-0.6, 0, 0.6):
        box(DARK, (0, y + dy, GROUND + 10.65), (72, 0.025, 0.025))
    box(DARK, (0, y, GROUND + 9.8), (72, 0.04, 0.04))


# ---- 車と街路樹 ----
def car(x, y, angle, color):
    turn = Matrix.Rotation(angle, 3, "Z")
    paint = material(color)

    def part(mat, dx, dy, z, w, d, h, bevel):
        box(mat, Vector((x, y, GROUND)) + turn @ Vector((dx, dy, z)), (w, d, h), angle, bevel)

    part(paint, 0, 0, 0.68, 4.2, 1.75, 0.62, 0.22)
    part(WINDOWS[3], -0.25, 0, 1.18, 2.4, 1.62, 0.5, 0.2)
    part(paint, -0.3, 0, 1.45, 1.8, 1.55, 0.12, 0.05)
    for dx in (-1.35, 1.35):
        for dy in (-0.8, 0.8):
            part(DARK, dx, dy, 0.33, 0.64, 0.24, 0.64, 0.25)
            part(METAL, dx, dy * 1.16, 0.33, 0.3, 0.03, 0.3, 0.08)
    for dy in (-0.55, 0.55):
        part(material("#fff6d8"), 2.11, dy, 0.72, 0.03, 0.34, 0.16, 0)
        part(material("#b5201c"), -2.11, dy, 0.78, 0.03, 0.34, 0.16, 0)


PAINT = ["#e9ebec", "#22242a", "#b8bcc0", "#9c2b2b", "#2d4a78", "#e8b72a"]
LEAVES = [material(c) for c in ("#4f7533", "#628a3a", "#3f6230")]
for s in (-1, 1):
    for t in (-24, -13, 8, 19, 31):
        lane = random.choice((0.25, 0.75))
        car(t + random.random() * 3, CENTER.y + s * (EDGE[1] + ROAD * lane), 0 if lane > 0.5 else math.pi, random.choice(PAINT))
    car(s * (EDGE[0] + ROAD * 0.3), CENTER.y - 6 + random.random() * 3, math.pi / 2, random.choice(PAINT))
    for k in range(9):
        x, y = -30 + k * 7.5, CENTER.y + s * (EDGE[1] - 0.8)
        box(material("#6b5138"), (x, y, GROUND + 1.3), (0.18, 0.18, 2.6), bevel=0.06)
        for _ in range(9):
            bm = bmesh.new()
            bmesh.ops.create_icosphere(bm, subdivisions=2, radius=random.uniform(0.45, 0.7))
            for v in bm.verts:
                v.co *= random.uniform(0.75, 1.3)
            bmesh.ops.translate(bm, vec=(x + random.uniform(-0.6, 0.6), y + random.uniform(-0.6, 0.6),
                                         GROUND + 3.1 + random.uniform(-0.5, 0.6)), verts=bm.verts)
            add(bm, random.choice(LEAVES))

# ---- 店から見えない面を捨てて、絵の場所を節約する ----
eyes = [Vector((x, y, z)) for x in (-HALF[0], 0, HALF[0]) for y in (CENTER.y - HALF[1], CENTER.y + HALF[1]) for z in (1.2, 2.8)]
for obj in objects:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.normal_update()
    hidden = [f for f in bm.faces if all(f.normal.dot(eye - f.calc_center_median()) <= 0 for eye in eyes)]
    bmesh.ops.delete(bm, geom=hidden, context="FACES")
    bm.to_mesh(obj.data)
    bm.free()

# 写真を貼る UV（1 = 1 m の箱型の投影）
for obj in objects:
    uv = obj.data.uv_layers.get("map") or obj.data.uv_layers.new(name="map")
    for poly in obj.data.polygons:
        axis = max(range(3), key=lambda i: abs(poly.normal[i]))
        for li in poly.loop_indices:
            p = obj.data.vertices[obj.data.loops[li].vertex_index].co
            uv.data[li].uv = ((p.y, p.z), (p.x, p.z), (p.x, p.y))[axis]

bpy.ops.object.select_all(action="DESELECT")
for o in objects:
    o.select_set(True)
bpy.context.view_layer.objects.active = objects[0]
bpy.ops.object.join()
street = objects[0]
street.name = "street"

# 焼く UV。近くの面ほど大きく取る
street.data.uv_layers.new(name="light")
street.data.uv_layers.active = street.data.uv_layers["light"]
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0)
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.average_islands_scale()
bm = bmesh.from_edit_mesh(street.data)
layer = bm.loops.layers.uv["light"]
for face in bm.faces:  # 島ごとに、中心からの距離で縮める（距離の段が同じ面は一緒に動く）
    pass
done = set()
for face in bm.faces:
    if face in done:
        continue
    island, stack = [face], [face]
    done.add(face)
    while stack:
        f = stack.pop()
        for e in f.edges:
            for g in e.link_faces:
                if g in done:
                    continue
                a = {l.vert: l[layer].uv for l in f.loops if l.vert in e.verts}
                b = {l.vert: l[layer].uv for l in g.loops if l.vert in e.verts}
                if all((a[k] - b[k]).length < 1e-5 for k in a):
                    done.add(g)
                    island.append(g)
                    stack.append(g)
    c = sum((f.calc_center_median() for f in island), Vector()) / len(island)
    distance = (c - Vector((0, CENTER.y, 0))).length
    k = min(1.6, 18 / max(distance, 1))
    if c.z < GROUND + 0.4 and island[0].normal.z > 0.9:  # 広い地面は粗くてよい
        k *= 0.3
    uvs = [l[layer] for f in island for l in f.loops]
    mid = sum((u.uv for u in uvs), Vector((0, 0))) / len(uvs)
    for u in uvs:
        u.uv = mid + (u.uv - mid) * k
bmesh.update_edit_mesh(street.data)
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.pack_islands(margin=0.0006, rotate=True, shape_method="AABB")
bpy.ops.object.mode_set(mode="OBJECT")

# ---- 日差し ----
sun = bpy.data.lights.new("sun", "SUN")
sun.energy = 5.0
sun.color = (1.0, 0.93, 0.82)
sun.angle = math.radians(0.6)
sun_obj = bpy.data.objects.new("sun", sun)
sun_obj.rotation_euler = (math.radians(46), math.radians(18), math.radians(28))
scene.collection.objects.link(sun_obj)
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
background.inputs["Color"].default_value = (0.45, 0.62, 0.95, 1)
background.inputs["Strength"].default_value = 2.2

scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
    try:
        prefs.compute_device_type = kind
    except TypeError:
        continue
    prefs.get_devices()
    if any(d.type == kind for d in prefs.devices):
        for d in prefs.devices:
            d.use = d.type == kind
        scene.cycles.device = "GPU"
        break
scene.cycles.samples = SAMPLES
scene.cycles.sample_clamp_indirect = 6

# 「render」を付けると、店の窓から見た静止画だけを renders/street.png に出す
if "render" in sys.argv:
    cam = bpy.data.cameras.new("c")
    cam.lens = 20
    eye = bpy.data.objects.new("c", cam)
    eye.location = (-5.5, CENTER.y + HALF[1], 2.4)
    eye.rotation_euler = (math.radians(74), 0, math.radians(-32))
    scene.collection.objects.link(eye)
    scene.camera = eye
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
    scene.render.filepath = os.path.join(os.path.dirname(OUT), "renders", "street.png")
    scene.cycles.use_denoising = True
    bpy.ops.render.render(write_still=True)
    print("DONE", scene.render.filepath)
    sys.exit()

image = bpy.data.images.new("city", SIZE, SIZE, float_buffer=True)
for mat in street.data.materials:
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    mat.node_tree.nodes.active = node
bpy.ops.object.bake(type="COMBINED", pass_filter={"DIRECT", "INDIRECT", "DIFFUSE", "COLOR", "EMIT"}, margin=3, use_clear=True)

px = np.empty(SIZE * SIZE * 4, dtype=np.float32)
image.pixels.foreach_get(px)
px = px.reshape(SIZE, SIZE, 4)
v = px[..., :3].copy()
used = (v.sum(-1) > 1e-6).astype(np.float32)
total, weight = np.zeros_like(v), np.zeros_like(used)
for dy in range(-2, 3):
    for dx in range(-2, 3):  # 近くの似た明るさだけを混ぜる
        other = np.roll(v, (dy, dx), (0, 1))
        near = np.exp(-(dx * dx + dy * dy) / 4) * np.roll(used, (dy, dx), (0, 1))
        near = near * np.exp(-np.abs(other - v).sum(-1) / (0.2 * v.sum(-1) + 0.03))
        total += other * near[..., None]
        weight += near
v = np.where(weight[..., None] > 0, total / np.maximum(weight, 1e-6)[..., None], v)
v = v / (1 + np.maximum(v - 0.8, 0) * 0.9)  # 明るい所は白飛びを抑える
v = np.clip(v, 0, 1)
v = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)
out = bpy.data.images.new("out", SIZE, SIZE, alpha=False)
out.pixels.foreach_set(np.dstack([v, np.ones((SIZE, SIZE))]).astype(np.float32).ravel())
out.filepath_raw = f"{OUT}/textures/city.webp"
out.file_format = "WEBP"
out.save(quality=90)

# 書き出すのは、焼いた絵の UV と形だけ
for name in [layer.name for layer in street.data.uv_layers if layer.name != "light"]:
    street.data.uv_layers.remove(street.data.uv_layers[name])
street.data.materials.clear()
street.data.materials.append(bpy.data.materials.new("street"))
for p in street.data.polygons:
    p.material_index = 0
bpy.ops.export_scene.gltf(filepath=f"{OUT}/city.glb", export_format="GLB", use_selection=True,
                          export_normals=False, export_lights=False, export_cameras=False)
print("DONE", len(street.data.polygons))
