"""`python -m umbra api [word]`: what a scene can call and every name it can pass, read straight from the source with
`ast` (plain Python: no Blender, no numpy), so it cannot drift from the code.

    python -m umbra api            # everything (this is docs/API.md)
    python -m umbra api red        # exact names first, then names that contain the word, then "mentioned in"
"""
import ast
import difflib
import glob
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))

API_SOURCES = [("Scene - objects, people, lights, strokes", "scene.py", "Scene"), ("Scene - kit  (**kw = add()'s options: color mat parent name solid glow alpha shadow ink)", "kit.py", "KitMixin"),
               ("Scene - fx & graphics", "fx.py", "FxMixin"), ("Scene - words & overlay", "overlay.py", "OverlayMixin"),
               ("Node (everything you add)", "node.py", "Node"), ("LightNode", "node.py", "LightNode"),
               ("Person", "people.py", "Person"), ("Camera (s.cam)", "camera.py", "Camera"), ("Mesh builder", "geom.py", "Mesh"),
               ("Surface (sk = m.skin() after a body / lathe / hull / wing: points ON it, crisp decals)", "geom.py", "Surface",
                ("surface", "skin", "decal", "decals")),
               ("Model (what s.model returns: a Node, plus these)", "models.py", "Model")]
_SKIP = ("bake", "setup", "state", "local", "matrix")


# ---------------------------------------------------------------------------------------------------- source reading
_TREES = {}


def _src(fname):
    if fname not in _TREES:
        path = os.path.join(HERE, fname)
        text = open(path, encoding="utf-8").read()
        _TREES[fname] = (ast.parse(text), text.splitlines())
    return _TREES[fname]


class _Code(str):
    """A piece of source that is not a plain literal (shown as written)."""


def _lit(node, env):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        return tuple(_lit(e, env) for e in node.elts)
    if isinstance(node, ast.Dict):
        return {_lit(k, env): _lit(v, env) for k, v in zip(node.keys, node.values) if k is not None}
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict" and not node.args:
        return {k.arg: _lit(k.value, env) for k in node.keywords if k.arg}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _lit(node.operand, env)
        if isinstance(v, (int, float)):
            return -v
    return _Code(ast.unparse(node))


def _consts(fname):
    """Module-level NAME = literal assignments of a source file (and tuple unpacking of literals)."""
    tree, _ = _src(fname)
    env = {}
    for st in tree.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1:
            tg = st.targets[0]
            if isinstance(tg, ast.Name):
                env[tg.id] = _lit(st.value, env)
            elif isinstance(tg, ast.Tuple) and isinstance(st.value, ast.Tuple) and len(tg.elts) == len(st.value.elts):
                for a, b in zip(tg.elts, st.value.elts):
                    if isinstance(a, ast.Name):
                        env[a.id] = _lit(b, env)
    return env


def _class(fname, name):
    tree, _ = _src(fname)
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)


def _method(fname, cls, name):
    return next((f for f in _class(fname, cls).body if isinstance(f, ast.FunctionDef) and f.name == name), None)


def _comment(lines, lineno):
    """The trailing # comment of a source line (1-based), or ''."""
    ln = lines[lineno - 1]
    q, out = None, ""
    for i, ch in enumerate(ln):                       # a # inside a string is not a comment
        if q:
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
        elif ch == "#":
            out = ln[i + 1:].strip()
            break
    return out


def _sig(fn, drop=("self",)):
    a = fn.args
    pos = a.posonlyargs + a.args
    defs = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    parts = []
    for arg, d in zip(pos, defs):
        if arg.arg in drop:
            continue
        parts.append(arg.arg if d is None else f"{arg.arg}={ast.unparse(d)}")
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        parts.append("*")
    for arg, d in zip(a.kwonlyargs, a.kw_defaults):
        parts.append(arg.arg if d is None else f"{arg.arg}={ast.unparse(d)}")
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    return ", ".join(parts)


def _doc(fn, first=False):
    d = " ".join((ast.get_docstring(fn) or "").split())
    if first and d:
        m = re.match(r"(.+?[.!?])(\s|$)", d)
        d = m.group(1) if m else d
    return d


def _compares(fn, var):
    """String constants a variable is compared with inside a function: kind == "x", kind in ("a", "b")."""
    out = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == var:
            for op, c in zip(n.ops, n.comparators):
                if isinstance(op, (ast.Eq, ast.In, ast.NotEq, ast.NotIn)):
                    vals = c.elts if isinstance(c, (ast.Tuple, ast.List, ast.Set)) else [c]
                    for v in vals:
                        if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value not in out:
                            out.append(v.value)
    return out


# ---------------------------------------------------------------------------------------------------- the catalogue
class Entry:
    def __init__(self, names, line, text=None):
        self.names = [n for n in names if n]
        self.line = line
        self.text = text if text is not None else line


class Section:
    def __init__(self, title, keywords=(), entries=(), body=None, legacy=False):
        self.title, self.keywords, self.entries, self.legacy = title, tuple(keywords), list(entries), legacy
        self.body = body                               # the full text of the section (default: every entry line)

    def full(self):
        return f"## {self.title}\n\n" + (self.body if self.body is not None else "\n".join(e.line for e in self.entries))


def _methods():
    out = []
    for title, fname, cls, *kws in API_SOURCES:
        node = _class(fname, cls)
        rows = []
        if kws:                                        # a class with its own section: its docstring first (the how-to)
            doc = (ast.get_docstring(node) or "").strip()
            if doc:
                rows.append(Entry([], "```\n" + doc + "\n```", doc))
        for fn in node.body:
            if not isinstance(fn, ast.FunctionDef) or fn.name.startswith("_") or fn.name in _SKIP:
                continue
            sig = ast.unparse(fn.args)
            sig = sig[4:].lstrip(", ") if sig.startswith("self") else sig
            doc = (ast.get_docstring(fn) or "").strip()
            line = f"- `{fn.name}({sig})`" + (f"  \n  {' '.join(doc.split())}" if doc else "")
            rows.append(Entry([fn.name], line))
        out.append(Section(title, kws[0] if kws else (), rows, legacy=True))
    return out


def _legacy_poses():
    src = open(os.path.join(HERE, "people.py"), encoding="utf-8").read()
    names = re.findall(r'^    "([a-z_]+)": \{', src, flags=re.M)
    return Section("Poses", (), [Entry(names, "", "")], body=" ".join(f"`{n}`" for n in names), legacy=True)


def _colours():
    env = _consts("colors.py")
    pal = env["PALETTE"]
    const = {v: k for k, v in env.items() if k.isupper() and isinstance(v, str) and v in pal}
    rows = [Entry([n, const.get(n)], f"- `{n}` {h}" + (f"  ({const[n]})" if n in const else "")) for n, h in pal.items()]
    return Section("Colours (color=, any '#rrggbb' or (r, g, b) 0-1 works too)", ("colour", "colours", "color", "colors", "palette"), rows)


def _eases():
    tree, lines = _src("track.py")
    st = next(s for s in tree.body if isinstance(s, ast.Assign) and getattr(s.targets[0], "id", "") == "EASES")
    rows = []
    for k in st.value.keys:
        c = _comment(lines, k.lineno)
        rows.append(Entry([k.value], f"- `{k.value}`" + (f"  {c}" if c else "")))
    return Section("Eases (ease=, or any function u -> u)", ("ease", "eases", "easing"), rows)


def _looks():
    tree, lines = _src("look.py")
    cenv = _consts("colors.py")

    def show(node):                                    # a colour constant (bg=BG) shown with its value
        v = ast.unparse(node)
        return f"{v} ({cenv[v]!r})" if isinstance(node, ast.Name) and isinstance(cenv.get(v), str) else v
    init = _method("look.py", "Look", "__init__")
    fields = []
    for st in init.body:
        if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Attribute) and getattr(st.targets[0].value, "id", "") == "self":
            nm = st.targets[0].attr
            if nm != "name":
                fields.append((nm, show(st.value), _comment(lines, st.lineno)))
    looks = []
    for st in tree.body:
        if isinstance(st, ast.Assign) and isinstance(st.value, ast.Call) and getattr(st.value.func, "id", "") == "Look":
            kw = [(k.arg, show(k.value)) for k in st.value.keywords if k.arg != "name"]
            name = next((k.value.value for k in st.value.keywords if k.arg == "name"), st.targets[0].id.lower())
            looks.append((name, st.targets[0].id, kw))
    rows = []
    for name, const, kw in looks:
        what = ", ".join(f"{k}={v}" for k, v in kw) if kw else "the Look() defaults: " + ", ".join(
            f"{n}={v}" for n, v, _ in fields if n in ("bg", "ground", "fade", "key", "ambient_power", "dof", "person", "glow"))
        rows.append(Entry([name, const], f"- `{name}` ({const})  {what}"))
    look_sec = Section("Looks (look = \"noir\", or NOIR.but(field=value, ...))", ("look", "looks"), rows)
    frows = [Entry([n], f"- `{n}` = {v}" + (f"  {c}" if c else "")) for n, v, c in fields]
    field_sec = Section("Look fields (LOOK.but(...); ambient=<number> sets ambient_power)", ("look", "looks", "but", "field", "fields"), frows)
    return [look_sec, field_sec]


def _materials():
    mats = _consts("materials.py").get("MATERIALS", {})
    return Section("Materials (mat=)", ("mat", "mats", "material", "materials"),
                   [Entry([k], f"- `{k}`  {v}") for k, v in mats.items()])


def _people():
    env = _consts("people.py")
    poses = list(_lit(next(s for s in _src("people.py")[0].body if isinstance(s, ast.Assign)
                           and getattr(s.targets[0], "id", "") == "POSES").value, {}).keys())
    groups = env.get("POSE_GROUPS", {})
    seen, lines, rows = set(), [], []
    for g, names in groups.items():
        names = [n for n in names if n in poses]
        seen.update(names)
        lines.append(f"- {g}: " + " ".join(f"`{n}`" for n in names))
        rows += [Entry([n], f"- pose `{n}`  ({g})") for n in names]
    rest = [n for n in poses if n not in seen]
    if rest:
        lines.append("- more: " + " ".join(f"`{n}`" for n in rest))
        rows += [Entry([n], f"- pose `{n}`") for n in rest]
    lines.append("- joints for p.pose(t=..., joint=...): hips spine head (fwd, side, twist) | arm_l arm_r leg_l leg_r (fwd, out, twist) "
                 "| elbow_l elbow_r knee_l knee_r foot_l foot_r (degrees) | lift (m) | grip_l grip_r (0 open - 1 fist) | "
                 "hand_l hand_r (x, y, z[, surface]) IK target in chest space")
    pose_sec = Section("Poses by kind (p.pose(name, t), s.person(pose=...))", ("pose", "poses"), rows, body="\n".join(lines))

    per = _class("people.py", "Person")
    acts = []
    for fn in per.body:
        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("_act_"):
            name = fn.name[5:]
            sig = _sig(fn, drop=("self", "t", "dur"))
            acts.append(Entry([name], f"- act `{name}`" + (f"({sig})" if sig else "") + (f"  {_doc(fn, True)}" if _doc(fn) else "")))
    act_sec = Section("Actions (p.act(name, t, dur=None, **options); .t_end = when it ends)", ("act", "acts", "action", "actions"),
                      sorted(acts, key=lambda e: e.names[0]))

    gaits = env.get("GAITS", {})
    g_rows = [Entry([k], f"- `{k}`  {v.get('v')} m/s" + (" (runs: both feet leave the ground)" if v.get("flight") else ""))
              for k, v in gaits.items() if isinstance(v, dict)]
    gait_sec = Section("Walk styles (p.walk(to, t, style=...), p.run, p.pace)", ("walk", "style", "styles", "gait", "gaits", "run", "pace"), g_rows)

    gest = _compares(_method("people.py", "Person", "gesture"), "kind")
    gest_sec = Section("Gestures (p.gesture(kind, t, dur) - layered on any pose)", ("gesture", "gestures"),
                       [Entry([k], f"- gesture `{k}`") for k in gest])

    benv = _consts("body.py")
    builds = list(benv.get("BUILD_BODY", {}))
    hair = list(benv.get("HAIR", {})) + ["bald"]
    rows = [Entry([b], f"- build `{b}`") for b in builds] + [Entry([h], f"- hair `{h}`") for h in hair]
    rows += [Entry([h], f"- hat `{h}`") for h in env.get("HATS", ())] + [Entry([o], f"- outfit `{o}`") for o in env.get("OUTFITS", ())]
    body = "\n".join([f"- build: {' '.join(builds)}  (a child is 1.15 m by default)", f"- hair: {' '.join(hair)}",
                      f"- hat: {' '.join(env.get('HATS', ()))}", f"- outfit: {' '.join(env.get('OUTFITS', ()))}"])
    style_sec = Section("Figures (s.person / s.figure: build=, hair=, hat=, outfit=)", ("build", "builds", "hair", "hat", "hats", "outfit", "outfits"),
                        rows, body=body)

    init = _method("people.py", "Person", "__init__")
    anch = []
    for st in ast.walk(init):
        if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Attribute) and st.targets[0].attr == "_anch":
            anch = [k.value for k in st.value.keys]
    anch += _compares(_method("people.py", "Person", "anchor"), "name")
    parts = env.get("ORDER", ())
    if isinstance(parts, _Code):                       # a list built by a comprehension: our own source, no names in it
        try:
            parts = eval(parts, {"__builtins__": {}})
        except Exception:
            parts = ()
    parts = [p for p in parts if not p.startswith(("fing", "tip"))]
    person_anchor = Entry(["person"] + anch, "- person: p.anchor(" + " | ".join(f"'{a}'" for a in anch) + ")" +
                          ("; body parts p.part[...]: " + " ".join(parts) if parts else "") + "; p.head p.chest p.pelvis p.hand_l p.hand_r p.foot_l p.foot_r")
    return [pose_sec, act_sec, gait_sec, gest_sec, style_sec], person_anchor


def _words():
    env = _consts("overlay.py")
    styles = env.get("STYLES", {})
    rows = [Entry([k], f"- text style `{k}`  {v.get('font')} {v.get('size')} px" + (", capitals" if v.get("upper") else "")
                  + (", dim" if v.get("dim") else "")) for k, v in styles.items() if isinstance(v, dict)]
    text = _method("overlay.py", "OverlayMixin", "text")
    enters = _compares(text, "enter")
    exits = _compares(_method("overlay.py", "OverlayMixin", "_exit"), "exit")
    rows += [Entry([e], f"- enter `{e}`") for e in enters] + [Entry([e], f"- exit `{e}`") for e in exits]
    spots = env.get("SPOTS", ())
    rows += [Entry([p], f"- at `{p}`  (named place)") for p in spots]
    body = "\n".join([f"- style=: " + "  ".join(f"`{k}` ({v.get('size')} px)" for k, v in styles.items() if isinstance(v, dict)),
                      "- enter=: " + " ".join(enters), "- exit=: " + " ".join(exits),
                      "- at= (named places): " + " ".join(spots) + "  - or (x, y) px from the top left of the 1920x1080 canvas"])
    text_sec = Section("Text (s.text / caption / stamp / counter / clock / title)", ("text", "enter", "exit", "font", "fonts", "typography"), rows, body)
    lab = env.get("LABEL_STYLES", ())
    lab_sec = Section("Label styles (s.label(target, text, style=...))", ("label", "labels", "callout"),
                      [Entry([k], f"- label style `{k}`") for k in lab])
    return [text_sec, lab_sec]


def _kit():
    tree, _ = _src("kit.py")
    env = _consts("kit.py")
    senv = _consts("scene.py")
    cls = _class("kit.py", "KitMixin")
    meths = {f.name: f for f in cls.body if isinstance(f, ast.FunctionDef)}
    kinds, handles = [], []
    for name, fn in meths.items():
        if name.startswith("_"):
            continue
        opts = []
        for n in ast.walk(fn):                         # kind=... checked against a module constant
            if isinstance(n, ast.Name) and n.id in env and n.id.endswith(("_KINDS", "_SIDES", "_WALLS")):
                arg = "kind" if n.id.endswith("_KINDS") else "walls"
                vals = list(env[n.id])
                if (arg, vals) not in opts:
                    opts.append((arg, vals))
        if not opts:
            k = _compares(fn, "kind")
            if k:
                opts.append(("kind", k))
        for arg, vals in opts:
            show = " ".join(repr(v) if v == "" else v for v in vals) if arg == "kind" or name != "room" else \
                "any of " + " ".join(vals) + " (north = +Y)"
            kinds.append(Entry([name] + [v for v in vals if isinstance(v, str) and len(v) > 1], f"- {name}({arg}=): {show}"))
        ret = {r.value.id for r in ast.walk(fn) if isinstance(r, ast.Return) and isinstance(r.value, ast.Name)}
        if not ret:
            continue
        anchors, parts, attrs = [], [], []
        for n in ast.walk(fn):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update" and \
                    isinstance(n.func.value, ast.Attribute) and getattr(n.func.value.value, "id", None) in ret:
                (anchors if n.func.value.attr == "anchors" else parts if n.func.value.attr == "parts" else []).extend(k.arg for k in n.keywords)
            if isinstance(n, ast.Assign):
                for tg in n.targets:
                    for t in (tg.elts if isinstance(tg, ast.Tuple) else [tg]):
                        if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Attribute) and getattr(t.value.value, "id", None) in ret \
                                and isinstance(t.slice, ast.Constant):
                            (anchors if t.value.attr == "anchors" else parts if t.value.attr == "parts" else []).append(t.slice.value)
                        elif isinstance(t, ast.Attribute) and getattr(t.value, "id", None) in ret and not t.attr.startswith("_") \
                                and t.attr not in ("solid", "auto_blend", "inherit_color", "mat"):
                            attrs.append(t.attr)
        bits = []
        if anchors:
            bits.append("anchors " + " ".join(f"'{a}'" for a in dict.fromkeys(anchors)))
        if parts:
            bits.append("parts " + " ".join(f"[{p!r}]" for p in dict.fromkeys(parts)))
        attrs = [a for a in dict.fromkeys(attrs) if a not in parts]
        if attrs:
            bits.append(" ".join("." + a + ("()" if a in ("open", "seat", "aisle") and name in ("door", "cabin") else "") for a in attrs))
        if bits:
            handles.append(Entry([name] + anchors + attrs, f"- {name}: " + "; ".join(bits)))
    lk = list(senv.get("LIGHT_KINDS", ()))
    if lk:
        kinds.append(Entry(["light"] + lk, "- light(kind=): " + " ".join(lk)))
    kind_sec = Section("Kinds and options (kind=, walls=)", ("kind", "kinds"), kinds)
    hand_sec = Section("Anchors and handles (node.anchor('name'), node.parts / attributes)", ("anchor", "anchors", "handle", "handles", "parts"),
                       handles)
    return kind_sec, hand_sec


def _helpers():
    tree, _ = _src("__init__.py")
    rows = []
    for st in ast.walk(tree):
        if not isinstance(st, ast.ImportFrom) or not st.module or st.level != 1:
            continue
        fname = st.module.split(".")[0] + ".py"
        if not os.path.exists(os.path.join(HERE, fname)):
            continue
        mtree, _ = _src(fname)
        defs = {n.name: n for n in mtree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for al in st.names:
            if al.name == "*":
                continue
            d = defs.get(al.name)
            shown = al.asname or al.name
            if isinstance(d, ast.FunctionDef):
                rows.append(Entry([shown], f"- `{shown}({_sig(d, drop=())})`" + (f"  {_doc(d, True)}" if _doc(d) else "") + f"  ({fname})"))
            elif isinstance(d, ast.ClassDef) and shown not in ("Scene", "Node", "LightNode", "Mesh") + tuple(s[2] for s in API_SOURCES):
                init = next((f for f in d.body if isinstance(f, ast.FunctionDef) and f.name == "__init__"), None)
                rows.append(Entry([shown], f"- `{shown}({_sig(init) if init else ''})`" + (f"  {_doc(d, True)}" if _doc(d) else "") + f"  ({fname})"))
    return Section("Helpers (from umbra import *)", ("helper", "helpers", "import", "functions"), rows)


def _commands():
    """The CLI's commands with their one-line help, read from cli.py's add_parser calls."""
    tree, _ = _src("cli.py")
    env = _consts("cli.py")
    rows = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_parser" and n.args:
            try:
                name = ast.literal_eval(n.args[0])
                hlp = next((ast.literal_eval(k.value) for k in n.keywords if k.arg == "help"), "")
            except (ValueError, SyntaxError):
                continue
            line = f"- `python -m umbra {name}`  {' '.join(str(hlp).split())}"
            desc = next((k.value for k in n.keywords if k.arg == "description"), None)
            desc = env.get(desc.id) if isinstance(desc, ast.Name) else None
            if isinstance(desc, str) and not isinstance(desc, _Code):   # the usage examples of its --help
                ex = [ln.rstrip() for ln in desc.splitlines() if ln.strip().startswith("python -m umbra")]
                if ex:
                    line += "\n\n  ```\n" + "\n".join("  " + ln.strip() for ln in ex) + "\n  ```"
            rows.append((n.lineno, Entry([name], line)))
    rows = [e for _, e in sorted(rows, key=lambda r: r[0])]
    return Section("Commands (python -m umbra <command> --help for the options)", ("command", "commands", "cli"), rows)


def _is_prop(dec):
    d = dec.func if isinstance(dec, ast.Call) else dec
    return (isinstance(d, ast.Name) and d.id == "prop") or (isinstance(d, ast.Attribute) and d.attr == "prop")


def user_props(scene=None):
    """Functions decorated @prop (or @umbra.prop) in ./props/*.py and, with a scene, in the .py files next to it."""
    files = sorted(glob.glob(os.path.join(os.getcwd(), "props", "*.py")))
    if scene:
        d = os.path.dirname(os.path.abspath(scene))
        files += sorted(f for f in glob.glob(os.path.join(d, "*.py")) if f not in files)
    rows = []
    for f in files:
        try:
            tree = ast.parse(open(f, encoding="utf-8").read())
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for fn in tree.body:
            if isinstance(fn, ast.FunctionDef) and any(_is_prop(d) for d in fn.decorator_list):
                sig = _sig(fn, drop=("s", "self", "scene"))
                rel = os.path.relpath(f)
                rows.append(Entry([fn.name], f"- `{fn.name}({sig})`  ({rel})" + (f"  \n  {_doc(fn)}" if _doc(fn) else "")))
    return Section("Your props (@prop functions)", ("prop", "props"), rows) if rows else None


def catalogue(scene=None):
    """Every section, in the order `api` prints them: today's method sections and pose list first, then the names."""
    secs = _methods() + [_legacy_poses()]
    people, person_anchor = _people()
    kind_sec, hand_sec = _kit()
    hand_sec.entries.insert(0, person_anchor)
    secs += [_colours(), _eases()] + _looks() + [_materials()] + people + _words() + [kind_sec, hand_sec, _helpers(), _commands()]
    mine = user_props(scene)
    if mine:
        secs.append(mine)
    return secs


# ---------------------------------------------------------------------------------------------------- the answer
def text(query=None, scene=None):
    secs = catalogue(scene)
    if query is None:
        return "\n\n".join(s.full() for s in secs if s.entries or s.body)
    q = query.strip().lower().lstrip(".").rstrip("(")
    if "." in q and not q.replace(".", "").isdigit():  # Mesh.cyl, s.cam.frame, node.roll -> the last name, its class first
        pre, q = q.rsplit(".", 1)
        pre = pre.rsplit(".", 1)[-1]
        pre = {"s": "scene", "cam": "camera", "p": "person", "m": "mesh", "n": "node", "sk": "surface"}.get(pre, pre)
        secs = sorted(secs, key=lambda sec: 0 if sec.title.lower().startswith(pre) else 1)
    word = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(q) + r"(?![A-Za-z0-9_])", re.I)
    exact, part, mention, whole = [], [], [], []
    taken = set()
    for s in secs:
        if s.legacy and s.title == "Poses":
            continue
        if q in s.keywords:
            whole.append(s)
            taken.update(id(e) for e in s.entries)
    for s in secs:
        if s.legacy and s.title == "Poses":
            continue
        for e in s.entries:
            if id(e) in taken:
                continue
            names = [n.lower() for n in e.names]
            if q in names:
                exact.append((s, e))
            elif any(n.startswith(q) or any(w.startswith(q) for w in n.split("_")[1:]) for n in names):
                part.append((s, e))
            elif word.search(e.text):
                mention.append((s, e))
            else:
                continue
            taken.add(id(e))

    def block(pairs):
        out, order = [], []
        by = {}
        for s, e in pairs:
            if id(s) not in by:
                by[id(s)] = (s, [])
                order.append(id(s))
            by[id(s)][1].append(e.line)
        for k in order:
            s, lines = by[k]
            out.append(f"## {s.title}\n\n" + "\n".join(lines))
        return out
    # exact names first, then the sections the word names as a whole, then names that start with it; a section with
    # both an exact and a partial hit is printed once, where its first exact hit is
    first_secs = {id(s) for s, _ in exact}
    out = block(exact + [(s, e) for s, e in part if id(s) in first_secs])
    out += [s.full() for s in secs if s in whole]
    out += block([(s, e) for s, e in part if id(s) not in first_secs])
    if mention:
        cap = 8 if out else 40
        more = len(mention) - cap
        m = block(mention[:cap])
        out.append(f"--- mentioned in{' (' + str(len(mention)) + ')' if more > 0 else ''}:\n\n" + "\n\n".join(m)
                   + (f"\n\n... and {more} more (python -m umbra api prints everything)" if more > 0 else ""))
    if out:
        return "\n\n".join(out)
    names = sorted({n for s in secs for e in s.entries for n in e.names} | {k for s in secs for k in s.keywords})
    near = difflib.get_close_matches(q, names, n=6, cutoff=0.6) or difflib.get_close_matches(q, names, n=6, cutoff=0.4)
    return (f"no match for {query!r}" + (" - closest names: " + ", ".join(near) if near else "")
            + "\n(python -m umbra api with no word prints everything)")
