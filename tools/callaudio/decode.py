#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Decode a fakegpr capture: list commands and the APM parameters in each."""
import struct
import sys

OPS = {
    0x01001000: 'GRAPH_OPEN', 0x01001001: 'GRAPH_PREPARE', 0x01001002: 'GRAPH_START',
    0x01001003: 'GRAPH_STOP', 0x01001004: 'GRAPH_CLOSE', 0x01001006: 'SET_CFG',
    0x01001007: 'GET_CFG', 0x01001008: 'REGISTER_CFG', 0x01001009: 'DEREGISTER_CFG',
    0x0100100C: 'SHMEM_MAP', 0x0100100D: 'SHMEM_UNMAP', 0x0100101E: 'AMDB_REGISTER',
    0x0100101F: 'AMDB_DEREGISTER', 0x01001020: 'AMDB_LOAD', 0x01001021: 'GET_SPF_STATE',
    0x01001022: 'AMDB_UNLOAD',
}
PIDS = {
    0x08001000: 'CONTAINER_CONFIG', 0x08001001: 'SUB_GRAPH_CONFIG', 0x08001002: 'MODULES_LIST',
    0x08001003: 'MODULE_PROP', 0x08001004: 'MODULE_CONN', 0x08001061: 'MODULE_CTRL_LINK_CFG',
    0x08001017: 'HW_EP_MF_CFG', 0x08001063: 'CODEC_DMA_INTF_CFG',
    0x08001162: 'VCPM_VOICE_CONFIG', 0x080011BC: 'VCPM_VSID',
}


def records(data):
    o = 0
    while o < len(data):
        _, op, port, tok, il, ol = struct.unpack_from('<6I', data, o)
        o += 24
        inband = data[o:o + il]
        o += il
        oob = data[o:o + ol]
        o += ol
        yield op, port, tok, inband, oob


def params(buf):
    o = 0
    while o + 16 <= len(buf):
        miid, pid, size, err = struct.unpack_from('<4I', buf, o)
        body = buf[o + 16:o + 16 + size]
        yield miid, pid, body
        o += 16 + ((size + 7) & ~7)


def main():
    data = open(sys.argv[1], 'rb').read()
    verbose = '-v' in sys.argv
    for op, port, tok, inband, oob in records(data):
        name = OPS.get(op, hex(op))
        print(f'{name:16} port {port} inband {len(inband)} oob {len(oob)}')
        if oob and op in (0x01001000, 0x01001006, 0x01001008):
            for miid, pid, body in params(oob):
                pname = PIDS.get(pid, hex(pid))
                line = f'    miid {miid:#010x} {pname:22} {len(body)}'
                if pid == 0x08001002:
                    n, = struct.unpack_from('<I', body)
                    o = 4
                    for _ in range(n):
                        sg, cont, nm = struct.unpack_from('<3I', body, o)
                        o += 12
                        mods = [struct.unpack_from('<2I', body, o + 8 * i) for i in range(nm)]
                        o += 8 * nm
                        line += f'\n        sg {sg:#x} cont {cont:#x}: ' + ' '.join(
                            f'{m:#x}@{i:#x}' for m, i in mods)
                elif verbose and pid in (0x08001001, 0x08001017):
                    words = struct.unpack_from(f'<{min(len(body) // 4, 24)}I', body)
                    line += ' ' + ' '.join(f'{w:x}' for w in words)
                print(line)


if __name__ == '__main__':
    main()
