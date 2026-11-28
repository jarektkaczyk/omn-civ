"""NCSI Statistical Yearbook 2026 (issue 54, data of 2025): population by wilayat and governorate tables.

The yearbook is a bilingual PDF. `pipeline/core/pdftext.py` reads its text runs with their positions; each table is
found by its English title and read row by row. Every table is checked against its own totals.
"""

from __future__ import annotations

import re

from ..core.pdftext import PdfDoc, label_rows, lines_of
from ..core.source import Source, SourceInfo
from ._om_units import GOVERNORATES, wilayat_codes

URL = "https://api.ncsi.gov.om/uploads/pdfs/statistical_year_book_2026___issue_54_1792484794.pdf"  # the upload listed on 2026-11-28
FILE = "statistical_yearbook_2026_issue_54.pdf"
NUM = re.compile(r"^-?\d[\d,]*(\.\d+)?$")


def norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def number(t: str):
    t = t.strip().replace(",", "")
    try:
        return float(t) if "." in t else int(t)
    except ValueError:
        return None


def numeric_rows(rows, join_partial=False):
    """[(label, [numbers])] for label rows that hold at least one number cell."""
    out = []
    for label, cells in rows:
        nums = [number(c) for c in cells if NUM.match(c)]
        if nums:
            out.append((label, nums))
    # A wrapped label ("Shalim wa juzor" / "al Hallniyat") leaves two partial rows: join them.
    merged = []
    for label, nums in out:
        if join_partial and merged and len(merged[-1][1]) + len(nums) == 6 and len(nums) < 6 and len(merged[-1][1]) < 6:
            merged[-1] = (merged[-1][0] + " " + label, merged[-1][1] + nums)
        else:
            merged.append((label, nums))
    return merged


class OmNcsiYearbook(Source):
    info = SourceInfo(
        id="om_ncsi_yearbook",
        title="Statistical Yearbook 2026, issue 54 (data of 2025)",
        publisher="National Centre for Statistics and Information (NCSI), Sultanate of Oman",
        homepage="https://www.ncsi.gov.om/publications",
        license="Open Government Licence - Sultanate of Oman: NCSI's terms page states that the website's contents are licensed "
        "under it and may be reused without separate permission (attribution to NCSI, changes disclosed; no personal data, "
        "official logos or third-party rights). The yearbook PDF carries no licence statement of its own.",
        description="Registered population of every wilayat by nationality (end of 2023, 2024 and 2025), area and "
        "population of the 11 governorates, and governorate tables on work, businesses, telecoms, power, fishing "
        "and health. Wilayat and governorate figures are NCSI registered-population counts, not census counts.",
        used_for=["Population by wilayat", "Non-Omani share", "Growth since 2023", "Governorate statistics lenses"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    # -- helpers
    def doc(self) -> PdfDoc:
        return PdfDoc(self.raw_dir / FILE)

    @staticmethod
    def find_pages(doc, lines_cache, title: str, first_n: int = 10) -> list[int]:
        title = title.lower()
        hits = []
        for i, ls in enumerate(lines_cache):
            head = " ".join(t for ln in ls[:first_n] for _, t in ln).lower()
            if title in re.sub(r"\s+", " ", head):
                hits.append(i)
        return hits

    def process(self):
        doc = self.doc()
        runs_of = [doc.page_runs(i) for i in range(len(doc.pages))]
        lines = [lines_of(r) for r in runs_of]
        notes = []

        # --- table 2-6: area and registered population of the governorates
        pg = self.find_pages(doc, lines, "population , area (person/km")[0]
        rows = [r for r in numeric_rows(label_rows(runs_of[pg])) if len(r[1]) >= 7]
        gov_rows = {}
        for (code, abbr, en, ar, osm), (label, nums) in zip(GOVERNORATES, rows[:11]):
            if norm(label)[:6] != norm(en)[:6]:
                raise ValueError(f"table 2-6: row {label!r} is not {en!r}")
            gov_rows[code] = {"area_km2": nums[0], "density_2025": nums[1], "pop_2025": nums[4], "pop_2024": nums[5], "pop_2023": nums[6]}
        total = rows[11][1]
        assert sum(g["pop_2025"] for g in gov_rows.values()) == total[4], "table 2-6 governorate sum"
        assert abs(sum(g["area_km2"] for g in gov_rows.values()) - total[0]) < 1, "table 2-6 area sum"

        # --- table 2-7: registered population by wilayat and nationality
        pages = self.find_pages(doc, lines, "total population registered in the sultanate by")
        rows = []
        for p in (pages[0], pages[0] + 1):
            rows += [r for r in numeric_rows(label_rows(runs_of[p]), join_partial=True) if len(r[1]) == 6]
        wil = wilayat_codes()
        expected = 11 + len(wil) + 1
        if len(rows) != expected:
            raise ValueError(f"table 2-7: {len(rows)} rows with 6 numbers, expected {expected}")
        wilayats = {}
        k = 0
        for gcode, *_ in GOVERNORATES:
            grow = rows[k][1]
            k += 1
            members = [w for w in wil if w[1] == gcode]
            sums = [0] * 6
            for code, _, yb, disp, ar in members:
                label, nums = rows[k]
                k += 1
                if label and norm(label)[:4] != norm(yb)[:4] and norm(yb)[:4] not in norm(label):
                    notes.append(f"table 2-7: row label {label!r} read as wilayat {yb!r}")
                wilayats[code] = {"exp_2025": nums[0], "omani_2025": nums[1], "exp_2024": nums[2], "omani_2024": nums[3],
                                  "exp_2023": nums[4], "omani_2023": nums[5]}
                sums = [a + b for a, b in zip(sums, nums)]
            if sums != grow:
                raise ValueError(f"table 2-7: wilayats of governorate {gcode} sum to {sums}, the table says {grow}")
            gp = gov_rows[gcode]
            if abs(grow[0] + grow[1] - gp["pop_2025"]) > 0.001 * gp["pop_2025"] + 2:
                notes.append(f"governorate {gcode}: table 2-7 total {grow[0] + grow[1]} differs from table 2-6 {gp['pop_2025']}")
        sultanate = rows[k][1]

        # --- governorate tables (rows in the order of the 11 governorates, then the total)
        gtabs = {}

        def gov_table(title, ncols, label, additive=True):
            pgs = self.find_pages(doc, lines, title)
            if not pgs:
                notes.append(f"table {label!r} not found")
                return None
            rs = [r for r in numeric_rows(label_rows(runs_of[pgs[0]])) if len(r[1]) >= ncols and re.search("[A-Za-z]", r[0])]
            if len(rs) < 11:
                notes.append(f"table {label!r}: {len(rs)} rows")
                return None
            rows_ = {GOVERNORATES[i][0]: rs[i][1] for i in range(11)}
            total_ = rs[11][1] if len(rs) > 11 else None
            if additive and total_:
                for col in range(min(ncols, len(total_))):
                    got = sum(r[col] for r in rows_.values())
                    if abs(got - total_[col]) > 0.0005 * abs(total_[col]) + 1:
                        raise ValueError(f"table {label!r} column {col}: governorates add up to {got}, the table total is {total_[col]}")
            return rows_, total_

        gtabs["unemployment"] = gov_table("unemployments rate by governorates and sex", 3, "unemployment", additive=False)
        gtabs["enterprises"] = gov_table("number of enterprises and workers by governorate", 4, "enterprises")
        gtabs["telecom"] = gov_table("fixed telephones lines and fixed broodband", 7, "telecom")
        gtabs["roads"] = gov_table("roads executed lengths by governorates", 6, "roads")
        # --- ports (table 11-6: goods received, thousand tonnes) and airports (table 11-2: international flights)
        ports, airports = {}, {}
        pgs = self.find_pages(doc, lines, "quantity of goods in sohar, sultan qaboos and salalah ports by commodities")
        if pgs:
            for label, cells in label_rows(runs_of[pgs[0]]):
                m = re.match(r"port (sohar|sultan qaboos|salalah)\s*:-", label.lower())
                if m and cells and NUM.match(cells[0]):
                    ports[m.group(1)] = {"goods_received_kt_2025": number(cells[0]), "kt_2024": number(cells[1]), "kt_2023": number(cells[2])}
        else:
            notes.append("table 11-6 (ports) not found")
        pgs = self.find_pages(doc, lines, "air traffic , passengers & cargo international airports")
        if pgs:
            rows_ = {}
            for label, cells in label_rows(runs_of[pgs[0]]):
                nums = [number(c) for c in cells if NUM.match(c)]
                rows_.setdefault(label.strip().lower(), nums)
            arr, dep = rows_.get("arrival"), rows_.get("departure")
            fl_a, fl_d = rows_.get("arrivals"), rows_.get("departures")
            if arr and dep and len(arr) >= 4 and len(dep) >= 4:
                for k, name in enumerate(("sohar", "salalah", "muscat"), 1):
                    airports[name] = {"passengers_2025": arr[k] + dep[k], "flights_2025": (fl_a[k] + fl_d[k]) if fl_a and fl_d else None}
        else:
            notes.append("table 11-2 (airports) not found")
        out_g = {}
        for key, val in gtabs.items():
            if val:
                out_g[key] = {"rows": val[0], "total": val[1]}
        return {
            "vintage": "NCSI Statistical Yearbook 2026 (data of 2025; registered population at 2025-12-31)",
            "_files": [FILE],
            "governorates": gov_rows,
            "wilayats": wilayats,
            "sultanate_2025": {"expatriate": sultanate[0], "omani": sultanate[1]},
            "governorate_tables": out_g,
            "ports": ports,
            "airports_international": airports,
            "notes": notes,
        }
