#!/bin/sh
# Build a scrubbed tester rootfs image from the live system.
set -e
O=/var/tmp/rel; I=$O/nura-rootfs.raw; M=/mnt/relimg
mkdir -p $O $M; rm -f $I
command -v resize2fs >/dev/null || { echo "NO resize2fs"; exit 1; }
truncate -s 9G $I
mkfs.ext4 -q -L nura -O ^metadata_csum_seed $I
mount -o loop $I $M
cat > $O/ex <<X
./proc/*
./sys/*
./dev/*
./run/*
./tmp/*
./mnt/*
./media/*
./var/tmp/*
./var/lib/flatpak/*
./var/log/*
./var/cache/apk/*
./etc/apk/cache/*
./apk.log
./var/cache/fwupd/*
./var/lib/bluetooth/*
./var/lib/ruan/*
./var/lib/ruan-sensors/*
./usr/share/qcom/sm7435/Xiaomi/ruan/sensors/registry
./usr/share/qcom/sm7435/Xiaomi/ruan/sensors/sns_reg_version
./usr/share/qcom/sm7435/Xiaomi/ruan/sensors/persist
./usr/share/qcom/sm7435/Xiaomi/ruan/socinfo/*
./usr/local/bin/hexagonrpcd.ro
./var/lib/NetworkManager/*
./var/lib/ModemManager/*
./home/user/*
./home/user/.*
./root/*
./root/.*
./etc/NetworkManager/system-connections/*
./etc/ssh/ssh_host_*
./lost+found
./etc/local.d/zz-ruan-kmsgsave.start
X
cd / && tar -X $O/ex --numeric-owner -cf - . | tar -C $M --numeric-owner -xpf -
# home: a fresh one with the Plasma setup only
H=$M/home/user; mkdir -p $H/.config $H/.local/share
cd /home/user/.config && for f in kdeglobals kdedefaults kwinrc kglobalshortcutsrc plasma-localerc plasma-org.kde.plasma.mobileshell-appletsrc plasmamobilerc plasmarc plasmashellrc qmlkonsolerc powermanagementprofilesrc gtk-3.0 gtk-4.0 fontconfig rc; do [ -e "$f" ] && cp -a "$f" $H/.config/; done
[ -d /home/user/.local/share/konsole ] && cp -a /home/user/.local/share/konsole $H/.local/share/
for d in Desktop Documents Downloads Music Pictures Videos Templates Public; do mkdir -p $H/$d; done
cp -a /home/user/.config/user-dirs.dirs /home/user/.config/user-dirs.locale $H/.config/ 2>/dev/null || true
chown -R 1000:1000 $H; chmod 700 $H
: > $M/etc/machine-id
# testers get no SSH server: the default password is public
rm -f $M/etc/runlevels/default/sshd
mkdir -p $M/root; chmod 700 $M/root
grep -q "^user:" $M/etc/group || echo "user:x:1000:" >> $M/etc/group
echo "user:147147" | chroot $M chpasswd
cat > $M/etc/local.d/00-ruan-resize.start <<X
#!/bin/sh
# First boot: grow the system to fill userdata, then remove this script.
d=\$(blkid -L nura) && resize2fs "\$d" && rm -f "\$0"
X
chmod 755 $M/etc/local.d/00-ruan-resize.start
sync; df -h $M | tail -1
umount $M
e2fsck -fy $I >/dev/null 2>&1 || true
resize2fs -M $I 2>&1 | tail -1
ls -la $I
echo REL_DONE
