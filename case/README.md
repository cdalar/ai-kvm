# Case for the XIAO ESP32-S3

A two-part snap-fit case, 23.9 × 24.4 × 8.4 mm. The lid has two flexible
flaps for the BOOT and RESET buttons, with **B** and **R** carved into the lid
beside them. Each flap is 0.6 mm thick so it gives under a finger, and a
plunger underneath presses the button on the board. You should feel the
button's click.

The lid clicks shut with no glue. Two latch arms, one on each long side,
reach down beside the board almost to the floor. Their hooks catch 0.45 mm
deep in grooves in the side walls. Two honeycomb vents, each seven
hexagonal holes, go through the lid top behind the buttons and through the
floor under the board. Shallow channels under the floor let air reach the
floor vent even when the case lies flat on a table. All the vents print without supports.

| File | What it is |
| --- | --- |
| `xiao_case_bottom.stl` | tray, already oriented for printing |
| `xiao_case_lid.stl` | lid, already flipped top face down for printing |
| `xiao_case_assembled_preview.stl` | both parts assembled, to look at only; don't print it |
| `xiao_case.py` | the generator; all dimensions are parameters at the top |

## Printing (Bambu Lab A1 mini)

- Load both STLs onto one plate. They need no supports in the orientation
  they come in.
- 0.4 mm nozzle, 0.12 or 0.16 mm layer height (the walls and letters are
  small). PETG suits the latch arms best, since it bends further without
  cracking. PLA works too.
- Use the textured PEI plate if you have one. The lid's top face prints on
  the plate, so its texture becomes the case's top surface.
- Optional: a light colour lets the orange LED show through the 1.4 mm top.

## Assembly

1. Drop the board in with the USB-C end into the notch in the front wall.
   The board rests on a ledge around its edge.
2. If you use the external antenna, click its plug onto the U.FL socket
   (on top, right at the far edge, on the R side) before the board goes in. Turn the
   plug so the cable points at the slot in the long wall right beside it, or
   backwards at the wide slot in the back wall. Stick the flat antenna on the
   outside of the case, away from metal.
3. Press the lid on, with the B/R end over the USB-C end, until both latch
   arms click into their grooves.
4. To open it, put a fingernail or a coin into the notch at the seam on one
   long side and lift. The notch sits right over the latch hook, so the hook
   slips out of its groove. Then tilt the lid to free the other side.

With the USB-C end pointing away from you, R is on the left and B is on the
right, as printed on the board. To flash the board, hold B while you plug it in (`make flash` in the
top-level README).

## If something doesn't fit

The board dimensions come from Seeed's published size (21 × 17.8 mm) and
estimates of where the components sit. Measure your board with calipers
before a final print, or print a test lid first (it takes about 15 minutes).
Edit the parameters at the top of `xiao_case.py`, then regenerate:

```sh
python3 -m venv .venv && .venv/bin/pip install manifold3d numpy matplotlib
.venv/bin/python case/xiao_case.py
```

| Problem | Parameter |
| --- | --- |
| plungers miss the buttons | `BTN_X` (from the USB edge), `BTN_Y` (from the side edge) |
| a button is pressed when the lid is closed, or doesn't click | `BTN_H`, `BTN_GAP` |
| a flap is too stiff or too floppy | `FLAP_T` (flap thickness) |
| the board is loose or tight | `CLR_SIDE` (sides), `CLR` (back), `PCB_T` |
| the lid doesn't click, or is too hard to close | `ENGAGE` (hook depth), `ARM_T` (arm stiffness) |
| the lid rattles or binds in the walls | `ARM_GAP` |
| the pry notch is too small for your nail or tool | `PRY_W`, `PRY_D`, `PRY_H` |
| the USB-C plug doesn't seat fully | `USB_OVERHANG` (sets the front wall thickness) |
