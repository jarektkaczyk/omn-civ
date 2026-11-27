"""Small standard-library readers for the rasters the geography sources use.

* TIFF / BigTIFF: IFD parsing (little or big endian) and tiled 8-bit decoding with
  no compression, LZW (5) or Deflate (8, 32946), with or without horizontal
  differencing (predictor 2). Enough for Cloud-Optimised GeoTIFFs such as ESA
  WorldCover and the Copernicus Global Land Cover layers.
* ESRI ASCII grids (ERDDAP ``.esriAscii``).

Helpers only: no Source here (the registry ignores modules without one).
"""

from __future__ import annotations

import struct
import zlib

# TIFF field types -> (struct code, size in bytes)
_TYPES = {
    1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 5: ("II", 8), 6: ("b", 1), 7: ("B", 1),
    8: ("h", 2), 9: ("i", 4), 10: ("ii", 8), 11: ("f", 4), 12: ("d", 8), 16: ("Q", 8), 17: ("q", 8), 18: ("Q", 8),
}

TAG_WIDTH, TAG_HEIGHT, TAG_BPS, TAG_COMPRESSION = 256, 257, 258, 259
TAG_TILE_W, TAG_TILE_H, TAG_TILE_OFFSETS, TAG_TILE_COUNTS = 322, 323, 324, 325
TAG_PREDICTOR, TAG_PIXEL_SCALE, TAG_TIEPOINT = 317, 33550, 33922


class Pointer:
    """A tag value stored outside the bytes we have: read it later with read_values(buf, base, ptr)."""

    def __init__(self, offset: int, count: int, ftype: int, endian: str):
        self.offset, self.count, self.ftype, self.endian = offset, count, ftype, endian

    def __repr__(self) -> str:
        return f"Pointer(offset={self.offset}, count={self.count}, type={self.ftype})"


def _unpack(endian: str, ftype: int, count: int, data: bytes):
    code, size = _TYPES[ftype]
    if ftype == 2:
        return data[:count].split(b"\0", 1)[0].decode("latin-1")
    if ftype in (5, 10):
        vals = struct.unpack(endian + code[0] * (2 * count), data[: size * count])
        return tuple(vals[k] / vals[k + 1] if vals[k + 1] else 0.0 for k in range(0, len(vals), 2))
    return struct.unpack(endian + code * count, data[: size * count])


def read_values(buf: bytes, base: int, ptr: Pointer):
    """Values of a Pointer tag from `buf`, which holds the file's bytes starting at offset `base`."""
    start = ptr.offset - base
    size = _TYPES[ptr.ftype][1] * ptr.count
    if start < 0 or start + size > len(buf):
        raise ValueError(f"{ptr!r} is outside the {len(buf)} bytes at offset {base}")
    return _unpack(ptr.endian, ptr.ftype, ptr.count, buf[start:start + size])


def tiff_header(head: bytes) -> tuple[str, bool, int]:
    """(endian '<' or '>', bigtiff, offset of the first IFD) from the first 16 bytes of a TIFF."""
    if head[:2] == b"II":
        endian = "<"
    elif head[:2] == b"MM":
        endian = ">"
    else:
        raise ValueError("not a TIFF (no II/MM byte order mark)")
    magic = struct.unpack(endian + "H", head[2:4])[0]
    if magic == 42:
        return endian, False, struct.unpack(endian + "I", head[4:8])[0]
    if magic == 43:
        return endian, True, struct.unpack(endian + "Q", head[8:16])[0]
    raise ValueError(f"not a TIFF (magic {magic})")


def read_ifds(buf: bytes, base: int, endian: str, bigtiff: bool, first: int, limit: int = 64) -> list[dict]:
    """Every IFD reachable from offset `first` whose entries lie in `buf` (file bytes from offset `base`).

    Each IFD is {tag: tuple | str | Pointer}; a value that lies outside `buf` is left as a Pointer.
    The chain stops at the first IFD outside `buf`.
    """
    ifds = []
    off = first
    cnt_fmt, cnt_size = ("Q", 8) if bigtiff else ("H", 2)
    ent_size, val_size = (20, 8) if bigtiff else (12, 4)
    while off and len(ifds) < limit:
        p = off - base
        if p < 0 or p + cnt_size > len(buf):
            break
        n = struct.unpack(endian + cnt_fmt, buf[p:p + cnt_size])[0]
        if p + cnt_size + n * ent_size + val_size > len(buf):
            break
        tags = {}
        for k in range(n):
            e = p + cnt_size + k * ent_size
            if bigtiff:
                tag, ftype, count = struct.unpack(endian + "HHQ", buf[e:e + 12])
                raw = buf[e + 12:e + 20]
            else:
                tag, ftype, count = struct.unpack(endian + "HHI", buf[e:e + 8])
                raw = buf[e + 8:e + 12]
            if ftype not in _TYPES:
                continue
            size = _TYPES[ftype][1] * count
            if size <= val_size:
                tags[tag] = _unpack(endian, ftype, count, raw)
            else:
                ptr = Pointer(struct.unpack(endian + ("Q" if bigtiff else "I"), raw)[0], count, ftype, endian)
                start = ptr.offset - base
                tags[tag] = read_values(buf, base, ptr) if 0 <= start and start + size <= len(buf) else ptr
        ifds.append(tags)
        q = p + cnt_size + n * ent_size
        off = struct.unpack(endian + ("Q" if bigtiff else "I"), buf[q:q + val_size])[0]
    return ifds


def lzw_decode(data: bytes) -> bytes:
    """TIFF LZW (MSB-first codes, 9 to 12 bits, early change, 256 = clear, 257 = end of information)."""
    out = bytearray()
    table: list[bytes] = []
    width = 9
    bitbuf = nbits = 0
    prev = None
    pos = 0
    n = len(data)
    while True:
        while nbits < width:
            if pos >= n:
                return bytes(out)
            bitbuf = (bitbuf << 8) | data[pos]
            pos += 1
            nbits += 8
        nbits -= width
        code = (bitbuf >> nbits) & ((1 << width) - 1)
        bitbuf &= (1 << nbits) - 1
        if code == 256:
            table = [bytes([k]) for k in range(256)] + [b"", b""]
            width = 9
            prev = None
            continue
        if code == 257:
            return bytes(out)
        if not table:
            table = [bytes([k]) for k in range(256)] + [b"", b""]
        if prev is None:
            entry = table[code]
            out += entry
            prev = entry
            continue
        if code < len(table):
            entry = table[code]
            table.append(prev + entry[:1])
        elif code == len(table):
            entry = prev + prev[:1]
            table.append(entry)
        else:
            raise ValueError(f"bad LZW code {code} (table size {len(table)})")
        out += entry
        prev = entry
        # Early change: the code width grows one code before the table fills.
        if len(table) + 1 >= (1 << width) and width < 12:
            width += 1


def undo_horizontal_predictor(data: bytes, width: int) -> bytes:
    """Reverse TIFF predictor 2 for 8-bit, one sample per pixel."""
    out = bytearray(data)
    for r in range(0, len(out), width):
        acc = 0
        for k in range(r, min(r + width, len(out))):
            acc = (acc + out[k]) & 0xFF
            out[k] = acc
    return bytes(out)


def decode_tile(data: bytes, compression: int, predictor: int, tile_w: int, tile_h: int) -> bytes:
    """One 8-bit, single-band tile as tile_w * tile_h bytes (short tiles are zero-padded)."""
    if compression == 1:
        raw = data
    elif compression == 5:
        raw = lzw_decode(data)
    elif compression in (8, 32946):
        raw = zlib.decompress(data)
    else:
        raise ValueError(f"unsupported TIFF compression {compression}")
    if predictor == 2:
        raw = undo_horizontal_predictor(raw, tile_w)
    elif predictor not in (0, 1):
        raise ValueError(f"unsupported TIFF predictor {predictor}")
    need = tile_w * tile_h
    return raw[:need] if len(raw) >= need else raw + bytes(need - len(raw))


def ifd_int(ifd: dict, tag: int, default: int | None = None) -> int:
    v = ifd.get(tag)
    if v is None:
        if default is None:
            raise KeyError(f"TIFF tag {tag} missing")
        return default
    return int(v[0])


def parse_esri_ascii(text: str) -> dict:
    """ESRI ASCII grid -> {ncols, nrows, xll, yll (lower-left cell centre), cellsize, nodata, rows (north first)}.

    Accepts both corner (xllcorner) and centre (xllcenter) headers; values become floats, nodata None.
    """
    lines = text.splitlines()
    head: dict[str, float] = {}
    k = 0
    while k < len(lines):
        parts = lines[k].split()
        if len(parts) == 2 and parts[0].replace("_", "").isalpha():
            head[parts[0].lower()] = float(parts[1])
            k += 1
        else:
            break
    ncols, nrows, cs = int(head["ncols"]), int(head["nrows"]), head["cellsize"]
    xll = head["xllcenter"] if "xllcenter" in head else head["xllcorner"] + cs / 2
    yll = head["yllcenter"] if "yllcenter" in head else head["yllcorner"] + cs / 2
    nodata = head.get("nodata_value")
    rows = []
    for line in lines[k:]:
        vals = line.split()
        if not vals:
            continue
        rows.append([None if (nodata is not None and float(v) == nodata) else float(v) for v in vals])
    if len(rows) != nrows or any(len(r) != ncols for r in rows):
        raise ValueError(f"ESRI ASCII grid: expected {nrows}x{ncols}, got {len(rows)} rows")
    return {"ncols": ncols, "nrows": nrows, "xll": xll, "yll": yll, "cellsize": cs, "nodata": nodata, "rows": rows}


# --- general GeoTIFF reader ---------------------------------------------------------------------------------------

import array  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402

TAG_SPP, TAG_SAMPLE_FORMAT, TAG_STRIP_OFFSETS, TAG_ROWS_PER_STRIP, TAG_STRIP_COUNTS, TAG_NODATA = 277, 339, 273, 278, 279, 42113
_ARRAY_CODES = {(1, 8): "B", (1, 16): "H", (1, 32): "I", (2, 8): "b", (2, 16): "h", (2, 32): "i", (3, 32): "f", (3, 64): "d"}


class GeoTiff:
    """A north-up, single-band GeoTIFF in memory (strips or tiles; none, LZW or Deflate; predictors 1, 2, 3;
    8/16/32-bit integers and 32/64-bit floats). `read(c0, r0, c1, r1)` decodes only the blocks a window touches
    and returns rows of values (nodata as None)."""

    def __init__(self, data: bytes):
        self.buf = data
        endian, big, first = tiff_header(data[:16])
        self.endian = endian
        ifd = read_ifds(data, 0, endian, big, first)[0]
        self.width, self.height = ifd_int(ifd, TAG_WIDTH), ifd_int(ifd, TAG_HEIGHT)
        self.bits = ifd_int(ifd, TAG_BPS)
        self.compression = ifd_int(ifd, TAG_COMPRESSION, 1)
        self.predictor = ifd_int(ifd, TAG_PREDICTOR, 1)
        self.fmt = ifd_int(ifd, TAG_SAMPLE_FORMAT, 1)
        self.spp = ifd_int(ifd, TAG_SPP, 1)
        if self.spp != 1:
            raise ValueError("only single-band rasters are supported")
        self.code = _ARRAY_CODES[(self.fmt, self.bits)]
        self.bytes_per = self.bits // 8
        self.tiled = TAG_TILE_W in ifd
        if self.tiled:
            self.bw, self.bh = ifd_int(ifd, TAG_TILE_W), ifd_int(ifd, TAG_TILE_H)
            self.offsets, self.counts = ifd[TAG_TILE_OFFSETS], ifd[TAG_TILE_COUNTS]
        else:
            self.bw, self.bh = self.width, ifd_int(ifd, TAG_ROWS_PER_STRIP, self.height)
            self.offsets, self.counts = ifd[TAG_STRIP_OFFSETS], ifd[TAG_STRIP_COUNTS]
        scale, tie = ifd.get(TAG_PIXEL_SCALE), ifd.get(TAG_TIEPOINT)
        if not scale or not tie:
            raise ValueError("no georeferencing tags")
        self.sx, self.sy = scale[0], scale[1]
        self.x0, self.y0 = tie[3] - tie[0] * self.sx, tie[4] + tie[1] * self.sy  # west and north edge of pixel (0, 0)
        nd = ifd.get(TAG_NODATA)
        try:
            self.nodata = float(nd) if nd not in (None, "") else None
        except ValueError:
            self.nodata = None

    def col_of(self, lon: float) -> int:
        return int(math.floor((lon - self.x0) / self.sx))

    def row_of(self, lat: float) -> int:
        return int(math.floor((self.y0 - lat) / self.sy))

    def _block(self, k: int) -> array.array:
        o, n = self.offsets[k], self.counts[k]
        data = self.buf[o:o + n]
        if self.compression == 1:
            raw = data
        elif self.compression == 5:
            raw = lzw_decode(data)
        elif self.compression in (8, 32946):
            raw = zlib.decompress(data)
        else:
            raise ValueError(f"unsupported TIFF compression {self.compression}")
        bw = self.bw
        bh = self.bh if self.tiled else min(self.bh, self.height - (k * self.bh))
        need = bw * bh * self.bytes_per
        if len(raw) < need:
            raw = raw + bytes(need - len(raw))
        raw = bytearray(raw[:need])
        bpp = self.bytes_per
        if self.predictor == 2:
            if bpp == 1:
                raw = bytearray(undo_horizontal_predictor(bytes(raw), bw))
            else:
                # Horizontal differencing works on the sample bits as unsigned integers, floats included (libtiff
                # does the same for float data written with predictor 2).
                ucode = {16: "H", 32: "I", 64: "Q"}[self.bits]
                ints = array.array(ucode)
                ints.frombytes(bytes(raw))
                if (sys.byteorder == "little") != (self.endian == "<"):
                    ints.byteswap()
                mask = (1 << self.bits) - 1
                for r in range(bh):
                    a = r * bw
                    acc = 0
                    for c in range(a, a + bw):
                        acc = (acc + ints[c]) & mask
                        ints[c] = acc
                if self.fmt == 3 or ucode.lower() != self.code.lower() or self.code in "bhi":
                    vals = array.array(self.code)
                    vals.frombytes(ints.tobytes())
                    return vals
                return ints
        elif self.predictor == 3:
            # Floating-point predictor: bytes of each row are shuffled into planes (most significant first), then
            # differenced across the row.
            row_bytes = bw * bpp
            out = bytearray(len(raw))
            for r in range(bh):
                row = bytearray(raw[r * row_bytes:(r + 1) * row_bytes])
                for i in range(bpp, row_bytes):
                    row[i] = (row[i] + row[i - bpp]) & 0xFF
                for c in range(bw):
                    for b in range(bpp):
                        # plane b holds byte b of every value in big-endian order
                        out[r * row_bytes + c * bpp + (b if self.endian == ">" else bpp - 1 - b)] = row[b * bw + c]
            raw = out
        vals = array.array(self.code)
        vals.frombytes(bytes(raw))
        native_little = sys.byteorder == "little"
        if self.predictor != 3 and native_little != (self.endian == "<"):
            vals.byteswap()
        elif self.predictor == 3 and bpp > 1:
            # the planes were put back in file byte order above, so swap if the file order differs from native
            if native_little != (self.endian == "<"):
                vals.byteswap()
        return vals

    def read(self, c0: int, r0: int, c1: int, r1: int) -> list[list]:
        """Rows r0..r1-1, columns c0..c1-1 (clamped to the raster; outside pixels are None)."""
        out = [[None] * (c1 - c0) for _ in range(r1 - r0)]
        cc0, rr0, cc1, rr1 = max(c0, 0), max(r0, 0), min(c1, self.width), min(r1, self.height)
        if cc0 >= cc1 or rr0 >= rr1:
            return out
        across = math.ceil(self.width / self.bw) if self.tiled else 1
        for br in range(rr0 // self.bh, (rr1 - 1) // self.bh + 1):
            for bc in range(cc0 // self.bw, (cc1 - 1) // self.bw + 1) if self.tiled else [0]:
                k = br * across + bc
                if not self.counts[k]:
                    continue
                blk = self._block(k)
                bw = self.bw
                brow0, bcol0 = br * self.bh, bc * self.bw
                for r in range(max(rr0, brow0), min(rr1, brow0 + self.bh)):
                    lo, hi = max(cc0, bcol0), min(cc1, bcol0 + bw)
                    seg = blk[(r - brow0) * bw + (lo - bcol0):(r - brow0) * bw + (hi - bcol0)]
                    nd = self.nodata
                    out[r - r0][lo - c0:hi - c0] = [None if (nd is not None and v == nd) or v != v else v for v in seg]
        return out
