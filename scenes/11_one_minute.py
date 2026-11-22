"""The Amber Saint: a night guard walks his round, two intruders kill the alarm, lift the glass and take the
figure; the glass slips, the desk hears it, the chase reaches the back door too late. Noir, six shots."""
from umbra import *

AMBER_GLOW = "#ffb347"
EXTRA = "#5a5a5a"
STONE = "#4a4a4a"


class OneMinute(Scene):
    look = NOIR.but(key=0.55, key_color="#9fb2ff", ambient_power=0.05, fade=(16, 34), vignette=0.42)
    duration = 60

    def build(s):
        CUT1, CUT2, CUT3, CUT4, CUT5 = 9.5, 18.5, 30.0, 40.4, 48.0
        H = 3.4                                         # gallery wall height
        PX, PY, PTOP = 0.0, 0.5, 1.05                   # pedestal centre and top

        # ------------------------------------------------------------ gallery shell
        s.wall((-7, 5), (7, 5), h=H, openings=[(4.0, 1.3, 0, 2.15)])          # north, back door at x = -3
        s.wall((-7, -5), (-7, 5), h=H)                                       # west
        s.wall((7, -5), (7, 5), h=H, openings=[(6.0, 1.1, 0, 2.1)])          # east, doorway to the desk at y = 1
        door = s.door(at=(-3, 5), w=1.15, rot=180, color="#3a3a3a")
        door.open(t=18.8, dur=1.1, angle=95)

        # paintings with picture lights (scenery stays grey)
        def painting(at, size, rot):
            m = Mesh()
            m.box((size[0] + 0.12, 0.05, size[1] + 0.12), at=(0, 0, 0))
            m.box((size[0], 0.02, size[1]), at=(0, -0.03, 0), paint="#3b3b3b")
            return s.add(m, at=at, rot=rot, color="#262626", mat="satin")
        painting((1.0, 4.9, 1.75), (1.7, 1.15), 0)
        painting((4.6, 4.9, 1.8), (1.0, 1.35), 0)
        painting((-6.9, -1.8, 1.75), (1.5, 1.0), -90)
        for at in ((1.0, 4.45, 2.75), (4.6, 4.45, 2.85), (-6.45, -1.8, 2.75)):
            s.light(at=at, color="#ffd9a8", power=45, shadow=False)

        # pedestal, glass bell jar, the figure
        ped = Mesh()
        ped.box((0.5, 0.5, 0.05), at=(0, 0, 0), bottom=True)
        ped.box((0.46, 0.46, PTOP - 0.09), at=(0, 0, 0.05), bottom=True)
        ped.box((0.52, 0.52, 0.04), at=(0, 0, PTOP - 0.04), bottom=True)
        s.add(ped, at=(PX, PY, 0), color="#1d1d1d", mat="gloss", name="pedestal")

        def idol_mesh():
            return Mesh().lathe([(0.065, 0), (0.065, 0.02), (0.04, 0.03), (0.03, 0.08), (0.05, 0.14),
                                 (0.042, 0.19), (0.03, 0.205), (0.042, 0.23), (0.028, 0.255), (0.0, 0.262)], seg=20)
        idol = s.add(idol_mesh(), at=(PX, PY, PTOP + 0.002), color=AMBER_GLOW, mat="flat", glow=1.5, name="idol")
        idol_held = s.add(idol_mesh(), color=AMBER_GLOW, mat="flat", glow=1.5, name="idol_held")

        JR, JH = 0.17, 0.34                                                   # bell jar, origin at its centre
        jar_m = Mesh().lathe([(JR, 0), (JR, JH - 0.05), (JR - 0.05, JH - 0.005), (0.0, JH),
                              (0.0, JH - 0.012), (JR - 0.055, JH - 0.017), (JR - 0.011, JH - 0.055),
                              (JR - 0.011, 0), (JR, 0)], at=(0, 0, -JH / 2), seg=28)
        jar_m.sphere(0.025, at=(0, 0, JH / 2 + 0.02), seg=12)
        jar = s.add(jar_m, at=(PX, PY, PTOP + 0.004 + JH / 2), color="#cfd8e0", mat="glass", name="bell_jar")
        knob = jar.anchor((0, 0, JH / 2 + 0.03))

        field = s.zone(((PX, PY), 1.3), color="#ff4a3d", alpha=0.14, outline=False)
        edge = s.ring((PX, PY, 0), r=1.3, color="#ff4a3d", width=0.035)
        for n in (field, edge):
            n.opacity(0, t=26.9, dur=0.6).hide(27.6)   # alarm field
        s.light(at=(1.3, -0.7, H - 0.1), kind="spot", aim=(PX, PY, PTOP + 0.1), angle=26, power=650,
                color="#fff1dc", shadow=True)                                                # shadow 1/3

        # bench, sculptures on plinths (dim extras that never move)
        b = Mesh()
        b.box((1.8, 0.45, 0.07), at=(0, 0, 0.42), bevel=0.01)
        for x in (-0.75, 0.75):
            b.box((0.08, 0.38, 0.385), at=(x, 0, 0), bottom=True)
        s.add(b, at=(0, -2.6, 0), color="#2e2e2e", mat="satin", name="bench")
        for (x, y), pose, hd in (((-4.0, 0.3), "think", -90), ((4.6, 3.0), "arms_crossed", 160),
                                 ((4.4, -2.4), "point_up", 120)):
            s.box((0.7, 0.7, 0.35), at=(x, y, 0), color="#2a2a2a")
            s.person(at=(x, y, 0.36), pose=pose, heading=hd, color=STONE, mat="clay", light=0, idle=0)
        s.plant(at=(6.3, -4.3), h=1.3, color="#3c4438")

        # alarm panel on the west wall + the alarm beacon
        panel = s.box((0.06, 0.34, 0.44), at=(-6.9, 2.0, 1.13), color="#333333", mat="metal")
        led = s.sphere(0.018, at=(-6.86, 2.0, 1.48), color="#ff5a48", mat="flat", glow=2.0)
        led.hide(26.6)
        beacon = s.cyl(0.07, 0.08, at=(0, 4.9, 2.85), color="#ff3b2f", mat="flat", glow=0.3)
        beacon.glow(2.4, t=36.4, dur=0.15).pulse(t=36.6, lo=0.25, hi=1.0, freq=1.3)
        alarm = s.light(at=(0, 4.55, 2.85), color="#ff3b2f", power=320, shadow=False)
        alarm.dim(0, t=0, dur=0).dim(320, t=36.4, dur=0.15).pulse(t=36.6, lo=0.15, hi=1.0, freq=1.3)
        s.light(at=(-3, 6.4, 2.6), color="#8fa6ff", power=110, shadow=False)                # night outside the back door

        # ------------------------------------------------------------ security desk (east)
        s.wall((7, 4), (11, 4), h=H)
        s.wall((11, -1), (11, 4), h=H)
        s.desk(at=(9.5, 3.45), color="#3a3a3a")
        stool = Mesh()                                                         # swivel stool: nothing for the shins to hit
        stool.cyl(0.24, 0.025, at=(0, 0, 0), seg=20).cyl(0.03, 0.345, at=(0, 0, 0.025), seg=10)
        stool.cyl(0.2, 0.05, at=(0, 0, 0.365), seg=24)
        s.add(stool, at=(9.5, 2.05, 0), color="#2a2a2a", mat="metal", name="stool")
        s.glass(at=(10.05, 3.3, 0.74), wine=False, drink="#2a1a10")
        s.shelf(at=(10.72, 1.2), size=(1.8, 0.4, 1.9), rot=90, levels=4, boxes=0.8, seed=5, color="#333333")
        s.crates(at=(10.3, -0.4), n=4, spread=0.5, seed=2, color="#353535")
        cctv = Mesh()
        for i, (x, z) in enumerate(((-0.45, 1.75), (0.0, 1.75), (0.45, 1.75), (-0.22, 2.17), (0.22, 2.17))):
            cctv.box((0.42, 0.06, 0.32), at=(x, 0, z), paint="#202020")
            cctv.box((0.36, 0.01, 0.26), at=(x, -0.035, z), paint="#9db4c8", emit=1)
        s.add(cctv, at=(9.5, 3.93, 0), color="#202020", name="cctv")
        s.light(at=(9.5, 3.3, 1.9), color="#9db4c8", power=40, shadow=False)                 # screen glow
        s.lamp(at=(9.4, 2.6), kind="pendant", h=2.5, power=200, shadow=True)                 # shadow 2/3 (point)
        desk_lamp = s.lamp(at=(8.95, 3.6, 0.74), kind="desk", power=55, shadow=False, rot=30)
        desk_lamp.light.flicker(lo=0.55, hi=1.0, freq=1.2)

        # ------------------------------------------------------------ people
        # the night patrol: torch held out, beam pooled on the floor ahead
        pat = s.person(at=(-5.0, -1.0), heading=0, color=WHITE, hat="cap")
        torch = s.add(Mesh().cyl(0.022, 0.17, at=(0, 0, -0.08), seg=12), color="#2a2a2a", mat="metal", name="torch")
        pat.hold(torch, "r", upright=True)
        hand = (0.28, 0.4, 1.12)
        pat.reach("r", pat.anchor(hand), t=0, dur=0.1)
        s.beam(at=hand, aim=(0.3, 3.0, -1.1), length=3.4, angle=30, color="#fff3cf", power=500, parent=pat)  # shadow 3/3
        pat.walk([(-5.0, 1.6), (-2.0, 2.6), (2.0, 2.6), (3.2, 1.6), (6.4, 1.0), (7.6, 1.0), (8.7, 2.75)],
                 t=0.3, dur=13.0)
        pat.turn((9.5, 2.05), t=13.4, dur=0.4)

        desk = s.person(at=(9.5, 2.05), heading=0, color=WHITE, build="heavy", hair="short")
        desk.sit(seat=0.437)
        cup = s.add(Mesh().cyl(0.04, 0.1, r2=0.045, seg=14), color="#d8d4cc", mat="satin", name="cup")
        desk.hold(cup, "r", upright=True, drop=0.05)
        desk.look_at((9.5, 3.9, 1.85), t=0)
        desk.gesture("nod", t=10.8, dur=0.8)
        desk.look_at(pat.anchor("head"), t=13.4, hold=4.6)
        pat.look_at(desk.anchor("head"), t=13.6, hold=5.0)
        pat.gesture("talk", t=13.9, dur=2.4)
        desk.gesture("nod", t=15.0, dur=0.9).gesture("talk", t=16.3, dur=1.8)
        pat.act("check_watch", t=16.4)

        # the two intruders
        thief = s.person(at=(-5.6, 6.2), heading=-90, color=RED, build="woman", hair="pony", height=1.72)
        mate = s.person(at=(-3.0, 6.3), heading=180, color=RED, hat="beanie")
        thief.hide(0).show(19.0)                       # already moving when she comes into view (behind the wall)
        thief.walk([(-3.4, 6.0), (-3.15, 4.3), (-2.4, 2.9), (-1.0, 2.1), (-0.1, 1.8), (0.0, 1.18)], t=18.4, dur=11.6, style="sneak")
        thief.look_at(mate.anchor("head"), t=24.0, hold=3.0)
        mate.walk([(-3.1, 4.3), (-5.2, 3.3), (-6.4, 2.0)], t=19.6, dur=6.4, style="sneak")
        mate.turn((-7.0, 2.0), t=26.0, dur=0.3)
        mate.reach("r", (-6.81, 2.0, 1.3), t=26.0, dur=0.5, hold=1.0)
        s.sparks((-6.84, 2.0, 1.3), n=26, t=26.6, speed=2.6, size=0.25, gravity=9.8)
        mate.act("flinch", t=26.65)
        mate.act("look_around", t=28.0)
        thief.turn((0.0, 0.0), t=30.1, dur=0.3)

        # the lift: jar up and aside, figure taken, the jar slips
        T_GRAB, T_DROP = 31.2, 35.5
        thief.pose(t=30.4, dur=0.6, spine=(27, 0, 0))
        thief.reach("r", knob, t=30.5, dur=0.6, hold=T_DROP - 31.1, blend_out=0.3)
        jar.move((PX, PY + 0.05, PTOP + 0.285 + JH / 2), t=T_GRAB, dur=0.6, ease="inout")
        jar.move((-0.5, 0.68, PTOP + 0.285 + JH / 2), t=T_GRAB + 0.6, dur=0.8, ease="inout")
        jar.move((-0.5, 0.68, PTOP + 0.15 + JH / 2), t=T_GRAB + 1.4, dur=0.4, ease="inout")
        thief.reach("l", idol.anchor((0, 0.085, 0.14)), t=33.1, dur=0.6, hold=0.3)
        idol.hide(33.8)
        thief.hold(idol_held, "l", upright=True, drop=0.12)
        idol_held.hide(0).show(33.8)
        thief.reach("l", thief.anchor((0.1, 0.2, 1.25)), t=34.0, dur=0.6)          # the figure held to her chest
        thief.pose(t=T_DROP + 0.2, dur=0.6, spine=(0, 0, 0))
        jar.fall(t=T_DROP, floor=JH / 2 + 0.08, v0=(-0.35, -0.3, 0.1), spin=(160, 0, 60))
        tl = jar.t_land
        land = jar.world(tl)
        jar.hide(tl)
        s.sparks((land[0], land[1], 0.08), n=18, t=tl, speed=2.2, size=0.18, gravity=9.8, color="#e8f2ff")
        s.debris(at=(land[0], land[1], 0.1), n=10, t=tl, speed=1.6, up=0.4, size=(0.03, 0.07), color="#bcc8d2")
        s.dust(at=(land[0], land[1], 0.02), size=0.22, t=tl, n=6)
        s.cam.shake(0.025, t=tl, dur=0.4)
        thief.look_at((land[0], land[1], 0.0), t=tl + 0.05, dur=0.25, hold=0.5)
        thief.look_at((6.5, 1.0, 1.4), t=tl + 0.6, hold=2.4)

        # the desk hears it
        pat.turn((6.5, 1.0), t=tl + 0.4, dur=0.5)
        desk.look_at((7.0, 1.0, 1.4), t=tl + 0.3, dur=0.25, hold=3.2)
        desk.pose(t=tl + 0.3, dur=0.25, spine=(-6, 0, 12))                          # jolts round in his seat
        desk.look_at((9.5, 3.9, 1.85), t=40.0, dur=0.4).pose(t=40.0, dur=0.6, spine=(10, 0, 0))   # to the screens
        T_CUP = tl + 0.4                                                            # ...and drops his coffee
        cup.hide(T_CUP)
        cup2 = s.add(Mesh().cyl(0.04, 0.1, r2=0.045, seg=14), at=tuple(cup.world(T_CUP)), color="#d8d4cc",
                     mat="satin", name="cup_dropped")
        cup2.hide(0).show(T_CUP).fall(t=T_CUP, floor=0.0, v0=(0.2, 0.3, 0.4), spin=(0, 120, 0), settle=True)
        s.splash(at=(cup2.p_land[0], cup2.p_land[1], 0.02), size=0.25, t=cup2.t_land)

        # the escape (mate goes first through the door, then the thief with the figure)
        mate.run([(-4.4, 3.6), (-3.0, 4.3), (-3.0, 6.5), (-2.6, 14.0)], t=40.6, dur=3.6)
        thief.run([(-0.8, 1.6), (-1.6, 2.6), (-3.0, 3.9), (-3.0, 6.5), (-3.3, 14.0)], t=41.0, dur=4.6)
        s.trail(thief, t0=41.0, t1=43.6, width=0.07, color=RED, tail=1.6)
        for p in (mate, thief):                                     # gone into the night before they slow down
            th = next(k / 30 for k in range(1200, 1500) if p.world(k / 30)[1] > 9.5)
            p.hide(th)

        # the chase arrives too late
        pat.run([(7.6, 1.0), (6.0, 1.0), (2.0, 2.6), (-2.6, 3.2), (-3.25, 4.2), (-3.2, 7.0), (-3.3, 14.0)],   # (clear of the open door leaf)
                t=40.0, dur=6.6)
        th = next(k / 30 for k in range(1200, 1500) if pat.world(k / 30)[1] > 9.5)
        pat.hide(th)
        # back at the pedestal after the cut, out of breath
        pat.move((-1.15, 0.0, 0), t=CUT5, dur=0).show(CUT5)
        pat.turn((PX, PY), t=CUT5, dur=0.01)
        pat.look_at((PX, PY, PTOP + 0.1), t=CUT5, dur=0.01, hold=3.8)
        pat.gesture("breathe_hard", t=CUT5, dur=4.0)
        radio = s.add(Mesh().box((0.05, 0.03, 0.12)).box((0.008, 0.008, 0.07), at=(0.015, 0, 0.09)),
                      color="#2a2a2a", mat="satin", name="radio")
        pat.hold(radio, "l", upright=True, drop=0.02)
        radio.hide(0).show(52.4)
        pat.reach("l", pat.anchor((-0.1, 0.16, 1.48)), t=52.4, dur=0.6, hold=6.0)      # radios it in

        # the cleaner: an extra who sees it all
        cleaner = s.person(at=(-5.8, -3.8), heading=-90, color=EXTRA, light=0, build="slim", hair="bun")
        bucket = s.add(Mesh().cyl(0.13, 0.24, r2=0.15, at=(0, 0, 0), seg=16)
                       .tube([(-0.14, 0, 0.23), (-0.1, 0, 0.31), (0, 0, 0.34), (0.1, 0, 0.31), (0.14, 0, 0.23)], r=0.008),
                       color="#3a3a3a", name="bucket")
        cleaner.hold(bucket, "l", upright=True, drop=0.335)
        cleaner.walk([(-3.6, -3.9), (-1.8, -3.8)], t=0.8, dur=7.0, style="stroll")
        cleaner.turn((PX, PY), t=8.2, dur=0.6)
        cleaner.act("flinch", t=tl + 0.1)
        cleaner.pose("cower", t=41.0, dur=0.4).pose("stand", t=47.5, dur=0.7)
        cleaner.look_at(thief.anchor("head"), t=41.0, hold=3.0)

        # ------------------------------------------------------------ camera
        cam = s.cam
        cam.set(pos=(2.0, -9.6, 6.0), look=(-1.0, 0.8, 0.8), lens=32, fstop=2.8)           # 1 the round
        cam.orbit(10, t=0, dur=CUT1, ease="linear")
        cam.cut(CUT1, pos=(8.4, -3.3, 2.4), look=(9.0, 2.5, 1.0), lens=36, fstop=2.4)          # 2 the desk
        cam.push(0.14, t=CUT1, dur=CUT2 - CUT1, ease="linear")
        cam.cut(CUT2, pos=(3.6, 0.2, 1.8), look=(-3.8, 3.2, 1.05), lens=30, fstop=2.8)         # 3 the back door
        cam.to(pos=(3.0, -0.4, 1.7), look=(-3.6, 2.6, 1.0), lens=32, t=CUT2, dur=CUT3 - CUT2, ease="linear")
        cam.cut(CUT3, pos=(2.9, -2.4, 1.9), look=(-0.2, 0.7, 1.15), lens=38, fstop=2.0)       # 4 the lift
        cam.push(0.06, t=CUT3, dur=CUT4 - CUT3, ease="linear")
        cam.cut(CUT4, pos=(2.0, -11.5, 9.0), look=(-0.6, 2.0, 0.6), lens=30, fstop=2.8)        # 5 the chase
        cam.orbit(-8, t=CUT4, dur=CUT5 - CUT4, ease="linear")
        cam.cut(CUT5, pos=(3.0, -4.3, 1.9), look=(-0.45, 0.35, 1.0), lens=35, fstop=2.2)       # 6 empty pedestal
        cam.push(0.12, t=CUT5, dur=60 - CUT5, ease="linear")

        # ------------------------------------------------------------ words
        s.stamp("MERIDIAN GALLERY   02:41", t=0.6, out=8.6)
        s.label(pat.anchor("above"), "Night patrol", t=2.0, out=7.6, offset=(140, -90), style="line")
        s.label((-6.88, 2.0, 1.35), "Alarm", t=25.2, out=28.2, offset=(140, -80), style="line")
        s.label(idol.anchor((0, 0, 0.2)), "The Amber Saint", sub="14th c.", t=30.6, out=33.4,
                offset=(-330, -140), style="line")
        s.caption("Desk, it's gone. Two of them, out the back.", who="PATROL", t=53.1, out=58.4)
        s.fade_from("black", 0, 0.8)
        s.fade_to("black", t=59.0, dur=1.0)
