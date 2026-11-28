"""Argument checks at the API boundary. They run once, when a scene calls umbra - never per sample or per frame -
and turn a wrong argument into a message that says what was wrong and what the options are.

    choice("bus", CAR_KINDS, "car", "kind")   -> ValueError: car(kind='bus'): unknown kind. Options: sedan, van, ...
    point((1, 2, 3, 4), "box")                -> ValueError: box(at=(1, 2, 3, 4)): a point is (x, y) or (x, y, z) ...

Plain Python (no numpy, no Blender): the command line imports it too."""
import difflib
from numbers import Real


class UnknownName(ValueError, KeyError):
    """A name that is not one of the options. A ValueError, and a KeyError too for code that looked names up in a
    dict and caught that; printed as the plain message (a bare KeyError would print it in quotes)."""

    def __str__(self):
        return str(self.args[0]) if self.args else ""


def close(word, options, n=3):
    """The options that look most like `word` (typos), best first."""
    opts = [str(o) for o in options]
    return difflib.get_close_matches(str(word), opts, n=n, cutoff=0.55)


def _hint(word, options):
    near = close(word, options)
    return f" (did you mean {' or '.join(repr(x) for x in near)}?)" if near else ""


def options_text(options):
    return ", ".join(str(o) if o != "" else "''" for o in options)


def choice(value, options, call, arg="kind", what=None, lower=False):
    """`value` must be one of `options` (any iterable of names; a dict's keys). Returns it unchanged.
    lower=True compares case-insensitively (for arguments that already accepted any case)."""
    opts = list(options)
    try:
        ok = (value.lower() if lower and isinstance(value, str) else value) in opts
    except TypeError:                                    # unhashable: cannot be a name
        ok = False
    if ok:
        return value
    raise UnknownName(f"{call}({arg}={value!r}): unknown {what or arg}. Options: {options_text(opts)}{_hint(value, opts)}")


def anchor(node_name, name, names, extra=""):
    """A named anchor that a node does not have."""
    names = list(names)
    if not names:
        raise UnknownName(f"{node_name}.anchor({name!r}): this node has no named anchors. Pass a point in its own space "
                      f"instead: .anchor((x, y, z)) (x right, y forward, z up from its origin){extra}")
    raise UnknownName(f"{node_name}.anchor({name!r}): unknown anchor. Anchors: {options_text(names)}{_hint(name, names)}"
                  f" - or a point in its own space: .anchor((x, y, z)){extra}")


def _is_node(x):
    return hasattr(x, "world") and hasattr(x, "pos") and hasattr(x, "scene")


def _show(x):
    if _is_node(x):
        return f"<{type(x).__name__} {getattr(x, 'name', '?')!r}>"
    if callable(x):
        return "<anchor>" if getattr(x, "__name__", "") == "<lambda>" else f"<{getattr(x, '__name__', 'function')}>"
    try:
        if hasattr(x, "tolist"):
            x = tuple(x.tolist())
    except Exception:
        pass
    s = repr(x)
    return s if len(s) < 60 else s[:57] + "..."


def not_a_point(x, call=None, arg="at"):
    """The message for a Node or an anchor passed where a fixed point is needed."""
    call = call or api_name()
    if _is_node(x):
        return TypeError(f"{call}({arg}={_show(x)}): a Node is not a point. Pass coordinates (x, y) or (x, y, z) in metres; "
                         f"for where that node is: node.world(t) (its position at time t, worked out now - declare its own "
                         f"motion first){'; to attach to it: parent=node' if arg == 'at' else ''}")
    return TypeError(f"{call}({arg}={_show(x)}): an anchor is a moving point (a function of time) and this needs a fixed "
                     f"one. Pass coordinates (x, y) or (x, y, z), or the anchor's position at one moment: anchor(t)")


def point(value, call=None, arg="at", dims=(2, 3), unit="metres"):
    """`value` must be a point: 2 or 3 numbers (any sequence or numpy array). Returns it unchanged."""
    if _is_node(value) or (callable(value) and not hasattr(value, "__len__")):
        raise not_a_point(value, call or api_name(), arg)
    try:
        n = len(value)
        ok = n in dims and all(isinstance(c, Real) and not isinstance(c, bool) for c in value)
    except TypeError:
        n, ok = None, False
    if ok:
        return value
    call = call or api_name()
    want = " or ".join("(" + ", ".join("xyz"[:d]) + ")" for d in dims)
    if n is not None and all(isinstance(c, Real) for c in value):
        got = f"{n} number{'s' if n != 1 else ''}"
        raise ValueError(f"{call}({arg}={_show(value)}): a point is {want} in {unit}, this has {got}")
    raise TypeError(f"{call}({arg}={_show(value)}): a point is {want} in {unit}")


def points(value, call=None, arg="points", least=2):
    """A list of at least `least` points. Returns it unchanged."""
    if _is_node(value) or callable(value):
        raise not_a_point(value, call or api_name(), arg)
    try:
        pts = list(value)
    except TypeError:
        raise TypeError(f"{call}({arg}={_show(value)}): pass a list of points [(x, y, z), ...]") from None
    if len(pts) < least:
        call = call or api_name()
        raise ValueError(f"{call}({arg}=...): needs at least {least} points, got {len(pts)}"
                         + (" (to go to one point use move(to, t, dur))" if call == "follow" else ""))
    for p in pts:
        point(p, call, arg)
    return value


def rotation(value, call=None, arg="rot"):
    """A rotation: one number (yaw) or (pitch_x, roll_y, yaw_z) degrees. Returns it unchanged."""
    if isinstance(value, Real) and not isinstance(value, bool):
        return value
    try:
        ok = len(value) == 3 and all(isinstance(c, Real) for c in value)
    except TypeError:
        ok = False
    if ok:
        return value
    raise ValueError(f"{call or api_name()}({arg}={_show(value)}): a rotation is one number (yaw, degrees) or "
                     f"(pitch_x, roll_y, yaw_z) degrees")


def number(value, call=None, arg="value", none_ok=False):
    """A plain number (not a string)."""
    if (value is None and none_ok) or (isinstance(value, Real) and not isinstance(value, bool)):
        return value
    raise TypeError(f"{call or api_name()}({arg}={_show(value)}): pass a number")


def api_name(default="umbra"):
    """Name of the umbra function the scene file called (the outermost umbra frame under the scene's own code):
    s.box -> add -> Node.at -> here gives 'box'. Only worked out when there is something to report."""
    import os, sys
    pkg = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
    f, name = sys._getframe(1), None
    for _ in range(30):
        if f is None:
            break
        if f.f_code.co_filename.replace("\\", "/").startswith(pkg):
            if f.f_code.co_name not in ("<lambda>", "<listcomp>", "<genexpr>"):
                name = f.f_code.co_name
        elif name is not None:
            return name
        f = f.f_back
    return name or default


def caller_line():
    """Line of the scene file that (indirectly) made the current call; 0 if not found."""
    from .node import _caller_line
    return _caller_line()


def timing(node_or_scene, t, dur, call=None, prefix="", depth=2):
    """Preflight notes for a time span that cannot be what was meant: it starts after the film ends, or has a
    negative length (it is applied as an instant jump). Never an error: computed times can land there."""
    try:
        t = float(t)
        dur = None if dur is None else float(dur)
    except (TypeError, ValueError):
        return
    sc = getattr(node_or_scene, "scene", node_or_scene)
    total = float(getattr(sc, "duration", 0.0) or 0.0)
    late = total > 0 and t > total + 1e-6
    neg = dur is not None and dur < 0
    if not (late or neg):
        return
    import os, sys
    try:                                                   # only for what the scene file itself asked (not the times
        f = sys._getframe(depth)                           # umbra works out inside a call: a sit's second half...)
        if f.f_code.co_filename.replace("\\", "/").startswith(os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")):
            return
    except ValueError:
        pass
    warn = getattr(sc, "warn", None)
    if warn is None:
        return
    ln = caller_line()
    where = f"line {ln}: " if ln else ""
    call = prefix + (call or api_name())
    if late:
        warn(f"{where}{call}(t={t:g}) starts after the film ends ({total:g} s) - it is never seen. Times are absolute "
             f"seconds from the start of the film.")
    if neg:
        warn(f"{where}{call}(t={t:g}, dur={dur:g}): a negative duration - it happens as an instant jump at t={t:g}.")
