"""GeoTIFF reader: a small float32 raster with tiles, Deflate and the floating-point predictor."""

import struct
import unittest
import zlib

from pipeline.core.raster import GeoTiff


def tiff(values, width, height, tile, predictor=1):
    """Little-endian tiled GeoTIFF, float32, Deflate; pixel (0,0) at lon 50, lat 30, 0.5 degree pixels."""
    tiles = []
    across, down = -(-width // tile), -(-height // tile)
    for tr in range(down):
        for tc in range(across):
            rows = []
            for r in range(tile):
                row = []
                for c in range(tile):
                    rr, cc = tr * tile + r, tc * tile + c
                    row.append(values[rr][cc] if rr < height and cc < width else 0.0)
                rows.append(row)
            raw = b"".join(struct.pack("<f", v) for row in rows for v in row)
            if predictor == 3:
                out = bytearray()
                for row in rows:
                    rb = b"".join(struct.pack("<f", v) for v in row)
                    planes = bytearray(len(rb))
                    for c in range(tile):
                        for b in range(4):
                            planes[b * tile + c] = rb[c * 4 + (3 - b)]
                    for i in range(len(planes) - 1, 3, -1):
                        planes[i] = (planes[i] - planes[i - 4]) & 0xFF
                    out += planes
                raw = bytes(out)
            tiles.append(zlib.compress(raw))
    entries = []
    data = b""
    n_entries = 13
    ifd_size = 2 + n_entries * 12 + 4
    base = 8 + ifd_size
    offs, counts, pos = [], [], base
    for t in tiles:
        offs.append(pos)
        counts.append(len(t))
        pos += len(t)
    extra_pos = pos
    tile_offs = struct.pack("<%dI" % len(offs), *offs)
    tile_counts = struct.pack("<%dI" % len(counts), *counts)
    scale = struct.pack("<3d", 0.5, 0.5, 0.0)
    tie = struct.pack("<6d", 0, 0, 0, 50.0, 30.0, 0)

    def ent(tag, typ, cnt, val):
        return struct.pack("<HHII", tag, typ, cnt, val)

    p = extra_pos
    e = [ent(256, 4, 1, width), ent(257, 4, 1, height), ent(258, 3, 1, 32), ent(259, 3, 1, 8), ent(317, 3, 1, predictor),
         ent(322, 3, 1, tile), ent(323, 3, 1, tile), ent(324, 4, len(offs), p), ent(325, 4, len(counts), p + len(tile_offs)),
         ent(339, 3, 1, 3), ent(33550, 12, 3, p + len(tile_offs) + len(tile_counts)),
         ent(33922, 12, 6, p + len(tile_offs) + len(tile_counts) + len(scale)), ent(277, 3, 1, 1)]
    e.sort(key=lambda x: struct.unpack("<H", x[:2])[0])
    ifd = struct.pack("<H", len(e)) + b"".join(e) + struct.pack("<I", 0)
    return b"II*\x00" + struct.pack("<I", 8) + ifd + b"".join(tiles) + tile_offs + tile_counts + scale + tie


class GeoTiffTest(unittest.TestCase):
    def check(self, predictor):
        w, h = 5, 4
        values = [[r * 10 + c + 0.25 for c in range(w)] for r in range(h)]
        g = GeoTiff(tiff(values, w, h, 2, predictor))
        self.assertEqual((g.width, g.height, g.bits, g.fmt), (5, 4, 32, 3))
        self.assertEqual(g.col_of(51.2), 2)
        self.assertEqual(g.row_of(29.1), 1)
        got = g.read(1, 1, 4, 3)
        self.assertEqual(got, [values[1][1:4], values[2][1:4]])
        out = g.read(-1, 0, 2, 1)  # a window that starts outside the raster
        self.assertEqual(out, [[None, values[0][0], values[0][1]]])

    def test_plain(self):
        self.check(1)

    def test_float_predictor(self):
        self.check(3)


if __name__ == "__main__":
    unittest.main()
