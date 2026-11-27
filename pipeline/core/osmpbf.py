"""Minimal OpenStreetMap PBF reader, standard library only.

Decodes the protobuf wire format by hand: BlobHeader / Blob (zlib or raw), PrimitiveBlock with a string table and
PrimitiveGroups of Nodes, DenseNodes, Ways and Relations. Reading is streaming, one block at a time.

    for kind, elem in read(path):   # kind in "n", "w", "r"
        ...

Elements are plain dicts:
    node:     {"id", "lon", "lat", "tags"}            (untagged nodes have tags == {})
    way:      {"id", "refs": [node ids], "tags"}
    relation: {"id", "members": [(type, ref, role)], "tags"}

`kinds` limits what is decoded (e.g. "w" skips nodes and relations entirely, which is much faster).
Helpers only: no Source here.
"""

from __future__ import annotations

import struct
import zlib
from typing import Iterator


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if b < 0x80:
            return result, pos
        shift += 7


def _zigzag(v: int) -> int:
    return (v >> 1) ^ -(v & 1)


def _fields(buf: bytes) -> Iterator[tuple[int, int, object]]:
    """(field number, wire type, value) of a message; length-delimited values are bytes, varints ints."""
    pos, n = 0, len(buf)
    while pos < n:
        key, pos = _varint(buf, pos)
        f, wt = key >> 3, key & 7
        if wt == 0:
            v, pos = _varint(buf, pos)
        elif wt == 2:
            ln, pos = _varint(buf, pos)
            v = buf[pos:pos + ln]
            pos += ln
        elif wt == 1:
            v = buf[pos:pos + 8]
            pos += 8
        elif wt == 5:
            v = buf[pos:pos + 4]
            pos += 4
        else:
            raise ValueError(f"unsupported protobuf wire type {wt}")
        yield f, wt, v


def _packed(buf: bytes) -> list[int]:
    out, pos, n = [], 0, len(buf)
    while pos < n:
        v, pos = _varint(buf, pos)
        out.append(v)
    return out


def _packed_signed(buf: bytes) -> list[int]:
    return [_zigzag(v) for v in _packed(buf)]


def _blobs(path) -> Iterator[tuple[str, bytes]]:
    with open(path, "rb") as f:
        while True:
            head = f.read(4)
            if len(head) < 4:
                return
            hlen = struct.unpack(">I", head)[0]
            btype, dsize = None, 0
            for fn, _, v in _fields(f.read(hlen)):
                if fn == 1:
                    btype = v.decode()
                elif fn == 3:
                    dsize = v
            blob = f.read(dsize)
            raw = None
            for fn, _, v in _fields(blob):
                if fn == 1:
                    raw = v
                elif fn == 3:
                    raw = zlib.decompress(v)
            yield btype, raw or b""


def _block(raw: bytes, kinds: str) -> Iterator[tuple[str, dict]]:
    strings: list[str] = []
    groups: list[bytes] = []
    gran, lat_off, lon_off = 100, 0, 0
    for fn, _, v in _fields(raw):
        if fn == 1:
            strings = [s.decode("utf-8", "replace") for _, _, s in _fields(v)]
        elif fn == 2:
            groups.append(v)
        elif fn == 17:
            gran = v
        elif fn == 19:
            lat_off = v if v < (1 << 63) else v - (1 << 64)
        elif fn == 20:
            lon_off = v if v < (1 << 63) else v - (1 << 64)
    scale = gran * 1e-9
    for g in groups:
        for fn, _, v in _fields(g):
            if fn == 1 and "n" in kinds:  # plain node (rare)
                nid = lat = lon = 0
                keys = vals = []
                for f2, _, v2 in _fields(v):
                    if f2 == 1:
                        nid = _zigzag(v2)
                    elif f2 == 2:
                        keys = _packed(v2)
                    elif f2 == 3:
                        vals = _packed(v2)
                    elif f2 == 8:
                        lat = _zigzag(v2)
                    elif f2 == 9:
                        lon = _zigzag(v2)
                yield "n", {"id": nid, "lon": (lon_off + gran * lon) * 1e-9, "lat": (lat_off + gran * lat) * 1e-9,
                            "tags": {strings[k]: strings[x] for k, x in zip(keys, vals)}}
            elif fn == 2 and "n" in kinds:  # dense nodes
                ids = lats = lons = kv = []
                for f2, _, v2 in _fields(v):
                    if f2 == 1:
                        ids = _packed_signed(v2)
                    elif f2 == 8:
                        lats = _packed_signed(v2)
                    elif f2 == 9:
                        lons = _packed_signed(v2)
                    elif f2 == 10:
                        kv = _packed(v2)
                nid = lat = lon = 0
                k = 0
                for i in range(len(ids)):
                    nid += ids[i]
                    lat += lats[i]
                    lon += lons[i]
                    tags = {}
                    if kv:
                        while kv[k] != 0:
                            tags[strings[kv[k]]] = strings[kv[k + 1]]
                            k += 2
                        k += 1
                    yield "n", {"id": nid, "lon": (lon_off + gran * lon) * 1e-9, "lat": (lat_off + gran * lat) * 1e-9,
                                "tags": tags}
            elif fn == 3 and "w" in kinds:
                wid = 0
                keys = vals = refs = []
                for f2, _, v2 in _fields(v):
                    if f2 == 1:
                        wid = v2
                    elif f2 == 2:
                        keys = _packed(v2)
                    elif f2 == 3:
                        vals = _packed(v2)
                    elif f2 == 8:
                        refs = _packed_signed(v2)
                acc, out = 0, []
                for d in refs:
                    acc += d
                    out.append(acc)
                yield "w", {"id": wid, "refs": out, "tags": {strings[k]: strings[x] for k, x in zip(keys, vals)}}
            elif fn == 4 and "r" in kinds:
                rid = 0
                keys = vals = roles = mids = types = []
                for f2, _, v2 in _fields(v):
                    if f2 == 1:
                        rid = v2
                    elif f2 == 2:
                        keys = _packed(v2)
                    elif f2 == 3:
                        vals = _packed(v2)
                    elif f2 == 8:
                        roles = _packed(v2)
                    elif f2 == 9:
                        mids = _packed_signed(v2)
                    elif f2 == 10:
                        types = _packed(v2)
                acc, members = 0, []
                for r, d, t in zip(roles, mids, types):
                    acc += d
                    members.append(("nwr"[t], acc, strings[r]))
                yield "r", {"id": rid, "members": members, "tags": {strings[k]: strings[x] for k, x in zip(keys, vals)}}


def read(path, kinds: str = "nwr") -> Iterator[tuple[str, dict]]:
    """Every element of the requested kinds, in file order (nodes, then ways, then relations)."""
    for btype, raw in _blobs(path):
        if btype == "OSMData":
            yield from _block(raw, kinds)
