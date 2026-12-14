"""Read chat messages out of a Deadlock .dem replay (Source 2 demo format). Standard library only.

parse_demo(path) -> {
    "tick_rate": 64.0, "ticks": <last tick>,
    "players": {"<slot>": [name, account_id], ...},      # from the demo's 'userinfo' string table
    "msgs":    [[tick, slot, text, all_chat], ...],       # CCitadelUserMsg_ChatMsg (user message 314)
}
"""
import struct

CHAT_MSG = 314          # k_EUserMsg_ChatMsg
SERVER_INFO = 40        # svc_ServerInfo (carries tick_interval)
DEM_FILEINFO, DEM_STRINGTABLES, DEM_PACKET, DEM_SIGNON = 2, 6, 7, 8


def snappy_decompress(buf):
    """Raw snappy block decompressor (demo frames are snappy-compressed)."""
    n = len(buf); i = 0
    while buf[i] & 0x80: i += 1          # skip the uncompressed-length varint
    i += 1
    out = bytearray()
    while i < n:
        tag = buf[i]; i += 1
        t = tag & 3
        if t == 0:
            ln = (tag >> 2) + 1
            if ln > 60:
                nb = ln - 60
                ln = int.from_bytes(buf[i:i + nb], "little") + 1; i += nb
            out += buf[i:i + ln]; i += ln
            continue
        if t == 1:
            ln = 4 + ((tag >> 2) & 7); off = ((tag >> 5) << 8) | buf[i]; i += 1
        elif t == 2:
            ln = (tag >> 2) + 1; off = buf[i] | (buf[i + 1] << 8); i += 2
        else:
            ln = (tag >> 2) + 1; off = int.from_bytes(buf[i:i + 4], "little"); i += 4
        s = len(out) - off
        if off >= ln:
            out += out[s:s + ln]
        else:                             # overlapping copy repeats the pattern
            out += (out[s:] * (ln // off + 1))[:ln]
    return bytes(out)


def varint(b, i):
    r = 0; s = 0
    while True:
        c = b[i]; i += 1
        r |= (c & 0x7F) << s
        if c < 0x80: return r, i
        s += 7


def pb_fields(b):
    """Yield (field_number, wire_type, value) of a protobuf message."""
    i, n = 0, len(b)
    while i < n:
        key, i = varint(b, i)
        f, w = key >> 3, key & 7
        if w == 0:
            v, i = varint(b, i)
        elif w == 2:
            ln, i = varint(b, i); v = b[i:i + ln]; i += ln
        elif w == 1:
            v = b[i:i + 8]; i += 8
        elif w == 5:
            v = b[i:i + 4]; i += 4
        else:
            return
        yield f, w, v


def packet_messages(data, want):
    """Walk the bit-packed net messages of a CDemoPacket and yield (type, payload) for the wanted types."""
    nbits = len(data) * 8; pos = 0

    def bits(n):
        nonlocal pos
        b0 = pos >> 3; sh = pos & 7
        v = (int.from_bytes(data[b0:b0 + ((sh + n + 7) >> 3)], "little") >> sh) & ((1 << n) - 1)
        pos += n
        return v

    while nbits - pos >= 8:
        v = bits(6)
        k = v & 0x30
        if k == 16: v = (v & 15) | (bits(4) << 4)
        elif k == 32: v = (v & 15) | (bits(8) << 4)
        elif k == 48: v = (v & 15) | (bits(28) << 4)
        size = 0; s = 0
        while True:
            c = bits(8); size |= (c & 0x7F) << s
            if c < 0x80: break
            s += 7
            if s > 35: return
        if pos + size * 8 > nbits: return
        if v in want:
            b0 = pos >> 3; sh = pos & 7
            if sh == 0:
                payload = data[b0:b0 + size]
            else:
                payload = ((int.from_bytes(data[b0:b0 + size + 1], "little") >> sh)
                           & ((1 << (size * 8)) - 1)).to_bytes(size, "little")
            yield v, payload
        pos += size * 8


def _userinfo(payload):
    """CDemoStringTables -> {slot: (name, account_id)} from the 'userinfo' table."""
    out = {}
    for _, w, table in pb_fields(payload):
        if w != 2: continue
        name = None; items = []
        for f, w2, v in pb_fields(table):
            if f == 1 and w2 == 2: name = v.decode("utf-8", "replace")
            elif f == 2 and w2 == 2: items.append(v)
        if name != "userinfo": continue
        for it in items:
            idx = info = None
            for f, w2, v in pb_fields(it):
                if f == 1 and w2 == 2: idx = v
                elif f == 2 and w2 == 2: info = v
            if not info or idx is None or not idx.isdigit(): continue
            d = {f: v for f, w2, v in pb_fields(info)}
            if d.get(5) or 2 not in d or len(d[2]) < 4: continue          # fake client (SourceTV) / no steam id
            out[int(idx)] = (d.get(1, b"").decode("utf-8", "replace"), int.from_bytes(d[2][:4], "little"))
    return out


def parse_demo(path, progress=None):
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"PBDEMS2\x00":
        raise ValueError("not a Source 2 demo file")
    i, n = 16, len(data)
    players, msgs, tick_rate, last_tick = {}, [], 64.0, 0
    nxt = 0
    while i < n:
        cmd, i = varint(data, i); tick, i = varint(data, i); size, i = varint(data, i)
        comp = cmd & 64; cmd &= ~64
        if cmd not in (DEM_PACKET, DEM_SIGNON, DEM_STRINGTABLES, DEM_FILEINFO):
            i += size; continue
        payload = data[i:i + size]; i += size
        if comp: payload = snappy_decompress(payload)
        if progress and i > nxt:
            progress(i / n); nxt = i + (n >> 6)
        if cmd == DEM_STRINGTABLES:
            players.update(_userinfo(payload))
        elif cmd == DEM_FILEINFO:
            for f, w, v in pb_fields(payload):
                if f == 2 and w == 0: last_tick = v
        else:
            inner = b""
            for f, w, v in pb_fields(payload):
                if f == 3 and w == 2: inner = v
            for mtype, pl in packet_messages(inner, (SERVER_INFO, CHAT_MSG)):
                if mtype == SERVER_INFO:
                    for f, w, v in pb_fields(pl):
                        if f == 13 and w == 5:
                            ti = struct.unpack("<f", v)[0]
                            if ti > 0: tick_rate = round(1 / ti, 3)
                else:
                    d = {f: v for f, w, v in pb_fields(pl)}
                    msgs.append([tick, d.get(1, -1), d.get(2, b"").decode("utf-8", "replace"), int(bool(d.get(3, 0)))])
            if tick != 4294967295: last_tick = max(last_tick, tick)
    return {"tick_rate": tick_rate, "ticks": last_tick,
            "players": {str(k): list(v) for k, v in sorted(players.items())}, "msgs": msgs}


if __name__ == "__main__":
    import sys, time
    t = time.time(); r = parse_demo(sys.argv[1])
    print(f"{time.time() - t:.1f}s  tick_rate={r['tick_rate']} ticks={r['ticks']} players={len(r['players'])} msgs={len(r['msgs'])}")
    for tick, slot, text, allc in r["msgs"][:10]:
        print(f"{tick / r['tick_rate']:7.1f}s  {r['players'].get(str(slot), ['?'])[0]:<18} {'ALL ' if allc else 'TEAM'} {text}")
