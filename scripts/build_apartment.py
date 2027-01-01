"""ワンルーム（5.92 x 3.17 m、風呂なし）を作り、静止画か、陰影を焼いた glb を書き出す。

blender -b --factory-startup -P scripts/build_apartment.py -- 素材のフォルダー 出力先 render [カメラ名 ...]
blender -b --factory-startup -P scripts/build_apartment.py -- 素材のフォルダー 出力先 bake

素材は scripts/fetch_apartment.ps1 で取得する（すべて Poly Haven の CC0）。
寸法は間取り図の座標で書く: x は玄関（0）から窓（5.92）、y はトイレ側の壁（0）から机側の壁（3.17）、z は高さ。
Blender では (x, -y, z)、glTF（three.js）では (x, z, y) になり、どちらも左右は反転しない。
"""
import base64
import hashlib
import math
import os
import random
import sys
import time

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, noise

ARGS = sys.argv[sys.argv.index("--") + 1:]
ASSETS, OUT, MODE = os.path.abspath(ARGS[0]), os.path.abspath(ARGS[1]), ARGS[2]
SIZE = 4096
SCALE = 4.0  # 焼いた明るさを割る値。build_room.py と同じ

W, D, H = 5.92, 3.17, 2.4
ENTRY, ROOM = 1.24, 2.13  # トイレと収納の左面、居室の左面
WC, CLOSET = 1.34, 2.36  # 通路の両側の壁
BEAM_X, BEAM_Z = 5.72, 2.0
WIN = (1.06, 2.09, 0.9, 1.92)  # 窓の y0, y1, z0, z1
DOOR = (1.43, 2.27, 0.0, 2.0)

random.seed(4)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---- 質感 ----------------------------------------------------------------
# 名前: (写真素材, 平均色, 粗さ, 1枚の大きさ m, 凹凸の強さ)
TEXTURED = {
    "floor": ("laminate_floor_02", (0.31, 0.172, 0.078), None, 2.0, 0.6),
    "wallpaper": ("plastered_wall", (0.80, 0.775, 0.73), 0.85, 0.9, 0.35),
    "ceiling": ("plastered_wall", (0.82, 0.81, 0.78), 0.9, 0.9, 0.3),
    "ash": ("ash_veneer", (0.62, 0.45, 0.29), 0.5, 1.2, 0.5),
    "doorwood": ("ash_veneer", (0.42, 0.27, 0.16), 0.45, 1.6, 0.5),
    "whitewood": ("ash_veneer", (0.70, 0.635, 0.52), 0.42, 1.4, 0.4),
    "doorframe": ("ash_veneer", (0.20, 0.115, 0.065), 0.45, 1.6, 0.5),
    "skirting": ("ash_veneer", (0.56, 0.37, 0.215), 0.45, 1.2, 0.4),
    "duvet": ("rough_linen", (0.74, 0.72, 0.68), 0.95, 0.5, 0.8),
    "sheet": ("cotton_jersey", (0.80, 0.79, 0.77), 0.95, 0.4, 0.5),
    "curtain": ("rough_linen", (0.63, 0.56, 0.47), 0.95, 0.5, 0.8),
    "tissue": ("cotton_jersey", (0.86, 0.85, 0.83), 0.95, 0.12, 0.7),
    "chair_seat": ("hessian_380", (0.36, 0.28, 0.205), 0.95, 0.27, 1.0),
    "chair_back": ("hessian_380", (0.50, 0.41, 0.255), 0.95, 0.27, 1.0),
}
# 名前: (色, 粗さ, 金属, 発光)
PLAIN = {
    "white": ((0.80, 0.80, 0.78), 0.45, 0, 0),
    "purewhite": ((0.91, 0.93, 0.97), 0.35, 0, 0),  # 灯りが黄色いので、わずかに青くして真っ白に見せる
    "plastic": ((0.78, 0.78, 0.76), 0.3, 0, 0),
    "porcelain": ((0.85, 0.85, 0.84), 0.08, 0, 0),
    "chair_white": ((0.84, 0.85, 0.86), 0.38, 0, 0),
    "chair_pad": ((0.50, 0.47, 0.44), 0.6, 0, 0),
    "handle": ((0.70, 0.645, 0.545), 0.4, 0, 0),
    "satin": ((0.74, 0.71, 0.65), 0.3, 1, 0),
    "device": ((0.86, 0.87, 0.87), 0.32, 0, 0),
    "device_cream": ((0.74, 0.72, 0.655), 0.35, 0, 0),
    "ac_white": ((0.89, 0.945, 1.0), 0.32, 0, 0),  # 灯りが黄色いので、青くして白に見せる
    "ac_line": ((0.33, 0.35, 0.37), 0.4, 0, 0),
    "ac_eye": ((0.010, 0.010, 0.012), 0.12, 0, 0),  # 受光部の窓
    "ac_sensor": ((0.34, 0.42, 0.53), 0.15, 0, 0),
    "washlet": ((0.84, 0.85, 0.86), 0.22, 0, 0),
    "panel": ((0.74, 0.76, 0.78), 0.35, 0, 0),
    "print": ((0.10, 0.11, 0.12), 0.5, 0, 0),
    "core": ((0.42, 0.33, 0.23), 0.9, 0, 0),
    "lamp_green": ((0.02, 0.62, 0.12), 0.3, 0, 0),
    "lamp_red": ((0.55, 0.10, 0.05), 0.4, 0, 0),
    "chrome": ((0.78, 0.78, 0.79), 0.07, 1, 0),
    "slot": ((0.012, 0.012, 0.013), 0.8, 0, 0),
    "lamp_base": ((0.30, 0.31, 0.32), 0.5, 0, 0),
    "shade": ((0.20, 0.19, 0.17), 0.6, 0, 0),
    "nickel": ((0.56, 0.52, 0.45), 0.36, 1, 0),
    "inox": ((0.66, 0.65, 0.63), 0.27, 1, 0),
    "earth": ((0.03, 0.30, 0.07), 0.45, 0, 0),
    "dark": ((0.025, 0.025, 0.028), 0.45, 0, 0),
    "steel": ((0.62, 0.62, 0.63), 0.28, 1, 0),
    "alumi": ((0.55, 0.55, 0.56), 0.4, 1, 0),
    "paper": ((0.78, 0.75, 0.68), 0.9, 0, 0),
    "glow_lamp": ((1.0, 0.93, 0.82), 0.5, 0, 5.0),
}


def tinted(name):
    """写真素材の濃淡を残して、平均色を合わせた絵を作る。"""
    source, color, *_ = TEXTURED[name]
    src = bpy.data.images.load(f"{ASSETS}/textures/{source}_Diffuse.jpg")
    w, h = src.size
    px = np.empty(w * h * 4, dtype=np.float32)
    src.pixels.foreach_get(px)
    rgb = px.reshape(-1, 4)[:, :3]
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    if source in ("laminate_floor_02", "ash_veneer"):
        linear = linear / linear.mean(0)
    else:  # 布と壁は、元の色味を捨てて濃淡だけ使う
        grey = linear.mean(1, keepdims=True)
        linear = np.repeat(grey / grey.mean(), 3, 1)
        if source == "plastered_wall":
            linear = 1 + (linear - 1) * 0.35
        if source == "hessian_380":  # 大きなむらと染みを除いて、織り目だけを少し強める
            detail = linear[:, 0].reshape(h, w)
            far = np.hypot(np.fft.fftfreq(h)[:, None] * h, np.fft.rfftfreq(w)[None] * w)
            broad = np.fft.irfft2(np.fft.rfft2(detail) * np.exp(-(far / 14) ** 2), (h, w))
            linear = np.repeat(np.clip(1 + (detail / broad - 1) * 1.35, 0.62, 1.45).reshape(-1, 1), 3, 1)
    linear = np.clip(linear * np.array(color), 0, 1)
    rgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    out = bpy.data.images.new(f"{name}_color", w, h)
    out.pixels.foreach_set(np.hstack([rgb, np.ones((w * h, 1))]).astype(np.float32).ravel())
    out.pack()
    bpy.data.images.remove(src)
    return out


def material(name):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    if name in PLAIN:
        color, rough, metal, glow = PLAIN[name]
        bsdf.inputs["Base Color"].default_value = (*color, 1)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if glow:
            bsdf.inputs["Emission Color"].default_value = (*color, 1)
            # 下を向いた面ほど明るい。乳白のカバーは、中央が明るく縁が少し落ちる
            facing, split = nodes.new("ShaderNodeNewGeometry"), nodes.new("ShaderNodeSeparateXYZ")
            power = nodes.new("ShaderNodeMapRange")
            links.new(facing.outputs["Normal"], split.inputs[0])
            links.new(split.outputs["Z"], power.inputs[0])
            for slot, value in zip((1, 2, 3, 4), (0.0, -1.0, glow * 0.2, glow)):
                power.inputs[slot].default_value = value
            links.new(power.outputs[0], bsdf.inputs["Emission Strength"])
        return mat
    source, _, rough, _, bump = TEXTURED[name]

    def image(img, data=False):
        node = nodes.new("ShaderNodeTexImage")
        node.image = img
        if data:
            img.colorspace_settings.name = "Non-Color"
        return node

    def load(kind):
        return bpy.data.images.load(f"{ASSETS}/textures/{source}_{kind}.jpg", check_existing=True)

    links.new(image(tinted(name)).outputs["Color"], bsdf.inputs["Base Color"])
    normal = nodes.new("ShaderNodeNormalMap")
    normal.inputs["Strength"].default_value = bump
    links.new(image(load("nor_gl"), True).outputs["Color"], normal.inputs["Color"])
    links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])
    if rough is None:
        links.new(image(load("Rough"), True).outputs["Color"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = rough
    return mat


# ---- 形 ------------------------------------------------------------------
part = "room"  # 扉のように、あとで動かす物は名前を分ける


def add(bm, mat, smooth=False, uv=None):
    if all(e.is_manifold for e in bm.edges) and bm.calc_volume(signed=True) < 0:  # 裏返った立体は、焼くと真っ黒になる
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        print("FLIP", mat, len(bm.faces))
    mesh = bpy.data.meshes.new(mat)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material(mat))
    for p in mesh.polygons:
        p.use_smooth = smooth
    obj = bpy.data.objects.new(mat, mesh)
    obj["part"] = part
    scene.collection.objects.link(obj)
    layer = mesh.uv_layers.new(name="map") if not mesh.uv_layers else mesh.uv_layers[0]
    if uv is None:
        project(mesh, layer, TEXTURED[mat][3] if mat in TEXTURED else 1.0, mat)
    return obj


def project(mesh, layer, size, mat):
    """箱型の投影。木目（絵の横）は長い辺に合わせる。"""
    co = np.array([v.co for v in mesh.vertices])
    extent = co.max(0) - co.min(0)
    shift = Vector((random.random(), random.random())) if mat in ("ash", "doorwood", "doorframe", "whitewood", "skirting") else Vector((0, 0))
    for poly in mesh.polygons:
        axis = max(range(3), key=lambda i: abs(poly.normal[i]))
        u, v = [i for i in range(3) if i != axis]
        if mat in ("ash", "doorwood", "doorframe", "whitewood", "skirting", "floor") and extent[v] > extent[u]:
            u, v = v, u
        for li in poly.loop_indices:
            p = mesh.vertices[mesh.loops[li].vertex_index].co
            across = size * 0.6 if mat == "floor" else size  # 床板は幅 25 cm の絵を 15 cm に詰める
            layer.data[li].uv = Vector((p[u] / size, p[v] / across)) + shift


def box(mat, x0, x1, y0, y1, z0, z1, bevel=0.0, rot=None, segments=3):
    """間取り図の座標の箱。rot は (軸, 角度) で、中心のまわりに回す。"""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=(x1 - x0, y1 - y0, z1 - z0), verts=bm.verts)
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=segments, affect="EDGES", profile=0.5)
    if rot:
        bmesh.ops.rotate(bm, matrix=Matrix.Rotation(rot[1], 3, rot[0]), verts=bm.verts)
    bmesh.ops.translate(bm, vec=((x0 + x1) / 2, -(y0 + y1) / 2, (z0 + z1) / 2), verts=bm.verts)
    obj = add(bm, mat, bevel > 0)
    for p in obj.data.polygons:
        if p.area > 4 * bevel * bevel and max(abs(c) for c in p.normal) > 0.999:
            p.use_smooth = False
    return obj


def lathe(mat, x, y, profile, segments=40, stretch=1.0):
    """(半径, 高さ) の並びを回す。stretch は x 方向の伸び。"""
    bm = bmesh.new()
    rings = [[bm.verts.new((x + r * math.cos(a) * stretch, -y + r * math.sin(a), z))
              for a in (i * math.tau / segments for i in range(segments))] for r, z in profile]
    for low, high in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((low[i], low[j], high[j], high[i]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return add(bm, mat, True)


def rod(mat, a, b, radius, sides=12):
    """a から b への丸棒。"""
    a, b = Vector((a[0], -a[1], a[2])), Vector((b[0], -b[1], b[2]))
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=radius, radius2=radius, depth=(b - a).length)
    turn = (b - a).to_track_quat("Z", "Y").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=Matrix.Translation((a + b) / 2) @ turn, verts=bm.verts)
    obj = add(bm, mat, True)
    for p in obj.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    return obj


def sheet(mat, nx, ny, at):
    """at(u, v) が間取り図の座標を返す、布のような面。"""
    bm = bmesh.new()
    layer = bm.loops.layers.uv.new("map")
    grid = [[bm.verts.new((lambda p: (p[0], -p[1], p[2]))(at(i / nx, j / ny))) for i in range(nx + 1)]
            for j in range(ny + 1)]
    lu = sum((grid[0][i + 1].co - grid[0][i].co).length for i in range(nx))
    lv = sum((grid[j + 1][0].co - grid[j][0].co).length for j in range(ny))
    size = TEXTURED[mat][3]
    for j in range(ny):
        for i in range(nx):
            corners = ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))
            face = bm.faces.new([grid[b][a] for a, b in corners])
            for loop, (a, b) in zip(face.loops, corners):
                loop[layer].uv = (a / nx * lu / size, b / ny * lv / size)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return add(bm, mat, True, uv="given")


def apply(obj):
    """モディファイアを形に焼き込む。"""
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    obj.modifiers.clear()
    obj.data = mesh
    for p in mesh.polygons:
        p.use_smooth = True
    return obj


origin = (0.0, 0.0)


def sweep(mat, points, radii, sides=16, smooth=6):
    """点（x, y, 高さ。origin から測る）をなめらかにつないだ線に沿う管。radii は点ごとの (横, 縦) の半径。"""
    pts = [Vector(q) for q in points]
    line, size = [], []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        for k in range(smooth + (i == len(pts) - 2)):
            t = k / smooth
            line.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
            size.append([radii[i][n] * (1 - t) + radii[i + 1][n] * t for n in (0, 1)])
    line = [Vector((origin[0] + q.x, -(origin[1] + q.y), q.z)) for q in line]
    bm = bmesh.new()
    rings, side = [], None
    for i, q in enumerate(line):
        along = (line[min(i + 1, len(line) - 1)] - line[max(i - 1, 0)]).normalized()
        if side is None:
            side = along.cross(Vector((0, 0, 1)) if abs(along.z) < 0.9 else Vector((0, 1, 0)))
        side = (side - along * side.dot(along)).normalized()
        up = side.cross(along)
        rings.append([bm.verts.new(q + side * math.cos(a) * size[i][0] + up * math.sin(a) * size[i][1])
                      for a in (k * math.tau / sides for k in range(sides))])
    for low, high in zip(rings, rings[1:]):
        for i in range(sides):
            bm.faces.new((low[i], low[(i + 1) % sides], high[(i + 1) % sides], high[i]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return add(bm, mat, True)


# 壁や扉に付ける物は、正面から見た (右, 上, 手前) で書く
FACES = {"x+": ((0, -1), (1, 0)), "x-": ((0, 1), (-1, 0)), "y+": ((1, 0), (0, 1)), "y-": ((-1, 0), (0, -1))}


def on(face, o, r, u, n):
    right, out = FACES[face]
    return o[0] + right[0] * r + out[0] * n, o[1] + right[1] * r + out[1] * n, o[2] + u


def face_box(mat, face, o, r0, r1, u0, u1, n0, n1, bevel=0.0):
    a, b = on(face, o, r0, u0, n0), on(face, o, r1, u1, n1)
    (x0, x1), (y0, y1), (z0, z1) = (sorted(q) for q in zip(a, b))
    return box(mat, x0, x1, y0, y1, z0, z1, bevel, segments=2)


def crisp(obj, angle=35):
    """丸みはなめらかに、角は角のままにする。"""
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.set_sharp_from_angle(angle=math.radians(angle))
    return obj


def slab(mat, face, o, w, h, radius, layers, r=0.0, u=0.0):
    """角の丸い板。layers は (縁からの引っ込み, 手前への高さ) の並び。"""
    bm = bmesh.new()
    rings = []
    for inset, n in layers:
        c = max(radius - inset, 0.0003)
        a, b = w / 2 - inset - c, h / 2 - inset - c
        ring = []
        for q, (sr, su) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            for k in range(7):
                t = (q + k / 6) * math.pi / 2
                x, y, z = on(face, o, r + sr * a + c * math.cos(t), u + su * b + c * math.sin(t), n)
                ring.append(bm.verts.new((x, -y, z)))
        rings.append(ring)
    for low, high in zip(rings, rings[1:]):
        for i in range(len(low)):
            j = (i + 1) % len(low)
            bm.faces.new((low[i], low[j], high[j], high[i]))
    bm.faces.new(rings[-1])
    bm.faces.new(rings[0][::-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return crisp(add(bm, mat))


def cable(mat, face, o, points, radii):
    return sweep(mat, [on(face, o, *q) for q in points], [(r, r) for r in radii], 12)


def extrude(mat, profile, y0, y1):
    """(x, z) の輪郭を y に沿って押し出す。"""
    bm = bmesh.new()
    a, b = ([bm.verts.new((x, -y, z)) for x, z in profile] for y in (y0, y1))
    for i in range(len(a)):
        j = (i + 1) % len(a)
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return crisp(add(bm, mat), 30)


def loft(mat, face, o, rings, angle=35, closed=False):
    """正面から見た (右, 上, 手前) の輪を順につないで、両端をふさぐ。closed なら、ふさがずに最後を最初へつなぐ。"""
    bm = bmesh.new()
    rows = []
    for ring in rings:
        row = []
        for q in ring:
            x, y, z = on(face, o, *q)
            row.append(bm.verts.new((x, -y, z)))
        rows.append(row)
    for low, high in zip(rows, rows[1:] + rows[:1] if closed else rows[1:]):
        for i in range(len(low)):
            j = (i + 1) % len(low)
            bm.faces.new((low[i], low[j], high[j], high[i]))
    if not closed:
        bm.faces.new(rows[0][::-1])
        bm.faces.new(rows[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return crisp(add(bm, mat), angle)


def prism(mat, face, o, outline, back, front):
    """(右, 上) の輪郭の板。back は奥の位置で、上下で変えるなら u の関数。"""
    deep = back if callable(back) else lambda u: back
    return loft(mat, face, o, [[(r, u, deep(u)) for r, u in outline], [(r, u, front) for r, u in outline]])


def spin(mat, face, o, axis, profile, r=0.0, u=0.0, n=0.0, sides=48):
    """(半径, 軸の位置) の並びを回す。axis は n（手前へ）、r（右へ）。"""
    turn = [(math.cos(t), math.sin(t)) for t in (i * math.tau / sides for i in range(sides))]
    if axis == "n":
        return loft(mat, face, o, [[(r + q * c, u + q * s, n + at) for c, s in turn] for q, at in profile])
    return loft(mat, face, o, [[(r + at, u + q * c, n + q * s) for c, s in turn] for q, at in profile])


def rounded(corners, radius, k=5):
    """角を丸めた輪郭。"""
    out = []
    for i, q in enumerate(corners):
        q = Vector(q)
        a, b = Vector(corners[i - 1]) - q, Vector(corners[(i + 1) % len(corners)]) - q
        d = min(radius, a.length * 0.45, b.length * 0.45)
        p0, p1 = q + a.normalized() * d, q + b.normalized() * d
        for j in range(k + 1):
            t = j / k
            out.append(tuple(p0 * (1 - t) ** 2 + q * 2 * t * (1 - t) + p1 * t * t))
    return out


def carve(obj, *cutters, angle=20):
    """obj から cutters の形を彫り抜く。"""
    for cut in cutters:
        hole = obj.modifiers.new("b", "BOOLEAN")
        hole.operation, hole.solver, hole.object = "DIFFERENCE", "EXACT", cut
        bpy.context.view_layer.update()
        apply(obj)
        bpy.data.objects.remove(cut)
    return crisp(obj, angle)


def light(kind, at, power, color, size, rot=(0, 0, 0)):
    data = bpy.data.lights.new("l", kind)
    data.energy, data.color = power, color
    if kind == "AREA":
        data.shape, data.size = "DISK", size
    elif kind == "SUN":
        data.angle = size
    else:
        data.shadow_soft_size = size
    obj = bpy.data.objects.new("l", data)
    obj.location = (at[0], -at[1], at[2])
    obj.rotation_euler = rot
    scene.collection.objects.link(obj)
    return obj


# ---- 建物 ----------------------------------------------------------------
T = 0.12  # 外壁の厚み


def wall_x(x0, x1, y0, y1, hole=None):
    """y に沿う壁。hole = (y0, y1, z0, z1) を開ける。"""
    if not hole:
        return box("wallpaper", x0, x1, y0, y1, 0, H)
    a, b, c, d = hole
    box("wallpaper", x0, x1, y0, a, 0, H)
    box("wallpaper", x0, x1, b, y1, 0, H)
    box("wallpaper", x0, x1, a, b, d, H)
    if c > 0:
        box("wallpaper", x0, x1, a, b, 0, c)


def wall_y(y0, y1, x0, x1, hole=None):
    """x に沿う壁。hole = (x0, x1, 高さ) を開ける。"""
    if not hole:
        return box("wallpaper", x0, x1, y0, y1, 0, H)
    a, b, h = hole
    box("wallpaper", x0, a, y0, y1, 0, H)
    box("wallpaper", b, x1, y0, y1, 0, H)
    box("wallpaper", a, b, y0, y1, h, H)


box("floor", -T, W + T, -T, D + T, -0.1, 0)
box("ceiling", 0, W, 0, D, H, H + 0.1)
wall_x(-T, 0, -T, D + T, DOOR)
wall_x(W, W + T, -T, D + T, WIN)
wall_y(-T, 0, 0, W)
wall_y(D, D + T, 0, W)
box("wallpaper", BEAM_X, W, 0, 2.88, BEAM_Z, H)  # 梁
box("wallpaper", 5.19, W, 2.88, D, 0, H)  # 柱
P = 0.06  # 間仕切りの厚み
WC_DOOR, CL_DOOR = (1.37, 1.99, 1.98), (1.325, 2.045, 1.98)
wall_x(ENTRY, ENTRY + P, 0, WC)
wall_x(ROOM - P, ROOM, 0, WC)
wall_y(WC - P, WC, ENTRY + P, ROOM - P, WC_DOOR)
wall_x(ENTRY, ENTRY + P, CLOSET, D)
wall_x(ROOM - P, ROOM, CLOSET, D)
wall_y(CLOSET, CLOSET + P, ENTRY + P, ROOM - P, CL_DOOR)


skirts = 0


def skirt(x0, x1, y0, y1):
    """木の巾木。上から 1/3 に溝がある。"""
    global skirts
    skirts += 1
    dx, dy = (1, 0) if x1 - x0 < y1 - y0 else (0, 1)
    up = skirts % 7 * 0.0002  # 部屋の角で重なる上の面を、そろえない
    for mat, z0, z1, inset, bevel in (("skirting", 0, 0.045, 0, 0.0012), ("doorframe", 0.044, 0.049, 0.0035, 0), ("skirting", 0.048, 0.072, 0.0005, 0.0025)):
        box(mat, x0 + dx * inset, x1 - dx * inset, y0 + dy * inset, y1 - dy * inset, z0, z1 + up, bevel, segments=2)


s = 0.011
skirt(ROOM, W, 0, s), skirt(ROOM, 5.19, D - s, D), skirt(W - s, W, 0, 2.88)
skirt(5.19, W, 2.88 - s, 2.88), skirt(5.19 - s, 5.19, 2.88 - s, D)
skirt(ROOM, ROOM + s, 0, WC), skirt(ROOM, ROOM + s, CLOSET, D)
skirt(0, ENTRY, 0, s), skirt(0, ENTRY, D - s, D), skirt(0, s, 0, DOOR[0] - 0.04), skirt(0, s, DOOR[1] + 0.04, D)
skirt(ENTRY - s, ENTRY, 0, WC), skirt(ENTRY - s, ENTRY, CLOSET, D)
for x0, x1 in ((ENTRY - s, WC_DOOR[0] - 0.04), (WC_DOOR[1] + 0.04, ROOM + s)):
    skirt(x0, x1, WC, WC + s), skirt(x0, x1, CLOSET - s, CLOSET)


def lever(face, o, along, lock=False):
    """丸い座から首が出て、太さの変わらない丸棒が T 字に付くレバー。along は伸びる向き（右が 1）。"""
    R = 0.0095
    spin("nickel", face, o, "n", [(0.0250, -0.002), (0.0250, 0.0066), (0.0246, 0.0078), (0.0236, 0.0086), (0.0222, 0.0089)], sides=64)
    spin("nickel", face, o, "n", [(R, 0.008), (R, 0.048)])
    ends = [(R - 0.0006, -0.0115), (R, -0.0109), (R, 0.1184), (R - 0.0006, 0.1190)]
    spin("nickel", face, o, "r", [(q, along * at) for q, at in ends], n=0.048)
    if not lock:
        return
    # サムターン。円錐台の前に細い溝の輪があり、中央の円盤から平たいつまみが出る
    u = 0.085
    spin("inox", face, o, "n", [(0.0250, -0.002), (0.0250, 0.0020), (0.0244, 0.0034), (0.0196, 0.0178), (0.0188, 0.0188), (0.0178, 0.0192),
                                (0.0172, 0.0190), (0.0172, 0.0170)], u=u, sides=64)
    spin("dark", face, o, "n", [(0.0173, 0.0160), (0.0173, 0.0176)], u=u, sides=64)
    spin("inox", face, o, "n", [(0.0165, 0.0165), (0.0165, 0.0186), (0.0162, 0.0189)], u=u, sides=64)
    spin("dark", face, o, "n", [(0.0084, 0.0180), (0.0084, 0.01895)], u=u)
    spin("inox", face, o, "n", [(0.0080, 0.0180), (0.0080, 0.0196), (0.0076, 0.0200)], u=u)
    face_box("inox", face, o, -0.0150, 0.0150, u - 0.0023, u + 0.0023, 0.0195, 0.0365, 0.0007)


def room_door(name, hole, wall0, wall1, front, handle_right=None):
    """通路に向いた扉と枠。front は通路側の向き。handle_right が無ければ、取っ手の無い2枚扉にする。"""
    global part
    x0, x1, h = hole
    for a, b in ((x0 - 0.035, x0 + 0.012), (x1 - 0.012, x1 + 0.035)):
        box("doorframe", a, b, wall0 - 0.008, wall1 + 0.008, 0, h + 0.035, 0.002, segments=1)
    box("doorframe", x0 + 0.012, x1 - 0.012, wall0 - 0.008, wall1 + 0.008, h - 0.012, h + 0.035, 0.002, segments=1)
    face = wall1 if front > 0 else wall0
    a, b = sorted((face - front * 0.038, face - front * 0.050))  # 戸当たり。扉の上と横のすき間をふさぐ
    box("doorframe", x0 + 0.012, x1 - 0.012, a, b, h - 0.028, h - 0.012)
    for c, d in ((x0 + 0.012, x0 + 0.024), (x1 - 0.024, x1 - 0.012)):
        box("doorframe", c, d, a, b, 0, h - 0.028)
    part = name
    a, b = sorted((face - front * 0.004, face - front * 0.037))
    if handle_right is None:
        middle = (x0 + x1) / 2
        for side, c, d in (("left", x0 + 0.016, middle - 0.003), ("right", middle + 0.003, x1 - 0.016)):
            part = f"{name}_{side}"
            box("doorwood", c, d, a, b, 0.008, h - 0.016, 0.002, segments=1)
        part = "room"
        return
    box("doorwood", x0 + 0.015, x1 - 0.015, a, b, 0.008, h - 0.016, 0.002, segments=1)
    x = x1 - 0.07 if handle_right else x0 + 0.07
    along = -1 if handle_right else 1
    lever("y+", (x, b, 0.92), along)
    lever("y-", (x, a, 0.92), -along)
    part = "room"


room_door("door_toilet", WC_DOOR, WC - P, WC, 1, True)
room_door("door_closet", CL_DOOR, CLOSET, CLOSET + P, -1)

# 玄関ドア（x = 0 の壁の中）
y0, y1, _, h = DOOR
for a, b in ((y0 - 0.03, y0 + 0.02), (y1 - 0.02, y1 + 0.03)):
    box("doorframe", -T, 0.01, a, b, 0, h + 0.03, 0.002, segments=1)
box("doorframe", -T, 0.01, y0 + 0.02, y1 - 0.02, h - 0.02, h + 0.03, 0.002, segments=1)
box("doorframe", -0.075, -0.061, y0 + 0.02, y1 - 0.02, h - 0.036, h - 0.02)
for a, b in ((y0 + 0.02, y0 + 0.034), (y1 - 0.034, y1 - 0.02)):
    box("doorframe", -0.075, -0.061, a, b, 0, h - 0.036)
part = "door_entry"
box("doorwood", -0.06, -0.018, y0 + 0.023, y1 - 0.023, 0.008, h - 0.023, 0.002, segments=1)
lever("x+", (-0.018, y1 - 0.085, 0.90), 1, lock=True)
part = "room"

# 窓。アルミの引き違い
y0, y1, z0, z1 = WIN
fx = W + 0.05
for a, b, c, d in ((y0, y1, z0, z0 + 0.03), (y0, y1, z1 - 0.03, z1), (y0, y0 + 0.03, z0 + 0.03, z1 - 0.03), (y1 - 0.03, y1, z0 + 0.03, z1 - 0.03)):
    box("alumi", fx - 0.035, fx + 0.05, a, b, c, d, 0.002, segments=1)
mid = (y0 + y1) / 2
for a, b, x in ((y0 + 0.025, mid + 0.02, fx - 0.012), (mid - 0.02, y1 - 0.025, fx + 0.022)):
    for c, d, e, f in ((a, b, z0 + 0.025, z0 + 0.075), (a, b, z1 - 0.07, z1 - 0.025), (a, a + 0.04, z0 + 0.075, z1 - 0.07), (b - 0.04, b, z0 + 0.075, z1 - 0.07)):
        box("alumi", x - 0.013, x + 0.013, c, d, e, f, 0.002, segments=1)
box("alumi", fx - 0.04, fx - 0.022, mid - 0.015, mid + 0.015, 1.36, 1.44, 0.003)  # クレセント錠
box("white", W - 0.035, W + 0.02, y0 - 0.03, y1 + 0.03, z0 - 0.025, z0 + 0.002, 0.004)  # 窓台
for a, b, c, d in ((y0 - 0.025, y0 + 0.002, z0, z1 + 0.025), (y1 - 0.002, y1 + 0.025, z0, z1 + 0.025), (y0 + 0.002, y1 - 0.002, z1 - 0.002, z1 + 0.025)):
    box("white", W - 0.012, W + 0.02, a, b, c, d, 0.002, segments=1)

# カーテン。2枚を閉じて、窓台の少し下まで垂らす
rod("white", (5.82, 0.93, 1.972), (5.82, 2.22, 1.972), 0.011)
for y in (0.95, 2.20):
    rod("white", (5.82, y, 1.972), (5.92, y, 1.972), 0.007)


def curtain(a, b, seed, hem):
    folds = 8

    def at(u, v):
        v = 1 - v  # 0 が上
        swing = math.sin(u * folds * math.tau + 0.5 * math.sin(u * 9 + seed))
        depth = 0.030 + 0.012 * v + 0.008 * noise.noise((u * 5, v * 2, seed))
        y = a + (b - a) * (u + 0.018 * math.cos(u * folds * 2 * math.tau)) + 0.02 * v * noise.noise((u * 3, v * 1.5, seed + 9))
        return 5.82 + depth * swing + 0.008 * v * noise.noise((u * 7, v * 3, seed)), y, 1.957 - v * (1.957 - hem)
    obj = sheet("curtain", 200, 18, at)
    obj.modifiers.new("s", "SOLIDIFY").thickness = 0.002
    bpy.context.view_layer.update()
    apply(obj)


curtain(0.95, 1.59, 1.0, 0.74)
curtain(1.56, 2.20, 5.0, 0.74)

# エアコン。幅 799 x 高さ 295 x 奥行 225（三菱 MSZ-GV2225）。正面の形は、製品写真の画素の位置をそのまま寸法に直した
ay0, ay1 = 0.16, 0.959
AC = (BEAM_X, ay0, 2.052)
LOWER = [(0.0, 0.158), (0.0057, 0.166), (0.0126, 0.1735), (0.0300, 0.190), (0.0492, 0.2075), (0.0620, 0.2180), (0.0686, 0.2220)]  # 折れた下の面の (高さ, 奥行)
ENDS = [(0.0, 0.031), (0.0057, 0.0140), (0.0126, 0.0098), (0.0492, 0.0022), (0.0686, 0.0)]  # 両端の (高さ, 内への入り)


def ac_r(x):
    return (x - 29) / 732 * 0.799


def ac_u(y):
    return (293 - y) / 258 * 0.295


def along_(table, u):
    return float(np.interp(u, *zip(*table)))


def ac_body(mat, rows, corner=0.016):
    """(高さ, 両端の入り, 奥行) を積む。前の縦の角は丸い。"""
    rings = []
    for u, e, n in rows:
        a, b = e, 0.799 - e
        bend = [(corner * (1 - math.cos(t)), corner * (1 - math.sin(t))) for t in (k * math.pi / 20 for k in range(11))]
        rings.append([(a, u, 0.0)] + [(a + p, u, n - q) for p, q in bend] + [(b - p, u, n - q) for p, q in bend[::-1]] + [(b, u, 0.0)])
    loft(mat, "x-", AC, rings, 40)


def ac_patch(mat, top, bottom, lift):
    """下の面に沿う台形の板。top と bottom は写真での (高さ, 左, 右)。"""
    front, back = [], []
    for i in range(17):
        t = i / 16
        y, a, b = (p * (1 - t) + q * t for p, q in zip(top, bottom))
        u = ac_u(y)
        slope = (along_(LOWER, u + 0.002) - along_(LOWER, u - 0.002)) / 0.004
        k = lift / math.hypot(1, slope)
        n = along_(LOWER, u)
        front.append((ac_r(a), ac_r(b), u - slope * k, n + k))
        back.append((ac_r(a), ac_r(b), u, n - 0.003))
    loft(mat, "x-", AC, [[(row[side], row[2], row[3]) for row in front + back[::-1]] for side in (0, 1)], 25)


ac_body("ac_white", [(u, along_(ENDS, u), along_(LOWER, u)) for u in sorted({u for u, _ in LOWER + ENDS} | {0.002, 0.004, 0.02, 0.04})])
ac_body("ac_white", [(0.0686, 0, 0.2220), (0.0760, 0, 0.2232), (0.0860, 0, 0.2238), (ac_u(202) - 0.0025, 0, 0.2238), (ac_u(202) - 0.0008, 0.0006, 0.2231), (ac_u(202), 0.0020, 0.2215)])
ac_body("ac_line", [(ac_u(202) - 0.001, 0.0016, 0.2130), (ac_u(199.8) + 0.001, 0.0016, 0.2130)])
TOP = [(0.295 - 0.014 * (1 - math.sin(t)), 0.006 * (1 - math.cos(t)), 0.225 - 0.014 * (1 - math.cos(t))) for t in (k * math.pi / 20 for k in range(11))]  # 上の縁の丸み
ac_body("ac_white", [(ac_u(199.8), 0.0020, 0.2225), (ac_u(199.8) + 0.0008, 0.0006, 0.2242), (ac_u(199.8) + 0.0025, 0, 0.2250)] + TOP)
ac_patch("dark", (240.5, 68, 650.5), (289.5, 80.5, 640.5), 0.0006)
ac_patch("ac_white", (236, 651, 654.5), (289.5, 640.5, 644), 0.0016)
ac_patch("ac_white", (239, 72.5, 645.5), (284, 85, 636), 0.0036)
ac_patch("ac_eye", (239, 712, 742.5), (259, 709, 739.5), 0.0005)
for y, a, b in ((274, 711, 718), (278, 710, 721), (278, 728, 744), (285, 708, 719), (285, 722, 730)):
    ac_patch("ac_line", (y - 0.5, a, b), (y + 0.5, a, b), 0.0003)
for i in range(16):
    box("dark", 5.56 + i * 0.009, 5.564 + i * 0.009, ay0 + 0.03, ay1 - 0.03, 2.3455, 2.3472)

# コンセント。70 x 120 の板に 29 x 70 の器具。穴と段は、製品写真の画素の位置をそのまま寸法に直した
FLAT = 0.0090  # 器具の面の、壁からの高さ


def socket_frame(mat, gap, face, o, radius, w, h, line):
    rim = [(0.0086 * (1 - math.cos(t)), 0.0018 + 0.0068 * math.sin(t)) for t in (k * math.pi / 24 for k in range(13))]
    cover = slab(mat, face, o, 0.070, 0.120, radius, [(0, 0)] + rim)
    a, b = w / 2 + line, h / 2 + line
    carve(cover, face_box(mat, face, o, -a, a, -b, b, 0.002, 0.02), angle=40)
    groove = face_box(gap, face, o, -a, a, -b, b, 0.0015, 0.0084)
    carve(groove, face_box(gap, face, o, -w / 2, w / 2, -h / 2, h / 2, 0.002, 0.02))
    return slab(mat, face, o, w, h, 0.0005, [(0, 0.002), (0, FLAT - 0.0002), (0.0002, FLAT)])


def double_outlet(face, o):
    """2 口のコンセント。左の穴が少し長く、穴の上に浅い肩の段がある。"""
    def at(points, drop=0.0):
        return [((x - 211) / 5.3e3, (348.5 - y - drop) / 5.3e3) for x, y in points]

    def hole(x0, x1, y0, y1):
        return at([(x0, y1), (x1, y1), (x1, y0), (x0, y0)])
    body = socket_frame("device", "slot", face, o, 0.0090, 0.0285, 0.0697, 0.0003)
    cuts, fills = [], []
    for drop in (0, 182):
        for outline in ([(150, 292), (150, 236), (153, 230), (158, 225), (165, 222), (175, 220.5), (200, 219.5), (203, 222), (203, 292)],
                        [(220, 292), (220, 222), (223, 219.5), (246, 220.5), (256, 222.5), (263, 226), (268, 231), (271, 238), (271, 292)]):
            shape = at(outline, drop)
            low, high = shape[0][1], max(u for _, u in shape)
            cuts.append(prism("device", face, o, shape, lambda u, a=low, b=high: FLAT + 0.00002 - 0.0006 * (u - a) / (b - a), FLAT + 0.003))
    for q in ((170.5, 182, 236, 281), (238.8, 250.3, 239.5, 277), (170.5, 182, 418, 462.5), (238.8, 250.3, 422, 459.5)):
        cuts.append(prism("device", face, o, hole(*q), 0.004, 0.013))
        fills.append(hole(*q))
    carve(body, *cuts)
    for outline in fills:
        prism("slot", face, o, outline, 0.003, FLAT - 0.0011)


def strain_relief(mat, face, o, top, n):
    """コードの付け根の蛇腹。中央の柱の左右に切れ目が並ぶ。"""
    wide, thick = (lambda d: 0.0076 - 0.0026 * d / 0.0235), (lambda d: 0.0060 - 0.0018 * d / 0.0235)
    rows = [(0.0, 1.0), (0.0022, 1.0)]
    for i in range(5):
        d = 0.0022 + i * 0.0036
        rows += [(d + 0.0003, 0.78), (d + 0.0014, 0.78), (d + 0.0017, 0.97), (d + 0.0021, 1.0), (d + 0.0032, 1.0), (d + 0.0036, 0.97)]
    rows += [(0.0235, 0.98), (0.0250, 0.90), (0.0256, 0.70)]
    turn = [i * math.tau / 32 for i in range(32)]
    loft(mat, face, o, [[(wide(d) * k * math.cos(t), top - d, n + thick(d) * k * math.sin(t)) for t in turn] for d, k in rows], 40)
    for side in (-1, 1):
        loft(mat, face, o, [[(r, top - d, n + side * thick(d) * k) for r, k in ((-0.0011, 0.3), (0.0011, 0.3), (0.0011, 0.97), (-0.0011, 0.97))] for d in (0.001, 0.0235)])


def plug(face, o, top, reach, route=None):
    """下へコードが出る L 字のプラグ。上と側面が平らな四角い塊で、手前の下がコードの付け根へすぼまる。"""
    rear = rounded([(-0.0128, top - 0.0110), (0.0128, top - 0.0110), (0.0128, top + 0.0110), (-0.0128, top + 0.0110)], 0.0045)
    front = [(-0.0074, -0.0135), (0.0074, -0.0135), (0.0082, -0.0098), (0.0100, -0.0072), (0.0125, -0.0052), (0.0125, 0.0110), (-0.0125, 0.0110), (-0.0125, -0.0052), (-0.0100, -0.0072), (-0.0082, -0.0098)]
    front = rounded([(r, top + u) for r, u in front], 0.0022, 5)

    def even(ring, count=180):  # 輪の点の数と始まりをそろえる
        pts = [Vector(q) - Vector((0, top)) for q in ring]
        angle = [math.atan2(q.y, q.x) % math.tau for q in pts]
        out = []
        for i in range(count):
            ray = Vector((math.cos(i * math.tau / count), math.sin(i * math.tau / count)))
            best = 0
            for a, b in zip(pts, pts[1:] + pts[:1]):
                edge = b - a
                det = ray.x * -edge.y + ray.y * edge.x
                if abs(det) > 1e-12:
                    k, m = (a.x * -edge.y + a.y * edge.x) / det, (ray.x * a.y - ray.y * a.x) / det
                    if k > 0 and -1e-6 <= m <= 1 + 1e-6:
                        best = max(best, k)
            out.append((ray.x * best, top + ray.y * best))
        return out
    rear, front = even(rear), even(front)

    def scaled(ring, k, n):
        return [(r * k, top + (u - top) * k, n) for r, u in ring]
    def between(t, n):
        return [(a * (1 - t) + c * t, b * (1 - t) + d * t, n) for (a, b), (c, d) in zip(rear, front)]
    loft("device", face, o, [scaled(rear, 0.94, 0.0122), scaled(rear, 0.985, 0.0126), scaled(rear, 1, 0.0134), scaled(rear, 1, 0.0190), between(0.25, 0.0205), between(0.75, 0.0225), between(1, 0.0240),
                             scaled(front, 1, 0.0330), scaled(front, 0.99, 0.0340), scaled(front, 0.965, 0.0348), scaled(front, 0.93, 0.0352)], 40)
    for side in (-1, 1):  # 側面の指掛け
        a, b = sorted((side * 0.0120, side * 0.0133))
        face_box("device", face, o, a, b, top - 0.0055, top + 0.0065, 0.0150, 0.0205, 0.0004)
    slab("device", face, o, 0.0104, 0.0118, 0.0006, [(0, 0.0345), (0, 0.03535), (0.00015, 0.0355)], u=top + 0.0015)  # 手前の四角い刻印
    for r in (-0.0064, 0.0064):
        face_box("satin", face, o, r - 0.0008, r + 0.0008, top - 0.0032, top + 0.0032, FLAT - 0.002, 0.0135)
    n = 0.0278
    strain_relief("device", face, o, top - 0.0125, n)
    low = top - 0.0370
    if route:  # 1 本にまとまった丸いコード
        cable("device", face, o, [(0, low + 0.002, n), *route], [0.0031] * (len(route) + 1))
        return
    for r, far in ((-0.0016, 0.0), (0.0016, 0.0032)):  # 平たい 2 本のコード
        cable("device", face, o, [(r, low, n), (r, -0.040, n + 0.001), (r * 0.6 + 0.004, -0.066 + far * 0.6, n + 0.003), (0.024, -0.084 + far, n + 0.006), (0.055, -0.0865 + far, n + 0.010), (reach + 0.01, -0.085 + far, n + 0.014)],
              [0.0017] * 6)


def aircon_outlet(face, o, reach):
    """エアコン専用の 100V 20A。差し込んだプラグと、ふたの下の端子につないだ緑のアース線。reach は本体までの距離。"""
    def at(points, mid=164):
        return [((x - mid) / 3.97e3, (257 - y) / 3.97e3) for x, y in points]
    body = socket_frame("device_cream", "shade", face, o, 0.0068, 0.0290, 0.0700, 0.0003)
    cuts = []
    for outline in ([(115, 207), (115, 166), (118, 158), (124, 153), (132, 151), (158, 150), (158, 207)], [(169, 207), (169, 150), (196, 151), (205, 153), (211, 159), (213, 168), (213, 207)],
                    [(115, 238), (115, 210), (213, 210), (213, 226), (210, 233), (204, 238)]):
        shape = at(outline)
        low, high = min(u for _, u in shape), max(u for _, u in shape)
        cuts.append(prism("device_cream", face, o, shape, lambda u, a=low, b=high: FLAT + 0.00002 - 0.0006 * (u - a) / (b - a), FLAT + 0.003))
    holes = [at([(113, 184.5), (134.5, 184.5), (134.5, 197), (143.5, 197), (143.5, 161), (134.5, 161), (134.5, 175), (113, 175)]),
             at([(185, 193), (194, 193), (194, 164), (185, 164)]),
             at([(153, 237), (175, 237)] + [(164 + 11 * math.cos(t), 226 - 11 * math.sin(t)) for t in (k * math.pi / 12 for k in range(13))])]
    cuts += [prism("device_cream", face, o, q, 0.004, 0.013) for q in holes]
    # 端子のふたの切り欠き。上ほど深い
    notch = at([(135.5, 393.5), (139, 367), (142, 364), (183, 364), (186, 367), (186, 393.5)], 160)
    low, high = notch[0][1], notch[2][1]
    cuts.append(prism("device_cream", face, o, notch, lambda u: FLAT - 0.0004 - 0.0040 * ((u - low) / (high - low)), FLAT + 0.003))
    carve(body, *cuts)
    for q in holes:
        prism("slot", face, o, q, 0.003, FLAT - 0.0011)
    prism("shade", face, o, at([(113, 393), (113, 311), (207, 311), (207, 313.5), (116, 313.5), (116, 393)], 160), FLAT - 0.001, FLAT + 0.00005)
    lid = prism("device_cream", face, o, at([(116, 394), (135.5, 394), (139, 367), (142, 364), (183, 364), (186, 367), (186, 394), (207, 394), (207, 313.5), (116, 313.5)], 160), FLAT - 0.001, FLAT + 0.0005)
    crisp(lid, 20)
    prism("shade", face, o, at([(141, 377), (184, 377), (184, 365), (141, 365)], 160), FLAT - 0.0045, FLAT - 0.0019)
    plug(face, o, 0.0197, reach)
    cable("earth", face, o, [(0.0005, -0.0285, 0.0074), (0.0005, -0.0345, 0.0105), (0.003, -0.0440, 0.0140), (0.018, -0.0600, 0.0165), (0.045, -0.0680, 0.0230), (reach + 0.01, -0.0690, 0.0300)], [0.0014] * 6)


aircon_outlet("x-", (BEAM_X, 0.066, 2.20), ay0 - 0.066)

# シーリング
cx, cy = (ROOM + W) / 2, D / 2
part = "ceiling_lamp"
# 直径 464 x 高さ 135（ホタルクス HLDZ06269A の公称）。灰色の台座、段のある側面、浅いドーム
crisp(lathe("lamp_base", cx, cy, [(0.001, H), (0.196, H), (0.196, H - 0.013), (0.186, H - 0.014)], 96))
side = [(0.186, 0.011), (0.200, 0.012), (0.209, 0.016), (0.2135, 0.0215), (0.2140, 0.0245), (0.2200, 0.0262), (0.2255, 0.0310), (0.2282, 0.0380), (0.2285, 0.0440),
        (0.2303, 0.0452), (0.2316, 0.0500), (0.2320, 0.0570), (0.2316, 0.0650), (0.2300, 0.0715), (0.2270, 0.0760)]
dome = [(0.2270 * math.cos(t), 0.0760 + 0.0590 * math.sin(t)) for t in (k * math.pi / 40 for k in range(1, 20))]
crisp(lathe("glow_lamp", cx, cy, [(r, H - d) for r, d in side + dome + [(0.0005, 0.1350)]], 96), 24)
lathe("glow_lamp", 0.62, 1.85, [(0.09, H), (0.09, H - 0.03), (0.075, H - 0.045), (0.001, H - 0.05)], 40)
lathe("glow_lamp", 1.685, 0.65, [(0.08, H), (0.08, H - 0.03), (0.065, H - 0.045), (0.001, H - 0.05)], 40)
part = "room"


def switch(face, o):
    """表示ランプの付いた大きな押しボタンのスイッチ。製品写真の画素の位置（1 mm = 3.36 画素）を寸法に直した。"""
    def at(x0, x1, y0, y1):
        return (x0 - 134) / 3.36e3, (x1 - 134) / 3.36e3, (213 - y1) / 3.36e3, (213 - y0) / 3.36e3
    socket_frame("device", "slot", face, o, 0.0090, 0.0440, 0.0940, 0.0003)
    top = FLAT + 0.0008
    for x0, x1, y0, y1 in ((61.5, 108.5, 58, 373), (110, 208, 58, 373)):  # 左の帯と、押す所
        face_box("device", face, o, *at(x0, x1, y0, y1), FLAT - 0.001, top, 0.0003)
    for y0, count in ((64, 22), (234, 23)):  # 横の筋
        for k in range(count):
            face_box("device", face, o, *at(112, 195, y0 + k * 6, y0 + k * 6 + 3.8), top - 0.0003, top + 0.0005)
    face_box("shade", face, o, *at(111.5, 195, 197.5, 230.5), top - 0.0003, top + 0.00012)  # 名札の枠
    face_box("device", face, o, *at(113, 193.5, 200, 229.5), top - 0.0003, top + 0.0004)
    face_box("slot", face, o, *at(76, 102, 208.5, 219), top - 0.0003, top + 0.00015)  # 表示ランプ
    face_box("lamp_green", face, o, *at(77.5, 86, 210, 217.5), top - 0.0003, top + 0.0003)
    a, b, c, d = at(197, 201.5, 211.5, 216)
    spin("shade", face, o, "n", [((b - a) / 2, top - 0.0003), ((b - a) / 2, top + 0.00012)], r=(a + b) / 2, u=(c + d) / 2, sides=16)


switch("x+", (ROOM, 1.22, 1.2)), switch("y+", (1.285, WC, 1.2)), switch("x+", (0, 1.28, 1.2))
double_outlet("y-", (2.37, D, 0.25)), double_outlet("y+", (2.55, 0, 0.25)), double_outlet("y-", (4.85, D, 0.25))

# ---- トイレと収納の中 ------------------------------------------------------
tx = 1.685
# TOTO ピュアレストQR 手洗付（幅 418 x 高さ 1019 x 奥行 760）とウォシュレット。(右, 上, 手前) で書く
WC_AT = (tx, 0.0, 0.0)


def egg(half, back, front, nose, u, square=5.0, inset=0.0):
    """上から見た便器の輪郭。手前 nose だけ楕円で、奥は角の丸い四角。u は高さか、奥行から高さを返す関数。"""
    half, back, front = half - inset, back + inset, front - inset
    mid, out = front - nose + inset, []
    for k in range(96):
        t = k * math.tau / 96
        c, s_ = math.cos(t), math.sin(t)
        p = 2 / (2.25 if s_ > 0 else square)
        n = mid + (front - mid if s_ > 0 else mid - back) * math.copysign(abs(s_) ** p, s_)
        out.append((half * math.copysign(abs(c) ** p, c), u(n) if callable(u) else u, n))
    return out


def rect(r0, r1, n0, n1, radius, u, inset=0.0):
    ring = rounded([(r0 + inset, n0 + inset), (r1 - inset, n0 + inset), (r1 - inset, n1 - inset), (r0 + inset, n1 - inset)], max(radius - inset * 0.5, 0.002), 6)
    return [(r, u(n) if callable(u) else u, n) for r, n in ring]


# 便器。前はくびれて裾が少し広がり、奥は排水路の形が見える
loft("porcelain", "y+", WC_AT, [egg(w, b, f, k, u) for u, w, b, f, k in (
    (0.000, 0.126, 0.300, 0.668, 0.19), (0.006, 0.128, 0.298, 0.670, 0.19), (0.030, 0.124, 0.300, 0.664, 0.19), (0.090, 0.119, 0.305, 0.657, 0.19), (0.150, 0.121, 0.305, 0.660, 0.20),
    (0.210, 0.131, 0.300, 0.674, 0.21), (0.260, 0.146, 0.292, 0.694, 0.23), (0.305, 0.164, 0.280, 0.718, 0.25), (0.340, 0.178, 0.262, 0.738, 0.27), (0.365, 0.186, 0.250, 0.750, 0.28),
    (0.380, 0.188, 0.248, 0.753, 0.28), (0.387, 0.186, 0.250, 0.751, 0.28), (0.390, 0.181, 0.255, 0.746, 0.275))], 50)
loft("porcelain", "y+", WC_AT, [rect(-w, w, b, 0.42, 0.03, u) for u, w, b in (
    (0.330, 0.120, 0.090), (0.340, 0.150, 0.055), (0.352, 0.166, 0.040), (0.380, 0.170, 0.035), (0.388, 0.168, 0.037), (0.3905, 0.163, 0.042))], 50)
loft("porcelain", "y+", WC_AT, [rect(-w, w, b, 0.40, 0.045, u) for u, w, b in (
    (0.000, 0.112, 0.080), (0.016, 0.112, 0.080), (0.022, 0.108, 0.084), (0.028, 0.092, 0.100), (0.060, 0.086, 0.110), (0.120, 0.084, 0.125), (0.165, 0.090, 0.130),
    (0.215, 0.103, 0.118), (0.250, 0.107, 0.110), (0.290, 0.101, 0.108), (0.335, 0.112, 0.095))], 50)

# タンクと、手洗いの鉢になったふた
loft("porcelain", "y+", WC_AT, [rect(-w, w, 0.020, f, 0.022, u) for u, w, f in (
    (0.392, 0.166, 0.186), (0.398, 0.171, 0.191), (0.410, 0.173, 0.193), (0.765, 0.184, 0.205), (0.768, 0.183, 0.204))], 50)
loft("shade", "y+", WC_AT, [rect(-0.181, 0.181, 0.022, 0.202, 0.020, u) for u in (0.766, 0.772)])


def brim(n):
    """鉢の縁の高さ。奥が高く、手前が低い。"""
    t = min(1, max(0, (n - 0.05) / 0.11))
    return 0.872 - 0.042 * t * t * (3 - 2 * t)


loft("porcelain", "y+", WC_AT, [rect(-w, w, 0.016, f, 0.026, u) for u, w, f in ((0.7705, 0.184, 0.205), (0.773, 0.187, 0.208), (0.800, 0.189, 0.210))]
     + [rect(-0.191, 0.191, 0.015, 0.212, 0.028, lambda n, d=d: brim(n) - d, q) for d, q in ((0.006, 0), (0.0015, 0.0015), (0, 0.005))]
     + [rect(-0.191 + w, 0.191 - w, 0.015 + b, 0.212 - f, 0.035, u) for u, w, b, f in (
         (lambda n: brim(n) - 0.002, 0.012, 0.062, 0.011), (lambda n: brim(n) - 0.010, 0.019, 0.067, 0.016), (0.806, 0.040, 0.076, 0.030), (0.796, 0.062, 0.088, 0.045))], 50)
lathe("chrome", tx, 0.047, [(0.001, 0.868), (0.021, 0.868), (0.021, 0.874), (0.016, 0.880), (0.001, 0.881)], 40)
sweep("chrome", [on("y+", WC_AT, 0, u, n) for u, n in ((0.872, 0.047), (0.930, 0.047), (0.975, 0.054), (1.002, 0.076), (1.008, 0.104), (0.999, 0.130), (0.990, 0.142))],
      [(0.0115, 0.0115)] * 3 + [(0.0112, 0.0112), (0.0108, 0.0108), (0.0104, 0.0104), (0.0102, 0.0102)], 24)
spin("chrome", "y+", WC_AT, "r", [(0.019, 0.181), (0.019, 0.190), (0.017, 0.193), (0.011, 0.194), (0.011, 0.204)], u=0.715, n=0.160, sides=40)
sweep("chrome", [on("y+", WC_AT, r, u, n) for r, u, n in ((0.2010, 0.728, 0.153), (0.2020, 0.715, 0.160), (0.2025, 0.685, 0.176), (0.2030, 0.660, 0.187))],
      [(0.013, 0.006), (0.017, 0.0065), (0.013, 0.0055), (0.009, 0.0045)], 24)


# ウォシュレット。ふたは奥へ向かって高くなる
def lid(n):
    return 0.440 + 0.066 * (0.752 - n) / 0.46


SEAT = (0.191, 0.285, 0.752, 0.285)
loft("washlet", "y+", WC_AT, [egg(*SEAT, u, 9, q) for u, q in ((0.3915, 0.010), (0.394, 0.006), (0.4045, 0.006))], 50)
loft("shade", "y+", WC_AT, [egg(*SEAT, u, 9, 0.009) for u in (0.404, 0.408)])
loft("washlet", "y+", WC_AT, [egg(*SEAT, u, 9, q) for u, q in ((0.4065, 0.003), (0.409, 0.0005), (0.414, 0))]
     + [egg(*SEAT, lambda n, d=d: lid(n) - d, 9, q) for d, q in ((0.016, 0.0005), (0.010, 0.002), (0.005, 0.005), (0.0018, 0.010), (0, 0.018), (-0.0015, 0.040), (-0.003, 0.090), (-0.0035, 0.150))], 50)
body = [(0.222, 0.392), (0.216, 0.400), (0.216, 0.470), (0.220, 0.492), (0.231, 0.508), (0.248, 0.516), (0.268, 0.5175), (0.290, 0.5130), (0.310, 0.500), (0.318, 0.480), (0.318, 0.392)]
body = rounded(body, 0.008, 3)
loft("washlet", "y+", WC_AT, [[(r, 0.392 + (u - 0.392) * k, 0.267 + (n - 0.267) * k) for n, u in body]
                               for r, k in ((-0.1990, 0.86), (-0.1975, 0.93), (-0.1940, 0.98), (-0.1880, 1), (0.1880, 1), (0.1940, 0.98), (0.1975, 0.93), (0.1990, 0.86))], 50)
loft("ac_sensor", "y+", WC_AT, [rect(-0.019, 0.019, 0.248, 0.266, 0.003, lambda n, k=k: 0.5162 + (n - 0.248) * 0.085 + k) for k in (-0.003, 0.0006)])

# 操作部。腰かけた人の右手側に伸びる腕
ARM = (-0.274, -0.203)


def arm(n):
    return 0.452 + 0.18 * (0.532 - n)


loft("washlet", "y+", WC_AT, [rect(*ARM, 0.225, 0.536, 0.016, u, q) for u, q in ((0.400, 0.008), (0.403, 0.003), (0.410, 0))]
     + [rect(*ARM, 0.225, 0.536, 0.016, lambda n, d=d: arm(n) - d, q) for d, q in ((0.010, 0), (0.0045, 0.0015), (0.0015, 0.004), (0, 0.008))], 50)


def sheet_at(x, y, lift):
    """操作部の図の画素 (12〜612, 65〜212) を、腕の上の面の位置にする。文字の右が奥になる。"""
    n = 0.526 - (x - 12) / 600 * 0.272
    return ARM[0] + 0.0055 + (y - 65) / 147 * 0.060, arm(n) + lift, n


def key(mat, x0, x1, y0, y1, low, high, radius=5):
    ring = rounded([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], radius, 3)
    loft(mat, "y+", WC_AT, [[sheet_at(x, y, k) for x, y in ring] for k in (low, high)])


FONT = bpy.data.fonts.load("C:/Windows/Fonts/meiryo.ttc")


def label(text, x, y, size, mat="print"):
    """(x, y) を中心に文字を刷る。size は図の画素。"""
    curve = bpy.data.curves.new("t", "FONT")
    curve.body, curve.font, curve.size, curve.resolution_u = text, FONT, size, 2
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    obj = bpy.data.objects.new("t", curve)
    scene.collection.objects.link(obj)
    bpy.context.view_layer.update()
    flat = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(obj)
    bm = bmesh.new()
    bm.from_mesh(flat)
    for v in bm.verts:
        q = on("y+", WC_AT, *sheet_at(x + v.co.x, y - v.co.y, 0.00085))
        v.co = (q[0], -q[1], q[2])
    bm.normal_update()
    down = [f for f in bm.faces if f.normal.z < 0]
    bmesh.ops.reverse_faces(bm, faces=down)
    for layer in list(bm.loops.layers.uv):
        bm.loops.layers.uv.remove(layer)
    add(bm, mat)


key("panel", 14, 610, 66, 210, -0.002, 0.0003, 14)
for x0, x1, y0, y1 in ((46, 93, 97, 148), (110, 158, 97, 148), (175, 224, 97, 148), (46, 71, 160, 186), (143, 168, 160, 186), (190, 215, 160, 186), (262, 287, 160, 186),
                       (316, 345, 158, 186), (388, 419, 108, 143), (388, 419, 155, 190), (465, 493, 108, 143), (465, 493, 158, 186), (517, 546, 158, 186)):
    key("print", x0, x1, y0, y1, -0.001, 0.0005)
    key("washlet", x0 + 1.3, x1 - 1.3, y0 + 1.3, y1 - 1.3, -0.001, 0.0007, 4)
for text, x, y, size in (("止", 69, 85, 19), ("おしり", 134, 85, 19), ("ビデ", 199, 85, 19), ("ムーブ入/切", 134, 141, 8), ("ムーブ入/切", 199, 141, 8), ("−", 58, 173, 20), ("+", 155, 173, 20),
                         ("水勢", 107, 199, 15), ("◀", 202, 173, 15), ("▶", 275, 173, 15), ("位置", 238, 199, 15), ("パワー脱臭", 330, 149, 11), ("入/切", 330, 172, 10), ("温度設定", 394, 86, 13),
                         ("高", 374, 117, 11), ("低", 374, 180, 11), ("便座", 403, 125, 12), ("温水", 403, 172, 12), ("節電設定", 474, 86, 13), ("おまかせ", 479, 102, 9), ("入/切", 479, 125, 10),
                         ("タイマー", 479, 151, 9), ("入/切", 479, 172, 10), ("ノズルそうじ", 531, 149, 9), ("入/切", 531, 172, 10)):
    label(text, x, y, size)
key("lamp_red", 62, 76, 117, 131, 0.0002, 0.0009, 1)
for k in range(5):  # 水勢の目盛り
    key("print", 78 + k * 12, 86 + k * 12, 180 - k * 3.5, 184, -0.001, 0.0006, 1)
key("print", 218, 259, 169, 177, -0.001, 0.0006, 1)
for k in range(4):
    key("print", 368, 381, 128 + k * 11, 134 + k * 11, -0.001, 0.0006, 1)
    key("print", 565, 571, 98 + k * 24, 106 + k * 24, -0.001, 0.0006, 1)
    key("print", 580, 592, 96 + k * 24, 108 + k * 24, -0.001, 0.0006, 5)
    key("panel", 582, 590, 98 + k * 24, 106 + k * 24, -0.001, 0.0007, 3)
for x, w in ((134, 9), (199, 9)):  # おしりとビデの絵
    key("print", x - w, x + w, 110, 114, 0.0002, 0.0009, 2)
    for d in (-5, 0, 5):
        key("print", x + d - 1, x + d + 1, 118, 130, 0.0002, 0.0009, 0.8)



def paper_roll(face, o, place, radius):
    """幅 114、芯の内径 38 の紙。切り口は、巻いた紙の層が少しずつずれて見える。place(軸の位置, 半径, 角) が置き場所。"""
    half, hole, turn = 0.057, 0.0202, [i * math.tau / 72 for i in range(72)]
    steps = 16
    ends = [(hole + (radius - 0.0008 - hole) * i / steps, half - (0.0007 if i % 2 else 0) - 0.0005 * noise.noise((i * 1.7, 0, 0))) for i in range(steps + 1)]

    def ring(at, q):
        return [place(at, q + (0.00035 * math.sin(3 * t + 1) + 0.00025 * math.sin(7 * t) if q > radius - 0.002 else 0), t) for t in turn]
    rings = [ring(at, q) for q, at in ends] + [ring(half - 0.0012, radius)] + [ring(half - 0.0012 - (2 * half - 0.0024) * k / 6, radius) for k in range(1, 7)] + [ring(-at, q) for q, at in ends[::-1]]
    loft("tissue", face, o, rings, 50, closed=True)
    loft("core", face, o, [ring(at, q) for q, at in ((0.0190, half + 0.0004), (0.0204, half + 0.0004), (0.0204, -half - 0.0004), (0.0190, -half - 0.0004))], 50, closed=True)


# 紙巻器（TOTO YH51R の公称 幅 170 x 奥行 100 x 高さ 75）。樹脂の一体形で、ふたが紙を押さえる
HOLDER, AXIS, ROLL = (ENTRY + P, 0.85, 0.735), (0.020, 0.0585), 0.0500  # AXIS は軸の (高さ, 手前)
loft("washlet", "x+", HOLDER, [[(a, b, n) for a, b in rounded([(-0.085 + q, 0.006 + q), (0.085 - q, 0.006 + q), (0.085 - q, 0.064 - q), (-0.085 + q, 0.064 - q)], 0.009)]
                               for n, q in ((0.0, 0), (0.010, 0), (0.0125, 0.0008), (0.0140, 0.003))], 50)
arm_side = rounded([(0.004, 0.060), (0.004, 0.008), (0.040, 0.002), (0.066, 0.004), (0.074, 0.018), (0.068, 0.034), (0.040, 0.056)], 0.016, 6)
for e in (-1, 1):
    middle = (sum(q[0] for q in arm_side) / len(arm_side), sum(q[1] for q in arm_side) / len(arm_side))
    loft("washlet", "x+", HOLDER, [[(e * a, middle[1] + (u - middle[1]) * k, middle[0] + (n - middle[0]) * k) for n, u in arm_side]
                                   for a, k in ((0.0615, 0.95), (0.0625, 1), (0.0735, 1), (0.0750, 0.985), (0.0760, 0.94))], 50)
    spin("washlet", "x+", HOLDER, "r", [(0.0145, e * 0.0620), (0.0140, e * 0.0560), (0.0110, e * 0.0480), (0.0080, e * 0.0460)], u=AXIS[0], n=AXIS[1], sides=32)
over = [(0.006, 0.0655), (0.016, 0.0725), (0.034, 0.0758), (0.058, 0.0765), (0.078, 0.0742), (0.092, 0.0685), (0.0995, 0.0600), (0.1000, 0.0560)]
under = [(0.0978, 0.0560), (0.0970, 0.0592), (0.0905, 0.0664), (0.0772, 0.0716), (0.058, 0.0738), (0.034, 0.0731), (0.0175, 0.0698), (0.006, 0.0625)]


def smooth_line(points, k=5):
    """点を通るなめらかな線にする。"""
    q = [Vector(p) for p in points]
    out = []
    for i in range(len(q) - 1):
        a, b, c, d = q[max(i - 1, 0)], q[i], q[i + 1], q[min(i + 2, len(q) - 1)]
        out += [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3) for t in (j / k for j in range(k))]
    return [tuple(p) for p in out + [q[-1]]]


over, under = smooth_line(over), smooth_line(under)
loft("washlet", "x+", HOLDER, [[(a, 0.066 + (u - 0.066) * k, n) for n, u in over + under] for a, k in ((-0.0850, 0.90), (-0.0842, 0.97), (-0.0825, 1), (0.0825, 1), (0.0842, 0.97), (0.0850, 0.90))], 50)
paper_roll("x+", HOLDER, lambda at, q, t: (at, AXIS[0] + q * math.cos(t), AXIS[1] + q * math.sin(t)), ROLL)


def hanging(a, v):
    """手前に垂れた紙。上はロールに沿い、下は少し波打つ。"""
    length = v * 0.150
    bend = ROLL + 0.0006
    wrap = bend * math.radians(50)
    x = (a - 0.5) * 0.1135
    if length < wrap:
        t = math.radians(40) + length / bend
        u, n = AXIS[0] + bend * math.cos(t), AXIS[1] + bend * math.sin(t)
    else:
        d = length - wrap
        u = AXIS[0] - d + (0.0007 * math.sin(a * 150) if v > 0.999 else 0)
        n = AXIS[1] + bend - 0.16 * d * d / 0.1 + 0.022 * d * math.sin(a * 5 + 0.6) + 0.006 * (d / 0.1) ** 2 * math.sin(a * 9)
    return on("x+", HOLDER, x, u, n)


hang = sheet("tissue", 36, 44, hanging)
hang.modifiers.new("t", "SOLIDIFY").thickness = 0.0003
bpy.context.view_layer.update()
apply(hang)

# 止水栓とホース、ウォシュレットの電源、床に留めるねじのキャップ
spin("chrome", "y+", WC_AT, "n", [(0.026, 0.0), (0.026, 0.003), (0.020, 0.007), (0.0105, 0.009), (0.0105, 0.034)], r=-0.240, u=0.160, sides=32)
sweep("chrome", [on("y+", WC_AT, -0.240, u, 0.044) for u in (0.138, 0.160, 0.190, 0.196)], [(0.0115, 0.0115)] * 3 + [(0.0095, 0.0095)], 24)
spin("chrome", "y+", WC_AT, "n", [(0.0085, 0.050), (0.0085, 0.060), (0.0150, 0.061), (0.0160, 0.064), (0.0160, 0.070), (0.0145, 0.073)], r=-0.240, u=0.160, sides=10)
sweep("steel", [on("y+", WC_AT, *q) for q in ((-0.240, 0.194, 0.044), (-0.241, 0.270, 0.046), (-0.240, 0.360, 0.066), (-0.228, 0.418, 0.090), (-0.200, 0.432, 0.100), (-0.172, 0.432, 0.100))], [(0.0062, 0.0062)] * 6, 16)
spin("chrome", "y+", WC_AT, "r", [(0.0120, -0.198), (0.0120, -0.184), (0.0160, -0.183), (0.0160, -0.172)], u=0.432, n=0.100, sides=6)
sweep("device", [on("y+", WC_AT, *q) for q in ((-0.240, 0.140, 0.044), (-0.238, 0.095, 0.050), (-0.222, 0.070, 0.090), (-0.205, 0.120, 0.160), (-0.190, 0.280, 0.225), (-0.183, 0.395, 0.240))], [(0.0052, 0.0052)] * 6, 16)
double_outlet("y+", (tx - 0.330, 0, 0.300))
plug("y+", (tx - 0.330, 0, 0.300), -0.0172, 0, [(0, -0.072, 0.029), (0.022, -0.118, 0.046), (0.075, -0.128, 0.100), (0.118, -0.040, 0.175), (0.140, 0.070, 0.232), (0.146, 0.105, 0.245)])
for e in (-1, 1):
    lathe("porcelain", tx + e * 0.097, 0.240, [(0.0105, 0.012), (0.0105, 0.021), (0.0095, 0.027), (0.0060, 0.0305), (0.0005, 0.0315)], 24)
skirt(ENTRY + P, ROOM - P, 0, 0.011), skirt(ENTRY + P, ENTRY + P + 0.011, 0, WC - P), skirt(ROOM - P - 0.011, ROOM - P, 0, WC - P)

box("ash", ENTRY + P, ROOM - P, 0.0, 0.22, 1.75, 1.775, 0.003)
for x in (1.45, 1.57, 1.69):
    paper_roll("y+", (x, 0.11, 1.8325), lambda at, q, t: (q * math.cos(t), at, q * math.sin(t)), 0.055)
box("ash", ENTRY + P, ROOM - P, CLOSET + P + 0.05, D, 1.7, 1.725, 0.003)
rod("steel", (ENTRY + P, 2.85, 1.62), (ROOM - P, 2.85, 1.62), 0.0125)

# ---- 家具 ----------------------------------------------------------------
# ベッド
bx0, bx1, by0, by1 = 2.87, 4.90, 0.04, 1.04
box("ash", bx0, bx0 + 0.035, by0, by1, 0.0, 0.88, 0.006)
box("ash", bx1 - 0.03, bx1, by0, by1, 0.0, 0.36, 0.006)
for a, b in ((by0, by0 + 0.025), (by1 - 0.025, by1)):
    box("ash", bx0 + 0.03, bx1 - 0.03, a, b, 0.13, 0.30, 0.005)
for i in range(12):
    x = bx0 + 0.1 + i * 0.16
    box("ash", x, x + 0.08, by0 + 0.02, by1 - 0.02, 0.225, 0.24)
mattress = box("sheet", bx0 + 0.04, bx1 - 0.035, by0 + 0.015, by1 - 0.015, 0.24, 0.46, 0.05, segments=6)


def pillow(x, y, z, lx, ly, h, turn, seed, mat="sheet"):
    bm = bmesh.new()
    n = 36
    for top in (1, -1):
        grid = {}
        for j in range(n + 1):
            for i in range(n + 1):
                u, v = i / n * 2 - 1, j / n * 2 - 1
                fat = (max(0, 1 - abs(u) ** 2.6) * max(0, 1 - abs(v) ** 2.6)) ** 0.42
                pinch = 1 - 0.07 * (1 - fat)
                wave = 0.012 * noise.noise((u * 2.2, v * 2.2, seed + top)) * fat + 0.004 * noise.noise((u * 7, v * 7, seed)) * fat
                px = u * lx / 2 * (pinch + 0.05 * v * v)
                py = v * ly / 2 * (pinch + 0.05 * u * u)
                pz = (h * (0.62 if top > 0 else 0.38) * fat + wave) * top
                c, s_ = math.cos(turn), math.sin(turn)
                grid[i, j] = bm.verts.new((x + px * c - py * s_, -y + px * s_ + py * c, z + h * 0.38 + pz))
        for j in range(n):
            for i in range(n):
                f = [grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]]
                bm.faces.new(f if top > 0 else f[::-1])
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    return add(bm, mat, True)


pillow(bx0 + 0.30, 0.54, 0.455, 0.42, 0.66, 0.15, 0.03, 3)

# 掛け布団は布のシミュレーションで落とす
collider = box("white", bx0 + 0.02, bx1 - 0.01, by0, by1, 0.1, 0.462, 0.05, segments=4)
ground = box("white", 2, 6, -0.5, 3, -0.05, 0.002)
for o in (collider, ground):
    o.modifiers.new("c", "COLLISION")
    o.collision.thickness_outer = 0.012
    o.collision.cloth_friction = 12


def drape(mat, x0, x1, y0, y1, z, nx, ny, thick, frames, seed, stiff):
    # シミュレーションは長いので、結果を素材のフォルダーに取っておく
    key = hashlib.md5(repr((mat, x0, x1, y0, y1, z, nx, ny, thick, frames, seed, stiff)).encode()).hexdigest()[:8]
    cache = f"{ASSETS}/cloth_{key}.blend"
    if os.path.exists(cache):
        with bpy.data.libraries.load(cache) as (_, to):
            to.meshes = [f"cloth_{key}"]
        mesh = to.meshes[0]
        mesh.materials.clear()
        mesh.materials.append(material(mat))
        obj = bpy.data.objects.new(mat, mesh)
        obj["part"] = part
        scene.collection.objects.link(obj)
        return obj
    obj = sheet(mat, nx, ny, lambda u, v: (x0 + (x1 - x0) * u, y0 + (y1 - y0) * v,
                                          z + 0.035 * noise.noise((u * 4, v * 4, seed)) + 0.015 * noise.noise((u * 11, v * 9, seed))))
    pin = obj.vertex_groups.new(name="pin")  # 壁側の端を留めて、ずり落ちないようにする
    pin.add(list(range(nx + 1)), 1.0, "REPLACE")
    cloth = obj.modifiers.new("cloth", "CLOTH")
    cloth.settings.vertex_group_mass = "pin"
    cs = cloth.settings
    cs.quality, cs.mass = 7, 0.35
    cs.tension_stiffness = cs.compression_stiffness = 12
    cs.bending_stiffness = stiff
    cs.shrink_min = -0.05  # 少し余らせて、しわを出す
    cloth.collision_settings.distance_min = 0.008
    cloth.collision_settings.use_self_collision = True
    cloth.collision_settings.self_distance_min = 0.008
    cloth.point_cache.frame_end = frames
    for f in range(1, frames + 1):
        scene.frame_set(f)
    apply(obj)
    obj.modifiers.new("s", "SMOOTH").iterations = 2
    solid = obj.modifiers.new("t", "SOLIDIFY")
    solid.thickness, solid.offset = thick, 1
    bpy.context.view_layer.update()
    apply(obj)
    obj.data.name = f"cloth_{key}"
    bpy.data.libraries.write(cache, {obj.data})
    return obj


scene.frame_end = 80
drape("duvet", bx0 + 0.62, bx1 - 0.0, 0.05, 1.34, 0.50, 84, 66, 0.045, 60, 2, 2.5)
for o in (collider, ground):
    bpy.data.objects.remove(o)

# 机は小島工芸 JD-140 の寸法（幅 1400 x 奥行 500 x 高さ 740）。板脚と床までの背板は、参考の絵に合わせた
dx0, dx1, dy0, dy1, dh = 2.60, 4.40, 2.66, 3.16, 0.74
seam = dx0 + 0.40
box("whitewood", seam + 0.001, dx1, dy0, dy1, dh - 0.032, dh, 0.003)
for x in (seam + 0.001, dx1 - 0.028):
    box("whitewood", x, x + 0.028, dy0 + 0.004, dy1, 0, dh - 0.032, 0.002, segments=1)
box("whitewood", seam + 0.029, dx1 - 0.028, dy1 - 0.03, dy1 - 0.012, 0.0, dh - 0.032)

# 脇机。幅 400 の机と同じ木目の 3 段で、鍵と足は無し。引き出しの前板に、埋め込みの取っ手
ca, cb, front = dx0 + 0.003, seam - 0.003, dy0 + 0.012
box("whitewood", dx0, seam - 0.001, dy0, dy1, dh - 0.028, dh, 0.005, segments=4)
for x in (ca, cb - 0.014):
    box("whitewood", x, x + 0.014, front + 0.002, dy1 - 0.004, 0, dh - 0.028, 0.0015, segments=1)
box("whitewood", ca + 0.014, cb - 0.014, dy1 - 0.02, dy1 - 0.006, 0, dh - 0.028)
box("dark", ca + 0.014, cb - 0.014, front + 0.045, front + 0.05, 0.004, dh - 0.03)
mid_x = (ca + cb) / 2
for low, high in ((0.006, 0.353), (0.357, 0.584), (0.588, 0.708)):
    panel = box("whitewood", ca + 0.001, cb - 0.001, front, front + 0.02, low, high, 0.0015, segments=1)
    hz = high - 0.042 if high - low > 0.15 else (low + high) / 2  # 取っ手の高さ
    cut = box("handle", mid_x - 0.056, mid_x + 0.056, front - 0.01, front + 0.03, hz - 0.018, hz + 0.018)
    hole = panel.modifiers.new("b", "BOOLEAN")
    hole.operation, hole.solver, hole.object = "DIFFERENCE", "EXACT", cut
    bpy.context.view_layer.update()
    apply(panel)
    for poly in panel.data.polygons:
        poly.use_smooth = False
    bpy.data.objects.remove(cut)
    for a, b, c, d in ((-0.060, 0.060, 0.016, 0.022), (-0.060, 0.060, -0.022, -0.016), (-0.060, -0.054, -0.016, 0.016), (0.054, 0.060, -0.016, 0.016)):
        box("handle", mid_x + a, mid_x + b, front - 0.002, front + 0.008, hz + c, hz + d, 0.001, segments=1)
    box("handle", mid_x - 0.056, mid_x + 0.056, front + 0.024, front + 0.027, hz - 0.018, hz + 0.018)  # くぼみの奥
    for c, d in ((-0.018, -0.016), (0.016, 0.018)):
        box("handle", mid_x - 0.056, mid_x + 0.056, front + 0.006, front + 0.025, hz + c, hz + d)
    for a, b in ((-0.056, -0.054), (0.054, 0.056)):
        box("handle", mid_x + a, mid_x + b, front + 0.006, front + 0.025, hz - 0.018, hz + 0.018)
    box("handle", mid_x - 0.054, mid_x + 0.054, front + 0.002, front + 0.005, hz + 0.004, hz + 0.016, 0.001, segments=1)  # 指を掛ける板


# ---- 椅子 ----------------------------------------------------------------
# 白い樹脂の枠に、ベージュの張地。頭の枕は無く、背は腰まで継ぎ目のない一枚
px, py = 3.70, 2.30  # 座面の中心。机の方を向く
origin = (px, py)


def cushion(mat, hx, hy, top, thick, n=40):
    """角の丸い座面。前の縁はなだらかに下がり、中央は少しくぼむ。"""
    bm = bmesh.new()
    for face in (1, -1):
        grid = {}
        for j in range(n + 1):
            for i in range(n + 1):
                u, v = (math.sin((t / n - 0.5) * math.pi) for t in (i, j))  # 縁ほど細かく
                fat = (max(0, 1 - abs(u) ** 7) * max(0, 1 - abs(v) ** 7)) ** 0.5
                x, y = u * hx * math.sqrt(1 - 0.30 * v * v / 2), v * hy * math.sqrt(1 - 0.30 * u * u / 2)
                bend = -0.045 * max(0, v) ** 4 - 0.012 * (1 - u * u) * (1 - v * v) + 0.012 * max(0, -v) ** 2
                z = top - thick / 2 + bend + face * fat * thick / 2
                grid[i, j] = bm.verts.new((px + x, -(py + y), z))
        for j in range(n):
            for i in range(n):
                bm.faces.new([grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]])
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return add(bm, mat, True)


def back(t):
    """背の高さ t（0〜1）での、クッションの裏面の (前後, 高さ)。ほぼまっすぐで、上は後ろへ倒れる。"""
    return -0.272 - 0.135 * t ** 1.12 + 0.018 * math.exp(-((t - 0.24) / 0.2) ** 2), 0.455 + 0.635 * t


def padding(t):
    """(幅の半分, 厚み)。上の端と下の端は、手前の面が斜めに落ちて丸くなる。"""
    top, low = max(0, (t - 0.86) / 0.14), max(0, 1 - t / 0.07)
    return (0.221 - 0.016 * t) * (1 - 0.16 * top ** 3.2 - 0.05 * low ** 2), 0.082 * (1 - 0.50 * top ** 1.3 - 0.35 * low ** 2)


cushion("chair_seat", 0.255, 0.245, 0.495, 0.085)
cushion("chair_white", 0.225, 0.215, 0.425, 0.03)


CHAIR = (px, py, 0.0)
rows = []
for t in [k / 50 for k in range(44)] + [0.88 + 0.12 * math.sin(k * math.pi / 24) for k in range(1, 13)]:
    f, z = back(t)
    w, d = padding(t)
    rows.append([(x, z, f + n) for x, n in rounded([(-w, 0), (w, 0), (w, d * 0.52), (w * 0.70, d), (-w * 0.70, d), (-w, d * 0.52)], 0.022, 7)])
# 上の端を丸く閉じる
last, (w, d), (f, z) = rows[-1], padding(1), back(1)
for k in range(1, 6):
    a = k * math.pi / 10
    cut = 0.015 * (1 - math.cos(a))
    rows.append([(x * (w - cut) / w, z + 0.0035 * math.sin(a), f + d / 2 + (n - f - d / 2) * (d / 2 - cut) / (d / 2)) for x, _, n in last])
cover = loft("chair_back", "y+", CHAIR, rows, 60)


def wrap_cloth(obj, rows, size):
    """布を、まわりの長さに沿って貼る。角でも織り目が途切れない。継ぎ目は背板に隠れる裏面に来る。"""
    count, across, along = len(rows[0]), [], [0.0]
    for row in rows:
        q = [Vector(p) for p in row]
        run = [0.0]
        for a, b in zip(q, q[1:] + q[:1]):
            run.append(run[-1] + (b - a).length)
        across.append([v - run[-1] / 2 for v in run])
    for a, b in zip(rows, rows[1:]):
        along.append(along[-1] + math.hypot(b[0][1] - a[0][1], b[0][2] - a[0][2]))
    layer = obj.data.uv_layers[0]
    for poly in obj.data.polygons:
        if len(poly.vertices) != 4:
            continue
        spots = [divmod(v, count) for v in poly.vertices]
        turn = {i for _, i in spots} == {0, count - 1}
        for li, (row, i) in zip(poly.loop_indices, spots):
            layer.data[li].uv = (across[row][count if turn and i == 0 else i] / size, along[row] / size)


wrap_cloth(cover, rows, TEXTURED["chair_back"][3])



# 白い背板と、肘掛けの付け根へ回り込む帯
rows = []
for t in [0.045 + 0.05 * (1 - math.cos(k * math.pi / 20)) for k in range(10)] + [0.095 + 0.785 * k / 30 for k in range(31)] + [0.88 + 0.085 * math.sin(k * math.pi / 28) for k in range(1, 15)]:
    f, z = back(t)
    end = max(0, (t - 0.88) / 0.085, (0.095 - t) / 0.05)
    w = padding(t)[0] + 0.005 - 0.045 * (1 - math.sqrt(max(0, 1 - min(1, end) ** 2)))
    rows.append([(x, z, f + n) for x, n in rounded([(-w + 0.006, -0.017), (w - 0.006, -0.017), (w, 0.006), (-w, 0.006)], 0.007, 4)])
loft("chair_white", "y+", CHAIR, rows, 50)
for e in (-1, 1):
    strap = rounded([(0.256, -0.135), (0.272, -0.135), (0.272, -0.322), (0.120, -0.322), (0.120, -0.290), (0.170, -0.304), (0.256, -0.304)], 0.008, 4)
    loft("chair_white", "y+", CHAIR, [[(e * x, z, y) for x, y in strap] for z in (0.583, 0.640)], 40)
    sweep("chair_white", [(e * 0.235, -0.06, 0.425), (e * 0.258, -0.17, 0.432), (e * 0.264, -0.265, 0.478), (e * 0.264, -0.308, 0.555), (e * 0.264, -0.313, 0.610)],
          [(0.010, 0.022), (0.010, 0.022), (0.009, 0.020), (0.008, 0.017), (0.007, 0.014)])
    rod("steel", (px + e * 0.300, py - 0.155, 0.625), (px + e * 0.3062, py - 0.155, 0.625), 0.0150, 32)
    rod("dark", (px + e * 0.300, py - 0.155, 0.625), (px + e * 0.3068, py - 0.155, 0.625), 0.0095, 24)
for e in (-1, 1):
    # 座面の横から立つ支えと、跳ね上げ式の肘掛け
    sweep("chair_white", [(e * 0.20, 0.03, 0.415), (e * 0.262, 0.00, 0.425), (e * 0.282, -0.10, 0.47), (e * 0.283, -0.150, 0.55), (e * 0.283, -0.155, 0.62)],
          [(0.014, 0.030), (0.015, 0.032), (0.014, 0.030), (0.013, 0.027), (0.012, 0.024)])
    rod("chair_white", (px + e * 0.243, py - 0.155, 0.625), (px + e * 0.305, py - 0.155, 0.625), 0.033, 32)
    sweep("chair_white", [(e * 0.292, -0.155, 0.625), (e * 0.292, -0.10, 0.665), (e * 0.290, -0.03, 0.690), (e * 0.288, 0.11, 0.697)],
          [(0.014, 0.024), (0.015, 0.020), (0.026, 0.012), (0.032, 0.009)])
    box("chair_white", px + e * 0.288 - 0.040, px + e * 0.288 + 0.040, py - 0.085, py + 0.165, 0.694, 0.708, 0.006, segments=3)
    box("chair_pad", px + e * 0.288 - 0.038, px + e * 0.288 + 0.038, py - 0.083, py + 0.163, 0.706, 0.726, 0.009, segments=5)
    for f, z in ((-0.02, 0.428), (-0.105, 0.472)):
        rod("dark", (px + e * 0.285, py + f, z), (px + e * 0.2985, py + f, z), 0.0045, 12)

# 支柱と脚
box("dark", px - 0.075, px + 0.075, py - 0.10, py + 0.09, 0.352, 0.398, 0.010)
rod("dark", (px + 0.06, py + 0.03, 0.368), (px + 0.20, py + 0.03, 0.362), 0.005)
box("dark", px + 0.17, px + 0.235, py + 0.018, py + 0.042, 0.354, 0.368, 0.004)
rod("steel", (px, py, 0.20), (px, py, 0.36), 0.014, 24)
rod("dark", (px, py, 0.13), (px, py, 0.235), 0.025, 24)
lathe("chair_white", px, py, [(0.001, 0.150), (0.030, 0.150), (0.042, 0.142), (0.048, 0.120), (0.048, 0.085), (0.040, 0.078), (0.001, 0.078)], 40)
for a in range(5):
    t = a * math.tau / 5 + 0.31
    c, s_ = math.cos(t), math.sin(t)
    sweep("chair_white", [(c * 0.03, s_ * 0.03, 0.118), (c * 0.15, s_ * 0.15, 0.108), (c * 0.27, s_ * 0.27, 0.088), (c * 0.315, s_ * 0.315, 0.078)],
          [(0.030, 0.024), (0.026, 0.020), (0.021, 0.014), (0.016, 0.010)])
    ex, ey = px + c * 0.30, py + s_ * 0.30
    rod("steel", (ex, ey, 0.05), (ex, ey, 0.085), 0.006)
    nx, ny = -s_, c  # 車輪の軸
    for d in (-1, 1):
        rod("chair_white", (ex + nx * d * 0.006, ey + ny * d * 0.006, 0.029), (ex + nx * d * 0.026, ey + ny * d * 0.026, 0.029), 0.029, 32)
    rod("chair_white", (ex - nx * 0.007, ey - ny * 0.007, 0.040), (ex + nx * 0.007, ey + ny * 0.007, 0.040), 0.024, 24)

if MODE == "probe":  # 置いた物の大きさを調べるだけ
    for o in scene.collection.objects:
        if o.type == "MESH" and o.get("part") not in ("room", None):
            c = np.array([v.co for v in o.data.vertices])
            print("PROBE", o["part"], o.name, len(o.data.polygons), c.min(0).round(3), c.max(0).round(3))
    print("DONE")
    sys.exit()

# ---- 光 ------------------------------------------------------------------
world = bpy.data.worlds.new("w")
scene.world = world
world.use_nodes = True
nodes, links = world.node_tree.nodes, world.node_tree.links
bg = next(n for n in nodes if n.type == "BACKGROUND")
env = nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(f"{ASSETS}/sky.hdr")
spin = nodes.new("ShaderNodeMapping")
spin.inputs["Rotation"].default_value[2] = math.radians(83)  # 木と生垣が窓の正面に来る向き
coord = nodes.new("ShaderNodeTexCoord")
links.new(coord.outputs["Generated"], spin.inputs["Vector"])
links.new(spin.outputs["Vector"], env.inputs["Vector"])
links.new(env.outputs["Color"], bg.inputs["Color"])
bg.inputs["Strength"].default_value = 4.0

# 窓から差す日。少し机側から、ベッドの方へ
aim = Vector((-1.0, 0.22, -0.62))
light("SUN", (8, 2, 4), 12.0, (1.0, 0.90, 0.76), math.radians(0.6), aim.to_track_quat("-Z", "Y").to_euler())
portal = light("AREA", (W + 0.16, (WIN[0] + WIN[1]) / 2, (WIN[2] + WIN[3]) / 2), 1, (1, 1, 1), 1.0, (0, math.pi / 2, 0))
portal.data.shape, portal.data.size, portal.data.size_y = "RECTANGLE", 1.05, 1.06
portal.data.cycles.is_portal = True
light("AREA", (cx, cy, H - 0.138), 28, (1.0, 0.90, 0.77), 0.42)
light("AREA", (0.62, 1.85, H - 0.06), 5, (1.0, 0.88, 0.74), 0.16)
light("AREA", (1.685, 0.65, H - 0.06), 4, (1.0, 0.88, 0.74), 0.14)
light("AREA", (1.685, 2.80, H - 0.06), 1.5, (1.0, 0.88, 0.74), 0.14)  # 収納の中。上からのぞいた時に真っ黒にしない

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
        print("GPU", kind)
        break
scene.cycles.sample_clamp_indirect = 8
scene.cycles.max_bounces = 12
scene.cycles.diffuse_bounces = 8

meshes = [o for o in scene.collection.objects if o.type == "MESH"]


def join(key):
    """同じ key の物を一つにまとめる。"""
    groups = {}
    for o in [o for o in scene.collection.objects if o.type == "MESH"]:
        groups.setdefault(key(o), []).append(o)
    done = []
    for name, objs in groups.items():
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        if len(objs) > 1:
            bpy.ops.object.join()
        objs[0].name = objs[0].data.name = name
        done.append(objs[0])
    return done


# カーテンは日を少し透かす。glTF には持ち出せないので、書き出す前に元へ戻す
tree = bpy.data.materials["curtain"].node_tree
surface = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"]
cloth_bsdf = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
through, blend = tree.nodes.new("ShaderNodeBsdfTranslucent"), tree.nodes.new("ShaderNodeMixShader")
tree.links.new(cloth_bsdf.inputs["Base Color"].links[0].from_socket, through.inputs["Color"])
blend.inputs[0].default_value = 0.45
tree.links.new(cloth_bsdf.outputs[0], blend.inputs[1])
tree.links.new(through.outputs[0], blend.inputs[2])
tree.links.new(blend.outputs[0], surface)

# ---- 静止画 ----------------------------------------------------------------
if MODE == "render":
    # 名前: (カメラ, 見る点, 焦点距離 mm, 明るさ, 隠す物)
    SHOTS = {
        "window": ((2.05, 1.95, 1.45), (5.3, 1.45, 0.95), 19, 1.1, ()),
        "door": ((5.55, 2.62, 1.55), (2.0, 1.35, 0.85), 19, 1.1, ()),
        "desk": ((2.35, 1.30, 1.45), (4.1, 3.0, 0.75), 24, 1.1, ()),
        "drawers": ((3.25, 1.75, 1.10), (2.82, 2.75, 0.42), 30, 1.1, ()),
        "chair": ((4.75, 2.95, 1.25), (3.68, 2.20, 0.58), 30, 1.1, ()),
        "chair_back": ((4.55, 2.95, 1.25), (3.68, 2.12, 0.78), 38, 1.1, ()),
        "chair_cloth": ((4.05, 2.72, 1.02), (3.76, 2.12, 0.80), 50, 1.1, ()),
        "chair_rear": ((4.45, 1.45, 1.25), (3.70, 2.12, 0.72), 38, 1.1, ()),
        "aircon_front": ((3.3, 0.56, 2.19), (5.50, 0.56, 2.19), 84, 1.1, ()),
        "aircon": ((4.35, 0.95, 1.75), (5.70, 0.52, 2.17), 42, 1.1, ()),
        "aircon_outlet": ((5.50, 0.02, 2.245), (5.70, 0.070, 2.195), 50, 1.1, ()),
        "outlet": ((4.85, 2.82, 0.27), (4.85, 3.17, 0.25), 62, 1.3, ()),
        "knob": ((0.34, 1.94, 1.05), (0.02, 2.15, 0.94), 46, 1.4, ()),
        "entry": ((2.9, 1.85, 1.5), (0.0, 1.75, 0.95), 20, 1.4, ()),
        "closet": ((1.62, 1.40, 1.45), (1.69, 2.4, 0.95), 14, 1.4, ()),
        "toilet": ((1.69, 1.80, 1.45), (1.69, 0.2, 0.75), 20, 1.4, ("door_toilet",)),
        "toilet_side": ((2.03, 1.24, 1.15), (1.70, 0.38, 0.50), 21, 1.4, ()),
        "washlet": ((1.40, 0.66, 0.86), (1.45, 0.38, 0.47), 32, 1.4, ()),
        "paper": ((1.72, 1.10, 0.90), (1.35, 0.855, 0.735), 42, 1.3, ()),
        "pipe": ((1.34, 0.72, 0.42), (1.46, 0.05, 0.24), 26, 1.6, ()),
        "switch": ((2.50, 1.25, 1.23), (2.13, 1.22, 1.20), 62, 1.2, ()),
        "lamp": ((2.75, 1.60, 1.55), (4.02, 1.585, 2.33), 45, 0.2, ()),
        "plan": ((W / 2, D / 2, 9.0), (W / 2, D / 2 - 0.001, 0), 40, 0.3, ("ceiling",)),
    }
    join(lambda o: f"{o['part']}:{o.data.materials[0].name}")
    glass = bpy.data.materials.new("glass")
    camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    fast = "fast" in ARGS
    scene.render.resolution_x, scene.render.resolution_y = (720, 480) if fast else (1920, 1280)
    scene.cycles.samples = 48 if fast else 256
    scene.cycles.use_denoising = True
    scene.render.use_persistent_data = True
    scene.view_settings.view_transform = "AgX"
    looks = [i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items]
    scene.view_settings.look = next((l for l in looks if "Medium High" in l), "None")
    scene.render.image_settings.file_format = "PNG"
    for name in [a for a in ARGS[3:] if a in SHOTS] or SHOTS:
        at, to, lens, exposure, hide = SHOTS[name]
        camera.location = (at[0], -at[1], at[2])
        look = Vector((to[0] - at[0], -(to[1] - at[1]), to[2] - at[2]))
        camera.rotation_euler = (0, 0, 0) if name == "plan" else look.to_track_quat("-Z", "Y").to_euler()
        camera.data.lens = lens
        camera.data.clip_start = 0.02
        scene.view_settings.exposure = exposure
        for o in scene.collection.objects:
            o.hide_render = any(h in o.name for h in hide)
            if name == "plan" and o.type == "LIGHT" and o.data.type == "SUN":  # 天井が無いので、日を消して空の光だけにする
                o.hide_render = True
        bg.inputs["Strength"].default_value = 1.5 if name == "plan" else 4.0
        scene.render.filepath = f"{OUT}/{name}.png"
        bpy.ops.render.render(write_still=True)
    bpy.ops.wm.save_as_mainfile(filepath=f"{OUT}/apartment.blend")
    print("DONE")
    sys.exit()

# ---- 焼く ------------------------------------------------------------------
# 外から見えない面は捨てて、陰影の絵の面積を部屋の中に使う
for o in meshes:
    shell = o["part"] == "room" and o.data.materials[0].name in ("wallpaper", "floor", "ceiling")
    bm = bmesh.new()
    bm.from_mesh(o.data)
    e = 1e-4
    gone = []
    for f in bm.faces:
        c, n = f.calc_center_median(), f.normal
        x, y, z = c.x, -c.y, c.z
        # 壁や天井にぴったり付いた面。外から部屋をのぞくと、黒く見えてしまう
        inside = -e < x < W + e and -e < y < D + e
        stuck = inside and (z > H - e and n.z > 0.5 or x > W - e and n.x > 0.5 or x < e and n.x < -0.5 or y > D - e and n.y < -0.5 or y < e and n.y > 0.5)
        if stuck and o.data.materials[0].name not in ("floor", "ceiling"):
            gone.append(f)
        if not shell:
            continue
        if abs(n.z) < 0.5 and (y < -e or y > D + e):  # 外壁どうしが突き当たる、見えない面
            gone.append(f)
        if (x < -T + e or x > W + T - e or y < -T + e or y > D + T - e) and abs(n.z) < 0.5 or z < -e or z > H + 0.05 \
                or (abs(n.z) > 0.5 and z < e and n.z < 0):
            gone.append(f)
    bmesh.ops.delete(bm, geom=list(set(gone)), context="FACES")
    bm.to_mesh(o.data)
    bm.free()

FINE = {"chair_back": 1.5, "chair_seat": 1.5, "chair_pad": 2.5, "chair_white": 2, "ac_eye": 2.5, "tissue": 2, "core": 4, "print": 4, "panel": 4, "lamp_red": 4, "lamp_green": 9, "washlet": 2, "chrome": 3, "porcelain": 1.3, "slot": 9, "device": 9, "device_cream": 9, "earth": 9, "shade": 9, "satin": 9, "nickel": 6, "inox": 9, "ac_white": 2.5, "ac_line": 2.5, "ac_sensor": 2.5, "purewhite": 2}
joined = join(lambda o: f"{o['part']}-{o.data.materials[0].name}")
baked = [o for o in joined if "glow_" not in o.name]
# 陰影の絵は 2 枚に分ける。room が壁・天井・床、things がそれ以外
SHELL = ("wallpaper", "ceiling", "floor")
sheets = {"room": [o for o in baked if o.data.materials[0].name in SHELL], "things": [o for o in baked if o.data.materials[0].name not in SHELL]}
for objs in sheets.values():
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.data.uv_layers.active = o.data.uv_layers.new(name="light")
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    # 小さな部品は、陰影の画素が粗いと縁に黒い線が出る。その分だけ広い場所を割り当てる
    bpy.ops.object.mode_set(mode="OBJECT")
    for o in objs:
        k = FINE.get(o.data.materials[0].name)
        if k:
            uv = np.empty(len(o.data.loops) * 2, dtype=np.float32)
            layer = o.data.uv_layers["light"].uv
            layer.foreach_get("vector", uv)
            layer.foreach_set("vector", uv * k)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(margin_method="FRACTION", margin=3 / SIZE, rotate=True, shape_method="CONCAVE")
    bpy.ops.object.mode_set(mode="OBJECT")

images = {name: bpy.data.images.new(f"light_{name}", SIZE, SIZE, float_buffer=True) for name in sheets}
facing = {name: bpy.data.images.new(f"facing_{name}", SIZE, SIZE, float_buffer=True, is_data=True) for name in sheets}
undo, targets = [], {name: [] for name in sheets}
for mat in bpy.data.materials:
    if not mat.node_tree:
        continue
    tree = mat.node_tree
    node = tree.nodes.new("ShaderNodeTexImage")
    targets["room" if mat.name in SHELL else "things"].append(node)
    tree.nodes.active = node
    bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    undo.append((tree, node, bsdf, []))
    if not bsdf:
        continue
    for name in ("Normal", "Metallic"):  # 細かい凹凸と金属は、画面側の質感にまかせる
        for link in list(bsdf.inputs[name].links):
            undo[-1][3].append((link.from_socket, link.to_socket))
            tree.links.remove(link)
    undo[-1][3].append(bsdf.inputs["Metallic"].default_value)
    bsdf.inputs["Metallic"].default_value = 0


def aim_at(pictures):
    for name, nodes_ in targets.items():
        for node in nodes_:
            node.image = pictures[name]


# 物ごとに焼くと、その数だけ準備がくり返されて遅い。写しを絵ごとに一つにまとめて焼く
wholes = []
for name, objs in sheets.items():
    bpy.ops.object.select_all(action="DESELECT")
    copies = []
    for o in objs:
        copy = o.copy()
        copy.data = o.data.copy()
        scene.collection.objects.link(copy)
        copy.select_set(True)
        copies.append(copy)
        o.hide_render = True
    bpy.context.view_layer.objects.active = copies[0]
    if len(copies) > 1:
        bpy.ops.object.join()
    copies[0].data.uv_layers.active = copies[0].data.uv_layers["light"]
    wholes.append(copies[0])
for o in wholes:
    o.select_set(True)
start = time.time()
aim_at(images)
scene.cycles.samples = 64 if "fast" in ARGS else 768
bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=4, margin_type="EXTEND", use_clear=True)
print("BAKE", round(time.time() - start), "s")
aim_at(facing)
scene.cycles.samples = 4
bpy.ops.object.bake(type="NORMAL", normal_space="OBJECT", margin=0, use_clear=True)
print("BAKE+NORMAL", round(time.time() - start), "s")
for o in wholes:
    bpy.data.objects.remove(o)
for o in baked:
    o.hide_render = False
for tree, node, bsdf, saved in undo:
    tree.nodes.remove(node)
    if bsdf:
        bsdf.inputs["Metallic"].default_value = saved.pop()
        for a, b in saved:
            tree.links.new(a, b)

# コンポジットのノイズ除去（OIDN）に、面の向きと部品の境目も渡す。隣り合って詰めた別の部品と混ざらない
clean = bpy.data.scenes.new("clean")
clean.render.engine = "CYCLES"
clean.cycles.samples = 1
clean.cycles.use_denoising = False
clean.camera = bpy.data.objects.new("clean", bpy.data.cameras.new("clean"))
clean.collection.objects.link(clean.camera)
clean.render.resolution_x = clean.render.resolution_y = SIZE
clean.render.resolution_percentage = 100
clean.render.use_compositing = True
clean.render.image_settings.file_format = "OPEN_EXR"
os.makedirs(f"{OUT}/textures", exist_ok=True)
temporary = f"{OUT}/light_clean.exr"


def pixels(img):
    px = np.empty(SIZE * SIZE * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(SIZE, SIZE, 4)


def stash(name, rgb):
    """計算した絵を、コンポジットで読める EXR にする。"""
    img = bpy.data.images.new(name, SIZE, SIZE, float_buffer=True, is_data=True)
    img.pixels.foreach_set(np.dstack([rgb, np.ones((SIZE, SIZE))]).astype(np.float32).ravel())
    path = f"{OUT}/{name}.exr"
    img.filepath_raw, img.file_format = path, "OPEN_EXR"
    img.save()
    bpy.data.images.remove(img)
    return path


def fill_edge(px, used):
    """重なって隠れた真っ黒な所と、部品の外側へ、見えている所の明るさを 3 画素だけ広げる。角に黒い線が出なくなる。"""
    valid = used & (px.max(-1) > 0.004)
    for _ in range(3):
        total, count = np.zeros_like(px), np.zeros(valid.shape, dtype=np.float32)
        for step, axis in ((1, 0), (-1, 0), (1, 1), (-1, 1)):
            near = np.roll(valid, step, axis)
            total += np.roll(px, step, axis) * near[..., None]
            count += near
        new = ~valid & (count > 0)
        px[new] = total[new] / count[new][:, None]
        valid |= new
    return px


for name in sheets:
    light_px = pixels(images[name])[..., :3].copy()
    normal = pixels(facing[name])[..., :3].copy()
    used = normal.sum(-1) > 1e-6
    normal = np.where(used[..., None], normal * 2 - 1, 0)
    fill_edge(light_px, used)
    paths = [stash("tmp_light", light_px), stash("tmp_normal", normal), stash("tmp_mask", np.repeat(used[..., None] * 0.8, 3, 2))]
    group = bpy.data.node_groups.new("clean", "CompositorNodeTree")
    group.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    denoise, result = group.nodes.new("CompositorNodeDenoise"), group.nodes.new("NodeGroupOutput")
    for socket, path in zip(("Image", "Normal", "Albedo"), paths):
        node = group.nodes.new("CompositorNodeImage")
        node.image = bpy.data.images.load(path)
        node.image.colorspace_settings.name = "Non-Color"
        group.links.new(node.outputs["Image"], denoise.inputs[socket])
    group.links.new(denoise.outputs["Image"], result.inputs["Image"])
    clean.compositing_node_group = group
    clean.render.filepath = temporary
    bpy.ops.render.render(write_still=True, scene="clean")
    done = bpy.data.images.load(temporary)
    rgb = pixels(done)[..., :3].copy()
    if rgb[used].mean() < 1e-4:
        raise SystemExit("ノイズ除去の結果が真っ黒")
    fill_edge(rgb, used)
    for path in paths + [temporary]:
        os.remove(path)
    bpy.data.images.remove(done)
    print("LIGHT", name, "used", used.mean().round(3), "median", np.median(rgb[used]).round(3), "median before", np.median(light_px[used]).round(3), "over", (rgb.max(-1) > SCALE).mean().round(5))
    v = np.clip(rgb / SCALE, 0, 1)
    v = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)
    out = bpy.data.images.new("out", SIZE, SIZE, alpha=False)
    out.pixels.foreach_set(np.dstack([v, np.ones((SIZE, SIZE))]).astype(np.float32).ravel())
    out.filepath_raw = f"{OUT}/textures/apartment_light_{name}.webp"
    out.file_format = "WEBP"
    out.save(quality=100)  # 可逆。壁のなだらかな明暗に、圧縮の段や色むらを出さない
    size = os.path.getsize(out.filepath_raw)
    if size > 8e6:
        out.save(quality=98)
    print("SAVE", name, round(size / 1e6, 1), "->", round(os.path.getsize(out.filepath_raw) / 1e6, 1), "MB")

tree.links.new(cloth_bsdf.outputs[0], surface)
for o in joined:
    o.data.uv_layers.active = o.data.uv_layers["map"]
    o.data.uv_layers["map"].active_render = True
bpy.ops.export_scene.gltf(filepath=f"{OUT}/apartment.glb", export_format="GLB", export_lights=False, export_cameras=False,
                          export_image_format="WEBP", export_image_quality=82)

# ダブルクリックで開けるビューアー。モデルと陰影の絵を埋め込む
with open(f"{os.path.dirname(os.path.abspath(__file__))}/apartment_viewer.html", encoding="utf-8") as f:
    page = f.read()
for mark, path in (("__MODEL__", "apartment.glb"), ("__LIGHT_ROOM__", "textures/apartment_light_room.webp"), ("__LIGHT_THINGS__", "textures/apartment_light_things.webp")):
    with open(f"{OUT}/{path}", "rb") as f:
        page = page.replace(mark, base64.b64encode(f.read()).decode())
with open(f"{os.path.dirname(ASSETS)}/viewer.html", "w", encoding="utf-8", newline="\n") as f:
    f.write(page)
print("DONE")
