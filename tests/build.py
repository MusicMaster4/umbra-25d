"""Building new things: every Mesh primitive for props the kit lacks, the mechanisms (cable, roll, attach, aim,
distance / speed), a tint group, a @prop used three times, and cam.frame(over=...).

    python -m umbra lint  tests/build.py
    python -m umbra sheet tests/build.py
    python -m umbra still tests/build.py -t 2      # the primitives, one by one
"""
import math
from umbra import *

STEEL = "#6a6a6a"


@prop
def beacon(s, at=(0, 0), h=1.6, color=RED, power=120.0):
    """Warning post: a pole on a base with a glowing lamp head and a real light. Returns a tint group (.light, .head)."""
    g = s.group("beacon", at=at, tint=True)
    m = Mesh().cyl(0.22 * h / 1.6, 0.06, seg=20).cyl(0.035, h, seg=10)
    s.add(m, parent=g, name="beacon_post", color=STEEL)
    head = s.add(Mesh().cyl(0.09, 0.16, seg=16).cyl(0.11, 0.025, at=(0, 0, 0.16), seg=16), at=(0, 0, h), parent=g,
                 name="beacon_head", color=color, mat="flat", glow=1.6)
    g.light = s.light(at=(0, 0, h + 0.1), color=color, power=power, radius=0.05, shadow=False, parent=g, name="beacon_light")
    g.head = head
    g.parts.update(head=head, light=g.light)
    g.anchors.update(top=(0, 0, h + 0.2))
    return g


class Build(Scene):
    duration = 10
    look = NOIR.but(fade=(30, 60), accent=AMBER)

    def build(s):
        CUT = 4.0
        # ---------------------------------------------------------------- 1. the primitives, in a row (shot 1)
        floor = s.plane((22, 5), at=(0.5, 0, 0), color="#2a2a2a")
        gallery = []

        def put(mesh, at, name, **kw):
            gallery.append(s.add(mesh, at=at, name=name, **kw))
        ring = Mesh().torus(0.5, 0.07, at=(0, 0, 0.57), rot=(90, 0, 0))
        ring.torus(0.28, 0.06, arc=90, at=(0.0, 0.0, 0.06), start=0, rot=(0, 0, 200), sides=10)        # elbow
        put(ring, (-8.0, 0), "torus")
        band = Mesh().arc(0.6, 240, width=0.22, h=0.06, start=-30)
        band.arc(0.35, 90, width=0.7, h=0.12, start=30)                                                 # pie slice
        put(band, (-6.4, 0), "arc")
        ibeam = [(-0.16, 0), (0.16, 0), (0.16, 0.04), (0.03, 0.04), (0.03, 0.3), (0.16, 0.3), (0.16, 0.34),
                 (-0.16, 0.34), (-0.16, 0.3), (-0.03, 0.3), (-0.03, 0.04), (-0.16, 0.04)]
        put(Mesh().prism(ibeam, 1.4, axis="x"), (-4.7, 0), "prism")
        put(Mesh().wedge((0.9, 1.2, 0.55)), (-3.2, 0), "wedge")
        win = Mesh().frame((1.0, 1.2), bar=0.08, depth=0.1, at=(0, 0.4, 0))
        win.frame((1.3, 1.6), bar=0.1, at=(0, -0.4, 0), bottom=False)                                 # gantry
        put(win, (-1.6, 0), "frame")
        crane = Mesh().truss((0, 0, 0), (0, 0, 2.6), width=0.45, section="square")
        crane.truss((0.1, 0, 2.78), (2.2, 0, 2.78), width=0.36, section="triangle", pattern="zigzag")
        crane.truss((-0.9, -0.6, 0.12), (0.9, -0.6, 0.12), width=0.22, section="flat", pattern="x", bays=6)
        put(crane, (0.0, 0.3), "truss", color=STEEL)
        put(Mesh().wheel(0.4, 0.18), (3.0, 0, 0.4), "wheel", color="#3a3a3a")
        put(Mesh().wheel(0.42, 0.08, spokes=8, bolts=0, hub=0.22), (4.0, 0, 0.42), "wheel_spoked", color="#3a3a3a")
        pyr = Mesh().poly([(-0.4, -0.4, 0), (0.4, -0.4, 0), (0.4, 0.4, 0), (-0.4, 0.4, 0), (0, 0, 0.7)],
                          [(0, 3, 2, 1), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)])
        put(pyr, (5.2, 0), "poly")
        brk = Mesh().box((0.5, 0.25, 0.1), at=(0.3, 0, 0.05)).box((0.1, 0.25, 0.7), at=(0.5, 0, 0.1), bottom=True)
        put(brk.mirror("x"), (6.4, 0), "mirror")
        fins = Mesh().cyl(0.12, 0.9, seg=16).radial(Mesh().box((0.28, 0.03, 0.6), at=(0.14, 0, 0.45)), 6, r=0.12)
        put(fins, (7.6, 0), "radial")
        s.log("truss size", Mesh().truss((0, 0, 0), (0, 0, 2.6), width=0.45).size(), "empty bounds", Mesh().bounds())
        s.cam.frame(gallery, az=-12, el=16, lens=50, margin=1.04)
        s.cam.push(0.05, t=0, dur=CUT)
        put(Mesh().pipe([(-9.0, 1.6, 0), (-9.0, 1.6, 1.1), (9.0, 1.6, 1.1), (9.0, 1.6, 0)], r=0.03, bend=0.25), (0, 0), "pipe",
            color=STEEL)
        for n in gallery + [floor]:
            n.hide(CUT)                                                  # shot 2 must not see the gallery

        # ---------------------------------------------------------------- 2. mechanisms (shot 2, built off to the side)
        Y0 = -18.0
        s.plane((16, 12), at=(0, Y0, 0), color="#262626")
        cart = s.group("cart", at=(-5, Y0 - 2), tint=True)
        body = Mesh().box((1.1, 1.8, 0.35), at=(0, 0, 0.22), bottom=True, bevel=0.03)
        body.box((0.9, 0.5, 0.5), at=(0, -0.45, 0.57), bottom=True, bevel=0.03)
        body.box((0.5, 0.06, 0.2), at=(0, 0.92, 0.45), paint="#fff3cf", emit=1)                       # lamp keeps its paint
        s.add(body, parent=cart, name="cart_body", mat="flat")
        wheels = []
        for x, y in ((-0.6, 0.6), (0.6, 0.6), (-0.6, -0.6), (0.6, -0.6)):
            w = s.add(Mesh().wheel(0.2, 0.14, hub_paint="#9a9a9a"), at=(x, y, 0.2), parent=cart, name="cart_wheel", color="#1e1e1e")
            w.inherit_color = False                                        # tyres stay black when the cart is tinted
            wheels.append(w.roll(0.2))
        route = [(-5, Y0 - 2), (-2, Y0 - 3.2), (1.5, Y0 - 1.0), (3.5, Y0 + 1.8), (1.0, Y0 + 3.2)]
        cart.follow(route, t=CUT + 0.3, dur=4.6, ease="inout")
        cart.color(AMBER).color(TEAL, t=7.2, dur=0.8)
        s.log("cart travels", cart.distance(10.0), "m; speed at 6.5 s", cart.speed(6.5), "m/s")
        tag = s.sphere(0.12, color=WHITE, mat="flat", name="tag").attach(cart, offset=(0, 0, 1.6))
        kite = s.sphere(0.25, color=AMBER, mat="flat", name="kite", glow=1.2).attach(cart, offset=(1.2, -1.0, 3.2)).bob(0.15, 0.6)
        s.cable(cart.anchor((0, 0.4, 0.6)), kite.anchor((0, 0, -0.25)), r=0.008, color="#bdbdbd", name="kite_line")
        p1 = s.cyl(0.06, 2.2, at=(-4.5, Y0 + 3.5), name="pole_a", color=STEEL)
        p2 = s.cyl(0.06, 2.2, at=(4.5, Y0 + 3.5), name="pole_b", color=STEEL).move((5.5, Y0 + 2.5), t=CUT + 1, dur=4)
        s.cable(p1.anchor((0, 0, 2.15)), p2.anchor((0, 0, 2.15)), r=0.012, sag=0.6, color="#9a9a9a", name="line")
        post = s.cyl(0.05, 1.6, at=(-1.5, Y0 + 4.5), name="spot_post", color=STEEL)
        head = s.add(Mesh().box((0.3, 0.42, 0.24)).box((0.24, 0.02, 0.18), at=(0, 0.215, 0), paint="#fff6dc", emit=1),
                     at=(-1.5, Y0 + 4.5, 1.72), name="spot_head", color="#4a4a4a")
        head.aim(cart, t=CUT, blend=0.4)
        for i, (x, y, h, c) in enumerate(((-6.5, Y0 + 3.0, 1.2, RED), (6.0, Y0 - 3.5, 1.8, TEAL), (6.6, Y0 + 4.0, 2.4, AMBER))):
            b = s.beacon(at=(x, y), h=h, color=c)
            b.head.pulse(t=CUT + i * 0.3, lo=0.8, hi=1.8, freq=0.7)
        s.cam.frame([cart, kite], az=-25, el=34, lens=40, t=CUT, over=(CUT, 10))
        s.cam.orbit(25, t=CUT, dur=10 - CUT)
        s.label(cart.anchor((0, 0, 0.9)), "Tint group", t=CUT + 0.5, out=9.5, style="line")
