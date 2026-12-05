"""`python -m umbra trace PICTURE`: a reference picture (side elevation, blueprint, plan view, silhouette, product
photo on a plain background) -> numbers to paste into a model: the outer outline as a closed polygon in metres, or the
upper and lower envelope at stations along the length (a sectioned body's heights / widths), and inner holes.

The subject is cut out the way `view --against` does it (refcheck.raw_mask: alpha channel, or everything clearly away
from the median colour of the border), then cleaned: a thin drawn ground line is cut away, the region a line drawing
encloses is filled (small gaps in its outline closed when needed), and only the largest connected part is kept (text
labels, dimension arrows, specks). Its boundary is followed on the pixel-corner grid and simplified with
Douglas-Peucker to about --points points (sharp corners stay, pixel stair-steps go).

The core (`trace_picture`) is plain numpy and runs anywhere; `run` (inside Blender) reads the picture, draws the check
image and prints one UMBRA_TRACE line for the command line to format."""
import json
import math
import os
import sys

import numpy as np

if __package__:
    from . import refcheck
else:                                                # run as a script by Blender: see the bottom of the file
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from umbra import refcheck

WORK_MAX = 2400                     # pictures are traced at most this many pixels on the long side
POINTS = 48
PROFILE = 24
HOLE_FRAC = 0.005                   # --holes: smallest hole kept, as a fraction of the subject's area
MAX_HOLES = 24


# ------------------------------------------------------------------------------------------------ masks
def dilate(m, r):
    """Square dilation by r pixels (2r + 1 wide)."""
    if r <= 0:
        return m
    o = m.copy()
    for k in range(1, r + 1):
        o[:, k:] |= m[:, :-k]
        o[:, :-k] |= m[:, k:]
    p = o.copy()
    for k in range(1, r + 1):
        p[k:] |= o[:-k]
        p[:-k] |= o[k:]
    return p


def erode(m, r):
    return ~dilate(~m, r) if r > 0 else m


def label(mask, conn=8):
    """Connected parts of a mask -> (labels H x W int32, 0 = none, 1.. = parts; areas indexed by label).
    Runs of pixels row by row, joined with the overlapping runs of the next row (union-find)."""
    H, W = mask.shape
    m = np.zeros((H, W + 2), np.int8)
    m[:, 1:-1] = mask
    d = np.diff(m, axis=1)
    rs, xs = np.nonzero(d == 1)
    _, xe = np.nonzero(d == -1)
    n = len(rs)
    lab = np.zeros((H, W), np.int32)
    if n == 0:
        return lab, np.zeros(1, np.int64)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    k = 1 if conn == 8 else 0
    row_start = np.searchsorted(rs, np.arange(H + 1))
    for r in range(H - 1):
        a0, a1 = row_start[r], row_start[r + 1]
        b0, b1 = row_start[r + 1], row_start[r + 2]
        if a1 == a0 or b1 == b0:
            continue
        A0, A1 = xs[a0:a1, None], xe[a0:a1, None]
        B0, B1 = xs[None, b0:b1], xe[None, b0:b1]
        ii, jj = np.nonzero((A0 < B1 + k) & (B0 < A1 + k))
        for i, j in zip((ii + a0).tolist(), (jj + b0).tolist()):
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[max(ri, rj)] = min(ri, rj)
    roots = np.array([find(i) for i in range(n)])
    uniq, comp = np.unique(roots, return_inverse=True)
    comp = comp.astype(np.int32) + 1
    lens = (xe - xs).astype(np.int64)
    areas = np.bincount(comp, weights=lens, minlength=len(uniq) + 1).astype(np.int64)
    tot = int(lens.sum())
    starts = rs.astype(np.int64) * W + xs
    off = np.repeat(np.cumsum(lens) - lens, lens)
    idx = np.repeat(starts, lens) + (np.arange(tot) - off)
    lab.ravel()[idx] = np.repeat(comp, lens)
    return lab, areas


def trim_ground(raw):
    """A thin drawn ground line: a band of rows at most ~1 % of the height thick, much fuller than the rows next to it,
    in the lower half, reaching past the rest of the drawing on a side. -> (cleaned mask, [(row0, row1)])."""
    H, W = raw.shape
    if not raw.any():
        return raw, []
    cov = raw.sum(axis=1)
    cols = np.nonzero(raw.any(axis=0))[0]
    rows = np.nonzero(cov)[0]
    ext = cols[-1] - cols[0] + 1
    top, bot = rows[0], rows[-1]
    cand = cov >= 0.45 * ext
    thick = max(3, int(0.012 * H))
    out, cut = raw, []
    r = 0
    while r < H:
        if not cand[r]:
            r += 1
            continue
        r1 = r
        while r1 + 1 < H and cand[r1 + 1]:
            r1 += 1
        if r1 - r + 1 <= thick and r > top + 0.5 * (bot - top):
            c = cov[r:r1 + 1].max()
            above = cov[max(0, r - 2):r].max() if r > 0 else 0
            below = cov[r1 + 1:r1 + 3].max() if r1 + 1 < H else 0
            if above < 0.5 * c and below < 0.5 * c:
                rest = out.copy()
                rest[r:r1 + 1] = False
                rc = np.nonzero(rest.any(axis=0))[0]
                lc = np.nonzero(raw[r:r1 + 1].any(axis=0))[0]
                past = 0.02 * ext
                if len(rc) == 0 or lc[0] < rc[0] - past or lc[-1] > rc[-1] + past:
                    keep = np.zeros(W, bool)                          # (what goes on through the line, both sides)
                    if r > 0 and r1 + 1 < H:
                        keep = raw[r - 1] & raw[r1 + 1]
                    rest[r:r1 + 1] = raw[r:r1 + 1] & keep[None, :]
                    out = rest
                    cut.append((int(r), int(r1 + 1)))
        r = r1 + 1
    return out, cut


def _thick(raw):
    """Share of the subject's pixels whose four neighbours are subject too: ~1 for a solid silhouette, small for lines."""
    n = int(raw.sum())
    if n == 0:
        return 0.0
    e = raw.copy()
    e[1:] &= raw[:-1]; e[:-1] &= raw[1:]; e[:, 1:] &= raw[:, :-1]; e[:, :-1] &= raw[:, 1:]
    return float(e.sum()) / n


def fill(raw, close=None):
    """Fill what the subject encloses; with a line drawing whose outline has gaps, close them first (dilate, fill,
    erode back). close = None: decide. -> (filled, closed raw, radius used, note)."""
    H, W = raw.shape
    solid = _thick(raw) > 0.55
    if close is not None:
        radii = [int(close)]
    elif solid:
        radii = [0]
    else:
        s = max(H, W)
        radii = sorted({0} | {max(1, int(round(s * f))) for f in (0.0015, 0.003, 0.006, 0.012)})
    first = None
    total = max(int(raw.sum()), 1)
    for r in radii:
        m = dilate(raw, r)
        f = refcheck.fill_holes(m)
        if r:
            f = erode(f, r)
            m = erode(m, r) | raw
        lab, areas = label(f)
        if len(areas) < 2:
            continue
        big = int(np.argmax(areas[1:])) + 1
        A = areas[big]
        ink = int((raw & (lab == big)).sum())
        res = (f, m, r, lab, areas, big)
        if first is None:
            first = res + (ink / total,)
        # filled (the lines are a small part of it) and holding most of the drawing's lines
        if close is not None or solid or (ink < 0.6 * A and ink > 0.5 * total):
            note = ("" if r == 0 else f"gaps in the outline up to {2 * r} px closed" + ("" if close is not None else " (a line drawing)"))
            return res + (note,)
    if first is None:
        return None
    note = (f"the largest part holds only {first[-1] * 100:.0f} % of the picture's lines: if the outline is open (a line "
            f"drawing with gaps), pass --close PX (about half the widest gap); if the picture has several views or labels "
            f"touching the subject, pass --box")
    return first[:-1] + (note,)


# ------------------------------------------------------------------------------------------------ outlines
def loops(mask, conn=8):
    """Boundary loops of a mask, followed along pixel edges -> [(N x 2 float array (x, y) of edge midpoints in
    pixels, signed area)]; area > 0 for an outer boundary, < 0 around a hole (y down). conn = how diagonal pixels
    join: 8 (one part) or 4 (two parts)."""
    H, W = mask.shape
    P = np.zeros((H + 2, W + 2), bool)
    P[1:-1, 1:-1] = mask
    WV = W + 3
    ys, xs = np.nonzero(P)
    S, E, D = [], [], []
    for (dy, dx), (c0, c1), dcode in (((-1, 0), ((0, 0), (1, 0)), 0), ((0, 1), ((1, 0), (1, 1)), 1),
                                      ((1, 0), ((1, 1), (0, 1)), 2), ((0, -1), ((0, 1), (0, 0)), 3)):
        sel = ~P[ys + dy, xs + dx]
        y, x = ys[sel], xs[sel]
        S.append((y + c0[1]) * WV + x + c0[0])
        E.append((y + c1[1]) * WV + x + c1[0])
        D.append(np.full(len(y), dcode, np.int8))
    S, E, D = np.concatenate(S), np.concatenate(E), np.concatenate(D)
    n = len(S)
    if n == 0:
        return []
    order = np.argsort(S, kind="stable")
    ss = S[order]
    lo = np.searchsorted(ss, E, "left")
    hi = np.searchsorted(ss, E, "right")
    c1 = order[np.minimum(lo, n - 1)]
    c2 = order[np.minimum(lo + 1, n - 1)]
    pref = (D + 3) % 4 if conn == 8 else (D + 1) % 4               # left turn joins diagonal pixels (inside is right)
    nxt = np.where((hi - lo) == 1, c1, np.where(D[c1] == pref, c1, c2)).tolist()
    seen = np.zeros(n, bool)
    out = []
    sx, sy = (S % WV).astype(float), (S // WV).astype(float)
    ex, ey = (E % WV).astype(float), (E // WV).astype(float)
    for e0 in range(n):
        if seen[e0]:
            continue
        chain = []
        e = e0
        while not seen[e]:
            seen[e] = True
            chain.append(e)
            e = nxt[e]
        c = np.array(chain)
        vx, vy = sx[c] - 1, sy[c] - 1                                  # corners, in pixel coordinates
        area = 0.5 * float(np.sum(vx * np.roll(vy, -1) - np.roll(vx, -1) * vy))
        mid = np.stack([(sx[c] + ex[c]) / 2 - 1, (sy[c] + ey[c]) / 2 - 1], axis=1)
        out.append((mid, area))
    return out


def _dp(P, eps):
    """Douglas-Peucker on an open polyline -> keep mask."""
    n = len(P)
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a = P[i]
        seg = P[j] - a
        Q = P[i + 1:j] - a
        L = math.hypot(seg[0], seg[1])
        d = np.hypot(Q[:, 0], Q[:, 1]) if L < 1e-12 else np.abs(seg[0] * Q[:, 1] - seg[1] * Q[:, 0]) / L
        k = int(np.argmax(d))
        if d[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack.append((i, m))
            stack.append((m, j))
    return keep


def simplify_closed(P, eps):
    """Douglas-Peucker on a closed polygon (split at its two farthest-apart points) -> the kept points, in order."""
    n = len(P)
    if n <= 4:
        return P.copy()
    i0 = int(np.argmax(np.hypot(*(P - P.mean(axis=0)).T)))
    Q = np.roll(P, -i0, axis=0)
    i1 = int(np.argmax(np.hypot(*(Q - Q[0]).T)))
    i1 = min(max(i1, 1), n - 1)
    k1 = _dp(Q[:i1 + 1], eps)
    k2 = _dp(np.vstack([Q[i1:], Q[:1]]), eps)
    keep = np.zeros(n, bool)
    keep[:i1 + 1] |= k1
    keep[i1:] |= k2[:-1]
    return Q[keep]


def simplify_to(P, n_pts, floor=0.9):
    """About n_pts points: the smallest tolerance (never under `floor` px: the stair-steps go) that gives at most
    n_pts. -> (points, tolerance px)."""
    a = simplify_closed(P, floor)
    if len(a) <= n_pts:
        return a, floor
    lo, hi = floor, float(np.ptp(P, axis=0).max())
    best = simplify_closed(P, hi)
    for _ in range(32):
        mid = (lo + hi) / 2
        s = simplify_closed(P, mid)
        if len(s) <= n_pts:
            hi, best = mid, s
        else:
            lo = mid
        if hi - lo < 0.02:
            break
    return best, hi


def _ccw_from(P):
    """Counter-clockwise in metres (y up), starting at the lowest point (the leftmost of the lowest)."""
    x, y = P[:, 0], P[:, 1]
    if 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) < 0:
        P = P[::-1]
    i = int(np.lexsort((P[:, 0], P[:, 1]))[0])
    return np.roll(P, -i, axis=0)


# ------------------------------------------------------------------------------------------------ the trace
def cut_out(img, o, inside=None, ground_row=None):
    """The subject of a picture (H x W x 4), cleaned: raw mask (alpha / away from the border colour), --invert, only
    inside `inside` (x0, y0, x1, y1), everything below ground_row cut (or a thin drawn ground line when o['ground'] is
    'auto'), the enclosed region filled (gaps closed), the largest part kept (o['keep_all']: every part).
    -> dict(subj, raw, rawc, rad, lab, areas, big, keep_ids, how, notes, ground_cut)."""
    raw, how = refcheck.raw_mask(img, refcheck.THRESH if o.get("threshold") is None else float(o["threshold"]))
    notes = []
    if o.get("invert"):
        raw = ~raw
        raw &= refcheck.fill_holes(~raw)                    # what is enclosed, not what reaches the border
        how += ", inverted (the subject has the border's colour and is enclosed)"
    if inside is not None:
        keep = np.zeros_like(raw)
        keep[inside[1]:inside[3], inside[0]:inside[2]] = True
        raw &= keep
    H, W = raw.shape
    if ground_row is not None and 0 < ground_row < H:
        raw[ground_row:] = False
    ground_cut, res = [], None
    if o.get("ground", "auto") == "auto":
        raw0 = raw
        raw, ground_cut = trim_ground(raw)
        if ground_cut:
            res = fill(raw, o.get("close"))
            res0 = fill(raw0, o.get("close"))
            if res is None or (res0 is not None and res[4][res[5]] < 0.7 * res0[4][res0[5]]):
                raw, res, ground_cut = raw0, res0, []                  # cutting it broke the outline: keep it
                notes.append("a long thin line at the bottom was kept: cutting it opened the outline (--ground ROW "
                             "cuts below a row)")
    if int(raw.sum()) < 30:
        raise ValueError(f"found no subject (background: {how}); try a lower --threshold (default 0.07, e.g. 0.03), --invert, or --box x0,y0,x1,y1")
    if res is None:
        res = fill(raw, o.get("close"))
    if res is None:
        raise ValueError(f"found no subject (background: {how})")
    filled, rawc, rad, lab, areas, big, fnote = res
    if fnote:
        notes.append(fnote)
    A = int(areas[big])
    if o.get("keep_all"):
        keep_ids = [i for i in range(1, len(areas)) if areas[i] >= max(30, 0.001 * A)]
    else:
        keep_ids = [big]
    return dict(subj=np.isin(lab, keep_ids), raw=raw, rawc=rawc, rad=rad, lab=lab, areas=areas, big=big,
                keep_ids=keep_ids, how=how, notes=notes, ground_cut=ground_cut)


def _resize(img, w, h):
    from .view import resize
    return resize(img, w, h)


def trace_picture(rgba, o):
    """rgba: H x W x 4 floats 0-1, top row first. o: dict(threshold, invert, box, ground, close, keep_all, points,
    holes, profile, scale, origin, flip) - see the command line. -> dict of everything found (pixel coordinates are
    the original picture's)."""
    h0, w0 = rgba.shape[:2]
    f = 1.0
    if max(h0, w0) > WORK_MAX:
        f = WORK_MAX / max(h0, w0)
        rgba = _resize(rgba, max(1, int(round(w0 * f))), max(1, int(round(h0 * f))))
    ph, pw = rgba.shape[:2]
    notes = []
    # -- the region to trace
    ex = (0, 0, pw, ph)
    inside = None
    if o.get("box"):
        b = [int(round(v * f)) for v in o["box"]]
        b = [max(0, min(pw, b[0])), max(0, min(ph, b[1])), max(0, min(pw, b[2])), max(0, min(ph, b[3]))]
        if b[2] - b[0] < 8 or b[3] - b[1] < 8:
            raise ValueError(f"--box {','.join(f'{v:g}' for v in o['box'])}: empty inside the {w0} x {h0} picture "
                             f"(x0,y0,x1,y1 in pixels from the top-left corner)")
        g = max(4, int(0.03 * max(b[2] - b[0], b[3] - b[1])))
        ex = (max(0, b[0] - g), max(0, b[1] - g), min(pw, b[2] + g), min(ph, b[3] + g))
        inside = (b[0] - ex[0], b[1] - ex[1], b[2] - ex[0], b[3] - ex[1])
    img = rgba[ex[1]:ex[3], ex[0]:ex[2]]
    gl = o.get("ground", "auto")
    row = None
    if gl not in (None, "auto", "none"):
        row = int(round(float(gl) * f)) - ex[1]
        notes.append(f"everything below row {float(gl):g} cut away (--ground)")
    c = cut_out(img, o, inside, row)
    raw, rawc, rad, lab, areas, big, keep_ids, subj, how = (c[k] for k in ("raw", "rawc", "rad", "lab", "areas", "big",
                                                                           "keep_ids", "subj", "how"))
    ground_cut = c["ground_cut"]
    for r0, r1 in ground_cut:
        notes.append(f"a thin ground line cut away at rows {(r0 + ex[1]) / f:.0f}-{(r1 + ex[1]) / f:.0f} "
                     f"(--ground none keeps it)")
    notes += c["notes"]
    H, W = raw.shape
    A = int(areas[big])
    dropped = [i for i in range(1, len(areas)) if i not in keep_ids]
    drop_info = None
    if dropped:
        j = max(dropped, key=lambda i: areas[i])
        yy, xx = np.nonzero(lab == j)
        drop_info = dict(n=len(dropped), frac=float(areas[j]) / A,
                         at=[float((xx.mean() + ex[0]) / f), float((yy.mean() + ex[1]) / f)])
    ys, xs = np.nonzero(subj)
    bx0, by0, bx1, by1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    rim = np.concatenate([raw[by0:by0 + 3, bx0:bx1].any(0), raw[by1 - 3:by1, bx0:bx1].any(0),
                          raw[by0:by1, bx0:bx0 + 3].any(1), raw[by0:by1, bx1 - 3:bx1].any(1)])
    if bx1 - bx0 >= 0.97 * W and by1 - by0 >= 0.97 * H and float(rim.mean()) > 0.8:
        notes.append("the subject fills the whole picture: a frame drawn around it, or a busy background? "
                     "Pass --box x0,y0,x1,y1 around the subject (and look at the check image)")
    # -- outlines (pixel coordinates of the working picture)
    n_pts = int(o.get("points") or POINTS)
    outs = []
    for i in sorted(keep_ids, key=lambda i: -areas[i]):
        m = lab == i
        cand = [(p, a) for p, a in loops(m, 8) if a > 0]
        p, a = max(cand, key=lambda pa: pa[1])
        outs.append(p)
    main_pts, eps = simplify_to(outs[0], n_pts)
    simp = [main_pts] + [simplify_closed(p, eps) for p in outs[1:]]
    # -- holes
    holes = []
    n_holes = 0
    if o.get("holes") is not None:
        frac = float(o["holes"])
        hole_m = subj & ~rawc
        hl, ha = label(hole_m, 4)
        # (a region touching the subject's outer edge is not a hole: it is a gap the closing bridged)
        edge = set(np.unique(hl[dilate(~subj, 1) & hole_m]).tolist())
        # (and in a line drawing the space just inside the outer line is the drawing's inside, not a hole)
        most = 0.35 * A if _thick(raw) <= 0.55 else A
        ids = [i for i in range(1, len(ha)) if frac * A <= ha[i] <= most and i not in edge]
        ids.sort(key=lambda i: -ha[i])
        n_holes = len(ids)
        for i in ids[:MAX_HOLES]:
            m = hl == i
            cand = [(p, a) for p, a in loops(m, 4) if a > 0]
            if not cand:
                continue
            p, _ = max(cand, key=lambda pa: pa[1])
            holes.append((simplify_closed(p, eps), int(ha[i])))
    # -- profile
    prof = None
    K = o.get("profile")
    vertical = bool(o.get("vertical"))
    if K:
        K = max(2, int(K))
        sm = subj.T if vertical else subj                   # stations along the picture's vertical: rows
        a0, a1 = (by0, by1) if vertical else (bx0, bx1)
        n_ = sm.shape[0]
        has = sm.any(axis=0)
        first = np.argmax(sm, axis=0).astype(float)
        last = (n_ - np.argmax(sm[::-1], axis=0)).astype(float)
        prof = []
        for k in range(K):
            x = a0 + (a1 - a0) * k / (K - 1)
            c = int(min(max(math.floor(x), a0), a1 - 1))
            if has[c]:
                prof.append((x, last[c], first[c]))       # (station px, bottom / right px, top / left px)
    # -- back to the original picture's pixels
    def orig(P):
        return np.stack([(P[:, 0] + ex[0]) / f, (P[:, 1] + ex[1]) / f], axis=1)
    box = [(bx0 + ex[0]) / f, (by0 + ex[1]) / f, (bx1 + ex[0]) / f, (by1 + ex[1]) / f]
    bw, bh = box[2] - box[0], box[3] - box[1]
    # -- metres
    sc = o.get("scale")
    if sc is None:
        k_m, scale_how = 1.0 / bw, "none"
    elif sc[0] == "length":
        k_m, scale_how = sc[1] / bw, f"--length {sc[1]:g}"
    elif sc[0] == "height":
        k_m, scale_how = sc[1] / bh, f"--height {sc[1]:g}"
    else:
        (x0, y0, x1, y1), M = sc[1], sc[2]
        dpx = math.hypot(x1 - x0, y1 - y0)
        if dpx < 1:
            raise ValueError("--scale: the two points are the same pixel")
        k_m, scale_how = M / dpx, f"--scale {x0:g},{y0:g},{x1:g},{y1:g}={M:g} ({dpx:.1f} px)"
    org = (o.get("origin") or "bottom-centre").replace("center", "centre")
    flip = bool(o.get("flip"))
    if org == "bottom-left":
        ox, oy = (box[2] if flip else box[0]), box[3]
    elif org == "centre":
        ox, oy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    else:
        ox, oy = (box[0] + box[2]) / 2, box[3]
    sx = -1.0 if flip else 1.0

    def metres(Pp):
        return np.stack([(Pp[:, 0] - ox) * k_m * sx, (oy - Pp[:, 1]) * k_m], axis=1)
    polys = []
    for p in simp:
        po = orig(p)
        pm = metres(po)
        # keep the pixel points in the same order as the metre points
        x, y = pm[:, 0], pm[:, 1]
        if 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) < 0:
            pm, po = pm[::-1], po[::-1]
        i = int(np.lexsort((pm[:, 0], pm[:, 1]))[0])
        polys.append(dict(m=np.roll(pm, -i, axis=0).tolist(), px=np.roll(po, -i, axis=0).tolist()))
    hole_out = []
    for p, apx in holes:
        po = orig(p)
        pm = metres(po)
        x, y = pm[:, 0], pm[:, 1]
        if 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) < 0:
            pm, po = pm[::-1], po[::-1]
        hole_out.append(dict(m=pm.tolist(), px=po.tolist(), area=apx / f / f * k_m * k_m,
                             centre=pm.mean(axis=0).tolist()))
    prof_out = None
    if prof is not None:
        rows = []
        for x, b_, t_ in prof:
            if vertical:                                   # (row, right column, left column)
                yo, ro, lo_ = (x + ex[1]) / f, (b_ + ex[0]) / f, (t_ + ex[0]) / f
                u, v = (lo_ - ox) * k_m * sx, (ro - ox) * k_m * sx
                rows.append(dict(px=[yo, lo_, ro], m=[(oy - yo) * k_m, min(u, v), max(u, v)]))
            else:
                xo, bo, to = (x + ex[0]) / f, (b_ + ex[1]) / f, (t_ + ex[1]) / f
                rows.append(dict(px=[xo, bo, to], m=[(xo - ox) * k_m * sx, (oy - bo) * k_m, (oy - to) * k_m]))
        rows.sort(key=lambda r: r["m"][0])
        prof_out = rows
    return dict(size=[w0, h0], work=f, how=how, box=box, aspect=bw / max(bh, 1e-9), k=k_m, scale=scale_how,
                origin=org, origin_px=[ox, oy], flip=flip, eps_px=eps / f, close=rad / f if rad else 0,
                ground=[[(r0 + ex[1]) / f, (r1 + ex[1]) / f] for r0, r1 in ground_cut], dropped=drop_info,
                notes=notes, vertical=vertical, outline=polys[0], parts=polys[1:], holes=hole_out, n_holes=n_holes, profile=prof_out,
                region=[ex[0] / f, ex[1] / f, ex[2] / f, ex[3] / f], subject_px=int(subj.sum()),
                _mask=(subj, ex, f))


# ------------------------------------------------------------------------------------------------ the check image
def _line(px, a, b, col, t=2):
    h, w = px.shape[:2]
    n = int(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 1.5) + 2
    u = np.linspace(0, 1, n)
    x = a[0] + (b[0] - a[0]) * u
    y = a[1] + (b[1] - a[1]) * u
    r = t / 2.0
    for dx in np.arange(-r + 0.5, r, 1.0):
        for dy in np.arange(-r + 0.5, r, 1.0):
            xi = np.floor(x + dx).astype(int)
            yi = np.floor(y + dy).astype(int)
            ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
            px[yi[ok], xi[ok]] = col


def _dot(px, p, col, r=3):
    h, w = px.shape[:2]
    x, y = int(round(p[0])), int(round(p[1]))
    px[max(0, y - r):max(0, min(h, y + r + 1)), max(0, x - r):max(0, min(w, x + r + 1))] = col


def _nice(x):
    best = 1e-4
    for e in range(-4, 5):
        for m in (1.0, 2.0, 5.0):
            if m * 10.0 ** e <= x:
                best = m * 10.0 ** e
    return best


def draw(rgba, r, out, tmp, name):
    """The picture with the trace over it: subject tinted, outline red with numbered points, holes orange, the box
    green, the origin and metre axes yellow, profile stations blue."""
    from .view import Canvas, resize
    subj, ex, f = r["_mask"]
    R0, R1 = int(round(ex[0] / f)), int(round(ex[1] / f))             # the region traced (all of it, or --box + margin)
    R2, R3 = int(round(ex[2] / f)), int(round(ex[3] / f))
    rgba = rgba[R1:R3, R0:R2]
    h0, w0 = rgba.shape[:2]
    rgb = rgba[..., :3] * rgba[..., 3:4] + (1 - rgba[..., 3:4])        # transparent -> on white
    show = min(3.0, 1500.0 / max(w0, 1), 1150.0 / max(h0, 1))          # (small pictures and boxes shown bigger)
    if abs(show - 1.0) > 1e-3:
        rgb = resize(rgb, max(1, int(round(w0 * show))), max(1, int(round(h0 * show))))
    ph, pw = rgb.shape[:2]
    px = rgb * 0.6 + 0.4                                                # faded, so the trace stands out
    ms = resize(subj.astype(np.float32), pw, ph) > 0.5
    px[ms] = px[ms] * 0.7 + np.array([0.25, 0.65, 1.0]) * 0.3
    S = lambda p: ((p[0] - R0) * show, (p[1] - R1) * show)             # noqa: E731  original px -> shown px
    green, red, orange, yellow, blue = (0.1, 0.7, 0.25), (0.9, 0.08, 0.05), (1.0, 0.5, 0.0), (0.85, 0.65, 0.0), (0.15, 0.35, 0.95)
    b = list(S(r["box"][:2])) + list(S(r["box"][2:]))
    for a_, b_ in (((b[0], b[1]), (b[2], b[1])), ((b[2], b[1]), (b[2], b[3])), ((b[2], b[3]), (b[0], b[3])), ((b[0], b[3]), (b[0], b[1]))):
        _line(px, a_, b_, green, 1)
    labels = []
    if r["profile"]:
        for i, row in enumerate(r["profile"]):
            s_, u_, v_ = row["px"]
            if r.get("vertical"):
                p0, p1 = S((u_, s_)), S((v_, s_))
            else:
                p0, p1 = S((s_, u_)), S((s_, v_))
            _line(px, p0, p1, blue, 1)
            _dot(px, p0, blue, 2)
            _dot(px, p1, blue, 2)
    for poly in [r["outline"]] + r["parts"]:
        P = [S(p) for p in poly["px"]]
        for i in range(len(P)):
            _line(px, P[i], P[(i + 1) % len(P)], red, 2)
    for hi, hole in enumerate(r["holes"]):
        P = [S(p) for p in hole["px"]]
        for i in range(len(P)):
            _line(px, P[i], P[(i + 1) % len(P)], orange, 2)
        c = np.mean(P, axis=0)
        labels.append((c[0], c[1], f"h{hi + 1}", "#b35a00"))
    P = np.array([S(p) for p in r["outline"]["px"]])
    c = P.mean(axis=0)
    for i, p in enumerate(P):
        _dot(px, p, red, 3)
        d = p - c
        d = d / max(float(np.hypot(*d)), 1e-9)
        labels.append((p[0] + d[0] * 13, p[1] + d[1] * 13, str(i), "#c01008"))
    # origin and axes, with metre ticks
    o = S(r["origin_px"])
    kpx = 1.0 / (r["k"] / show)                                        # shown px per metre
    step = _nice(0.2 * pw / kpx)
    sgn = -1.0 if r["flip"] else 1.0
    xa = (b[2] - o[0]) if not r["flip"] else (o[0] - b[0])
    L = max(xa, 0.25 * (b[2] - b[0])) + 0.05 * (b[2] - b[0])
    _line(px, o, (o[0] + sgn * L, o[1]), yellow, 2)
    _line(px, o, (o[0], o[1] - max(o[1] - b[1], 0.25 * (b[3] - b[1])) - 0.05 * (b[3] - b[1])), yellow, 2)
    _dot(px, o, yellow, 5)
    n = int(L / max(step * kpx, 1e-9))
    for i in range(1, min(n, 40) + 1):
        x = o[0] + sgn * i * step * kpx
        _line(px, (x, o[1] - 5), (x, o[1] + 5), yellow, 2)
    unit = f"{step:g} m"
    sc = ("no scale given: units are fractions of the length" if r["scale"] == "none"
          else f"{r['scale']}: {r['k']:.5g} m per picture px")
    lines = [(f"trace {name}: {len(r['outline']['px'])} points (red, numbered from 0, counter-clockwise from the lowest)"
              + (f", {len(r['holes'])} holes (orange)" if r["holes"] else "")
              + (f", {len(r['profile'])} stations (blue)" if r["profile"] else ""), 20, "#f1f1ef", "Barlow-SemiBold"),
             (f"green: the subject's box, {r['box'][2] - r['box'][0]:.0f} x {r['box'][3] - r['box'][1]:.0f} px, aspect "
              f"{r['aspect']:.3f}; tinted blue: what counted as the subject", 16, "#c9ccd1", "Barlow-Medium"),
             (sc, 16, "#c9ccd1", "Barlow-Medium"),
             (f"yellow: origin ({r['origin']}), x axis " + ("to the LEFT (--flip)" if r["flip"] else "to the right")
              + f" and y up, ticks every {unit}", 16, "#c9ccd1", "Barlow-Medium")]
    lines += [(n, 15, "#ffcf6a", "Barlow-Medium") for n in r["notes"]]
    CW = max(pw, 1000)
    fitted = []
    for txt, sz, col, face in lines:
        for part in Canvas.wrap(txt, sz, CW - 20, face):
            fitted.append((part, sz, col, face))
    head = 12 + sum(sz + 8 for _, sz, _, _ in fitted) + 8
    cv = Canvas(CW, ph + head, "#1b1d21")
    cv.blit(px.astype(np.float32), 0, head)
    yy = 10
    for txt, sz, col, face in fitted:
        cv.text(10, yy, txt, sz, col, face=face)
        yy += sz + 8
    for x, y, s, col in labels:
        cv.text(x, y + head - 7, s, 12, col, align="center", plate="#ffffff")
    cv.save(out, tmp)


# ------------------------------------------------------------------------------------------------ inside Blender
def run(a):
    from .view import load_picture
    pic = load_picture(a["picture"])
    if a.get("rotate"):                                            # --rotate DEG: counter-clockwise, before --box
        pic = np.ascontiguousarray(np.rot90(pic, int(a["rotate"]) // 90))
    o = dict(a)
    if a.get("scale_kind"):
        o["scale"] = (a["scale_kind"], a["scale_m"]) if a["scale_kind"] != "pixels" else ("pixels", a["scale_px"], a["scale_m"])
    else:
        o["scale"] = None
    r = trace_picture(pic, o)
    draw(pic, r, a["out"], a["tmp"], os.path.basename(a["picture"]))
    r.pop("_mask")
    print("UMBRA_TRACE " + json.dumps(r))
    print(f"UMBRA_OUT {a['out']}")


def _main():
    import traceback
    try:
        run(json.loads(sys.argv[sys.argv.index("--") + 1]))
    except ValueError as ex:
        print("UMBRA_ERROR_BEGIN")
        print("umbra: trace: " + str(ex))
        print("UMBRA_ERROR_END")
        sys.stdout.flush()
        os._exit(2)
    except BaseException:
        print("UMBRA_ERROR_BEGIN")
        traceback.print_exc(file=sys.stdout)
        print("UMBRA_ERROR_END")
        sys.stdout.flush()
        os._exit(3)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    from umbra import trace as _t                  # (the package's module, so relative imports work)
    _t._main()
