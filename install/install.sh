#!/bin/sh
# Runs on the tablet: install the packages in /newroot (tmpfs) natively,
# so every install script runs, then set up a user and a serial shell.
R=/newroot
# $1: the PC's UTC time, "YYYY-mm-dd HH:MM:SS" (there is no clock driver yet)
[ -n "$1" ] && date -u -s "$1" >/dev/null
cd $R || exit 1
mkdir -p dev proc sys tmp run
mount -t proc proc proc
mount -t sysfs sysfs sys
mount -o bind /dev dev
./apk.static --root $R --arch aarch64 --initdb --no-network \
	--cache-dir $R/etc/apk/cache add $(cat pkgs.txt) > apk.log 2>&1
echo "apk exit $?"; tail -3 apk.log
rm -f pkgs.txt

# Files that replace packaged ones, after apk so
# that the packages do not overwrite them
[ -d overlay ] && cp -a overlay/. . && rm -rf overlay
chroot $R rc-update add ruan-power-profile default >/dev/null 2>&1
chroot $R rc-update add ruan-dsp default >/dev/null 2>&1
chroot $R rc-update add ruan-sensors default >/dev/null 2>&1
chroot $R rc-update add ruan-log default >/dev/null 2>&1
chroot $R rc-update add ruan-charger default >/dev/null 2>&1
chroot $R rc-update add ruan-fastcharge default >/dev/null 2>&1
chroot $R rc-update add ruan-sensors-ready default >/dev/null 2>&1
# nothing else marks the slot good: ABL counts boots down and then refuses it
chroot $R rc-update add ruan-slot-ok default >/dev/null 2>&1
chroot $R rc-update add ruan-usb-handover default >/dev/null 2>&1
chroot $R rc-update add ruan-rtc boot >/dev/null 2>&1
# openrc already has a real swap service; the alias makes every rc call warn
sed -i 's/^\tprovide swap$/\t# provide swap: clashes with the openrc swap service/' $R/etc/init.d/postmarketos-zram-swap
# NetworkManager and BlueZ keep the radio state; the rfkill service
# restores a stale copy after any unclean reboot (airplane mode on boot)
chroot $R rc-update del rfkill default >/dev/null 2>&1
echo "Nura boots its own kernel image; skip the mkinitfs apk trigger" > $R/in-pmbootstrap
ln -sf /usr/share/zoneinfo/Asia/Kolkata $R/etc/localtime
echo Asia/Kolkata > $R/etc/timezone

# Shell on the USB serial port, as in the test initramfs
echo 'ttyGS0::respawn:/sbin/getty -n -l /bin/sh 115200 ttyGS0' >> etc/inittab
echo ruan > etc/hostname
# Phone-style numeric password, as postmarketOS uses by default
chroot $R /bin/sh -c 'adduser -D -s /bin/sh user && echo user:147147 | chpasswd
	for g in wheel video input audio netdev plugdev feedbackd; do addgroup user $g 2>/dev/null; done'
# PipeWire for the cameras (libcamera). PulseAudio keeps the audio:
# pulseaudio-wireplumber turns WirePlumber's audio and Bluetooth off.
mkdir -p home/user/.config/rc/runlevels/default
for s in pipewire wireplumber; do
	ln -sf /etc/user/init.d/$s home/user/.config/rc/runlevels/default/$s
done
chroot $R chown -R user:user /home/user/.config

# Plasma Mobile, logged in by tinydm at boot; the lock screen comes up
# first, so the PIN is still asked for
chroot $R tinydm-set-session -f -s /usr/share/wayland-sessions/plasma-mobile.desktop >/dev/null
chroot $R rc-update add tinydm default >/dev/null 2>&1
chroot $R rc-update add rtkit default >/dev/null 2>&1
chroot $R rc-update add 81voltd default >/dev/null 2>&1
chroot $R rc-update add voicecalld default >/dev/null 2>&1
# Plasma reads the orientation sensor once at start (auto-rotate tile)
printf '\n# Plasma reads the orientation sensor once at start (auto-rotate tile)\nrc_after="iio-sensor-proxy ruan-sensors-ready"\n' >> etc/conf.d/tinydm
printf '[Daemon]\nLockOnStart=true\n' > etc/xdg/kscreenlockerrc
printf '#!/bin/sh\n# Firefox and a few other GTK apps need Wayland picked explicitly\nexport GDK_BACKEND=wayland\nexport SDL_VIDEODRIVER=wayland\n' > etc/profile.d/ruan-wayland-apps.sh
# KWin output setup: 60 Hz saves about 0.7 W with the screen on
mkdir -p home/user/.config
mv etc/skel-ruan/kwinoutputconfig.json home/user/.config/ && rmdir etc/skel-ruan
chroot $R chown -R user:user /home/user/.config
# Accounts made with the clock at 1970 count as expired; date them today
d=$(( $(date +%s) / 86400 ))
sed -i "s/^\([^:]*\):\([^:]*\):0:/\1:\2:$d:/" etc/shadow
# Firmware that came in the initramfs (touch, GPU)
mkdir -p lib/firmware; cp -a /lib/firmware/. lib/firmware/
# DSP and Wi-Fi firmware from the stock NON-HLOS image (shipped in the archive)
[ -d firmware ] && cp -a firmware/. lib/firmware/ && rm -rf firmware
# The DSPs boot once their firmware is reachable, i.e. from the real root
mkdir -p etc/local.d
rm -f rproc.start
mv time.start etc/local.d/00-ruan-time.start
mv time.stop etc/local.d/ruan-time.stop
mv modem.start etc/local.d/ruan-modem.start
mv modem.stop etc/local.d/ruan-modem.stop
mv cpuinfo.start etc/local.d/ruan-cpuinfo.start
# Packages that are not in the main set (modem helpers)
[ -d extra-apks ] && ./apk.static --root $R --arch aarch64 --no-network add extra-apks/*.apk >> apk.log 2>&1; rm -rf extra-apks apk.static
# Bluetooth address (the vendor one lives in a partition we do not read)
install -m755 bt-addr.py usr/local/bin/ruan-bt-addr && rm bt-addr.py
printf '#!/bin/sh\n/usr/local/bin/ruan-bt-addr >/dev/null 2>&1 &\n' > etc/local.d/ruan-bt.start
chmod 755 etc/local.d/*.start etc/local.d/*.stop
chroot $R rc-update add local default >/dev/null 2>&1
mkdir -p var/lib && echo $(( $(date +%s) - $(cat /sys/class/rtc/rtc0/since_epoch 2>/dev/null || date +%s) )) > var/lib/ruan-rtc-offset
# Optional developer key for root over the USB network: put your public
# key in ruan_key.pub next to this script
if [ -f ruan_key.pub ]; then
	mkdir -p root/.ssh; cat ruan_key.pub > root/.ssh/authorized_keys; chmod 700 root/.ssh; rm ruan_key.pub
	echo 'PermitRootLogin prohibit-password' > etc/ssh/sshd_config.d/50-ruan-test.conf
fi
echo done
