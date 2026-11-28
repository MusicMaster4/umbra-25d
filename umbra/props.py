"""Your own props as scene methods.

    from umbra import *

    @prop
    def floodlight(s, at=(0, 0), h=6.0, color="#ffe9c8", power=6000.0):
        \"\"\"Lighting mast on a ballast block, head toward +Y. Returns the group (.light).\"\"\"
        g = s.group("floodlight", at=at, tint=True)
        ...
        return g

    class Yard(Scene):
        def build(s):
            s.floodlight(at=(-13, 2), h=9)        # every Scene has it now
            floodlight(s, at=(13, 8))             # and the plain call still works

A plain function that takes `s` (in the scene file or in a module next to it) is the simple route and keeps working;
@prop only adds the `s.name(...)` spelling, a listing in `python -m umbra api`, and lint flags that point at the line
that called the prop instead of the line inside it.
"""
import functools
import sys

PROPS = {}                      # name -> the decorated function (what `api` lists)
_PKG = __file__.replace("\\", "/").rsplit("/", 1)[0]


def _scene_cls():
    try:
        from .scene import Scene
        return Scene
    except Exception:           # plain Python (no Blender): the CLI only reads the source with ast
        return None


def prop(fn=None, *, name=None):
    """Decorator: `@prop` on `def thing(s, at=(0, 0), ...)` makes `s.thing(...)` available on every Scene.
    The function's signature and docstring are its documentation (`python -m umbra api thing`). Return ONE Node: a
    single s.add(Mesh) when nothing moves relative to the rest, a s.group(..., tint=True) with .parts when something
    does. A name that Scene already has (box, lamp, cable...) is refused. @prop(name="other") picks another name."""
    if fn is None:
        return lambda f: prop(f, name=name)
    nm = name or fn.__name__
    S = _scene_cls()
    if S is not None:
        have = getattr(S, nm, None)
        if have is not None and not getattr(have, "_umbra_prop", False):
            raise NameError(f"@prop: Scene already has '{nm}' (s.{nm}), so your prop cannot use that name - rename the "
                            f"function (e.g. 'my_{nm}'), or register it under another name: @prop(name='my_{nm}').")
        if nm.startswith("_"):
            raise NameError(f"@prop: '{nm}' starts with an underscore; give the prop a public name")

    @functools.wraps(fn)
    def call(s, *a, **kw):
        f = sys._getframe(1)
        while f is not None and f.f_code.co_filename.replace("\\", "/").startswith(_PKG):
            f = f.f_back
        line = f.f_lineno if f is not None else 0
        nodes = getattr(s, "_nodes", None)
        n0 = len(nodes) if nodes is not None else 0
        out = fn(s, *a, **kw)
        if nodes is not None and line:                   # lint flags name the call, not the line inside the prop
            for n in nodes[n0:]:
                n.src_def = getattr(n, "src_def", None) or n.src_line
                n.src_line = line
        return out
    call._umbra_prop = True
    call.prop_name = nm
    PROPS[nm] = call
    if S is not None:
        setattr(S, nm, call)
    return call
