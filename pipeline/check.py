"""Validate web/data/*.json against docs/DATA_CONTRACTS.md and report data quality.

    uv run python -m pipeline check

Part 1 checks each file's shape: required keys, types, per-cell array lengths and value ranges, cross references
(lens sources, resource types, state order). Part 2 is a data-quality report: registered population against the NCSI
total, cities on water or sharing a cell, null shares per lens, sources cited but missing. Part 3 runs builder-level
checks: any module in pipeline/build/ may define

    def check(web_dir: Path) -> list[tuple[str, str]]   # [(level, message)], level in PASS/NOTE/WARN/FAIL

A missing output should be a NOTE, not a FAIL. Every line is PASS, WARN or FAIL (NOTE for information). The exit code is
1 if anything FAILed.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .core.paths import INTERIM, WEB_DATA

LENS_NULL_WARN = 0.35  # share of Omani land hexes with a null lens value
SPARSE_LENSES = {"pop_change"}  # a ratio exists only where people lived in the first year
REQUIRED = ["world.json", "cities.json", "states.json", "nation.json", "lenses.json", "sources.json"]
OPTIONAL = ["resources.json", "counties.json", "infrastructure.json", "wonders.json"]
WATER_IDS = range(0, 4)
RELIEF_IDS = range(0, 4)
LENS_FORMATS = {"int", "pct", "float", "years", "category"}
LENS_SCALES = {"log", "linear"}
HIGHER_IS = {"good", "bad", "neutral"}
COLOR = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?([0-9a-fA-F]{2})?$")
LEVELS = ("PASS", "NOTE", "WARN", "FAIL")


# ---------------------------------------------------------------- reporting


class Report:
    """Collects PASS/WARN/FAIL/NOTE lines and prints them as they come."""

    def __init__(self, quiet: bool = False):
        self.lines: list[tuple[str, str]] = []
        self.quiet = quiet

    def _add(self, level: str, msg: str) -> None:
        self.lines.append((level, msg))
        if not self.quiet:
            print(f"  {level:4}  {msg}")

    def ok(self, msg):
        self._add("PASS", msg)

    def warn(self, msg):
        self._add("WARN", msg)

    def fail(self, msg):
        self._add("FAIL", msg)

    def note(self, msg):
        self._add("NOTE", msg)

    def section(self, title):
        if not self.quiet:
            print(f"\n[{title}]")

    def count(self, level: str) -> int:
        return sum(1 for lv, _ in self.lines if lv == level)

    @property
    def failed(self) -> bool:
        return self.count("FAIL") > 0


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _sample(items, n=5) -> str:
    items = list(items)
    more = f" ... (+{len(items) - n})" if len(items) > n else ""
    return ", ".join(str(x) for x in items[:n]) + more


def need_keys(r: Report, what: str, obj, keys) -> bool:
    """FAIL (once per object kind) if `obj` is not a dict or lacks keys. Returns True if all present."""
    if not isinstance(obj, dict):
        r.fail(f"{what}: expected an object, got {type(obj).__name__}")
        return False
    missing = [k for k in keys if k not in obj]
    if missing:
        r.fail(f"{what}: missing {', '.join(missing)}")
        return False
    return True


def check_cells(r: Report, name: str, arr, n: int, lo=None, hi=None, *, kind="int") -> bool:
    """A per-cell array: length n, every value an int (or number) within [lo, hi]."""
    if not isinstance(arr, list) or len(arr) != n:
        got = len(arr) if isinstance(arr, list) else type(arr).__name__
        r.fail(f"{name}: expected {n} values, got {got}")
        return False
    test = is_int if kind == "int" else is_num
    bad = [i for i, v in enumerate(arr) if not test(v) or (lo is not None and v < lo) or (hi is not None and v > hi)]
    if bad:
        r.fail(f"{name}: {len(bad)} values not {kind} in [{lo}, {hi}] (cells {_sample(bad)}; e.g. {arr[bad[0]]!r})")
        return False
    return True


def builder_checks() -> list[tuple[str, object]]:
    """(builder module name, check function) for every pipeline/build module that defines check(web_dir).

    Helpers without build() count too, so a module can check a file another builder writes.
    """
    import importlib
    import pkgutil

    from . import build as build_pkg

    out = []
    for m in sorted(pkgutil.iter_modules(build_pkg.__path__), key=lambda m: m.name):
        mod = importlib.import_module(f"{build_pkg.__name__}.{m.name}")
        fn = getattr(mod, "check", None)
        if callable(fn):
            out.append((m.name, fn))
    return out


def run_builder_checks(r: Report, web_dir: Path, checks=None) -> None:
    """Run each builder's check(web_dir) and add its lines to the report (prefixed with the builder name)."""
    checks = builder_checks() if checks is None else checks
    if not checks:
        return
    r.section("builder checks")
    for name, fn in checks:
        try:
            lines = fn(web_dir) or []
        except Exception as exc:  # a broken check must not hide the rest of the report
            r.fail(f"{name}: check() raised {type(exc).__name__}: {exc}")
            continue
        for item in lines:
            try:
                level, msg = item
            except (TypeError, ValueError):
                r.fail(f"{name}: check() returned {item!r}, expected (level, message)")
                continue
            level = str(level).upper()
            if level not in LEVELS:
                r.fail(f"{name}: unknown level {level!r} for: {msg}")
                continue
            r._add(level, f"{name}: {msg}")



def run_builder_checks(r: Report, web_dir: Path, checks=None) -> None:
    """Run each builder's check(web_dir) and add its lines to the report (prefixed with the builder name)."""
    checks = builder_checks() if checks is None else checks
    if not checks:
        return
    r.section("builder checks")
    for name, fn in checks:
        try:
            lines = fn(web_dir) or []
        except Exception as exc:  # a broken check must not hide the rest of the report
            r.fail(f"{name}: check() raised {type(exc).__name__}: {exc}")
            continue
        for item in lines:
            try:
                level, msg = item
            except (TypeError, ValueError):
                r.fail(f"{name}: check() returned {item!r}, expected (level, message)")
                continue
            level = str(level).upper()
            if level not in LEVELS:
                r.fail(f"{name}: unknown level {level!r} for: {msg}")
                continue
            r._add(level, f"{name}: {msg}")



# ---------------------------------------------------------------- validators


def load(r: Report, web_dir: Path, name: str, required: bool):
    path = web_dir / name
    if not path.exists():
        (r.fail if required else r.note)(f"{name}: not built")
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        r.fail(f"{name}: not valid JSON ({exc})")
        return None


def check_world(r: Report, w):
    r.section("world.json")
    if not need_keys(r, "world.json", w, ["grid", "owner", "county", "elev", "water", "relief", "cover", "states", "counties", "tables"]):
        return None
    g = w["grid"]
    n = g["cols"] * g["rows"]
    check_cells(r, "owner", w["owner"], n, -2, len(w["states"]) - 1)
    check_cells(r, "county", w["county"], n, -1, len(w["counties"]) - 1)
    check_cells(r, "elev", w["elev"], n, kind="num")
    check_cells(r, "water", w["water"], n, 0, 3)
    check_cells(r, "relief", w["relief"], n, 0, 3)
    check_cells(r, "cover", w["cover"], n, 0, 11)
    for key, arr in (w.get("pct") or {}).items():
        check_cells(r, f"pct.{key}", arr, n, 0, 100)
    owner = w["owner"]
    land = sum(1 for o in owner if o >= 0)
    r.ok(f"{n} hexes, {land} Omani land hexes, {len(w['states'])} governorates, {len(w['counties'])} wilayats")
    if not 4000 <= land <= 6200:
        r.warn(f"{land} Omani land hexes: Oman is about 309,500 km2, expected about {round(309500 / (1.5 * math.sqrt(3) * g['radius'] ** 2))}")
    stray = [i for i in range(n) if owner[i] < 0 and w["county"][i] >= 0]
    (r.fail if stray else r.ok)(f"{len(stray)} hexes have a wilayat but no Omani owner")
    for k, s in enumerate(w["states"]):
        if not any(o == k for o in owner):
            r.fail(f"governorate {s.get('name')} owns no hex")
    return {"n": n, "owner": owner, "w": w}


def check_cities(r: Report, cities, ctx):
    r.section("cities.json")
    if not isinstance(cities, list) or not cities:
        r.fail("cities.json: expected a non-empty list")
        return
    n, owner = ctx["n"], ctx["owner"]
    need = ["id", "name", "x", "y", "cell", "population", "states"]
    bad = [c.get("id") for c in cities if not all(k in c for k in need)]
    if bad:
        r.fail(f"{len(bad)} cities lack required keys ({_sample(bad)})")
    off = [c["id"] for c in cities if not (0 <= c["cell"] < n) or owner[c["cell"]] < 0]
    (r.fail if off else r.ok)(f"{len(cities)} banners; {len(off)} off Omani land")
    cells = [c["cell"] for c in cities]
    dup = len(cells) - len(set(cells))
    (r.warn if dup else r.ok)(f"{dup} seats share a hex with another seat")
    centre = [c["name"] for c in cities if c.get("placed") == "centre"]
    (r.fail if centre else r.ok)(f"{len(centre)} banners at the centre of their wilayat instead of its seat" + (f": {', '.join(centre)}" if centre else ""))
    nonpos = [c["id"] for c in cities if not is_num(c["population"]) or c["population"] <= 0]
    (r.fail if nonpos else r.ok)(f"{len(nonpos)} seats without a positive population")


def check_population(r: Report, cities, states, nation, interim_dir: Path):
    r.section("population")
    if not (isinstance(states, list) and isinstance(nation, dict)):
        return
    total = nation["nation"].get("population")
    gsum = sum(s["population"] for s in states)
    csum = sum(c["population"] for c in cities)
    (r.ok if gsum == total else r.fail)(f"governorates add up to {gsum:,}; the Sultanate total is {total:,}")
    # Banners carry wilayat figures (yearbook, end of the last year); they add up to the Sultanate at that date.
    base = nation["nation"].get("wilayat_base") or {}
    btotal = base.get("population", total)
    (r.ok if csum == btotal else r.fail)(f"banners add up to {csum:,}; the Sultanate at the wilayat date is {btotal:,}")
    # The capital is one banner for several wilayats: its population is their sum, and no wilayat is counted twice.
    caps = [c for c in cities if c.get("capital")]
    (r.ok if len(caps) == 1 else r.fail)(f"{len(caps)} capital banner(s)")
    units_path = interim_dir / "_units.json"
    if caps and caps[0].get("wilayats") and units_path.exists():
        wil = json.loads(units_path.read_text())["data"]["wilayats"]
        cap = caps[0]
        parts = sum(wil[code]["population"] for code in cap["wilayats"])
        (r.ok if parts == cap["population"] else r.fail)(
            f"{cap['name']}: {cap['population']:,} people against {parts:,} in its {len(cap['wilayats'])} wilayats")
        own = [c["id"] for c in cities if c.get("wilayat") in cap["wilayats"]]
        (r.fail if own else r.ok)(f"{len(own)} banners of wilayats inside {cap['name']}")
        spill = {s[0] for s in cap.get("spill") or []}
        clash = [c["id"] for c in cities if c["cell"] in spill]
        (r.fail if clash else r.ok)(f"{cap['name']}: {len(spill)} built-up hexes, {len(clash)} under another banner")
    path = interim_dir / "om_ncsi_yearbook.json"
    if path.exists():
        yb = json.loads(path.read_text())["data"]["sultanate_2025"]
        ref = yb["omani"] + yb["expatriate"]
        (r.ok if ref == btotal else r.fail)(f"Sultanate at the wilayat date {btotal:,} against the NCSI table 2-7 total {ref:,}")
    else:
        r.note("om_ncsi_yearbook interim missing: population not compared with the source table")
    path = interim_dir / "om_ncsi_bulletin.json"
    if path.exists():
        bt = json.loads(path.read_text())["data"]["population"]["total"]["population"]
        (r.ok if bt == total else r.fail)(f"nation population {total:,} against the NCSI bulletin total {bt:,}")
    else:
        r.note("om_ncsi_bulletin interim missing: the national total not compared with the source table")


def check_lenses(r: Report, lf, ctx, sources):
    r.section("lenses.json")
    if not need_keys(r, "lenses.json", lf, ["groups", "lenses"]):
        return
    n, owner = ctx["n"], ctx["owner"]
    land = [i for i in range(n) if owner[i] >= 0]
    groups = {g["id"] for g in lf["groups"]}
    ids = set()
    for l in lf["lenses"]:
        name = l.get("id", "?")
        if not need_keys(r, f"lens {name}", l, ["id", "group", "name", "unit", "format", "scale", "domain", "ramp", "higher_is", "source", "description", "values"]):
            continue
        if name in ids:
            r.fail(f"lens {name}: duplicate id")
        ids.add(name)
        if l["group"] not in groups:
            r.fail(f"lens {name}: group {l['group']!r} not in groups")
        if l["format"] not in LENS_FORMATS or l["scale"] not in LENS_SCALES or l["higher_is"] not in HIGHER_IS:
            r.fail(f"lens {name}: bad format, scale or higher_is")
        if not (isinstance(l["ramp"], list) and len(l["ramp"]) >= 2 and all(COLOR.match(c) for c in l["ramp"])):
            r.fail(f"lens {name}: bad ramp")
        if not (isinstance(l["domain"], list) and len(l["domain"]) == 2 and l["domain"][0] < l["domain"][1]):
            r.fail(f"lens {name}: bad domain {l['domain']!r}")
        if l["source"] not in sources:
            r.fail(f"lens {name}: source {l['source']!r} is not in sources.json")
        vals = l["values"]
        if not isinstance(vals, list) or len(vals) != n:
            r.fail(f"lens {name}: expected {n} values")
            continue
        off = [i for i in range(n) if owner[i] < 0 and vals[i] is not None]
        if off:
            r.fail(f"lens {name}: {len(off)} values off Omani land")
        nulls = sum(1 for i in land if vals[i] is None) / len(land)
        if any(isinstance(vals[i], float) and not math.isfinite(vals[i]) for i in land):
            r.fail(f"lens {name}: non-finite value")
        (r.warn if nulls > LENS_NULL_WARN and name not in SPARSE_LENSES else r.ok)(f"lens {name}: {100 * (1 - nulls):.0f}% of land hexes have a value")
    r.note(f"{len(lf['lenses'])} lenses in {len(groups)} groups")
    if len(lf["lenses"]) < 20:
        r.warn(f"{len(lf['lenses'])} lenses; the target is at least 20")


def check_sources(r: Report, sources):
    r.section("sources.json")
    if not isinstance(sources, list) or not sources:
        r.fail("sources.json: expected a non-empty list")
        return set()
    ids = set()
    for s in sources:
        need_keys(r, f"source {s.get('id')}", s, ["id", "title", "publisher", "homepage", "license", "description", "vintage", "files"])
        ids.add(s.get("id"))
        if not s.get("vintage"):
            r.warn(f"source {s.get('id')}: no vintage (not processed?)")
        if not s.get("files"):
            r.warn(f"source {s.get('id')}: cites no raw files")
    r.ok(f"{len(ids)} sources")
    return ids


def check_layers(r: Report, web_dir: Path, ctx, sources):
    r.section("map layers")
    n, owner = ctx["n"], ctx["owner"]
    res = load(r, web_dir, "resources.json", False)
    if res:
        types = {t["id"] for t in res["types"]}
        bad = [i["id"] for i in res["items"] if i["type"] not in types or not (0 <= i["cell"] < n)]
        (r.fail if bad else r.ok)(f"resources: {len(res['items'])} items, {len(bad)} with an unknown type or cell")
        for s in res.get("sources", []):
            if s not in sources:
                r.fail(f"resources: source {s!r} is not in sources.json")
    inf = load(r, web_dir, "infrastructure.json", False)
    if inf:
        bad = [x for x in inf["roads"] + inf["rail"] if not (0 <= x[0] < n and 0 <= x[1] < n)]
        (r.fail if bad else r.ok)(f"infrastructure: {len(inf['roads'])} road links, {len(inf['rail'])} rail links, {len(inf['ports'])} ports, {len(inf['airports'])} airports")
    won = load(r, web_dir, "wonders.json", False)
    if won:
        bad = [x["id"] for x in won["wonders"] if not (0 <= x["cell"] < n)]
        (r.fail if bad else r.ok)(f"wonders: {len(won['wonders'])} sites, {len(bad)} with a bad cell")
    cnt = load(r, web_dir, "counties.json", False)
    if cnt:
        w = ctx["w"]
        (r.ok if len(cnt["rows"]) == len(w["counties"]) else r.fail)(f"counties: {len(cnt['rows'])} wilayat rows")


def run(web_dir: Path = WEB_DATA, interim_dir: Path = INTERIM, checks=None) -> Report:
    r = Report()
    docs = {name: load(r, web_dir, name, name in REQUIRED) for name in REQUIRED + OPTIONAL}
    ctx = check_world(r, docs["world.json"]) if docs["world.json"] else None
    sources = check_sources(r, docs["sources.json"]) if docs["sources.json"] else set()
    if ctx and docs["cities.json"]:
        check_cities(r, docs["cities.json"], ctx)
    if docs["cities.json"] and docs["states.json"] and docs["nation.json"]:
        check_population(r, docs["cities.json"], docs["states.json"], docs["nation.json"], interim_dir)
    if ctx and docs["lenses.json"]:
        check_lenses(r, docs["lenses.json"], ctx, sources)
    if ctx:
        check_layers(r, web_dir, ctx, sources)
    run_builder_checks(r, web_dir, checks)
    return r


def main(web_dir: Path = WEB_DATA, interim_dir: Path = INTERIM) -> int:
    r = run(web_dir, interim_dir)
    print(f"\ncheck: {r.count('PASS')} pass, {r.count('WARN')} warn, {r.count('FAIL')} fail")
    return 1 if r.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
