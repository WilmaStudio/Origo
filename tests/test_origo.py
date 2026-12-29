# SPDX-License-Identifier: GPL-3.0-or-later
"""
Origo 2.0.0 — full functional test suite (runs INSIDE Blender).

Run with a real window context (view3d ops need a screen):
    xvfb-run -a blender --factory-startup --python tests/test_origo.py
or headless:
    blender --background --factory-startup --python tests/test_origo.py

Report is written next to this file (test_report.txt)
"""
import os
import sys
import math
import traceback
from pathlib import Path

SRC = os.environ.get("ORIGO_SRC") or str(Path(__file__).resolve().parent.parent / "origo")
sys.path.insert(0, SRC)

import bpy  # noqa: E402
import numpy as np  # noqa: E402
import bmesh  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from unittest.mock import MagicMock  # noqa: E402

import origo  # noqa: E402

REPORT_PATH = os.environ.get("ORIGO_REPORT") or str(Path(__file__).resolve().parent / "test_report.txt")
_lines = []


def out(msg):
    print(msg, flush=True)
    _lines.append(msg)


class Suite:
    n_pass = 0
    n_fail = 0
    n_skip = 0


def ck(name, cond, extra=""):
    cond = bool(cond)
    if cond:
        Suite.n_pass += 1
        out(f"  [PASS] {name}" + (f"  | {extra}" if extra else ""))
    else:
        Suite.n_fail += 1
        out(f"  [FAIL] {name}" + (f"  | {extra}" if extra else ""))
    return cond


def sk(name, why):
    Suite.n_skip += 1
    out(f"  [SKIP] {name}  | {why}")


import time

T0 = time.time()


def gr(title):
    out(f"\n== {title}  (+{time.time()-T0:.1f}s) ==")


UI_MODE = bool(bpy.context.window_manager.windows)


def v3d_override():
    """Real view3d context so view3d.* ops called inside our operators work."""
    win = bpy.context.window_manager.windows[0]
    area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    region = next(r for r in area.regions if r.type == "WINDOW")
    return bpy.context.temp_override(window=win, area=area, region=region)


scene = bpy.context.scene
vl = bpy.context.view_layer


# ---------------------------------------------------------------- helpers
def ensure_object_mode():
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")


def clear_scene():
    ensure_object_mode()
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for block in (bpy.data.meshes, bpy.data.curves, bpy.data.objects):
        for b in list(block):
            if b.users == 0:
                block.remove(b)
    # reset settings that tests change
    scene.origo.space = "WORLD"
    scene.origo.cursor_mode = "MEDIAN"
    d = scene.origo_drop
    d.target = "SURFACE"
    d.method = "MESH"
    d.surface_object = None
    d.ground_z = 0.0
    d.offset = 0.0
    d.random_location = 0.0
    d.random_rotation = 0.0
    d.collide_selection = False
    d.affect_children = False
    d.allow_up = True
    d.rnd_loc = False
    d.rnd_rot = False
    d.rnd_scale = False
    d.seed = 1


def new_cube(name="Cube", loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1), size=2.0):
    ensure_object_mode()
    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.mesh.primitive_cube_add(size=size, location=loc, rotation=rot, scale=scale)
    ob = bpy.context.active_object
    ob.name = name
    return ob


def select(*objs, active=None):
    ensure_object_mode()
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    vl.objects.active = active if active is not None else objs[0]


def world_verts(ob):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    me = ev.to_mesh()
    n = len(me.vertices)
    co = np.empty(n * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    ev.to_mesh_clear()
    co = co.reshape(-1, 3).astype(np.float64)
    m = np.array(ob.matrix_world, dtype=np.float64)
    return co @ m[:3, :3].T + m[:3, 3]


def near(a, b, tol=1e-4):
    return abs(a - b) <= tol


def vnear(v, t, tol=1e-4):
    return (Vector(v) - Vector(t)).length <= tol


def edit_select_verts_by_z(ob, zmin=None, zmax=None):
    """Enter edit mode on ob and select vertices matching the z filter."""
    ensure_object_mode()
    select(ob)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="DESELECT")
    scene.tool_settings.mesh_select_mode = (True, False, False)
    bm = bmesh.from_edit_mesh(ob.data)
    sel = []
    for v in bm.verts:
        if (zmin is None or v.co.z >= zmin) and (zmax is None or v.co.z <= zmax):
            v.select_set(True)
            sel.append(v)
    bmesh.update_edit_mesh(ob.data)
    return bm, sel


def parent_keep_world(child, parent):
    """Parent child to parent, preserving the child's world transform.

    NOTE: in Blender 5.x assigning .parent RESETS matrix_parent_inverse,
    so it must be (re)assigned AFTER parenting.
    """
    world = child.matrix_world.copy()
    child.parent = parent
    child.matrix_parent_inverse = (parent.matrix_world.inverted() @
                                   world @ child.matrix_basis.inverted())
    vl.update()


# ================================================================ S0
gr("S0: registration & icons")
origo.register()

ck("PropertyGroup ORIGO_Props registered",
   getattr(origo.ORIGO_Props, "is_registered", False) and
   isinstance(scene.origo, origo.ORIGO_Props))
ck("DropProps group registered",
   getattr(origo.ORIGO_DropProps, "is_registered", False) and
   isinstance(scene.origo_drop, origo.ORIGO_DropProps))
op_names = ("set_axis", "quick", "cursor_to_selection", "origin_to_selection",
            "drop", "random_reset", "shuffle", "option")
missing_ops = [n for n in op_names if not hasattr(bpy.ops.origo, n)]
ck(f"all {len(op_names)} operators registered", not missing_ops, f"missing={missing_ops}")
panels = ("ORIGO_PT_origin", "ORIGO_PT_origin_quick", "ORIGO_PT_cursor",
          "ORIGO_PT_drop", "ORIGO_PT_drop_more", "ORIGO_PT_drop_random", "ORIGO_PT_about")
missing_pan = [p for p in panels if not hasattr(bpy.types, p)]
ck("all 7 panels registered", not missing_pan, f"missing={missing_pan}")
ck("AddonPreferences registered", getattr(origo.ORIGO_Prefs, "is_registered", False))
ck("Scene.origo exists", hasattr(bpy.types.Scene, "origo"))
ck("Scene.origo_drop exists", hasattr(bpy.types.Scene, "origo_drop"))
ck("Object.origo_state exists", hasattr(bpy.types.Object, "origo_state"))

USED_ICONS = [
    "world", "local", "sec_origin", "sec_cursor", "sec_drop", "sec_random",
    "axis_x", "axis_y", "axis_z",
    "pos_x_min", "pos_x_center", "pos_x_max", "pos_y_min", "pos_y_center",
    "pos_y_max", "pos_z_min", "pos_z_center", "pos_z_max",
    "q_center", "q_ground", "q_top", "q_median", "q_cursor", "q_world",
    "to_selection", "origin_sel", "c_median", "c_bounds", "c_active",
    "d_surface", "d_ground", "d_align", "d_collide",
    "r_loc", "r_rot", "r_scale", "r_shuffle", "r_reset",
]
try:
    loaded = set(origo._icons.keys())
except Exception:
    loaded = set(origo._icons)
missing_icons = [n for n in USED_ICONS if n not in loaded]
ck(f"all {len(USED_ICONS)} referenced UI icons resolve", not missing_icons,
   f"missing={missing_icons}" if missing_icons else f"{len(loaded)} previews loaded")
png_on_disk = sorted(p.stem for p in (Path(origo.__file__).parent / "icons").glob("*.png"))
ck("every PNG in the package is loadable by Blender previews",
   set(png_on_disk) <= loaded and len(png_on_disk) == 38,
   f"{len(png_on_disk)} png files, {len(loaded)} previews")

# ================================================================ S1
gr("S1: panel/operator poll functions")
clear_scene()
ck("set_axis.poll False (no selection)", not origo.ORIGO_OT_set_axis.poll(bpy.context))
ck("quick.poll False (no selection)", not origo.ORIGO_OT_quick.poll(bpy.context))
ck("drop.poll False (no selection)", not origo.ORIGO_OT_drop.poll(bpy.context))
c1 = new_cube("PollCube")
select(c1)
ck("set_axis.poll True (object selected)", origo.ORIGO_OT_set_axis.poll(bpy.context))
ck("drop.poll True (object selected)", origo.ORIGO_OT_drop.poll(bpy.context))
ck("origin panel.poll True in OBJECT", origo.ORIGO_PT_origin.poll(bpy.context))
ck("cursor panel.poll True in OBJECT", origo.ORIGO_PT_cursor.poll(bpy.context))
ck("origin_to_selection.poll False in OBJECT",
   not origo.ORIGO_OT_origin_to_selection.poll(bpy.context))

# ================================================================ S2
gr("S2: panel draw() smoke test (mock layout, all state branches)")


def draw_panel(cls, context):
    inst = MagicMock()
    inst.layout = MagicMock()
    inst.header_icon = getattr(cls, "header_icon", "")
    cls.draw(inst, context)
    if getattr(cls, "header_icon", ""):
        cls.draw_header(inst, context)


try:
    bpy.ops.object.select_all(action="DESELECT")
    draw_panel(origo.ORIGO_PT_origin, bpy.context)          # nothing selected branch
    draw_panel(origo.ORIGO_PT_drop, bpy.context)
    draw_panel(origo.ORIGO_PT_drop_more, bpy.context)
    draw_panel(origo.ORIGO_PT_drop_random, bpy.context)
    draw_panel(origo.ORIGO_PT_about, bpy.context)
    ck("draw() with no selection (5 panels)", True)
except Exception:
    Suite.n_fail += 1
    out("  [FAIL] draw() with no selection: " + traceback.format_exc(limit=1).strip())

select(c1)
try:
    draw_panel(origo.ORIGO_PT_origin, bpy.context)          # selected + WORLD branch
    scene.origo.space = "LOCAL"
    draw_panel(origo.ORIGO_PT_origin, bpy.context)          # LOCAL branch
    draw_panel(origo.ORIGO_PT_origin_quick, bpy.context)
    draw_panel(origo.ORIGO_PT_cursor, bpy.context)
    scene.origo_drop.target = "GROUND"
    draw_panel(origo.ORIGO_PT_drop, bpy.context)            # GROUND branch
    scene.origo_drop.target = "SURFACE"
    draw_panel(origo.ORIGO_PT_drop, bpy.context)            # SURFACE branch
    scene.origo_drop.method = "MESH"
    draw_panel(origo.ORIGO_PT_drop_more, bpy.context)
    scene.origo_drop.method = "BOUNDS"
    draw_panel(origo.ORIGO_PT_drop_more, bpy.context)
    draw_panel(origo.ORIGO_PT_drop_random, bpy.context)
    scene.origo.space = "WORLD"
    ck("draw() with selection, all option branches (9 draws)", True)
except Exception:
    Suite.n_fail += 1
    out("  [FAIL] draw() with selection: " + traceback.format_exc(limit=1).strip())

# edit-mode branch of the cursor panel
try:
    bm, _ = edit_select_verts_by_z(c1, zmin=0.9)
    draw_panel(origo.ORIGO_PT_cursor, bpy.context)          # EDIT_MESH branch
    ck("cursor panel draw() in EDIT_MESH", True)
    bpy.ops.object.mode_set(mode="OBJECT")
except Exception:
    Suite.n_fail += 1
    out("  [FAIL] cursor panel draw() in EDIT_MESH: " + traceback.format_exc(limit=1).strip())

# ================================================================ S3
gr("S3: quick presets (Center / Ground / Top / Median / Cursor / World)")
clear_scene()
c1 = new_cube("Q1", loc=(1, 0, 0))          # bounds: x 0..2, y -1..1, z -1..1
select(c1)
w0 = world_verts(c1)

bpy.ops.origo.quick(kind="CENTER")
ck("quick CENTER origin", vnear(c1.matrix_world.translation, (1, 0, 0)))
ck("quick CENTER keeps geometry", np.allclose(world_verts(c1), w0, atol=1e-4))

bpy.ops.origo.quick(kind="GROUND")
ck("quick GROUND origin (bottom-center)", vnear(c1.matrix_world.translation, (1, 0, -1)))

bpy.ops.origo.quick(kind="TOP")
ck("quick TOP origin (top-center)", vnear(c1.matrix_world.translation, (1, 0, 1)))

# asymmetric mesh -> MEDIAN uses the median of the vertices
me = bpy.data.meshes.new("Asym")
me.from_pydata([(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0), (0.5, 0.5, 3.0)], [],
               [(0, 1, 2), (0, 2, 3), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)])
me.update()
ob = bpy.data.objects.new("AsymOb", me)
bpy.context.collection.objects.link(ob)
ev_co = np.array([v.co[:] for v in me.vertices], dtype=np.float64)
median_expected = ev_co.mean(0)
select(ob)
bpy.ops.origo.quick(kind="MEDIAN")
ck("quick MEDIAN origin (vertex median)",
   vnear(ob.matrix_world.translation, median_expected, 1e-3),
   f"expected={tuple(round(x, 3) for x in median_expected)}")

scene.cursor.location = (2, 3, 4)
prev_cursor = scene.cursor.location.copy()
select(ob)
bpy.ops.origo.quick(kind="CURSOR")
ck("quick CURSOR origin", vnear(ob.matrix_world.translation, (2, 3, 4)))
ck("3D cursor restored after operation", vnear(scene.cursor.location, prev_cursor, 1e-6))

bpy.ops.origo.quick(kind="WORLD")
ck("quick WORLD origin (0,0,0)", vnear(ob.matrix_world.translation, (0, 0, 0)))

# no-selection behaviour (poll rejects -> RuntimeError, or CANCELLED inside execute)
try:
    bpy.ops.object.select_all(action="DESELECT")
    try:
        res = bpy.ops.origo.quick(kind="CENTER")
        ok = res == {"CANCELLED"}
    except RuntimeError:
        ok = True                                  # poll correctly blocks the click
    ck("quick with empty selection -> CANCELLED/poll-blocked", ok)
    try:
        res = bpy.ops.origo.set_axis(axis="Z", mode="MAX")
        ok = res == {"CANCELLED"}
    except RuntimeError:
        ok = True
    ck("set_axis with empty selection -> CANCELLED/poll-blocked", ok)
except Exception:
    Suite.n_fail += 1
    out("  [FAIL] empty-selection handling: " + traceback.format_exc(limit=1).strip())

# ================================================================ S4
gr("S4: per-axis buttons in WORLD space + remembered state")
clear_scene()
c1 = new_cube("A1")
select(c1)
w0 = world_verts(c1)

bpy.ops.origo.quick(kind="GROUND")                      # origin (0,0,-1)
ck("preset GROUND lights its buttons (X/Y Center, Z Bottom)",
   c1.origo_state == "WORLD|CENTER,CENTER,MIN", c1.origo_state)
bpy.ops.origo.set_axis(axis="X", mode="MAX")
ck("axis X Right/MAX", vnear(c1.matrix_world.translation, (1, 0, -1)))
ck("state remembers X", c1.origo_state == "WORLD|MAX,CENTER,MIN", c1.origo_state)

bpy.ops.origo.set_axis(axis="Y", mode="MIN")            # Front
ck("axis Y Front/MIN", vnear(c1.matrix_world.translation, (1, -1, -1)))
ck("state remembers X+Y", c1.origo_state == "WORLD|MAX,MIN,MIN", c1.origo_state)

bpy.ops.origo.set_axis(axis="Z", mode="MAX")            # Top
ck("axis Z Top/MAX", vnear(c1.matrix_world.translation, (1, -1, 1)))
ck("state remembers X+Y+Z", c1.origo_state == "WORLD|MAX,MIN,MAX", c1.origo_state)

bpy.ops.origo.set_axis(axis="Z", mode="MIN")            # Bottom
ck("axis Z Bottom/MIN", vnear(c1.matrix_world.translation, (1, -1, -1)))
ck("state updated again", c1.origo_state == "WORLD|MAX,MIN,MIN", c1.origo_state)
ck("geometry never jumps during axis moves", np.allclose(world_verts(c1), w0, atol=1e-4))

bpy.ops.origo.set_axis(axis="X", mode="CENTER")
ck("axis X Center", vnear(c1.matrix_world.translation, (0, -1, -1)))

ck("state parses via _get_state", origo._get_state(c1, "WORLD") == ["CENTER", "MIN", "MIN"])
ck("state resets for other space", origo._get_state(c1, "LOCAL") == ["NONE", "NONE", "NONE"])
# ================================================================ S5
gr("S5: per-axis buttons in LOCAL space (rotated object)")
clear_scene()
c2 = new_cube("R1", rot=(0, math.radians(30), 0))       # 30 deg about Y
select(c2)
w0 = world_verts(c2)
bpy.ops.origo.option(prop="space", value="LOCAL")
ck("option op sets space", scene.origo.space == "LOCAL")

mw_pre = c2.matrix_world.copy()
bpy.ops.origo.set_axis(axis="Z", mode="MAX")
exp = mw_pre @ Vector((0, 0, 1))                        # local bounds z max = +1
ck("local Z Top = mw @ local point", vnear(c2.matrix_world.translation, exp, 1e-4),
   f"expected={tuple(round(v, 3) for v in exp)}")
ck("local keeps geometry", np.allclose(world_verts(c2), w0, atol=1e-4))

mw_pre = c2.matrix_world.copy()
bpy.ops.origo.set_axis(axis="X", mode="MAX")
exp = mw_pre @ Vector((1, 0, 0))
ck("local X Right = mw @ local point", vnear(c2.matrix_world.translation, exp, 1e-4))

# world-space X MAX on the same rotated cube must differ from local result
scene.origo.space = "WORLD"
w0 = world_verts(c2)
whi = w0.max(0)
bpy.ops.origo.set_axis(axis="X", mode="MAX")
ck("world X Right on rotated cube", near(c2.matrix_world.translation.x, whi[0], 1e-4),
   f"world max x={whi[0]:.3f}, origin x={c2.matrix_world.translation.x:.3f}")

# ================================================================ S6
gr("S6: multi-object selection")
clear_scene()
a = new_cube("M1", loc=(0, 0, 0))
b = new_cube("M2", loc=(6, 0, 2))
select(a, b)
bpy.ops.origo.quick(kind="GROUND")
ck("object A origin at own bottom", vnear(a.matrix_world.translation, (0, 0, -1)))
ck("object B origin at own bottom", vnear(b.matrix_world.translation, (6, 0, 1)))
ck("state stored on both", a.origo_state == "WORLD|CENTER,CENTER,MIN" and
   b.origo_state == "WORLD|CENTER,CENTER,MIN",
   f"a={a.origo_state} b={b.origo_state}")

# empties are ignored with a warning
bpy.ops.object.select_all(action="DESELECT")
bpy.ops.object.empty_add(location=(0, 0, 0))
select(bpy.context.active_object)
res = bpy.ops.origo.quick(kind="CENTER")
ck("empty selection -> CANCELLED", res == {"CANCELLED"})

# ================================================================ S7
gr("S7: linked duplicates must not jump")
clear_scene()
a = new_cube("LD1")
b = a.copy()                                             # shared mesh data
bpy.context.collection.objects.link(b)
b.location = (5, 0, 0)
vl.update()
wa, wb = world_verts(a), world_verts(b)
select(a)
bpy.ops.origo.set_axis(axis="X", mode="MAX")
vl.update()
ck("linked A geometry stays", np.allclose(world_verts(a), wa, atol=1e-4))
ck("linked B geometry stays (no visible jump)", np.allclose(world_verts(b), wb, atol=1e-4))
ck("A origin at X MAX", vnear(a.matrix_world.translation, (1, 0, 0)))
ck("B origin shifted by same delta (geometry kept)",
   vnear(b.matrix_world.translation, (6, 0, 0)))

# ================================================================ S8
gr("S8: children keep their world position")
clear_scene()
p = new_cube("Par", loc=(0, 0, 5))
c = new_cube("Chi", loc=(3, 0, 5))
parent_keep_world(c, p)
vl.update()
wp, wc = world_verts(p), world_verts(c)
select(p)
bpy.ops.origo.quick(kind="TOP")                          # origin to top (0,0,6)
vl.update()
ck("parent origin at top", vnear(p.matrix_world.translation, (0, 0, 6)))
ck("parent geometry stays", np.allclose(world_verts(p), wp, atol=1e-4))
ck("child geometry stays", np.allclose(world_verts(c), wc, atol=1e-4))

# ================================================================ S9
gr("S9: 3D cursor buttons — Object Mode (Median / Bounds / Active)")
if not UI_MODE:
    sk("cursor buttons (object mode)", "need window context — see UI session run")
else:
    clear_scene()
    o1 = new_cube("C1", loc=(0, 0, 0))
    o2 = new_cube("C2", loc=(1, 0, 0))
    o3 = new_cube("C3", loc=(5, 0, 0))
    select(o1, o2, o3, active=o3)
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()
    ck("cursor Median = mean of origins", vnear(scene.cursor.location, (2, 0, 0), 1e-4),
       f"cursor={tuple(round(v, 3) for v in scene.cursor.location)}")

    bpy.ops.origo.option(prop="cursor_mode", value="BOUNDS")
    ck("option op sets cursor_mode", scene.origo.cursor_mode == "BOUNDS")
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()
    ck("cursor Bounds = bbox center of origins", vnear(scene.cursor.location, (2.5, 0, 0), 1e-4))

    bpy.ops.origo.option(prop="cursor_mode", value="ACTIVE")
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()
    ck("cursor Active = active object origin", vnear(scene.cursor.location, (5, 0, 0), 1e-4))

    # poll in edit mode
    select(o1)
    bpy.ops.object.mode_set(mode="EDIT")
    ck("origin_to_selection.poll True in EDIT_MESH",
       origo.ORIGO_OT_origin_to_selection.poll(bpy.context))
    bpy.ops.object.mode_set(mode="OBJECT")

# ================================================================ S10
gr("S10: Edit Mode — Cursor to Selection + Origin to Selection")
if not UI_MODE:
    sk("cursor buttons (edit mode)", "need window context — see UI session run")
else:
    clear_scene()
    c1 = new_cube("E1")
    w0 = world_verts(c1)
    prev_cursor = scene.cursor.location.copy()

    # top 4 verts -> median (0,0,1)
    bm, sel = edit_select_verts_by_z(c1, zmin=0.9)
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()
    ck("edit cursor Median of 4 top verts", vnear(scene.cursor.location, (0, 0, 1), 1e-4))

    # median vs bounds discrimination: keep 4 top verts + add 1 bottom vert
    bpy.ops.mesh.select_all(action="DESELECT")
    bm.verts.ensure_lookup_table()
    bottom_v = min(bm.verts, key=lambda v: v.co.z)
    for v in bm.verts:
        if v.co.z > 0.9:
            v.select_set(True)
    bottom_v.select_set(True)
    bmesh.update_edit_mesh(c1.data)
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()                  # MEDIAN -> mean of selection
    sel_co = [v.co for v in bm.verts if v.select]
    exp_med = Vector((0.0, 0.0, 0.0))
    for v in sel_co:
        exp_med += v
    exp_med /= len(sel_co)
    ck("edit cursor Median of 5 verts (mean)", vnear(scene.cursor.location, exp_med, 1e-3),
       f"cursor={tuple(round(v, 3) for v in scene.cursor.location)}, expected={tuple(round(v, 3) for v in exp_med)}")
    bpy.ops.origo.option(prop="cursor_mode", value="BOUNDS")
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()
    ck("edit cursor Bounds (bbox center)", vnear(scene.cursor.location, (0, 0, 0), 1e-3))
    bpy.ops.origo.option(prop="cursor_mode", value="MEDIAN")

    # active vertex
    bpy.ops.mesh.select_all(action="DESELECT")
    v_act = sorted(bm.verts, key=lambda v: v.co.z)[-1]        # a top vertex
    v_act.select_set(True)
    bm.select_history.add(v_act)
    bmesh.update_edit_mesh(c1.data)
    bpy.ops.origo.option(prop="cursor_mode", value="ACTIVE")
    with v3d_override():
        bpy.ops.origo.cursor_to_selection()
    ck("edit cursor Active vertex", vnear(scene.cursor.location, v_act.co, 1e-4))

    # Origin to Selection (top 4 verts) — back to Median mode first
    bpy.ops.origo.option(prop="cursor_mode", value="MEDIAN")
    bpy.ops.mesh.select_all(action="DESELECT")
    for v in bm.verts:
        if v.co.z > 0.9:
            v.select_set(True)
    bmesh.update_edit_mesh(c1.data)
    prev_cursor = scene.cursor.location.copy()
    with v3d_override():
        res = bpy.ops.origo.origin_to_selection()
    ck("origin_to_selection returns FINISHED", res == {"FINISHED"})
    ck("origin moved to selected verts", vnear(c1.matrix_world.translation, (0, 0, 1), 1e-4))
    ck("still in Edit Mode afterwards", bpy.context.mode == "EDIT_MESH")
    vl.update()
    ck("edit origin move keeps geometry", np.allclose(world_verts(c1), w0, atol=1e-4))
    ck("3D cursor restored", vnear(scene.cursor.location, prev_cursor, 1e-6))
    bpy.ops.object.mode_set(mode="OBJECT")

# ================================================================ S11
gr("S11: Drop to Surface (Ground / Surface / only-on / stack / children)")
clear_scene()

# --- GROUND, method ORIGIN
c = new_cube("D1", loc=(0, 0, 5))
select(c)
bpy.ops.origo.option(prop="target", value="GROUND")
ck("option op sets target", scene.origo_drop.target == "GROUND")
scene.origo_drop.method = "ORIGIN"
bpy.ops.origo.drop()
ck("GROUND + ORIGIN: origin lands on Z=0", near(c.matrix_world.translation.z, 0.0, 1e-4))

# --- GROUND, method BOUNDS
scene.origo_drop.method = "BOUNDS"
c.location = (0, 0, 5)
vl.update()
bpy.ops.origo.drop()
w = world_verts(c)
ck("GROUND + BOUNDS: bbox bottom on Z=0", near(w[:, 2].min(), 0.0, 1e-4))

# --- GROUND, method MESH with a tilted cube
scene.origo_drop.method = "MESH"
c2 = new_cube("D2", loc=(0, 0, 5), rot=(math.radians(45), 0, 0))
select(c2)
bpy.ops.origo.drop()
w = world_verts(c2)
ck("GROUND + MESH: lowest vertex on Z=0", near(w[:, 2].min(), 0.0, 1e-4))

# --- offset
c.location = (0, 0, 5)
vl.update()
select(c)
scene.origo_drop.method = "BOUNDS"
scene.origo_drop.offset = 0.5
bpy.ops.origo.drop()
w = world_verts(c)
ck("GROUND + offset 0.5 -> bottom at 0.5", near(w[:, 2].min(), 0.5, 1e-4),
   f"bottom={w[:, 2].min():.4f}")
scene.origo_drop.offset = 0.0

# --- allow_up False keeps sunk objects
c.location = (0, 0, -3)
vl.update()
select(c)
mw_before = c.matrix_world.copy()
scene.origo_drop.allow_up = False
bpy.ops.origo.drop()
ck("allow_up OFF: sunk object untouched",
   np.allclose(np.array(c.matrix_world), np.array(mw_before), atol=1e-6))
scene.origo_drop.allow_up = True
bpy.ops.origo.drop()
w = world_verts(c)
ck("allow_up ON: sunk object lifted", near(w[:, 2].min(), 0.0, 1e-4),
   f"bottom={w[:, 2].min():.4f}")

# --- SURFACE: flat plane
clear_scene()
bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
c = new_cube("F1", loc=(0, 0, 5))
select(c)
bpy.ops.origo.option(prop="target", value="SURFACE")
bpy.ops.origo.drop()
w = world_verts(c)
ck("SURFACE flat plane: bottom on Z=0", near(w[:, 2].min(), 0.0, 1e-3))
ck("SURFACE keeps XY", near(c.matrix_world.translation.x, 0.0, 1e-4) and
   near(c.matrix_world.translation.y, 0.0, 1e-4))

# --- SURFACE: tilted plane, exact contact via real mesh shape
clear_scene()
bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0), rotation=(math.radians(30), 0, 0))
c = new_cube("T1", loc=(0, 1, 5))
select(c)
bpy.ops.origo.drop()
w = world_verts(c)
surf = w[:, 2] - w[:, 1] * math.tan(math.radians(30))     # signed distance to plane
ck("tilted surface: deepest contact touches plane", abs(surf.min()) < 5e-3,
   f"min gap={surf.min():.5f}")
ck("tilted surface: no penetration", surf.min() > -5e-3)

# --- only-on (surface_object filter)
clear_scene()
bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
plane_low = bpy.context.active_object
bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, 2))
plane_high = bpy.context.active_object
c = new_cube("O1", loc=(0, 0, 5))
select(c)
bpy.ops.origo.drop()                                      # default: highest surface = plane_high
w = world_verts(c)
ck("default lands on highest surface (Z=2)", near(w[:, 2].min(), 2.0, 1e-3))
scene.origo_drop.surface_object = plane_low               # "Only on" = plane_low
bpy.ops.origo.drop()
w = world_verts(c)
ck("'Only on' restricts landing to that object (Z=0)", near(w[:, 2].min(), 0.0, 1e-3))
scene.origo_drop.surface_object = None

# --- stack on each other (Collide with Selection)
clear_scene()
bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
a = new_cube("S1", loc=(0, 0, 5))
select(a)
bpy.ops.origo.drop()                                      # A lands on plane (top at Z=2)
b = new_cube("S2", loc=(0, 0, 5))                          # B bottom at 4
select(a, b)
scene.origo_drop.method = "BOUNDS"
scene.origo_drop.collide_selection = True
bpy.ops.origo.drop()
wa_, wb_ = world_verts(a), world_verts(b)
ck("stacked: A stays on plane", near(wa_[:, 2].min(), 0.0, 1e-3))
ck("stacked: B lands on top of A (Z=2)", near(wb_[:, 2].min(), 2.0, 1e-3),
   f"B bottom={wb_[:, 2].min():.4f}")
scene.origo_drop.collide_selection = False

# --- affect children
clear_scene()
bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
p = new_cube("P", loc=(0, 0, 5))
cch = new_cube("C", loc=(3, 0, 6))
parent_keep_world(cch, p)
select(p, cch)
bpy.ops.origo.drop()                                      # affect_children OFF -> child follows
w = world_verts(p)
ck("parent dropped alone (bottom 0)", near(w[:, 2].min(), 0.0, 1e-3))
wch = world_verts(cch)
ck("child simply follows parent (bottom 1)", near(wch[:, 2].min(), 1.0, 1e-3),
   f"child bottom={wch[:, 2].min():.4f}")
clear_scene()
bpy.ops.mesh.primitive_plane_add(size=10, location=(0, 0, 0))
p = new_cube("P", loc=(0, 0, 5))
cch = new_cube("C", loc=(3, 0, 6))
parent_keep_world(cch, p)
select(p, cch)
scene.origo_drop.affect_children = True
bpy.ops.origo.drop()
wp2, wc2 = world_verts(p), world_verts(cch)
ck("affect_children: parent lands (0)", near(wp2[:, 2].min(), 0.0, 1e-3))
ck("affect_children: child drops independently (0)", near(wc2[:, 2].min(), 0.0, 1e-3))
scene.origo_drop.affect_children = False

# --- random shift determinism inside Drop
clear_scene()
c = new_cube("RD", loc=(0, 0, 5))
select(c)
scene.origo_drop.target = "GROUND"
scene.origo_drop.method = "BOUNDS"
scene.origo_drop.random_location = 2.0
scene.origo_drop.seed = 5
bpy.ops.origo.drop()                                      # drop #1 (seed 5)
mw1 = c.matrix_world.copy()
c.location = (0, 0, 5)                                    # reset, same seed again
vl.update()
bpy.ops.origo.drop()                                      # drop #2 (seed 5)
mw2 = c.matrix_world.copy()
ck("drop random_location deterministic with same seed",
   vnear(mw1.to_translation(), mw2.to_translation(), 1e-5),
   f"shift1={tuple(round(v, 3) for v in mw1.to_translation())}")
scene.origo_drop.random_location = 0.0

# ================================================================ S12
gr("S12: Randomize — live seed, toggles, shuffle, reset")
clear_scene()
c = new_cube("RN", loc=(2, 1, 0))
select(c)
d = scene.origo_drop
d.rnd_loc = True
d.rnd_rot = False
d.rnd_scale = False
d.seed = 42                                               # live update fires
m1 = c.matrix_world.copy()
ck("randomize moves the object", (m1.to_translation() - Vector((2, 1, 0))).length > 1e-3)
ident = Matrix.Identity(3).to_quaternion()
ck("rotation untouched when Rotate off",
   m1.to_quaternion().rotation_difference(ident).angle < 1e-9)
ck("scale untouched when Scale off",
   (m1.to_scale() - Vector((1.0, 1.0, 1.0))).length < 1e-5)

bpy.ops.origo.random_reset()
ck("Reset restores exact transform",
   np.allclose(np.array(c.matrix_world),
               np.array(Matrix.Translation((2, 1, 0))), atol=1e-5))

# same seed -> same result (deterministic)
d.seed = 100
m2 = c.matrix_world.copy()
d.seed = 101
_ = c.matrix_world.copy()
d.seed = 100
m3 = c.matrix_world.copy()
ck("same seed reproduces placement",
   vnear(m2.to_translation(), m3.to_translation(), 1e-6))

# shuffle = seed + 1 and a new layout
seed_before = d.seed
bpy.ops.origo.shuffle()
ck("shuffle increments seed", d.seed == seed_before + 1)
m4 = c.matrix_world.copy()
ck("shuffle changes placement", not vnear(m3.to_translation(), m4.to_translation(), 1e-6))

# toggle independence: turning Scale on must not reshuffle loc/rot
d.seed = 7
d.rnd_scale = False
d.rnd_rot = True
d.rnd_loc = True
mA = c.matrix_world.copy()
d.rnd_scale = True
mB = c.matrix_world.copy()
same_loc = vnear(mA.to_translation(), mB.to_translation(), 1e-6)
same_rot = mA.to_quaternion().rotation_difference(mB.to_quaternion()).angle < 1e-6
ck("scale toggle keeps loc/rot (no reshuffle)", same_loc and same_rot)
ck("scale actually randomized", (mB.to_scale() - mA.to_scale()).length > 1e-4)

# rotation-only change: loc stays, rot changes
d.rnd_scale = False
d.rnd_loc = True
d.rnd_rot = False
mL = c.matrix_world.copy()
d.rnd_rot = True
mR = c.matrix_world.copy()
ck("rot toggle keeps location", vnear(mL.to_translation(), mR.to_translation(), 1e-6))
ck("rot toggle changes rotation",
   mL.to_quaternion().rotation_difference(mR.to_quaternion()).angle > 1e-4)

bpy.ops.origo.random_reset()
ck("final reset works", vnear(c.matrix_world.translation, (2, 1, 0), 1e-5))

# ================================================================ S13
gr("S13: hotkey (V) registration")
try:
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is None:
        sk("hotkey V", "no addon keyconfig in this context")
    else:
        found = [kmi for km in kc.keymaps if km.name == "Object Mode"
                 for kmi in km.keymap_items if kmi.idname == "origo.drop"]
        ck("origo.drop bound in Object Mode", len(found) >= 1)
        ck("hotkey is V", any(kmi.type == "V" and kmi.value == "PRESS" for kmi in found))
except Exception as ex:
    sk("hotkey V", f"keyconfig not available: {ex}")

# ================================================================ S14
gr("S14: unregister/register roundtrip")
try:
    origo.unregister()
    origo.register()
    ck("unregister + register clean", True)
    select(c)
    res = bpy.ops.origo.quick(kind="CENTER")
    ck("operator works after re-register", res == {"FINISHED"})
except Exception:
    Suite.n_fail += 1
    out("  [FAIL] roundtrip: " + traceback.format_exc(limit=2).strip())

# ================================================================ S15
gr("S15: screenshot of live UI")
try:
    wins = list(bpy.context.window_manager.windows)
    if not wins:
        sk("screenshot", "no window (background mode)")
    else:
        win = wins[0]
        area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
        space = area.spaces.active
        cands = [p for p in dir(space) if "categ" in p.lower() or "panel" in p.lower()]
        out(f"  [INFO] space props: {cands}")
        for attr in ("active_panel_category", "panel_category", "ui_category"):
            if hasattr(space, attr):
                try:
                    setattr(space, attr, "Origo")
                    out(f"  [INFO] set {attr}='Origo'")
                    break
                except Exception as ex:
                    out(f"  [INFO] {attr} not settable: {ex}")
        with bpy.context.temp_override(window=win, area=area, region=area.regions[0]):
            bpy.ops.screen.screenshot(filepath="/home/z/my-project/origo-work/ui_shot.png")
        out("  [INFO] screenshot saved")
except Exception:
    out("  [WARN] screenshot failed: " + traceback.format_exc(limit=1).strip())

# ================================================================ summary
total = Suite.n_pass + Suite.n_fail + Suite.n_skip
out("\n" + "=" * 62)
out(f"ORIGO 2.0.0 TEST SUMMARY — Blender {bpy.app.version_string}")
out(f"PASS {Suite.n_pass} / FAIL {Suite.n_fail} / SKIP {Suite.n_skip}  (total {total})")
out("=" * 62)

with open(REPORT_PATH, "w") as f:
    f.write("\n".join(_lines))

if bpy.context.window_manager.windows:
    bpy.ops.wm.quit_blender()
