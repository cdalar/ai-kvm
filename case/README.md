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
python3 -m venv .venv && .venv/bin/pip install manifold3d==3.3.2 numpy matplotlib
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

# Case for a Raspberry Pi 4 with the HDMI to CSI adapter

One box, 91.5 × 62.5 × 27.8 mm, for a Raspberry Pi 4 Model B and a
[Waveshare HDMI to CSI Adapter](https://www.waveshare.com/wiki/HDMI_to_CSI_Adapter)
(SKU 19137, TC358743): the Pi captures the target's screen through its own
camera port, with no USB capture card.

- The Pi lies on four posts in the tray, held by four M2.5 screws.
- The adapter hangs under the lid on four bosses, above the left half of the
  Pi, held by four M2.5 screws. Its HDMI input comes out of the left wall,
  above the microSD slot.
- Every Pi port stays usable: USB-C, both micro-HDMI and audio in the front
  wall, the USB and Ethernet jacks in the right wall, microSD in the left wall.
- The lid clicks on: a lip inside the front and back walls has a hook in the
  middle that catches in a groove. Honeycomb vents go through the lid, over the
  adapter and over the right half of the Pi, and through the floor under the
  processor, with channels underneath so air gets in with the case flat on a
  table.

| File | What it is |
| --- | --- |
| `pi4_capture_case_bottom.stl` | tray, already oriented for printing |
| `pi4_capture_case_lid.stl` | lid, already flipped top face down for printing |
| `pi4_capture_case_assembled_preview.stl` | both parts assembled, to look at only |
| `pi4_capture_case.py` | the generator; all dimensions are parameters at the top |

Print both parts without supports, 0.2 mm layers, PETG or PLA. The tray's port
openings are short bridges.

## You need

- 8 × M2.5 × 6 mm self-tapping screws (4 for the Pi, 4 for the adapter)
- the adapter's 15-pin camera ribbon (the one Waveshare includes fits)
- optional: a low heatsink on the Pi's processor, at most 8 mm tall

## Assembly

1. Screw the adapter onto the four bosses under the lid, components facing
   away from the lid. The bosses sit near one short edge: the HDMI socket
   faces that edge, into the gap between its two short tabs. Turn the lid
   over on the bench to do it.
2. Plug the ribbon into the adapter first, then into the Pi's camera port
   (between micro-HDMI 1 and the audio jack), metal contacts toward the
   micro-HDMI ports.
3. Lower the Pi straight down onto the posts. The USB and Ethernet jacks drop
   into one wide opening in the right wall, open at the top. Push it
   toward the right wall so the jacks sit flush with the outside, then screw
   it down.
4. Fold the ribbon over the Pi and lower the lid. The adapter's HDMI socket
   drops into the notch in the left wall. Press until both hooks click.
5. To open, put a fingernail or coin into the notch in the middle of the front
   or back edge and lift.

On the Pi, add `dtoverlay=tc358743` to `/boot/firmware/config.txt` and reboot;
the adapter then shows up as `/dev/video0`.

## If something doesn't fit

The Pi's dimensions follow the Raspberry Pi 4 mechanical drawing. The adapter's
outline (45 × 30 mm) and its holes (30 × 23 mm apart, 3.5 mm in from the edges,
2.65 mm across) follow Waveshare's outline drawing. The adapter's HDMI socket
height and position were read from photos: measure them before the final
print.

```sh
uv run --no-project --with manifold3d==3.3.2 --with numpy --with matplotlib python case/pi4_capture_case.py
```

| Problem | Parameter |
| --- | --- |
| the adapter's HDMI socket misses the notch | `AD_HDMI_Y0`, `AD_HDMI_Y1`, `AD_HDMI_H`, `AD_Y0` |
| the adapter touches a heatsink or the ribbon | `AD_GAP` (raises the adapter, and the case with it) |
| a Pi port is off its opening | `USBC_X`, `UHDMI_X`, `AUDIO_X`, `USB_Y`, `ETH_Y`, `FRONT_PORT_Z` |
| the Pi's jacks don't reach through the right wall | `RIGHT_GAP`, `RIGHT_WALL` |
| a jack's front flange catches on the right wall | `USB_W`, `ETH_W` |
| the lid doesn't click, or is too hard to close | `ENGAGE`, `LIP_T` |
| screws are too tight or strip | `PILOT_D` |
