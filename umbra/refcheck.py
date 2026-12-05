"""Is the model like the real thing? Two checks used by `python -m umbra view` (and the first one by `lint`):

- dimensions: `--expect length=70.66 span=64.4 height=19.4` on the command line, or `node.expect(...)` in the prop's
  code - measured extents against the real ones, Â±2 % (at least 2 cm);
- a reference picture: `--against ref.png --side side` - the picture's subject is cut out (background = median of the
  border pixels, or the alpha channel), the model's orthographic silhouette of that side is fitted onto it (scaled on
  the long side of the subject's box, standing on its bottom edge) and the two are compared: aspect ratio, overlap
  (IoU) and where they differ most.

Plain numpy, no Blender: everything here takes and returns arrays (images top row first)."""
import math
import numpy as np

TOL = 0.02                     # relative tolerance of a dimension
TOL_ABS = 0.02                 # ... but never tighter than 2 cm

# names -> axis of the thing's own frame (x = across, y = front-back, z = up)
AXIS_NAMES = {"length": "y", "long": "y", "depth": "y", "deep": "y", "len": "y",
              "span": "x", "width": "x", "wide": "x", "beam": "x", "breadth": "x", "wingspan": "x", "track": "x",
              "height": "z", "high": "z", "tall": "z", "h": "z",
              "diameter": "x"}
_AX = {"x": 0, "y": 1, "z": 2}


# ------------------------------------------------------------------------------------------------ dimensions
def parse_expect(items):
    """['length=70.66', 'gear=7.6@y', 'wheelbase=2.7@axle_f-axle_r', 'rotor=13@rotor:x'] -> [(name, value, where)].
    where: 'x' | 'y' | 'z' (extent of the whole thing), 'PART' or 'PART:axis' (extent of a part: its largest one,
    or along that axis), 'A-B' (distance between two anchors)."""
    out = []
    for it in items:
        if "=" not in it:
            raise ValueError(f"--expect {it!r}: write NAME=METRES (length=70.66), or NAME=METRES@AXIS for any other name")
        k, _, v = it.partition("=")
        k = k.strip().lower()
        v, _, where = v.partition("@")
        try:
            val = float(v)
        except ValueError:
            raise ValueError(f"--expect {it!r}: {v!r} is not a number of metres (the prop's own KEY=VALUE arguments go "
                             f"before --expect)") from None
        out.append(_spec(k, val, where.strip() or None))
    return out


def _spec(name, value, where):
    if where is None:
        where = AXIS_NAMES.get(name)
        if where is None:
            raise ValueError(f"expect: no axis for {name!r}. Known names: " + " ".join(sorted(AXIS_NAMES))
                             + f" - for any other name give where to measure it: {name}={value:g}@y (whole thing along y), "
                             f"@PART or @PART:z (a part), @anchor_a-anchor_b (distance between two anchors). (Put the "
                             f"prop's own KEY=VALUE arguments before --expect.)")
    if value <= 0:
        raise ValueError(f"expect: {name}={value:g} - a size must be positive")
    return (name, float(value), where)


def specs_from_kw(dims):
    """node.expect(length=70.66, wheelbase=(2.7, "axle_f-axle_r")) -> [(name, value, where)]."""
    out = []
    for k, v in dims.items():
        if isinstance(v, (tuple, list)):
            if len(v) != 2:
                raise ValueError(f"expect({k}={v!r}): give a number, or (metres, where) like (2.7, 'y')")
            out.append(_spec(k.lower(), float(v[0]), str(v[1])))
        else:
            out.append(_spec(k.lower(), float(v), None))
    return out


def measure(spec, size_of, anchors, parts):
    """One expectation -> (measured metres, what was measured) or (None, why not).
    size_of(node_or_None) -> (x, y, z) extent in the thing's own frame; anchors: name -> local point; parts: names."""
    name, value, where = spec
    w = where
    if w in _AX:
        return float(size_of(None)[_AX[w]]), f"{w} extent"
    if "-" in w and all(p in anchors for p in w.split("-", 1)):
        a, b = w.split("-", 1)
        return float(np.linalg.norm(np.asarray(anchors[a], float) - np.asarray(anchors[b], float))), f"anchors {a}-{b}"
    part, _, ax = w.partition(":")
    if part in parts:
        sz = size_of(part)
        if ax:
            if ax not in _AX:
                return None, f"axis {ax!r} is not x, y or z"
            return float(sz[_AX[ax]]), f"part {part!r} {ax} extent"
        k = int(np.argmax(sz))
        return float(sz[k]), f"part {part!r} {'xyz'[k]} extent (its largest)"
    return None, (f"{w!r} is not an axis (x y z), a part ({' '.join(parts) or 'none'}) or two anchors "
                  f"joined by '-' ({' '.join(anchors) or 'none'})")


def verdict(value, got, tol=TOL):
    """-> (ok, error fraction)."""
    err = (got - value) / value
    return abs(got - value) <= max(tol * value, TOL_ABS), err


def rows(specs, size_of, anchors, parts, tol=TOL):
    """-> [dict(name, want, got, what, ok, err)] (got None = could not be measured)."""
    out = []
    for sp in specs:
        got, what = measure(sp, size_of, anchors, parts)
        if got is None:
            out.append(dict(name=sp[0], want=sp[1], got=None, what=what, ok=False, err=None))
            continue
        ok, err = verdict(sp[1], got, tol)
        out.append(dict(name=sp[0], want=sp[1], got=got, what=what, ok=ok, err=err))
    return out


def row_text(r):
    if r["got"] is None:
        return f"{r['name']} {r['want']:g} m: cannot measure - {r['what']}"
    return (f"{r['name']} {r['want']:.3f} m expected, {r['got']:.3f} m measured ({r['what']}) "
            f"{r['err'] * 100:+.1f} %" + ("" if r["ok"] else "  MISMATCH"))


# ------------------------------------------------------------------------------------------------ pictures
THRESH = 0.0726                # how far from the background colour a pixel must be to count: the mean over R, G, B of
                               # |pixel - background|, 0 (the same) .. 1 (black on white). 0.0726 = about 18 of 255 levels


def raw_mask(rgba, thresh=THRESH):
    """A picture (H x W x 4 floats 0-1, top row first) -> (mask, how), holes NOT filled. Transparent PNGs: alpha.
    Otherwise the background is the median colour of the border pixels and the subject is everything clearly away
    from it (dark on light drawings and photos, light on dark renders alike)."""
    a = rgba[..., 3]
    if float(a.min()) < 0.5 and float((a < 0.5).mean()) > 0.02:
        return a >= 0.5, "alpha channel"
    rgb = rgba[..., :3]
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(border, axis=0)
    lim = min(max(float(thresh), 0.0), 1.0) * 3              # (d below sums the three channels)
    d = np.abs(rgb - bg).sum(axis=2)
    how = "background %s (median of the border)" % ("#%02x%02x%02x" % tuple(int(round(c * 255)) for c in bg))
    H, W = d.shape
    if float((np.abs(border - bg).sum(axis=1) > lim).mean()) > 0.1 and min(H, W) > 40:
        # a background that changes across the picture (a studio wall turning into the floor, a sky gradient): also
        # compare each row with ITS left and right edges, and each column with its top and bottom edges - where the
        # two edges agree (both background, not the subject touching one of them)
        k = max(3, min(H, W) // 100)
        for a, ax in ((rgb, 1), (rgb.transpose(1, 0, 2), 0)):
            e0 = np.median(a[:, :k], axis=1)
            e1 = np.median(a[:, -k:], axis=1)
            ok = np.abs(e0 - e1).sum(axis=1) < lim
            if ok.mean() < 0.3:
                continue
            ref = (e0 + e1) / 2
            dd = np.abs(a - ref[:, None, :]).sum(axis=2)
            dd[~ok] = np.inf
            d = np.minimum(d, dd if ax == 1 else dd.T)
        how += ", and each row's / column's own edges (the background changes across the picture)"
    return d > lim, how


def subject_mask(rgba, thresh=THRESH):
    """raw_mask with the holes inside the subject (windows, a line drawing's inside) filled."""
    m, how = raw_mask(rgba, thresh)
    return fill_holes(m), how


def box_of(mask, min_px=3):
    """Bounding box (x0, y0, x1, y1) of a mask: the first and last rows / columns holding at least `min_px` of its
    pixels (stray specks of noise do not stretch it; the tip of a wheel or a mast does count)."""
    if int(mask.sum()) < 20:
        return None
    r = np.nonzero(mask.sum(axis=1) >= min_px)[0]
    c = np.nonzero(mask.sum(axis=0) >= min_px)[0]
    if not len(r) or not len(c):
        return None
    return int(c[0]), int(r[0]), int(c[-1]) + 1, int(r[-1]) + 1


def _runs_reached(free, reach):
    """Row-wise: every run of `free` pixels that contains a `reach` pixel becomes reached."""
    H, W = free.shape
    f = free.ravel()
    start = f.copy()
    start[1:] &= ~f[:-1] | (np.arange(1, H * W) % W == 0)
    ids = np.cumsum(start) * f
    hit = np.zeros(int(ids.max()) + 1, bool)
    hit[ids[reach.ravel() & f]] = True
    hit[0] = False
    return hit[ids].reshape(H, W)


def fill_holes(mask):
    """Fill what the outside cannot reach (scan-line flood fill from the border, rows and columns in turn)."""
    free = ~mask
    reach = np.zeros_like(mask)
    reach[0], reach[-1], reach[:, 0], reach[:, -1] = free[0], free[-1], free[:, 0], free[:, -1]
    for _ in range(64):
        r2 = _runs_reached(free, reach)
        r2 = _runs_reached(free.T.copy(), r2.T.copy()).T
        if np.array_equal(r2, reach):
            break
        reach = r2
    return ~reach


def outline(mask, width=2):
    """Pixels on the edge of a mask, `width` px thick."""
    m = mask
    e = m.copy()
    e[1:] &= m[:-1]; e[:-1] &= m[1:]; e[:, 1:] &= m[:, :-1]; e[:, :-1] &= m[:, 1:]
    edge = m & ~e
    for _ in range(width - 1):
        g = edge.copy()
        g[1:] |= edge[:-1]; g[:-1] |= edge[1:]; g[:, 1:] |= edge[:, :-1]; g[:, :-1] |= edge[:, 1:]
        edge = g
    return edge


def place(src_shape, mbox, pbox, out_shape, anchor="bottom", fit=None, mirror=False):
    """Map from output (picture) pixels to source (model render) pixels: the model's box `mbox` is scaled onto the
    picture's box `pbox` on its long side (fit = 'w' | 'h' to force), centred, standing on its bottom edge (anchor
    'bottom') or centred ('centre'); mirror flips it about the box centre. -> (sx, sy) float arrays, scale."""
    H, W = out_shape
    bw, bh = pbox[2] - pbox[0], pbox[3] - pbox[1]
    mw, mh = mbox[2] - mbox[0], mbox[3] - mbox[1]
    fit = fit or ("w" if bw >= bh else "h")
    k = bw / max(mw, 1e-9) if fit == "w" else bh / max(mh, 1e-9)        # picture px per model px
    u = np.arange(W, dtype=np.float64) + 0.5
    v = np.arange(H, dtype=np.float64) + 0.5
    du = (u - (pbox[0] + pbox[2]) / 2) / k
    sx = (mbox[0] + mbox[2]) / 2 + (-du if mirror else du)
    if anchor == "bottom":
        sy = mbox[3] + (v - pbox[3]) / k
    elif anchor == "top":
        sy = mbox[1] + (v - pbox[1]) / k
    else:
        sy = (mbox[1] + mbox[3]) / 2 + (v - (pbox[1] + pbox[3]) / 2) / k
    return np.broadcast_to(sx[None, :], (H, W)), np.broadcast_to(sy[:, None], (H, W)), k, fit


def sample_mask(mask, sx, sy):
    h, w = mask.shape
    xi, yi = np.floor(sx).astype(np.int64), np.floor(sy).astype(np.int64)
    ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    out = np.zeros(sx.shape, bool)
    out[ok] = mask[yi[ok], xi[ok]]
    return out


def sample_rgb(img, sx, sy, bg):
    """Bilinear sample of an H x W x 3 float image at float pixel coordinates (outside -> bg)."""
    h, w = img.shape[:2]
    x, y = sx - 0.5, sy - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    out = np.zeros(sx.shape + (3,), np.float32)
    acc = np.zeros(sx.shape + (1,), np.float32)
    for dx, dy, wt in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        xi, yi = x0 + dx, y0 + dy
        ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
        v = np.zeros(sx.shape + (3,), np.float32)
        v[ok] = img[yi[ok], xi[ok]]
        out += v * wt
        acc += ok[..., None] * wt
    bgv = np.asarray(bg, np.float32)
    return out + bgv * (1 - acc)


def _iou(a, b):
    u = int((a | b).sum())
    return int((a & b).sum()) / max(u, 1)


def compare(pic_mask, pbox, model_mask, mbox, side, facing=None):
    """Fit the model's silhouette onto the picture's subject (both ways round) and measure. facing: 'left' | 'right'
    = where the front of the thing points in the picture (side / top views), None = decide from the overlap.
    -> dict with the chosen placement (sx, sy, mirror, k, fit), masks and numbers."""
    shape = pic_mask.shape
    # standing on the box's bottom edge; or hanging from its top edge, when that fits clearly better (the picture lacks
    # something under the thing - wheels drawn apart and dropped, a cut-off ground shadow - or has something extra)
    anchors = ("centre",) if side == "top" else ("bottom", "top")
    cands = []
    for mirror in (False, True):
        best = None
        for anchor in anchors:
            sx, sy, k, fit = place(model_mask.shape, mbox, pbox, shape, anchor=anchor, mirror=mirror)
            mm = sample_mask(model_mask, sx, sy)
            c = dict(mirror=mirror, sx=sx, sy=sy, k=k, fit=fit, mask=mm, iou=_iou(mm, pic_mask), anchor=anchor)
            if best is None or c["iou"] > best["iou"] + 0.02:
                best = c
        cands.append(best)
    if facing is not None and side in ("side", "top"):
        pick = cands[1] if facing == "left" else cands[0]          # the model's front is on the right in those views
        why = f"--facing {facing}"
    else:
        pick = cands[1] if cands[1]["iou"] > cands[0]["iou"] + 0.02 else cands[0]
        why = "the better overlap" if cands[1]["iou"] != cands[0]["iou"] else "no difference"
    other = cands[0] if pick is cands[1] else cands[1]
    bw, bh = pbox[2] - pbox[0], pbox[3] - pbox[1]
    mw, mh = mbox[2] - mbox[0], mbox[3] - mbox[1]
    front_right = (not pick["mirror"]) if side in ("side", "top") else None
    res = dict(pick, other_iou=other["iou"], why=why, pic_ratio=bh / max(bw, 1), model_ratio=mh / max(mw, 1),
               front_right=front_right, where=where(pic_mask, pick["mask"], pbox, side, front_right))
    return res


def _span_name(i, n, side, front_right, axis):
    """Name of the i-th of n bins along the box: 'front' / 'rear' along the length in side and top views, 'top' /
    'bottom' up the box, picture-left / -right across front and back views."""
    third = min(2, i * 3 // n)
    if axis == "v":                                    # (a top view: up the picture is across the thing)
        return (("upper side", "centre line", "lower side") if side == "top" else ("top", "middle", "bottom"))[third]
    if side in ("side", "top") and front_right is not None:
        names = ("rear", "middle", "front") if front_right else ("front", "middle", "rear")
    else:
        names = ("picture-left", "centre", "picture-right")
    return names[third]


def where(pic, mod, pbox, side, front_right):
    """The actionable part: where the silhouettes differ most. -> list of (weight, sentence), biggest first."""
    x0, y0, x1, y1 = pbox
    bw, bh = max(x1 - x0, 1), max(y1 - y0, 1)
    area = float(bw * bh)
    out = []
    # 1. overall extents of the two silhouettes against the box
    pb, mb = box_of(pic), box_of(mod, 1)
    if pb and mb:
        for k, (lbl, size) in enumerate((("left", bw), ("top", bh), ("right", bw), ("bottom", bh))):
            d = (mb[k] - pb[k]) * (1 if k >= 2 else -1)               # > 0: the model reaches further out
            if abs(d) / size > 0.015:
                if lbl in ("left", "right") and side in ("side", "top") and front_right is not None:
                    end = "front" if (lbl == "right") == front_right else "rear"
                    txt = f"at the {end} ({lbl} in the picture)"
                else:
                    txt = f"at the {lbl}" + (" (picture)" if side == "top" else "")
                ext = "further out" if d > 0 else "short"
                dim = "length" if size == bw and side in ("side", "top") else "width" if size == bw else "height"
                out.append((abs(d) / size, f"{txt}: the model's outline is {abs(d) / size * 100:.0f} % of the {dim} {ext} "
                                           f"of the picture's"))
    # 2. the top and bottom edge, column by column (10 bands along the box)
    n = 10
    cols = np.linspace(x0, x1, n + 1).astype(int)

    def edge(m, top):
        has = m.any(axis=0)
        idx = np.where(has, (m.argmax(axis=0) if top else m.shape[0] - 1 - m[::-1].argmax(axis=0)), -1)
        return idx, has
    for top in (True, False):
        ep, hp = edge(pic, top)
        em, hm = edge(mod, top)
        worst = None
        for i in range(n):
            a, b = cols[i], max(cols[i + 1], cols[i] + 1)
            sel = hp[a:b] & hm[a:b]
            if sel.sum() < max(2, (b - a) // 3):
                continue
            d = float(np.median(em[a:b][sel] - ep[a:b][sel])) / bh          # + = model edge lower in the picture
            if worst is None or abs(d) > abs(worst[1]):
                worst = (i, d)
        if worst and abs(worst[1]) > 0.03:
            i, d = worst
            pos = _span_name(i, n, side, front_right, "u")
            lo_, hi_ = i * 100 // n, (i + 1) * 100 // n
            span = f"{pos} ({lo_}-{hi_} % of the box from the picture's left)"
            which = "top" if top else "bottom"
            if side == "top":
                which = "upper (picture) edge" if top else "lower (picture) edge"
            if top:
                word = "lower" if d > 0 else "higher"
            else:
                word = "higher" if d < 0 else "lower"
            miss = (top and d > 0) or (not top and d < 0)
            out.append((abs(d), f"{span}: the model's {which} is {abs(d) * 100:.0f} % of the height {word} than the "
                                f"picture's - model {'is missing' if miss else 'has extra'} mass there"))
    # 3. mass in a 3 x 3 grid over the box
    xs, ys = np.linspace(x0, x1, 4).astype(int), np.linspace(y0, y1, 4).astype(int)
    for r in range(3):
        for c in range(3):
            P = pic[ys[r]:ys[r + 1], xs[c]:xs[c + 1]]
            M = mod[ys[r]:ys[r + 1], xs[c]:xs[c + 1]]
            miss = float((P & ~M).sum()) / area
            extra = float((M & ~P).sum()) / area
            nm = f"{_span_name(r, 3, side, front_right, 'v')}-{_span_name(c, 3, side, front_right, 'u')}"
            if miss > 0.012:
                out.append((miss, f"model is missing mass at {nm}: {miss * 100:.1f} % of the box is picture only"))
            if extra > 0.012:
                out.append((extra, f"model has extra mass at {nm}: {extra * 100:.1f} % of the box is model only"))
    out.sort(key=lambda w: -w[0])
    return out
