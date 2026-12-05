"""Camera. Defined by where it is (`pos`) and what it looks at (`look`); everything animatable.

    cam.set(pos=(8, -9, 5), look=(0, 0, 1), lens=40)
    cam.to(pos=(4, -5, 2), t=2, dur=6)                 # dolly/crane
    cam.orbit(deg=40, t=0, dur=20)                      # slow arc around the look point
    cam.cut(8, pos=(0, -3, 1.6), look=hero.anchor("head"), lens=85)
"""
import math
import numpy as np
from .track import Track, noise1
from .xform import v3, look_matrix, mat_to_quat, norm  # noqa: F401
from . import _check


def _target(x):
    """tuple | Node | callable -> callable t -> np.array(3)."""
    if callable(x):
        return x
    if hasattr(x, "world"):
        c = getattr(x, "_target_point", None)               # an imported model: the middle of it, not its origin
        if c is not None:
            return lambda t: x.world(t, c)
        return lambda t: x.world(t)
    p = v3(x)
    return lambda t: p


def _is_person(x):
    return type(x).__name__ == "Person" and hasattr(x, "part")


def _aim(x):
    """Like _target, for what the camera looks at / focuses on: a person is aimed at the chest, not the feet.
    (Other Nodes keep their origin: existing shots aim at vehicles that way.)"""
    if _is_person(x):
        return x.anchor("chest")
    return _target(x)


_HULL = {}


def _hull_pts(obj):
    """A mesh's extreme vertices (local) along 96 directions: what its silhouette is made of from any side - a
    few hundred points instead of thousands, much tighter than its bounding box (a wing's tips, not a box)."""
    key = (obj.data.as_pointer(), len(obj.data.vertices))
    got = _HULL.get(key)
    if got is None:
        co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
        obj.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(float)
        k = np.arange(96) + 0.5
        phi, z = k * math.pi * (3 - math.sqrt(5)), 1 - 2 * k / 96
        r = np.sqrt(1 - z * z)
        D = np.stack([r * np.cos(phi), r * np.sin(phi), z], axis=1)
        idx = np.unique(np.argmax(co @ D.T, axis=0))
        got = _HULL[key] = co[idx]
    return got


def _extent(x, t, fine=False):
    """World points whose bounding box is what `x` occupies at time t: a person's whole body in its current pose
    (soles to the top of the head, with a little flesh around the joints), a mesh node's bounding box (with its
    children), a group's children; a point / anchor stays a point. fine=True: a mesh node's extreme vertices
    instead of its box corners (frame(over=...): a shot that turns round the thing fits what is really there)."""
    if _is_person(x):
        k = float(getattr(x, "height", 1.75)) / 1.75
        pts = []
        for name, part in x.part.items():
            if name.startswith(("fing", "tip")):
                continue
            pts.append(part.world(t))
        sk = x.sk
        hc = np.asarray(sk.head_c, float)
        top = 0.13 + (0.1 if getattr(x, "_asm_key", (None,) * 3)[2] else 0.0)     # a hat adds a little
        pts.append(x.part["head"].world(t, (hc[0], hc[1], hc[2] + top)))
        pts.append(x.part["head"].world(t, (hc[0], hc[1] + 0.11, hc[2])))
        for s in "lr":
            ah = float(sk.ankle_h)
            pts.append(x.part["foot_" + s].world(t, (0, -0.06, -ah)))
            pts.append(x.part["foot_" + s].world(t, (0, 0.2, -ah)))
            pts.append(x.part["hand_" + s].world(t, (0, 0, -float(sk.L_HAND))))
        P = np.array(pts)
        pad = 0.1 * k                                     # flesh around the joints
        out = [P]
        for dx, dy in ((pad, 0), (-pad, 0), (0, pad), (0, -pad)):
            out.append(P + np.array([dx, dy, 0.0]))
        return np.vstack(out)
    if hasattr(x, "matrix") and hasattr(x, "world"):
        pts = []
        obj = getattr(x, "obj", None)
        if obj is not None and getattr(obj, "type", None) == "MESH" and len(obj.data.vertices):
            co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
            obj.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
            lo, hi = co.min(axis=0), co.max(axis=0)
            m = x.matrix(t)
            if fine:
                pts.extend(_hull_pts(obj) @ m[:3, :3].T + m[:3, 3])
            for cx in ([] if fine else (lo[0], hi[0])):
                for cy in (lo[1], hi[1]):
                    for cz in (lo[2], hi[2]):
                        pts.append(m[:3, :3] @ np.array([cx, cy, cz], float) + m[:3, 3])
        for ch in getattr(x, "children", ()):
            if getattr(ch, "is_overlay", False) or type(ch).__name__ in ("PartNode", "Particle", "LightNode"):
                continue
            pts.extend(_extent(ch, t, fine))
        if not pts:
            pts.append(x.world(t))
        return np.array(pts, dtype=float).reshape(-1, 3)
    return np.array([_target(x)(t)], dtype=float)


def _aim_shift(aim, t):
    """frame(over=...): the look point's shift at time t, a smooth curve (Catmull-Rom) through the sampled shifts."""
    ts = sorted(aim)
    if len(ts) == 1 or t <= ts[0]:
        return np.asarray(aim[ts[0]], float)
    if t >= ts[-1]:
        return np.asarray(aim[ts[-1]], float)
    k = max(i for i in range(len(ts) - 1) if ts[i] <= t)
    p = [np.asarray(aim[ts[min(max(j, 0), len(ts) - 1)]], float) for j in (k - 1, k, k + 1, k + 2)]
    u = (t - ts[k]) / (ts[k + 1] - ts[k])
    return 0.5 * (2 * p[1] + (p[2] - p[0]) * u + (2 * p[0] - 5 * p[1] + 4 * p[2] - p[3]) * u * u
                  + (3 * p[1] - p[0] - 3 * p[2] + p[3]) * u ** 3)


class Camera:
    def __init__(self, scene, obj):
        self.scene = scene
        self.obj = obj
        self.pos = Track((9.0, -10.0, 6.5))
        self.look = Track((0.0, 0.0, 1.0))
        self.roll = Track(0.0)
        self.lens = Track(40.0)
        dof = scene.look.dof
        self.fstop = Track(dof if dof else 0.0)       # 0 = no depth of field
        self.focus = Track(-1.0)                      # < 0 = autofocus on the look point
        self.ortho = Track(0.0)                       # > 0 = orthographic, value = view width in metres
        self.sensor = 36.0

    # ------------------------------------------------------------------ authoring
    def _apply(self, t, dur, ease, pos, look, lens, fstop, focus, roll, ortho):
        _check.timing(self.scene, t, dur, None, "cam.", depth=3)
        jump = dur <= 0
        if pos is not None:
            p = _target(pos)(t + dur)
            self.pos.set(p, t) if jump else self.pos.to(p, t, dur, ease)
        if look is not None:
            if callable(look) or hasattr(look, "world"):
                f = _aim(look)
                if jump:
                    self.look.fn(lambda u, start, f=f, t=t: f(t + u * 1e6), t, 1e6, "linear")
                else:
                    self.look.fn(lambda u, start, f=f, t=t, dur=dur: start + (f(t + dur) - start) * u, t, dur, ease)
                    self.look.fn(lambda u, start, f=f, t=t, dur=dur: f(t + dur + u * 1e6), t + dur, 1e6, "linear")
            else:
                p = v3(look)
                self.look.set(p, t) if jump else self.look.to(p, t, dur, ease)
        for tr, v in ((self.lens, lens), (self.fstop, fstop), (self.roll, roll), (self.ortho, ortho)):
            if v is not None:
                tr.set(float(v), t) if jump else tr.to(float(v), t, dur, ease)
        if focus is not None:
            if callable(focus) or hasattr(focus, "world"):
                f = _aim(focus)
                self.focus.fn(lambda u, start, f=f, t=t: float(np.linalg.norm(f(t + u * 1e6) - self.pos.at(t + u * 1e6))), t, 1e6, "linear")
            else:
                self.focus.set(float(focus), t) if jump else self.focus.to(float(focus), t, dur, ease)
        return self

    def set(self, pos=None, look=None, lens=None, fstop=None, focus=None, roll=None, ortho=None):
        """Starting state. look may be a point, a Node, or node.anchor(...) to keep tracking it."""
        return self._apply(0.0, 0.0, "linear", pos, look, lens, fstop, focus, roll, ortho)

    def to(self, pos=None, look=None, lens=None, fstop=None, focus=None, roll=None, ortho=None, t=0.0, dur=2.0, ease="inout"):
        """Ease any of the camera params to new values over dur."""
        return self._apply(t, dur, ease, pos, look, lens, fstop, focus, roll, ortho)

    def cut(self, t, pos=None, look=None, lens=None, fstop=None, focus=None, roll=None, ortho=None):
        """Hard cut to a new shot at time t."""
        self.scene._cuts.append(float(t))
        if focus is None and self.focus.animated:
            self.focus.set(-1.0, t)
        return self._apply(t, 0.0, "linear", pos, look, lens, fstop, focus, roll, ortho)

    def orbit(self, deg=30.0, t=0.0, dur=10.0, ease="inout", rise=0.0, zoom=1.0, center=None):
        """Arc around the look point (or `center`) by `deg` degrees (positive = counter-clockwise seen from above).
        rise = metres of height gained, zoom < 1 moves closer."""
        def f(u, start):
            c = v3(center) if center is not None else self.look.base(t)
            d = start - c
            a = math.radians(deg * u)
            ca, sa = math.cos(a), math.sin(a)
            k = 1 + (zoom - 1) * u
            return np.array([c[0] + (d[0] * ca - d[1] * sa) * k, c[1] + (d[0] * sa + d[1] * ca) * k, c[2] + d[2] * k + rise * u])
        self.pos.fn(f, t, dur, ease)
        return self

    def push(self, amount=0.3, t=0.0, dur=4.0, ease="inout"):
        """Dolly towards the look point by a fraction of the distance (negative = pull back)."""
        def f(u, start):
            c = self.look.base(t)
            return start + (c - start) * amount * u
        self.pos.fn(f, t, dur, ease)
        return self

    def track(self, target, t=0.0, dur=1e6, blend=0.6, offset=(0, 0, 0)):
        """Keep looking at a moving Node / anchor from t for dur seconds (eases in over `blend`)."""
        f = _aim(target)
        off = v3(offset)

        def g(u, start):
            tt = t + u * dur
            k = 1.0 if blend <= 0 else min(1.0, (tt - t) / blend)
            k = k * k * (3 - 2 * k)
            return start + (f(tt) + off - start) * k
        self.look.fn(g, t, dur, "linear")
        return self

    def follow(self, target, offset=(0, -6, 3), t=0.0, dur=1e6, blend=0.0, local=False):
        """Chase cam: camera position = target + offset, from t for dur seconds. It only moves the camera - pair it
        with look=target / track(target). offset is in world axes; local=True measures it in the target Node's own
        axes (x right, y forward, z up) so the camera swings round with a turning vehicle.
        blend = seconds to glide from the current position into the chase position (0 = snap; use right after a cut)."""
        f = _target(target)
        off = v3(offset)
        node = target if hasattr(target, "matrix") else None

        def g(u, start):
            tt = t + u * dur
            k = 1.0 if blend <= 0 else min(1.0, (tt - t) / blend)
            if local and node is not None:
                m = node.matrix(tt)
                yaw = math.atan2(m[1, 1], m[0, 1]) - math.pi / 2          # heading of the node's +Y axis
                c, s_ = math.cos(yaw), math.sin(yaw)
                o = np.array([off[0] * c - off[1] * s_, off[0] * s_ + off[1] * c, off[2]])
                return start + (f(tt) + o - start) * k
            return start + (f(tt) + off - start) * k
        self.pos.fn(g, t, dur, "linear")
        return self

    def frame(self, targets, az=-35.0, el=28.0, lens=40.0, margin=1.12, t=None, dur=0.0, ease="inout", over=None):
        """Place the camera so every target fits in view. targets = points / Nodes / anchors (evaluated at time t or 0).
        az = where the camera stands around the subject (0 = south looking +Y, 90 = east, -90 = west), el = height angle.
        t=None sets the starting shot; with t it cuts there (dur=0) or eases over dur.
        A person counts with the whole body in its pose at that moment, a prop with its bounding box, a point as a point.
        over=(t0, t1): fit them over that whole span instead of one instant - things that move stay in, and so they do
        through whatever the camera does in the span (an orbit / push / to declared after or before this call): the
        shot is pulled back until every target is inside the frame at every moment of the span, and the aim follows
        the middle of the picture, so the subject stays centred all the way round.
        The shot is worked out when the film is evaluated, so later calls (poses, walks) are taken into account."""
        tt = 0.0 if t is None else t + dur
        targets = list(targets)
        if not targets:
            raise ValueError("cam.frame([]): list at least one thing to fit in view (a person, a Node, an anchor or a point)")
        memo = []

        def solve():
            if memo:
                return memo[0]
            if over is None:
                pts = np.vstack([_extent(x, tt) for x in targets])
            else:
                o0, o1 = float(over[0]), float(over[1])
                cut = [c for c in self.scene._cuts if o0 + 1e-6 < c <= o1 + 1e-6]       # the shot ends at the next cut
                if cut:
                    o1 = min(cut) - 1.0 / self.scene.fps
                n_s = int(min(max((o1 - o0) / 0.25 + 1, 2), 25)) if o1 > o0 else 1
                samples = [o0 + (o1 - o0) * i / max(n_s - 1, 1) for i in range(n_s)]
                per = {s_: np.vstack([_extent(x, s_, fine=True) for x in targets]) for s_ in samples}
                pts = np.vstack(list(per.values()))
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            c = (lo + hi) / 2
            a, e = math.radians(az), math.radians(el)
            back = np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])     # centre -> camera
            right = norm(np.cross(-back, np.array([0, 0, 1.0])))
            up = np.cross(right, -back)
            W, H = self.scene.W, self.scene.H
            th, tv = self.sensor / (2 * lens), self.sensor / (2 * lens) * H / W
            def place(c):
                d = 0.5
                for p in pts:
                    r = p - c
                    depth = float(np.dot(r, back))
                    d = max(d, depth + abs(float(np.dot(r, right))) * margin / th, depth + abs(float(np.dot(r, up))) * margin / tv)
                return c + back * d
            fwd = -back
            # over a span (an orbit, a push): aim at the middle of the thing itself - the shot turns round that
            for _ in range(3 if over is None else 0):    # aim at the middle of what the frame shows, not just the box
                pos = place(c)
                x_, y_ = [], []
                for p in pts:                    # where every point lands on the image (tan units)
                    r = p - pos
                    z = max(float(np.dot(r, fwd)), 1e-3)
                    x_.append(float(np.dot(r, right)) / z)
                    y_.append(float(np.dot(r, up)) / z)
                ox, oy = (min(x_) + max(x_)) / 2, (min(y_) + max(y_)) / 2
                dist = float(np.linalg.norm(c - pos))
                c = c + right * ox * dist + up * oy * dist
            memo.append((place(c), c))
            if over is not None:
                self._fit_span(memo, per, margin, aim)
            return memo[0]
        aim = {}                                 # over=: how far the aim moves off the centre at each sampled moment

        def P(u, start):
            return solve()[0]

        def C(_t):
            c = solve()[1]
            return c + _aim_shift(aim, _t) if aim else c
        t0 = 0.0 if t is None else float(t)
        if t is not None and dur <= 0:
            self.cut(t0, look=C, lens=lens)
        else:
            self._apply(t0, 0.0 if t is None else dur, ease, None, C, lens, None, None, None, None)
        if t is None or dur <= 0:
            if t0 <= 0 and not self.pos.segs:
                self.pos.fn(P, 0.0, 1e6, "linear")
            else:
                self.pos.fn(P, t0, 1e6, "linear")
                if t0 > 0:
                    self.pos.jumps.append(t0)
        else:
            self.pos.fn(lambda u, start: start + (solve()[0] - start) * u, t0, dur, ease)
            self.pos.fn(P, t0 + dur, 1e6, "linear")
        return self

    def _fit_span(self, memo, per, margin, aim):
        """frame(over=...): move the solved shot back or in (along the line from its centre) until the points of every
        sampled moment are just inside the frame (by `margin`) of the camera as it really is at that moment - orbits,
        pushes and lens changes included: the tightest moment fills the frame, none clips. The aim follows the
        middle of the picture at every moment (`aim`: sample time -> shift of the look point), so a thing seen close
        up in perspective, whose near end looms larger as the shot turns, stays centred. Works on copies of the
        camera's tracks, so nothing is evaluated half-built."""
        import copy

        def fresh(tr):
            c = copy.copy(tr)
            c.segs, c.adds, c.jumps, c._starts = list(tr.segs), list(tr.adds), list(tr.jumps), None
            return c
        real = (self.pos, self.look, self.lens, self.ortho, self.roll)
        W, H = self.scene.W, self.scene.H
        base, prev = memo[0], None
        aim.update({s_: np.zeros(3) for s_ in per})
        try:
            for it in range(28):
                self.pos, self.look, self.lens, self.ortho, self.roll = [fresh(tr) for tr in real]
                worst, moved = 0.0, {}
                for s_, pts in per.items():
                    st = self._state(s_)
                    if st["ortho"] > 0:                      # an orthographic view does not get wider by backing off
                        return
                    m = st["m"]
                    d = pts - m[:3, 3]
                    xc, yc, zc = d @ m[:3, 0], d @ m[:3, 1], -(d @ m[:3, 2])
                    th = self.sensor / (2 * st["lens"])
                    tv = th * H / W
                    if float(zc.min()) < 1e-3:               # something behind the camera
                        worst = max(worst, 2.0)
                        continue
                    xx, yy = xc / zc, yc / zc
                    worst = max(worst, float(max(np.abs(xx).max() / th, np.abs(yy).max() / tv)) * margin)
                    ox, oy = float(xx.max() + xx.min()) / 2, float(yy.max() + yy.min()) / 2
                    if abs(ox) > 0.004 * th or abs(oy) > 0.004 * tv:
                        # off the middle of the picture: turn the aim onto it (the look point moves across the view)
                        dist = float(np.linalg.norm(self.look.at(s_) - st["pos"]))
                        moved[s_] = (m[:3, 0] * ox + m[:3, 1] * oy) * dist
                if it < 20 and moved and worst <= 2.0:
                    for s_, v in moved.items():
                        aim[s_] = aim.get(s_, 0.0) + v
                    prev = None
                    continue
                if 0.97 <= worst <= 1.002:
                    return
                if worst < 0.97:                              # room to spare at every moment: move in
                    pos, c = memo[0]
                    memo[0] = (c + (pos - c) * max(worst, 0.3) * 1.005, c)
                    prev = None
                    continue
                if prev is not None and worst > prev * 0.98:  # backing off does not help (the camera moves through
                    memo[0] = base                            # the subject, or follows it): keep the plain fit
                    aim.clear()
                    return
                prev = worst
                pos, c = memo[0]
                memo[0] = (c + (pos - c) * min(worst, 3.0) * 1.01, c)
        finally:
            self.pos, self.look, self.lens, self.ortho, self.roll = real

    def shake(self, amp=0.08, t=0.0, dur=0.7, freq=16.0, decay=True):
        """Impact shake. amp in metres at the look point."""
        def f(tt, s=0.0):
            u = (tt - t) / max(dur, 1e-6)
            k = (1 - u) ** 1.6 if decay else min(1.0, u * 6, (1 - u) * 6)
            return amp * k * np.array([noise1(tt * freq, 1 + s), noise1(tt * freq, 4 + s), noise1(tt * freq, 8 + s)])
        self.look.add(f, t, t + dur)
        self.pos.add(lambda tt: f(tt, 11.0) * 0.35, t, t + dur)
        return self

    def handheld(self, amount=1.0, t=0.0, dur=1e6):
        """Subtle organic drift so locked-off shots still breathe."""
        def f(tt):
            d = float(np.linalg.norm(self.pos.base(tt) - self.look.base(tt)))
            a = 0.006 * amount * d
            return a * np.array([noise1(tt * 0.9, 2), noise1(tt * 0.8, 5), noise1(tt * 1.1, 9)])
        self.look.add(f, t, t + dur)
        return self

    def inspect(self, pos=None, look=None, lens=None, ortho=None):
        """Replace the film's camera with a fixed one for the whole film (`still` / `sheet --cam x,y,z --look x,y,z`).
        Only what is given is replaced; the rest stays as the film has it. Lighting stays aimed as in the film."""
        if pos is not None:
            self.pos = Track(v3(pos))
        if look is not None:
            self.look = Track(v3(look))
        if pos is not None or look is not None:
            self.roll = Track(0.0)
            self.focus = Track(-1.0)
        if lens is not None:
            self.lens = Track(float(lens))
            if ortho is None:
                self.ortho = Track(0.0)
        if ortho is not None:
            self.ortho = Track(float(ortho))
        return self

    # ------------------------------------------------------------------ evaluation
    def state(self, t):
        memo = getattr(self, "_memo", None)              # set while the scene is being baked (Scene._finalize): every label and
        if memo is not None and t in memo:               # overlay node asks for the camera of each frame, dozens of times
            return memo[t]
        st = self._state(t)
        if memo is not None:
            memo[t] = st
        return st

    def _state(self, t):
        pos, look = self.pos.at(t), self.look.at(t)
        if np.linalg.norm(look - pos) < 1e-6:
            look = pos + np.array([0, 1.0, 0])
        m = look_matrix(pos, look, float(self.roll.at(t)))
        foc = float(self.focus.at(t))
        if foc <= 0:
            foc = float(np.linalg.norm(look - pos))
        return {"m": m, "pos": pos, "lens": float(self.lens.at(t)), "fstop": float(self.fstop.at(t)),
                "focus": max(foc, 0.05), "ortho": float(self.ortho.at(t))}

    def project(self, p, t, W, H):
        """World point -> overlay px (x, y, depth). depth <= 0 means behind the camera."""
        st = self.state(t)
        m = st["m"]
        d = v3(p) - m[:3, 3]
        xc, yc, zc = float(d @ m[:3, 0]), float(d @ m[:3, 1]), float(d @ m[:3, 2])
        depth = -zc
        if st["ortho"] > 0:
            k = W / st["ortho"]
            return W / 2 + xc * k, H / 2 - yc * k, depth
        if depth <= 1e-6:
            return W / 2, H / 2, depth
        f = st["lens"] / self.sensor * max(W, H)
        return W / 2 + f * xc / depth, H / 2 - f * yc / depth, depth

    def bake(self, B):
        o, d = self.obj, self.obj.data
        o.rotation_mode = "QUATERNION"
        locs, quats, lens, fst, foc, ort = [], [], [], [], [], []
        prev = None
        for t in B.times:
            st = self.state(t)
            q = mat_to_quat(st["m"])
            if prev is not None and float(np.dot(q, prev)) < 0:
                q = -q
            prev = q
            locs.append(st["pos"]); quats.append(q); lens.append(st["lens"])
            fst.append(st["fstop"]); foc.append(st["focus"]); ort.append(st["ortho"])
        o.location = locs[0]; o.rotation_quaternion = quats[0]
        d.lens = lens[0]
        d.sensor_width = self.sensor
        # Orthographic or lens is a property of each frame (a film may cut from one to the other), not of the film:
        # deciding it from the first baked frame made a shot come out differently in a sheet and in the render.
        is_o = [x > 0 for x in ort]
        d.type = "ORTHO" if is_o[0] else "PERSP"
        if any(is_o):
            last = next(x for x in ort if x > 0)
            for i, x in enumerate(ort):                      # lens frames carry the nearest ortho width along (never 0)
                last = x if x > 0 else last
                ort[i] = last
            d.ortho_scale = ort[0]
            if not all(is_o):
                B.scalar(d, "type", [1.0 if v else 0.0 for v in is_o], const=True)
        dof_on = [f > 0 and not v for f, v in zip(fst, is_o)]
        use_dof = any(dof_on)
        d.dof.use_dof = dof_on[0]
        if use_dof and not all(dof_on):
            B.scalar(d, "dof.use_dof", [1.0 if v else 0.0 for v in dof_on], const=True)
        if use_dof:
            mini = self.scene.look.miniature                 # widen the aperture with distance (tilt-shift feel)
            fst = [(f * min(1.0, 4.0 / max(fo, 1e-3)) ** mini if f > 0 else 64.0) for f, fo in zip(fst, foc)]
            d.dof.aperture_fstop = fst[0]; d.dof.focus_distance = foc[0]
            d.dof.aperture_blades = 0
        B.vec(o, "location", locs)
        B.vec(o, "rotation_quaternion", quats)
        B.scalar(d, "lens", lens)
        if any(is_o):
            B.scalar(d, "ortho_scale", ort)
        if use_dof:
            B.scalar(d, "dof.aperture_fstop", fst)
            B.scalar(d, "dof.focus_distance", foc)
        # safeguard: depth precision. The near plane is pushed out as far as the nearest geometry allows
        # (precision ~ 1 / near), which is what keeps distant coplanar-ish surfaces from z-fighting.
        if B.film_times is not None:                         # one chunk of a film: same planes as the whole film
            film = self.scene.__dict__.get("_clip_film")     # the same for every chunk: worked out once per process
            if film is None:
                film = self.scene._clip_film = self.scene._clip_range(B.film_times, [self.pos.at(t) for t in B.film_times])
            near, far = film[0][B.film_slice], film[1]
        else:
            near, far = self.scene._clip_range(B.times, locs)
        d.clip_start = float(near[0])
        d.clip_end = float(far)
        B.scalar(d, "clip_start", near)
