#!/usr/bin/env bash
# Gera a ISO do KauãOS (Debian 12 Live + Calamares). Rode com: sudo ./build.sh
set -euo pipefail
cd "$(dirname "$0")"; SRC="$PWD"
apt-get update && apt-get install -y live-build debootstrap debian-archive-keyring xorriso
rm -rf work && mkdir work && cd work
D=http://deb.debian.org/debian/
lb config --mode debian --distribution bookworm --architectures amd64 --memtest none \
  --mirror-bootstrap $D --mirror-chroot $D --mirror-binary $D --security false \
  --binary-images iso-hybrid \
  --archive-areas "main contrib non-free-firmware" --debian-installer none \
  --bootappend-live "boot=live components quiet splash username=kaua hostname=kauaos" \
  --iso-application "KauaOS" --iso-volume "KAUAOS" --iso-publisher "Kaua Henrique"
mkdir -p config/archives
echo 'deb http://security.debian.org/debian-security bookworm-security main contrib non-free-firmware' > config/archives/security.list.chroot
cat > config/package-lists/kauaos.list.chroot <<'PK'
xorg lightdm openbox chromium network-manager network-manager-gnome sudo python3 plymouth
calamares calamares-settings-debian alsa-utils pulseaudio pulseaudio-utils xdg-utils fonts-noto-color-emoji fonts-noto-core
firmware-linux-free firmware-misc-nonfree firmware-iwlwifi firmware-realtek firmware-atheros
PK
I=config/includes.chroot
mkdir -p $I/usr/share/kauaos $I/usr/local/bin $I/etc/skel/.config/openbox
cp "$SRC/index.html" $I/usr/share/kauaos/index.html
cp "$SRC/kauaos-helper.py" $I/usr/local/bin/kauaos-helper && chmod +x $I/usr/local/bin/kauaos-helper
cat > $I/etc/skel/.config/openbox/autostart <<'AS'
nm-applet &
/usr/local/bin/kauaos-helper &
sleep 1
chromium --no-first-run --disable-infobars --start-maximized --app=http://127.0.0.1:8765/ &
AS
lb build
mv -f live-image-amd64.hybrid.iso "$SRC/KauaOS.iso"
echo "Pronto: $SRC/KauaOS.iso"
