"""`python -m umbra view TARGET`: one thing on its own, in a studio light made for judging its form.

The command line writes a tiny scene that calls `stage(s, make, ...)` and runs it with mode "view" (`run` below):
each view is one frame of that scene (front, right side, back and top orthographic, two three-quarter views in
perspective), rendered, cropped tight to the thing, and laid out on one sheet with labels, dimension lines, scale bars
and a header (size, triangles, the dimension check). The default "studio" presentation ignores the scene looks: light
clay against a dark grey backdrop, a key, a fill and a rim light aimed anew for every view, and the outline / crease
edges drawn, so a wing that does not meet the fuselage or a wheel half sunk in a body shows. `--look noir` etc. shows
it in a real look instead. Close-ups (`--zoom`), one view full size (`--tile`), the dimension check (`--expect`,
`node.expect()`) and the comparison with a reference picture (`--against`, see refcheck.py) run through here too.
What was measured comes back on one UMBRA_VIEW line. Runs inside Blender."""
import json
import math
import os
import numpy as np

from . import refcheck, trace

VIEWS = 6
DIM_FIG = 0.35                      # how far between bg and text colour the scale figure sits
CLAY_KEEP = 0.3                     # studio: how much of the thing's own colours stays in the clay (0 = plain clay)
HEAVY = 150_000                     # triangles: more than this is heavy for a prop

# key -> (label, note, camera direction (ortho) or azimuth (perspective), roll)
TILES = {
    "side": ("RIGHT SIDE", "camera on +X: front (+Y) to the right", (1.0, 0.0, 0.0), 0.0),
    "front": ("FRONT", "camera on +Y: the side that faces +Y", (0.0, 1.0, 0.0), 0.0),
    "back": ("BACK", "camera on -Y", (0.0, -1.0, 0.0), 0.0),
    "top": ("TOP", "camera above: front (+Y) to the right", (0.0, 0.0, 1.0), 90.0),
    "34": ("3/4 FRONT-LEFT", "perspective, from +Y and -X", 215.0, 0.0),
    "34b": ("3/4 BACK-RIGHT", "perspective, from -Y and +X", 35.0, 0.0),
}
SHEET = ["side", "front", "back", "top", "34", "34b"]
# what the two dimension lines of an orthographic view measure: (horizontal axis, vertical axis) of the thing
DIM_AXES = {"side": (1, 2), "front": (0, 2), "back": (0, 2), "top": (1, 0)}
SHEET_BG = "#1b1d21"
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def _corners(lo, hi):
    return np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], dtype=float)


def _rgb(c):
    from .colors import srgb
    return np.array(srgb(c)[:3], dtype=np.float32)


# ------------------------------------------------------------------------------------------------ measuring
def _own_meshes(s, node):
    """Blender mesh objects an import hung under a node (they are not Nodes)."""
    o = getattr(node, "obj", None)
    if o is None:
        return []
    mine = {n.obj.as_pointer() for n in s._nodes if getattr(n, "obj", None) is not None}
    return [c for c in o.children_recursive if c.type == "MESH" and c.as_pointer() not in mine and len(c.data.vertices)]


def _walk(node):
    """The node and every Node under it that has geometry of its own (not text, lights, particles)."""
    out, stack = [], [node]
    while stack:
        n = stack.pop()
        if getattr(n, "is_overlay", False) or type(n).__name__ in ("Particle", "LightNode"):
            continue
        out.append(n)
        if getattr(n, "_box", None) is None and type(n).__name__ != "Person":
            stack.extend(n.children)
    return out


def world_points(s, node, t=0.0):
    """World points whose bounding box is exactly what a node occupies at time t: every vertex of its meshes (a
    rotated part is measured on its vertices, not on a box around them), a person's posed body, an imported model's
    measured box, and the meshes an import hung under it."""
    from .camera import _extent, _is_person
    pts = []
    for n in _walk(node):
        if _is_person(n):
            pts.append(np.asarray(_extent(n, t), float).reshape(-1, 3))
            continue
        box = getattr(n, "_box", None)
        if box is not None:                               # an imported model: the box measured on its vertices
            m = n.matrix(t)
            pts.append(_corners(*box) @ m[:3, :3].T + m[:3, 3])
            continue
        o = getattr(n, "obj", None)
        if o is not None and o.type == "MESH" and len(o.data.vertices):
            co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
            o.data.vertices.foreach_get("co", co)
            m = n.matrix(t)
            pts.append(co.reshape(-1, 3).astype(float) @ m[:3, :3].T + m[:3, 3])
    extra = _own_meshes(s, node)
    if extra:
        import bpy
        from mathutils import Vector
        bpy.context.view_layer.update()
        o = node.obj
        base = node.matrix(t) @ np.linalg.inv(np.array(o.matrix_world))         # (the group is not baked yet)
        for c in extra:
            w = np.array([list(c.matrix_world @ Vector(b)) for b in c.bound_box])
            pts.append(w @ base[:3, :3].T + base[:3, 3])
    if not pts:
        pts.append(np.asarray(node.world(t), float).reshape(1, 3))
    return np.vstack(pts)


def bounds(s, node, t=0.0):
    """World bounding box (lo, hi) of a node at time t (see world_points)."""
    P = world_points(s, node, t)
    return P.min(axis=0), P.max(axis=0)


def local_size(s, node, sub=None, t=0.0):
    """(x, y, z) extent of `sub` (default: the node itself) in the node's own frame - its rotation taken out, so a
    prop turned 30 degrees in the scene still measures its own length along its own y."""
    m = node.matrix(t)
    R = m[:3, :3] / np.maximum(np.linalg.norm(m[:3, :3], axis=0), 1e-12)
    P = (world_points(s, sub if sub is not None else node, t) - m[:3, 3]) @ R
    return P.max(axis=0) - P.min(axis=0)


def expect_rows(s, node, specs, tol=refcheck.TOL):
    """The dimension check of a node: [(row dict)] - see refcheck.rows."""
    parts = dict(getattr(node, "parts", {}) or {})
    size_of = lambda name: local_size(s, node, None if name is None else parts[name])      # noqa: E731
    return refcheck.rows(specs, size_of, dict(getattr(node, "anchors", {}) or {}), list(parts), tol)


def check_declared(s, node):
    """`node.expect(...)`: measure the declared real dimensions and say so (UMBRA_WARN) when one is off. Runs in
    every build (lint, sheet, render, view) after the scene is built."""
    for d in getattr(node, "_expect", []):
        try:
            rows = expect_rows(s, node, d["specs"], d["tol"])
        except Exception as ex:                          # a check must never stop a render
            s.warn(f"size check of '{node.name}' skipped: {ex!r}")
            continue
        line = getattr(node, "src_line", None)
        who = f"'{node.name}'" + (f" (line {line})" if line else "")
        for r in rows:
            if not r["ok"]:
                s.warn(f"size? {who}: " + refcheck.row_text(r) + (f" - source: {d['src']}" if d.get("src") else ""))


def _triangles(objs, node):
    """Triangles of the thing (outline geometry not counted) -> (total, [(part, n)] biggest first)."""
    import bpy  # noqa: F401
    names = {}
    for nm, p in (getattr(node, "parts", {}) or {}).items():
        for q in _walk(p) if hasattr(p, "children") else ():
            if getattr(q, "obj", None) is not None:
                names.setdefault(q.obj.as_pointer(), nm)
    per, total = {}, 0
    for o, label in objs:
        me = o.data
        n = len(me.polygons)
        if not n:
            continue
        lt = np.empty(n, dtype=np.int32)
        me.polygons.foreach_get("loop_total", lt)
        if any(m is not None and "ink" in m.name for m in me.materials):
            mi = np.empty(n, dtype=np.int32)
            me.polygons.foreach_get("material_index", mi)
            lt = lt[mi == 0]
        k = int(np.maximum(lt - 2, 0).sum())
        total += k
        key = names.get(o.as_pointer(), label)
        per[key] = per.get(key, 0) + k
    return total, sorted(per.items(), key=lambda kv: -kv[1])


def _subject_objects(s, nodes, things):
    """(mesh object, label) for everything the thing is made of."""
    out, seen = [], set()
    for n in nodes:
        o = getattr(n, "obj", None)
        if o is not None and o.type == "MESH" and o.as_pointer() not in seen:
            seen.add(o.as_pointer())
            out.append((o, n.name))
    for th in things:
        for c in _own_meshes(s, th):
            if c.as_pointer() not in seen:
                seen.add(c.as_pointer())
                out.append((c, c.name))
    return out


def _to_clay(nodes, objs, clay, keep=CLAY_KEEP):
    """Studio: every colour of the thing pulled toward light clay (keep = how much of its own colour stays), so form
    reads as light and shade, and parts stay told apart. Emissive faces and outlines are left alone."""
    from .colors import srgb, _s2l
    C = np.array(srgb(clay)[:3])
    to_s = lambda v: np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(np.maximum(v, 0), 1 / 2.4) - 0.055)   # noqa: E731
    to_l = lambda v: np.array([_s2l(float(x)) for x in v])                                                       # noqa: E731

    def tone(lin_rgb):
        return to_l(C * (1 - keep) + to_s(np.asarray(lin_rgb, float)) * keep)
    for n in nodes:
        o = getattr(n, "obj", None)
        if o is not None and o.type == "MESH" and getattr(n, "mat", "clay") not in ("flat",):
            n.col.set(tone(n.col.default))
    done = set()
    for o, _ in objs:
        me = o.data
        att = me.attributes.get("paint")                 # (a face colour: not in me.color_attributes)
        if me.as_pointer() in done or att is None or att.data_type != "FLOAT_COLOR":
            continue
        done.add(me.as_pointer())
        k = len(att.data)
        if not k:
            continue
        col = np.empty(k * 4, dtype=np.float32)
        att.data.foreach_get("color", col)
        col = col.reshape(-1, 4)
        use = col[:, 3] > 0
        if any(m is not None and "ink" in m.name for m in me.materials) and len(me.polygons) == k:
            mi = np.empty(k, dtype=np.int32)
            me.polygons.foreach_get("material_index", mi)
            use &= mi == 0
        if "emit" in me.attributes and len(me.attributes["emit"].data) == k:
            em = np.empty(k, dtype=np.float32)
            me.attributes["emit"].data.foreach_get("value", em)
            use &= em < 0.5
        if use.any():
            lin_ = col[use, :3].astype(float)
            s_ = to_s(lin_) * keep + C * (1 - keep)
            col[use, :3] = np.where(s_ <= 0.04045, s_ / 12.92, ((s_ + 0.055) / 1.055) ** 2.4)
            att.data.foreach_set("color", col.ravel())
    for o, _ in objs:                                   # meshes an import hung under the thing
        if not any(getattr(n, "obj", None) is o for n in nodes):
            o.color = (*tone(o.color[:3]), o.color[3])


def _opaque(s, nodes, objs):
    """--against: every surface of the thing opaque clay, so glass and fading parts count in its silhouette."""
    clay = s.mats.get("clay")
    for o, _ in objs:
        if o.data.materials:
            o.data.materials[0] = clay
    for n in nodes:
        if getattr(n, "obj", None) is not None and n.obj.type == "MESH":
            n.mat = "clay"
            n.alpha.set(1.0)


# ------------------------------------------------------------------------------------------------ the look
def studio_look():
    """Neutral presentation for judging form: light clay on a dark grey backdrop. No look lights: stage() puts a
    key, a fill and a rim light on every view instead (aimed from that view's camera)."""
    from .look import Look
    return Look(name="studio", bg="#2b2f35", ground="#2f333a", fade=None, ambient="#ffffff", ambient_power=0.28,
                key=0.0, fill=0.0, ao=True, prop="#cbc6bc", mat="clay", rough=0.8, person="#8b9099", person_light=0.0,
                ink=False, ink_color="#15171a", ink_width=1.1, ink_thin=True, glow=0.1, dof=None, miniature=0.0, vignette=0.0, grain=0,
                aberration=0.0, motion_blur=0.0, text="#f1f1ef", text_dim="#a9adb3", accent="#ff4b3a")


def _things(s, before, made):
    """What a make() call produced: the Node it returned, or (returned nothing) the new top-level nodes."""
    if made is not None and hasattr(made, "world"):
        return made, [made]
    new = [n for n in s._nodes[before:] if n.parent is None and not n.is_overlay]
    if not new:
        raise RuntimeError("view: the function made nothing (return the Node you built, or add something to the scene)")
    return None, new


def measure(look, make):
    """Build the thing once in a throwaway scene and return its size (for the look's fade radius)."""
    from .scene import Scene
    from .render import LINT_Q

    class _Probe(Scene):
        check_clipping = False
        check_zfight = False
        duration = 1

        def build(s):
            pass
    _Probe.look = look
    s = _Probe(quality=LINT_Q, frames=[1], checks=False)
    before = len(s._nodes)
    one, things = _things(s, before, make(s))
    box = [bounds(s, n) for n in things]
    lo = np.min([b[0] for b in box], axis=0)
    hi = np.max([b[1] for b in box], axis=0)
    return lo, hi


def fitted_look(name, make, against=False):
    """The look by name ("studio" = studio_look()), with depth of field off (every part sharp) and its fade pushed
    out past the thing."""
    if name == "studio":
        L = studio_look()
        return L.but(glow=0.0) if against else L
    from .look import get_look
    L = get_look(name)
    lo, hi = measure(L.but(dof=None), make)
    r = float(np.linalg.norm(np.maximum(np.abs(lo), np.abs(hi))[:2])) + 0.5
    kw = dict(dof=None)
    if L.fade and r * 2.2 > L.fade[0]:
        kw["fade"] = (max(L.fade[0], r * 2.2), max(L.fade[1], r * 5.0))
    return L.but(**kw)


def mirror_score(P, lo, hi, axis, n=32):
    """How mirror-symmetric points are about the middle plane of their box across `axis` (0 = x, 1 = y): the share
    of occupied cells (n per side) whose mirror image (or a cell next to it) is occupied too. 1 = symmetric."""
    P = np.asarray(P, float)
    span = np.maximum(np.asarray(hi, float) - np.asarray(lo, float), 1e-9)
    idx = np.clip(((P - lo) / span * n).astype(int), 0, n - 1)
    G = np.zeros((n + 2, n + 2, n + 2), bool)
    G[idx[:, 0] + 1, idx[:, 1] + 1, idx[:, 2] + 1] = True
    D = G.copy()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                D |= np.roll(np.roll(np.roll(G, dx, 0), dy, 1), dz, 2)
    occ = np.argwhere(G[1:-1, 1:-1, 1:-1])
    if not len(occ):
        return 1.0
    mir = occ.copy()
    mir[:, axis] = n - 1 - mir[:, axis]
    return float(D[mir[:, 0] + 1, mir[:, 1] + 1, mir[:, 2] + 1].mean())


def _widens(P, extra, az, aspect, el=24.0):
    """How much wider (>= 1) the frame of a view from azimuth `az` / elevation `el` must be to take in `extra`
    besides the points P (both seen as an orthographic projection; the sheet's 3/4 views are long-lens)."""
    a, e = math.radians(az), math.radians(el)
    back = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])
    right = np.cross(-back, np.array([0.0, 0.0, 1.0]))
    right /= max(float(np.linalg.norm(right)), 1e-12)
    up = np.cross(right, -back)

    def need(Q):
        x, y = Q @ right, Q @ up
        return max(float(np.ptp(x)), float(np.ptp(y)) * aspect, 1e-9)
    return need(np.vstack([P, extra])) / need(P)


def _grid_step(size):
    return 0.1 if size < 1.5 else 10.0 if size > 60 else 1.0


def _zoom_box(s, node, spec, lo, hi):
    """--zoom: 'x0,y0,z0,x1,y1,z1' (metres, the thing's frame) | a part | an anchor (',R' = half size in m) | an
    imported mesh name -> (lo, hi, what)."""
    big = float((hi - lo).max())
    nums = spec.split(",")
    try:
        v = [float(x) for x in nums]
    except ValueError:
        v = None
    if v is not None:
        if len(v) != 6:
            raise ValueError(f"--zoom {spec}: a box is six numbers x0,y0,z0,x1,y1,z1 (metres)")
        a, b = np.array(v[:3]), np.array(v[3:])
        return np.minimum(a, b), np.maximum(a, b), f"box {spec}"
    name = nums[0].strip()
    r = float(nums[1]) if len(nums) > 1 else max(0.12 * big, 0.04)
    parts = getattr(node, "parts", {}) or {}
    anchors = getattr(node, "anchors", {}) or {}
    if name in parts:
        P = world_points(s, parts[name])
        plo, phi = P.min(axis=0), P.max(axis=0)
        pad = 0.06 * float((phi - plo).max()) + 0.01
        return plo - pad, phi + pad, f"part {name!r}"
    if name in anchors:
        c = np.asarray(node.world(0.0, anchors[name]), float)
        return c - r, c + r, f"anchor {name!r} +-{r:.2f} m"
    for o in _own_meshes(s, node):
        if o.name == name:
            from mathutils import Vector
            P = np.array([list(o.matrix_world @ Vector(b)) for b in o.bound_box])
            pad = 0.06 * float((P.max(0) - P.min(0)).max()) + 0.01
            return P.min(axis=0) - pad, P.max(axis=0) + pad, f"mesh {name!r}"
    raise ValueError(f"--zoom {spec!r}: not a box (x0,y0,z0,x1,y1,z1), a part ({' '.join(parts) or 'none'}) or an "
                     f"anchor ({' '.join(anchors) or 'none'}" + ("" if not _own_meshes(s, node) else ", or an imported mesh name")
                     + "). An anchor takes a half size: --zoom nose,1.5")


# ------------------------------------------------------------------------------------------------ staging
def stage(s, make, title="", figure=True, label_size=46, opts=None):
    """Build the thing, then one camera per view (a view = one second of the scene), the grid, the +Y arrow, the
    scale figure and (studio) the lights around it. opts: tiles (keys of TILES), studio, colors (keep its own
    colours), zoom, against (a side: the three frames are that view with a black backdrop, a white one, and plain),
    expect (['length=70.66', ...])."""
    from .colors import mix
    from .xform import look_matrix
    o = dict(tiles=list(SHEET), studio=False, colors=False, zoom=None, against=None, expect=[])
    o.update(opts or {})
    against = o["against"]
    if against:
        o["tiles"] = [against] * 3
    L = s.look
    ref = set(vars(s.group(name="view_ref")))                      # the attributes every Node has
    before = len(s._nodes)
    ink0 = L.ink
    if o["studio"] and not against:
        L.ink = True                                               # outline + crease edges on the thing only
    try:
        made = make(s)
    finally:
        L.ink = ink0
    one, things = _things(s, before, made)
    node = one if one is not None else things[0]
    subj_nodes = [n for n in s._nodes[before:] if not n.is_overlay]
    P0 = np.vstack([world_points(s, n) for n in things])
    lo, hi = P0.min(axis=0), P0.max(axis=0)
    size = hi - lo
    big = float(size.max())
    objs = _subject_objects(s, subj_nodes, things)
    tris, per_part = _triangles(objs, node)
    if o["studio"] and not o["colors"]:
        _to_clay(subj_nodes, objs, L.prop)
    if against:
        _opaque(s, subj_nodes, objs)

    # -- the dimension check: --expect, and what the thing declares itself (node.expect)
    exp = []
    if o["expect"]:
        exp.append(dict(src="--expect", rows=expect_rows(s, node, refcheck.parse_expect(o["expect"]))))
    for d in getattr(node, "_expect", []):
        exp.append(dict(src=d.get("src") or "node.expect()", rows=expect_rows(s, node, d["specs"], d["tol"])))

    flo, fhi, zoom_what = lo, hi, None
    if o["zoom"]:
        flo, fhi, zoom_what = _zoom_box(s, node, o["zoom"], lo, hi)
    fsize = fhi - flo
    fbig = float(fsize.max())
    fg = L.text
    base = L.ground if L.ground is not None else L.bg
    step = _grid_step(fbig)
    tiles = o["tiles"]
    # the floor of the view: z = 0 (the origin), or the thing's lowest point when it reaches below its origin (an
    # airliner's origin at the fuselage centre: the wings and engines would vanish under a floor at z = 0)
    gz = float(lo[2]) if lo[2] < -0.01 else 0.0
    if gz and getattr(s, "floor", None) is not None:
        from .scene import GROUND_EPS
        fp = s.floor.pos.default
        s.floor.at(pos=(float(fp[0]), float(fp[1]), gz - GROUND_EPS))

    # -- scale figure: a dim 1.75 m silhouette on the thing's left (-X), facing +Y like it
    pts = [_corners(flo, fhi)]
    show_fig = figure and 0.6 < big < 45 and not o["zoom"] and not against
    fig, fig_pts = None, None
    if show_fig:
        gap = max(0.4, 0.08 * big)
        fx = lo[0] - gap - 0.3
        # the figure only where it fits beside the thing: if it would widen the 3/4 back-right framing by more than a
        # quarter (a guitar lying flat, a toaster), the thing would shrink into a corner - the scale bars say the size
        fp = _corners((fx - 0.3, (lo[1] + hi[1]) / 2 - 0.2, gz), (fx + 0.3, (lo[1] + hi[1]) / 2 + 0.2, gz + 1.8))
        show_fig = "34b" not in tiles or _widens(_corners(flo, fhi), fp, TILES["34b"][2], s.W / s.H) <= 1.25
    if show_fig:
        fig = s.figure(at=(fx, (lo[1] + hi[1]) / 2, gz), color=mix(L.bg, fg, DIM_FIG) if not o["studio"] else "#8d939c",
                       mat="fill", name="scale_figure")
        fig.solid = False
        fig_pts = _corners((fx - 0.3, (lo[1] + hi[1]) / 2 - 0.2, gz), (fx + 0.3, (lo[1] + hi[1]) / 2 + 0.2, gz + 1.8))
        # only in the 3/4 back-right view (the orthographic ones have dimension lines and scale bars; there it would
        # stretch the crop, and the 3/4 front-left view would show it in front of the thing)
        k = tiles.index("34b") if "34b" in tiles else -1
        fig.hide(0.0)
        if k >= 0:
            fig.show(float(k)).hide(float(k + 1))
    P = np.vstack(pts)
    c = (P.min(axis=0) + P.max(axis=0)) / 2
    R = float(np.linalg.norm(np.ptp(np.vstack([P, _corners(lo, hi)]), axis=0))) / 2 + 0.2

    # -- ground grid and the +Y arrow from the origin
    if not against:
        n = int(math.ceil((max(R, fbig) * 1.3 + step) / step))
        span = 2 * n * step
        g = s.grid(size=span, step=step, color=mix(base, fg, 0.16), width=max(0.006, step * 0.022), z=0.004 + 0.0005 * step)
        g.at(pos=(round(c[0] / step) * step, round(c[1] / step) * step, gz + 0.004))
        g.solid = False
        tip = max(hi[1], 0.0) + max(0.15 * big, 0.3)
        s.arrow([(0, 0), (0, tip)], width=max(0.012, 0.018 * big), head=max(0.06, 0.06 * big), color=L.accent,
                z=gz + 0.008 + 0.001 * big, smooth=False)
    else:                                                          # a backdrop behind the thing: black, white, gone
        from .geom import Mesh
        d = np.array(TILES[against][2])
        depth = float((P0 @ d).min()) - 0.05 * big - 0.05
        S = 6.0 * big + 2.0
        dims = tuple(0.01 if abs(v) > 0.5 else S for v in d)
        at = c - d * float(c @ d) + d * depth
        bd = s.add(Mesh().box(dims), at=tuple(at), color="#000000", mat="fill", ink=False, shadow=False, solid=False,
                   name="view_backdrop")
        bd.color("#ffffff", t=1.0, dur=0.0)
        bd.hide(2.0)

    # -- one camera per view; orthographic ones fitted to their own crop (the sheet scales them to one size later)
    W, H = s.W, s.H
    D = R * 3 + 10.0
    meta = []
    Zc = _corners(flo, fhi)
    zdiag = float(np.linalg.norm(fhi - flo))
    ZF = 10.0 * big + 50.0          # --zoom: every orthographic camera this far from the far side of the box (see below)
    for k, key in enumerate(tiles):
        label, note, d, roll = TILES[key]
        t = float(k)
        crop = _corners(flo, fhi)
        if fig_pts is not None and key == "34b":
            crop = np.vstack([crop, fig_pts])
        if key == "top" and not o["zoom"] and not against:          # the arrow's head shows where +Y is
            crop = np.vstack([crop, [[0.0, tip, gz]]])
        if isinstance(d, tuple):
            d = np.array(d)
            m = look_matrix(c + d * D, c, roll)
            rgt, up = m[:3, 0], m[:3, 1]
            x, y = crop @ rgt, crop @ up
            width = max((x.max() - x.min()) * 1.05, (y.max() - y.min()) * 1.05 * W / H)
            off = rgt * (x.max() + x.min()) / 2 + up * (y.max() + y.min()) / 2
            cc = c + off - rgt * float(c @ rgt) - up * float(c @ up)
            pos = cc + d * D
            if o["zoom"]:                                          # the far clip plane on the box's far side
                pos = cc - d * float(cc @ d) + d * (float((Zc @ d).min()) + ZF)
            if k == 0:
                s.cam.set(pos=tuple(pos), look=tuple(cc), ortho=width, roll=roll)
            else:
                s.cam.cut(t, pos=tuple(pos), look=tuple(cc), ortho=width, roll=roll)
            ortho = True
        else:
            if k == 0:
                s.cam.set(ortho=0.0, roll=0.0)
                s.cam.frame([tuple(p) for p in crop], az=d, el=24.0, lens=40.0, margin=1.04)
            else:
                s.cam.cut(t, ortho=0.0, roll=0.0)
                s.cam.frame([tuple(p) for p in crop], az=d, el=24.0, lens=40.0, margin=1.04, t=t)
            ortho = False
        meta.append(dict(key=key, label=label, note=note, t=t + 0.5, ortho=ortho, crop=crop,
                         subj=_corners(lo, hi) if not o["zoom"] else _corners(flo, fhi),
                         origin=np.array(node.world(0.0), float)))

    # -- close-ups: what lies outside the zoom box along each view's direction is clipped away (the near plane on the
    #    box's near side, the far plane on its far side), so the BACK view of a nose does not show the tail. The far
    #    plane is one for the whole film (the live renderer), so the orthographic cameras stand ZF from the box's far
    #    side - far enough that the 3/4 views (clipped in front of the box only) keep their ground behind it.
    if o["zoom"]:
        mg = 0.02 * zdiag + 0.005

        def clip_range(times, locs, Z=Zc, mg=mg):
            near, far = [], ZF + mg
            for tt in times:
                st = s.cam.state(tt)
                m = np.asarray(st["m"], float)
                dep = (Z - np.asarray(st["pos"], float)) @ (-m[:3, 2])
                near.append(max(0.01, float(dep.min()) - mg))
                far = max(far, float(dep.max()) + mg)
            return np.array(near), far
        s._clip_range = clip_range

    # -- studio lights: key (camera-left, high, with shadows), fill (camera-right, low), rim (from behind) - aimed
    #    from each view's own camera, so every view is lit the same way
    if o["studio"]:
        import bpy
        rig = []
        for nm, energy, shadow, col in (("view_key", 2.2, True, "#fff6ea"), ("view_fill", 0.7, False, "#dfe7ff"),
                                        ("view_rim", 1.6, False, "#ffffff")):
            ld = bpy.data.lights.new(nm, "SUN")
            ld.energy, ld.use_shadow, ld.color = energy, shadow, tuple(float(v) for v in _rgb(col) ** 2.2)
            ld.angle = math.radians(5.0)
            if not shadow:
                ld.specular_factor = 0.0
            ob = bpy.data.objects.new(nm, ld)
            s.bscene.collection.objects.link(ob)
            rig.append(ob)

        def aim(B):
            from mathutils import Vector
            rows = {ob.name: [] for ob in rig}
            for tt in B.times:
                m = s.cam.state(tt)["m"]
                rgt, up, back = m[:3, 0], m[:3, 1], m[:3, 2]
                # key: high camera-left, raking enough that a face square to the camera is not flat white
                for ob, v in zip(rig, (back * 0.45 - rgt * 0.75 + up * 0.85, back * 0.8 + rgt * 0.75 - up * 0.2,
                                       -back * 0.9 + up * 0.45 + rgt * 0.35)):
                    rows[ob.name].append(list(Vector(tuple(v / np.linalg.norm(v))).to_track_quat("Z", "Y").to_euler()))
            for ob in rig:
                B.vec(ob, "rotation_euler", rows[ob.name])
        s._post.append(aim)

    # -- what was measured, for the command line to print
    anchors = {k: [round(float(x), 3) for x in v] for k, v in getattr(node, "anchors", {}).items()}
    parts = list(getattr(node, "parts", {}) or {})
    skip = ref | {"parts", "anchors", "mat", "solid", "auto_blend", "inherit_color", "is_ground", "force_blend", "_expect"}
    handles = sorted(k for k, v in vars(node).items() if k not in skip and not k.startswith("_")
                     and (isinstance(v, (int, float, str)) or callable(v)) and not isinstance(v, bool))
    meshes = [ob.name for ob in _own_meshes(s, node)][:40]
    info = dict(title=title, lo=[float(v) for v in lo], hi=[float(v) for v in hi], size=[float(v) for v in size],
                origin=[float(v) for v in node.world(0.0)], anchors=anchors, parts=parts, objects=meshes,
                handles={k: (round(getattr(node, k), 3) if isinstance(getattr(node, k), float) else
                             getattr(node, k) if isinstance(getattr(node, k), (int, str)) else "()") for k in handles},
                count=len(things), grid=step, floor=gz,
                mirror=[round(mirror_score(P0, lo, hi, 0), 3), round(mirror_score(P0, lo, hi, 1), 3)], figure=bool(show_fig), look=getattr(L, "name", ""),
                triangles=tris, per_part=per_part[:5] if len(per_part) > 1 else [], expect=exp,
                zoom=zoom_what, zoom_box=[[float(v) for v in flo], [float(v) for v in fhi]] if zoom_what else None)
    print("UMBRA_VIEW " + json.dumps(info))
    s._view = dict(meta=meta, info=info, opts=o, lo=lo, hi=hi, bg=L.bg, text=L.text, text_dim=L.text_dim)
    return node


# ------------------------------------------------------------------------------------------------ rendering
def _shots(cls, a, times):
    """Render the frames -> (scene, [H x W x 3 float32 0-1, top row first])."""
    from . import render as R
    q = dict(scale=float(a.get("scale") or 1.0), samples=a.get("samples", 12), motion_blur=False, rt=True, fps_div=1, flags=False)
    if a.get("engine") == "live":
        if R._live_q(a.get("quality") or "normal").get("live_preview"):
            q["live_preview"] = 1
        s, shots = R._live_stills(cls, q, times)
        return s, [img.astype(np.float32) / 255.0 for _, img in shots]
    import bpy
    fps = int(cls.fps)
    frames = [int(round(t * fps)) + 1 for t in times]
    s = R._build(cls, q, frames=sorted(set(frames)))
    R._png(s.bscene, 5)
    R._keep(s)
    s.bscene.render.use_stamp = False
    out = []
    os.makedirs(a["tmp"], exist_ok=True)
    for i, f in enumerate(frames):
        p = os.path.join(a["tmp"], f"view_{i:02d}.png")
        R._render_frame(s, f, p)
        img = bpy.data.images.load(p)
        w, h = img.size
        px = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(px)
        out.append(px.reshape(h, w, 4)[::-1, :, :3].copy())
        bpy.data.images.remove(img)
        os.remove(p)
    return s, out


def load_picture(path):
    """Any image Blender reads (PNG, JPEG...) -> H x W x 4 float32, top row first (alpha 1 when it has none)."""
    import bpy
    if not os.path.isfile(path):
        raise FileNotFoundError(f"--against: no such picture {path}")
    img = bpy.data.images.load(path, check_existing=False)
    w, h = img.size
    if not w or not h:
        raise ValueError(f"--against: Blender could not read {path} (give a .png or .jpg)")
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    return px.reshape(h, w, 4)[::-1].copy()


def resize(img, w, h):
    """Bilinear resize (box-averaged first when shrinking a lot), any number of channels."""
    H0, W0 = img.shape[:2]
    if (W0, H0) == (w, h):
        return img
    k = int(min(W0 / max(w, 1), H0 / max(h, 1)))
    if k >= 2:
        H1, W1 = H0 // k * k, W0 // k * k
        img = img[:H1, :W1].reshape(H1 // k, k, W1 // k, k, *img.shape[2:]).mean(axis=(1, 3))
        H0, W0 = img.shape[:2]
    ys = (np.arange(h) + 0.5) * H0 / h - 0.5
    xs = (np.arange(w) + 0.5) * W0 / w - 0.5
    y0 = np.clip(np.floor(ys).astype(int), 0, H0 - 1); y1 = np.clip(y0 + 1, 0, H0 - 1)
    x0 = np.clip(np.floor(xs).astype(int), 0, W0 - 1); x1 = np.clip(x0 + 1, 0, W0 - 1)
    fy = np.clip(ys - y0, 0, 1).reshape(-1, 1, *([1] * (img.ndim - 2)))
    fx = np.clip(xs - x0, 0, 1).reshape(1, -1, *([1] * (img.ndim - 2)))
    a = img[y0][:, x0] * (1 - fx) + img[y0][:, x1] * fx
    b = img[y1][:, x0] * (1 - fx) + img[y1][:, x1] * fx
    return (a * (1 - fy) + b * fy).astype(np.float32)


# ------------------------------------------------------------------------------------------------ drawing
class Canvas:
    """A float RGB picture (top row first) with rectangles, lines and text (Blender's font engine, drawn when saved)."""

    def __init__(self, w, h, bg):
        self.px = np.empty((h, w, 3), np.float32)
        self.px[:] = _rgb(bg) if isinstance(bg, str) else bg
        self.texts = []

    @property
    def w(self):
        return self.px.shape[1]

    @property
    def h(self):
        return self.px.shape[0]

    def blit(self, img, x, y):
        h, w = img.shape[:2]
        self.px[y:y + h, x:x + w] = img[:max(0, self.h - y), :max(0, self.w - x)]

    def rect(self, x0, y0, x1, y1, col):
        x0, x1 = sorted((int(round(x0)), int(round(x1))))
        y0, y1 = sorted((int(round(y0)), int(round(y1))))
        self.px[max(0, y0):max(0, min(self.h, y1)), max(0, x0):max(0, min(self.w, x1))] = _rgb(col) if isinstance(col, str) else col

    def hline(self, x0, x1, y, col, t=2):
        self.rect(x0, y - t / 2, x1, y + t / 2, col)

    def vline(self, x, y0, y1, col, t=2):
        self.rect(x - t / 2, y0, x + t / 2, y1, col)

    def text(self, x, y, s, size=18, col="#f1f1ef", face="Barlow-Medium", align="left", plate=None):
        """y = top of the line. plate = a colour to put behind it (text drawn over a picture)."""
        if plate is not None:
            tw = self.measure(s, size, face)
            x0 = x - tw if align == "right" else x - tw / 2 if align == "center" else x
            self.px[max(0, int(y - 3)):max(0, int(y + size + 3)), max(0, int(x0 - 4)):max(0, int(x0 + tw + 4))] *= 0.0
            self.px[max(0, int(y - 3)):max(0, int(y + size + 3)), max(0, int(x0 - 4)):max(0, int(x0 + tw + 4))] += _rgb(plate)
        self.texts.append((x, y, s, size, col, face, align))

    @staticmethod
    def measure(s, size=18, face="Barlow-Medium"):
        import blf
        f = _font(face)
        blf.size(f, size)
        return blf.dimensions(f, s)[0]

    @classmethod
    def fit(cls, s, size, maxw, face="Barlow-Medium", smallest=11):
        """Text that must stay within maxw px: a smaller size first (down to `smallest`), then cut short with '...'.
        -> (text, size)."""
        while size > smallest and cls.measure(s, size, face) > maxw:
            size -= 1
        if cls.measure(s, size, face) <= maxw:
            return s, size
        while len(s) > 1 and cls.measure(s + "...", size, face) > maxw:
            s = s[:-1]
        return (s.rstrip() + "...") if len(s) > 1 else "", size

    @classmethod
    def wrap(cls, s, size, maxw, face="Barlow-Medium"):
        """Break a line at spaces so that every piece fits maxw px."""
        out, cur = [], ""
        for w in s.split(" "):
            t = (cur + " " + w) if cur else w
            if cur and cls.measure(t, size, face) > maxw:
                out.append(cur)
                cur = w
            else:
                cur = t
        return out + ([cur] if cur else [])

    def save(self, path, tmp):
        import bpy
        import blf
        import imbuf
        h, w = self.h, self.w
        os.makedirs(tmp, exist_ok=True)
        png = os.path.join(tmp, "_view_compose.bmp")
        bi = bpy.data.images.new("view_out", w, h, alpha=False)
        rgba = np.ones((h, w, 4), np.float32)
        rgba[..., :3] = np.clip(self.px[::-1], 0, 1)
        bi.pixels.foreach_set(rgba.ravel())
        bi.filepath_raw, bi.file_format = png, "BMP"          # (uncompressed: quick to write and read back)
        bi.save()
        bpy.data.images.remove(bi)
        ib = imbuf.load(png)
        for x, y, s, size, col, face, align in self.texts:
            f = _font(face)
            with blf.bind_imbuf(f, ib):
                blf.size(f, size)
                if align != "left":
                    tw = blf.dimensions(f, s)[0]
                    x = x - tw if align == "right" else x - tw / 2
                blf.color(f, *[float(v) for v in (_rgb(col) if isinstance(col, str) else col)], 1.0)
                blf.position(f, float(x), float(h - y - size * 0.8), 0.0)
                blf.draw_buffer(f, s)
        ib.file_type = "JPEG" if path.lower().endswith((".jpg", ".jpeg")) else "PNG"
        if ib.file_type == "JPEG":
            ib.quality = 92
        imbuf.write(ib, filepath=path)
        ib.free()
        os.remove(png)


_FONTS = {}


def _font(face):
    import blf
    if face not in _FONTS:
        _FONTS[face] = blf.load(os.path.join(FONT_DIR, face + ".ttf"))
    return _FONTS[face]


def _nice(x):
    best = 0.001
    for e in range(-3, 5):
        for m in (1.0, 2.0, 5.0):
            v = m * 10.0 ** e
            if v <= x:
                best = v
    return best


def _fmt_m(v):
    return f"{v:.1f} m" if v >= 100 else f"{v:.2f} m" if v >= 1 else f"{v * 100:.1f} cm" if v < 0.1 else f"{v:.3f} m"


# ------------------------------------------------------------------------------------------------ the sheet
def _project(s, t, pts, Wr):
    """World points -> render pixels at time t."""
    k = Wr / s.W
    out = np.array([s.cam.project(p, t, s.W, s.H)[:2] for p in pts]) * k
    return out


def _crop(s, m, img):
    """Cut a view down to its subject (+ a margin) -> (image, crop x0, y0, px per metre or None)."""
    Hr, Wr = img.shape[:2]
    p = _project(s, m["t"], m["crop"], Wr)
    x0, y0 = p.min(axis=0)
    x1, y1 = p.max(axis=0)
    pad = 0.035 * max(x1 - x0, y1 - y0) + 6
    x0, y0 = int(max(0, math.floor(x0 - pad))), int(max(0, math.floor(y0 - pad)))
    x1, y1 = int(min(Wr, math.ceil(x1 + pad))), int(min(Hr, math.ceil(y1 + pad)))
    ppm = None
    if m["ortho"]:
        ppm = Wr / max(s.cam.state(m["t"])["ortho"], 1e-9)
    return img[y0:y1, x0:x1], x0, y0, ppm


ROWS = {6: [[[0, 1, 2], [3, 4, 5]], [[0, 1, 2, 3, 4, 5]], [[0, 1, 2], [3], [4, 5]], [[0, 1, 2, 3], [4, 5]], [[0], [1, 2, 3], [4, 5]]]}
# a thing whose footprint is large both ways (an airliner, a table, a square building): the top view gets a row of its own
ROWS_BIG_TOP = [[[0], [1, 2], [3], [4, 5]], [[0, 1, 2], [3], [4, 5]]]
BAND_T, BAND_B, GAP = 50, 30, 10


def _layout(aspects, persp, SW, max_row, max_h, weights=None):
    """Choose rows of views that make the views biggest on a sheet SW wide (at most max_h tall). weights: how much
    each view's size counts (default: 1, perspective views 0.6)."""
    n = len(aspects)
    cands = ROWS.get(n, [[list(range(n))]]) if n == 6 else [[list(range(n))]]
    wt = weights or [0.6 if p else 1.0 for p in persp]
    if n == 6 and max(wt) > 1.0:
        cands = ROWS_BIG_TOP
    best = None
    for rows in cands:
        hs = [min(max_row * (1.3 if len(r) == 1 and wt[r[0]] > 1.0 else 1.0), (SW - GAP * (len(r) + 1)) / sum(aspects[i] for i in r))
              for r in rows]
        fixed = len(rows) * (BAND_T + BAND_B + GAP) + GAP
        if sum(hs) + fixed > max_h:
            f = (max_h - fixed) / sum(hs)
            hs = [h * f for h in hs]
        # every view should be big, not one huge and the rest stamps: sum of log areas (perspective views count less)
        score = sum(math.log(max(hs[j] ** 2 * aspects[i], 1.0)) * wt[i] for j, r in enumerate(rows) for i in r)
        score -= 0.8 * len(rows)                                   # (a near tie: the shorter sheet)
        if best is None or score > best[0]:
            best = (score, rows, hs)
    return best[1], best[2]


def _dims(cv, m, info, x, y, w, h, scale, crop0):
    """Dimension lines under and beside an orthographic view, and a scale bar in its corner."""
    ink, dim = "#e8e6e1", "#9aa0a8"
    key = m["key"]
    lo, hi = np.array(info["lo"]), np.array(info["hi"])
    S = m["subj_px"]                                   # subject box in render px (x0, y0, x1, y1)
    sx0, sx1 = x + (S[0] - crop0[0]) * scale, x + (S[2] - crop0[0]) * scale
    sy0, sy1 = y + (S[1] - crop0[1]) * scale, y + (S[3] - crop0[1]) * scale
    if key in DIM_AXES and not info.get("zoom"):
        ah, av = DIM_AXES[key]
        lh, lv = float(hi[ah] - lo[ah]), float(hi[av] - lo[av])
        yy = y + h + 9
        cv.hline(sx0, sx1, yy, dim, 2)
        cv.vline(sx0, yy - 6, yy + 6, dim, 2)
        cv.vline(sx1, yy - 6, yy + 6, dim, 2)
        t, ts = Canvas.fit(f"{_fmt_m(lh)}  ({'xyz'[ah]})", 16, w)
        tw = Canvas.measure(t, ts)
        cx = min(max((sx0 + sx1) / 2, x + tw / 2), x + w - tw / 2)       # (kept inside the view's own column)
        cv.text(cx, yy + 3, t, ts, ink, align="center")
        xx = min(x + w - 4, sx1 + 8)
        cv.vline(xx, sy0, sy1, dim, 2)
        cv.hline(xx - 6, xx + 6, sy0, dim, 2)
        cv.hline(xx - 6, xx + 6, sy1, dim, 2)
        t, ts = Canvas.fit(f"{_fmt_m(lv)} ({'xyz'[av]})", 15, max(xx - 8 - x - 4, 30))
        cv.text(xx - 8, (sy0 + sy1) / 2 - 8, t, ts, ink, align="right", plate=SHEET_BG)
    ppm = m["ppm"] * scale
    L_ = _nice(w * 0.22 / ppm)
    px = L_ * ppm
    bx, by = x + 10, y + h - 14
    cv.rect(bx, by, bx + px, by + 3, ink)
    cv.rect(bx, by - 6, bx + 2, by + 3, ink)
    cv.rect(bx + px - 2, by - 6, bx + px, by + 3, ink)
    t = f"{L_:g} m" if L_ >= 1 else f"{L_ * 100:g} cm"
    if bx + px + 6 + Canvas.measure(t, 15) <= x + w - 4:
        cv.text(bx + px + 6, by - 9, t, 15, ink, plate=SHEET_BG)
    else:                                                          # a narrow view: the label above the bar
        cv.text(bx, by - 30, t, 15, ink, plate=SHEET_BG)


def _origin_line(cv, yy, x, y, w, h):
    """A thing that reaches below its origin stands on its lowest point in the views: a thin dashed line marks the
    origin's height (where at= puts it) across a side / front / back view."""
    if not y + 2 <= yy <= y + h - 2:
        return
    col = "#ffb347"
    dash = 14
    for x0 in range(int(x), int(x + w), 2 * dash):
        cv.hline(x0, min(x0 + dash, x + w), yy, col, 2)
    t = "z = 0 (origin)"
    ts = 14
    cv.text(x + 6, yy - ts - 4 if yy - ts - 6 > y else yy + 4, t, ts, col, plate=SHEET_BG)


def _header(cv, info, lines_y, width):
    """Title, size, triangles and the dimension check across the top of a sheet. -> height used."""
    sz = info["size"]
    y = lines_y
    mw = width - 2 * GAP

    def line(s, size, col, face="Barlow-Medium"):
        s, size = Canvas.fit(s, size, mw, face)
        cv.text(GAP, y, s, size, col, face=face)
    line((info["title"] or "view") + (f"  -  close-up: {info['zoom']} (cut to the box)" if info.get("zoom") else ""), 24,
         "#f1f1ef", face="Barlow-SemiBold")
    y += 32
    tri = info["triangles"]
    line(f"{sz[0]:.2f} wide (x)   {sz[1]:.2f} long (y)   {sz[2]:.2f} high (z) m      grid {info['grid']:g} m"
         + ("   grey figure 1.75 m" if info.get("figure") else "") + f"      {tri:,} triangles"
         + ("  - heavy for a prop: reduce seg= / stations" if tri > HEAVY else ""), 18,
         "#ff8a7a" if tri > HEAVY else "#c9ccd1")
    y += 26
    for e in info.get("expect", []):
        for r in e["rows"]:
            line(("OK        " if r["ok"] else "MISMATCH  ") + refcheck.row_text(r).replace("  MISMATCH", "")
                 + (f"   [{e['src']}]" if e["src"] not in ("--expect",) else ""), 17, "#7fe0a0" if r["ok"] else "#ff7a6a",
                 face="IBMPlexMono-Medium")
            y += 24
    return y + 6


def compose(s, imgs, out, tmp, width=2000):
    """The contact sheet (or one view, full size) from the rendered frames."""
    V = s._view
    meta, info = V["meta"], V["info"]
    crops = []
    for m, img in zip(meta, imgs):
        c, x0, y0, ppm = _crop(s, m, img)
        m["ppm"] = ppm
        sp = _project(s, m["t"], m["subj"], img.shape[1])
        m["subj_px"] = (sp[:, 0].min(), sp[:, 1].min(), sp[:, 0].max(), sp[:, 1].max())
        m["origin_px"] = float(_project(s, m["t"], [m["origin"]], img.shape[1])[0, 1])
        crops.append((c, (x0, y0)))
    aspects = [c.shape[1] / max(c.shape[0], 1) for c, _ in crops]
    persp = [not m["ortho"] for m in meta]
    single = len(meta) == 1
    sz = info["size"]
    # (a footprint large both ways and much bigger than the height: an airliner, a table - not a lamp or a tower)
    wide_top = (min(sz[0], sz[1]) > 0.6 * max(sz[0], sz[1], 1e-9) and min(sz[0], sz[1]) > 1.5 * sz[2]
                and not info.get("zoom"))
    wt = [0.6 if p else (1.6 if m["key"] == "top" and wide_top else 1.0) for p, m in zip(persp, meta)]
    rows, hs = _layout(aspects, persp, width, 1300 if single else 760, 1500 if single else 1.25 * width, wt)
    # header height first (it depends on the number of dimension rows)
    head = 14 + 32 + 26 + 24 * sum(len(e["rows"]) for e in info.get("expect", [])) + 6
    used_w = max(sum(aspects[i] * h for i in r) + GAP * (len(r) + 1) for r, h in zip(rows, hs))
    W = int(max(min(width, used_w), 900))
    Ht = int(head + sum(h + BAND_T + BAND_B + GAP for h in hs) + GAP)
    cv = Canvas(W, Ht, SHEET_BG)
    _header(cv, info, 14, W)
    y = head
    for r, h in zip(rows, hs):
        rw = sum(aspects[i] * h for i in r) + GAP * (len(r) - 1)
        x = (W - rw) / 2
        for i in r:
            m = meta[i]
            c, c0 = crops[i]
            w = aspects[i] * h
            iw, ih = max(1, int(round(w))), max(1, int(round(h)))
            scale = iw / c.shape[1]
            ix, iy = int(round(x)), int(round(y + BAND_T))
            cv.blit(resize(c, iw, ih), ix, iy)
            lab, ls = Canvas.fit(m["label"], 22, iw, "BarlowCondensed-SemiBold")      # (narrow views: never into the next)
            cv.text(ix, y + 6, lab, ls, "#f1f1ef", face="BarlowCondensed-SemiBold")
            note, ns = Canvas.fit(m["note"], 14, iw)
            cv.text(ix, y + 30, note, ns, "#9aa0a8")
            if m["ortho"]:
                _dims(cv, m, info, ix, iy, iw, ih, scale, c0)
                if info.get("floor", 0.0) < 0 and m["key"] in ("side", "front", "back"):
                    _origin_line(cv, iy + (m["origin_px"] - c0[1]) * scale, ix, iy, iw, ih)
            x += w + GAP
        y += h + BAND_T + BAND_B + GAP
    cv.save(out, tmp)


# ------------------------------------------------------------------------------------------------ --against
def against(s, imgs, a):
    """Compare the model's silhouette with a reference picture; write the side-by-side image and return numbers."""
    V = s._view
    side = V["opts"]["against"]
    pic = load_picture(a["against"])
    if a.get("rotate"):                                            # --rotate DEG: counter-clockwise, before --box
        pic = np.ascontiguousarray(np.rot90(pic, int(a["rotate"]) // 90))
    h0, w0 = pic.shape[:2]
    f = 1.0
    if max(h0, w0) > 1400 or max(h0, w0) < 900:                    # work at 900-1400 px on the long side
        f = (1400.0 if max(h0, w0) > 1400 else 900.0) / max(h0, w0)
        pic = resize(pic, max(1, int(round(w0 * f))), max(1, int(round(h0 * f))))
    ph, pw = pic.shape[:2]
    box = a.get("box")
    if box:
        b = [int(round(v * f)) for v in box]
        b = [max(0, min(pw, b[0])), max(0, min(ph, b[1])), max(0, min(pw, b[2])), max(0, min(ph, b[3]))]
        if b[2] - b[0] < 4 or b[3] - b[1] < 4:
            raise ValueError(f"--box {box}: empty inside the {w0} x {h0} picture (x0,y0,x1,y1 in pixels, top-left origin)")
        g = max(4, int(0.03 * max(b[2] - b[0], b[3] - b[1])))          # the background around the box, not the whole picture
        e = [max(0, b[0] - g), max(0, b[1] - g), min(pw, b[2] + g), min(ph, b[3] + g)]
        # the subject cleaned as `trace` does it: a drawn ground line cut, the inside of a line drawing filled, text
        # labels and specks dropped (the largest part kept)
        cut = trace.cut_out(pic[e[1]:e[3], e[0]:e[2]], dict(ground="auto"),
                            inside=(b[0] - e[0], b[1] - e[1], b[2] - e[0], b[3] - e[1]))
        pmask = np.zeros((ph, pw), bool)
        pmask[e[1]:e[3], e[0]:e[2]] = cut["subj"]
        how = cut["how"] + ", inside --box"
    else:
        cut = trace.cut_out(pic, dict(ground="auto"))
        pmask, how = cut["subj"], cut["how"]
    b = refcheck.box_of(pmask)                                     # (the subject's own box, inside --box too)
    if b is None:
        raise ValueError(f"--against: found no subject in {a['against']} (background {how}); pass --box x0,y0,x1,y1")
    if cut["ground_cut"]:
        how += ", a thin ground line cut away"
    n_drop = len(cut["areas"]) - 1 - len(cut["keep_ids"])
    if n_drop > 0:
        how += f", {n_drop} smaller part(s) dropped (text, specks, wheels drawn apart)"
    for n in cut["notes"]:
        how += "; " + n
    # the model: frames 0 and 1 differ only where the backdrop shows
    diff = np.abs(imgs[1] - imgs[0]).sum(axis=2)
    mmask = refcheck.fill_holes(diff < 1.2)
    mb = refcheck.box_of(mmask, 1)
    if mb is None:
        raise RuntimeError("--against: the model's silhouette came out empty")
    res = refcheck.compare(pmask, b, mmask, mb, side, a.get("facing"))
    iou = res["iou"]
    # the picture: model outline in red, subject box in green | the model at the same placement, picture outline in cyan
    rgb = pic[..., :3] * pic[..., 3:4] + (1 - pic[..., 3:4])           # transparent -> on white
    left = rgb.copy()
    left[refcheck.outline(res["mask"], 2)] = (1.0, 0.16, 0.12)
    bg = _rgb(V["bg"])
    right = refcheck.sample_rgb(imgs[2], res["sx"], res["sy"], bg)
    right[refcheck.outline(pmask, 2)] = (0.25, 0.9, 1.0)
    green = (0.2, 0.85, 0.35)
    stack = pw > 1.3 * ph                                           # wide pictures: one above the other
    head = 175 + 26 * min(6, len(res["where"]))
    if stack:
        cv = Canvas(max(pw + 2 * GAP, 1300), head + 2 * ph + 3 * GAP, SHEET_BG)
        rx, ry = GAP, head + ph + 2 * GAP
    else:
        cv = Canvas(pw * 2 + 3 * GAP, ph + head + GAP, SHEET_BG)
        rx, ry = pw + 2 * GAP, head
    cv.blit(left, GAP, head)
    cv.blit(right, rx, ry)
    x0, y0, x1, y1 = [v for v in b]
    for (ax0, ay0, ax1, ay1) in ((x0, y0, x1, y0 + 2), (x0, y1 - 2, x1, y1), (x0, y0, x0 + 2, y1), (x1 - 2, y0, x1, y1)):
        cv.rect(GAP + ax0, head + ay0, GAP + ax1, head + ay1, green)
    fitw = "length" if res["fit"] == "w" else "height"
    if side in ("front", "back") and res["fit"] == "w":
        fitw = "width"
    pr, mr = res["pic_ratio"], res["model_ratio"]
    rel = (mr - pr) / max(pr, 1e-9)
    lines = [(f"{os.path.basename(a['against'])}  vs  {V['info']['title']}  -  {TILES[side][0]} view", 22, "#f1f1ef", "Barlow-SemiBold"),
             (f"{'top' if stack else 'left'}: the picture, RED = the model's outline at the picture's scale (fitted on its {fitw}, "
              f"{'centred' if side == 'top' else 'standing on the bottom of the box' if res['anchor'] == 'bottom' else 'hanging from the top of the box: it fits better'}), "
              f"GREEN = the picture's subject box", 17,
              "#c9ccd1", "Barlow-Medium"),
             (f"{'bottom' if stack else 'right'}: the model at the same scale and place, CYAN = the picture's outline", 17,
              "#c9ccd1", "Barlow-Medium"),
             (f"height / {'length' if side in ('side', 'top') else 'width'}:  picture {pr:.3f}   model {mr:.3f}   ({rel * 100:+.1f} %)"
              f"      overlap (IoU) {iou * 100:.1f} %", 18,
              "#7fe0a0" if iou >= 0.9 and abs(rel) <= 0.05 else "#ffcf6a" if iou >= 0.8 else "#ff7a6a", "IBMPlexMono-Medium"),
             ("model " + ("mirrored" if res["mirror"] else "not mirrored") + f" ({res['why']}; the other way round "
              f"{res['other_iou'] * 100:.1f} %)", 15, "#9aa0a8", "Barlow-Medium")]
    yy = 12
    for txt, sz, col, face in lines:
        t, ts = Canvas.fit(txt, sz, cv.w - 2 * GAP, face)
        cv.text(GAP, yy, t, ts, col, face=face)
        yy += sz + 10
    for _, w in res["where"][:6]:
        t, ts = Canvas.fit("- " + w, 18, cv.w - 2 * GAP)
        cv.text(GAP, yy, t, ts, "#e8e6e1")
        yy += 26
    cv.save(a["out"], a["tmp"])
    return dict(picture=a["against"], size=[w0, h0], box=[int(round(v / f)) for v in b], how=how, side=side, iou=iou,
                other_iou=res["other_iou"], mirrored=res["mirror"], why=res["why"], pic_ratio=pr, model_ratio=mr,
                fit=fitw, anchor=res["anchor"], where=[w for _, w in res["where"][:8]], front_right=res["front_right"])


def run(cls, a):
    """mode "view" (inside Blender): render the views, then the sheet / the one view / the comparison."""
    times = [k + 0.5 for k in range(int(a["n"]))]
    s, imgs = _shots(cls, a, times)
    if a.get("against"):
        r = against(s, imgs, a)
        print("UMBRA_AGAINST " + json.dumps(r))
    else:
        compose(s, imgs, a["out"], a["tmp"], int(a.get("width") or 2000))
    print(f"UMBRA_OUT {a['out']}")
