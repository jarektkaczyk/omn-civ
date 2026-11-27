"""PDF text extraction on a tiny hand-made PDF (no external files)."""

import unittest
import zlib

from pipeline.core.pdftext import PdfDoc, label_rows, lines_of


def make_pdf(content: bytes) -> bytes:
    objs = []
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objs.append(b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>")
    comp = zlib.compress(content)
    objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(comp) + comp + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = b"%PDF-1.5\n"
    for k, o in enumerate(objs, 1):
        out += b"%d 0 obj\n" % k + o + b"\nendobj\n"
    return out + b"trailer << /Root 1 0 R >>\n%%EOF"


class PdfTextTest(unittest.TestCase):
    def test_rows_of_a_table(self):
        content = (
            b"BT /F1 10 Tf 1 0 0 1 50 700 Tm (Muscat) Tj ET\n"
            b"BT /F1 10 Tf 1 0 0 1 200 700 Tm (1,532,486) Tj ET\n"
            b"BT /F1 10 Tf 1 0 0 1 280 700 Tm [(5)-300(4,000)] TJ ET\n"
            b"BT /F1 10 Tf 1 0 0 1 50 680 Tm (Dhofar) Tj ET\n"
            b"BT /F1 10 Tf 1 0 0 1 200 676 Tm (532,897) Tj ET\n"  # a cell 4 points off its row
        )
        doc = PdfDoc(make_pdf(content))
        self.assertEqual(len(doc.pages), 1)
        runs = doc.page_runs(0)
        self.assertEqual([r[2] for r in runs][:2], ["Muscat", "1,532,486"])
        rows = label_rows(runs)
        self.assertEqual(rows[0][0], "Muscat")
        self.assertEqual(rows[0][1][0], "1,532,486")
        self.assertIn("5 4,000", rows[0][1])
        self.assertEqual(rows[1], ("Dhofar", ["532,897"]))
        lines = lines_of(runs)
        self.assertEqual(lines[0][0][1], "Muscat")

    def test_rotated_page(self):
        content = b"BT /F1 10 Tf 0 1 -1 0 100 50 Tm (Rows) Tj ET\n"
        doc = PdfDoc(make_pdf(content))
        runs = doc.page_runs(0)
        self.assertEqual(runs[0][4], 90)
        self.assertEqual(lines_of(runs)[0][0][1], "Rows")


if __name__ == "__main__":
    unittest.main()
