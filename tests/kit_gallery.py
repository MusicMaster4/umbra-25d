"""Every kit vehicle and every kind of it on one grid: cars, vans and trucks in the front rows, helicopter, boats,
train, rocket and the four airliner classes behind them (airliners lifted to their gear-down height, boats on the
waterline at z = 0).

    python -m umbra lint  tests/kit_gallery.py
    python -m umbra sheet tests/kit_gallery.py
    python -m umbra view  tests/kit_gallery.py:airliner_up kind=jumbo     # an airliner lifted clear of the view's floor
"""
from umbra import *
from umbra.kit import CAR_KINDS, AIRLINER_KINDS


def airliner_up(s, kind="narrow"):
    """One airliner with its belly above z = 0 (its origin is the fuselage axis), for `view`."""
    d = AIRLINER_KINDS[kind]["d"]
    return s.airliner(at=(0, 0, 0.75 * d + 1.2 * AIRLINER_KINDS[kind]["rn"]), kind=kind)


def gallery(s):
    out = []
    for i, k in enumerate(CAR_KINDS):                                            # row 1: every car kind
        out.append(s.car(at=(-24.5 + i * 7.0, 0), kind=k))
    out.append(s.car(at=(-24.5 + len(CAR_KINDS) * 7.0, 0), kind="sedan"))         # a second sedan: shares the mesh
    out.append(s.helicopter(at=(-22, 18)))
    for i, k in enumerate(("fishing", "sail")):
        out.append(s.boat(at=(-6 + i * 8, 18), kind=k))
    out.append(s.boat(at=(30, 24), kind="ship", length=60, rot=90))
    out.append(s.train(at=(-30, 42), rot=-90))
    out.append(s.rocket(at=(48, 18), h=40))
    y = 70
    for k in AIRLINER_KINDS:                                                     # back: the airliner classes
        L = AIRLINER_KINDS[k]["L"]
        out.append(s.airliner(at=(-20 + {"narrow": 0, "wide": 45, "jumbo": 115, "regional": -40}[k], y + L / 2,
                                  0.75 * AIRLINER_KINDS[k]["d"] + 1.2 * AIRLINER_KINDS[k]["rn"]), kind=k))
    return out


class KitGallery(Scene):
    duration = 8
    look = CLAY.but(fade=(500, 900), dof=None, miniature=0.0, vignette=0.12)
    ground = True

    def build(s):
        items = gallery(s)
        cars = items[:len(CAR_KINDS) + 1]
        s.cam.frame(cars, az=-28, el=22, lens=40, margin=1.05)
        s.cam.cut(2.5, pos=(-60, -40, 35), look=(5, 25, 2), lens=30)
        s.cam.frame(items, az=-30, el=35, lens=35, t=5.0, margin=1.02)
        s.cam.orbit(15, t=5.0, dur=3.0)
