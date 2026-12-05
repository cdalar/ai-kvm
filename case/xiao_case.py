#!/usr/bin/env python3
"""Two-part snap-fit case for the Seeed XIAO ESP32-S3, with press-through
BOOT (B) and RESET (R) buttons.

Writes print-ready STLs (already oriented for the bed) next to this file:
  xiao_case_bottom.stl  - tray, print as is (floor on the bed)
  xiao_case_lid.stl     - lid, printed top face down (flat, no supports)

Needs: pip install manifold3d numpy matplotlib

Coordinates: X runs along the board (USB-C end at X=0), Y across it, Z up.
Every board dimension is a parameter below. Measure your board with calipers
and adjust if a part does not fit; the button positions matter most.
"""
import sys
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, FillRule, JoinType, Manifold
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextPath

# --- Board (Seeed XIAO ESP32-S3) --------------------------------------------
PCB_L = 21.0          # length, USB end to far end
PCB_W = 17.8          # width
PCB_T = 1.2           # PCB thickness
USB_W = 9.0           # USB-C receptacle width
USB_H = 3.2           # receptacle height above the PCB
USB_OVERHANG = 1.0    # how far the receptacle sticks out past the PCB edge
COMP_H = 3.6          # tallest part on top (USB / shield can), plus margin
BOTTOM_CLEAR = 1.0    # room under the PCB for pads / the B2B connector

# BOOT and RESET buttons: centers measured from the USB edge (X) and from the
# nearest long edge (Y). B is on the left with the USB end facing away from you.
BTN_X = 2.6
BTN_Y = 2.4
BTN_H = 1.0           # button top above the PCB
BTN_GAP = 0.5         # air between plunger and button (no preload)

# --- Case -------------------------------------------------------------------
CLR = 0.25            # board-to-wall clearance (sides and back)
WALL = 1.6
FLOOR = 1.2
TOP = 1.4             # lid plate thickness
R_CORNER = 2.0
LIP_H = 1.4           # lid lip that drops inside the walls
LIP_T = 0.9
LIP_CLR = 0.15        # lip-to-wall clearance
SNAP = 0.35           # snap bump height
FLAP_W = 4.4          # button flap width
FLAP_L = 8.0          # button flap length (longer = softer)
FLAP_SLOT = 0.5       # gap cut around each flap
PLUNGER_D = 2.6
LABEL_DEPTH = 0.5     # B / R letters debossed into the flaps
LABEL_SIZE = 3.2
ANT_SLOT_W = 1.8      # antenna (U.FL) cable slots in the back wall
ANT_SLOT_D = 3.0

SEG = 48


def box(x0, y0, z0, x1, y1, z1):
    return Manifold.cube([x1 - x0, y1 - y0, z1 - z0]).translate([x0, y0, z0])


def rrect(x0, y0, x1, y1, r, z0, z1):
    """Rounded-corner block (rounded vertical edges)."""
    r = min(r, (x1 - x0) / 2 - 1e-3, (y1 - y0) / 2 - 1e-3)
    if r <= 0:
        return box(x0, y0, z0, x1, y1, z1)
    cs = CrossSection.square([x1 - x0 - 2 * r, y1 - y0 - 2 * r]).translate([r, r])
    cs = cs.offset(r, JoinType.Round, circular_segments=SEG)
    return Manifold.extrude(cs, z1 - z0).translate([x0, y0, z0])


def cyl(x, y, z0, z1, d):
    return Manifold.cylinder(z1 - z0, d / 2, circular_segments=SEG).translate([x, y, z0])


def usb_notch(y_mid, z_mid, w, h, x0, x1):
    """Front-wall cutout for the receptacle: rounded at the bottom, open at the
    top so the board drops straight in (the lid closes it)."""
    r = h / 2
    cs = CrossSection.square([w - h, h]).translate([-(w - h) / 2, -r])
    cs = cs.offset(r, JoinType.Round, circular_segments=SEG)
    cs += CrossSection.square([w, 20]).translate([-w / 2, 0])
    # profile X -> world Y, profile Y -> world Z, extrusion Z -> world X
    return Manifold.extrude(cs, x1 - x0).transform(
        np.array([[0, 0, 1, x0], [1, 0, 0, y_mid], [0, 1, 0, z_mid]], dtype=float))


def text_solid(s, size, depth):
    """Extruded text, centered on the origin, from the system sans font."""
    tp = TextPath((0, 0), s, size=size, prop=FontProperties(family="DejaVu Sans", weight="bold"))
    polys = [p for p in tp.to_polygons() if len(p) >= 3]
    cs = CrossSection([np.asarray(p, dtype=float) for p in polys], FillRule.EvenOdd)
    (x0, y0), (x1, y1) = cs.bounds()[:2], cs.bounds()[2:]
    cs = cs.translate([-(x0 + x1) / 2, -(y0 + y1) / 2])
    return Manifold.extrude(cs, depth)


# --- Derived layout ---------------------------------------------------------
FRONT_WALL = USB_OVERHANG          # receptacle face ends flush with the outside
IX0, IX1 = 0.0, PCB_L + CLR        # cavity X (PCB front edge rests on the wall)
IY0, IY1 = 0.0, PCB_W + 2 * CLR
OX0, OX1 = IX0 - FRONT_WALL, IX1 + WALL
OY0, OY1 = IY0 - WALL, IY1 + WALL
PCB_Y0 = CLR
Z_PCB_BOT = FLOOR + BOTTOM_CLEAR
Z_PCB_TOP = Z_PCB_BOT + PCB_T
Z_CEIL = Z_PCB_TOP + COMP_H        # inside of the lid
Z_TOP = Z_CEIL + TOP
Z_LIP_BOT = Z_CEIL - LIP_H
Z_SNAP = Z_LIP_BOT + LIP_H * 0.45

ANT_Y = (IY0 + 2.0, IY1 - 2.0)
BUTTONS = {  # label -> (x, y) of the button center
    "B": (BTN_X, PCB_Y0 + BTN_Y),
    "R": (BTN_X, PCB_Y0 + PCB_W - BTN_Y),
}
RIM_X0 = BTN_X - PLUNGER_D / 2 - 0.4 + FLAP_L + 0.6   # lip starts behind the flaps


def bottom():
    shell = rrect(OX0, OY0, OX1, OY1, R_CORNER, 0, Z_CEIL)
    cavity = box(IX0, IY0, FLOOR, IX1, IY1, Z_CEIL + 1)
    # support ledge under the PCB edge, leaving the middle free
    ledge = box(IX0, IY0, FLOOR, IX1, IY1, Z_PCB_BOT) - box(
        IX0 + 1.0, IY0 + 1.0, FLOOR - 0.1, IX1 - 1.0, IY1 - 1.0, Z_PCB_BOT + 0.1)
    m = shell - cavity + ledge

    # USB-C receptacle notch; its face ends flush with the outside of the wall
    m -= usb_notch((IY0 + IY1) / 2, Z_PCB_TOP + USB_H / 2, USB_W + 0.8, USB_H + 0.8,
                   OX0 - 1, IX0 + 0.5)

    # snap grooves on the inside of the long walls (the lid bumps click in)
    for y0, y1 in ((IY0 - SNAP - 0.15, IY0 + 0.01), (IY1 - 0.01, IY1 + SNAP + 0.15)):
        m -= box(RIM_X0 - 0.5, y0, Z_SNAP - SNAP - 0.25, IX1 - 1.0, y1, Z_SNAP + SNAP + 0.25)

    # antenna cable slots in the back wall, at both corners, open at the top
    for yc in ANT_Y:
        m -= box(IX1 - 0.1, yc - ANT_SLOT_W / 2, Z_CEIL - ANT_SLOT_D, OX1 + 0.1,
                 yc + ANT_SLOT_W / 2, Z_CEIL + 1)
    return m


def flap_box(bx):
    fx0 = bx - PLUNGER_D / 2 - 0.4
    return fx0, fx0 + FLAP_L


def lid():
    m = rrect(OX0, OY0, OX1, OY1, R_CORNER, Z_CEIL, Z_TOP)

    # lip: a rim inside the walls along both long sides and the back. It stops
    # short of the button flaps so they stay free.
    lx1 = IX1 - LIP_CLR
    ly0, ly1 = IY0 + LIP_CLR, IY1 - LIP_CLR
    rim = box(RIM_X0, ly0, Z_LIP_BOT, lx1, ly1, Z_CEIL + 0.01) - box(
        RIM_X0 - 1, ly0 + LIP_T, Z_LIP_BOT - 1, lx1 - LIP_T, ly1 - LIP_T, Z_CEIL + 1)
    for yc in ANT_Y:  # room for the antenna cable
        rim -= box(lx1 - LIP_T - 0.1, yc - ANT_SLOT_W / 2 - 0.3, Z_LIP_BOT - 1,
                   lx1 + 1, yc + ANT_SLOT_W / 2 + 0.3, Z_CEIL + 1)
    # snap bumps along the long sides (the inner half merges into the lip)
    for y in (ly0, ly1):
        rim += Manifold.cylinder(IX1 - RIM_X0 - 2.5, SNAP, circular_segments=SEG) \
            .rotate([0, 90, 0]).translate([RIM_X0 + 0.5, y, Z_SNAP])
    m += rim

    # button flaps: U-shaped slot, hinge toward the back, plunger under the
    # free end, letter debossed on top
    for label, (bx, by) in BUTTONS.items():
        fx0, fx1 = flap_box(bx)
        fy0, fy1 = by - FLAP_W / 2, by + FLAP_W / 2
        outer = box(fx0 - FLAP_SLOT, fy0 - FLAP_SLOT, Z_CEIL - 1, fx1, fy1 + FLAP_SLOT, Z_TOP + 1)
        inner = box(fx0, fy0, Z_CEIL - 2, fx1 + 1, fy1, Z_TOP + 2)
        m -= outer - inner
        m += cyl(bx, by, Z_PCB_TOP + BTN_H + BTN_GAP, Z_CEIL + 0.01, PLUNGER_D)
        # letter, readable from above with the USB end pointing away from you
        m -= text_solid(label, LABEL_SIZE, LABEL_DEPTH + 0.01).rotate([0, 0, 90]) \
            .translate([(fx0 + fx1) / 2 + 0.8, by, Z_TOP - LABEL_DEPTH])
    return m


def main():
    out = Path(__file__).resolve().parent
    b = bottom()
    l = lid()
    for name, m in (("bottom", b), ("lid", l)):
        if m.status().name != "NoError" or m.is_empty():
            sys.exit(f"{name}: bad geometry ({m.status()})")
    # print orientation: lid flipped so its top face is on the bed
    lid_print = l.rotate([180, 0, 0])
    lid_print = lid_print.translate([0, 0, -lid_print.bounding_box()[2]])
    write_stl(b, out / "xiao_case_bottom.stl")
    write_stl(lid_print, out / "xiao_case_lid.stl")
    # assembled view, handy for checking the fit in a slicer
    write_stl(b + l, out / "xiao_case_assembled_preview.stl")
    bb = b.bounding_box()
    print(f"outside: {bb[3]-bb[0]:.1f} x {bb[4]-bb[1]:.1f} x {Z_TOP:.1f} mm")


def write_stl(m, path):
    mesh = m.to_mesh()
    v = np.asarray(mesh.vert_properties)[:, :3]
    tri = np.asarray(mesh.tri_verts)
    p = v[tri]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rec = np.zeros(len(tri), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, p
    with open(path, "wb") as f:
        f.write(b"XIAO ESP32-S3 case".ljust(80, b" "))
        f.write(np.uint32(len(tri)).tobytes())
        f.write(rec.tobytes())


if __name__ == "__main__":
    main()
