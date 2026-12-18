#!/bin/sh
# Flash a Nura tester release from its folder: run it there, then put the
# tablet in fastboot (Volume Down + Power). Erases the userdata partition.
set -e
F=${FASTBOOT:-fastboot}
sha256sum -c SHA256SUMS
echo "Waiting for a device in fastboot..."
$F wait-for-device 2>/dev/null || until $F devices | grep -q fastboot; do sleep 1; done
$F flash boot_b nura-boot.img
$F flash userdata nura-rootfs.img
$F --set-active=b
$F reboot
