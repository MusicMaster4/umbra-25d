"""Wrong calls an author makes, and what umbra must answer: an error that names the call and lists the options, or a
preflight note - never a KeyError from deep inside, a Blender enum error, or silence. Also checks that the right
spellings still pass without a word.

    python tests/errors.py          # starts Blender by itself (about 30 s); exit code 1 if any case regressed

Each case builds a tiny scene with one call in it. A case passes when the message contains every expected piece."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (name, call, kind, expected pieces)   kind: "error" = must raise with all pieces in the message,
# "warn" = must build and print a preflight note with all pieces, "ok" = must build with no error and no note
CASES = [
    ("car kind='bus'", lambda s: s.car(kind="bus"), "error", ["car(kind='bus')", "sedan, van, truck, police, taxi"]),
    ("car kind='sedann'", lambda s: s.car(kind="sedann"), "error", ["did you mean 'sedan'"]),
    ("lamp kind='neon'", lambda s: s.lamp(kind="neon"), "error", ["lamp(kind='neon')", "pendant"]),
    ("tree kind='oak'", lambda s: s.tree(kind="oak"), "error", ["tree(kind='oak')", "round, pine, palm, bare"]),
    ("boat kind='canoe'", lambda s: s.boat(kind="canoe"), "error", ["boat(kind='canoe')", "fishing, ship, sail"]),
    ("cabin walls='top'", lambda s: s.cabin(walls="top"), "error", ["cabin(walls='top')", "left"]),
    ("room walls='nx'", lambda s: s.room(walls="nx"), "error", ["unknown side 'x'", "n e s w"]),
    ("room door on 'q'", lambda s: s.room(walls="nw", doors=[("q", 0, 0.9)]), "error", ["unknown side 'q'"]),
    ("text style='titlee'", lambda s: s.text("hi", style="titlee"), "error", ["text(style='titlee')", "did you mean 'title'"]),
    ("text at='upper_left'", lambda s: s.text("hi", at="upper_left"), "error", ["text(at='upper_left')", "top_left"]),
    ("text at=(1,)", lambda s: s.text("hi", at=(1,)), "error", ["text(at=(1,))", "px"]),
    ("label style='boxx'", lambda s: s.label((0, 0, 1), "x", style="boxx"), "error", ["label(style='boxx')", "box, tag, line, plain"]),
    ("reach side='x'", lambda s: s.person().reach("x", (1, 1, 1), t=0), "error", ["reach(side='x')", "l, r"]),
    ("hold side='left'", lambda s: s.person().hold(s.box(0.1), "left"), "error", ["hold(side='left')"]),
    ("person anchor 'hand'", lambda s: s.person().anchor("hand"), "error", ["anchor('hand')", "hand_l", "hand_r", "feet"]),
    ("car anchor 'frontt'", lambda s: s.car().anchor("frontt"), "error", ["car.anchor('frontt')", "front, rear, roof, center",
                                                                           "did you mean 'front'"]),
    ("box anchor 'top' (none)", lambda s: s.box(1).anchor("top"), "error", ["no named anchors", ".anchor((x, y, z))"]),
    ("parts lookup", lambda s: s.lamp()["shade"], "error", ["no part of that name", "bulb, light"]),
    ("light kind='spott'", lambda s: s.light(kind="spott"), "error", ["light(kind='spott')", "point, spot, area, sun"]),
    ("spin axis='w'", lambda s: s.box(1).spin(90, axis="w"), "error", ["spin(axis='w')", "x, y, z"]),
    ("wobble axis='q'", lambda s: s.box(1).wobble(axis="q"), "error", ["wobble(axis='q')"]),
    ("at=(1,)", lambda s: s.box(1, at=(1,)), "error", ["box(at=(1,))", "this has 1 number"]),
    ("at=(1, 2, 3, 4)", lambda s: s.box(1, at=(1, 2, 3, 4)), "error", ["box(at=(1, 2, 3, 4))", "this has 4 numbers"]),
    ("kit at=(1, 2, 3, 4)", lambda s: s.car(at=(1, 2, 3, 4)), "error", ["car(at=(1, 2, 3, 4))"]),
    ("at=Node", lambda s: s.box(1, at=s.person()), "error", ["a Node is not a point", "node.world(t)", "parent=node"]),
    ("kit at=Node", lambda s: s.chair(at=s.person()), "error", ["chair(at=<Person", "a Node is not a point"]),
    ("move(to=Node)", lambda s: s.box(1).move(s.person(at=(2, 0)), t=0), "error", ["move(to=<Person", "node.world(t)"]),
    ("move(to=anchor)", lambda s: s.box(1).move(s.person().anchor("head"), t=0), "error", ["move(to=<anchor>)", "anchor(t)"]),
    ("walk(to=Node)", lambda s: s.person().walk(s.box(1, at=(3, 0)), t=0), "error", ["walk(to=<Node", "a Node is not a point"]),
    ("walk through a bad point", lambda s: s.person().walk([(1, 0), (2,)], t=0), "error", ["walk(to=(2,))"]),
    ("light aim=(1, 2, 3, 4)", lambda s: s.light(aim=(1, 2, 3, 4)), "error", ["light(aim=(1, 2, 3, 4))"]),
    ("rotate((1, 2))", lambda s: s.box(1).rotate((1, 2), t=0), "error", ["rotate(to=(1, 2))", "pitch_x, roll_y, yaw_z"]),
    ("rot=(1, 2) on a prop", lambda s: s.box(1, rot=(1, 2)), "error", ["box(rot=(1, 2))"]),
    ("Mesh.box((1, 1))", lambda s: s.add(Mesh().box((1, 1))), "error", ["box(size=(1, 1))", "(x, y, z)"]),
    ("cam.frame([])", lambda s: s.cam.frame([]), "error", ["cam.frame([])"]),
    ("follow one point", lambda s: s.box(1).follow([(0, 0, 0)], t=0), "error", ["follow(points=...)", "at least 2 points", "move("]),
    ("path one point", lambda s: s.path([(0, 0, 0)]), "error", ["path(points=...)", "at least 2 points"]),
    ("colour '#12345'", lambda s: s.box(1, color="#12345"), "error", ["'#12345' is not a hex colour", "#rrggbb"]),
    ("colour '#zzzzzz'", lambda s: s.box(1, color="#zzzzzz"), "error", ["not a hex colour"]),
    ("colour (1, 0)", lambda s: s.box(1, color=(1, 0)), "error", ["(r, g, b)", "2 numbers"]),
    ("person build='giant'", lambda s: s.person(build="giant"), "error", ["person(build='giant')", "man, woman, slim, heavy, child"]),
    ("person outfit='suit'", lambda s: s.person(outfit="suit"), "error", ["person(outfit='suit')", "dress, skirt"]),
    ("person hat='tophatt'", lambda s: s.person(hat="tophatt"), "error", ["did you mean 'tophat'"]),
    ("person hair='longg'", lambda s: s.person(hair="longg"), "error", ["did you mean 'long'"]),
    ("figure outfit='suit'", lambda s: s.figure(outfit="suit"), "error", ["figure(outfit='suit')"]),
    ("walk style='jogg'", lambda s: s.person().walk((2, 0), t=0, style="jogg"), "error", ["walk(style='jogg')", "did you mean 'jog'"]),
    ("pace style='jogg'", lambda s: s.person().pace("jogg"), "error", ["pace(style='jogg')"]),
    ("act('jumpp')", lambda s: s.person().act("jumpp", t=0), "error", ["act(name='jumpp')", "did you mean 'jump'"]),
    ("gesture('nodd')", lambda s: s.person().gesture("nodd", t=0), "error", ["gesture(kind='nodd')", "did you mean 'nod'"]),
    ("sit(table='high')", lambda s: s.person().sit(table="high"), "error", ["sit(table='high')", "number"]),
    ("move at t=50 in a 4 s film", lambda s: s.box(1).move((1, 0, 0), t=50), "warn", ["move(t=50) starts after the film ends (4 s)", "line "]),
    ("walk at t=9", lambda s: s.person().walk((1, 0), t=9), "warn", ["walk(t=9) starts after the film ends"]),
    ("cam.to at t=7", lambda s: s.cam.to(pos=(1, -5, 2), t=7), "warn", ["cam.to(t=7) starts after the film ends"]),
    ("negative dur", lambda s: s.box(1).move((1, 0, 0), t=1, dur=-1), "warn", ["move(t=1, dur=-1): a negative duration"]),
    # the right spellings must still pass, without a note
    ("ok: every kit kind", lambda s: [s.car(kind=k, at=(i * 8, 0)) for i, k in enumerate(("sedan", "van", "truck", "police", "taxi"))]
     + [s.boat(kind=k, at=(i * 30, 20)) for i, k in enumerate(("fishing", "ship", "sail"))]
     + [s.lamp(kind=k, at=(i * 2, -6)) for i, k in enumerate(("pendant", "floor", "desk", "street", "gas"))]
     + [s.tree(kind=k, at=(i * 6, -12)) for i, k in enumerate(("round", "pine", "palm", "bare"))], "ok", []),
    ("ok: light kind 'SPOT', aim", lambda s: s.light(at=(0, 0, 3), kind="SPOT", aim=(0, 1, 0)), "ok", []),
    ("ok: text spots", lambda s: [s.text("a", at=a) for a in ("top_left", "bottom-right", "middle", "centre", (100, 200))], "ok", []),
    ("ok: room walls '' and 'nesw'", lambda s: (s.room(walls=""), s.room(at=(20, 0), walls="nesw", doors=[("n", 0, 0.9)])), "ok", []),
    ("ok: points as numpy / lists", lambda s: s.box(1, at=__import__("numpy").array([1.0, 2.0, 0.0])).move([1, 2], t=1), "ok", []),
    ("ok: anchors that exist", lambda s: (s.car().anchor("front"), s.person().anchor("feet"), s.box(1).anchor((0, 0, 1))), "ok", []),
    ("ok: colours", lambda s: [s.box(0.2, color=c) for c in ("#abc", "#a1b2c3", "#a1b2c3ff", "RED", (1, 0, 0), (1, 0, 0, 0.5))], "ok", []),
    ("ok: within the film", lambda s: s.box(1).move((1, 0, 0), t=4, dur=0), "ok", []),
]


def run_cases():
    from umbra import Scene, Mesh                                      # noqa: F401  (Mesh is used by the cases)
    from umbra.render import LINT_Q
    globals()["Mesh"] = Mesh
    notes = []

    class Probe(Scene):
        duration = 4

        def build(s):
            s.case(s)

        def warn(s, msg):
            notes.append(msg)

    fails = 0
    for name, fn, kind, want in CASES:
        Probe.case = staticmethod(fn)
        notes.clear()
        err = None
        try:
            sc = Probe(quality=LINT_Q, frames=[1, 2], checks=False)
            sc.build()
            sc._finalize()
        except Exception as e:
            err = e
        text = (f"{type(err).__name__}: {err}" if err is not None else "") + " | ".join(notes)
        if kind == "error":
            ok = err is not None and all(w in str(err) for w in want)
        elif kind == "warn":
            ok = err is None and any(all(w in n for w in want) for n in notes)
        else:
            ok = err is None and not notes
        fails += not ok
        shown = " ".join(text.split()) or "(nothing)"
        print(f"{'PASS' if ok else 'FAIL'}  {name:30s} {shown[:200]}")
        if not ok:
            print(f"      expected {kind} with: {want}")
    print(f"\nerrors: {len(CASES) - fails}/{len(CASES)} cases pass" + ("" if not fails else f", {fails} FAIL"))
    return fails


if __name__ == "__main__":
    try:
        import bpy  # noqa: F401
        in_blender = True
    except ImportError:
        in_blender = False
    if not in_blender:                                                 # plain Python: run this file inside Blender
        import subprocess
        sys.path.insert(0, ROOT)
        from umbra.cli import find_blender
        r = subprocess.run([find_blender(), "-b", "--factory-startup", "--python-exit-code", "3", "--python", os.path.abspath(__file__)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        out = r.stdout + r.stderr
        keep = [ln for ln in out.splitlines() if ln.startswith(("PASS", "FAIL", "      expected", "errors:", "Traceback", "  File", "    "))
                or "Error" in ln]
        print("\n".join(keep))
        sys.exit(0 if r.returncode == 0 and "FAIL" not in out else 1)
    sys.path.insert(0, ROOT)
    n = run_cases()
    sys.stdout.flush()
    sys.exit(1 if n else 0)
