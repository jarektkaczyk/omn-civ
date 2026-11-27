"""OSM PBF reader on a hand-encoded file: one dense-node block, one way block, one relation block."""

import struct
import unittest
import zlib

from pipeline.core import osmpbf


def varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def zz(v):
    return (v << 1) ^ (v >> 63) if v < 0 else v << 1


def field(num, wt, payload):
    key = varint(num << 3 | wt)
    if wt == 2:
        return key + varint(len(payload)) + payload
    return key + varint(payload)


def packed(vals, signed=False):
    return b"".join(varint(zz(v) if signed else v) for v in vals)


def blob_file(blocks):
    out = b""
    for raw in blocks:
        blob = field(3, 2, zlib.compress(raw))
        header = field(1, 2, b"OSMData") + field(3, 0, len(blob))
        out += struct.pack(">I", len(header)) + header + blob
    return out


def string_table(strs):
    return field(1, 2, b"".join(field(1, 2, s.encode()) for s in strs))


class PbfTest(unittest.TestCase):
    def test_read(self):
        strs = ["", "name", "Muscat", "place", "city", "highway", "primary", "outer"]
        dense = (field(1, 2, packed([10, 5], True)) + field(8, 2, packed([int(23.6e7), -1000], True))
                 + field(9, 2, packed([int(58.4e7), 2000], True)) + field(10, 2, packed([1, 2, 3, 4, 0, 0])))
        nodes = string_table(strs) + field(2, 2, field(2, 2, dense))
        way = field(1, 0, 77) + field(2, 2, packed([5])) + field(3, 2, packed([6])) + field(8, 2, packed([10, 5], True))
        ways = string_table(strs) + field(2, 2, field(3, 2, way))
        rel = (field(1, 0, 9) + field(2, 2, packed([1])) + field(3, 2, packed([2]))
               + field(8, 2, packed([7])) + field(9, 2, packed([77], True)) + field(10, 2, packed([1])))
        rels = string_table(strs) + field(2, 2, field(4, 2, rel))
        import tempfile, os
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pbf") as f:
            f.write(blob_file([nodes, ways, rels]))
        try:
            got = list(osmpbf.read(f.name))
            only_ways = [k for k, _ in osmpbf.read(f.name, "w")]
        finally:
            os.unlink(f.name)
        self.assertEqual(only_ways, ["w"])
        kinds = [k for k, _ in got]
        self.assertEqual(kinds, ["n", "n", "w", "r"])
        n1, n2 = got[0][1], got[1][1]
        self.assertEqual((n1["id"], n2["id"]), (10, 15))
        self.assertAlmostEqual(n1["lat"], 23.6, 4)
        self.assertAlmostEqual(n1["lon"], 58.4, 4)
        self.assertEqual(n1["tags"], {"name": "Muscat", "place": "city"})
        self.assertEqual(n2["tags"], {})
        self.assertEqual(got[2][1]["refs"], [10, 15])
        self.assertEqual(got[2][1]["tags"], {"highway": "primary"})
        self.assertEqual(got[3][1]["members"], [("w", 77, "outer")])


if __name__ == "__main__":
    unittest.main()
