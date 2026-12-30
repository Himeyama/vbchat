"""ガラスの外の日本の街を作り、日差しと影を焼いて public/city.glb と public/textures/city.webp に書き出す。

blender -b --factory-startup -P scripts/build_street.py -- 写真素材のフォルダー public

写真素材（Poly Haven、CC0）: asphalt_floor・concrete_floor_02・brick_wall_13・brick_floor_003 の diff（1k）。
座標は Blender（Z が上）。画面側では (x, y, z) が (x, z, -y) になる。店はビルの 3 階で、床が z = 0。
"""
import gzip
import json
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

SOURCE, OUT = (os.path.abspath(p) for p in sys.argv[sys.argv.index("--") + 1:][:2])
SIZE = 4096
SAMPLES = 384
GROUND = -7.2
ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")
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

materials = {}
COLOR_OF = {}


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
    flat = np.clip(0.9 + (lum - lum.mean()) * 0.3, 0, 1)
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
    COLOR_OF[mat.name] = linear(color)
    return mat


objects = []
FLAT = {}  # 焼かずに単色で描く材質。遠景は焼く絵が粗くなり、まだらになる


def flat(color):
    mat = material(color, glow=0.0001)
    FLAT[mat.name] = linear(color)
    return mat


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
    out["small"] = True
    scene.collection.objects.link(out)
    objects.append(out)


WINDOWS = [material(c) for c in ("#33424f", "#465a69", "#5d7385", "#27313a", "#8798a3", "#cfc8b4", "#e9d9a8")]
FRAME = material("#4b4f52")
ALU = material("#c3c6c6")
WHITE = material("#e6e4de")
METAL = material("#b9bcbc")
DARK = material("#3a3a3c")


def picture(name, rgb):
    """numpy で描いた絵（行は下から）を Blender の画像にする。"""
    h, w = rgb.shape[:2]
    image = bpy.data.images.new(name, w, h)
    image.pixels.foreach_set(np.dstack([rgb, np.ones((h, w))]).astype(np.float32).ravel())
    return image


def joints(name, rows, cols, size=512):
    """目地や板の継ぎ目の絵。pattern() と同じように使う。"""
    rng = np.random.default_rng(len(name))
    a = np.full((size, size), 0.93)
    rh = size // rows
    for r in range(rows):
        a[r * rh:(r + 1) * rh] += rng.uniform(-0.03, 0.03)
        if cols:
            cw = size // cols
            for c in range(cols):
                x = (c * cw + (cw // 2 if r % 2 else 0)) % size
                a[r * rh:(r + 1) * rh, x:x + cw] += rng.uniform(-0.05, 0.05)
                a[r * rh:(r + 1) * rh, x:x + 3] = 0.66
        a[r * rh:r * rh + 3] = 0.66
    picture(name, np.dstack([a.clip(0, 1)] * 3))


joints("tile", 24, 8)
joints("siding", 14, 0)


def glass_picture(i):
    """空と向かいの屋並みが映る窓ガラス。奥にカーテンやブラインドが透ける。"""
    rng = np.random.default_rng(100 + i)
    h, w = 128, 96
    y = np.linspace(0, 1, h)[:, None, None]
    img = np.repeat(np.array((0.10, 0.13, 0.16)) * (1 - y) + np.array((0.55, 0.68, 0.80)) * y, w, 1)
    x = 0
    while x < w:
        bw, top = int(rng.integers(10, 30)), int(rng.integers(25, 75))
        img[:top, x:x + bw] = np.array((0.16, 0.18, 0.19)) * rng.uniform(0.8, 1.5)
        x += bw
    kind = i % 4
    if kind == 1:  # レースのカーテン
        side = int(w * rng.uniform(0.35, 0.8))
        fold = 0.72 + 0.1 * np.sin(np.arange(side) * 0.6)
        img[:, :side] = img[:, :side] * 0.3 + fold[None, :, None] * np.array((1, 0.98, 0.92)) * 0.7
    elif kind == 2:  # ブラインド
        drop = int(h * rng.uniform(0.35, 0.9))
        img[h - drop:] = 0.74
        img[h - drop::5] = 0.5
    elif i == 7 or i == 3:  # 灯りのついた部屋
        img[:h // 2] = img[:h // 2] * 0.4 + np.array((0.95, 0.78, 0.45)) * 0.6
    shine = ((np.arange(w)[None, :] + np.arange(h)[:, None]) % 90) < 14
    img = img * (1 + 0.12 * shine[..., None])
    return picture(f"glass{i}", img.clip(0, 1))


def textured(image):
    mat = bpy.data.materials.new(f"m{image.name}")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = 1
    bsdf.inputs["Specular IOR Level"].default_value = 0
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "map"
    mat.node_tree.links.new(uv.outputs["UV"], tex.inputs["Vector"])
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.25
    return mat


GLASS = [textured(glass_picture(i)) for i in range(8)]


def pane(mat, corners):
    """絵を 1 枚ぶん貼る四角形。corners は左下・右下・右上・左上。"""
    bm = bmesh.new()
    layer = bm.loops.layers.uv.new("map")
    face = bm.faces.new([bm.verts.new(c) for c in corners])
    for loop, uv in zip(face.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop[layer].uv = uv
    add(bm, mat)["own_uv"] = True


def rod(mat, a, b, radius, sides=8, top=None):
    a, b = Vector(a), Vector(b)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=radius,
                          radius2=radius if top is None else top, depth=(b - a).length)
    turn = (b - a).to_track_quat("Z", "Y").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation((a + b) / 2) @ turn, verts=bm.verts)
    return add(bm, mat)


# ---- 店のロゴの看板（絵は pack_logos.py が作る。焼かずに貼る） ----
with open(f"{ASSETS}/logos/atlas.json", encoding="utf-8") as f:
    LOGOS = json.load(f)
logo_image = bpy.data.images.load(f"{OUT}/textures/logos.webp")
logo_image.name = "logo"
LOGO = textured(logo_image)


def logo(n, kind, center, angle, width, height):
    """center を中心に、angle の向き（-Y が 0）の看板の面を作る。図柄は縦横比を保ち、余りは地の色。"""
    info = LOGOS[n][kind]
    u0, v0, u1, v1 = info["rect"]
    w = min(width * 0.94, height * 0.9 * info["aspect"])
    h = w / info["aspect"]
    right = Matrix.Rotation(angle, 3, "Z") @ Vector((1, 0, 0))
    xs, zs = (-width / 2, -w / 2, w / 2, width / 2), (-height / 2, -h / 2, h / 2, height / 2)
    bm = bmesh.new()
    layer = bm.loops.layers.uv.new("map")
    for i in range(3):
        for j in range(3):  # 面を重ねないように、図柄とその周りの 9 枚に分ける
            corners = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            face = bm.faces.new([bm.verts.new(center + right * xs[a] + Vector((0, 0, zs[b]))) for a, b in corners])
            uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1)) if i == j == 1 else [info["blank"]] * 4
            for loop, uv in zip(face.loops, uvs):
                loop[layer].uv = uv
    add(bm, LOGO)["own_uv"] = True


def ink_on(color):
    """地の色の上で読める文字の色。"""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#222222" if r * 0.3 + g * 0.6 + b * 0.1 > 150 else "#ffffff"


def aircon_picture():
    """室外機の正面。丸いガード（同心円と放射状の桟）と、右の点検ふた。"""
    w, h = 256, 190
    y, x = np.mgrid[0:h, 0:w].astype(float)
    a = np.full((h, w), 0.90)
    cx, cy, R = 92, 95, 80
    d, t = np.hypot(x - cx, y - cy), np.arctan2(y - cy, x - cx)
    a[d < R + 4] = 0.72
    inside = d < R
    a[inside] = 0.13 + 0.12 * (np.sin(t[inside] * 3 + d[inside] / 18) > 0.4)  # 奥の羽根
    a[inside & ((d % 9 < 2.6) | ((t * 36 / (2 * math.pi)) % 1 < 0.16))] = 0.82
    a[d < 19] = 0.93
    for k in range(9):
        row = 24 + k * 18
        a[row:row + 3, 186:240] = 0.7
    a[8:h - 8, 178:180] = 0.72
    return picture("aircon", np.dstack([a, a, a * 0.98]))


AIRCON = textured(aircon_picture())


def aircon(at, angle, x, y, z):
    """幅 0.8・高さ 0.6 の室外機。(x, y, z) は背面の下の中央。"""
    def part(mat, dx, dy, dz, w, d, h, bevel=0.0):
        box(mat, at(x + dx, y + dy, z + dz), (w, d, h), angle, bevel)

    part(WHITE, 0, -0.16, 0.34, 0.82, 0.3, 0.6, 0.025)
    pane(AIRCON, [at(x - 0.4, y - 0.317, z + 0.05), at(x + 0.4, y - 0.317, z + 0.05),
                  at(x + 0.4, y - 0.317, z + 0.63), at(x - 0.4, y - 0.317, z + 0.63)])
    for dx in (-0.28, 0.28):
        part(DARK, dx, -0.16, 0.02, 0.07, 0.36, 0.05)
    rod(WHITE, at(x + 0.45, y - 0.08, z + 0.2), at(x + 0.45, y - 0.02, z + 1.5), 0.035, 6)


def image_file(name):
    image = bpy.data.images.load(f"{ASSETS}/{name}.png")
    image.name = name
    return textured(image)


VENDING = [(image_file(f"vending_{n}"), material(c)) for n, c in (("station", "#e9e7e4"), ("red", "#cf1f1c"), ("blue", "#2a35a8"))]


def vending(at, angle, x, y):
    """(x, y) は背面の中央。"""
    face, coat = random.choice(VENDING)
    box(coat, at(x, y - 0.375, 0.08 + 0.875), (1.05, 0.75, 1.75), angle)
    box(DARK, at(x, y - 0.375, 0.04), (0.98, 0.68, 0.08), angle)
    f = y - 0.756
    pane(face, [at(x - 0.525, f, 0.08), at(x + 0.525, f, 0.08), at(x + 0.525, f, 1.83), at(x - 0.525, f, 1.83)])


def building(front, angle, width, depth, kinds=None, most=9):
    """front は前面の中央（地面）、angle は前面が向く角度（0 で -Y を向く）。"""
    turn = Matrix.Rotation(angle, 3, "Z")

    def at(x, y, z):  # x は幅の向き、y は奥行き（正が奥）
        return front + turn @ Vector((x, y, z))

    def part(mat, x, y, z, w, d, h, bevel=0.0):
        box(mat, at(x, y, z), (w, d, h), angle, bevel)

    def window(x, z, w, h):
        """奥まったアルミサッシ。壁の面は y = 0、ガラスは少し奥。"""
        n = 4 if w > 2.4 else 2
        step = w / n
        for i in range(n):
            a, y = x - w / 2 + step * i, 0.12 + 0.03 * (i % 2)
            pane(random.choice(GLASS), [at(a, y, z), at(a + step, y, z), at(a + step, y, z + h), at(a, y, z + h)])
            part(ALU, a + 0.02, y - 0.02, z + h / 2, 0.04, 0.03, h)
            part(ALU, a + step - 0.02, y - 0.02, z + h / 2, 0.04, 0.03, h)
        for dz in (0.03, h - 0.03):
            part(ALU, x, 0.08, z + dz, w + 0.06, 0.1, 0.06)
        part(ALU, x, -0.03, z - 0.03, w + 0.16, 0.1, 0.05)  # 水切り

    if not DECK:
        DECK.extend(("mansion", "office", "zakkyo", "glass", "modern", "house", "zakkyo", "mansion"))
        random.shuffle(DECK)
    kind = random.choice(kinds) if kinds else DECK.pop()
    floors = min(most, 2 + random.randrange(2) if kind == "house" else 3 + int(random.random() ** 1.3 * 6))
    height = floors * FLOOR
    if kind == "mansion":
        wall = material(random.choice(("#a9745a", "#bfa482", "#8d6a58", "#d8d0c0", "#9a8c7c")), "tile", 1.6)
    elif kind == "office":
        wall = material(random.choice(("#c6c0b2", "#aab0b4", "#e3ddcd", "#7f8589")), "plaster_grey_04", 3.0)
    elif kind == "glass":
        wall = material(random.choice(("#3d5560", "#2f3b46", "#5f7f86", "#4a4440")))
    elif kind == "modern":
        wall = material(random.choice(("#3b3c40", "#8c3f30", "#2f4a45", "#d9a441", "#e9e6df", "#34466b")), "siding", 1.3)
    elif kind == "house":
        wall = material(random.choice(("#e8d9b8", "#c9d3c2", "#e2b9a6", "#bcc8d6", "#efe9dc")), "siding", 2.0)
    else:
        wall = material(random.choice(("#d9d5ca", "#cdbb9f", "#e8c9b8", "#b8cbbd", "#c3cede", "#a5533f")),
                        random.choice(("siding", "tile", "plaster_grey_04")), 2.4)
    part(wall, 0, depth / 2 + 0.2, height / 2, width, depth - 0.4, height)  # 本体
    for x in (-width / 2 + 0.15, width / 2 - 0.15):
        part(wall, x, 0.1, height / 2, 0.3, 0.2, height)
    bays = 1 if kind == "office" else max(1, int((width - 0.6) / 2.4))
    pitch = (width - 0.6) / bays
    if kind == "glass":  # 全面ガラスの事務所。階の境の帯と、縦の方立て
        n = max(2, int(width / 1.1))
        step = (width - 0.6) / n
        for level in range(1, floors):
            base = level * FLOOR
            part(wall, 0, 0.1, base + 0.3, width - 0.6, 0.2, 0.6)
            for i in range(n):
                a = -width / 2 + 0.3 + step * i
                pane(GLASS[0 if (i + level) % 5 else 4], [at(a, 0.08, base + 0.6), at(a + step, 0.08, base + 0.6),
                                                        at(a + step, 0.08, base + FLOOR), at(a, 0.08, base + FLOOR)])
        for i in range(n + 1):
            part(ALU, -width / 2 + 0.3 + step * i, 0.0, (height + FLOOR) / 2, 0.05, 0.1, height - FLOOR)
    if kind == "modern":  # 色の外壁に、縦長の窓をずらして並べる
        part(wall, 0, 0.1, (height + FLOOR) / 2, width - 0.6, 0.2, height - FLOOR)
        n = max(2, int(width / 1.6))
        step = (width - 0.6) / n
        for level in range(1, floors):
            for i in range(n):
                x = -width / 2 + 0.3 + step * (i + 0.5) + (0.25 if level % 2 else -0.25)
                z = level * FLOOR + 0.6
                pane(random.choice(GLASS[:3]), [at(x - 0.35, -0.012, z), at(x + 0.35, -0.012, z),
                                                at(x + 0.35, -0.012, z + 2.0), at(x - 0.35, -0.012, z + 2.0)])
                for dx in (-0.37, 0.37):
                    part(ALU, x + dx, -0.04, z + 1.0, 0.05, 0.08, 2.08)
                for dz in (-0.02, 2.02):
                    part(ALU, x, -0.04, z + dz, 0.72, 0.08, 0.05)
    for level in range(1, 1 if kind in ("glass", "modern") else floors):
        base = level * FLOOR
        part(wall, 0, 0.1, base + 0.4, width - 0.6, 0.2, 0.8)
        part(wall, 0, 0.1, base + FLOOR - 0.3, width - 0.6, 0.2, 0.6)
        for i in range(bays):
            x = -width / 2 + 0.3 + pitch * (i + 0.5)
            w = pitch - (0.15 if kind == "office" else 0.55)
            if kind != "office":
                for side in (-1, 1):
                    part(wall, x + side * (pitch + w) / 4, 0.1, base + 1.7, (pitch - w) / 2, 0.2, 1.8)
            window(x, base + 0.83, w, 1.74)
            if kind in ("zakkyo", "office", "house") and random.random() < 0.4:
                aircon(at, angle, x + w * 0.15, -0.01, base + (0.22 if level == 1 else 0.08))  # 1 階の看板より上
        if kind == "mansion":
            part(wall, 0, -0.45, base + 0.03, width, 0.95, 0.14)  # ベランダの床
            if width < 5.5:
                part(wall, 0, -0.88, base + 0.6, width, 0.09, 1.0)
                part(ALU, 0, -0.88, base + 1.13, width + 0.04, 0.13, 0.05)
            else:
                part(ALU, 0, -0.88, base + 1.12, width, 0.07, 0.07)
                for k in range(int(width / 0.16)):
                    part(ALU, -width / 2 + 0.16 * k + 0.08, -0.88, base + 0.62, 0.025, 0.025, 0.96)
            for i in range(bays + 1):  # 隔て板
                part(WHITE, -width / 2 + 0.3 + pitch * i, -0.45, base + 0.95, 0.05, 0.85, 1.7)
            if random.random() < 0.55:
                aircon(at, angle, random.uniform(-width / 4, width / 4), -0.03, base + 0.11)
            if random.random() < 0.5:  # 洗濯物
                x = random.uniform(-width / 4, width / 4)
                rod(ALU, at(x - 1, -0.5, base + 2.2), at(x + 1, -0.5, base + 2.2), 0.015, 6)
                for k in range(4):
                    cloth = material(random.choice(("#e9e8e4", "#b7c6d4", "#d9c1b6", "#4d5866")))
                    part(cloth, x - 0.75 + k * 0.45, -0.5, base + 1.82, 0.34, 0.03, random.uniform(0.5, 0.75))
    for x in (-width / 2 + 0.22, width / 2 - 0.22):  # 雨どい
        if random.random() < 0.7:
            rod(material("#8b867c"), at(x, -0.06, 0.1), at(x, -0.06, height), 0.05, 8)
    # 屋上
    part(material("#8d8a83", "plaster_grey_04", 3), 0, depth / 2, height + 0.2, width + 0.16, depth + 0.16, 0.4)
    part(METAL, random.uniform(-0.25, 0.25) * width, depth * 0.5, height + 1.0, 1.8, 1.5, 1.2, 0.08)
    if random.random() < 0.5:
        rod(WHITE, at(-width * 0.28, depth * 0.3, height + 0.8), at(-width * 0.28, depth * 0.3, height + 2.3), 0.65, 16)
    for k in range(int(width / 0.9) + 1):
        part(METAL, -width / 2 + k * 0.9, 0.05, height + 0.9, 0.05, 0.05, 1.0)
    part(METAL, 0, 0.05, height + 1.4, width, 0.05, 0.05)
    if kind == "house":  # 瓦の切妻屋根
        roof = material(random.choice(("#3d4a63", "#7a3b2e", "#3f5a48", "#4b4d52")))
        ridge = height + width * 0.22
        for side in (-1, 1):
            eave = side * (width / 2 + 0.12)
            bm = bmesh.new()
            bm.faces.new([bm.verts.new(v) for v in (at(eave, -0.35, height + 0.4), at(0, -0.35, ridge + 0.4),
                                                    at(0, depth, ridge + 0.4), at(eave, depth, height + 0.4))])
            add(bm, roof)
            for k in range(1, 9):
                t = k / 9
                rod(roof, at(eave * (1 - t), -0.37, height + 0.42 + (ridge - height) * t),
                    at(eave * (1 - t), depth, height + 0.42 + (ridge - height) * t), 0.045, 4)
        bm = bmesh.new()
        bm.faces.new([bm.verts.new(v) for v in (at(-width / 2, -0.01, height + 0.4), at(width / 2, -0.01, height + 0.4), at(0, -0.01, ridge + 0.38))])
        add(bm, wall)
    elif kind in ("office", "modern", "zakkyo") and random.random() < 0.55:  # 階段室の塔屋か、屋上の看板
        side = random.choice((-1, 1))
        if random.random() < 0.5:
            part(wall, side * width * 0.28, 1.6, height + 1.7, width * 0.36, 2.6, 2.6)
        else:
            m = random.randrange(len(NAMES))
            part(material(LOGOS[m]["bg"]), 0, 0.5, height + 2.2, width * 0.7, 0.15, 1.2)
            logo(m, "yoko", at(0, 0.415, height + 2.2), angle, width * 0.7, 1.2)
            for dx in (-width * 0.3, width * 0.3):
                part(DARK, dx, 0.55, height + 1.0, 0.08, 0.08, 1.4)
    # 1 階の店
    n = random.randrange(len(NAMES))
    color = LOGOS[n]["bg"]
    ink = material(ink_on(color))
    part(material("#2e2b29"), 0, 0.17, 1.35, width - 0.5, 0.05, 2.7)
    bays1 = max(2, int((width - 0.8) / 1.1))
    step = (width - 0.8) / bays1
    shut = random.random() < 0.18
    for i in range(bays1):
        a = -width / 2 + 0.4 + step * i
        if shut:
            for k in range(20):
                part(ALU, a + step / 2, 0.1 - 0.012 * (k % 2), 0.1 + k * 0.12, step, 0.04, 0.115)
        else:
            pane(GLASS[7 if i % 2 else 3], [at(a, 0.12, 0.25), at(a + step, 0.12, 0.25),
                                          at(a + step, 0.12, 2.35), at(a, 0.12, 2.35)])
            part(ALU, a, 0.1, 1.3, 0.06, 0.06, 2.2)
            part(ALU, a + step / 2, 0.1, 2.38, step, 0.07, 0.07)
    part(material(color), 0, -0.08, 3.0, width - 0.3, 0.16, 0.8, 0.02)
    logo(n, "yoko", at(0, -0.17, 3.0), angle, width - 0.3, 0.76)
    if random.random() < 0.6:  # テントのひさし
        for k in range(int((width - 0.4) / 0.4)):
            x = -width / 2 + 0.4 + k * 0.4
            cloth = WHITE if k % 2 else material(color)
            pane(cloth, [at(x - 0.2, -0.95, 2.25), at(x + 0.2, -0.95, 2.25),
                         at(x + 0.2, -0.05, 2.62), at(x - 0.2, -0.05, 2.62)])
            part(cloth, x, -0.95, 2.14, 0.39, 0.02, 0.22)
    else:  # のれんと立て看板
        for k in range(4):
            part(material(color), -0.75 + k * 0.5, -0.02, 2.15, 0.46, 0.02, 0.5)
        part(material(color), width / 2 - 0.9, -0.7, 0.55, 0.55, 0.35, 0.9, 0.03)
        text(ink, "営業中", at(width / 2 - 0.9, -0.89, 0.55), 0.15, angle)
    if random.random() < 0.4:
        vending(at, angle, -width / 2 + 0.75, 0.0)
    # 袖看板（道へ直角に張り出し、階ごとに店が変わる）
    if kind in ("office", "zakkyo") and random.random() < 0.85 and height > 9:
        x = (width / 2 - 0.45) * random.choice((-1, 1))
        for level in range(1, min(floors, 5)):
            m = random.randrange(len(NAMES))
            color = LOGOS[m]["bg"]
            z = level * FLOOR + 1.7
            part(ALU, x, -0.55, z, 0.2, 0.82, 2.9, 0.025)
            part(material(color), x, -0.55, z, 0.22, 0.74, 2.8)
            for side in (-1, 1):
                logo(m, "tate", at(x + side * 0.12, -0.55, z), angle + side * math.pi / 2, 0.74, 2.8)


# ---- 地面 ----
def photo_material(name, scale):
    """写真の色をそのまま使う。"""
    mat = material("#6d6e72", name, scale)
    image = bpy.data.images.load(f"{SOURCE}/{name}.jpg")
    next(n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE").image = image
    mix = next(n for n in mat.node_tree.nodes if n.type == "MIX")
    mix.inputs[7].default_value = (1.1, 1.1, 1.15, 1)
    return mat


ASPHALT = photo_material("asphalt_01", 2.08)
PAVING = material("#b5a99a", "square_brick_paving", 1.6)
LINE = material("#e8e6de")


def ring(mat, inner, width, z, reach=60):
    x, y = HALF[0] + inner, HALF[1] + inner
    for s in (-1, 1):
        box(mat, (0, CENTER.y + s * (y + width / 2), z - 0.1), (reach * 2, width, 0.2))
        box(mat, (s * (x + width / 2), CENTER.y, z - 0.1), (width, y * 2, 0.2))


ring(PAVING, 0, PAVE, GROUND + 0.15)
ring(ASPHALT, PAVE, ROAD, GROUND)
ring(PAVING, PAVE + ROAD, PAVE, GROUND + 0.14)  # 手前の歩道と同じ高さで重なると、ちらつく
ring(flat("#a9a59c"), PAVE * 2 + ROAD, 30, GROUND - 0.05)  # 建物の下と、その先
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
DECK = []
BACK = PAVE * 2 + ROAD
for s in (-1, 1):
    t = -40  # 左右には建てない。窓の外に大きな壁が立って見える
    while t < 40:
        width, depth = random.uniform(3.8, 9.5), random.uniform(7, 10)
        building(Vector((t + width / 2, CENTER.y + s * (HALF[1] + BACK), GROUND)), 0 if s > 0 else math.pi, width, depth)
        t += width + 0.3
for s in (-1, 1):  # 左右の道の向こうは、3 階までの雑居ビル
    t = -16.0
    while t < 16:
        width = random.uniform(4.5, 7.5)
        building(Vector((s * (HALF[0] + BACK), CENTER.y + t + width / 2, GROUND)), -s * math.pi / 2, width,
                 random.uniform(7, 9), ("zakkyo",), 3)
        t += width + 0.3
# 遠くの高いビル
for i in range(60):
    a, r, h, w = random.uniform(0, math.tau), random.uniform(55, 80), random.uniform(16, 40), random.uniform(6, 13)
    if abs(math.cos(a)) > 0.6:
        continue  # 左右には高いビルを建てない
    p = Vector((math.cos(a) * r, CENTER.y + math.sin(a) * r, GROUND + h / 2))
    wall = flat(random.choice(("#bcbfc2", "#cfc9bb", "#9aa3aa", "#b0a18d")))
    box(wall, p, (w, w, h), a)
    for k in range(int(h / FLOOR)):
        box(flat("#8493a0"), (p.x, p.y, GROUND + FLOOR * k + 1.8), (w + 0.06, w + 0.06, 1.3), a)

# ---- 電柱と電線 ----
POLE = material("#a8a49b", "plaster_grey_04", 2)
GALV = material("#8d908f")
INSULATOR = material("#e4e1d6")
wires = []


def wire(a, b, sag, radius):
    a, b = Vector(a), Vector(b)
    wires.append(([a.lerp(b, t / 10) - Vector((0, 0, sag * 0.4 * t * (1 - t / 10))) for t in range(11)], radius))


def insulator(x, y, z):
    """白い磁器の碍子。ひだを 2 段重ねる。"""
    rod(DARK, (x, y, z), (x, y, z + 0.06), 0.022, 6)
    rod(INSULATOR, (x, y, z + 0.06), (x, y, z + 0.12), 0.075, 12, top=0.05)
    rod(INSULATOR, (x, y, z + 0.12), (x, y, z + 0.18), 0.062, 12, top=0.038)
    rod(INSULATOR, (x, y, z + 0.18), (x, y, z + 0.215), 0.03, 8)


def transformer(x, y, z, s):
    """放熱ひれの付いた灰色の筒。容量の札は道の側。"""
    paint = material("#9aa0a2")
    rod(paint, (x, y, z), (x, y, z + 0.14), 0.2, 20)
    rod(paint, (x, y, z + 0.14), (x, y, z + 0.9), 0.27, 20)
    rod(GALV, (x, y, z + 0.9), (x, y, z + 0.95), 0.295, 20)
    rod(paint, (x, y, z + 0.95), (x, y, z + 1.0), 0.27, 20, top=0.2)
    for i in range(24):
        a = i / 24 * math.tau
        box(paint, (x + math.cos(a) * 0.29, y + math.sin(a) * 0.29, z + 0.45), (0.055, 0.016, 0.56), a)
    for dy in (-0.12, 0.12):
        rod(INSULATOR, (x, y + dy, z + 0.98), (x, y + dy, z + 1.08), 0.035, 8)


for s in (-1, 1):
    y = CENTER.y + s * (HALF[1] + PAVE + ROAD + 0.45)
    xs = list(range(-38, 39, 11))
    for n, x in enumerate(xs):
        g = GROUND + 0.15
        rod(POLE, (x, y, g), (x, y, g + 11.6), 0.19, 16, top=0.11)
        for i in range(8):  # 足元の黄と黒
            band = material("#d0a51c" if i % 2 == 0 else "#222222")
            rod(band, (x, y, g + 0.5 + i * 0.16), (x, y, g + 0.66 + i * 0.16), 0.196, 16)
        for z, half in ((11.3, 1.0), (10.3, 0.8), (8.6, 0.6)):
            box(GALV, (x, y, g + z), (0.09, half * 2, 0.09))
            for side in (-1, 1):
                rod(GALV, (x, y + side * half * 0.62, g + z - 0.04), (x, y, g + z - 0.55), 0.025, 6)
            rod(DARK, (x, y, g + z - 0.6), (x, y, g + z - 0.5), 0.17, 14)  # 腕金を締める帯
            for dy in (-half + 0.06, -half * 0.5, half * 0.5, half - 0.06):
                insulator(x, y + dy, g + z + 0.045)
        if n % 2:  # 柱上の変圧器を 2 台
            for side, low in ((-1, 7.0), (1, 7.45)):
                tx = x + side * 0.45
                transformer(tx, y, g + low, s)
                box(GALV, (x + side * 0.2, y, g + low + 0.25), (0.42, 0.1, 0.08))
                box(GALV, (x + side * 0.2, y, g + low + 0.7), (0.42, 0.1, 0.08))
                for dy in (-0.12, 0.12):
                    wire((tx, y + dy, g + low + 1.02), (x, y + dy * 3, g + 8.55), -0.15, 0.012)
                wire((tx, y - s * 0.28, g + low + 0.3), (x, y - s * 0.16, g + 5.9), 0.5, 0.02)
            for dy in (-0.45, 0.45):  # 開閉器
                rod(INSULATOR, (x, y + dy, g + 8.2), (x, y + dy, g + 8.52), 0.05, 10)
                rod(DARK, (x, y + dy, g + 8.08), (x, y + dy, g + 8.2), 0.06, 10)
                wire((x, y + dy, g + 8.1), (x, y + dy * 0.4, g + 7.4), 0.2, 0.01)
        box(material("#1f5a3a"), (x, y - s * 0.19, g + 2.5), (0.24, 0.03, 0.66))  # 番地の札
        text(WHITE, "本町", Vector((x, y - s * 0.215, g + 2.6)), 0.09, 0 if s > 0 else math.pi)
        text(WHITE, "二丁目", Vector((x, y - s * 0.215, g + 2.4)), 0.07, 0 if s > 0 else math.pi)
        for i in range(14):
            z = g + 2.9 + i * 0.4
            rod(GALV, (x, y, z), (x + (0.3 if i % 2 else -0.3), y, z), 0.012, 5)
        if x == xs[-1]:
            continue
        for z, half, sag in ((11.5, 1.0, 0.25), (10.5, 0.8, 0.3), (8.8, 0.6, 0.35)):
            for dy in (-half + 0.06, half * 0.45, half - 0.06):
                wire((x, y + dy, g + z), (x + 11, y + dy, g + z), sag, 0.012)
        for k in range(5):  # 通信線は太さもたるみもまちまち
            wire((x, y - s * 0.14, g + 5.6 + k * 0.2), (x + 11, y - s * 0.14, g + 5.6 + k * 0.2),
                 random.uniform(0.2, 0.55), random.choice((0.012, 0.018, 0.028)))
        wire((x, y, g + 8.6), (x + random.uniform(2, 8), y + s * 0.9, g + random.uniform(6, 7.5)), 0.3, 0.01)

# ---- 信号機と道路標識 ----
BLUE, RED = material("#1452a8"), material("#c3201c")


def signal(x, y, angle):
    """柱から車道の上へ 2.7 m の腕を出す。angle は灯器が向く角度。(-x, z, y) が lamps.js の座標。"""
    turn = Matrix.Rotation(angle, 3, "Z")
    base = Vector((x, y, GROUND))
    start = len(objects)
    ARM, H = 2.7, 5.35

    def at(dx, dy, z):
        return base + turn @ Vector((dx, dy, z))

    body, zinc, dark = material("#c9ced0"), material("#a5abab"), material("#24282a")
    pole = material("#b4b9b8")
    rod(pole, at(0, 0, 0), at(0, 0, 6.35), 0.095, 16, top=0.075)
    rod(pole, at(0, 0, H), at(ARM - 0.72, 0, H), 0.043, 10)
    rod(zinc, at(0, 0, 6.25), at(ARM - 0.9, 0, H + 0.02), 0.012, 6)
    for dz in (-0.05, 0.05):
        rod(zinc, at(0, 0, H + dz - 0.012), at(0, 0, H + dz + 0.012), 0.102, 16)
    for i, color in enumerate(("#12e6a0", "#2b2922", "#2c2020")):  # 車から見て左から 青・黄・赤
        cx = ARM - 0.4 + i * 0.4
        box(body, at(cx, -0.11, H), (0.394, 0.1, 0.43), angle, 0.035)
        box(body, at(cx, -0.035, H + 0.01), (0.33, 0.06, 0.3), angle, 0.03)
        lit = material(color, glow=2.5) if i == 0 else material(color)
        if i == 0:
            FLAT[lit.name] = tuple(c * 1.8 for c in linear(color))
        rod(dark, at(cx, -0.162, H), at(cx, -0.168, H), 0.172, 24)
        rod(lit, at(cx, -0.17, H), at(cx, -0.174, H), 0.15, 24)
        for k in range(10):  # 上が長い、短い庇
            a, b = math.radians(-100 + k * 20), math.radians(-80 + k * 20)
            long = 0.17 - 0.1 * min(1, abs(k - 4.5) / 5)
            ring = [(cx + math.sin(t) * 0.172, H + math.cos(t) * 0.172) for t in (a, b)]
            bm = bmesh.new()
            bm.faces.new([bm.verts.new(at(u, dy, v)) for (u, v), dy in
                          ((ring[0], -0.16), (ring[1], -0.16), (ring[1], -0.16 - long), (ring[0], -0.16 - long))])
            add(bm, dark)
    for side in (-1, 1):
        rod(zinc, at(ARM + side * 0.59, -0.1, H), at(ARM + side * 0.66, -0.1, H), 0.035, 12)
    # 歩行者用
    box(material("#9aa3a6"), at(0, -0.3, 3.05), (0.34, 0.11, 0.67), angle, 0.03)
    for dz, color in ((0.163, "#3a1512"), (-0.163, "#123a2e")):
        box(material(color), at(0, -0.362, 3.05 + dz), (0.25, 0.012, 0.25), angle)
        box(zinc, at(0, -0.39, 3.05 + dz + 0.14), (0.3, 0.07, 0.01), angle)
    for side in (-1, 1):
        rod(zinc, at(0, -0.3, 3.05 + side * 0.385), at(0, 0, 3.05 + side * 0.385), 0.024, 8)
    # 端子箱と配線の管
    box(material("#aeb4b3"), at(0, -0.16, 1.55), (0.2, 0.13, 0.32), angle, 0.015)
    rod(material("#8b9191"), at(0.05, -0.12, 1.7), at(0.05, -0.1, 5.2), 0.014, 6)
    for o in objects[start:]:
        o["small"] = True


def disc(mat, center, radius, angle, sides=28, spin=0.0):
    matrix = (Matrix.Translation(center) @ Matrix.Rotation(angle, 4, "Z")
              @ Matrix.Rotation(math.pi / 2, 4, "X") @ Matrix.Rotation(spin, 4, "Z"))
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, segments=sides, radius=radius)
    bmesh.ops.transform(bm, matrix=matrix, verts=bm.verts)
    add(bm, mat)


SIGN_DATA = {}
for line in open(f"{ASSETS}/sign-shapes.js", encoding="utf-8"):
    name, _, body_ = line.strip().partition(": {")
    if body_ and name.isalpha():
        SIGN_DATA[name] = json.loads("{" + body_.rstrip(","))
INK = {"red": "#b0101b", "blue": "#064b96", "white": "#f1f2ef", "yellow": "#f4c812", "black": "#17181a"}
FACES = {}


def sign_face(name):
    """測った輪郭を 512 画素の絵に塗る（偶奇の規則）。"""
    if name in FACES:
        return FACES[name]
    sign, n = SIGN_DATA[name], 512
    v, u = (np.mgrid[0:n, 0:n] + 0.5) * 1000 / n  # v は上から

    def rgb(c):
        return np.array([int(INK[c][i:i + 2], 16) / 255 for i in (1, 3, 5)])

    img = np.zeros((n, n, 3)) + rgb(sign["base"])
    if len(sign["rim"]) == 3:  # 丸い標識は、白い縁が板の端まである
        img[:] = rgb("white")
        img[np.hypot(u - 500, v - 500) < 485] = rgb(sign["base"])
    for color, *loops in sign["layers"]:
        inside = np.zeros((n, n), bool)
        for loop in loops:
            if len(loop) == 3:
                inside ^= np.hypot(u - loop[0], v - loop[1]) < loop[2]
                continue
            pts = np.array(loop, float).reshape(-1, 2)
            for (x0, y0), (x1, y1) in zip(pts, np.roll(pts, -1, 0)):
                if y0 != y1:
                    inside ^= ((y0 > v) != (y1 > v)) & (u < x0 + (v - y0) * (x1 - x0) / (y1 - y0))
        img[inside] = rgb(color)
    FACES[name] = textured(picture(f"sign_{name}", img[::-1]))
    return FACES[name]


def board(name, x, y, z, angle):
    """表が angle の向き（0 で -Y）の標識の板。中心が (x, y, z)。"""
    sign = SIGN_DATA[name]
    w = {"stop": 0.8, "railway": 0.63}.get(name, 0.6)
    h = w / sign["ratio"]
    rim = sign["rim"]
    if len(rim) == 3:
        pts = [(500 + 500 * math.cos(i / 32 * math.tau), 500 - 500 * math.sin(i / 32 * math.tau)) for i in range(32)]
        h = w
    else:
        pts = [(rim[i], rim[i + 1]) for i in range(0, len(rim), 2)][::-1]
    turn = Matrix.Rotation(angle, 3, "Z")
    at = lambda u, v, d: Vector((x, y, z)) + turn @ Vector(((u / 1000 - 0.5) * w, -d, (0.5 - v / 1000) * h))
    for d, mat in ((0.062, sign_face(name)), (0.048, GALV)):
        bm = bmesh.new()
        layer = bm.loops.layers.uv.new("map")
        face = bm.faces.new([bm.verts.new(at(u, v, d)) for u, v in pts])
        face.normal_update()
        outward = turn @ Vector((0, -1 if mat != GALV else 1, 0))
        if face.normal.dot(outward) < 0:
            face.normal_flip()
        for loop in face.loops:
            local = turn.inverted() @ (loop.vert.co - Vector((x, y, z)))
            loop[layer].uv = (local.x / w + 0.5, local.z / h + 0.5)
        add(bm, mat)["own_uv"] = True


def road_sign(x, y, angle, kind):
    """kind は上から順の板の名前。歩道のある道なので、板の下端は 2.5 m。"""
    base = Vector((x, y, GROUND + 0.15))
    top = 3.14 if len(kind) == 1 else 3.77
    rod(ALU, base, base + Vector((0, 0, top)), 0.03, 10)
    for i, name in enumerate(kind):
        board(name, x, y, base.z + top - 0.34 - 0.63 * i, angle)


EX, EY = HALF[0] + PAVE - 0.4, HALF[1] + PAVE - 0.4
far_y = CENTER.y + HALF[1] + PAVE + ROAD + 0.9
near_y = CENTER.y - HALF[1] - PAVE - ROAD - 0.9
signal(-EX - 0.3, far_y, 0.0)
signal(EX + 0.3, near_y, math.pi)
signal(HALF[0] + PAVE + ROAD + 0.9, CENTER.y + EY, -math.pi / 2)
signal(-HALF[0] - PAVE - ROAD - 0.9, CENTER.y - EY, math.pi / 2)
for x, y, a, kind in ((-4.2, far_y, -math.pi / 2, ("zebra",)), (4.2, near_y, math.pi / 2, ("zebra",)),
                      (13, far_y, -math.pi / 2, ("forty", "noParking")), (-13, near_y, math.pi / 2, ("forty", "noParking")),
                      (24, far_y, -math.pi / 2, ("noParking",)), (-24, near_y, math.pi / 2, ("noParking",)),
                      (8.5, far_y, 0.0, ("stop",)), (-8.5, near_y, math.pi, ("stop",))):
    road_sign(x, y, a, kind)
for s in (-1, 1):
    road_y = CENTER.y + s * (EDGE[1] + ROAD / 2)
    for k, x in enumerate((5.2, -5.2)):
        box(LINE, (x, road_y + (1 if k else -1) * ROAD / 4, GROUND + 0.012), (0.45, ROAD / 2 - 0.2, 0.02))  # 停止線
    for side in (-1, 1):  # 外側線と側溝
        for x0 in range(-36, 37, 6):
            if abs(x0) > EDGE[0] + 4:
                box(LINE, (x0, road_y + side * (ROAD / 2 - 0.45), GROUND + 0.01), (6, 0.12, 0.02))
                box(material("#77746d"), (x0, road_y + side * (ROAD / 2 - 0.16), GROUND + 0.02), (6, 0.3, 0.04))
    for x in (-19, -9, 11, 22):  # マンホール
        rod(material("#55524d"), (x, road_y + s * 1.2, GROUND), (x, road_y + s * 1.2, GROUND + 0.02), 0.34, 24)

# ---- 車と街路樹 ----
data = gzip.decompress(open(f"{ASSETS}/cars.bin", "rb").read())
head = int.from_bytes(data[:4], "little")
offset = 4 + head
NAME = {}
for kind in json.loads(data[4:offset]):
    levels = []
    for points, corners in kind["levels"]:
        rec = np.frombuffer(data, dtype=[("p", "<i2", 4), ("n", "i1", 4), ("t", "<u2", 2)], count=points, offset=offset)
        offset += points * 16
        tri = np.frombuffer(data, "<u2", corners, offset)
        offset += (corners * 2 + 3) // 4 * 4
        levels.append((rec["p"][:, :3] / 1e4, rec["t"] / 65535, tri.reshape(-1, 3)))
    NAME[kind["name"]] = levels
look = bpy.data.images.load(f"{ASSETS}/cars-look.jpg")
look.colorspace_settings.name = "Non-Color"
lw, lh = look.size
LOOK = np.empty(lw * lh * 4, dtype=np.float32)
look.pixels.foreach_get(LOOK)
LOOK = LOOK.reshape(lh, lw, 4)[::-1]  # 上の行から
body = bpy.data.materials.new("carbody")
body.use_nodes = True
next(n for n in body.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (0.35, 0.36, 0.37, 1)
cars = []


def car(name, x, y, angle, color="#e9ebec"):
    """angle は車の向き（0 で +X へ走る）。"""
    pos, uv, tri = NAME[name][0 if math.hypot(x, y - CENTER.y) < 22 else 1]
    mesh = bpy.data.meshes.new("car")
    mesh.from_pydata(np.stack([pos[:, 0], -pos[:, 2], pos[:, 1]], 1).tolist(), [], tri.tolist())  # 画面の座標から Blender へ
    mesh.materials.append(body)
    loops = tri.ravel()
    mesh.uv_layers.new(name="car").data.foreach_set(
        "uv", np.stack([uv[loops, 0], 1 - uv[loops, 1]], 1).astype(np.float32).ravel())
    mask = LOOK[np.minimum((uv[:, 1] * lh).astype(int), lh - 1), np.minimum((uv[:, 0] * lw).astype(int), lw - 1), 0]
    mask = np.clip((mask - 0.02) / 0.43, 0, 1)[:, None]
    obj = bpy.data.objects.new("car", mesh)
    obj.location = (x, y, GROUND + 0.01)
    obj.rotation_euler = (0, 0, angle + math.pi / 2)
    obj["paint"] = ((1 - mask) + mask * np.array(linear(color))).ravel().tolist()
    scene.collection.objects.link(obj)
    cars.append(obj)


PAINT = ["#e9ebec", "#22242a", "#b8bcc0", "#9c2b2b", "#2d4a78", "#e9ebec"]
MIX = ["japanese-kei-car", "hybrid-hatchback-car", "minivan", "compact-suv", "sedan", "japanese-kei-car"]
for s in (-1, 1):  # 左側通行
    road_y = CENTER.y + s * (EDGE[1] + ROAD / 2)
    for t in (-27, -15, 9.5, 17, 31):
        side = random.choice((-1, 1))
        car(random.choice(MIX), t + random.random() * 2, road_y + side * ROAD / 4, math.pi if side > 0 else 0,
            random.choice(PAINT))
    car(random.choice(MIX), s * (EDGE[0] + ROAD * 0.25), CENTER.y - s * 3, -s * math.pi / 2, random.choice(PAINT))
car("white-taxi-sedan", -8.5, CENTER.y + EDGE[1] + ROAD / 4, math.pi, "#2f7d5b")
car("white-box-truck", 24, CENTER.y - EDGE[1] - ROAD * 3 / 4, math.pi)
car("japanese-kei-truck", -21, CENTER.y - EDGE[1] - ROAD / 4, 0)

def add_wires():
    """電線は焼かずに、暗い色を持つ細い三角柱にする。"""
    verts, faces = [], []
    for pts, radius in wires:
        start = len(verts)
        for i, p in enumerate(pts):
            along = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            a = along.orthogonal().normalized()
            b = along.cross(a)
            verts += [p + (a * math.cos(t) + b * math.sin(t)) * radius for t in (0, 2.094, 4.189)]
        for i in range(len(pts) - 1):
            for k in range(3):
                u, v = start + i * 3 + k, start + i * 3 + (k + 1) % 3
                faces.append((u, v, v + 3, u + 3))
    colors_ = [(0.012, 0.012, 0.014, 1.0)] * len(verts)
    sun_way = Euler((math.radians(46), math.radians(18), math.radians(28))).to_matrix() @ Vector((0, 0, 1))
    for obj in plains:  # 細かい部品と遠景。日の向きで明るさを決める
        name = obj.data.materials[0].name
        base = FLAT.get(name) or COLOR_OF[name]
        for poly in obj.data.polygons:
            shade = 0.5 + 0.75 * max(0, poly.normal.dot(sun_way))
            start = len(verts)
            verts += [obj.data.vertices[i].co.copy() for i in poly.vertices]
            faces.append(tuple(range(start, len(verts))))
            colors_ += [(*(c * shade for c in base), 1.0)] * len(poly.vertices)
    mesh = bpy.data.meshes.new("wires")
    mesh.from_pydata(verts, [], faces)
    colors = mesh.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    colors.data.foreach_set("color", np.array(colors_, dtype=np.float32).ravel())
    mesh.attributes.active_color = colors
    mat = bpy.data.materials.new("wire")
    mat.use_nodes = True
    next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = (0.012, 0.012, 0.014, 1)
    mesh.materials.append(mat)
    obj = bpy.data.objects.new("wires", mesh)
    scene.collection.objects.link(obj)
    return obj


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

FLOORS = {PAVING.name, ASPHALT.name, LINE.name, material("#77746d").name, material("#55524d").name}
ground = [o for o in objects if o.data.materials[0].name in FLOORS
          and max((v.co.z for v in o.data.vertices), default=0) < GROUND + 0.3]
objects = [o for o in objects if o not in ground]

def unbaked(o):
    """細かい部品。絵に焼くと何万もの小さな島になり、壁や道に回る画素がなくなる。"""
    name = o.data.materials[0].name
    if name in FLAT:
        return True
    if name not in COLOR_OF or not o.data.vertices:
        return False  # 窓・標識・室外機などの、絵を貼った面
    if o.get("small"):
        return True
    size = sorted(max(v.co[i] for v in o.data.vertices) - min(v.co[i] for v in o.data.vertices) for i in range(3))
    return size[1] < 0.17 or size[2] < 0.9


signs = [o for o in objects if o.data.materials[0].name.startswith("msign_")]
logos = [o for o in objects if o.data.materials[0].name == LOGO.name]
objects = [o for o in objects if o not in signs and o not in logos]
plains = [o for o in objects if unbaked(o)]
objects = [o for o in objects if not unbaked(o)]
if "render" in sys.argv:
    plains, shown = [], plains

# 写真を貼る UV（1 = 1 m の箱型の投影）
for obj in objects:
    if obj.get("own_uv"):
        continue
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
        k *= 0.5
    if street.data.materials[island[0].material_index].name.startswith(("msign_", "maircon", "mvending_")):
        k *= 2.5
    uvs = [l[layer] for f in island for l in f.loops]
    mid = sum((u.uv for u in uvs), Vector((0, 0))) / len(uvs)
    for u in uvs:
        u.uv = mid + (u.uv - mid) * k
bmesh.update_edit_mesh(street.data)
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.pack_islands(margin=0.0006, rotate=True, shape_method="AABB")
bpy.ops.object.mode_set(mode="OBJECT")

def sign_sheet():
    """標識の絵を横に並べた 1 枚にして、UV を合わせ、明るさを頂点の色に持たせる。"""
    names = list(FACES)
    sheet = np.zeros((512, 512 * len(names), 4), dtype=np.float32)
    for i, name in enumerate(names):
        image = next(n for n in FACES[name].node_tree.nodes if n.type == "TEX_IMAGE").image
        px = np.empty(512 * 512 * 4, dtype=np.float32)
        image.pixels.foreach_get(px)
        sheet[:, i * 512:(i + 1) * 512] = px.reshape(512, 512, 4)
    out = bpy.data.images.new("signs", 512 * len(names), 512, alpha=False)
    out.pixels.foreach_set(sheet.ravel())
    out.filepath_raw = f"{OUT}/textures/signs.png"
    out.file_format = "PNG"
    out.save()
    for obj in signs:
        i = names.index(obj.data.materials[0].name[len("msign_"):])
        for loop in obj.data.uv_layers["map"].data:
            loop.uv.x = (i + min(0.998, max(0.002, loop.uv.x))) / len(names)
        colors = obj.data.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
        colors.data.foreach_set("color", np.tile((0.95, 0.95, 0.95, 1.0), len(obj.data.vertices)).astype(np.float32))
        obj.data.attributes.active_color = colors


def join_logos():
    """看板の面を 1 つにまとめ、向きに応じた明るさを頂点の色に持たせる。"""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in logos:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = logos[0]
    bpy.ops.object.join()
    obj = logos[0]
    obj.name = "logos"
    sunward = sun_obj.rotation_euler.to_matrix() @ Vector((0, 0, 1))
    colors = obj.data.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    normal = obj.matrix_world.to_3x3()
    for poly in obj.data.polygons:
        k = 0.72 + 0.26 * max(0.0, (normal @ poly.normal).dot(sunward))
        for i in poly.vertices:  # 頂点は面ごとに別
            colors.data[i].color = (k, k, k, 1)
    obj.data.attributes.active_color = colors
    return obj


def bake_ground():
    """地面を真上から撮る。白線も影も、にじまずに写る。ほかの物は影だけを落とす。"""
    low = (-61.0, CENTER.y - 20.0)
    size = (122.0, 40.0)
    for obj in scene.collection.objects:
        if obj.type == "MESH" and obj not in ground:
            obj.visible_camera = False
    cam = bpy.data.cameras.new("top")
    cam.type = "ORTHO"
    cam.ortho_scale = size[0]
    eye = bpy.data.objects.new("top", cam)
    eye.location = (0, CENTER.y, 60)
    scene.collection.objects.link(eye)
    scene.camera = eye
    scene.render.resolution_x, scene.render.resolution_y = 4096, round(4096 * size[1] / size[0])
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = -0.15
    scene.render.image_settings.file_format = "WEBP"
    scene.render.image_settings.quality = 92
    scene.render.filepath = f"{OUT}/textures/ground.webp"
    scene.cycles.use_denoising = True
    bpy.ops.render.render(write_still=True)
    for obj in scene.collection.objects:
        obj.visible_camera = True
    # 書き出すのは、上の面だけ
    verts, faces, uvs = [], [], []
    for obj in ground:
        if obj.data.materials[0].name not in (PAVING.name, ASPHALT.name):
            continue
        for poly in obj.data.polygons:
            if poly.normal.z < 0.9:
                continue
            start = len(verts)
            for i in poly.vertices:
                co = obj.data.vertices[i].co
                verts.append(co.copy())
                uvs.append(((co.x - low[0]) / size[0], (co.y - low[1]) / size[1]))
            faces.append(tuple(range(start, len(verts))))
    mesh = bpy.data.meshes.new("ground")
    mesh.from_pydata(verts, [], faces)
    layer = mesh.uv_layers.new(name="light")
    layer.data.foreach_set("uv", np.array([uvs[l.vertex_index] for l in mesh.loops], dtype=np.float32).ravel())
    obj = bpy.data.objects.new("ground", mesh)
    scene.collection.objects.link(obj)
    return obj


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
    add_wires()
    for obj in cars:  # 静止画では、車に色の絵を貼る
        mat = bpy.data.materials.new("c")
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(f"{ASSETS}/cars.jpg", check_existing=True)
        bsdf = next(b for b in mat.node_tree.nodes if b.type == "BSDF_PRINCIPLED")
        mat.node_tree.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
        obj.data.materials[0] = mat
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
bpy.ops.object.select_all(action="DESELECT")
for obj in cars:
    obj.data.attributes.active_color = obj.data.color_attributes.new("Color", "FLOAT_COLOR", "POINT")
    obj.select_set(True)
bpy.context.view_layer.objects.active = cars[0]
bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, target="VERTEX_COLORS")
for obj in cars:
    attr = obj.data.color_attributes["Color"]
    light = np.empty(len(attr.data) * 4, dtype=np.float32)
    attr.data.foreach_get("color", light)
    light = light.reshape(-1, 4)
    light[:, :3] = light[:, :3] / (1 + np.maximum(light[:, :3] - 0.8, 0) * 0.9) * np.array(obj["paint"]).reshape(-1, 3)
    light[:, 3] = 1
    attr.data.foreach_set("color", light.ravel())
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
out.save(quality=95)

# 書き出すのは、焼いた絵の UV と形だけ
for name in [layer.name for layer in street.data.uv_layers if layer.name != "light"]:
    street.data.uv_layers.remove(street.data.uv_layers[name])
street.data.materials.clear()
street.data.materials.append(bpy.data.materials.new("street"))
for p in street.data.polygons:
    p.material_index = 0
bpy.ops.object.select_all(action="DESELECT")
for obj in cars:
    obj.select_set(True)
bpy.context.view_layer.objects.active = cars[0]
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
bpy.ops.object.join()
cars[0].name = "cars"
lines = add_wires()
sign_sheet()
bpy.ops.object.select_all(action="DESELECT")
for obj in signs:
    obj.select_set(True)
bpy.context.view_layer.objects.active = signs[0]
bpy.ops.object.join()
signs[0].name = "signs"
boards = join_logos()
for obj in ground:
    obj.hide_select = False
floor = bake_ground()
bpy.ops.object.select_all(action="DESELECT")
for obj in (street, cars[0], lines, signs[0], boards, floor):
    obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=f"{OUT}/city.glb", export_format="GLB", use_selection=True, export_materials="NONE",
                          export_vertex_color="ACTIVE", export_active_vertex_color_when_no_material=True,
                          export_normals=False, export_lights=False, export_cameras=False)
print("DONE", len(street.data.polygons))
