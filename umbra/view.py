"""`python -m umbra view TARGET`: one thing on its own, from six sides, in an umbra look.

The command line writes a tiny scene that calls `stage(s, make, ...)` and renders it with the contact-sheet path:
front, right side, back and top (orthographic, one scale for all four), then two three-quarter views - each tile
labelled, a ground grid, a +Y arrow from the thing's origin, and a dim 1.75 m figure beside it for scale. What it
measured (size, anchors, parts) comes back on one UMBRA_VIEW line. Runs inside Blender."""
import json
import math
import numpy as np

VIEWS = 6
DIM_FIG = 0.35                      # how far between bg and text colour the scale figure sits


def _corners(lo, hi):
    return np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], dtype=float)


def bounds(s, node, t=0.0):
    """World bounding box (lo, hi) of a node at time t: its meshes, its Node children, a person's posed body, and
    the meshes an import hung under it (they are Blender objects, not Nodes)."""
    from .camera import _extent
    box = getattr(node, "_box", None)
    if box is not None:                                # an imported model: the box measured on its vertices
        m = node.matrix(t)
        P = _corners(*box) @ m[:3, :3].T + m[:3, 3]
        return P.min(axis=0), P.max(axis=0)
    pts = [np.asarray(_extent(node, t), dtype=float).reshape(-1, 3)]
    o = getattr(node, "obj", None)
    if o is not None:
        import bpy
        from mathutils import Vector
        bpy.context.view_layer.update()
        mine = {n.obj.as_pointer() for n in s._nodes if getattr(n, "obj", None) is not None}
        base = node.matrix(t) @ np.linalg.inv(np.array(o.matrix_world))      # (the group is not baked yet)
        for c in o.children_recursive:
            if c.type != "MESH" or c.as_pointer() in mine or not len(c.data.vertices):
                continue
            w = np.array([list(c.matrix_world @ Vector(b)) for b in c.bound_box])
            pts.append(w @ base[:3, :3].T + base[:3, 3])
    P = np.vstack(pts)
    return P.min(axis=0), P.max(axis=0)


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


def fitted_look(name, make):
    """The look by name, with depth of field off (every part sharp) and its fade pushed out past the thing."""
    from .look import get_look
    L = get_look(name)
    lo, hi = measure(L.but(dof=None), make)
    r = float(np.linalg.norm(np.maximum(np.abs(lo), np.abs(hi))[:2])) + 0.5
    kw = dict(dof=None)
    if L.fade and r * 2.2 > L.fade[0]:
        kw["fade"] = (max(L.fade[0], r * 2.2), max(L.fade[1], r * 5.0))
    return L.but(**kw)


def _grid_step(size):
    return 0.1 if size < 1.5 else 10.0 if size > 60 else 1.0


def stage(s, make, title="", figure=True, label_size=46):
    """Build the thing, then the six cameras, labels, grid, +Y arrow and scale figure around it."""
    from .colors import mix, srgb
    from .node import Node
    ref = set(vars(s.group(name="view_ref")))                      # the attributes every Node has
    before = len(s._nodes)
    made = make(s)
    one, things = _things(s, before, made)
    boxes = [bounds(s, n) for n in things]
    lo = np.min([b[0] for b in boxes], axis=0)
    hi = np.max([b[1] for b in boxes], axis=0)
    size = hi - lo
    big = float(size.max())
    L = s.look
    fg = L.text
    base = L.ground if L.ground is not None else L.bg
    step = _grid_step(big)

    # -- scale figure: a dim 1.75 m silhouette on the thing's left (-X), facing +Y like it
    pts = [_corners(lo, hi)]
    show_fig = figure and 0.6 < big < 45                         # smaller things: the 1.75 m figure would fill the frame
    fig = None
    if show_fig:
        gap = max(0.4, 0.08 * big)
        fx = lo[0] - gap - 0.3
        fig = s.figure(at=(fx, (lo[1] + hi[1]) / 2), color=mix(L.bg, fg, DIM_FIG), mat="fill", name="scale_figure")
        fig.solid = False
        fig.hide(1.0).show(2.0)                                   # the side view would show it standing behind the thing
        pts.append(_corners((fx - 0.3, (lo[1] + hi[1]) / 2 - 0.2, 0.0), (fx + 0.3, (lo[1] + hi[1]) / 2 + 0.2, 1.8)))
    P = np.vstack(pts)
    c = (P.min(axis=0) + P.max(axis=0)) / 2
    R = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) / 2 + 0.2

    # -- ground grid and the +Y arrow from the origin
    if True:
        n = int(math.ceil((R * 1.3 + step) / step))
        span = 2 * n * step
        g = s.grid(size=span, step=step, color=mix(base, fg, 0.16), width=max(0.006, step * 0.022), z=0.004 + 0.0005 * step)
        g.at(pos=(round(c[0] / step) * step, round(c[1] / step) * step, 0.004))
        g.solid = False
    tip = max(hi[1], 0.0) + max(0.25 * big, 0.3)
    arrow_w = max(0.012, 0.018 * big)
    s.arrow([(0, 0), (0, tip)], width=arrow_w, head=max(0.06, 0.08 * big), color=L.accent, z=0.008 + 0.001 * big, smooth=False)

    # -- the four orthographic views share one scale: wide enough for the widest of them
    W, H = s.W, s.H
    views = [("FRONT", "camera on +Y, looking at the side that faces +Y", np.array([0.0, 1.0, 0.0])),
             ("RIGHT SIDE", "camera on +X: front (+Y) is to the right", np.array([1.0, 0.0, 0.0])),
             ("BACK", "camera on -Y", np.array([0.0, -1.0, 0.0])),
             ("TOP", "camera above: front (+Y) is to the right, like the side view", np.array([0.0, 0.0, 1.0]))]
    roll = (0.0, 0.0, 0.0, 90.0)                                  # the top view turned so that +Y points right
    from .xform import look_matrix
    need = []
    frames = []
    for (name, note, d), rl in zip(views, roll):
        pos = c + d * (R * 3 + 10.0)
        m = look_matrix(pos, c, rl)
        rgt, up = m[:3, 0], m[:3, 1]
        x, y = P @ rgt, P @ up
        wx, wy = x.max() - x.min(), y.max() - y.min()
        need.append(max(wx * 1.22, wy * 1.22 * W / H * 1.08))
        off = rgt * (x.max() + x.min()) / 2 + up * (y.max() + y.min()) / 2       # centre the thing in the frame
        cc = c + off - rgt * float(c @ rgt) - up * float(c @ up)
        frames.append((name, note, d, cc))
    # front, side and back share one scale; the top view too unless it needs more room (a wide, deep thing in a
    # 16:9 tile) - then it gets its own, and says so
    width = max(need[:3])
    widths = [width, width, width, max(width, need[3])]
    if widths[3] > width * 1.001:
        frames[3] = (frames[3][0], frames[3][1] + f" - its own scale ({width / widths[3]:.2f}x the others)", frames[3][2], frames[3][3])
    for k, (name, note, d, cc) in enumerate(frames):
        width = widths[k]
        pos = cc + d * (R * 3 + 10.0)
        if k == 0:
            s.cam.set(pos=tuple(pos), look=tuple(cc), ortho=width, roll=roll[k])
        else:
            s.cam.cut(float(k), pos=tuple(pos), look=tuple(cc), ortho=width, roll=roll[k])
    # -- two three-quarter views in perspective (front-left from above, back-right from above)
    corner_pts = [tuple(p) for p in P]
    n_ortho = len(frames)
    for k, (name, note, az) in enumerate((("3/4 FRONT-LEFT", "perspective, from +Y and -X", 215.0),
                                          ("3/4 BACK-RIGHT", "perspective, from -Y and +X", 35.0))):
        tt = float(n_ortho + k)
        s.cam.cut(tt, ortho=0.0, roll=0.0)
        s.cam.frame(corner_pts, az=az, el=24.0, lens=40.0, margin=1.18, t=tt)
        frames.append((name, note, None, None))

    # -- tile labels (what each view is) and the measured size on the first tile
    dims = f"{size[0]:.2f} wide (x)  {size[1]:.2f} deep (y)  {size[2]:.2f} high (z) m  -  grid {step:g} m"
    for k, (name, note, _, _) in enumerate(frames):
        out = float(k + 1) if k < len(frames) - 1 else None
        s.text(name, at=(56, 86), style="label", size=label_size, t=float(k), out=out, enter="cut", exit="cut")
        s.text(note, at=(56, 86 + label_size * 1.1), style="small", size=label_size * 0.62, t=float(k), out=out, enter="cut", exit="cut")
        s.text((title + "  -  " if title else "") + dims if k == 0 else dims, at=(56, H - 56), style="small", size=label_size * 0.62,
               t=float(k), out=out, enter="cut", exit="cut")

    # -- what was measured, for the command line to print
    node = one if one is not None else things[0]
    anchors = {k: [round(float(x), 3) for x in v] for k, v in getattr(node, "anchors", {}).items()}
    parts = list(getattr(node, "parts", {}) or {})
    skip = ref | {"parts", "anchors", "mat", "solid", "auto_blend", "inherit_color", "is_ground", "force_blend"}
    handles = sorted(k for k, v in vars(node).items() if k not in skip and not k.startswith("_")
                     and (isinstance(v, (int, float, str)) or callable(v)) and not isinstance(v, bool))
    objs = []
    o = getattr(node, "obj", None)
    if o is not None:
        mine = {n.obj.as_pointer() for n in s._nodes if getattr(n, "obj", None) is not None}
        objs = [c.name for c in o.children_recursive if c.type == "MESH" and c.as_pointer() not in mine][:40]
    info = dict(title=title, lo=[float(v) for v in lo], hi=[float(v) for v in hi], size=[float(v) for v in size],
                origin=[float(v) for v in node.world(0.0)], anchors=anchors, parts=parts, objects=objs,
                handles={k: (round(getattr(node, k), 3) if isinstance(getattr(node, k), float) else
                             getattr(node, k) if isinstance(getattr(node, k), (int, str)) else "()") for k in handles},
                count=len(things), grid=step, figure=bool(show_fig), look=getattr(L, "name", ""))
    print("UMBRA_VIEW " + json.dumps(info))
    return node
