#!/bin/bash
# Makes the Raspberry Pi 4's USB-C port a USB keyboard, an absolute mouse and a
# small relative mouse (for the jiggle)
# (a Linux HID gadget through configfs).
#
#   ai-hid-gadget.sh up     create the gadget and attach it to the USB port
#   ai-hid-gadget.sh down   detach and remove it
#
# Needs `dtoverlay=dwc2,dr_mode=peripheral` in config.txt (install.sh adds it).
# The report formats must match the Hid class in ai_hid_pi.py.
set -euo pipefail

G=/sys/kernel/config/usb_gadget/g1

USB_VID=0x1c4f            # a common budget keyboard chip
USB_PID=0x0002
USB_MANUFACTURER="USB"
USB_PRODUCT="USB Keyboard"
# shellcheck disable=SC1091
[ -r /etc/default/ai-hid-gadget ] && . /etc/default/ai-hid-gadget

# Boot keyboard: 1 byte modifiers, 1 reserved, 6 key usages (0..255, so F13-F24
# work); 5 LED bits out.
KBD_DESC='\x05\x01\x09\x06\xa1\x01\x05\x07\x19\xe0\x29\xe7\x15\x00\x25\x01\x75\x01\x95\x08\x81\x02\x95\x01\x75\x08\x81\x03\x95\x05\x75\x01\x05\x08\x19\x01\x29\x05\x91\x02\x95\x01\x75\x03\x91\x03\x95\x06\x75\x08\x15\x00\x26\xff\x00\x05\x07\x19\x00\x2a\xff\x00\x81\x00\xc0'

# Absolute mouse: 3 buttons + 5 pad bits, X and Y 0..32767 (16-bit),
# wheel -127..127, horizontal pan (AC Pan) -127..127. 7 bytes.
MOUSE_DESC='\x05\x01\x09\x02\xa1\x01\x09\x01\xa1\x00\x05\x09\x19\x01\x29\x03\x15\x00\x25\x01\x95\x03\x75\x01\x81\x02\x95\x01\x75\x05\x81\x03\x05\x01\x09\x30\x09\x31\x16\x00\x00\x26\xff\x7f\x75\x10\x95\x02\x81\x02\x09\x38\x15\x81\x25\x7f\x75\x08\x95\x01\x81\x06\x05\x0c\x0a\x38\x02\x15\x81\x25\x7f\x75\x08\x95\x01\x81\x06\xc0\xc0'
# Relative mouse, used only to nudge the pointer for the jiggle: 3 buttons,
# X, Y and wheel as signed bytes (4-byte reports).
REL_DESC='\x05\x01\x09\x02\xa1\x01\x09\x01\xa1\x00\x05\x09\x19\x01\x29\x03\x15\x00\x25\x01\x95\x03\x75\x01\x81\x02\x95\x01\x75\x05\x81\x03\x05\x01\x09\x30\x09\x31\x09\x38\x15\x81\x25\x7f\x75\x08\x95\x03\x81\x06\xc0\xc0'

# configfs keeps only the last write() to report_desc, and printf splits its
# output at the 0x0a byte in the mouse descriptor. dd collects the whole
# descriptor first and writes it in one go.
write_desc() {
    printf %b "$2" | dd of="$1" bs=4096 iflag=fullblock status=none
}

down() {
    [ "${1:-}" = old ] || down_old
    [ -d "$G" ] || return 0
    echo "" > "$G/UDC" 2>/dev/null || true
    rm -f "$G"/configs/c.1/hid.usb0 "$G"/configs/c.1/hid.usb1 "$G"/configs/c.1/hid.usb2
    rmdir "$G"/configs/c.1/strings/0x409 "$G"/configs/c.1 2>/dev/null || true
    rmdir "$G"/functions/hid.usb0 "$G"/functions/hid.usb1 "$G"/functions/hid.usb2 2>/dev/null || true
    rmdir "$G"/strings/0x409 "$G" 2>/dev/null || true
}

down_old() {  # the gadget's name in earlier versions
    local keep=$G
    G=/sys/kernel/config/usb_gadget/ai_hid
    down old
    G=$keep
}

up() {
    modprobe libcomposite
    mountpoint -q /sys/kernel/config || mount -t configfs none /sys/kernel/config
    down
    mkdir -p "$G"
    cd "$G"
    # Identify as a plain USB keyboard. Override any of these in
    # /etc/default/ai-hid-gadget (USB_VID, USB_PID, USB_MANUFACTURER, USB_PRODUCT).
    echo "$USB_VID" > idVendor
    echo "$USB_PID" > idProduct
    echo 0x0110 > bcdDevice
    echo 0x0200 > bcdUSB
    mkdir -p strings/0x409
    echo "$USB_MANUFACTURER" > strings/0x409/manufacturer
    echo "$USB_PRODUCT" > strings/0x409/product
    # no serial number and no configuration name, like most cheap keyboards

    mkdir -p functions/hid.usb0
    echo 1 > functions/hid.usb0/protocol      # keyboard
    echo 1 > functions/hid.usb0/subclass      # boot interface
    echo 8 > functions/hid.usb0/report_length
    write_desc functions/hid.usb0/report_desc "$KBD_DESC"

    mkdir -p functions/hid.usb1
    echo 0 > functions/hid.usb1/protocol      # not a boot mouse: it is absolute
    echo 0 > functions/hid.usb1/subclass
    echo 7 > functions/hid.usb1/report_length
    write_desc functions/hid.usb1/report_desc "$MOUSE_DESC"

    mkdir -p functions/hid.usb2
    echo 0 > functions/hid.usb2/protocol      # relative mouse, jiggle only
    echo 0 > functions/hid.usb2/subclass
    echo 4 > functions/hid.usb2/report_length
    write_desc functions/hid.usb2/report_desc "$REL_DESC"

    mkdir -p configs/c.1
    echo 100 > configs/c.1/MaxPower
    ln -s functions/hid.usb0 configs/c.1/
    ln -s functions/hid.usb1 configs/c.1/
    ln -s functions/hid.usb2 configs/c.1/

    udc=$(ls /sys/class/udc 2>/dev/null | head -n1 || true)
    if [ -z "$udc" ]; then
        echo "no USB device controller: is dtoverlay=dwc2,dr_mode=peripheral in config.txt? (reboot after adding it)" >&2
        exit 1
    fi
    for f in hid.usb0:$KBD_DESC hid.usb1:$MOUSE_DESC hid.usb2:$REL_DESC; do
        want=$(printf %b "${f#*:}" | wc -c)
        got=$(wc -c < "functions/${f%%:*}/report_desc")
        [ "$want" -eq "$got" ] || { echo "${f%%:*}: report descriptor is $got bytes, expected $want" >&2; exit 1; }
    done
    echo "$udc" > UDC
}

case "${1:-}" in
    up) up ;;
    down) down ;;
    *) echo "usage: $0 up|down" >&2; exit 2 ;;
esac
