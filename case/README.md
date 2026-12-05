# Case for the XIAO ESP32-S3

A two-part snap-fit case, 23.9 × 21.5 × 8.4 mm. The lid has two flexible
flaps marked **B** (BOOT) and **R** (RESET). Each flap has a plunger
underneath that presses the button on the board.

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
  small), PLA or PETG.
- Use the textured PEI plate if you have one. The lid's top face prints on
  the plate, so its texture becomes the case's top surface.
- Optional: a light colour lets the orange LED show through the 1.4 mm top.

## Assembly

1. Drop the board in with the USB-C end into the notch in the front wall.
   The board rests on a ledge around its edge.
2. If you use the external antenna, lead the cable out through one of the two
   slots in the back wall.
3. Press the lid on, with the B/R end over the USB-C end, until the side bumps
   click into their grooves. To open it, pry at the back edge.

With the USB-C end pointing away from you, B is on the left and R is on the
right. To flash the board, hold B while you plug it in (`make flash` in the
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
| the board is loose or tight | `CLR`, `PCB_T` |
| the lid is too loose or too tight | `SNAP`, `LIP_CLR` |
| the USB-C plug doesn't seat fully | `USB_OVERHANG` (sets the front wall thickness) |
