#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
"""Turn RX and TX graph-service captures into a voice call profile.

The captures come from running the device ACDB through AudioReach graph
services with the recording GPR transport. The profile is JSON: the ordered
commands to start the call path and to stop it, each with its destination,
whether the payload goes out of band, and the payload in hex.

Endpoint settings that the Android audio HAL adds on top of the ACDB are
given on the command line, so one tool serves any device.
"""
import argparse
import json
import struct

GRAPH_OPEN = 0x01001000
GRAPH_PREPARE = 0x01001001
GRAPH_START = 0x01001002
GRAPH_STOP = 0x01001003
GRAPH_CLOSE = 0x01001004
SET_CFG = 0x01001006
REGISTER_CFG = 0x01001008
DEREGISTER_CFG = 0x01001009

APM = 1
VCPM = 4
VCPM_PARAM_ID_VSID = 0x080011BC
VCPM_PARAM_ID_TX_DEV_PP_CHANNEL_INFO = 0x08001310
VCPM_PARAM_ID_CAL_KEYS = 0x0800116B
VCPM_CAL_KEY_ID_VOLUME_LEVEL = 0x08001166
VCPM_CAL_KEY_ID_VOL_BOOST = 0x080011B6
VCPM_CAL_KEY_ID_BWE = 0x08001167
PARAM_ID_HW_EP_MF_CFG = 0x08001017
PARAM_ID_CODEC_DMA_INTF_CFG = 0x08001063
MODULE_ID_CODEC_DMA_SINK = 0x07001023
MODULE_ID_CODEC_DMA_SOURCE = 0x07001024
APM_PARAM_ID_MODULES_LIST = 0x08001002
MODULE_ID_MFC = 0x07001015
MODULE_ID_SAL = 0x07001010
MODULE_ID_DATA_LOGGING = 0x0700101A
PARAM_ID_MFC_OUTPUT_MEDIA_FORMAT = 0x08001024


def records(path):
    data = open(path, 'rb').read()
    o = 0
    while o < len(data):
        _, op, port, _, il, ol = struct.unpack_from('<6I', data, o)
        o += 24
        inband = data[o:o + il]
        o += il
        oob = data[o:o + ol]
        o += ol
        yield op, port, inband, oob


def param(miid, pid, body):
    pad = (-len(body)) % 8
    return struct.pack('<4I', miid, pid, len(body), 0) + body + b'\0' * pad


def find_endpoint(open_payload, module_id):
    o = 0
    while o + 16 <= len(open_payload):
        miid, pid, size, _ = struct.unpack_from('<4I', open_payload, o)
        body = open_payload[o + 16:o + 16 + size]
        if pid == APM_PARAM_ID_MODULES_LIST:
            n, = struct.unpack_from('<I', body)
            p = 4
            for _ in range(n):
                _, _, nm = struct.unpack_from('<3I', body, p)
                p += 12
                for i in range(nm):
                    mid, iid = struct.unpack_from('<2I', body, p + 8 * i)
                    if mid == module_id:
                        return iid
                p += 8 * nm
        o += 16 + ((size + 7) & ~7)
    raise SystemExit(f'no module {module_id:#x} in graph')


APM_PARAM_ID_MODULE_PROP = 0x08001003
APM_PARAM_ID_MODULE_CONN = 0x08001004
APM_PARAM_ID_MODULE_CTRL_LINK_CFG = 0x08001061


def params(payload):
    o = 0
    while o + 16 <= len(payload):
        miid, pid, size, _ = struct.unpack_from('<4I', payload, o)
        yield miid, pid, payload[o + 16:o + 16 + size]
        o += 16 + ((size + 7) & ~7)


def props(body, q, n):
    """Skip n {id, size, data} properties; return the end offset."""
    for _ in range(n):
        _, size = struct.unpack_from('<2I', body, q)
        q += 8 + size
    return q


def bypass(open_payload, module_id):
    """Remove one in-line module from a GRAPH_OPEN payload.

    Its input peer is connected straight to its output peer, and its
    properties and control links are dropped. Returns the new payload and
    the instance ID that was removed.
    """
    iid = None
    for _, pid, body in params(open_payload):
        if pid == APM_PARAM_ID_MODULES_LIST:
            n, = struct.unpack_from('<I', body)
            q = 4
            for _ in range(n):
                _, _, nm = struct.unpack_from('<3I', body, q)
                q += 12
                for i in range(nm):
                    mid, inst = struct.unpack_from('<2I', body, q + 8 * i)
                    if mid == module_id:
                        iid = inst
                q += 8 * nm
    if iid is None:
        raise SystemExit(f'module {module_id:#x} is not in the graph')

    out = b''
    for miid, pid, body in params(open_payload):
        if pid == APM_PARAM_ID_MODULES_LIST:
            n, = struct.unpack_from('<I', body)
            q, nb = 4, b''
            for _ in range(n):
                sg, cont, nm = struct.unpack_from('<3I', body, q)
                q += 12
                mods = [struct.unpack_from('<2I', body, q + 8 * i) for i in range(nm)]
                q += 8 * nm
                mods = [m for m in mods if m[1] != iid]
                nb += struct.pack('<3I', sg, cont, len(mods))
                nb += b''.join(struct.pack('<2I', *m) for m in mods)
            body = struct.pack('<I', n) + nb
        elif pid == APM_PARAM_ID_MODULE_PROP:
            n, = struct.unpack_from('<I', body)
            q, kept, nb = 4, 0, b''
            for _ in range(n):
                inst, np_ = struct.unpack_from('<2I', body, q)
                end = props(body, q + 8, np_)
                if inst != iid:
                    nb += body[q:end]
                    kept += 1
                q = end
            body = struct.pack('<I', kept) + nb
        elif pid == APM_PARAM_ID_MODULE_CONN:
            n, = struct.unpack_from('<I', body)
            conns = [struct.unpack_from('<4I', body, 4 + 16 * i) for i in range(n)]
            ins = [c for c in conns if c[2] == iid]
            outs = [c for c in conns if c[0] == iid]
            if ins or outs:
                if len(ins) != 1 or len(outs) != 1:
                    raise SystemExit(f'module {module_id:#x} is not a single in-line stage')
                conns = [c for c in conns if iid not in (c[0], c[2])]
                conns.append((ins[0][0], ins[0][1], outs[0][2], outs[0][3]))
            body = struct.pack('<I', len(conns)) + b''.join(struct.pack('<4I', *c) for c in conns)
        elif pid == APM_PARAM_ID_MODULE_CTRL_LINK_CFG:
            n, = struct.unpack_from('<I', body)
            q, kept, nb = 4, 0, b''
            for _ in range(n):
                p1, _, p2, _, np_ = struct.unpack_from('<5I', body, q)
                end = props(body, q + 20, np_)
                if iid not in (p1, p2):
                    nb += body[q:end]
                    kept += 1
                q = end
            body = struct.pack('<I', kept) + nb
        out += param(miid, pid, body)
    return out, iid


def modules(open_payload):
    for _, pid, body in params(open_payload):
        if pid == APM_PARAM_ID_MODULES_LIST:
            n, = struct.unpack_from('<I', body)
            q = 4
            for _ in range(n):
                _, _, nm = struct.unpack_from('<3I', body, q)
                q += 12
                for i in range(nm):
                    yield struct.unpack_from('<2I', body, q + 8 * i)
                q += 8 * nm


def connections(open_payload):
    for _, pid, body in params(open_payload):
        if pid == APM_PARAM_ID_MODULE_CONN:
            n, = struct.unpack_from('<I', body)
            for i in range(n):
                yield struct.unpack_from('<4I', body, 4 + 16 * i)


def stream_mfcs(open_payload):
    """Voice RX converters whose output the audio HAL sets to the device format.

    These are the converters feeding the stream mixer (SAL) in the device
    graph, and those feeding the stage after the voice decoder chain
    (0x07001035), as the vendor HAL configures them.
    """
    ids = dict((iid, mid) for mid, iid in modules(open_payload))
    conns = list(connections(open_payload))
    nxt = {}
    for src, _, dst, _ in conns:
        nxt.setdefault(src, []).append(dst)

    def target(iid, depth=0):
        # data logging modules pass audio through unchanged
        if ids.get(iid) == MODULE_ID_DATA_LOGGING and depth < 4 and len(nxt.get(iid, [])) == 1:
            return target(nxt[iid][0], depth + 1)
        return ids.get(iid)

    out = []
    for src, _, dst, _ in conns:
        if ids.get(src) == MODULE_ID_MFC and target(dst) in (MODULE_ID_SAL, 0x07001035):
            out.append(src)
    return sorted(set(out))


def drop_params(payload, iid):
    return b''.join(param(m, p, b) for m, p, b in params(payload) if m != iid)


def cmd(op, dst, data, oob, graph):
    return {'op': op, 'dst': dst, 'oob': oob, 'graph': graph, 'data': data.hex()}


def graph_cmds(path, name):
    """Split one capture into open/config, prepare/start and stop/close."""
    setup, run, stop = [], [], []
    open_payload = None
    registered = []
    for op, port, inband, oob in records(path):
        if op == GRAPH_OPEN:
            open_payload = oob
            setup.append(cmd(op, APM, oob, True, name))
        elif op in (SET_CFG, REGISTER_CFG) and oob:
            setup.append(cmd(op, port, oob, True, name))
            if op == REGISTER_CFG:
                registered.append(oob)
        elif op in (GRAPH_PREPARE, GRAPH_START) and not any(c['op'] == op for c in run):
            run.append(cmd(op, APM, inband, False, name))
        elif op == GRAPH_STOP and not stop:
            stop.append(cmd(op, APM, inband, False, name))
        elif op == GRAPH_CLOSE:
            close = cmd(op, APM, oob, True, name) if oob else cmd(op, APM, inband, False, name)
    for oob in registered:
        stop.append(cmd(DEREGISTER_CFG, APM, oob, True, name))
    stop.append(close)
    return setup, run, stop, open_payload


def endpoint_cfg(miid, rate, bits, channels, lpaif, index, mask):
    mf = struct.pack('<IHHI', rate, bits, channels, 1)
    intf = struct.pack('<3I', lpaif, index, mask)
    return param(miid, PARAM_ID_HW_EP_MF_CFG, mf) + param(miid, PARAM_ID_CODEC_DMA_INTF_CFG, intf)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('rx_capture')
    ap.add_argument('tx_capture')
    ap.add_argument('output')
    ap.add_argument('--vsid', type=lambda v: int(v, 0), default=0x11C05000)
    ap.add_argument('--rx-port', default='1,1,0x3', help='lpaif type, interface index, channel mask')
    ap.add_argument('--tx-port', default='1,4,0x3')
    ap.add_argument('--rx-channels', type=int, default=2)
    ap.add_argument('--tx-channels', type=int, default=2)
    ap.add_argument('--tx-pp-channels', type=int,
                    help='microphones the TX processing uses (default: --tx-channels)')
    ap.add_argument('--volume', type=int, default=10)
    ap.add_argument('--mfc-out', type=lambda v: int(v, 0), action='append',
                    help='voice RX converter instance to set to the device format '
                         '(default: found from the graph)')
    ap.add_argument('--device', default='')
    ap.add_argument('--bypass-module', type=lambda v: int(v, 0), action='append', default=[],
                    help='module ID to take out of the path (vendor processing that '
                         'needs a vendor HAL to configure it)')
    a = ap.parse_args()

    rx_setup, rx_run, rx_stop, rx_open = graph_cmds(a.rx_capture, 'rx')
    tx_setup, tx_run, tx_stop, tx_open = graph_cmds(a.tx_capture, 'tx')
    for mid in a.bypass_module:
        for setup in (rx_setup, tx_setup):
            if mid not in [m for m, _ in modules(bytes.fromhex(setup[0]['data']))]:
                continue
            new, iid = bypass(bytes.fromhex(setup[0]['data']), mid)
            setup[0]['data'] = new.hex()
            for c in setup[1:]:
                c['data'] = drop_params(bytes.fromhex(c['data']), iid).hex()
            print(f'bypassed module {mid:#x} (instance {iid:#x}) in {setup[0]["graph"]}')
        rx_open = bytes.fromhex(rx_setup[0]['data'])
    rx_ep = find_endpoint(rx_open, MODULE_ID_CODEC_DMA_SINK)
    tx_ep = find_endpoint(tx_open, MODULE_ID_CODEC_DMA_SOURCE)
    rxp = [int(x, 0) for x in a.rx_port.split(',')]
    txp = [int(x, 0) for x in a.tx_port.split(',')]

    def cal_keys(volume):
        return param(VCPM, VCPM_PARAM_ID_CAL_KEYS, struct.pack(
            '<2I6I', a.vsid, 3, VCPM_CAL_KEY_ID_VOLUME_LEVEL, volume,
            VCPM_CAL_KEY_ID_VOL_BOOST, 0, VCPM_CAL_KEY_ID_BWE, 0))

    mfcs = a.mfc_out or stream_mfcs(rx_open)
    channel_map = struct.pack(f'<{a.rx_channels}H', *range(1, a.rx_channels + 1))
    mfc_cfg = b''.join(param(m, PARAM_ID_MFC_OUTPUT_MEDIA_FORMAT,
                             struct.pack('<iHH', 48000, 16, a.rx_channels) + channel_map)
                       for m in mfcs)
    print('stream converters set to the device format:', ', '.join(hex(m) for m in mfcs))

    start = rx_setup + tx_setup + [
        cmd(SET_CFG, VCPM, param(VCPM, VCPM_PARAM_ID_VSID, struct.pack('<I', a.vsid)), True, 'rx'),
        cmd(SET_CFG, VCPM, param(VCPM, VCPM_PARAM_ID_TX_DEV_PP_CHANNEL_INFO,
                                 struct.pack('<2I', a.vsid, a.tx_pp_channels or a.tx_channels)),
            True, 'tx'),
        cmd(SET_CFG, VCPM, cal_keys(0), True, 'rx'),
    ] + ([cmd(SET_CFG, APM, mfc_cfg, True, 'rx')] if mfcs else []) + [
        cmd(SET_CFG, rx_ep, endpoint_cfg(rx_ep, 48000, 16, a.rx_channels, *rxp), True, 'rx'),
    ] + rx_run + [
        cmd(SET_CFG, tx_ep, endpoint_cfg(tx_ep, 48000, 16, a.tx_channels, *txp), True, 'tx'),
    ] + tx_run + [
        cmd(SET_CFG, VCPM, cal_keys(a.volume), True, 'rx'),
    ]
    # Stop both graphs before any calibration or port is released
    stop = [tx_stop[0], rx_stop[0]] + tx_stop[1:] + rx_stop[1:]

    profile = {
        'format': 'audioreach-voice-profile-1',
        'device': a.device,
        'vsid': a.vsid,
        'pcm': {'playback_channels': a.rx_channels, 'capture_channels': a.tx_channels},
        'rx_endpoint': rx_ep,
        'tx_endpoint': tx_ep,
        'start': start,
        'stop': stop,
    }
    with open(a.output, 'w') as f:
        json.dump(profile, f, indent=1)
    size = sum(len(c['data']) // 2 for c in start)
    print(f'{a.output}: {len(start)} start and {len(stop)} stop commands, '
          f'{size} bytes, endpoints rx {rx_ep:#x} tx {tx_ep:#x}')


if __name__ == '__main__':
    main()
