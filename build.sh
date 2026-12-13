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
  --bootappend-live "boot=live components quiet splash username=kaua hostname=kauaos locales=pt_BR.UTF-8 keyboard-layouts=br keyboard-model=abnt2 timezone=America/Sao_Paulo" \
  --iso-application "KauaOS" --iso-volume "KAUAOS" --iso-publisher "Kaua Henrique"
# menu de boot entra sozinho em 5 segundos (melhor esforco: nunca derruba o build)
set +e
if [ -d /usr/share/live/build/bootloaders ]; then
  cp -r /usr/share/live/build/bootloaders config/bootloaders
  sed -i 's/^timeout .*/timeout 50/' config/bootloaders/isolinux/isolinux.cfg
  grep -rl 'set timeout' config/bootloaders | xargs -r sed -i 's/set timeout=.*/set timeout=5/'
  grep -rn 'timeout' config/bootloaders | head -5
fi
set -e
cat > config/package-lists/kauaos.list.chroot <<'PK'
xorg lightdm openbox chromium network-manager network-manager-gnome sudo python3 plymouth
calamares calamares-settings-debian alsa-utils pulseaudio pulseaudio-utils xdg-utils
fonts-noto-color-emoji fonts-noto-core firmware-linux-free firmware-misc-nonfree
firmware-iwlwifi firmware-realtek firmware-atheros firmware-brcm80211 firmware-amd-graphics firmware-sof-signed
cryptsetup rsync exfatprogs ntfs-3g util-linux e2fsprogs x11-xserver-utils
locales console-setup keyboard-configuration
PK
I=config/includes.chroot
mkdir -p $I/etc/skel/Documentos $I/etc/skel/Downloads $I/etc/skel/Imagens $I/etc/skel/Desktop
printf 'Bem-vindo ao KauaOS!\n\nEste e o modo Live: nada muda no disco ate voce instalar.\n' > $I/etc/skel/Documentos/bem-vindo.txt
mkdir -p $I/etc/chromium/policies/managed
printf '{"TranslateEnabled": false, "PasswordManagerEnabled": false, "DefaultBrowserSettingEnabled": false}\n' > $I/etc/chromium/policies/managed/kauaos.json
mkdir -p $I/usr/share/kauaos $I/usr/local/bin $I/etc/skel/.config/openbox $I/etc/lightdm/lightdm.conf.d
cp "$SRC/index.html" $I/usr/share/kauaos/index.html
cp "$SRC/entrada.html" $I/usr/share/kauaos/entrada.html
cp "$SRC/kauaos-helper.py" $I/usr/local/bin/kauaos-helper && chmod 755 $I/usr/local/bin/kauaos-helper
cat > $I/etc/lightdm/lightdm.conf.d/50-kauaos.conf <<'LD'
[Seat:*]
autologin-user=kaua
autologin-session=openbox
user-session=openbox
LD
cat > $I/etc/skel/.config/openbox/autostart <<'AS'
xset s off -dpms s noblank &
/usr/local/bin/kauaos-helper &
python3 -c 'import socket,time
for _ in range(60):
    try:
        socket.create_connection(("127.0.0.1",8765),1).close(); break
    except OSError:
        time.sleep(0.5)'
chromium --user-data-dir=/tmp/kos-entrada --password-store=basic --lang=pt-BR --disable-features=Translate --no-first-run --no-default-browser-check --disable-infobars --start-maximized --app=http://127.0.0.1:8765/entrada &
AS
lb build
ISO=$(ls -1 *.iso | head -1)
mv -f "$ISO" "$SRC/KauaOS.iso"
echo "Pronto: $SRC/KauaOS.iso ($(du -h "$SRC/KauaOS.iso" | cut -f1))"
