"""Imported 3D models: `s.model(...)` and `python -m umbra inspect file.glb`.

A model file is imported with Blender's importer, cleaned (helper meshes, cameras and lights that come with it are
dropped), restyled with one umbra material, and every object in it becomes an umbra Node:

    m = s.model("truck.glb", at=(0, 2), fit=4.9, fit_axis="y", ground=True, forward="-y", paint="tones")
    m.parts                      # {file object name: Node}  (meshes, empties, armatures)
    m["Wheels"].spin(-300, axis="z")                  # a part is a Node like any other
    m.play("Walk", t=8, dur=6).play("Survey", t=14)   # the file's own animation clips, identical in every renderer
    m.size, m.anchor("front"), m.clips

The model itself is a group Node: colour, opacity, glow, visibility, parenting and every animation work on it as a
whole, and the checks (clipping, walk() routing, physics, near/far planes, cam.frame) see its real meshes.

Clips are sampled out of the file's actions once, at import, and baked like everything else umbra animates: pose-bone
and object channels per baked frame. So the real-time renderer, lint, physics and EEVEE all see the same pose.
"""
import fnmatch
import math
import os

import numpy as np
import bpy

from .node import Node
from .colors import lin

SUPPORTED = ("glb", "gltf", "obj", "fbx", "stl")
FORWARD = {"+y": 0.0, "-y": 180.0, "+x": 90.0, "-x": -90.0}
CLIP_HZ = 120.0                                   # clips are sampled at this rate (then interpolated)
TONE_FLOOR, TONE_GAMMA = 0.12, 0.8                 # paint="tones": darkest shade, contrast softening
_BONE = 'pose.bones["'


# ------------------------------------------------------------------------------------------------ small maths
def _smooth(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def _quat_to_mat(q):
    """(F, 4) wxyz -> (F, 3, 3)."""
    q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    m = np.empty((len(q), 3, 3))
    m[:, 0, 0] = 1 - 2 * (y * y + z * z); m[:, 0, 1] = 2 * (x * y - z * w); m[:, 0, 2] = 2 * (x * z + y * w)
    m[:, 1, 0] = 2 * (x * y + z * w); m[:, 1, 1] = 1 - 2 * (x * x + z * z); m[:, 1, 2] = 2 * (y * z - x * w)
    m[:, 2, 0] = 2 * (x * z - y * w); m[:, 2, 1] = 2 * (y * z + x * w); m[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return m


def _mat_to_quat(R):
    """(F, 3, 3) rotation -> (F, 4) wxyz."""
    F = len(R)
    q = np.empty((F, 4))
    tr = R[:, 0, 0] + R[:, 1, 1] + R[:, 2, 2]
    for i in range(F):
        r = R[i]
        if tr[i] > 0:
            s = math.sqrt(tr[i] + 1.0) * 2
            q[i] = (0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s)
        elif r[0, 0] > r[1, 1] and r[0, 0] > r[2, 2]:
            s = math.sqrt(max(1.0 + r[0, 0] - r[1, 1] - r[2, 2], 1e-12)) * 2
            q[i] = ((r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s)
        elif r[1, 1] > r[2, 2]:
            s = math.sqrt(max(1.0 + r[1, 1] - r[0, 0] - r[2, 2], 1e-12)) * 2
            q[i] = ((r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s)
        else:
            s = math.sqrt(max(1.0 + r[2, 2] - r[0, 0] - r[1, 1], 1e-12)) * 2
            q[i] = ((r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s)
    return q


def _continuous(q):
    """Flip quaternion signs so consecutive samples stay on one hemisphere (interpolation never takes the long way)."""
    q = q.copy()
    for i in range(1, len(q)):
        if float(np.dot(q[i], q[i - 1])) < 0:
            q[i] = -q[i]
    return q


def _compose(loc, quat, scl):
    """(F,3), (F,4), (F,3) -> (F, 4, 4)."""
    F = max(len(loc), len(quat), len(scl))
    M = np.zeros((F, 4, 4))
    M[:, 3, 3] = 1.0
    M[:, :3, :3] = _quat_to_mat(np.broadcast_to(quat, (F, 4)).astype(float)) * np.broadcast_to(scl, (F, 3))[:, None, :]
    M[:, :3, 3] = np.broadcast_to(loc, (F, 3))
    return M


def _decompose(M):
    """(F, 4, 4) -> loc (F, 3), quat (F, 4) wxyz, scale (F, 3). (Shear is dropped.)"""
    R = M[:, :3, :3]
    scl = np.linalg.norm(R, axis=1)
    flip = np.linalg.det(R) < 0
    scl[flip, 0] *= -1
    Rn = R / np.where(np.abs(scl) > 1e-12, scl, 1.0)[:, None, :]
    return M[:, :3, 3].copy(), _mat_to_quat(Rn), scl


def _euler_yxz(R):
    """3x3 rotation -> (pitch_x, roll_y, yaw_z) degrees in umbra's (Blender 'YXZ') order."""
    from mathutils import Matrix
    e = Matrix([list(map(float, r)) for r in R]).to_euler("YXZ")
    return np.degrees([e.x, e.y, e.z])


def _trs_mats(node, ts):
    from .xform import trs
    return np.array([trs(node.pos.at(t), node.rot.at(t), node.scl.at(t)) for t in ts])


# ------------------------------------------------------------------------------------------------ clips
class _Clip:
    """One animation of the file, sampled: targets[key] = dict(loc=(n,3)|None, quat=(n,4)|None, scl=(n,3)|None) on a
    grid of `n` clip times from 0 to `dur` seconds. key = ("obj", object name) or ("bone", armature name, bone name)."""

    def __init__(self, name, dur, n):
        self.name, self.dur = name, float(dur)
        self.grid = np.linspace(0.0, self.dur, n) if n > 1 else np.zeros(1)
        self.targets = {}

    def sample(self, key, u, rest):
        """-> (loc, quat, scl) arrays for clip times u; channels the clip does not key keep `rest`."""
        ch = self.targets.get(key)
        n = len(u)
        out = []
        for c, r in zip(("loc", "quat", "scl"), rest):
            a = None if ch is None else ch.get(c)
            if a is None:
                out.append(np.repeat(np.asarray(r, float)[None], n, axis=0))
            elif len(self.grid) == 1:
                out.append(np.repeat(a[:1], n, axis=0))
            else:
                out.append(np.stack([np.interp(u, self.grid, a[:, i]) for i in range(a.shape[1])], axis=1))
        return out


class _Play:
    def __init__(self, clip, t, dur, loop, speed, fade):
        self.clip, self.t0, self.loop, self.speed, self.fade = clip, float(t), bool(loop), float(speed), max(float(fade), 0.0)
        if dur is not None:
            self.end = self.t0 + max(float(dur), 0.0)
        elif loop:
            self.end = math.inf
        else:
            self.end = self.t0 + clip.dur / max(abs(self.speed), 1e-6)

    def u(self, t):
        d = self.clip.dur
        x = (t - self.t0) * self.speed
        if self.speed < 0:
            x += d
        if d <= 0:
            return 0.0
        return x % d if self.loop else min(max(x, 0.0), d)


def _mixture(plays, t):
    """[(play | None = rest pose, clip time, weight)] at scene time t. plays are sorted by start."""
    i = -1
    for k, p in enumerate(plays):
        if p.t0 <= t:
            i = k
        else:
            break
    if i < 0:
        return [(None, 0.0, 1.0)]
    p = plays[i]
    if t >= p.end:                                          # finished: hold the last pose while easing back to rest
        k = 1.0 if p.fade <= 0 else _smooth((t - p.end) / p.fade)
        return ([(p, p.u(p.end), 1.0 - k)] if k < 1.0 else []) + [(None, 0.0, k)]
    w = 1.0 if (p.fade <= 0 or p.t0 <= 0) else _smooth((t - p.t0) / p.fade)
    if w >= 1.0:
        return [(p, p.u(t), 1.0)]
    return [(q, u, wq * (1.0 - w)) for q, u, wq in _mixture(plays[:i], t)] + [(p, p.u(t), w)]


def _schedule(plays, ts):
    """Who contributes at each of the times ts: [(play | None, frame indices, clip times, weights)]."""
    agg = {}
    for f, t in enumerate(ts):
        for p, u, w in _mixture(plays, t):
            if w <= 1e-9:
                continue
            e = agg.setdefault(id(p) if p is not None else None, [p, [], [], []])
            e[1].append(f); e[2].append(u); e[3].append(w)
    return [(p, np.array(i), np.array(u), np.array(w)) for p, i, u, w in agg.values()], len(ts)


def _blend(sched, key, rest):
    """Blended (loc, quat, scl) of one target over a schedule's times."""
    entries, F = sched
    loc, quat, scl = np.zeros((F, 3)), np.zeros((F, 4)), np.zeros((F, 3))
    rq = np.asarray(rest[1], float)
    for p, idx, u, w in entries:
        w = w[:, None]
        if p is None:
            L, Q, S = (np.repeat(np.asarray(r, float)[None], len(idx), axis=0) for r in rest)
        else:
            L, Q, S = p.clip.sample(key, u, rest)
        ref = np.where(np.linalg.norm(quat[idx], axis=1, keepdims=True) > 1e-9, quat[idx], rq[None])
        Q = np.where((np.sum(Q * ref, axis=1) < 0)[:, None], -Q, Q)
        loc[idx] += w * L
        quat[idx] += w * Q
        scl[idx] += w * S
    quat /= np.maximum(np.linalg.norm(quat, axis=1, keepdims=True), 1e-12)
    return loc, _continuous(quat), scl


def _channel_bags(action, slot):
    """F-curves of an action for one slot (Blender 4.4+ slotted actions; older flat actions as a fallback)."""
    out = []
    layers = getattr(action, "layers", None)
    if layers:
        for layer in layers:
            for st in layer.strips:
                for cb in getattr(st, "channelbags", ()):
                    if slot is None or cb.slot == slot or cb.slot.identifier == getattr(slot, "identifier", None):
                        out.extend(cb.fcurves)
        return out
    return list(getattr(action, "fcurves", ()))


def _extract_clips(objs, fps):
    """Sample every action that animates these objects into _Clip records, then detach the animation so nothing moves
    on its own. -> ({clip name: _Clip}, ignored channel count)"""
    import re
    from mathutils import Euler, Quaternion
    pat = re.compile(r'^pose\.bones\["(.+)"\]\.(location|rotation_quaternion|rotation_euler|rotation_axis_angle|scale)$')
    clips, ignored = {}, 0
    for o in objs:
        ad = o.animation_data
        if ad is None:
            continue
        pairs = []
        if ad.action is not None:
            pairs.append((ad.action, getattr(ad, "action_slot", None)))
        for tr in ad.nla_tracks:
            for st in tr.strips:
                if st.action is not None:
                    pairs.append((st.action, getattr(st, "action_slot", None)))
        seen = set()
        for act, slot in pairs:
            k = (act.name, getattr(slot, "identifier", None))
            if k in seen:
                continue
            seen.add(k)
            f0, f1 = (float(x) for x in act.frame_range)
            dur = max(f1 - f0, 0.0) / fps
            n = max(2, int(math.ceil(dur * CLIP_HZ)) + 1) if dur > 0 else 1
            clip = clips.get(act.name)
            if clip is None:
                clip = clips[act.name] = _Clip(act.name, dur, n)
            frames = f0 + clip.grid * fps
            chans = {}
            for fc in _channel_bags(act, slot):
                m = pat.match(fc.data_path)
                if m:
                    key, prop = ("bone", o.name, m.group(1)), m.group(2)
                elif fc.data_path in ("location", "rotation_quaternion", "rotation_euler", "rotation_axis_angle", "scale"):
                    key, prop = ("obj", o.name), fc.data_path
                else:
                    ignored += 1
                    continue
                chans.setdefault(key, {}).setdefault(prop, {})[fc.array_index] = np.array([fc.evaluate(float(f)) for f in frames])
            for key, props in chans.items():
                if key[0] == "bone":
                    pb = o.pose.bones.get(key[2])
                    if pb is None:
                        continue
                    rest = dict(location=(0.0, 0.0, 0.0), rotation_quaternion=(1.0, 0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0),
                                rotation_euler=(0.0, 0.0, 0.0), rotation_axis_angle=(0.0, 0.0, 1.0, 0.0))
                    order = pb.rotation_mode if len(pb.rotation_mode) == 3 else "XYZ"
                else:
                    rest = dict(location=tuple(o.location), rotation_quaternion=tuple(o.rotation_quaternion), scale=tuple(o.scale),
                                rotation_euler=tuple(o.rotation_euler), rotation_axis_angle=tuple(o.rotation_axis_angle))
                    order = o.rotation_mode if len(o.rotation_mode) == 3 else "XYZ"
                ch = {}

                def full(prop, width):
                    c = props[prop]
                    return np.stack([c.get(i, np.full(len(frames), rest[prop][i])) for i in range(width)], axis=1)
                if "location" in props:
                    ch["loc"] = full("location", 3)
                if "scale" in props:
                    ch["scl"] = full("scale", 3)
                if "rotation_quaternion" in props:
                    q = full("rotation_quaternion", 4)
                elif "rotation_euler" in props:
                    e = full("rotation_euler", 3)
                    q = np.array([list(Euler(tuple(x), order).to_quaternion()) for x in e])
                elif "rotation_axis_angle" in props:
                    a = full("rotation_axis_angle", 4)
                    q = np.array([list(Quaternion(tuple(x[1:]), float(x[0]))) for x in a])
                else:
                    q = None
                if q is not None:
                    ch["quat"] = _continuous(q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12))
                clip.targets[key] = ch
    for o in objs:
        if o.animation_data is not None:
            o.animation_data_clear()
        if o.type == "ARMATURE":                      # the rest pose: whatever an action left behind is wiped
            for pb in o.pose.bones:
                pb.location = (0.0, 0.0, 0.0)
                pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.scale = (1.0, 1.0, 1.0)
    return clips, ignored


# ------------------------------------------------------------------------------------------------ colours in the file
def _srgb_to_lin(a):
    return np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)


class _Images:
    def __init__(self):
        self.cache = {}

    def get(self, img):
        k = img.name
        if k not in self.cache:
            arr = None
            try:
                w, h = img.size
                if w and h:
                    px = np.empty(w * h * 4, dtype=np.float32)
                    img.pixels.foreach_get(px)
                    arr = px.reshape(h, w, 4)[:, :, :3].astype(np.float64)
                    if not img.is_float and img.colorspace_settings.name.lower().startswith("srgb"):
                        arr = _srgb_to_lin(arr)
            except Exception:
                arr = None
            self.cache[k] = arr
        return self.cache[k]


def _upstream(sock, depth=6):
    """Nodes feeding a socket (breadth first, a few levels)."""
    out, frontier = [], [l.from_node for l in sock.links]
    for _ in range(depth):
        nxt = []
        for n in frontier:
            if n not in out:
                out.append(n)
                for i in n.inputs:
                    nxt += [l.from_node for l in i.links]
        frontier = nxt
    return out


def _mat_info(m):
    """-> dict(color=linear rgb factor, image=bpy image | None, uv=uv map name | None, vcol=attribute name | None)"""
    info = dict(color=(0.8, 0.8, 0.8), image=None, uv=None, vcol=None)
    if m is None:
        return info
    info["color"] = tuple(m.diffuse_color[:3])
    nt = m.node_tree if getattr(m, "use_nodes", True) else None
    if nt is None:
        return info
    sh = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None) or \
        next((n for n in nt.nodes if n.type in ("BSDF_DIFFUSE", "EMISSION", "BSDF_TOON")), None)
    if sh is None:
        return info
    inp = sh.inputs.get("Base Color") or sh.inputs.get("Color")
    if inp is None:
        return info
    if not inp.is_linked:
        info["color"] = tuple(inp.default_value[:3])
        return info
    fac = np.ones(3)
    for n in _upstream(inp):
        if n.type == "TEX_IMAGE" and n.image is not None and info["image"] is None:
            info["image"] = n.image
            vec = n.inputs.get("Vector")
            for u in (_upstream(vec, 3) if vec is not None else []):
                if u.type == "UVMAP" and u.uv_map:
                    info["uv"] = u.uv_map
        elif n.type in ("VERTEX_COLOR", "ATTRIBUTE") and info["vcol"] is None:
            info["vcol"] = getattr(n, "layer_name", "") or getattr(n, "attribute_name", "") or "*"
        elif n.type == "RGB":
            fac *= np.array(n.outputs[0].default_value[:3])
        elif n.type in ("MIX", "MIX_RGB") and getattr(n, "blend_type", "") == "MULTIPLY":
            for i in n.inputs:
                if i.type == "RGBA" and not i.is_linked:
                    fac *= np.array(i.default_value[:3])
    info["color"] = tuple(fac) if (info["image"] is not None or info["vcol"]) else tuple(fac * np.array(inp.default_value[:3]))
    return info


def _face_colors(me, images, mats=None, mi=None):
    """Linear rgb of every face as the file paints it: material colour x texture (sampled at the face's corners and
    centre, averaged) x vertex colour. mats / mi: the file's materials and face material indices (kept from before
    the mesh was restyled)."""
    npoly = len(me.polygons)
    if npoly == 0:
        return np.zeros((0, 3))
    if mi is None:
        mi = np.zeros(npoly, dtype=np.int32)
        me.polygons.foreach_get("material_index", mi)
    ls = np.zeros(npoly, dtype=np.int32); me.polygons.foreach_get("loop_start", ls)
    lt = np.zeros(npoly, dtype=np.int32); me.polygons.foreach_get("loop_total", lt)
    nl = len(me.loops)
    mats = list(mats if mats is not None else me.materials) or [None]
    out = np.ones((npoly, 3)) * 0.8
    for k, m in enumerate(mats):
        sel = np.nonzero(np.minimum(mi, len(mats) - 1) == k)[0]
        if not len(sel):
            continue
        info = _mat_info(m)
        col = np.repeat(np.asarray(info["color"], float)[None], len(sel), axis=0)
        img = images.get(info["image"]) if info["image"] is not None else None
        if img is not None and len(me.uv_layers):
            layer = me.uv_layers.get(info["uv"]) if info["uv"] else None
            layer = layer or me.uv_layers.active or me.uv_layers[0]
            uv = np.empty(nl * 2, dtype=np.float32)
            layer.data.foreach_get("uv", uv)
            uv = uv.reshape(-1, 2).astype(np.float64)
            h, w = img.shape[:2]

            def look(p):
                x = np.clip((np.mod(p[:, 0], 1.0) * w).astype(np.int64), 0, w - 1)
                y = np.clip((np.mod(p[:, 1], 1.0) * h).astype(np.int64), 0, h - 1)
                return img[y, x]
            corner = look(uv)
            sums = np.add.reduceat(corner, ls, axis=0) if nl else np.zeros((npoly, 3))
            cen = np.add.reduceat(uv, ls, axis=0) / np.maximum(lt, 1)[:, None] if nl else np.zeros((npoly, 2))
            tex = (sums + look(cen)) / (lt + 1)[:, None]
            col = col * tex[sel]
        if info["vcol"]:
            ca = None
            if info["vcol"] != "*":
                ca = me.color_attributes.get(info["vcol"])
            ca = ca or (me.color_attributes[0] if len(me.color_attributes) else None)
            if ca is not None and ca.name != "paint" and len(ca.data):
                d = np.empty(len(ca.data) * 4, dtype=np.float32)
                ca.data.foreach_get("color", d)
                d = d.reshape(-1, 4)[:, :3].astype(np.float64)
                if len(d) == nl:
                    fc = np.add.reduceat(d, ls, axis=0) / np.maximum(lt, 1)[:, None]
                elif len(d) == len(me.vertices):
                    lv = np.empty(nl, dtype=np.int32); me.loops.foreach_get("vertex_index", lv)
                    fc = np.add.reduceat(d[lv], ls, axis=0) / np.maximum(lt, 1)[:, None]
                elif len(d) == npoly:
                    fc = d
                else:
                    fc = None
                if fc is not None:
                    col = col * fc[sel]
        out[sel] = col
    return out


def _luma(c):
    return c[..., 0] * 0.2126 + c[..., 1] * 0.7152 + c[..., 2] * 0.0722


# ------------------------------------------------------------------------------------------------ the import itself
class _Source:
    """One imported file: its objects (the first instance's), their file-space rest transforms, clips, face colours."""


def _resolve(s, path):
    ext = os.path.splitext(str(path))[1].lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError(f"model(): cannot import '.{ext}' files ({path!r}). Supported: " + ", ".join("." + e for e in SUPPORTED))
    p = os.path.expanduser(str(path))
    cands = [os.path.abspath(p)]
    if not os.path.isabs(p):
        try:
            import inspect
            d = os.path.dirname(os.path.abspath(inspect.getfile(type(s))))
            c = os.path.normpath(os.path.join(d, p))
            if c not in cands:
                cands.append(c)
        except (TypeError, OSError):
            pass
    for c in cands:
        if os.path.isfile(c):
            return c, ext
    raise FileNotFoundError(f"model(): no such file {path!r}. Tried:\n  " + "\n  ".join(cands)
                            + "\n(a relative path is looked up from the current folder, then from the scene file's folder)")


def _run_importer(path, ext):
    if ext in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif ext == "obj":
        bpy.ops.wm.obj_import(filepath=path)
    elif ext == "fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif ext == "stl":
        bpy.ops.wm.stl_import(filepath=path)


def _fix_winding(me):
    """A mesh that encloses a clearly negative volume is inside out: flip its faces (as umbra's own meshes are wound
    outward on build). Cheap: one numpy pass. -> True if it was flipped."""
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    if not n or not len(me.vertices):
        return False
    tri = np.empty(n * 3, dtype=np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    co = np.empty(len(me.vertices) * 3, dtype=np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    a, b, c = co[tri[0::3]], co[tri[1::3]], co[tri[2::3]]
    vol = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0
    ext = co.max(axis=0) - co.min(axis=0)
    if vol >= -0.05 * float(np.prod(np.maximum(ext, 1e-9))):
        return False
    try:
        me.flip_normals()
    except AttributeError:
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
        bm.to_mesh(me)
        bm.free()
    me.update()
    return True


def _import(s, path, ext):
    """Run the importer once for this file; clean what it brought; sample its clips. -> _Source"""
    sc = s.bscene if s is not None else bpy.context.scene
    keep = (sc.frame_start, sc.frame_end, sc.frame_current, sc.render.fps, sc.render.fps_base, sc.camera)
    before, cols_before = set(bpy.data.objects), set(bpy.data.collections)
    fps = sc.render.fps / max(sc.render.fps_base, 1e-6)
    _run_importer(path, ext)
    sc.frame_start, sc.frame_end, sc.frame_current, sc.render.fps, sc.render.fps_base, sc.camera = keep
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    S = _Source()
    S.path, S.ext, S.dropped = path, ext, []
    junk = []
    for o in new:
        helper = any(c.name.startswith("glTF_not_exported") for c in o.users_collection)
        if helper:
            junk.append((o, "helper mesh" if o.type == "MESH" else "helper"))
        elif o.type == "CAMERA":
            junk.append((o, "camera"))
        elif o.type == "LIGHT":
            junk.append((o, "light"))
        elif o.type in ("MESH", "CURVE", "SURFACE", "META", "FONT") and o.type != "MESH":
            pass
    gone = {o for o, _ in junk}
    objs = [o for o in new if o not in gone]           # (before the removal: removed objects cannot be compared)
    for o, why in junk:
        for ch in list(o.children):
            if ch in gone:
                continue
            mw = ch.matrix_world.copy()
            p = o.parent
            while p in gone:
                p = p.parent
            ch.parent = p
            ch.matrix_world = mw
        S.dropped.append(f"dropped {why} '{o.name}'")
    for o, _ in junk:
        bpy.data.objects.remove(o, do_unlink=True)
    for c in set(bpy.data.collections) - cols_before:
        if c.name.startswith("glTF_not_exported") and not len(c.all_objects):
            bpy.data.collections.remove(c)
    for o in objs:                                    # everything belongs to the umbra scene's own collection
        if sc.collection not in o.users_collection and not any(c in o.users_collection for c in sc.collection.children_recursive):
            sc.collection.objects.link(o)
    bpy.context.view_layer.update()
    S.clips, S.ignored = _extract_clips(objs, fps)
    bpy.context.view_layer.update()
    names = {o: o.name for o in objs}
    order, placed = [], set()                          # parents before children
    while len(order) < len(objs):
        for o in objs:
            if o in placed:
                continue
            if o.parent is None or o.parent not in names or o.parent in placed:
                order.append(o)
                placed.add(o)
    S.order = [names[o] for o in order]
    S.objs = {names[o]: o for o in order}
    S.parent = {names[o]: (names[o.parent] if o.parent in names and o.parent_type == "OBJECT" else None) for o in order}
    S.bone_parent = {names[o]: o.parent_type != "OBJECT" and o.parent in names for o in order}
    W = {names[o]: np.array(o.matrix_world, dtype=np.float64) for o in order}
    S.world = W
    S.local = {}
    for n in S.order:
        pn = S.parent[n]
        S.local[n] = np.linalg.inv(W[pn]) @ W[n] if pn is not None else W[n]
    pts = []                                            # import-space vertices, for bounds
    S.tris, S.src_mesh, S.src_data, S.orig_mats, S.orig_mi = {}, {}, {}, {}, {}
    for n in S.order:
        o = S.objs[n]
        if o.type != "MESH":
            continue
        me = o.data
        k = me.as_pointer()
        S.src_mesh[n] = k
        if k not in S.src_data:                         # (the file's materials, kept for paint="tones" / "keep")
            if _fix_winding(me):
                S.dropped.append(f"turned mesh '{me.name}' right side out")
            S.src_data[k] = me
            S.orig_mats[k] = list(me.materials)
            mi = np.zeros(len(me.polygons), dtype=np.int32)
            me.polygons.foreach_get("material_index", mi)
            S.orig_mi[k] = mi
        if not len(o.data.vertices):
            continue
        co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        if len(co) > 60000:
            co = co[np.linspace(0, len(co) - 1, 60000).astype(np.int64)]
        pts.append(co @ W[n][:3, :3].T + W[n][:3, 3])
        o.data.calc_loop_triangles()
        S.tris[n] = len(o.data.loop_triangles)
    S.pts = np.concatenate(pts) if pts else np.zeros((1, 3))
    S.face_col = None                                   # mesh pointer -> per-face linear rgb (paint="tones" / "keep")
    S.face_area = None
    S.variants = {}                                     # (mesh pointer, paint, mat, ink) -> styled mesh
    S.uses = 0
    return S


def _face_info(S):
    """Per-face colours of every mesh of the source (once), and the model's reference lightness for "tones"."""
    if S.face_col is not None:
        return
    images = _Images()
    S.face_col, S.face_area = {}, {}
    ys, ws = [], []
    for n in S.order:
        if n not in S.src_mesh:
            continue
        src = S.src_mesh[n]
        me = S.src_data[src]
        if src not in S.face_col:
            S.face_col[src] = _face_colors(me, images, S.orig_mats[src], S.orig_mi[src])
            ar = np.empty(len(me.polygons), dtype=np.float32)
            me.polygons.foreach_get("area", ar)
            S.face_area[src] = ar.astype(np.float64)
        k = abs(float(np.linalg.det(S.world[n][:3, :3]))) ** (2.0 / 3.0)
        ys.append(_luma(S.face_col[src]))
        ws.append(S.face_area[src] * k)
    y = np.concatenate(ys) if ys else np.ones(1)
    w = np.concatenate(ws) if ws else np.ones(1)
    if not len(y):
        S.y_ref = 1.0
        return
    order = np.argsort(y)
    cw = np.cumsum(w[order])
    i = int(np.searchsorted(cw, 0.9 * cw[-1])) if cw[-1] > 0 else len(y) - 1
    S.y_ref = max(float(y[order[min(i, len(y) - 1)]]), 1e-4)


def _paint_of(S, me_ptr, mode):
    """Per-face rgba paint for one mesh: None -> no paint; "tones" -> shades of the object colour; "keep" -> file colours."""
    n = len(S.face_col[me_ptr])
    if mode is None:
        return np.zeros((n, 4), dtype=np.float32)
    col = S.face_col[me_ptr]
    if mode == "keep":
        return np.concatenate([col, np.ones((n, 1))], axis=1).astype(np.float32)
    k = np.clip(_luma(col) / S.y_ref, 0.0, 1.0) ** TONE_GAMMA
    k = np.maximum(k, TONE_FLOOR)
    a = np.where(k > 0.995, 0.0, 1.0 - k)              # mix(object colour, black, 1 - k) = k x object colour
    return np.concatenate([np.zeros((n, 3)), a[:, None]], axis=1).astype(np.float32)


def _set_face_attrs(me, paint):
    n = len(me.polygons)
    att = me.attributes.get("paint")
    if att is None or att.domain != "FACE" or att.data_type != "FLOAT_COLOR":
        if att is not None:
            me.attributes.remove(att)
        att = me.color_attributes.new("paint", "FLOAT_COLOR", "FACE")
    if n:
        att.data.foreach_set("color", np.asarray(paint, dtype=np.float32).ravel())
    em = me.attributes.get("emit")
    if em is None:
        em = me.attributes.new("emit", "FLOAT", "FACE")
        if n:
            em.data.foreach_set("value", np.zeros(n, dtype=np.float32))


def _styled_mesh(s, S, n, o, mode, mat, ink, k=1.0):
    """The mesh object `n` should carry: the file's mesh with umbra's material and per-face paint (and, for outlines,
    rebuilt with outline geometry). Shared between objects and instances that ask for the same thing.
    k = the model's fit scale (outlines are pushed out in the object's own space: they are sized for its world scale)."""
    src = S.src_mesh[n]
    me = S.src_data[src]
    rigged = any(m.type == "ARMATURE" for m in o.modifiers)
    ink = bool(ink) and not rigged                      # (outlines need rigid geometry)
    iscale = abs(float(np.linalg.det(S.world[n][:3, :3]))) ** (1.0 / 3.0) * k if ink else 1.0
    key = (src, mode, mat, ink, round(iscale, 6))
    if key in S.variants:
        return S.variants[key]
    if mode is not None:
        _face_info(S)
        paint = _paint_of(S, src, mode)
    else:
        paint = np.zeros((len(me.polygons), 4), dtype=np.float32)
    first = not any(v[0] == src and not v[3] for v in S.variants)      # the file's own mesh is still untouched
    if ink:
        from .geom import Mesh
        co = np.empty(len(me.vertices) * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        m = Mesh()
        m.v = [co.reshape(-1, 3).astype(np.float64)]
        m.nv = len(me.vertices)
        m.f = [tuple(p.vertices) for p in me.polygons]
        sm = np.zeros(len(me.polygons), dtype=bool)
        me.polygons.foreach_get("use_smooth", sm)
        m.fsmooth = [bool(x) for x in sm]
        m.fpaint = [tuple(float(c) for c in p) for p in paint]
        m.femit = [0.0] * len(m.f)
        L = s.look
        new = m.build(me.name, ink=True, ink_color=L.ink_color, outward=True)
        att = new.attributes.get("ink_d")
        if att is not None and abs(iscale - 1.0) > 1e-6 and iscale > 1e-9:
            d = np.empty(len(att.data) * 3, dtype=np.float32)
            att.data.foreach_get("vector", d)
            att.data.foreach_set("vector", (d / iscale).astype(np.float32))
        new.materials.append(s.mats.get(mat))
        new.materials.append(s.mats.get("ink"))
        new.materials.append(s.mats.get("ink_hull"))
        S.variants[key] = new
        return new
    target = me if first else me.copy()
    target.materials.clear()
    target.materials.append(s.mats.get(mat))
    if len(target.polygons):
        target.polygons.foreach_set("material_index", np.zeros(len(target.polygons), dtype=np.int32))
    _set_face_attrs(target, paint)
    target.update()
    S.variants[key] = target
    return target


def _instance_objects(s, S):
    """Objects for one more instance: the importer's own the first time, copies (sharing mesh data) afterwards."""
    S.uses += 1
    if S.uses == 1:
        return {n: S.objs[n] for n in S.order}
    out = {}
    for n in S.order:
        o = S.objs[n].copy()
        if o.animation_data is not None:
            o.animation_data_clear()
        s.bscene.collection.objects.link(o)
        out[n] = o
    for n in S.order:
        o = out[n]
        src = S.objs[n]
        if src.parent is not None:
            pn = next((k for k in S.order if S.objs[k] == src.parent), None)
            o.parent = out[pn] if pn is not None else None
        for m in o.modifiers:
            if getattr(m, "object", None) is not None:
                pn = next((k for k in S.order if S.objs[k] == m.object), None)
                if pn is not None:
                    m.object = out[pn]
        if o.type == "ARMATURE":
            for pb in o.pose.bones:
                pb.location, pb.rotation_quaternion, pb.scale = (0, 0, 0), (1, 0, 0, 0), (1, 1, 1)
                pb.rotation_euler = (0, 0, 0)
    return out


# ------------------------------------------------------------------------------------------------ nodes
def _round_axis_of(o):
    """(axis index, radius in the mesh's own units) when mesh object o is round about one of its own axes - a wheel,
    a drum, a pulley - else None."""
    if o is None or o.type != "MESH" or len(o.data.vertices) < 8:
        return None
    co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
    o.data.vertices.foreach_get("co", co)
    P = co.reshape(-1, 3).astype(float)
    lo, hi = P.min(axis=0), P.max(axis=0)
    c, e = (lo + hi) / 2, (hi - lo) / 2
    best = None
    for i in range(3):
        j, k = [a for a in range(3) if a != i]
        big = max(e[j], e[k])
        if min(e[j], e[k]) <= 1e-9 or abs(e[j] - e[k]) > 0.06 * big:
            continue
        r = float(np.hypot(P[:, j] - c[j], P[:, k] - c[k]).max())      # a square section reaches 1.41 x its half width
        if r <= 1.08 * big and (best is None or r / big < best[0]):
            best = (r / big, i, big)
    return None if best is None else (best[1], float(best[2]))


class ModelPart(Node):
    """One object of an imported model (mesh, empty or armature). A Node like any other; it follows the model's colour."""
    inherit_color = True
    _foreign = True                                    # (checks: an imported mesh, tested on its real vertices)

    def __init__(self, scene, obj, name, model, key):
        super().__init__(scene, obj, name)
        self.model, self.key = model, key
        self._file_rest = np.eye(4)

    @property
    def solid(self):
        v = self.__dict__.get("_solid")
        return self.model.solid if v is None else v

    @solid.setter
    def solid(self, v):
        self.__dict__["_solid"] = bool(v)

    @property
    def force_blend(self):                             # a see-through model draws alpha-blended, like add()
        a = self.model
        while a is not None:
            if float(a.alpha.default) < 0.999:
                return True
            a = a.parent
        return False

    def roll(self, radius=None, axis=None, by=None, t=0.0):
        """Node.roll for a part of a model. A round part (a wheel, a drum) measures its own radius and axle when they
        are left out: truck.part("Wheel*").roll()."""
        if radius is None or axis is None:
            found = _round_axis_of(self.obj)
            if found is None:
                raise ValueError(f"{self.model.name}[{self.key!r}].roll(): this part is not round about one of its own axes - "
                                 f"pass radius (metres) and axis ('x', 'y' or 'z')")
            i, r = found
            j = (i + 1) % 3
            if radius is None:
                radius = r * float(np.linalg.norm(self.matrix(float(t))[:3, j]))
            axis = axis or "xyz"[i]
        return Node.roll(self, radius, axis=axis, by=by, t=t)

    # -- clips on this object's own transform
    def _clipped(self):
        return bool(self.model._plays) and self.model._moves(("obj", self.key))

    def _clip_local(self, ts):
        """Local matrices at the times ts: the author's own transform, with the clip's motion in place of the rest."""
        L, Q, S = _blend(_schedule(self.model._plays, ts), ("obj", self.key), self._file_rest_trs)
        C = _compose(L, Q, S)
        A = _trs_mats(self, ts)
        return A @ np.linalg.inv(self._file_rest) @ C

    def local(self, t):
        if self._clipped():
            return self._clip_local([t])[0]
        return Node.local(self, t)

    def bake(self, B):
        o = self.obj
        if not self._clipped():
            Node.bake(self, B)
        else:
            M = self._clip_local(B.times)
            loc, quat, scl = _decompose(M)
            quat = _continuous(quat)
            keep = self.pos, self.rot, self.scl
            from .track import Track
            self.pos, self.rot, self.scl = Track(loc[0]), Track((0.0, 0.0, 0.0)), Track(scl[0])
            try:
                Node.bake(self, B)
            finally:
                self.pos, self.rot, self.scl = keep
            o.rotation_mode = "QUATERNION"
            o.location, o.rotation_quaternion, o.scale = loc[0], quat[0], scl[0]
            jumps = sorted(set(getattr(self.pos, "jumps", ())) | set(getattr(self.rot, "jumps", ())))
            B.vec(o, "location", loc, jumps=jumps)
            B.vec(o, "rotation_quaternion", quat, jumps=jumps)
            B.vec(o, "scale", scl, jumps=jumps)
        if o is not None and o.type == "ARMATURE" and self.model._plays:
            self._bake_pose(B)

    def _bake_pose(self, B):
        o = self.obj
        rest = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
        keys = self.model._bone_keys(self.key)
        if not keys:
            return
        sched = _schedule(self.model._plays, B.times)
        for key in keys:
            pb = o.pose.bones.get(key[2])
            if pb is None:
                continue
            loc, quat, scl = _blend(sched, key, rest)
            pb.rotation_mode = "QUATERNION"
            pb.location, pb.rotation_quaternion, pb.scale = loc[0], quat[0], scl[0]    # (what a constant channel keeps)
            path = _BONE + key[2] + '"].'
            B.vec(o, path + "location", loc)
            B.vec(o, path + "rotation_quaternion", quat)
            B.vec(o, path + "scale", scl)


class Model(Node):
    """What s.model() returns: a group Node holding the file's objects as parts (see umbra/models.py)."""
    is_model = True

    def __init__(self, scene, obj, name):
        super().__init__(scene, obj, name)
        self.solid = True
        self.clips = {}
        self.size = (0.0, 0.0, 0.0)
        self._plays = []
        self._clipdata = {}
        self._meshes = []

    # -- parts
    def part(self, name):
        """A part by the file's object name, or a glob ("Wheels*") - several matches act together."""
        if name in self.parts:
            return self.parts[name]
        hits = [k for k in self.parts if fnmatch.fnmatchcase(k, name)]
        if len(hits) == 1:
            return self.parts[hits[0]]
        if hits:
            return Parts([self.parts[k] for k in hits])
        raise KeyError(f"model '{self.name}' has no part {name!r}. Parts: " + ", ".join(self.parts) +
                       " (exact names or a glob such as 'Wheel*')")

    def __getitem__(self, key):
        return self.part(key)

    # -- clips
    def play(self, name, t=0.0, dur=None, loop=True, speed=1.0, fade=0.2):
        """Play one of the file's clips from scene time t: for dur seconds, or (loop=True) until the next play() or the
        end of the film, or (loop=False, dur=None) once. speed scales the clip's own tempo. Consecutive clips and the
        rest pose cross-fade over `fade` seconds. Call it again to chain clips: m.play("Walk", t=8, dur=6).play("Survey", t=14)."""
        if name not in self._clipdata:
            raise KeyError(f"model '{self.name}' has no clip {name!r}. Clips: " +
                           (", ".join(f"{k} ({v:.2f} s)" for k, v in self.clips.items()) or "none - this file has no animation"))
        p = _Play(self._clipdata[name], t, dur, loop, speed, fade)
        self._plays.append(p)
        self._plays.sort(key=lambda q: q.t0)
        for key in p.clip.targets:                     # objects a clip moves are not static from now on
            if key[0] == "obj" and key[1] in self.parts:
                part = self.parts[key[1]]
                if not getattr(part, "_clip_marked", False):
                    part._clip_marked = True
                    part.pos.add(lambda tt: np.zeros(3), 0.0, 1e9)
        return self

    def _moves(self, key):
        """Does any clip that is played animate this target?"""
        return any(key in p.clip.targets for p in self._plays)

    def _bone_keys(self, arm_key):
        keys = []
        for p in self._plays:
            for k in p.clip.targets:
                if k[0] == "bone" and k[1] == arm_key and k not in keys:
                    keys.append(k)
        return keys

    # -- appearance: what the model is asked, all its meshes do
    def prop(self, name, value, t=0.0, dur=0.0, ease="inout"):
        Node.prop(self, name, value, t, dur, ease)
        for p in self._meshes:
            p.prop(name, value, t, dur, ease)
        return self

    def flicker(self, t=0.0, dur=1.0, lo=0.75, hi=1.0, freq=1.0):
        for p in self._meshes:
            p.flicker(t, dur, lo, hi, freq)
        return self

    def pulse(self, t=0.0, dur=1e6, lo=0.4, hi=1.0, freq=1.0, prop="glow"):
        for p in self._meshes:
            p.pulse(t, dur, lo, hi, freq, prop)
        return self

    @property
    def _target_point(self):                           # labels / look= / look_at aim at the middle of the model
        return self.anchors.get("center")


class Parts:
    """Several parts matched by a glob: every Node method applies to each of them (and returns this group)."""

    def __init__(self, nodes):
        self.nodes = list(nodes)

    def __iter__(self):
        return iter(self.nodes)

    def __len__(self):
        return len(self.nodes)

    def __getattr__(self, name):
        attrs = [getattr(n, name) for n in self.nodes]
        if not all(callable(a) for a in attrs):
            return attrs

        def call(*a, **kw):
            for f in attrs:
                f(*a, **kw)
            return self
        return call


# ------------------------------------------------------------------------------------------------ s.model()
def load(s, path, at=None, rot=None, scale=None, color=None, mat=None, name=None, fit=None, fit_axis="z", ground=False,
         forward="+y", paint=None, parent=None, solid=None, glow=None, alpha=None, shadow=None, ink=None):
    from .scene import FLAT_MATS
    if fit is not None and scale is not None:
        raise ValueError("model(): give fit= (a size in metres) or scale= (a factor), not both - fit already sets the scale")
    if fit_axis not in ("x", "y", "z", "max"):
        raise ValueError(f"model(): fit_axis={fit_axis!r}; use 'z' (height), 'x', 'y' or 'max' (the largest side)")
    fwd = str(forward).lower().strip()
    fwd = {"y": "+y", "x": "+x"}.get(fwd, fwd)
    if fwd not in FORWARD:
        raise ValueError(f"model(): forward={forward!r}; use '+y', '-y', '+x' or '-x' (where the model's nose points in the file)")
    if paint not in (None, "tones", "keep"):
        raise ValueError(f"model(): paint={paint!r}; use None (one colour), 'tones' (the file's light and dark as shades of "
                         f"`color`) or 'keep' (the file's own colours)")
    full, ext = _resolve(s, path)
    cache = s.__dict__.setdefault("_model_sources", {})
    ck = (full, os.path.getmtime(full))
    S = cache.get(ck)
    if S is None:
        S = cache[ck] = _import(s, full, ext)
    objs = _instance_objects(s, S)

    L = s.look
    mat = mat or L.mat
    ink = L.ink if ink is None else ink
    name = name or os.path.splitext(os.path.basename(full))[0]
    if shadow is None:
        shadow = mat not in FLAT_MATS and mat != "glass"

    # placement: the file's import space -> the model's own space (nose to +Y, fitted, optionally on the ground)
    from .xform import rz, sc as scm, tr
    R = rz(FORWARD[fwd])
    P = S.pts @ R[:3, :3].T
    lo, hi = P.min(axis=0), P.max(axis=0)
    ext3 = hi - lo
    k = 1.0
    if fit is not None:
        span = float(ext3.max()) if fit_axis == "max" else float(ext3["xyz".index(fit_axis)])
        if span <= 1e-9:
            raise ValueError(f"model(): '{name}' has no extent along {fit_axis} to fit")
        k = float(fit) / span
    lo, hi = lo * k, hi * k
    off = np.zeros(3)
    if ground:
        off = -np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
    inner = tr(off) @ scm(k) @ R
    lo, hi = lo + off, hi + off

    root_obj = bpy.data.objects.new("model:" + name, None)
    root_obj.rotation_mode = "YXZ"
    s.bscene.collection.objects.link(root_obj)
    m = Model(s, root_obj, name)
    m.at(at, rot, scale)
    meshes = [n for n in S.order if objs[n].type == "MESH"]
    for n in S.order:
        o = objs[n]
        if o.type == "MESH":
            o.name = name if len(meshes) == 1 else f"{name}/{n}"
        else:
            o.name = f"{name}/{n}"
        part = ModelPart(s, o, o.name, m, n)
        if S.bone_parent[n]:                          # parented to a bone of the file's rig: left as Blender has it
            loc_m = np.array(o.matrix_basis, dtype=np.float64)
        else:
            loc_m = S.local[n] if S.parent[n] is not None else inner @ S.world[n]
            o.matrix_parent_inverse.identity()
        l3, q3, s3 = _decompose(loc_m[None])
        part.at(l3[0], _euler_yxz(_quat_to_mat(q3)[0]), s3[0])
        fr = loc_m if S.bone_parent[n] else S.local[n]
        fl, fq, fs = _decompose(fr[None])
        part._file_rest = _compose(fl, fq, fs)[0]
        part._file_rest_trs = (fl[0], fq[0], fs[0])
        if S.parent[n] is not None:
            part.parent_to(m.parts[S.parent[n]])
            o.parent = m.parts[S.parent[n]].obj
        elif not S.bone_parent[n]:
            part.parent_to(m)
            o.parent = root_obj
        o.rotation_mode = "YXZ"
        if o.hide_render:
            part.vis.default = 0.0
        if o.type == "MESH":
            o.data = _styled_mesh(s, S, n, o, paint, mat, ink, k)
            o["glow"] = 1.0
            o.visible_shadow = bool(shadow)
            part.mat = mat
            m._meshes.append(part)
        m.parts[n] = part
    for nm, clip in S.clips.items():
        m._clipdata[nm] = clip
        m.clips[nm] = round(clip.dur, 3)

    m.size = tuple(float(x) for x in (hi - lo))
    c = [float(x) for x in (lo + hi) / 2]
    lo, hi = [float(x) for x in lo], [float(x) for x in hi]
    m.anchors.update(base=(c[0], c[1], lo[2]), center=tuple(c), top=(c[0], c[1], hi[2]), front=(c[0], hi[1], c[2]),
                     rear=(c[0], lo[1], c[2]), left=(lo[0], c[1], c[2]), right=(hi[0], c[1], c[2]))
    lo, hi = np.array(lo), np.array(hi)
    m._box = (lo.copy(), hi.copy())                   # measured on the vertices, in the model's own space (umbra view)
    m.color(color if color is not None else L.prop)
    if glow is not None:
        m.glow(glow)
    if alpha is not None:
        m.opacity(alpha)
    if solid is not None:
        m.solid = bool(solid)
    if parent is not None:
        m.parent_to(parent)
    _log(s, m, S, lo, hi, ground, fit, scale, ink and any(any(md.type == "ARMATURE" for md in objs[n].modifiers) for n in meshes))
    return m


def _log(s, m, S, lo, hi, ground, fit, scale, ink_skipped):
    sz = hi - lo
    parts = list(m.parts)
    shown = ", ".join(parts[:10]) + (f", +{len(parts) - 10} more" if len(parts) > 10 else "")
    line = f"model '{m.name}': {sz[0]:.2f} x {sz[1]:.2f} x {sz[2]:.2f} m (x, y, z) | parts: {shown}"
    if m.clips:
        line += " | clips: " + ", ".join(f"{k} {v:.2f} s" for k, v in m.clips.items())
    hints = []
    if S.dropped and S.uses == 1:
        hints.append(", ".join(S.dropped))
    if not ground and abs(lo[2]) > 0.01 * max(1.0, float(sz.max())) and abs(lo[2]) > 0.005:
        hints.append(f"its base is {abs(lo[2]) * 100:.0f} cm {'above' if lo[2] > 0 else 'below'} `at` (ground=True puts it on the floor)")
    if fit is None and scale is None and (sz.max() > 20.0 or sz.max() < 0.02):
        hints.append("is that the real size? the file may not be in metres: fit=<size in m>")
    if m.clips:
        hints.append("nothing moves until m.play(clip, t=...)")
    if ink_skipped:
        hints.append("rigged meshes get no outline")
    if S.ignored and S.uses == 1:
        hints.append(f"{S.ignored} animated channels other than transforms / bones are ignored (shape keys, materials)")
    s.log(line + ("  -- " + "; ".join(hints) if hints else ""))


# ------------------------------------------------------------------------------------------------ inspect
def inspect_file(path, given=None):
    """`python -m umbra inspect file.glb`: what is inside, in the terms s.model() uses. Runs inside Blender."""
    import time
    out = []

    def say(x=""):
        out.append(x)
    full = os.path.abspath(path)
    ext = os.path.splitext(full)[1].lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError(f"inspect: cannot import '.{ext}' files. Supported: " + ", ".join("." + e for e in SUPPORTED))
    if not os.path.isfile(full):
        raise FileNotFoundError(f"inspect: no such file {full}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 30
    before = set(bpy.data.objects)
    t0 = time.time()
    _run_importer(full, ext)
    dt = time.time() - t0
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    helpers = [o for o in new if any(c.name.startswith("glTF_not_exported") for c in o.users_collection)]
    drop = [o for o in new if o in helpers or o.type in ("CAMERA", "LIGHT")]
    keep = [o for o in new if o not in drop]
    say(f"{os.path.basename(full)}  ({os.path.getsize(full) / 1024:.0f} kB, imported in {dt:.1f} s)")
    pts, tris_total = [], 0
    for o in keep:
        if o.type == "MESH" and len(o.data.vertices):
            co = np.empty(len(o.data.vertices) * 3, dtype=np.float32)
            o.data.vertices.foreach_get("co", co)
            mw = np.array(o.matrix_world)
            pts.append(co.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3])
    if pts:
        P = np.concatenate(pts)
        lo, hi = P.min(axis=0), P.max(axis=0)
    else:
        lo = hi = np.zeros(3)
    sz = hi - lo
    big = float(sz.max())
    unit, k = "metres", 1.0
    if big > 3000:
        unit, k = "millimetres?", 0.001
    elif big > 30:
        unit, k = "centimetres?", 0.01
    elif 0 < big < 0.05:
        unit = "metres (tiny - check the real size)"
    say(f"size as imported: {sz[0]:.3g} x {sz[1]:.3g} x {sz[2]:.3g} units (x, y, z; Blender units)")
    say(f"  lowest point z = {lo[2]:.3g}, footprint centre ({(lo[0] + hi[0]) / 2:.3g}, {(lo[1] + hi[1]) / 2:.3g})")
    if k != 1.0:
        say(f"  read as metres that is {big:.0f} m across: looks like {unit} -> {sz[0] * k:.2f} x {sz[1] * k:.2f} x {sz[2] * k:.2f} m")
    else:
        say(f"  as metres: {sz[0]:.2f} x {sz[1]:.2f} x {sz[2]:.2f} m")
    say("")
    say("objects (the names are m.parts keys; m.part('Wheel*') takes a glob):")
    kids = {}
    for o in new:
        kids.setdefault(o.parent if o.parent in new else None, []).append(o)

    def row(o, depth):
        what = o.type.lower()
        extra = ""
        if o.type == "MESH":
            me = o.data
            me.calc_loop_triangles()
            nt = len(me.loop_triangles)
            nonlocal tris_total
            if o in keep:
                tris_total += nt
            arm = next((m.object for m in o.modifiers if m.type == "ARMATURE" and m.object is not None), None)
            mats = ", ".join(m.name for m in me.materials if m) or "no material"
            extra = f"{nt} tris, {mats}" + (f", skinned to '{arm.name}'" if arm else "") + \
                (f", shares mesh '{me.name}'" if me.users > 1 else "")
            rnd = None if arm else _round_axis_of(o)
            if rnd is not None and o in keep:
                extra += f"; round about its own {'xyz'[rnd[0]]}: m.part({o.name!r}).roll() turns it with the distance driven"
        elif o.type == "ARMATURE":
            extra = f"{len(o.data.bones)} bones"
        elif o.type == "EMPTY":
            nc = len(o.children)
            extra = (f"carries {nc} object" + ("s" if nc > 1 else "")) if nc else ""
        sx = tuple(round(float(x), 3) for x in o.scale)
        if any(abs(x - 1.0) > 1e-3 for x in sx):
            extra += f", scale {sx[0]:g}" if len(set(sx)) == 1 else f", scale {sx}"
        tag = ""
        if o in helpers:
            tag = "  <- helper (bone shape), dropped"
        elif o.type in ("CAMERA", "LIGHT"):
            tag = "  <- dropped"
        say("  " + "  " * depth + f"{o.name:<{max(4, 28 - 2 * depth)}} {what if o.type != 'MESH' else 'mesh'}  {extra}{tag}")
        for c in kids.get(o, []):
            row(c, depth + 1)
    for o in kids.get(None, []):
        row(o, 0)
    say("")
    mats = sorted({m for o in keep if o.type == "MESH" for m in o.data.materials if m}, key=lambda m: m.name)
    if mats:
        say("materials (s.model restyles all of them; paint='tones' keeps their lightness, paint='keep' their colours):")
        imgs = _Images()
        for m in mats:
            info = _mat_info(m)
            c = np.asarray(info["color"], float)
            tex = ""
            if info["image"] is not None:
                a = imgs.get(info["image"])
                if a is not None:
                    c = c * a[::max(1, a.shape[0] // 64), ::max(1, a.shape[1] // 64)].reshape(-1, 3).mean(axis=0)
                tex = f", textured ({info['image'].name} {info['image'].size[0]}x{info['image'].size[1]})"
            hexc = "#" + "".join(f"{int(round(max(0, min(1, (1.055 * v ** (1 / 2.4) - 0.055) if v > 0.0031308 else 12.92 * v)) * 255)):02x}" for v in c)
            say(f"  {m.name:<24} {hexc}{tex}" + (", vertex colours" if info["vcol"] else ""))
        say("")
    arms = [o for o in keep if o.type == "ARMATURE"]
    clips, ignored = _extract_clips(keep, 30.0)
    if clips:
        say("clips (m.play(name, t=..., dur=..., loop=True)):")
        for nm, cl in clips.items():
            bones = sorted({k[1] for k in cl.targets if k[0] == "bone"})
            objs_ = sorted({k[1] for k in cl.targets if k[0] == "obj"})
            what = (f"skeletal ({', '.join(bones)})" if bones else "") + (" + " if bones and objs_ else "") + \
                (f"moves {', '.join(objs_)}" if objs_ else "")
            say(f"  {nm:<20} {cl.dur:.2f} s   {what}")
        say("")
    elif arms:
        say("armatures but no clips: the rig only holds its rest pose")
        say("")
    warns = []
    if tris_total > 200000:
        warns.append(f"{tris_total:,} triangles: heavy - every render process imports it; decimate it if you can")
    roots_scaled = [o for o in keep if o.parent is None and any(abs(x - 1.0) > 1e-3 for x in o.scale)]
    for o in roots_scaled:
        warns.append(f"'{o.name}' scales everything under it by {tuple(round(float(x), 4) for x in o.scale)} (the file's own unit "
                     f"conversion; the size above includes it)")
    if k != 1.0:
        warns.append(f"the size reads as {unit}: give fit= the real size in metres")
    if ignored:
        warns.append(f"{ignored} animated channels are not transforms or bones (shape keys, materials): they are ignored")
    if drop:
        warns.append("dropped on import: " + ", ".join(f"'{o.name}'" for o in drop))
    if warns:
        say("notes:")
        for w in warns:
            say("  - " + w)
        say("")
    h = sz[2] * k
    fit = f"{h:.2f}" if h > 0 else "1.0"
    fwd = "-y" if ext in ("glb", "gltf") else "+y"
    shown = (given or path).replace("\\", "/")
    say("paste (fit = height in metres along z; change it to the real size):")
    say(f'  m = s.model("{shown}", fit={fit}, ground=True, forward="{fwd}")')
    if clips:
        say(f'  m.play("{next(iter(clips))}", t=0)')
    say(f"forward=\"{fwd}\" is " + ("glTF's convention (nose toward -Y after import)" if fwd == "-y" else "a guess") +
        ": check it with `python -m umbra view <file> forward=-y` - the nose should point along the red arrow (+Y)")
    for x in out:
        print("UMBRA_INSPECT " + x)
