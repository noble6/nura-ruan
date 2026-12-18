#!/usr/bin/python3 -I
# Give hci0 a stable public address. The vendor stores the real one in a
# partition we do not read, so derive one from the SoC serial number.
import ctypes, hashlib, os, socket, struct, sys, time

AF_BLUETOOTH, BTPROTO_HCI, HCI_CHANNEL_CONTROL, HCI_DEV_NONE = 31, 1, 3, 0xffff
MGMT_OP_SET_PUBLIC_ADDRESS = 0x0039

for _ in range(30):
    if os.path.exists("/sys/class/bluetooth/hci0"):
        break
    time.sleep(1)
else:
    sys.exit("no hci0")

serial = open("/sys/devices/soc0/serial_number").read().strip()
h = hashlib.sha256(("ruan-bt-" + serial).encode()).digest()
addr = bytes([h[0] & 0xfe | 0x02]) + h[1:6]   # unicast, locally administered

s = socket.socket(AF_BLUETOOTH, socket.SOCK_RAW | socket.SOCK_CLOEXEC, BTPROTO_HCI)
libc = ctypes.CDLL(None, use_errno=True)
sa = struct.pack("<HHH", AF_BLUETOOTH, HCI_DEV_NONE, HCI_CHANNEL_CONTROL)
if libc.bind(s.fileno(), sa, len(sa)) < 0:
    sys.exit("bind: %s" % os.strerror(ctypes.get_errno()))
s.send(struct.pack("<HHH", MGMT_OP_SET_PUBLIC_ADDRESS, 0, 6) + addr[::-1])
s.settimeout(3)
while True:
    r = s.recv(512)
    ev, idx, ln = struct.unpack_from("<HHH", r)
    if ev in (1, 2) and struct.unpack_from("<H", r, 6)[0] == MGMT_OP_SET_PUBLIC_ADDRESS:
        st = r[8]
        print("hci0 address %s status %d" % (":".join("%02x" % b for b in addr), st))
        sys.exit(st)
