"""NCSI Monthly Statistical Bulletin, newest issue: registered population and job seekers by governorate.

The bulletin is the newest NCSI release of the governorate figures. Table 1 gives the registered population of the 11
governorates by nationality at the end of the last month, the month before, the same month a year earlier and the end
of the last year. Table 20 gives the job seekers rate (the yearbook's unemployment rate) by governorate. Wilayat
figures exist only in the yearly Statistical Yearbook (`om_ncsi_yearbook`).

`fetch` reads the publication list in the NCSI home page (its Next.js page data) and downloads the newest issue whose
English title starts with "Monthly Statistical Bulletin". The issue of month M carries the data of the end of month
M - 1. Rerun `fetch om_ncsi_bulletin --force` to move to a newer issue.
"""

from __future__ import annotations

import json
import re

from ..core.pdftext import PdfDoc, lines_of
from ..core.source import Source, SourceInfo
from ._om_units import GOVERNORATES

HOME = "https://www.ncsi.gov.om/en"
HOME_FILE = "ncsi_home.html"
PDF_FILE = "monthly_statistical_bulletin.pdf"
PDF_BASE = "https://api.ncsi.gov.om/uploads/pdfs/"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
# The table titles carry their number; the contents page lists the same titles without it.
POP_TITLE = r"(?<!\d)1\s*-\s*Total Population Registered By Governorate And Nationality"
NUM = re.compile(r"^-?\d[\d,]*(\.\d+)?$")


def number(t: str):
    t = t.strip().replace(",", "")
    return float(t) if "." in t else int(t)


def publications(html: str) -> list[dict]:
    """The publication list in the NCSI home page's Next.js data."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("NCSI home page: no __NEXT_DATA__ block")
    props = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
    items = (props.get("publishedPublicationData") or props.get("publicationData") or {}).get("items") or []
    return [i for i in items if isinstance(i, dict)]


def newest_bulletin(items: list[dict]) -> dict:
    """The newest Monthly Statistical Bulletin: {title, pdf, issue: "YYYY-MM", data_month: "YYYY-MM", published}."""
    found = []
    for it in items:
        title = re.sub(r"\s*:\s*", ": ", re.sub(r"\s+", " ", str(it.get("title_en") or ""))).strip()
        if not title.lower().startswith("monthly statistical bulletin") or not it.get("pdf_file"):
            continue
        m = re.search(r"(" + "|".join(MONTHS) + r")\s*(20\d\d)", title.lower())
        if not m:
            continue
        year, month = int(m.group(2)), MONTHS.index(m.group(1)) + 1
        dy, dm = (year, month - 1) if month > 1 else (year - 1, 12)
        found.append({"title": title, "pdf": str(it["pdf_file"]), "issue": f"{year}-{month:02d}",
                      "data_month": f"{dy}-{dm:02d}", "published": str(it.get("created_at") or "")[:10]})
    if not found:
        raise ValueError("NCSI home page: no Monthly Statistical Bulletin in the publication list")
    return max(found, key=lambda b: (b["issue"], b["published"]))


def page_lines(doc: PdfDoc, index: int) -> list[list[str]]:
    return [[t for _, t in ln] for ln in lines_of(doc.page_runs(index))]


def numbers_of(line: list[str]) -> list:
    return [number(t) for t in line if NUM.match(t.strip())]


def find_page(doc: PdfDoc, pattern: str) -> int:
    rx = re.compile(pattern, re.I)
    for i in range(len(doc.pages)):
        text = " ".join(" ".join(ln) for ln in page_lines(doc, i))
        if rx.search(re.sub(r"\s+", " ", text)):
            return i
    raise ValueError(f"bulletin: no page matches {pattern!r}")


def read_population(doc: PdfDoc) -> dict:
    """Table 1. Each data row: change %, total a year earlier, [total, expatriate, Omani] of the last month and of
    the month before, total at the end of the last year. 11 governorate rows, then the total."""
    pg = find_page(doc, POP_TITLE)
    rows = [nums for nums in (numbers_of(ln) for ln in page_lines(doc, pg)) if len(nums) == 9]
    if len(rows) != len(GOVERNORATES) + 1:
        raise ValueError(f"bulletin table 1: {len(rows)} rows of 9 numbers, expected {len(GOVERNORATES) + 1}")
    out = {}
    for (code, *_), r in zip(GOVERNORATES + [("total",)], rows):
        change, year_ago, total, exp, omani, p_total, p_exp, p_omani, dec = r
        if total != exp + omani or p_total != p_exp + p_omani:
            raise ValueError(f"bulletin table 1, {code}: total is not Omani plus expatriate ({r})")
        if abs((total / year_ago - 1) * 100 - change) > 0.06:
            raise ValueError(f"bulletin table 1, {code}: the change column does not match the columns read as months ({r})")
        out[code] = {"population": total, "omani": omani, "expatriate": exp, "prev_month": p_total,
                     "prev_month_omani": p_omani, "prev_month_expatriate": p_exp, "year_ago": year_ago,
                     "end_of_last_year": dec, "change_pct": change}
    for key in ("population", "omani", "expatriate", "prev_month", "year_ago", "end_of_last_year"):
        got = sum(out[g[0]][key] for g in GOVERNORATES)
        if got != out["total"][key]:
            raise ValueError(f"bulletin table 1: governorates add up to {got} {key}, the total row says {out['total'][key]}")
    return out


def read_job_seekers(doc: PdfDoc) -> dict:
    """Table 20. Rows by governorate: total, female, male of the last month, the same of the month before, the
    total of the last year (percent). 11 governorate rows, then the total."""
    pg = find_page(doc, r"\b20\s*-\s*Jobs Seekers Rate by Governorates")
    lines = page_lines(doc, pg)
    start = next(k for k, ln in enumerate(lines) if "by governorates" in " ".join(ln).lower())
    rows = []
    for ln in lines[start + 1:]:
        nums = numbers_of(ln)
        if len(nums) == 7:
            rows.append(nums)
        if len(rows) == len(GOVERNORATES) + 1:
            break
    if len(rows) != len(GOVERNORATES) + 1:
        raise ValueError(f"bulletin table 20: {len(rows)} governorate rows, expected {len(GOVERNORATES) + 1}")
    return {code: {"total": r[0], "female": r[1], "male": r[2], "prev_month": r[3], "last_year": r[6]}
            for (code, *_), r in zip(GOVERNORATES + [("total",)], rows)}


class OmNcsiBulletin(Source):
    info = SourceInfo(
        id="om_ncsi_bulletin",
        title="Monthly Statistical Bulletin (newest issue)",
        publisher="National Centre for Statistics and Information (NCSI), Sultanate of Oman",
        homepage="https://www.ncsi.gov.om/publications",
        license="Open Government Licence - Sultanate of Oman: NCSI's terms page states that the website's contents are licensed "
        "under it and may be reused without separate permission (attribution to NCSI, changes disclosed; no personal data, "
        "official logos or third-party rights). The bulletin PDF carries no licence statement of its own.",
        description="Registered population of the 11 governorates and of the Sultanate by nationality at the end of "
        "the last month (table 1), and the job seekers rate by governorate (table 20). NCSI registered-population "
        "counts, not census counts.",
        used_for=["Registered residents of Oman and of each governorate", "Unemployment rate by governorate"],
    )

    def fetch(self, force=False):
        home = self.download(HOME, HOME_FILE, force=force)
        b = newest_bulletin(publications(home.read_text(encoding="utf-8", errors="replace")))
        self.download(PDF_BASE + b["pdf"], PDF_FILE, force=force, expect_binary=True)

    def process(self):
        b = newest_bulletin(publications((self.raw_dir / HOME_FILE).read_text(encoding="utf-8", errors="replace")))
        doc = PdfDoc(self.raw_dir / PDF_FILE)
        pop = read_population(doc)
        jobs = read_job_seekers(doc)
        y, m = b["data_month"].split("-")
        month_abbr = MONTHS[int(m) - 1][:3]
        head = " ".join(" ".join(ln) for ln in page_lines(doc, find_page(doc, POP_TITLE)))
        if not re.search(rf"\b{month_abbr}\w*\.?\s*{y}\b", head, re.I):
            raise ValueError(f"bulletin {b['title']!r}: table 1 does not name {month_abbr} {y}")
        return {
            "vintage": f"NCSI {b['title']} (registered population at the end of {b['data_month']})",
            "_files": [HOME_FILE, PDF_FILE],
            "title": b["title"], "issue": b["issue"], "published": b["published"], "pdf": PDF_BASE + b["pdf"],
            "month": b["data_month"],
            "population": pop,
            "job_seekers": jobs,
        }
