# SPDX-License-Identifier: GPL-3.0-or-later
#
# Origo  -  by wilmastudio.co
#
#   Panel 1 (Object Mode) : fast origin placement (World/Local + X/Y/Z picker + quick buttons)
#   Panel 2 (Edit/Object) : 3D cursor -> selection, origin -> selection
#   Panel 3 (Object Mode) : Drop to Surface (hotkey: V)
#
#   UI icons live in ./icons (regenerate with tools/make_icons.py)
#
# Written for Blender 5.2.  Everything here is original code.

import random
from math import cos, pi, sin, sqrt
from pathlib import Path

import bpy
import numpy as np
import bpy.utils.previews
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy.types import AddonPreferences, Operator, Panel, PropertyGroup
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# --------------------------------------------------------------------------
#  Branding (change here if you want another tab / hotkey)
# --------------------------------------------------------------------------
TAB = "Origo"
DROP_KEY = "V"

ORIGIN_TYPES = {"MESH", "CURVE", "SURFACE", "FONT"}
COLLIDER_TYPES = {"MESH", "CURVE", "SURFACE", "FONT"}

# axis -> ((mode, label), ...)   mode: MIN / CENTER / MAX
AXIS_UI = {
    "X": (("MIN", "Left"), ("CENTER", "Center"), ("MAX", "Right")),
    "Y": (("MIN", "Front"), ("CENTER", "Center"), ("MAX", "Back")),
    "Z": (("MIN", "Bottom"), ("CENTER", "Middle"), ("MAX", "Top")),
}

_MODE_ITEMS = [
    ("MIN", "Min", "Lowest value on this axis"),
    ("CENTER", "Center", "Middle of the bounds on this axis"),
    ("MAX", "Max", "Highest value on this axis"),
]


# --------------------------------------------------------------------------
#  Geometry helpers
# --------------------------------------------------------------------------
def _to_world(co, mw):
    """Nx3 local coordinates -> Nx3 world coordinates (float64)."""
    m = np.array(mw, dtype=np.float64)
    return co.astype(np.float64) @ m[:3, :3].T + m[:3, 3]


def _eval_geometry(ob, depsgraph, need_tris=True):
    """Evaluated (modifiers applied) local-space geometry of an object.

    Returns (co Nx3 float32, tris Mx3 int32 or None) or None when the object
    has no mesh-like geometry (empties, lights, cameras...).
    """
    ev = ob.evaluated_get(depsgraph)
    try:
        me = ev.to_mesh()
    except RuntimeError:
        return None
    if me is None:
        return None
    try:
        nv = len(me.vertices)
        if nv == 0:
            return None
        co = np.empty(nv * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        tris = None
        if need_tris:
            me.calc_loop_triangles()
            nt = len(me.loop_triangles)
            if nt:
                tris = np.empty(nt * 3, dtype=np.int32)
                me.loop_triangles.foreach_get("vertices", tris)
                tris = tris.reshape(-1, 3)
        return co, tris
    finally:
        ev.to_mesh_clear()


def _pick_vec(lo, hi, modes, base):
    """Per axis: MIN / CENTER / MAX of the bounds, or None = keep base[i]."""
    out = []
    for i in range(3):
        m = modes[i]
        if m is None:
            out.append(float(base[i]))
        elif m == "MIN":
            out.append(float(lo[i]))
        elif m == "MAX":
            out.append(float(hi[i]))
        else:
            out.append(float((lo[i] + hi[i]) * 0.5))
    return Vector(out)


def _targets(context):
    return [o for o in context.selected_objects if o.type in ORIGIN_TYPES]


# --------------------------------------------------------------------------
#  Origin placement
# --------------------------------------------------------------------------
def compute_origin_points(context, objs, space, modes):
    """Return {object: world-space point where its new origin should go}.

    modes = (x, y, z), each MIN / CENTER / MAX, or None to leave that axis of the
    current origin untouched.
    """
    dg = context.evaluated_depsgraph_get()
    pts = {}
    for ob in objs:
        g = _eval_geometry(ob, dg, need_tris=False)
        if g is None:
            continue
        co = g[0]
        if space == "LOCAL":
            pl = _pick_vec(co.min(0), co.max(0), modes, (0.0, 0.0, 0.0))
            pts[ob] = ob.matrix_world @ pl
        else:
            w = _to_world(co, ob.matrix_world)
            pts[ob] = _pick_vec(w.min(0), w.max(0), modes, ob.matrix_world.translation)
    return pts


def _keep_users_in_place(context, data, skip, delta):
    """origin_set edits shared mesh data but only moves one user. Move the others
    by the same local offset so no linked duplicate visibly jumps."""
    users = [o for o in bpy.data.objects if o.data == data and o != skip]
    if not users or delta.length < 1e-7:
        return
    context.view_layer.update()
    shift = Matrix.Translation(delta)
    for u in users:
        u.matrix_world = u.matrix_world @ shift
        for child in u.children:
            if child.parent_type == "OBJECT":
                child.matrix_parent_inverse = shift.inverted() @ child.matrix_parent_inverse


def apply_origin_points(context, pts, kind="ORIGIN_CURSOR"):
    """Move each object's origin to its world point (geometry stays put).

    pts = {object: world point}. With kind="ORIGIN_GEOMETRY" the points are
    ignored and Blender's median is used. Objects sharing one data block are
    handled once (the active one wins), because they share one local origin.
    """
    scene = context.scene
    vl = context.view_layer
    prev_sel = [o for o in vl.objects if o.select_get()]
    prev_active = vl.objects.active
    prev_cursor = scene.cursor.location.copy()
    done, failed = 0, 0
    seen = set()
    try:
        for o in prev_sel:
            o.select_set(False)
        for ob in sorted(pts, key=lambda o: (o != prev_active, _depth(o))):
            data = ob.data
            if data in seen:
                continue
            seen.add(data)
            ob.select_set(True)
            vl.objects.active = ob
            context.view_layer.update()
            before = ob.matrix_world.copy()
            if pts[ob] is not None:
                scene.cursor.location = pts[ob]
            try:
                bpy.ops.object.origin_set(type=kind, center="MEDIAN")
                done += 1
                context.view_layer.update()
                delta = before.inverted_safe() @ ob.matrix_world.translation
                _keep_users_in_place(context, data, ob, delta)
            except RuntimeError:
                failed += 1
            ob.select_set(False)
    finally:
        for o in prev_sel:
            try:
                o.select_set(True)
            except RuntimeError:
                pass
        vl.objects.active = prev_active
        scene.cursor.location = prev_cursor
    return done, failed


# ---- remembered axis buttons (per object, so the panel never lies) ----------
def _get_state(ob, space):
    saved, _, axes = ob.origo_state.partition("|")
    parts = axes.split(",")
    return parts if saved == space and len(parts) == 3 else ["NONE"] * 3


def _set_state(objs, space, modes):
    for ob in objs:
        old = _get_state(ob, space)
        new = [m if m is not None else o for m, o in zip(modes, old)]
        ob.origo_state = space + "|" + ",".join(new)


def run_origin(op, context, modes):
    p = context.scene.origo
    objs = _targets(context)
    if not objs:
        op.report({"WARNING"}, "Select a mesh / curve / text object first")
        return {"CANCELLED"}
    pts = compute_origin_points(context, objs, p.space, modes)
    if not pts:
        op.report({"WARNING"}, "Selected objects have no geometry")
        return {"CANCELLED"}
    done, failed = apply_origin_points(context, pts)
    if done:
        _set_state(pts, p.space, modes)
    if failed:
        op.report({"WARNING"}, f"Origin moved on {done}, failed on {failed} (linked data?)")
    return {"FINISHED"} if done else {"CANCELLED"}


# --------------------------------------------------------------------------
#  Live randomize (seeded, non-destructive transform jitter)
# --------------------------------------------------------------------------
_BASE, _LAST = "origo_base", "origo_last"  # stored on the object: undo/save safe


def _pack(m):
    return [v for row in m for v in row]


def _unpack(a):
    return Matrix([a[i:i + 4] for i in range(0, 16, 4)])


def _base_matrix(o):
    """The transform to randomize from. A new one is taken only if the object
    is untouched, or was moved by hand since the last randomize."""
    if _BASE in o and _LAST in o:
        now, last = _pack(o.matrix_world), list(o[_LAST])
        if all(abs(a - b) <= 1e-5 * max(1.0, abs(b)) for a, b in zip(now, last)):
            return _unpack(list(o[_BASE]))
    return o.matrix_world.copy()


def _randomize_apply(context):
    """Re-place the selected objects with a seeded random transform, live.

    Everything (including the scatter radius) is derived from the base
    transforms, so changing the seed or toggles never accumulates.
    """
    if context.mode != "OBJECT":
        return
    sel = sorted(context.selected_objects, key=_depth)
    if not sel:
        return
    s = context.scene.origo_drop
    context.view_layer.update()
    bases = {o: _base_matrix(o) for o in sel}

    pts = [bases[o] @ Vector(c) for o in sel for c in o.bound_box]
    radius = 0.5 * max(max(p.x for p in pts) - min(p.x for p in pts),
                       max(p.y for p in pts) - min(p.y for p in pts))

    for o in sel:
        base = bases[o]
        rng = random.Random(f"{s.seed}|{o.name}")
        # draw every value even when its toggle is off, so turning one toggle
        # on or off does not reshuffle the others
        a = rng.uniform(0.0, 2.0 * pi)
        ang = rng.uniform(0.0, 2.0 * pi)
        r = radius * sqrt(rng.random())
        f = rng.uniform(0.7, 1.3)

        m = base.copy()
        if s.rnd_rot:
            m = _rot_about(base.translation, Matrix.Rotation(a, 4, "Z")) @ m
        if s.rnd_loc:
            m = Matrix.Translation((cos(ang) * r, sin(ang) * r, 0.0)) @ m
        if s.rnd_scale:
            m = m @ Matrix.Scale(f, 4)
        o.matrix_world = m
        context.view_layer.update()
        o[_BASE] = _pack(base)
        o[_LAST] = _pack(o.matrix_world)


def _on_random_update(self, context):
    _randomize_apply(context)


# --------------------------------------------------------------------------
#  Properties
# --------------------------------------------------------------------------
class ORIGO_Props(PropertyGroup):
    space: EnumProperty(
        name="Orientation",
        description="How the new origin position is calculated",
        items=[
            ("WORLD", "World", "Use the world axes (the real top / bottom of the object in the scene)",
             "ORIENTATION_GLOBAL", 0),
            ("LOCAL", "Local", "Use the object's own axes (follows its rotation)",
             "ORIENTATION_LOCAL", 1),
        ],
        default="WORLD",
    )
    cursor_mode: EnumProperty(
        name="Cursor goes to",
        items=[
            ("MEDIAN", "Median", "Average position of the selected elements", "PIVOT_MEDIAN", 0),
            ("BOUNDS", "Bounds", "Center of the selection's bounding box", "PIVOT_BOUNDBOX", 1),
            ("ACTIVE", "Active", "The active element", "PIVOT_ACTIVE", 2),
        ],
        default="MEDIAN",
    )

class ORIGO_DropProps(PropertyGroup):
    target: EnumProperty(
        name="Drop to",
        items=[
            ("SURFACE", "Surface", "Land on the visible objects below (collision)", "SNAP_FACE", 0),
            ("GROUND", "Ground", "Land on a flat ground plane (world Z)", "ANCHOR_BOTTOM", 1),
        ],
        default="SURFACE",
    )
    surface_object: PointerProperty(
        name="Only on",
        description="Land only on this object. Empty = every visible object",
        type=bpy.types.Object,
        poll=lambda self, ob: ob.type in COLLIDER_TYPES,
    )
    ground_z: FloatProperty(name="Ground Z", unit="LENGTH", default=0.0)
    method: EnumProperty(
        name="Contact",
        description="Which part of the object touches the surface",
        items=[
            ("MESH", "Mesh Contact", "Accurate: the real shape touches the surface (best quality)"),
            ("BOUNDS", "Bounding Box", "Fast: the bottom of the bounding box touches the surface"),
            ("ORIGIN", "Origin", "The object's origin lands on the surface"),
        ],
        default="MESH",
    )
    collide_selection: BoolProperty(
        name="Collide with Selection",
        description="Selected objects land on each other (lowest first)",
        default=False,
    )
    affect_children: BoolProperty(
        name="Affect Selected Children",
        description="Also drop children that are selected together with their parent. "
                    "When off, only the top parents drop and children simply follow",
        default=False,
    )
    align_normal: BoolProperty(
        name="Align to Surface Normal",
        description="Tilt the object to match the slope of the surface (keeps its heading)",
        default=False,
    )
    allow_up: BoolProperty(
        name="Lift Objects Below Surface",
        description="Objects that are inside/below the surface are moved up onto it",
        default=True,
    )
    offset: FloatProperty(
        name="Offset Z", description="Extra height above the surface",
        unit="LENGTH", default=0.0,
    )
    random_rotation: FloatProperty(
        name="Random Rotation",
        description="Random spin around the up axis (+/- this angle)",
        subtype="ANGLE", unit="ROTATION", default=0.0, min=0.0, max=2 * pi,
    )
    random_location: FloatProperty(
        name="Random Location",
        description="Random sideways shift (radius) before dropping",
        unit="LENGTH", default=0.0, min=0.0,
    )
    rnd_loc: BoolProperty(
        name="Location",
        description="Randomize the XY position of the selected objects (live preview). "
                    "Press Drop afterwards to re-land them",
        default=True,
        update=_on_random_update,
    )
    rnd_rot: BoolProperty(
        name="Rotation",
        description="Randomize each object's spin around its own vertical axis (live preview)",
        default=True,
        update=_on_random_update,
    )
    rnd_scale: BoolProperty(
        name="Scale",
        description="Randomize the uniform scale of each object between 70% and 130% (live preview)",
        default=False,
        update=_on_random_update,
    )
    seed: IntProperty(
        name="Seed",
        description="Change it live: every value produces a different random placement",
        default=1, min=0, update=_on_random_update,
    )
    samples: IntProperty(
        name="Samples",
        description="Contact points tested per object (higher = more accurate but slower)",
        default=200, min=8, max=4000,
    )


# --------------------------------------------------------------------------
#  Panel 1 operators
# --------------------------------------------------------------------------
class ORIGO_OT_set_axis(Operator):
    bl_idname = "origo.set_axis"
    bl_label = "Origin Position"
    bl_description = "Move the origin along this axis only (the other two axes stay where they are)"
    bl_options = {"REGISTER", "UNDO"}

    axis: EnumProperty(items=[("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", "")])
    mode: EnumProperty(items=_MODE_ITEMS)

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(context.selected_objects)

    def execute(self, context):
        modes = [None, None, None]
        modes["XYZ".index(self.axis)] = self.mode
        res = run_origin(self, context, tuple(modes))
        if "FINISHED" in res:
            setattr(context.scene.origo, "axis_" + self.axis.lower(), self.mode)
        return res


class ORIGO_OT_quick(Operator):
    bl_idname = "origo.quick"
    bl_label = "Quick Origin"
    bl_options = {"REGISTER", "UNDO"}

    kind: EnumProperty(items=[
        ("CENTER", "Center", "Origin to the center of the bounds"),
        ("GROUND", "Ground", "Origin to the bottom-center of the object"),
        ("TOP", "Top", "Origin to the top-center of the object"),
        ("MEDIAN", "Median", "Origin to the median point of the geometry"),
        ("CURSOR", "3D Cursor", "Origin to the 3D cursor"),
        ("WORLD", "World Origin", "Origin to the world origin (0, 0, 0)"),
    ])

    @classmethod
    def description(cls, context, properties):
        return {
            "CENTER": "Origin to the center of the bounds (follows World / Local above)",
            "GROUND": "Origin to the bottom-center of the object (follows World / Local above)",
            "TOP": "Origin to the top-center of the object (follows World / Local above)",
            "MEDIAN": "Origin to the median point of the geometry",
            "CURSOR": "Origin to the 3D cursor",
            "WORLD": "Origin to the world origin (0, 0, 0)",
        }.get(properties.kind, "")

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(context.selected_objects)

    def execute(self, context):
        kind = self.kind
        modes = {"CENTER": ("CENTER", "CENTER", "CENTER"),
                 "GROUND": ("CENTER", "CENTER", "MIN"),
                 "TOP": ("CENTER", "CENTER", "MAX")}.get(kind)
        if modes:
            return run_origin(self, context, modes)

        objs = [o for o in context.selected_objects if o.data is not None]
        if not objs:
            self.report({"WARNING"}, "Selected objects have no origin to move")
            return {"CANCELLED"}
        if kind == "MEDIAN":
            done, failed = apply_origin_points(context, dict.fromkeys(objs), "ORIGIN_GEOMETRY")
        else:
            pt = context.scene.cursor.location.copy() if kind == "CURSOR" else Vector()
            done, failed = apply_origin_points(context, dict.fromkeys(objs, pt))
        for o in objs:
            o.origo_state = ""
        if failed:
            self.report({"WARNING"}, f"Origin moved on {done}, failed on {failed}")
        return {"FINISHED"} if done else {"CANCELLED"}


# --------------------------------------------------------------------------
#  Panel 2 operators (Edit Mode)
# --------------------------------------------------------------------------
def _snap_cursor(context, mode):
    ts = context.scene.tool_settings
    if mode == "ACTIVE":
        return bpy.ops.view3d.snap_cursor_to_active()
    prev = ts.transform_pivot_point
    ts.transform_pivot_point = "BOUNDING_BOX_CENTER" if mode == "BOUNDS" else "MEDIAN_POINT"
    try:
        return bpy.ops.view3d.snap_cursor_to_selected()
    finally:
        ts.transform_pivot_point = prev


class ORIGO_OT_cursor_to_selection(Operator):
    bl_idname = "origo.cursor_to_selection"
    bl_label = "3D Cursor to Selection"
    bl_description = "Move the 3D cursor to whatever is selected (vertices / edges / faces in Edit Mode, objects in Object Mode)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" or context.mode.startswith("EDIT")

    def execute(self, context):
        try:
            res = _snap_cursor(context, context.scene.origo.cursor_mode)
        except RuntimeError:  # e.g. "Active" mode with no active element
            res = {"CANCELLED"}
        if "FINISHED" not in res:
            self.report({"WARNING"}, "Nothing selected")
            return {"CANCELLED"}
        return {"FINISHED"}


class ORIGO_OT_origin_to_selection(Operator):
    bl_idname = "origo.origin_to_selection"
    bl_label = "Origin to Selection"
    bl_description = "Set the object's origin to the selected vertices / edges / faces, then stay in Edit Mode"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        scene = context.scene
        vl = context.view_layer
        edit_objs = list(context.objects_in_mode_unique_data)
        if not edit_objs:
            return {"CANCELLED"}
        prev_cursor = scene.cursor.location.copy()
        try:
            res = _snap_cursor(context, scene.origo.cursor_mode)
        except RuntimeError:
            res = {"CANCELLED"}
        if "FINISHED" not in res:
            self.report({"WARNING"}, "Nothing selected")
            return {"CANCELLED"}
        prev_active = vl.objects.active
        prev_sel = {o: o.select_get() for o in vl.objects}
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
            for o in vl.objects:
                o.select_set(o in edit_objs)
            vl.objects.active = prev_active if prev_active in edit_objs else edit_objs[0]
            apply_origin_points(context, dict.fromkeys(edit_objs, scene.cursor.location.copy()))
            for o in edit_objs:
                o.origo_state = ""
            bpy.ops.object.mode_set(mode="EDIT")
        finally:
            for o, s in prev_sel.items():
                if o not in edit_objs:
                    try:
                        o.select_set(s)
                    except RuntimeError:
                        pass
            scene.cursor.location = prev_cursor
        return {"FINISHED"}


# --------------------------------------------------------------------------
#  Drop to Surface - core (independent from bpy objects, easy to test)
# --------------------------------------------------------------------------
class Collider:
    """A mesh in the scene: BVH in local space + its world matrix."""

    def __init__(self, ob, co, tris, mw):
        self.ob = ob
        self.co = co
        self.bvh = BVHTree.FromPolygons(co.tolist(), tris.tolist(), all_triangles=True)
        self.set_matrix(mw)

    def set_matrix(self, mw):
        self.mw = mw.copy()
        self.inv = self.mw.inverted_safe()
        self.inv3 = self.inv.to_3x3()
        self.nmat = self.inv3.transposed()
        self._wco = None
        self._bb = None

    def world_co(self):
        if self._wco is None:
            self._wco = _to_world(self.co, self.mw)
        return self._wco

    def bounds(self):
        if self._bb is None:
            w = self.world_co()
            self._bb = (w.min(0), w.max(0))
        return self._bb

    def ray(self, origin, direction):
        o = self.inv @ origin
        d = self.inv3 @ direction
        if d.length == 0.0:
            return None
        d.normalize()
        loc, nor, _idx, _dist = self.bvh.ray_cast(o, d)
        if loc is None:
            return None
        return self.mw @ loc, (self.nmat @ nor).normalized()


_DOWN = Vector((0.0, 0.0, -1.0))
_UP = Vector((0.0, 0.0, 1.0))


def _cast_down(cols, x, y, z_start):
    """Highest surface under (x, y) starting from z_start going down."""
    best = None
    o = Vector((x, y, z_start))
    for c in cols:
        lo, hi = c.bounds()
        if x < lo[0] or x > hi[0] or y < lo[1] or y > hi[1]:
            continue
        r = c.ray(o, _DOWN)
        if r is not None and (best is None or r[0].z > best[0].z):
            best = r
    return best


def _rot_about(pivot, rot4):
    return Matrix.Translation(pivot) @ rot4 @ Matrix.Translation(-pivot)


def _lowest_samples(w, n):
    """Pick up to n vertices: the lowest ones + an even spread over the rest."""
    cnt = len(w)
    if cnt <= n:
        return w
    k = n // 2
    low = np.argpartition(w[:, 2], k)[:k]
    spread = np.linspace(0, cnt - 1, n - k).astype(np.int64)
    return w[np.unique(np.concatenate([low, spread]))]


def _footprint_normal(cols, lo, hi, top_z):
    """Average surface normal under the object's footprint (5 rays)."""
    cx, cy = (lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5
    ix, iy = (hi[0] - lo[0]) * 0.35, (hi[1] - lo[1]) * 0.35
    pts = [(cx, cy), (cx - ix, cy - iy), (cx + ix, cy - iy), (cx - ix, cy + iy), (cx + ix, cy + iy)]
    acc = Vector((0.0, 0.0, 0.0))
    hits = 0
    for x, y in pts:
        r = _cast_down(cols, x, y, top_z)
        if r is None:
            continue
        n = r[1]
        if n.z < 0:
            n = -n
        acc += n
        hits += 1
    if not hits or acc.length < 1e-6:
        return None
    return acc.normalized()


def solve_drop(co, tris, mw, cols, s, rng, own=None):
    """Compute the new world matrix of one object.

    co/tris  : local geometry of the object (or None for empties/lights)
    cols     : list of Collider (surfaces)
    s        : settings (ORIGO_DropProps or anything with the same attributes)
    own      : Collider of the object itself (needed for 'MESH' contact), optional
    Returns the new matrix, or None when no surface was found.
    """
    mw = mw.copy()
    has_geo = co is not None
    method = s.method if has_geo else "ORIGIN"
    surface = s.target == "SURFACE"

    def world():
        if has_geo:
            return _to_world(co, mw)
        t = mw.translation
        return np.array([[t.x, t.y, t.z]], dtype=np.float64)

    w = world()
    lo, hi = w.min(0), w.max(0)

    # 1) random sideways shift
    if s.random_location > 0.0:
        ang = rng.uniform(0.0, 2.0 * pi)
        r = s.random_location * sqrt(rng.random())
        mw = Matrix.Translation((cos(ang) * r, sin(ang) * r, 0.0)) @ mw
        w = world()
        lo, hi = w.min(0), w.max(0)

    def pivot():
        return Vector(((lo[0] + hi[0]) * 0.5, (lo[1] + hi[1]) * 0.5, lo[2]))

    up_axis = _UP

    # 2) align to surface (keeps the heading: smallest possible rotation)
    if s.align_normal and surface and cols:
        n = _footprint_normal(cols, lo, hi, hi[2] + 1e-4)
        if n is not None:
            cur_up = (mw.to_3x3() @ _UP).normalized()
            rot = cur_up.rotation_difference(n).to_matrix().to_4x4()
            mw = _rot_about(pivot(), rot) @ mw
            up_axis = n
            w = world()
            lo, hi = w.min(0), w.max(0)

    # 3) random spin around the up axis
    if s.random_rotation > 0.0:
        a = rng.uniform(-1.0, 1.0) * s.random_rotation
        mw = _rot_about(pivot(), Matrix.Rotation(a, 4, up_axis)) @ mw
        w = world()
        lo, hi = w.min(0), w.max(0)

    # 4) contact samples
    if method == "ORIGIN":
        t = mw.translation
        samples = np.array([[t.x, t.y, t.z]], dtype=np.float64)
    elif method == "BOUNDS":
        xs = (lo[0], (lo[0] + hi[0]) * 0.5, hi[0])
        ys = (lo[1], (lo[1] + hi[1]) * 0.5, hi[1])
        samples = np.array([[x, y, lo[2]] for x in xs for y in ys], dtype=np.float64)
    else:
        samples = _lowest_samples(w, s.samples)

    # 5) how far do we have to move down?
    if not surface:
        gap = float(samples[:, 2].min() - s.ground_z)
    else:
        top_z = max(float(hi[2]), float(samples[:, 2].max())) + 1e-4
        cands = []
        for p in samples:
            r = _cast_down(cols, p[0], p[1], top_z)
            if r is not None:
                cands.append(float(p[2] - r[0].z))

        # surface vertices poking up into the object (peaks, edges)
        if method == "MESH" and own is not None and cols:
            own.set_matrix(mw)
            start_z = float(lo[2]) - 1e-4
            for c in cols:
                clo, chi = c.bounds()
                if chi[0] < lo[0] or clo[0] > hi[0] or chi[1] < lo[1] or clo[1] > hi[1]:
                    continue
                cw = c.world_co()
                m = ((cw[:, 0] >= lo[0]) & (cw[:, 0] <= hi[0]) &
                     (cw[:, 1] >= lo[1]) & (cw[:, 1] <= hi[1]) &
                     (cw[:, 2] <= hi[2] + 1e-6))
                v = cw[m]
                if len(v) > s.samples:
                    v = v[np.linspace(0, len(v) - 1, s.samples).astype(np.int64)]
                for q in v:
                    r = own.ray(Vector((q[0], q[1], start_z)), _UP)
                    if r is not None:
                        cands.append(float(r[0].z - q[2]))
        if not cands:
            return None
        gap = min(cands)

    if gap < 0.0 and not s.allow_up:
        gap = 0.0
    return Matrix.Translation((0.0, 0.0, -gap + s.offset)) @ mw


# --------------------------------------------------------------------------
#  Drop to Surface - operator
# --------------------------------------------------------------------------
def _depth(ob):
    d, p = 0, ob.parent
    while p is not None:
        d += 1
        p = p.parent
    return d


def _has_selected_ancestor(ob, selset):
    p = ob.parent
    while p is not None:
        if p in selset:
            return True
        p = p.parent
    return False


class ORIGO_OT_drop(Operator):
    bl_idname = "origo.drop"
    bl_label = "Drop to Surface"
    bl_description = "Drop the selected objects onto the ground / surface below them"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(context.selected_objects)

    def execute(self, context):
        s = context.scene.origo_drop
        vl = context.view_layer
        dg = context.evaluated_depsgraph_get()
        sel = list(context.selected_objects)
        selset = set(sel)

        if s.affect_children:
            targets = list(sel)
        else:
            targets = [o for o in sel if not _has_selected_ancestor(o, selset)]
        if s.surface_object is not None:
            targets = [o for o in targets if o != s.surface_object]
        if not targets:
            self.report({"WARNING"}, "Nothing to drop")
            return {"CANCELLED"}

        movers = set(targets)
        for o in targets:
            movers.update(o.children_recursive)

        surface = s.target == "SURFACE"
        need_tris = surface and (s.method == "MESH" or s.collide_selection)
        geo = {o: _eval_geometry(o, dg, need_tris=need_tris) for o in targets}

        def low_z(o):
            g = geo[o]
            if g is None:
                return o.matrix_world.translation.z
            return float(_to_world(g[0], o.matrix_world)[:, 2].min())

        targets.sort(key=lambda o: (_depth(o), low_z(o)))

        # --- surfaces -------------------------------------------------------
        cols = []
        if surface:
            f_lo = np.array([1e30, 1e30])
            f_hi = np.array([-1e30, -1e30])
            for o in targets:
                g = geo[o]
                if g is None:
                    t = o.matrix_world.translation
                    pts = np.array([[t.x, t.y, t.z]])
                else:
                    pts = _to_world(g[0], o.matrix_world)
                f_lo = np.minimum(f_lo, pts[:, :2].min(0))
                f_hi = np.maximum(f_hi, pts[:, :2].max(0))
            f_lo -= s.random_location + 1e-3
            f_hi += s.random_location + 1e-3

            for ob in vl.objects:
                if ob in movers or ob.type not in COLLIDER_TYPES or not ob.visible_get():
                    continue
                if s.surface_object is not None and ob != s.surface_object:
                    continue
                g = _eval_geometry(ob, dg, need_tris=True)
                if g is None or g[1] is None:
                    continue
                w = _to_world(g[0], ob.matrix_world)
                if (w[:, 0].max() < f_lo[0] or w[:, 0].min() > f_hi[0] or
                        w[:, 1].max() < f_lo[1] or w[:, 1].min() > f_hi[1]):
                    continue
                cols.append(Collider(ob, g[0], g[1], ob.matrix_world))

            if not cols:
                self.report({"WARNING"}, "No surface found below the selection")
                return {"CANCELLED"}

        # --- drop -----------------------------------------------------------
        rng = random.Random(s.seed)
        moved, skipped = 0, []
        for o in targets:
            g = geo[o]
            co = tris = None
            if g is not None:
                co, tris = g
            mw = o.matrix_world.copy()
            own = None
            if surface and tris is not None and (s.method == "MESH" or s.collide_selection):
                own = Collider(o, co, tris, mw)
            new = solve_drop(co, tris, mw, cols, s, rng, own)
            if new is None:
                skipped.append(o.name)
                continue
            o.matrix_world = new
            moved += 1
            if o.children:
                vl.update()
            if surface and s.collide_selection and own is not None:
                own.set_matrix(new)
                cols.append(own)

        if skipped:
            self.report({"WARNING"}, f"No surface under: {', '.join(skipped[:4])}"
                                     f"{'...' if len(skipped) > 4 else ''}")
        if not moved:
            return {"CANCELLED"}
        self.report({"INFO"}, f"Dropped {moved} object(s)")
        return {"FINISHED"}


# --------------------------------------------------------------------------
#  Randomize reset / shuffle, option buttons
# --------------------------------------------------------------------------
class ORIGO_OT_random_reset(Operator):
    bl_idname = "origo.random_reset"
    bl_label = "Reset Randomize"
    bl_description = "Restore every object to the transform it had before Randomize touched it"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        found = [o for o in context.view_layer.objects if _BASE in o]
        for o in sorted(found, key=_depth):
            o.matrix_world = _unpack(list(o[_BASE]))
            del o[_BASE]
            o.pop(_LAST, None)
            context.view_layer.update()
        self.report({"INFO"}, f"Restored {len(found)} object(s)")
        return {"FINISHED"}


class ORIGO_OT_shuffle(Operator):
    bl_idname = "origo.shuffle"
    bl_label = "Shuffle"
    bl_description = "Pick a new seed and randomize the selection"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(context.selected_objects)

    def execute(self, context):
        context.scene.origo_drop.seed += 1  # the property update re-randomizes
        return {"FINISHED"}


_OPTION_TIPS = {
    ("WORLD", "space"): "Use the world axes (the real top / bottom of the object in the scene)",
    ("LOCAL", "space"): "Use the object's own axes (follows its rotation)",
    ("MEDIAN", "cursor_mode"): "Average position of the selected elements",
    ("BOUNDS", "cursor_mode"): "Center of the selection's bounding box",
    ("ACTIVE", "cursor_mode"): "The active element",
    ("SURFACE", "target"): "Land on the visible objects below (collision)",
    ("GROUND", "target"): "Land on a flat ground plane (world Z)",
}


class ORIGO_OT_option(Operator):
    """Segmented button with a colored icon (Blender enums cannot show custom icons)"""
    bl_idname = "origo.option"
    bl_label = "Set Option"
    bl_options = {"INTERNAL", "UNDO"}

    prop: StringProperty()
    value: StringProperty()

    @classmethod
    def description(cls, context, properties):
        return _OPTION_TIPS.get((properties.value, properties.prop), "")

    def execute(self, context):
        owner = context.scene.origo_drop if self.prop == "target" else context.scene.origo
        setattr(owner, self.prop, self.value)
        return {"FINISHED"}


# --------------------------------------------------------------------------
#  Icons
# --------------------------------------------------------------------------
_icons = None


def _ic(name):
    return _icons[name].icon_id


def _load_icons():
    global _icons
    _icons = bpy.utils.previews.new()
    for path in sorted((Path(__file__).parent / "icons").glob("*.png")):
        _icons.load(path.stem, str(path), "IMAGE")


# --------------------------------------------------------------------------
#  UI
# --------------------------------------------------------------------------
STUDIO = "wilmastudio"
SITE_URL = "https://wilmastudio.co"
SITE_TEXT = "wilmastudio.co"


def draw_credit(layout):
    col = layout.column(align=True)
    col.label(text=f"Made by {STUDIO}", icon="HEART")
    op = col.operator("wm.url_open", text=SITE_TEXT, icon="URL")
    op.url = SITE_URL


def _segmented(layout, owner, prop, items, scale=1.35):
    row = layout.row(align=True)
    row.scale_y = scale
    for value, label, icon in items:
        op = row.operator("origo.option", text=label, icon_value=_ic(icon),
                          depress=getattr(owner, prop) == value)
        op.prop, op.value = prop, value


def _big(layout, idname, text, icon, scale=1.9):
    row = layout.row()
    row.scale_y = scale
    return row.operator(idname, text=text, icon_value=_ic(icon))


class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = TAB
    header_icon = ""

    def draw_header(self, context):
        if self.header_icon:
            self.layout.label(text="", icon_value=_ic(self.header_icon))


class ORIGO_PT_origin(_Base, Panel):
    bl_idname = "ORIGO_PT_origin"
    bl_label = "Origin"
    bl_order = 0
    header_icon = "sec_origin"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def draw(self, context):
        layout = self.layout
        p = context.scene.origo
        sel = context.selected_objects
        ob = context.active_object

        info = layout.row()
        if not sel:
            info.label(text="Select an object", icon="INFO")
        else:
            one = ob if ob in sel else sel[0]
            name = one.name if len(sel) == 1 else f"{len(sel)} objects"
            info.label(text=name, icon="OBJECT_DATA")

        _segmented(layout, p, "space", (("WORLD", "World", "world"), ("LOCAL", "Local", "local")))

        state = _get_state(ob, p.space) if ob and ob in sel else ["NONE"] * 3
        box = layout.box().column()
        for i, (axis, items) in enumerate(AXIS_UI.items()):
            a = axis.lower()
            split = box.split(factor=0.13, align=True)
            lab = split.row()
            lab.scale_y = 1.45
            lab.alignment = "CENTER"
            lab.label(text="", icon_value=_ic(f"axis_{a}"))
            btns = split.row(align=True)
            btns.scale_y = 1.45
            for mode, label in items:
                op = btns.operator("origo.set_axis", text=label, depress=state[i] == mode,
                                   icon_value=_ic(f"pos_{a}_{mode.lower()}"))
                op.axis = axis
                op.mode = mode


class ORIGO_PT_origin_quick(_Base, Panel):
    bl_idname = "ORIGO_PT_origin_quick"
    bl_label = "Quick"
    bl_parent_id = "ORIGO_PT_origin"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def draw(self, context):
        grid = self.layout.grid_flow(row_major=True, columns=2, even_columns=True, even_rows=True, align=True)
        grid.scale_y = 1.45
        for kind, label, icon in (
            ("CENTER", "Center", "q_center"),
            ("GROUND", "Ground", "q_ground"),
            ("TOP", "Top", "q_top"),
            ("MEDIAN", "Median", "q_median"),
            ("CURSOR", "3D Cursor", "q_cursor"),
            ("WORLD", "World 0,0,0", "q_world"),
        ):
            grid.operator("origo.quick", text=label, icon_value=_ic(icon)).kind = kind


class ORIGO_PT_cursor(_Base, Panel):
    bl_idname = "ORIGO_PT_cursor"
    bl_label = "3D Cursor"
    bl_order = 1
    header_icon = "sec_cursor"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" or context.mode.startswith("EDIT")

    def draw(self, context):
        layout = self.layout
        _big(layout, "origo.cursor_to_selection", "Cursor to Selection", "to_selection", 2.2)
        _segmented(layout, context.scene.origo, "cursor_mode",
                   (("MEDIAN", "Median", "c_median"), ("BOUNDS", "Bounds", "c_bounds"),
                    ("ACTIVE", "Active", "c_active")), 1.15)
        col = layout.column(align=True)
        col.scale_y = 1.3
        if context.mode == "EDIT_MESH":
            col.operator("origo.origin_to_selection", icon_value=_ic("origin_sel"))
        col.operator("view3d.snap_cursor_to_center", text="Cursor to World Center",
                     icon_value=_ic("q_world"))


class ORIGO_PT_drop(_Base, Panel):
    bl_idname = "ORIGO_PT_drop"
    bl_label = "Drop to Surface"
    bl_order = 2
    header_icon = "sec_drop"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def draw(self, context):
        layout = self.layout
        s = context.scene.origo_drop
        _big(layout, "origo.drop", f"Drop   ({DROP_KEY})", "sec_drop", 2.2)
        _segmented(layout, s, "target",
                   (("SURFACE", "Surface", "d_surface"), ("GROUND", "Ground", "d_ground")))

        if s.target == "SURFACE":
            row = layout.row(align=True)
            row.scale_y = 1.3
            row.prop(s, "align_normal", text="Align", toggle=True, icon_value=_ic("d_align"))
            row.prop(s, "collide_selection", text="Stack", toggle=True, icon_value=_ic("d_collide"))
        else:
            layout.prop(s, "ground_z")


class ORIGO_PT_drop_more(_Base, Panel):
    bl_idname = "ORIGO_PT_drop_more"
    bl_label = "More Options"
    bl_parent_id = "ORIGO_PT_drop"
    bl_order = 0
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        s = context.scene.origo_drop

        col = layout.column()
        if s.target == "SURFACE":
            col.prop(s, "surface_object")
        col.prop(s, "method")
        if s.method == "MESH":
            col.prop(s, "samples")
        col.prop(s, "offset")

        col = layout.column(align=True)
        col.prop(s, "random_location")
        col.prop(s, "random_rotation")

        col = layout.column(heading="Options")
        col.prop(s, "allow_up", text="Lift Sunk Objects")
        col.prop(s, "affect_children", text="Selected Children")


class ORIGO_PT_drop_random(_Base, Panel):
    bl_idname = "ORIGO_PT_drop_random"
    bl_label = "Randomize"
    bl_parent_id = "ORIGO_PT_drop"
    bl_order = 1
    bl_options = {"DEFAULT_CLOSED"}
    header_icon = "sec_random"

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def draw(self, context):
        layout = self.layout
        s = context.scene.origo_drop

        row = layout.row(align=True)
        row.scale_y = 1.45
        for prop, label, icon in (("rnd_loc", "Move", "r_loc"), ("rnd_rot", "Rotate", "r_rot"),
                                  ("rnd_scale", "Scale", "r_scale")):
            row.prop(s, prop, text=label, toggle=True, icon_value=_ic(icon))

        layout.prop(s, "seed")

        row = layout.row(align=True)
        row.scale_y = 1.45
        row.operator("origo.shuffle", icon_value=_ic("r_shuffle"))
        row.operator("origo.random_reset", text="Reset", icon_value=_ic("r_reset"))


class ORIGO_PT_about(_Base, Panel):
    bl_idname = "ORIGO_PT_about"
    bl_label = "About"
    bl_order = 3
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        draw_credit(self.layout)


class ORIGO_Prefs(AddonPreferences):
    bl_idname = __package__ or "origo"

    def draw(self, context):
        draw_credit(self.layout)


# --------------------------------------------------------------------------
#  Registration
# --------------------------------------------------------------------------
classes = (
    ORIGO_Props,
    ORIGO_DropProps,
    ORIGO_OT_set_axis,
    ORIGO_OT_quick,
    ORIGO_OT_cursor_to_selection,
    ORIGO_OT_origin_to_selection,
    ORIGO_OT_drop,
    ORIGO_OT_random_reset,
    ORIGO_OT_shuffle,
    ORIGO_OT_option,
    ORIGO_PT_origin,
    ORIGO_PT_origin_quick,
    ORIGO_PT_cursor,
    ORIGO_PT_drop,
    ORIGO_PT_drop_more,
    ORIGO_PT_drop_random,
    ORIGO_PT_about,
    ORIGO_Prefs,
)

_keymaps = []


def register():
    _load_icons()
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.origo_state = StringProperty(options={"HIDDEN"})
    bpy.types.Scene.origo = PointerProperty(type=ORIGO_Props)
    bpy.types.Scene.origo_drop = PointerProperty(type=ORIGO_DropProps)

    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name="Object Mode", space_type="EMPTY")
        kmi = km.keymap_items.new("origo.drop", DROP_KEY, "PRESS")
        _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        km.keymap_items.remove(kmi)
    _keymaps.clear()

    del bpy.types.Scene.origo_drop
    del bpy.types.Scene.origo
    del bpy.types.Object.origo_state
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    bpy.utils.previews.remove(_icons)


if __name__ == "__main__":
    register()
