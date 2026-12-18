# Nura for the Redmi Pad Pro 5G (ruan)

Nura is mainline Linux with postmarketOS and KDE Plasma Mobile on the
Xiaomi Redmi Pad Pro 5G / POCO Pad 5G (codename ruan, Snapdragon 7s Gen 2,
SM7435).

This repository holds everything that runs on top of the kernel: system
services, udev rules, audio routing, the call audio daemon, sensor setup,
USB handling, configs and the patches made to other projects. The kernel
and device tree live in
[noble6/linux-pmos-ruan](https://github.com/noble6/linux-pmos-ruan),
branch `ruan` (build scripts in its `ruan/` folder).

Tester images and install steps are published as releases. Each release
has a README with the flashing steps and how to go back to Android.

## What works

Display (120 Hz), touch, GPU (OpenGL and Vulkan), Wi-Fi, Bluetooth, all
four speakers and both microphones, 3.5 mm headset with plug detection,
calls (VoLTE) and SMS, mobile data with automatic APN, fast charging,
charging while off, suspend, lid sensor, accelerometer, light sensor and
compass, both cameras with autofocus and flash, microSD, USB host (OTG),
file transfer to a PC (MTP) and USB networking.

## Layout

| Path | What it is |
| --- | --- |
| `overlay/` | Files copied over the installed system |
| `install/` | Installer run on the tablet: package list, first setup, modem and clock start scripts |
| `patches/hexagonrpc/` | hexagonrpcd 0.4.0: lets the ADSP sensor core save its registry (fixes the slow sensor start) |
| `patches/libcamera/` | libcamera 0.8.0: contrast autofocus, AF modes and windows, GPU noise reduction, gain fixes |
| `patches/plasma-camera/` | KDE Camera 26.08.3: tap to focus, flash modes, video size cap |
| `tools/callaudio/` | Builds the voice call profiles from the device's own ACDB |
| `tools/mkrel.sh` | Makes a clean tester root filesystem from a running system |
| `tools/flash-release.sh` | Flashes a tester release with fastboot |
| `tools/sparse-split.py` | Splits a sparse image into parts under a size limit (for 2 GB upload limits) |

### Main pieces in `overlay/`

- `etc/init.d/ruan-dsp`, `ruan-sensors`, `ruan-sensors-ready`: start the
  DSPs and serve the sensor core its configs and calibration (read only
  from the persist partition, never written).
- `usr/local/bin/voicecalld`, `etc/init.d/voicecalld`: routes call audio
  through the ADSP while a call is active, follows the volume keys and
  moves the call between speaker and headset.
- `usr/share/alsa/ucm2/`: ALSA UCM for the WCD9370 codec and the four
  SIA8159 amplifiers.
- `usr/libexec/ruan-usb-role`, `ruan-usb-replug`, `etc/init.d/ruan-usb-handover`:
  keep the USB-C role right for OTG and bring the gadget back after a
  replug.
- `usr/libexec/nura-usb-mode`, `usr/share/plasma/quicksettings/org.nura.quicksetting.filetransfer`,
  `etc/umtprd/umtprd.conf`: the File transfer (MTP) quick setting.
- `usr/libexec/nura-apn-auto`: creates the mobile data connection on the
  first boot with the APN for the SIM, from mobile-broadband-provider-info.
- `usr/libexec/ruan-modem`: starts the modem file servers and opens the
  SIM application.
- `etc/init.d/ruan-charger`, `ruan-fastcharge`: charging while off and
  fast charging.
- `etc/init.d/ruan-slot-ok`: marks the A/B slot as booted, or the
  bootloader gives up on it.

## Not in this repository

These are proprietary or specific to one tablet and must come from your
own device:

- Firmware for the DSPs, modem and Wi-Fi (`/lib/firmware/qcom/sm7435/xiaomi/ruan/`),
  from the stock firmware partitions.
- Sensor configs (`usr/share/qcom/sm7435/Xiaomi/ruan/sensors/config/` and
  `sns_reg.conf`), from the stock vendor partition (`/vendor/etc/sensors/`).
- Voice call profiles (`usr/local/share/voicecall/profile/*.json`), made
  with `tools/callaudio` from the stock ACDB files.
- Built binaries: hexagonrpcd, libcamera, KDE Camera and the HEIF image
  plugin are built from the upstream sources with the patches here.

## Porting to other devices

Most of this is shared by SM7435 and close Snapdragon devices (for example
garnet and marble). The parts tied to ruan are the UCM file and amplifier
setup, the sensor config names, the charger and USB-C details, the
device name in the scripts (`ruan`) and the firmware path. Start from the
kernel device tree, then adjust those.

## License

Files without their own license header are GPL-2.0-or-later (see
`LICENSE`). The tools in `tools/callaudio/` are BSD-3-Clause. Each patch
follows the license of the project it applies to.
