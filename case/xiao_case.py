#!/usr/bin/env python3
"""Two-part snap-fit case for the Seeed XIAO ESP32-S3, with press-through
BOOT (B) and RESET (R) buttons and honeycomb vents in the lid top and the floor.

The lid holds with two long latch arms, one per side. They hang down beside
the board almost to the floor, so they bend easily and their hooks can catch
0.5 mm deep in grooves in the side walls: the lid clicks shut without glue.

Writes print-ready STLs (already oriented for the bed) next to this file:
  xiao_case_bottom.stl  - tray, print as is (floor on the bed)
  xiao_case_lid.stl     - lid, printed top face down (flat, no supports)

Needs: pip install manifold3d==3.3.2 numpy matplotlib

Coordinates: X runs along the board (USB-C end at X=0), Y across it, Z up.
Every board dimension is a parameter below. Measure your board with calipers
and adjust if a part does not fit; the button positions matter most.
"""
import sys
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, FillRule, JoinType, Manifold, OpType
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
# nearest long edge (Y). Seen from above with the USB end facing away from you,
# R is on the left and B on the right (as on the silkscreen); +Y is to the right.
BTN_X = 2.6
BTN_Y = 2.4
BTN_H = 0.5           # button top above the PCB (1.0 left the plungers short)
BTN_GAP = 0.2         # air between plunger and button (no preload)

# --- Case -------------------------------------------------------------------
CLR = 0.35            # board-to-wall clearance at the back (more lets the
                      # board slide back when you plug in USB-C)
CLR_SIDE = 0.45       # board-to-rib clearance on each side
SIDE_GAP = 1.7        # board edge to side wall: room for the latch arms
WALL = 1.6
FLOOR = 1.2
TOP = 1.4             # lid plate thickness
R_CORNER = 2.0
ARM_T = 0.8           # latch arm thickness (thinner = softer click)
ARM_W = 6.5           # latch arm width along the case
ARM_X0 = 10.0         # where the arm starts, from the USB edge
ARM_GAP = 0.15        # arm-to-wall clearance
ENGAGE = 0.45         # how deep the hook catches in the wall groove
FLAP_W = 4.4          # button flap width
FLAP_L = 8.0          # button flap length (longer = softer)
FLAP_SLOT = 0.5       # gap cut around each flap
FLAP_T = 0.6          # flap thickness (thinner = softer; 1.4 felt solid)
PLUNGER_D = 3.0
LABEL_DEPTH = 0.5     # B / R letters debossed into the lid beside the flaps
LABEL_SIZE = 3.2
# U.FL antenna socket, on top at the far end, on the R side. Center measured
# from the far (back) edge and from the R-side long edge (from a photo, so the
# slots below are generous).
UFL_FROM_BACK = 1.8
UFL_FROM_SIDE = 5.6
ANT_SLOT_W = 1.8      # cable slot in the back wall on the B side (spare)
ANT_SLOT_D = 3.0      # slot depth down from the top of the wall
ANT_SIDE_SLOT = 4.0   # side-wall slot length, beside the socket
ANT_BACK_SLOT = 6.0   # back-wall slot width, centered on the socket
PRY_W = 4.0           # pry notches at the lid seam, over each latch arm
PRY_D = 0.8           # depth into the wall from the outside
PRY_H = 0.8           # depth down from the top of the wall
HEX_F = 2.4           # vent hexagon size, flat to flat
HEX_WALL = 0.8        # wall between neighbouring hexagons
VENT_CHANNEL = 0.6    # depth of the air channels under the floor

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
    cs = CrossSection.square([w - h, 1e-3]).translate([-(w - h) / 2, 0])
    cs = cs.offset(r, JoinType.Round, circular_segments=SEG)  # w x h stadium
    cs += CrossSection.square([w, 20]).translate([-w / 2, 0])
    # profile X -> world Y, profile Y -> world Z, extrusion Z -> world X
    return Manifold.extrude(cs, x1 - x0).transform(
        np.array([[0, 0, 1, x0], [1, 0, 0, y_mid], [0, 1, 0, z_mid]], dtype=float))


def prism_yz(pts, x0, x1):
    """Polygon given in (Y, Z), extruded along X from x0 to x1."""
    cs = CrossSection([np.asarray(pts, dtype=float)], FillRule.EvenOdd)
    if cs.area() < 0:
        cs = CrossSection([np.asarray(pts[::-1], dtype=float)], FillRule.EvenOdd)
    return Manifold.extrude(cs, x1 - x0).transform(
        np.array([[0, 0, 1, x0], [1, 0, 0, 0], [0, 1, 0, 0]], dtype=float))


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
IY0, IY1 = 0.0, PCB_W + 2 * SIDE_GAP
OX0, OX1 = IX0 - FRONT_WALL, IX1 + WALL
OY0, OY1 = IY0 - WALL, IY1 + WALL
PCB_Y0, PCB_Y1 = SIDE_GAP, SIDE_GAP + PCB_W
Z_PCB_BOT = FLOOR + BOTTOM_CLEAR
Z_PCB_TOP = Z_PCB_BOT + PCB_T
Z_CEIL = Z_PCB_TOP + COMP_H        # inside of the lid
Z_TOP = Z_CEIL + TOP
Y_MID = (IY0 + IY1) / 2

UFL_X = PCB_L - UFL_FROM_BACK
UFL_Y = PCB_Y0 + UFL_FROM_SIDE
BUTTONS = {  # label -> (x, y) of the button center
    "R": (BTN_X, PCB_Y0 + BTN_Y),
    "B": (BTN_X, PCB_Y1 - BTN_Y),
}

# Latch hook, as a profile of (distance out from the arm face, Z). It has a
# shallow lead-in at the bottom, so the arm slides in, and a 45-degree catch
# on top, so the lid holds but can still be pried off.
ARM_X1 = ARM_X0 + ARM_W
HOOK_OUT = ARM_GAP + ENGAGE
Z_ARM_TIP = FLOOR + 0.4
RAMP_H = 1.0
Z_CATCH = Z_ARM_TIP + RAMP_H + 0.2   # where the catch face starts
HOOK = [(0, Z_ARM_TIP), (0.1, Z_ARM_TIP), (HOOK_OUT, Z_ARM_TIP + RAMP_H),
        (HOOK_OUT, Z_CATCH), (0, Z_CATCH + HOOK_OUT)]
# wall groove, as (depth into the wall, Z); its top follows the catch face
GROOVE_D = ENGAGE + 0.1
GROOVE = [(-0.01, Z_ARM_TIP - 0.1), (GROOVE_D, Z_ARM_TIP - 0.1),
          (GROOVE_D, Z_CATCH - (GROOVE_D - ENGAGE)), (-0.01, Z_CATCH + ENGAGE + 0.01)]


# vents: a honeycomb "flower" of seven hexagons, one in the middle and six
# around it. The lid's sits behind the button flaps; the floor's sits under
# the middle of the board, inside the support ledge.
HEX_PITCH = HEX_F + HEX_WALL
HEX_CENTERS = [(0.0, 0.0)] + [
    (HEX_PITCH * np.cos(np.radians(a)), HEX_PITCH * np.sin(np.radians(a)))
    for a in range(0, 360, 60)]
LID_VENT_C = (15.4, Y_MID)
FLOOR_VENT_C = ((IX0 + IX1) / 2, Y_MID)


def honeycomb(cx, cy, z0, z1):
    """Seven hexagonal holes, flats facing their neighbours."""
    r = HEX_F / np.sqrt(3)           # corner radius
    hexes = [Manifold.cylinder(z1 - z0, r, circular_segments=6).rotate([0, 0, 30])
             .translate([cx + dx, cy + dy, z0]) for dx, dy in HEX_CENTERS]
    return Manifold.batch_boolean(hexes, OpType.Add)


def side(profile, y_face, outward):
    """Map a (distance, Z) profile onto world (Y, Z) from a face at y_face."""
    return [(y_face + outward * d, z) for d, z in profile]


def bottom():
    shell = rrect(OX0, OY0, OX1, OY1, R_CORNER, 0, Z_CEIL)
    cavity = box(IX0, IY0, FLOOR, IX1, IY1, Z_CEIL + 1)
    m = shell - cavity

    # support ledge under the PCB edge, leaving the middle free
    m += box(IX0, PCB_Y0, FLOOR - 0.01, IX1, PCB_Y1, Z_PCB_BOT) - box(
        IX0 + 1.0, PCB_Y0 + 1.0, FLOOR - 0.1, IX1 - 1.0, PCB_Y1 - 1.0, Z_PCB_BOT + 0.1)
    # ribs that hold the board centered, in front of and behind the latch arms
    for x0, x1 in ((IX0, ARM_X0 - 0.3), (ARM_X1 + 0.3, IX1)):
        m += box(x0, IY0 - 0.01, FLOOR - 0.01, x1, PCB_Y0 - CLR_SIDE, Z_PCB_TOP + 0.6)
        m += box(x0, PCB_Y1 + CLR_SIDE, FLOOR - 0.01, x1, IY1 + 0.01, Z_PCB_TOP + 0.6)

    # USB-C receptacle notch; its face ends flush with the outside of the wall
    m -= usb_notch(Y_MID, Z_PCB_TOP + USB_H / 2, USB_W + 0.8, USB_H + 0.8,
                   OX0 - 1, IX0 + 0.5)

    # grooves in the side walls that the latch hooks click into
    for y_face, out in ((IY0, -1), (IY1, 1)):
        m -= prism_yz(side(GROOVE, y_face, out), ARM_X0 - 0.3, ARM_X1 + 0.3)

    # pry notches: a fingernail or coin fits under the lid edge here, right
    # over the latch hook, to lift the lid off
    px = (ARM_X0 + ARM_X1) / 2
    for y0, y1 in ((OY0 - 1, OY0 + PRY_D), (OY1 - PRY_D, OY1 + 1)):
        m -= box(px - PRY_W / 2, y0, Z_CEIL - PRY_H, px + PRY_W / 2, y1, Z_CEIL + 1)

    # antenna cable slots, open at the top (the lid closes them). The plug
    # turns, so the cable can leave sideways, through the long wall right next
    # to the socket, or backwards, through a wide slot in the back wall right
    # behind it (the socket sits close to the back edge). Both
    # start above the ribs, below the cable.
    z0 = Z_CEIL - ANT_SLOT_D
    sx1 = IX1 - 0.4
    sx0 = max(sx1 - ANT_SIDE_SLOT, ARM_X1 + 0.4)   # clear of the latch groove
    m -= box(sx0, OY0 - 1, z0, sx1, IY0 + 0.1, Z_CEIL + 1)
    m -= box(IX1 - 0.1, max(UFL_Y - ANT_BACK_SLOT / 2, IY0 + 0.6), z0, OX1 + 1,
             UFL_Y + ANT_BACK_SLOT / 2, Z_CEIL + 1)
    # a narrow spare on the B side, for a board with the socket the other way
    yc = IY1 - 2.0
    m -= box(IX1 - 0.1, yc - ANT_SLOT_W / 2, z0, OX1 + 1, yc + ANT_SLOT_W / 2, Z_CEIL + 1)

    # floor vents: honeycomb through the floor. Three shallow channels in the
    # underside run along the case through the hexagon rows and out at both
    # ends, so air reaches the vents with the case flat on a table. The
    # channel roofs are short bridges; no supports.
    m -= honeycomb(*FLOOR_VENT_C, -1, FLOOR + 0.1)
    for dy in sorted({round(dy, 3) for _, dy in HEX_CENTERS}):
        yc = FLOOR_VENT_C[1] + dy
        m -= box(OX0 - 1, yc - 0.6, -1, OX1 + 1, yc + 0.6, VENT_CHANNEL)
    return m


def flap_box(bx):
    fx0 = bx - PLUNGER_D / 2 - 0.4
    return fx0, fx0 + FLAP_L


def lid():
    m = rrect(OX0, OY0, OX1, OY1, R_CORNER, Z_CEIL, Z_TOP)

    # latch arms: hang down inside each long wall, beside the board, with a
    # hook at the tip that clicks into the wall groove
    for y_face, out in ((IY0 + ARM_GAP, -1), (IY1 - ARM_GAP, 1)):
        arm_y = sorted((y_face, y_face - out * ARM_T))
        m += box(ARM_X0, arm_y[0], Z_ARM_TIP, ARM_X1, arm_y[1], Z_CEIL + 0.01)
        m += prism_yz(side(HOOK, y_face - out * 0.01, out), ARM_X0, ARM_X1)

    # honeycomb vent through the top, clear of the latch arms and the flaps
    m -= honeycomb(*LID_VENT_C, Z_CEIL - 1, Z_TOP + 1)

    # button flaps: U-shaped slot, hinge toward the back, plunger under the
    # free end
    for label, (bx, by) in BUTTONS.items():
        fx0, fx1 = flap_box(bx)
        fy0, fy1 = by - FLAP_W / 2, by + FLAP_W / 2
        outer = box(fx0 - FLAP_SLOT, fy0 - FLAP_SLOT, Z_CEIL - 1, fx1, fy1 + FLAP_SLOT, Z_TOP + 1)
        inner = box(fx0, fy0, Z_CEIL - 2, fx1 + 1, fy1, Z_TOP + 2)
        m -= outer - inner
        # thin the flap from the inside so it bends: about 3 N per mm at the
        # plunger, against about 20 N for the full 1.4 mm lid thickness
        m -= box(fx0 - 0.01, fy0 - 0.01, Z_CEIL - 1, fx1, fy1 + 0.01, Z_TOP - FLAP_T)
        m += cyl(bx, by, Z_PCB_TOP + BTN_H + BTN_GAP, Z_TOP - FLAP_T + 0.01, PLUNGER_D)
        # letter on the lid beside the flap, toward the middle, readable from
        # above with the USB end pointing away from you
        ly = by + (1 if by < Y_MID else -1) * (FLAP_W / 2 + FLAP_SLOT + 1.6)
        m -= text_solid(label, LABEL_SIZE, LABEL_DEPTH + 0.01).rotate([0, 0, 90]) \
            .translate([bx + 0.4, ly, Z_TOP - LABEL_DEPTH])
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
