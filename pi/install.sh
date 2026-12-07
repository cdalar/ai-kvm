#!/bin/sh
# Sets up a Raspberry Pi 4 (Raspberry Pi OS) as an ai-kvm device:
#   - the USB-C port becomes a keyboard + absolute mouse for the target
#   - ai_hid_pi.py serves the same HTTP API as the XIAO firmware, on port 80
#   - an API token is created in /etc/ai-hid/token, and copied into
#     ~/.config/ai-kvm/env for the MCP server, which runs on the Pi too
#
# Run from a checkout of the repository, as your normal user with sudo:
#   sudo pi/install.sh
# Then reboot once, so the USB-C port switches to device mode.
set -eu

[ "$(id -u)" -eq 0 ] || { echo "run it with sudo: sudo $0" >&2; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
user=${SUDO_USER:-}
[ -n "$user" ] && [ "$user" != root ] || { echo "run it with sudo from your normal user, not as root" >&2; exit 1; }
home=$(getent passwd "$user" | cut -d: -f6)

if ! grep -q "Raspberry Pi 4" /proc/device-tree/model 2>/dev/null; then
    echo "warning: this is not a Raspberry Pi 4 ($(tr -d '\0' < /proc/device-tree/model 2>/dev/null || echo unknown))" >&2
fi

# 1. USB-C port in device (peripheral) mode
cfg=/boot/firmware/config.txt
[ -f "$cfg" ] || cfg=/boot/config.txt
reboot_needed=no
# Look for this exact line: Raspberry Pi OS ships dtoverlay=dwc2,dr_mode=host
# under [cm5], which does not apply to a Pi 4.
if ! grep -q '^dtoverlay=dwc2,dr_mode=peripheral' "$cfg"; then
    printf '\n[all]\n# ai-kvm: USB-C port as a USB device (keyboard + mouse for the target)\ndtoverlay=dwc2,dr_mode=peripheral\n' >> "$cfg"
    reboot_needed=yes
fi
grep -qx libcomposite /etc/modules || echo libcomposite >> /etc/modules

# 2. Programs and services
install -d /usr/local/lib/ai-hid
install -m 0755 "$here/ai_hid_pi.py" /usr/local/lib/ai-hid/ai_hid_pi.py
install -m 0644 "$here/../web/index.html" /usr/local/lib/ai-hid/index.html
install -m 0755 "$here/ai-hid-gadget.sh" /usr/local/sbin/ai-hid-gadget
install -m 0644 "$here/ai-hid-gadget.service" "$here/ai-hid.service" /etc/systemd/system/

# 3. API token
install -d -m 0700 /etc/ai-hid
if [ ! -s /etc/ai-hid/token ]; then
    (umask 077; python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > /etc/ai-hid/token)
fi
token=$(cat /etc/ai-hid/token)

# 3b. HTTPS certificate. Self-signed unless you put one from
# scripts/make-cert.sh in /etc/ai-hid/tls/ (then browsers trust it).
install -d -m 0700 /etc/ai-hid/tls
if [ ! -s /etc/ai-hid/tls/cert.pem ] || [ ! -s /etc/ai-hid/tls/key.pem ]; then
    host=$(hostname)
    san="DNS:$host.local,DNS:$host"
    for ip in $(hostname -I 2>/dev/null); do
        case "$ip" in *:*) ;; *) san="$san,IP:$ip" ;; esac
    done
    (umask 077; openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
        -keyout /etc/ai-hid/tls/key.pem -out /etc/ai-hid/tls/cert.pem -days 825 \
        -subj "/CN=$host.local" -addext "subjectAltName=$san" \
        -addext "extendedKeyUsage=serverAuth" 2>/dev/null)
    echo "made a self-signed HTTPS certificate for $san (browsers will warn; see pi/README.md)"
fi

# 4. Settings for the MCP server and the local agent, which run on the Pi
envdir="$home/.config/ai-kvm"
install -d -m 0700 -o "$user" -g "$(id -gn "$user")" "$envdir"
if grep -q '^AI_HID_TOKEN=.' "$envdir/env" 2>/dev/null; then
    echo "kept the existing $envdir/env; make sure it has AI_HID_URL=http://127.0.0.1 and the token from /etc/ai-hid/token"
else
    (umask 077; printf 'AI_HID_URL=http://127.0.0.1\nAI_HID_TOKEN=%s\n' "$token" > "$envdir/env")
    chown "$user:$(id -gn "$user")" "$envdir/env"
fi
usermod -aG video "$user"   # read the capture card

# Write everything to the SD card now: if the power is cut soon after (for
# example while moving the Pi to the target's USB port), files still only in
# the page cache come back empty.
sync

systemctl daemon-reload
systemctl enable ai-hid-gadget.service ai-hid.service >/dev/null
if [ "$reboot_needed" = yes ]; then
    echo "Done. Reboot once (sudo reboot): the USB-C port switches to device mode."
    echo "Shut down with 'sudo poweroff' before you unplug the power."
    echo "From then on, power the Pi through a USB-C power/data splitter (see pi/README.md)."
else
    systemctl restart ai-hid-gadget.service ai-hid.service
    echo "Done. Services restarted."
fi
echo "API token (also in $envdir/env): $token"
