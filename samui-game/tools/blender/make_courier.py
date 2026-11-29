"""Courier scooter and rider (yellow and black, delivery box), built in Blender
after the reference sheet the player supplied, exported as glTF.

  blender -b -P tools/blender/make_courier.py -- models/courier_scooter.glb [preview.png] [preview_back.png]

Also saves tools/blender/courier_scooter.blend for editing by hand.

Blender axes: X right, Y forward, Z up; exported with the scooter facing -Z
(forward in Godot). Origin on the ground between the wheels.
Objects: ScooterBody, WheelFront, WheelRear, Rider (same names as the first
scooter so the game can swap them).
Colours from the sheet: yellow #FBC02D, black #212121, white #FFFFFF.
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
OUT = argv[0] if argv else "courier_scooter.glb"
PREVIEWS = argv[1:]

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def mat(name, rgb, rough=0.5, metal=0.0, emit=None, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = 2.0
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
        m.blend_method = "BLEND"
    return m


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c)


M = {
    "yellow": mat("Paint_Yellow", srgb("fbc02d"), 0.28, 0.15),
    "black": mat("Paint_Black", srgb("212121"), 0.35, 0.2),
    "plastic": mat("Plastic_Black", srgb("1a1a1a"), 0.7),
    "rubber": mat("Rubber", srgb("0d0d0d"), 0.9),
    "seat": mat("Seat", srgb("161616"), 0.6),
    "chrome": mat("Chrome", srgb("d9d9d9"), 0.15, 1.0),
    "alu": mat("Aluminium", srgb("8c9094"), 0.35, 1.0),
    "rim": mat("Rim_Black", srgb("1c1c1c"), 0.35, 0.5),
    "headlight": mat("Headlight", srgb("f5f8ff"), 0.05, 0.0, emit=srgb("fff6e0")),
    "drl": mat("DRL", srgb("ffffff"), 0.1, 0.0, emit=srgb("ffffff")),
    "taillight": mat("Taillight", srgb("b0100c"), 0.15, 0.0, emit=srgb("ff1a10")),
    "indicator": mat("Indicator", srgb("ff8c10"), 0.2),
    "plate": mat("Plate", srgb("f2f2ea"), 0.6),
    "mirror": mat("Mirror", srgb("9fb0bf"), 0.05, 1.0),
    "box": mat("Box_Yellow", srgb("fbc02d"), 0.45),
    "box_print": mat("Box_Print", srgb("212121"), 0.5),
    # rider
    "skin": mat("Skin", srgb("c99a74"), 0.6),
    "jacket": mat("Jacket_Navy", srgb("1f2a44"), 0.8),
    "jacket_dark": mat("Jacket_NavyDark", srgb("151d30"), 0.85),
    "logo": mat("Logo_Yellow", srgb("fbc02d"), 0.5),
    "pants": mat("Pants_Black", srgb("1b1c1e"), 0.85),
    "shoe": mat("Sneaker_Grey", srgb("5a5d61"), 0.7),
    "sole": mat("Sole_White", srgb("e8e8e4"), 0.6),
    "glove": mat("Glove_Black", srgb("111111"), 0.6),
    "helmet": mat("Helmet_Yellow", srgb("fbc02d"), 0.2, 0.1),
    "helmet_trim": mat("Helmet_Black", srgb("1a1a1a"), 0.4),
    "visor": mat("Visor", srgb("d8e6f0"), 0.03, 0.0, alpha=0.3),
    "bag": mat("Backpack", srgb("2a2a2c"), 0.75),
    "hair": mat("Hair", srgb("2a1c12"), 0.8),
}


# ------------------------------------------------------------------ helpers
def link(obj):
    scene.collection.objects.link(obj)
    return obj


def new_obj(name, bm, material=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = link(bpy.data.objects.new(name, me))
    if material:
        o.data.materials.append(material)
    return o


def apply_mods(o):
    bpy.context.view_layer.objects.active = o
    for s in bpy.context.view_layer.objects:
        s.select_set(s == o)
    for m in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=m.name)


def smooth(o, levels=2, bevel=0.0, segments=2):
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width = bevel
        b.segments = segments
    if levels:
        s = o.modifiers.new("subsurf", "SUBSURF")
        s.levels = levels
        s.render_levels = levels
    apply_mods(o)
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def box(name, size, loc, material, rot=(0, 0, 0), taper=None, levels=2, bevel=0.0):
    """Box with optional taper {'top': (sx, sy), 'front': (sx, sz)} then subdivided."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        x, y, z = v.co
        if taper:
            if "top" in taper and z > 0:
                x *= taper["top"][0]
                y *= taper["top"][1]
            if "front" in taper and y > 0:
                x *= taper["front"][0]
                z *= taper["front"][1]
            if "shift_top" in taper and z > 0:
                y += taper["shift_top"]
        v.co = Vector((x * size[0], y * size[1], z * size[2]))
    o = new_obj(name, bm, material)
    o.location = loc
    o.rotation_euler = rot
    smooth(o, levels, bevel)
    return o


def cyl(name, r, depth, loc, material, rot=(0, 0, 0), verts=24, r2=None, levels=0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r, radius2=r if r2 is None else r2, depth=depth)
    o = new_obj(name, bm, material)
    o.location = loc
    o.rotation_euler = rot
    if levels:
        smooth(o, levels)
    else:
        for p in o.data.polygons:
            p.use_smooth = True
    return o


def sphere(name, r, loc, material, scale=(1, 1, 1), segs=24):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=segs // 2, radius=r)
    o = new_obj(name, bm, material)
    o.location = loc
    o.scale = scale
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def torus(name, R, r, loc, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=R, minor_radius=r, major_segments=40, minor_segments=14,
                                     location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.data.materials.append(material)
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def join(name, objs, origin=None):
    for o in objs:
        bpy.context.view_layer.objects.active = o
        for s in bpy.context.view_layer.objects:
            s.select_set(s == o)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    o = bpy.context.active_object
    o.name = name
    o.data.name = name
    if origin is not None:
        scene.cursor.location = origin
        bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    return o


def text_mesh(name, body, size, loc, rot, material, extrude=0.004):
    bpy.ops.object.text_add(location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.data.body = body
    o.data.size = size
    o.data.extrude = extrude
    o.data.align_x = "CENTER"
    o.data.align_y = "CENTER"
    o.data.shear = 0.25
    bpy.ops.object.convert(target="MESH")
    o = bpy.context.active_object
    o.data.materials.clear()
    o.data.materials.append(material)
    return o


# ------------------------------------------------------------------ scooter
R_WHEEL = 0.28
FRONT_Y, REAR_Y = 0.66, -0.6


def wheel(name, y):
    parts = []
    c = Vector((0, y, R_WHEEL))
    rot = (0, math.pi / 2, 0)
    parts.append(torus(name + "_tire", R_WHEEL - 0.075, 0.075, c, M["rubber"], rot))
    parts.append(cyl(name + "_rim", R_WHEEL - 0.12, 0.1, c, M["rim"], rot, verts=32))
    parts.append(cyl(name + "_lip", R_WHEEL - 0.11, 0.11, c, M["rim"], rot, verts=32))
    parts.append(cyl(name + "_hub", 0.06, 0.15, c, M["alu"], rot))
    parts.append(cyl(name + "_disc", 0.12, 0.012, c + Vector((-0.06, 0, 0)), M["chrome"], rot, verts=32))
    for k in range(6):  # Y-spokes, black like the sheet
        a = k * 2 * math.pi / 6
        d = Vector((0, math.cos(a), math.sin(a)))
        parts.append(box(f"{name}_spoke{k}", (0.04, 0.13, 0.03), c + d * 0.1, M["rim"], rot=(a, 0, 0), levels=1))
    return join(name, parts, origin=c)


body = []
# --- front: upright yellow leg shield with the round LED headlight in it
body.append(box("apron", (0.46, 0.16, 0.74), (0, 0.48, 0.74), M["yellow"], rot=(math.radians(-12), 0, 0),
                taper={"top": (0.74, 1.0)}, bevel=0.04))
body.append(box("apron_back", (0.38, 0.06, 0.62), (0, 0.38, 0.72), M["black"], rot=(math.radians(-12), 0, 0), bevel=0.02))
HL = Vector((0, 0.575, 0.9))
body.append(cyl("hl_ring", 0.105, 0.05, HL, M["black"], rot=(math.radians(78), 0, 0), verts=40))
body.append(cyl("hl_chrome", 0.092, 0.055, HL + Vector((0, 0.005, 0)), M["chrome"], rot=(math.radians(78), 0, 0), verts=40))
body.append(cyl("hl_lens", 0.078, 0.06, HL + Vector((0, 0.01, 0)), M["headlight"], rot=(math.radians(78), 0, 0), verts=40))
body.append(torus("hl_drl", 0.088, 0.008, HL + Vector((0, 0.04, 0.008)), M["drl"], rot=(math.radians(78), 0, 0)))
for sx in (-1, 1):
    body.append(box(f"indicator_f{sx}", (0.07, 0.03, 0.03), (sx * 0.17, 0.6, 1.05), M["indicator"], levels=1))
# black handlebar cover with a small round dash, round mirrors on stalks
body.append(box("bar_cover", (0.5, 0.2, 0.12), (0, 0.47, 1.12), M["black"], taper={"top": (0.9, 0.8)}, bevel=0.03))
body.append(cyl("dash", 0.06, 0.02, (0, 0.44, 1.185), M["mirror"], rot=(math.radians(-25), 0, 0), verts=24))
for sx in (-1, 1):
    body.append(cyl(f"bar{sx}", 0.012, 0.16, (sx * 0.3, 0.47, 1.11), M["chrome"], rot=(0, math.pi / 2, 0)))
    body.append(cyl(f"grip{sx}", 0.021, 0.12, (sx * 0.4, 0.47, 1.11), M["rubber"], rot=(0, math.pi / 2, 0), verts=16))
    body.append(box(f"lever{sx}", (0.15, 0.015, 0.01), (sx * 0.38, 0.53, 1.12), M["alu"], levels=0))
    body.append(cyl(f"mirror_stalk{sx}", 0.008, 0.22, (sx * 0.29, 0.46, 1.24), M["black"], rot=(0, sx * 0.3, 0), verts=8))
    body.append(cyl(f"mirror{sx}", 0.055, 0.02, (sx * 0.33, 0.46, 1.36), M["black"], rot=(math.radians(80), 0, 0), verts=24))
    body.append(cyl(f"mirror_glass{sx}", 0.047, 0.022, (sx * 0.33, 0.47, 1.36), M["mirror"], rot=(math.radians(80), 0, 0), verts=24))
# yellow front mudguard hugging the tyre, black fork
bpy.ops.mesh.primitive_torus_add(major_radius=R_WHEEL + 0.035, minor_radius=0.055, major_segments=48, minor_segments=10,
                                 location=(0, FRONT_Y, R_WHEEL), rotation=(0, math.pi / 2, 0))
fender = bpy.context.active_object
fender.name = "fender_f"
bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
bm = bmesh.new()
bm.from_mesh(fender.data)
bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < 0.08 or v.co.y < -0.1], context="VERTS")
bm.to_mesh(fender.data)
bm.free()
fender.scale = (2.4, 1.0, 1.0)
fender.data.materials.append(M["yellow"])
for p in fender.data.polygons:
    p.use_smooth = True
body.append(fender)
for sx in (-1, 1):
    body.append(cyl(f"fork{sx}", 0.028, 0.42, (sx * 0.08, FRONT_Y - 0.06, 0.46), M["black"], rot=(math.radians(-12), 0, 0), verts=12))
# --- middle: black floorboard and frame
body.append(box("floor", (0.36, 0.52, 0.08), (0, 0.12, 0.33), M["black"], bevel=0.02, levels=1))
for i in range(5):
    body.append(box(f"floor_rib{i}", (0.3, 0.02, 0.012), (0, -0.06 + i * 0.09, 0.375), M["rubber"], levels=0))
body.append(box("underbody", (0.28, 0.62, 0.12), (0, 0.04, 0.26), M["plastic"], bevel=0.02))
# --- rear: yellow side panels over a black lower body
body.append(box("rear_lower", (0.34, 0.9, 0.2), (0, -0.33, 0.47), M["black"], taper={"front": (0.85, 0.8)}, bevel=0.03))
body.append(box("rear_panel", (0.36, 0.86, 0.22), (0, -0.33, 0.64), M["yellow"],
                taper={"top": (0.88, 0.94), "front": (0.82, 0.7)}, bevel=0.04))
for sx in (-1, 1):   # side decal: two slanted black speed bars
    for k in range(2):
        body.append(box(f"decal{sx}{k}", (0.008, 0.18 - k * 0.05, 0.022), (sx * 0.179, -0.28 - k * 0.04, 0.66 - k * 0.04),
                        M["box_print"], rot=(math.radians(-10), 0, 0), levels=0))
# long black seat
body.append(box("seat", (0.33, 0.76, 0.12), (0, -0.25, 0.81), M["seat"], taper={"top": (0.92, 0.95)}, bevel=0.045))
# rear rack (black tubes) carrying the delivery box
for sx in (-1, 1):
    body.append(cyl(f"rack_side{sx}", 0.014, 0.5, (sx * 0.17, -0.78, 0.86), M["black"], rot=(math.radians(90), 0, 0), verts=8))
    body.append(cyl(f"rack_strut{sx}", 0.014, 0.3, (sx * 0.17, -0.7, 0.72), M["black"], rot=(math.radians(35), 0, 0), verts=8))
for y in (-0.58, -0.98):
    body.append(cyl(f"rack_cross{y}", 0.014, 0.36, (0, y, 0.86), M["black"], rot=(0, math.pi / 2, 0), verts=8))
# delivery box: yellow, black corner trim, "FAST DELIVERY" on the back and sides
BX = Vector((0, -0.8, 1.11))
BS = Vector((0.5, 0.44, 0.48))
body.append(box("box", tuple(BS), tuple(BX), M["box"], bevel=0.02, levels=0))
for sx in (-1, 1):
    for sy in (-1, 1):
        body.append(box(f"box_edge{sx}{sy}", (0.026, 0.026, BS.z - 0.01), (sx * (BS.x / 2 - 0.006), BX.y + sy * (BS.y / 2 - 0.006), BX.z), M["box_print"], levels=0))
body.append(box("box_lid_seam", (BS.x + 0.01, BS.y + 0.01, 0.015), (0, BX.y, BX.z + BS.z / 2 - 0.06), M["box_print"], levels=0))
body.append(box("box_handle", (0.16, 0.025, 0.025), (0, BX.y - BS.y / 2 - 0.012, BX.z + 0.14), M["box_print"], levels=1))
# lettering: back face looks along -Y, side faces along +-X
back_rot = (math.radians(90), 0, 0)
body.append(text_mesh("txt_back1", "FAST", 0.11, (0, BX.y - BS.y / 2 - 0.002, BX.z + 0.05), back_rot, M["box_print"]))
body.append(text_mesh("txt_back2", "DELIVERY", 0.075, (0, BX.y - BS.y / 2 - 0.002, BX.z - 0.06), back_rot, M["box_print"]))
body.append(box("txt_back_line", (0.3, 0.004, 0.012), (0, BX.y - BS.y / 2 - 0.003, BX.z - 0.13), M["box_print"], levels=0))
for sx in (-1, 1):
    side_rot = (math.radians(90), 0, sx * math.pi / 2)
    body.append(text_mesh(f"txt_side1{sx}", "FAST", 0.1, (sx * (BS.x / 2 + 0.002), BX.y, BX.z + 0.05), side_rot, M["box_print"]))
    body.append(text_mesh(f"txt_side2{sx}", "DELIVERY", 0.068, (sx * (BS.x / 2 + 0.002), BX.y, BX.z - 0.05), side_rot, M["box_print"]))
# rear light, plate, mudguard; motor in the rear hub side
body.append(box("taillight", (0.2, 0.04, 0.06), (0, -0.8, 0.64), M["taillight"], levels=1))
for sx in (-1, 1):
    body.append(box(f"indicator_r{sx}", (0.05, 0.03, 0.03), (sx * 0.15, -0.79, 0.62), M["indicator"], levels=1))
body.append(box("rear_fender", (0.15, 0.22, 0.2), (0, -0.82, 0.5), M["black"], rot=(math.radians(25), 0, 0), bevel=0.02))
body.append(box("plate", (0.17, 0.01, 0.1), (0, -0.92, 0.46), M["plate"], rot=(math.radians(15), 0, 0), levels=0))
body.append(box("swingarm", (0.06, 0.5, 0.12), (-0.15, -0.42, 0.3), M["black"], bevel=0.02))
body.append(cyl("shock", 0.025, 0.32, (0.15, -0.6, 0.46), M["black"], rot=(math.radians(20), 0, 0), verts=10))
body.append(cyl("exhaust", 0.04, 0.42, (0.16, -0.6, 0.3), M["chrome"], rot=(math.radians(82), 0, 0), verts=16))
body.append(cyl("kickstand", 0.012, 0.3, (-0.12, -0.1, 0.18), M["alu"], rot=(math.radians(-60), math.radians(20), 0), verts=8))

scooter = join("ScooterBody", body, origin=(0, 0, 0))
wf = wheel("WheelFront", FRONT_Y)
wr = wheel("WheelRear", REAR_Y)


# ------------------------------------------------------------------ courier
J = {
    "pelvis": ((0, -0.24, 0.92), 0.15, 0.11),
    "spine": ((0, -0.26, 1.07), 0.145, 0.105),
    "chest": ((0, -0.22, 1.24), 0.175, 0.115),
    "neck": ((0, -0.17, 1.43), 0.055, 0.055),
    "head_base": ((0, -0.15, 1.48), 0.06, 0.06),
}
for s, sx in (("L", -1), ("R", 1)):
    J.update({
        f"shoulder{s}": ((sx * 0.2, -0.19, 1.37), 0.07, 0.07),
        f"elbow{s}": ((sx * 0.29, 0.08, 1.17), 0.055, 0.055),
        f"wrist{s}": ((sx * 0.37, 0.4, 1.12), 0.038, 0.034),
        f"hand{s}": ((sx * 0.39, 0.47, 1.11), 0.046, 0.032),
        f"hip{s}": ((sx * 0.1, -0.2, 0.88), 0.095, 0.095),
        f"knee{s}": ((sx * 0.17, 0.24, 0.92), 0.064, 0.064),
        f"ankle{s}": ((sx * 0.15, 0.19, 0.47), 0.046, 0.046),
        f"toe{s}": ((sx * 0.15, 0.34, 0.42), 0.05, 0.038),
    })
E = [("pelvis", "spine"), ("spine", "chest"), ("chest", "neck"), ("neck", "head_base")]
for s in "LR":
    E += [("chest", f"shoulder{s}"), (f"shoulder{s}", f"elbow{s}"), (f"elbow{s}", f"wrist{s}"), (f"wrist{s}", f"hand{s}"),
          ("pelvis", f"hip{s}"), (f"hip{s}", f"knee{s}"), (f"knee{s}", f"ankle{s}"), (f"ankle{s}", f"toe{s}")]
names = list(J)
me = bpy.data.meshes.new("body")
me.from_pydata([J[n][0] for n in names], [(names.index(a), names.index(b)) for a, b in E], [])
bodyo = link(bpy.data.objects.new("body", me))
bodyo.modifiers.new("skin", "SKIN")
for i, n in enumerate(names):
    sv = bodyo.data.skin_vertices[0].data[i]
    sv.radius = (J[n][1], J[n][2])
    sv.use_root = n == "pelvis"
sub = bodyo.modifiers.new("sub", "SUBSURF")
sub.levels = 2
apply_mods(bodyo)
SLOTS = ("skin", "jacket", "jacket_dark", "pants", "shoe", "sole", "glove", "logo")
for k in SLOTS:
    bodyo.data.materials.append(M[k])
slot = {k: i for i, k in enumerate(SLOTS)}


def near(p, name, r):
    return (Vector(p) - Vector(J[name][0])).length < r


for poly in bodyo.data.polygons:
    poly.use_smooth = True
    c = poly.center
    nrm = poly.normal
    on_leg = c.z < 0.95 and abs(c.x) > 0.03 and c.y > -0.15 or c.z < 0.82
    if c.z > 1.41:
        m = "skin"
    elif near(c, "handL", 0.075) or near(c, "handR", 0.075):
        m = "glove"
    elif near(c, "wristL", 0.05) or near(c, "wristR", 0.05):
        m = "jacket_dark"                                     # ribbed cuffs
    elif c.z < 0.52 and c.y > 0.12:
        m = "sole" if c.z < 0.39 else "shoe"
    elif on_leg:
        m = "pants"
    else:
        m = "jacket"
    poly.material_index = slot[m]

rider = [bodyo]
rider.append(box("zip", (0.012, 0.01, 0.42), (0, -0.098, 1.17), M["jacket_dark"], rot=(math.radians(-8), 0, 0), levels=0))
rider.append(box("chest_logo", (0.07, 0.008, 0.035), (0.085, -0.085, 1.29), M["logo"], rot=(math.radians(-10), 0, 0), levels=0))
# hood bunched behind the neck
rider.append(sphere("hood", 0.1, (0, -0.27, 1.43), M["jacket"], scale=(1.25, 0.75, 0.6)))
# backpack between rider and box, with shoulder straps
rider.append(box("backpack", (0.3, 0.14, 0.38), (0, -0.43, 1.2), M["bag"], bevel=0.03))
rider.append(box("backpack_pocket", (0.22, 0.05, 0.16), (0, -0.51, 1.1), M["bag"], bevel=0.02))
for sx in (-1, 1):
    rider.append(box(f"strap{sx}", (0.045, 0.2, 0.02), (sx * 0.12, -0.24, 1.33), M["bag"], rot=(math.radians(-25), 0, 0), levels=0))
# head and face
HC = Vector((0, -0.13, 1.585))
rider.append(sphere("head", 0.105, HC, M["skin"], scale=(0.9, 1.0, 1.1)))
rider.append(sphere("nose", 0.022, HC + Vector((0, 0.1, -0.02)), M["skin"], scale=(0.8, 1.0, 1.2), segs=12))
for sx in (-1, 1):
    rider.append(sphere(f"ear{sx}", 0.025, HC + Vector((sx * 0.095, -0.01, 0.0)), M["skin"], scale=(0.5, 1, 1.3), segs=12))
    rider.append(sphere(f"eye{sx}", 0.012, HC + Vector((sx * 0.035, 0.095, 0.02)), M["helmet_trim"], segs=10))
rider.append(box("hair", (0.17, 0.06, 0.05), HC + Vector((0, -0.09, -0.05)), M["hair"], levels=1))
# yellow open-face helmet with black trim and a clear flip-down visor
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.14)
cut = [v for v in bm.verts if v.co.z < -0.02 + (0.07 if v.co.y > 0.02 else -0.06)]
bmesh.ops.delete(bm, geom=cut, context="VERTS")
helmet = new_obj("helmet", bm, M["helmet"])
for p in helmet.data.polygons:
    p.use_smooth = True
sol = helmet.modifiers.new("solid", "SOLIDIFY")
sol.thickness = 0.014
helmet.location = HC + Vector((0, -0.01, 0.03))
helmet.scale = (0.93, 1.06, 1.0)
apply_mods(helmet)
rider.append(helmet)
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=0.15)
keep = lambda v: v.co.y > 0.05 and -0.06 < v.co.z < 0.08
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not keep(v)], context="VERTS")
visor = new_obj("visor", bm, M["visor"])
for p in visor.data.polygons:
    p.use_smooth = True
visor.location = HC + Vector((0, 0.0, 0.0))
visor.scale = (0.95, 1.05, 1.0)
rider.append(visor)
for sx in (-1, 1):
    rider.append(cyl(f"visor_pivot{sx}", 0.018, 0.012, HC + Vector((sx * 0.128, 0.04, 0.05)), M["helmet_trim"], rot=(0, math.pi / 2, 0)))
rider_obj = join("Rider", rider, origin=(0, 0, 0))

# ------------------------------------------------------------------ export
bpy.ops.object.select_all(action="SELECT")
bpy.ops.export_scene.gltf(filepath=OUT, export_format="GLB", use_selection=True, export_yup=True,
                          export_apply=True, export_materials="EXPORT")
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.dirname(os.path.abspath(__file__)), "courier_scooter.blend"))
print("exported", OUT, {o.name: len(o.data.polygons) for o in scene.objects if o.type == "MESH"})

# ------------------------------------------------------------------ previews (3/4 front, 3/4 back)
if PREVIEWS:
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    link(cam)
    cam.data.lens = 45
    scene.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 4
    sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(140))
    link(sun)
    fill = bpy.data.objects.new("fill", bpy.data.lights.new("fill", "AREA"))
    fill.data.energy = 150
    fill.data.size = 3
    fill.location = (-2, -2.5, 2.5)
    fill.rotation_euler = (Vector((0, 0, 0.7)) - fill.location).to_track_quat("-Z", "Y").to_euler()
    link(fill)
    bpy.ops.mesh.primitive_plane_add(size=20)
    bpy.context.active_object.data.materials.append(mat("Ground", srgb("d8d8d4"), 0.9))
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (*srgb("e8e8e8"), 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.9
    scene.world = world
    scene.view_settings.view_transform = "Standard"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 48
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 900
    for path, loc in zip(PREVIEWS, [(2.5, 2.5, 1.7), (-2.3, -2.7, 1.8), (3.2, 0.0, 1.0)]):
        cam.location = loc
        cam.rotation_euler = (Vector((0, -0.1, 0.85)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        print("preview", path)
