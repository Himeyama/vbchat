"""4人席の喫茶店を作り、陰影を焼いて public/room.glb と public/textures/light.png に書き出す。

blender -b --factory-startup -P scripts/build_room.py -- public

座標は Blender（Z が上、-Y が手前）。画面側では (x, y, z) が (x, z, -y) になる。
material の名前を public/app.js が読んで質感を付ける。
"""
import json
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
SIZE = 4096
SAMPLES = 256
SCALE = 4.0  # 焼いた明るさを割る値。public/app.js の LIGHT_SCALE と同じにする

random.seed(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# 名前: (焼くときの色, 発光の強さ)
MATERIALS = {
    "floor": ((0.09, 0.045, 0.025), 0),
    "moquette": ((0.22, 0.015, 0.025), 0),
    "hinoki": ((0.55, 0.30, 0.12), 0),
    "beam": ((0.07, 0.03, 0.015), 0),
    "brick": ((0.25, 0.10, 0.06), 0),
    "plaster": ((0.75, 0.68, 0.55), 0),
    "ceiling": ((0.5, 0.28, 0.12), 0),
    "plinth": ((0.04, 0.035, 0.03), 0),
    "brass": ((0.6, 0.42, 0.15), 0),
    "ceramic": ((0.8, 0.78, 0.72), 0),
    "leaf": ((0.08, 0.22, 0.04), 0),
    "cup_ceramic": ((0.8, 0.78, 0.72), 0),
    "cup_coffee": ((0.04, 0.015, 0.005), 0),
    "coffee": ((0.04, 0.015, 0.005), 0),
    "glow_shade": ((1.0, 0.78, 0.45), 5.0),
    "glow_window": ((0.85, 0.92, 1.0), 0.6),
}


def material(name):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    color, glow = MATERIALS[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = 0.7
    if glow:
        bsdf.inputs["Emission Color"].default_value = (*color, 1)
        bsdf.inputs["Emission Strength"].default_value = glow
    return mat


def add(bm, name, mat, smooth=False):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material(mat))
    for p in mesh.polygons:
        p.use_smooth = smooth
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def box(mat, center, size, bevel=0.0, rot=None, segments=3):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    if bevel:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=segments, affect="EDGES", profile=0.5)
    if rot:
        bmesh.ops.rotate(bm, matrix=Matrix.Rotation(rot[1], 3, rot[0]), verts=bm.verts)
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    obj = add(bm, mat, mat, smooth=bevel > 0)
    for p in obj.data.polygons:  # 平らな面まで丸めると、映り込みが歪む
        if max(abs(c) for c in p.normal) > 0.999:
            p.use_smooth = False
    return obj


def cylinder(mat, center, r1, r2, height, segments=24, caps=True, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, segments=segments, radius1=r1, radius2=r2, depth=height)
    if bevel:
        rim = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle() > 1.0]
        bmesh.ops.bevel(bm, geom=rim, offset=bevel, segments=2, affect="EDGES")
    bmesh.ops.translate(bm, vec=center, verts=bm.verts)
    obj = add(bm, mat, mat)
    for p in obj.data.polygons:
        p.use_smooth = abs(p.normal.z) < 0.7
    return obj


def sofa(x, y, side, length=1.42):
    """side は背もたれのある向き（-1: 左、1: 右）。x は座面の中心。"""
    box("plinth", (x, y, 0.05), (0.52, length - 0.04, 0.10), 0.008)
    box("moquette", (x, y, 0.23), (0.58, length, 0.26), 0.025)
    for i in (-1, 1):  # 座面のクッション 2 つ
        box("moquette", (x - side * 0.02, y + i * length / 4, 0.405), (0.58, length / 2 - 0.008, 0.11), 0.045)
    bx = x + side * 0.37
    box("moquette", (bx + side * 0.03, y, 0.54), (0.12, length, 0.88), 0.03)
    for i in (-1, 1):  # 背もたれは上下 2 段
        cy = y + i * length / 4
        box("moquette", (bx - side * 0.05, cy, 0.62), (0.13, length / 2 - 0.008, 0.31), 0.055, ("Y", side * 0.09))
        box("moquette", (bx - side * 0.012, cy, 0.915), (0.14, length / 2 - 0.008, 0.25), 0.065, ("Y", side * 0.09))


def table(x, y, width=0.66, length=1.24):
    """まっすぐな天板の机。"""
    box("hinoki", (x, y, 0.6925), (width, length, 0.055), 0.012)
    box("hinoki", (x, y + 0.1, 0.35), (0.14, 0.14, 0.64), 0.012)
    box("plinth", (x, y + 0.1, 0.02), (0.42, 0.5, 0.04), 0.01)


def lathe(mat, x, y, profile, segments=28):
    """(半径, 高さ) の並びを軸のまわりに回す。"""
    bm = bmesh.new()
    rings = [[bm.verts.new((x + r * math.cos(a), y + r * math.sin(a), z))
              for a in (i * math.tau / segments for i in range(segments))] for r, z in profile]
    for low, high in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((low[i], low[j], high[j], high[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return add(bm, mat, mat, smooth=True)


def tube(mat, points, radius, sides=12):
    """点の並びに沿った管。点は X-Z の面に置く。"""
    bm = bmesh.new()
    rings = []
    for i, p in enumerate(points):
        t = (Vector(points[min(i + 1, len(points) - 1)]) - Vector(points[max(i - 1, 0)])).normalized()
        u = Vector((0, 1, 0))
        v = t.cross(u)
        rings.append([bm.verts.new(Vector(p) + (u * math.cos(a) * 1.25 + v * math.sin(a)) * radius)
                      for a in (k * math.tau / sides for k in range(sides))])
    for low, high in zip(rings, rings[1:]):
        for i in range(sides):
            j = (i + 1) % sides
            bm.faces.new((low[i], low[j], high[j], high[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return add(bm, mat, mat, smooth=True)


def cup(x, y, side, z=0.72):
    """脚の付いた厚手のマグと受け皿。side は取っ手の向き（-1: 左、1: 右）。"""
    lathe("ceramic", x, y, [  # 受け皿
        (0.001, z + 0.004), (0.040, z + 0.004), (0.043, z), (0.050, z), (0.074, z + 0.013), (0.0775, z + 0.017),
        (0.076, z + 0.0195), (0.072, z + 0.018), (0.055, z + 0.0095), (0.038, z + 0.008), (0.036, z + 0.0095),
        (0.001, z + 0.0095)])
    b = z + 0.0095
    lathe("ceramic", x, y, [  # 外側、縁、内側
        (0.001, b), (0.031, b), (0.0335, b + 0.003), (0.0335, b + 0.013), (0.030, b + 0.018), (0.0325, b + 0.024),
        (0.0355, b + 0.032), (0.0365, b + 0.080), (0.0385, b + 0.083), (0.0385, b + 0.089), (0.0365, b + 0.0915),
        (0.0335, b + 0.0915), (0.0318, b + 0.089), (0.0305, b + 0.040), (0.026, b + 0.030), (0.001, b + 0.029)])
    lathe("coffee", x, y, [(0.0312, b + 0.075), (0.001, b + 0.075)])
    arc = [(x + side * (0.034 + 0.027 * math.cos(a)), y, b + 0.054 + 0.025 * math.sin(a))
           for a in (math.radians(-90 + i * 12) for i in range(16))]
    tube("ceramic", arc, 0.0052)


def pendant(x, y, z, power=14):
    cylinder("plinth", (x, y, (z + 3.0) / 2), 0.006, 0.006, 3.0 - z, 8)
    cylinder("brass", (x, y, z + 0.13), 0.045, 0.035, 0.09)
    cylinder("brass", (x, y, z + 0.07), 0.09, 0.05, 0.04)
    cylinder("glow_shade", (x, y, z + 0.015), 0.22, 0.07, 0.075, 32, caps=False)
    cylinder("brass", (x, y, z - 0.024), 0.224, 0.224, 0.008, 32, caps=False)
    cylinder("glow_shade", (x, y, z - 0.045), 0.055, 0.075, 0.05)
    light("POINT", (x, y, z - 0.12), power, (1.0, 0.72, 0.42), 0.07)


def light(kind, at, power, color, size, rot=(0, 0, 0)):
    data = bpy.data.lights.new("l", kind)
    data.energy = power
    data.color = color
    if kind == "AREA":
        data.size = size
    else:
        data.shadow_soft_size = size
    obj = bpy.data.objects.new("l", data)
    obj.location = at
    obj.rotation_euler = rot
    scene.collection.objects.link(obj)


def window(x, y, side):
    """side の壁に付く窓。"""
    box("glow_window", (x, y, 1.55), (0.02, 1.0, 1.15))
    for dy in (-0.52, 0, 0.52):
        box("beam", (x - side * 0.03, y + dy, 1.55), (0.05, 0.05, 1.22), 0.006)
    for z in (0.95, 1.55, 2.16):
        box("beam", (x - side * 0.03, y, z), (0.06, 1.14, 0.06), 0.006)
    light("AREA", (x - side * 0.12, y, 1.55), 14, (0.85, 0.92, 1.0), 0.9, (0, side * math.pi / 2, 0))


# 配置。画面（public/app.js）と Worker は、ここから書き出す public/layout.json を読む
COLUMNS = (-1.7, 1.7, -5.1, 5.1)
ROWS = (0.0, 2.4, 4.8)
HALF = 6.6  # 側面の壁
FRONT, BACK = -3.0, 7.7
COUNTER_Y = 7.25

seats, blocks = [], []


def seat(x, y, yaw, height, view, stand, cup_at, handle, row_back=False):
    """Blender の座標で受け取り、画面の座標（z = -y）で覚える。"""
    seats.append({"x": round(x, 3), "z": round(-y, 3), "yaw": yaw, "height": height,
                  "view": [round(view[0], 3), round(-view[1], 3)],
                  "stand": [round(stand[0], 3), round(-stand[1], 3)], "far": row_back,
                  "cup": [round(cup_at[0], 3), round(cup_at[2], 3), round(-cup_at[1], 3)], "handle": handle})


def block(x0, x1, y0, y1):
    blocks.append([round(x0, 3), round(x1, 3), round(-y1, 3), round(-y0, 3)])


def wall(x, y, width):
    """席の奥の壁。縦張りの板に、笠木と柱と幅木。"""
    box("hinoki", (x, y, 0.66), (width, 0.08, 1.32))
    box("beam", (x, y - 0.02, 1.345), (width + 0.12, 0.15, 0.055), 0.012)
    box("beam", (x, y - 0.06, 0.06), (width, 0.03, 0.12), 0.005)
    for dx in (-width / 2, width / 2):
        box("beam", (x + dx, y - 0.01, 0.69), (0.09, 0.13, 1.38), 0.012)


def booth(x, y):
    for s in (-1, 1):
        sofa(x + s * 0.76, y, s)
    table(x, y + 0.05)
    wall(x, y + 0.86, 2.62)
    for s in (-1, 1):
        for dy in (-0.34, 0.36):
            seat(x + s * 0.74, y + dy, -s * math.pi / 2, 0.57, (x, y), (x + s * 0.55, y - 1.15),
                 (x + s * 0.17, y + (-0.3 if dy < 0 else 0.24), 0.72), 1 if s > 0 else -1, dy > 0)
    block(x - 1.24, x + 1.24, y - 0.75, y + 0.92)
    box("plinth", (x + 0.09, y + 0.58, 0.85), (0.19, 0.025, 0.26), 0.004)
    box("ceramic", (x + 0.08, y + 0.5, 0.755), (0.11, 0.05, 0.07), 0.006)
    pendant(x, y + 0.2, 1.95, 22)


def glass(a, b, inward):
    """床から天井までのガラス。a から b まで、細い枠で区切る。"""
    a, b = Vector((*a, 0)), Vector((*b, 0))
    along, length = (b - a).normalized(), (b - a).length
    n = round(length / 1.3)
    turn = ("Z", math.atan2(along.y, along.x))
    mid = (a + b) / 2
    out = -Vector((*inward, 0))
    box("glow_window", (*(mid + out * 0.06).xy, 1.5), (length, 0.02, 3.0), rot=turn)
    for i in range(n + 1):
        q = a + along * (length * i / n)
        box("beam", (q.x, q.y, 1.5), (0.06, 0.07, 3.0), 0.008, rot=turn)
    for z, h in ((0.05, 0.1), (2.3, 0.05), (2.97, 0.1)):
        box("beam", (mid.x, mid.y, z), (length, 0.08, h), 0.008, rot=turn)


# 床・天井と、まわりの全面ガラス
middle, depth = (FRONT + BACK) / 2, BACK - FRONT
box("floor", (0, middle, -0.05), (HALF * 2 + 0.2, depth, 0.1))
box("ceiling", (0, middle, 3.05), (HALF * 2, depth, 0.1))
glass((-HALF, BACK), (HALF, BACK), (0, -1))
glass((-HALF, FRONT), (HALF, FRONT), (0, 1))
glass((-HALF, FRONT), (-HALF, BACK), (1, 0))
glass((HALF, FRONT), (HALF, BACK), (-1, 0))
for side in (-1, 1):  # ガラス越しの光
    for y in (0.0, 2.6, 5.2):
        light("AREA", (side * (HALF - 0.2), y, 1.6), 22, (0.9, 0.94, 1.0), 1.6, (0, side * math.pi / 2, 0))
for y in (-1.4, 1.2, 3.6, 6.0):
    box("beam", (0, y, 2.84), (HALF * 2 - 0.1, 0.18, 0.24), 0.012)
for x in (-3.4, -1.75, 0, 1.75, 3.4):
    box("beam", (x, middle, 2.96), (0.13, depth - 0.2, 0.12), 0.01)

# テーブルは 4 人のボックス席 12 卓（48 席）
for y in ROWS:
    for x in COLUMNS:
        booth(x, y)

# 窓向きのカウンター 12 席
def chair(x, y):
    """背もたれを手前（-Y）にした、赤い張地の木の椅子。"""
    for dx in (-0.19, 0.19):
        box("hinoki", (x + dx, y + 0.17, 0.235), (0.04, 0.045, 0.47), 0.01)
        box("hinoki", (x + dx, y - 0.2, 0.235), (0.04, 0.05, 0.48), 0.01, ("X", -0.06))
        box("hinoki", (x + dx, y - 0.232, 0.74), (0.04, 0.045, 0.56), 0.012, ("X", 0.1))
        box("hinoki", (x + dx, y, 0.44), (0.035, 0.38, 0.05), 0.006)
    box("moquette", (x, y, 0.495), (0.44, 0.42, 0.075), 0.028)
    box("moquette", (x, y - 0.232, 0.8), (0.35, 0.05, 0.44), 0.022, ("X", 0.1))


box("hinoki", (0, COUNTER_Y, 0.85), (8.6, 0.48, 0.05), 0.012)
box("beam", (0, COUNTER_Y + 0.2, 0.79), (8.6, 0.06, 0.08), 0.008)
for x in (-4.2, -1.4, 1.4, 4.2):
    box("beam", (x, COUNTER_Y + 0.12, 0.42), (0.09, 0.09, 0.83), 0.01)
for i in range(12):
    x, y = -3.74 + i * 0.68, COUNTER_Y - 0.42
    chair(x, y)
    seat(x, y + 0.02, math.pi, 0.64, (x, y), (x, y - 0.6), (x + 0.16, COUNTER_Y - 0.1, 0.875), 1)
    block(x - 0.2, x + 0.2, y - 0.24, y + 0.2)
for x in (-3.4, -0.68, 2.04, 4.0):  # 品書きの札
    box("hinoki", (x, COUNTER_Y + 0.14, 0.9), (0.16, 0.06, 0.05), 0.006)
    box("ceramic", (x, COUNTER_Y + 0.14, 0.99), (0.14, 0.008, 0.14), 0.002)
block(-4.3, 4.3, COUNTER_Y - 0.24, COUNTER_Y + 0.24)
for x in (-3.4, -1.7, 0, 1.7, 3.4):
    pendant(x, COUNTER_Y, 2.0, 16)

light("AREA", (0, -2.2, 2.6), 40, (1.0, 0.86, 0.68), 2.4, (math.radians(55), 0, 0))
for x in (-3.4, 3.4):
    for y in (0.5, 4.0):
        light("AREA", (x, y, 2.68), 24, (1.0, 0.82, 0.6), 3.0)

with open(f"{OUT}/layout.json", "w", encoding="utf-8", newline="\n") as f:
    json.dump({"seats": seats, "blocks": blocks, "bounds": [-HALF + 0.25, HALF - 0.25, -BACK + 0.2, -FRONT - 0.2]}, f)

world = bpy.data.worlds.new("w")
scene.world = world

# 貼る絵の UV（1 = 1 m の箱型の投影。丸太は筒型）
for obj in [o for o in scene.collection.objects if o.type == "MESH"]:
    uv = obj.data.uv_layers.new(name="map")
    co = [v.co for v in obj.data.vertices]
    size = [max(c[i] for c in co) - min(c[i] for c in co) for i in range(3)]
    name = obj.data.materials[0].name
    wood = name in ("hinoki", "beam", "ceiling")
    for poly in obj.data.polygons:
        n = poly.normal
        axis = max(range(3), key=lambda i: abs(n[i]))
        u, v = [i for i in range(3) if i != axis]
        if wood and size[v] > size[u]:
            u, v = v, u
        for li in poly.loop_indices:
            p = obj.data.vertices[obj.data.loops[li].vertex_index].co
            if name == "glow_window":
                uv.data[li].uv = ((p.x + p.y) / 4, p.z / 3)
            else:
                uv.data[li].uv = (p[u], p[v])

# material ごとにまとめる
groups = {}
for obj in [o for o in scene.collection.objects if o.type == "MESH"]:
    groups.setdefault(obj.data.materials[0].name, []).append(obj)
joined = []
for name, objs in groups.items():
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    objs[0].name = name
    joined.append(objs[0])

# 陰影の UV。手前の席ほど細かく焼けるように、大きさを決めてから詰める
baked = [o for o in joined if not o.name.startswith("glow_")]
bpy.ops.object.select_all(action="DESELECT")
for o in baked:
    o.data.uv_layers.new(name="light")
    o.data.uv_layers.active = o.data.uv_layers["light"]
    o.select_set(True)
bpy.context.view_layer.objects.active = baked[0]
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0)
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.average_islands_scale()
for o in baked:
    bm = bmesh.from_edit_mesh(o.data)
    layer = bm.loops.layers.uv["light"]
    done = set()
    for face in bm.faces:
        if face.index in done:
            continue
        island, stack = [face], [face]
        done.add(face.index)
        while stack:
            f = stack.pop()
            for e in f.edges:
                for g in e.link_faces:
                    if g.index in done:
                        continue
                    a = {l.vert.index: l[layer].uv for l in f.loops if l.vert in e.verts}
                    b = {l.vert.index: l[layer].uv for l in g.loops if l.vert in e.verts}
                    if all((a[k] - b[k]).length < 1e-5 for k in a):
                        done.add(g.index)
                        island.append(g)
                        stack.append(g)
        c = sum((f.calc_center_median() for f in island), Vector()) / len(island)
        k = 1.8 if c.z < 1.3 else 1.0  # 人の目の高さより下を細かく
        uvs = [l[layer] for f in island for l in f.loops]
        mid = sum((u.uv for u in uvs), Vector((0, 0))) / len(uvs)
        for u in uvs:
            u.uv = mid + (u.uv - mid) * k
    bmesh.update_edit_mesh(o.data)
bpy.ops.uv.select_all(action="SELECT")
bpy.ops.uv.pack_islands(margin=0.0015, rotate=True)
bpy.ops.object.mode_set(mode="OBJECT")

# 焼く
scene.render.engine = "CYCLES"
prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI"):
    try:
        prefs.compute_device_type = kind
    except TypeError:
        continue
    prefs.get_devices()
    gpus = [d for d in prefs.devices if d.type == kind]
    if gpus:
        for d in prefs.devices:
            d.use = d.type == kind
        scene.cycles.device = "GPU"
        print("GPU", kind)
        break
scene.cycles.samples = SAMPLES
scene.cycles.sample_clamp_indirect = 8

image = bpy.data.images.new("light", SIZE, SIZE, float_buffer=True)
for mat in bpy.data.materials:
    node = mat.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    mat.node_tree.nodes.active = node
bpy.ops.object.select_all(action="DESELECT")
for o in baked:
    o.select_set(True)
bpy.context.view_layer.objects.active = baked[0]
bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, margin=6, use_clear=True)

# ノイズを軽くならして、sRGB の曲線で 8 bit にする
import numpy as np  # Blender に同梱

px = np.empty(SIZE * SIZE * 4, dtype=np.float32)
image.pixels.foreach_get(px)
px = px.reshape(SIZE, SIZE, 4)
rgb = px[..., :3]
used = (rgb.sum(-1) > 1e-6).astype(np.float32)
total, weight = np.zeros_like(rgb), np.zeros_like(used)
for dy in range(-2, 3):
    for dx in range(-2, 3):  # 近くの似た明るさだけを混ぜる
        other = np.roll(rgb, (dy, dx), (0, 1))
        near = np.exp(-(dx * dx + dy * dy) / 4) * np.roll(used, (dy, dx), (0, 1))
        near = near * np.exp(-np.abs(other - rgb).sum(-1) / (0.15 * rgb.sum(-1) + 0.03))
        total += other * near[..., None]
        weight += near
rgb = np.where(weight[..., None] > 0, total / np.maximum(weight, 1e-6)[..., None], rgb)
v = np.clip(rgb / SCALE, 0, 1)
v = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)
out = bpy.data.images.new("out", SIZE, SIZE, alpha=False)
out.pixels.foreach_set(np.dstack([v, np.ones((SIZE, SIZE))]).astype(np.float32).ravel())
out.filepath_raw = f"{OUT}/textures/light.webp"
out.file_format = "WEBP"
out.save(quality=92)

# 見本のカップ（受け皿の底が原点、取っ手は +X）
before = set(scene.collection.objects)
cup(0, 0, 1, 0.0)
groups = {}
for o in set(scene.collection.objects) - before:
    name = "cup_" + o.data.materials[0].name
    o.data.materials[0] = material(name)
    groups.setdefault(name, []).append(o)
for name, objs in groups.items():
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    objs[0].name = name

# 書き出す（UV は map が 0、light が 1）
for o in joined:
    o.data.uv_layers.active = o.data.uv_layers["map"]
bpy.ops.export_scene.gltf(filepath=f"{OUT}/room.glb", export_format="GLB", export_lights=False, export_cameras=False)
print("DONE")
