#!/usr/bin/env bash
# Gera a ISO do KauaOS dentro de um container Debian 12 (rodado pelo workflow do GitHub).
# Uso local (Docker): docker run --rm --privileged -v "$PWD":/work -w /work debian:bookworm bash build.sh
set -euo pipefail
cd "$(dirname "$0")"; SRC="$PWD"; W=/tmp/kauaos-work
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y live-build debootstrap squashfs-tools xorriso mtools dosfstools \
  syslinux syslinux-common isolinux grub-efi-amd64-bin grub-pc-bin debian-archive-keyring ca-certificates
rm -rf "$W" && mkdir -p "$W" && cd "$W"
lb config --distribution bookworm --architectures amd64 --binary-images iso-hybrid \
  --bootloaders "syslinux,grub-efi" --debian-installer none --memtest none \
  --archive-areas "main contrib non-free-firmware" \
  --bootappend-live "boot=live components quiet splash username=kaua hostname=kauaos" \
  --iso-application "KauaOS" --iso-volume "KAUAOS" --iso-publisher "Kaua Henrique"
cat > config/package-lists/kauaos.list.chroot <<'PK'
xorg lightdm openbox chromium network-manager network-manager-gnome sudo python3 plymouth
calamares calamares-settings-debian alsa-utils pulseaudio pulseaudio-utils xdg-utils
fonts-noto-color-emoji fonts-noto-core firmware-linux-free firmware-misc-nonfree
firmware-iwlwifi firmware-realtek firmware-atheros
PK
I=config/includes.chroot
mkdir -p $I/usr/share/kauaos $I/usr/local/bin $I/etc/skel/.config/openbox $I/etc/lightdm/lightdm.conf.d
cp "$SRC/index.html" $I/usr/share/kauaos/index.html
cp "$SRC/kauaos-helper.py" $I/usr/local/bin/kauaos-helper && chmod 755 $I/usr/local/bin/kauaos-helper
cat > $I/etc/lightdm/lightdm.conf.d/50-kauaos.conf <<'LD'
[Seat:*]
autologin-user=kaua
autologin-session=openbox
user-session=openbox
LD
cat > $I/etc/skel/.config/openbox/autostart <<'AS'
nm-applet &
/usr/local/bin/kauaos-helper &
sleep 1
chromium --no-first-run --disable-infobars --start-maximized --app=http://127.0.0.1:8765/ &
AS
lb build
ISO=$(ls -1 *.iso | head -1)
mv -f "$ISO" "$SRC/KauaOS.iso"
echo "Pronto: $SRC/KauaOS.iso ($(du -h "$SRC/KauaOS.iso" | cut -f1))"
