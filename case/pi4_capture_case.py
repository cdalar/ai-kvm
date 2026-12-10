#!/usr/bin/env python3
"""Two-part case for a Raspberry Pi 4 Model B with a Waveshare HDMI to CSI
Adapter (SKU 19137, TC358743) inside, as one device.

The Pi lies on four posts in the tray. The adapter hangs from four bosses
under the lid, above the left half of the Pi, with its HDMI input in the left
wall (the microSD end). Its ribbon runs to the Pi's camera (CSI) connector.
All the Pi's own ports stay usable: USB-C, both micro-HDMI and audio in the
front wall, USB and Ethernet in the right wall, microSD in the left wall.

The lid clicks onto the tray: a lip hangs inside the front and back walls,
each with a hook in the middle that catches in a wall groove. Honeycomb vents
go through the lid over the adapter and over the right half of the Pi, and
through the floor under the processor.

Writes print-ready STLs (already oriented for the bed) next to this file:
  pi4_capture_case_bottom.stl  - tray, print as is (floor on the bed)
  pi4_capture_case_lid.stl     - lid, printed top face down (flat, no supports)

Needs: pip install manifold3d==3.3.2 numpy matplotlib

Coordinates: the Pi's PCB corner at the USB-C/microSD end is the origin, X runs
along the board toward USB/Ethernet, Y from the port edge (USB-C, micro-HDMI)
toward the GPIO header, Z up.

Pi dimensions follow the Raspberry Pi 4 mechanical drawing; the adapter's
outline and holes follow Waveshare's outline drawing. Connector heights and
positions on the adapter were read from photos: check them with calipers
before a final print.
"""
import sys
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, JoinType, Manifold, OpType

from xiao_case import box, cyl, prism_yz, rrect, write_stl

# --- Raspberry Pi 4 Model B (mechanical drawing) ---------------------------
PI_L, PI_W, PI_T = 85.0, 56.0, 1.4
PI_HOLES = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]
STANDOFF = 3.0        # PCB underside above the floor (microSD socket is below)
POST_D = 6.0
PILOT_D = 2.2         # for M2.5 self-tapping screws (M2.5 x 6)
# front edge (Y = 0): centers along X, and height of the connector's center
# above the PCB top
USBC_X, USBC_W, USBC_H = 11.2, 12.0, 7.0          # opening for the plug body
UHDMI_X = (26.0, 39.5)
UHDMI_W, UHDMI_H = 10.5, 7.5
AUDIO_X, AUDIO_D, AUDIO_Z = 53.5, 7.5, 3.0
FRONT_PORT_Z = 1.6
FRONT_OVERHANG = 1.2  # how far USB-C sticks out past the PCB edge
# right edge (X = 85): USB pairs and Ethernet, centers along Y
USB_Y, USB_W, USB_H = (9.0, 27.0), 15.6, 16.0   # W clears the jacks' front flanges
ETH_Y, ETH_W, ETH_H = 45.75, 17.0, 13.8
RIGHT_OVERHANG = 2.2  # how far the jacks stick out past the PCB edge
# microSD card, under the PCB at the left edge
SD_Y, SD_W = 28.0, 15.0
SD_OVERHANG = 2.5
# processor, for the floor vents
SOC_C = (25.75, 32.5)

# --- Waveshare HDMI to CSI Adapter (outline drawing) ----------------------
AD_L, AD_W, AD_T = 45.0, 30.0, 1.6
AD_HOLES = [(3.5, 3.5), (33.5, 3.5), (3.5, 26.5), (33.5, 26.5)]   # 2.65 mm
# full-size HDMI receptacle on top, at the left short edge (from photos)
AD_HDMI_Y0, AD_HDMI_Y1 = 7.4, 23.6
AD_HDMI_H = 6.2       # receptacle height above the adapter's PCB
AD_HDMI_OVERHANG = 1.5
AD_BOTTOM_PARTS = 1.5  # tallest part under the adapter
AD_GAP = 11.0         # adapter underside above the Pi's PCB top: room for the
                      # CSI connector, the ribbon's bend and a low heatsink
AD_Y0 = 14.0          # adapter edge from the Pi's front edge, along Y
BOSS_D = 4.6

# --- Case -------------------------------------------------------------------
WALL = 2.0
FLOOR = 2.0
TOP = 2.0
R_CORNER = 3.0
SD_GAP = 3.0          # Pi's left edge to the left wall (room for the card)
BACK_GAP = 1.0
RIGHT_GAP = 0.3
RIGHT_WALL = 1.2      # thin, so the USB and Ethernet jacks stick out past it
LIP_T = 1.2           # lid lip inside the front and back walls
LIP_H = 5.0
LIP_GAP = 0.2
HOOK_W = 20.0         # hook length along the wall, in the middle
ENGAGE = 0.5          # hook depth into the wall groove
PRY_W, PRY_D, PRY_H = 6.0, 1.0, 1.0
HEX_F, HEX_WALL = 3.0, 1.0
VENT_CHANNEL = 0.8    # air channels under the floor vents

# --- Derived layout ---------------------------------------------------------
IX0, IX1 = -SD_GAP, PI_L + RIGHT_GAP
IY0, IY1 = -(FRONT_OVERHANG + 0.3), PI_W + BACK_GAP
OX0, OX1, OY0, OY1 = IX0 - WALL, IX1 + RIGHT_WALL, IY0 - WALL, IY1 + WALL
Z_PI_BOT = FLOOR + STANDOFF
Z_PI_TOP = Z_PI_BOT + PI_T
AD_X0 = IX0 + 0.3 + AD_HDMI_OVERHANG    # HDMI face 0.3 mm inside the wall
Z_AD_BOT = Z_PI_TOP + AD_GAP
Z_AD_TOP = Z_AD_BOT + AD_T
Z_CEIL = max(Z_PI_TOP + USB_H + 1.0, Z_AD_TOP + AD_HDMI_H + 0.6)
Z_TOP = Z_CEIL + TOP
HDMI_Y = AD_Y0 + (AD_HDMI_Y0 + AD_HDMI_Y1) / 2
HDMI_Z = Z_AD_TOP + AD_HDMI_H / 2
X_MID = (IX0 + IX1) / 2

assert Z_AD_BOT - AD_BOTTOM_PARTS > Z_PI_TOP + 8.5, "adapter too low over the Pi"

# lid hook profile (distance out from the lip face, Z) and its wall groove
Z_HOOK = Z_CEIL - LIP_H + 0.4
HOOK_OUT = LIP_GAP + ENGAGE
HOOK = [(0, Z_HOOK), (0.1, Z_HOOK), (HOOK_OUT, Z_HOOK + 1.2),
        (HOOK_OUT, Z_HOOK + 1.6), (0, Z_HOOK + 1.6 + HOOK_OUT)]
GROOVE_D = ENGAGE + 0.15
GROOVE = [(-0.01, Z_HOOK - 0.2), (GROOVE_D, Z_HOOK - 0.2),
          (GROOVE_D, Z_HOOK + 1.6 - 0.15), (-0.01, Z_HOOK + 1.6 + ENGAGE + 0.01)]


def stadium_y(xc, zc, w, h, y0, y1):
    """Rounded-end opening through a wall that faces Y."""
    r = h / 2
    cs = CrossSection.square([max(w - h, 1e-3), 1e-3]).translate([-max(w - h, 1e-3) / 2, 0])
    cs = cs.offset(r, JoinType.Round, circular_segments=32)
    # profile X -> world X, profile Y -> world Z, extrusion -> world Y
    return Manifold.extrude(cs, y1 - y0).transform(
        np.array([[1, 0, 0, xc], [0, 0, 1, y0], [0, 1, 0, zc]], dtype=float))


def hex_field(x0, y0, x1, y1, z0, z1, keep_out=()):
    """Honeycomb of hexagonal holes filling a rectangle."""
    r = HEX_F / np.sqrt(3)
    pitch = HEX_F + HEX_WALL
    dy = pitch * np.sqrt(3) / 2
    hexes = []
    row = 0
    y = y0 + r
    while y <= y1 - r:
        x = x0 + HEX_F / 2 + (pitch / 2 if row % 2 else 0)
        while x <= x1 - HEX_F / 2:
            if all((x - kx) ** 2 + (y - ky) ** 2 > kr ** 2 for kx, ky, kr in keep_out):
                hexes.append(Manifold.cylinder(z1 - z0, r, circular_segments=6)
                             .rotate([0, 0, 30]).translate([x, y, z0]))
            x += pitch
        y += dy
        row += 1
    return Manifold.batch_boolean(hexes, OpType.Add)


def bottom():
    m = rrect(OX0, OY0, OX1, OY1, R_CORNER, 0, Z_CEIL) - box(IX0, IY0, FLOOR, IX1, IY1, Z_CEIL + 1)

    # posts for the Pi, with pilot holes for M2.5 self-tapping screws
    for x, y in PI_HOLES:
        m += cyl(x, y, FLOOR - 0.01, Z_PI_BOT, POST_D)
        m -= cyl(x, y, FLOOR - 0.6, Z_PI_BOT + 0.1, PILOT_D)

    # front wall: USB-C, two micro-HDMI, audio
    fy0, fy1 = OY0 - 1, IY0 + 0.1
    zc = Z_PI_TOP + FRONT_PORT_Z
    m -= stadium_y(USBC_X, zc, USBC_W, USBC_H, fy0, fy1)
    for x in UHDMI_X:
        m -= stadium_y(x, zc, UHDMI_W, UHDMI_H, fy0, fy1)
    m -= stadium_y(AUDIO_X, Z_PI_TOP + AUDIO_Z, AUDIO_D, AUDIO_D, fy0, fy1)

    # right wall: two USB stacks and Ethernet. The jacks reach into the wall and
    # their front flanges stick out past the jack bodies, so the opening is
    # open at the top (the lid closes it) and reaches below the PCB top: the Pi
    # drops straight in.
    rx0, rx1 = IX1 - 0.1, OX1 + 1
    # One opening spans all three jacks, with no pillars between them.
    zo0, zo1 = Z_PI_BOT - 0.5, Z_CEIL + 1
    m -= box(rx0, USB_Y[0] - USB_W / 2, zo0, rx1, ETH_Y + ETH_W / 2, zo1)

    # left wall: microSD slot (with a wider recess outside for a fingernail),
    # and the adapter's HDMI input, open at the top: it drops in with the lid
    lx0, lx1 = OX0 - 1, IX0 + 0.1
    m -= box(lx0, SD_Y - SD_W / 2, FLOOR, lx1, SD_Y + SD_W / 2, Z_PI_BOT + 0.8)
    m -= box(lx0, SD_Y - SD_W / 2 - 2, FLOOR, OX0 + WALL / 2, SD_Y + SD_W / 2 + 2, Z_PI_BOT + 2.5)
    m -= box(lx0, HDMI_Y - 11.0, HDMI_Z - 6.0, lx1, HDMI_Y + 11.0, Z_CEIL + 1)

    # grooves for the lid hooks, and pry notches over them on the outside
    for y_face, out in ((IY0, -1), (IY1, 1)):
        pts = [(y_face + out * d, z) for d, z in GROOVE]
        m -= prism_yz(pts, X_MID - HOOK_W / 2 - 0.4, X_MID + HOOK_W / 2 + 0.4)
    for y0, y1 in ((OY0 - 1, OY0 + PRY_D), (OY1 - PRY_D, OY1 + 1)):
        m -= box(X_MID - PRY_W / 2, y0, Z_CEIL - PRY_H, X_MID + PRY_W / 2, y1, Z_CEIL + 1)

    # floor vents under the processor, with channels underneath that run out
    # the front and back so air gets in with the case flat on a table
    sx, sy = SOC_C
    vents = hex_field(sx - 14, sy - 12, sx + 14, sy + 12, -1, FLOOR + 0.1)
    m -= vents
    for x in np.arange(sx - 12, sx + 12.1, 6.0):
        m -= box(x - 0.8, OY0 - 1, -1, x + 0.8, OY1 + 1, VENT_CHANNEL)
    return m


def lid():
    m = rrect(OX0, OY0, OX1, OY1, R_CORNER, Z_CEIL, Z_TOP)

    # lip inside the front and back walls, with a hook in the middle
    for y_face, out in ((IY0 + LIP_GAP, -1), (IY1 - LIP_GAP, 1)):
        ys = sorted((y_face, y_face - out * LIP_T))
        m += box(IX0 + 1.0, ys[0], Z_CEIL - LIP_H, IX1 - 1.0, ys[1], Z_CEIL + 0.01)
        pts = [(y_face - out * 0.01 + out * d, z) for d, z in HOOK]
        m += prism_yz(pts, X_MID - HOOK_W / 2, X_MID + HOOK_W / 2)
    # short locating tabs inside the side walls, clear of the HDMI notch and
    # above the jacks
    tab_h = Z_CEIL - (Z_PI_TOP + USB_H + 0.6)
    for x0, x1 in ((IX0 + LIP_GAP, IX0 + LIP_GAP + LIP_T), (IX1 - LIP_GAP - LIP_T, IX1 - LIP_GAP)):
        for y0, y1 in ((IY0 + 4, HDMI_Y - 12.5), (HDMI_Y + 12.5, IY1 - 4)):
            m += box(x0, y0, Z_CEIL - tab_h, x1, y1, Z_CEIL + 0.01)

    # bosses the adapter screws onto, from underneath (M2.5 self-tapping)
    bosses = [(AD_X0 + hx, AD_Y0 + hy) for hx, hy in AD_HOLES]
    for x, y in bosses:
        m += cyl(x, y, Z_AD_TOP, Z_CEIL + 0.01, BOSS_D)
        m -= cyl(x, y, Z_AD_TOP - 0.1, Z_CEIL + TOP - 0.8, PILOT_D)

    # vents over the adapter (between its bosses) and over the right half
    keep = [(x, y, BOSS_D / 2 + 1.2) for x, y in bosses]
    v1 = hex_field(AD_X0 + 7, AD_Y0 + 3, AD_X0 + AD_L - 14, AD_Y0 + AD_W - 3,
                      Z_CEIL - 1, Z_TOP + 1, keep)
    v2 = hex_field(AD_X0 + AD_L + 2, IY0 + 6, IX1 - 6, IY1 - 6, Z_CEIL - 1, Z_TOP + 1)
    return m - v1 - v2


def main():
    out = Path(__file__).resolve().parent
    b, l = bottom(), lid()
    for name, m in (("bottom", b), ("lid", l)):
        if m.status().name != "NoError" or m.is_empty():
            sys.exit(f"{name}: bad geometry ({m.status()})")
    lid_print = l.rotate([180, 0, 0])
    lid_print = lid_print.translate([0, 0, -lid_print.bounding_box()[2]])
    write_stl(b, out / "pi4_capture_case_bottom.stl")
    write_stl(lid_print, out / "pi4_capture_case_lid.stl")
    write_stl(b + l, out / "pi4_capture_case_assembled_preview.stl")
    bb = b.bounding_box()
    print(f"outside: {bb[3]-bb[0]:.1f} x {bb[4]-bb[1]:.1f} x {Z_TOP:.1f} mm")


if __name__ == "__main__":
    main()
