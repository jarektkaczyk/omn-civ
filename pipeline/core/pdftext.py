"""Small PDF text extractor, standard library only.

Enough for the statistical tables NCSI publishes (InDesign and Word exports): it finds every indirect object, opens
object streams, walks the page tree and returns the text runs of a page with their positions, decoded through the
fonts' ToUnicode maps. It does not render anything and does not handle encryption or scanned pages.

    doc = PdfDoc(path_or_bytes)
    for page_no in range(len(doc.pages)):
        runs = doc.page_runs(page_no)         # [(x, y, text)]
        lines = lines_of(runs)                # [[(x, text), ...]] top to bottom, left to right
"""

from __future__ import annotations

import math
import re
import zlib
from pathlib import Path

_WS = b" \t\r\n\x0c\x00"
_DELIM = b"()<>[]{}/%"


class Ref:
    __slots__ = ("num",)

    def __init__(self, num: int):
        self.num = num

    def __repr__(self):
        return f"Ref({self.num})"


class Name(str):
    pass


class Op(str):
    pass


def tokenize(buf: bytes, pos: int = 0, end: int | None = None):
    """Yield PDF tokens: numbers, Name, bytes (strings), Op, and the markers '[', ']', '<<', '>>'."""
    n = len(buf) if end is None else end
    while pos < n:
        c = buf[pos:pos + 1]
        if c in (b" ", b"\t", b"\r", b"\n", b"\x0c", b"\x00"):
            pos += 1
        elif c == b"%":
            while pos < n and buf[pos] not in b"\r\n":
                pos += 1
        elif c == b"/":
            j = pos + 1
            while j < n and buf[j] not in _WS and buf[j] not in _DELIM:
                j += 1
            raw = buf[pos + 1:j]
            raw = re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), raw)
            yield Name(raw.decode("latin-1"))
            pos = j
        elif c == b"(":
            depth, j, out = 1, pos + 1, bytearray()
            while j < n and depth:
                b = buf[j]
                if b == 0x5C:  # backslash
                    j += 1
                    e = buf[j:j + 1]
                    if e in b"nrtbf":
                        out.append({b"n": 10, b"r": 13, b"t": 9, b"b": 8, b"f": 12}[e])
                    elif e in b"01234567":
                        k = j
                        while k < j + 3 and k < n and buf[k:k + 1] in b"01234567" and buf[k:k + 1]:
                            k += 1
                        out.append(int(buf[j:k], 8) & 0xFF)
                        j = k - 1
                    elif e in (b"\r", b"\n"):
                        if e == b"\r" and buf[j + 1:j + 2] == b"\n":
                            j += 1
                    else:
                        out += e
                elif b == 0x28:
                    depth += 1
                    out.append(b)
                elif b == 0x29:
                    depth -= 1
                    if depth:
                        out.append(b)
                else:
                    out.append(b)
                j += 1
            yield bytes(out)
            pos = j
        elif c == b"<":
            if buf[pos + 1:pos + 2] == b"<":
                yield "<<"
                pos += 2
            else:
                j = buf.index(b">", pos)
                hexs = re.sub(rb"\s", b"", buf[pos + 1:j])
                if len(hexs) % 2:
                    hexs += b"0"
                yield bytes.fromhex(hexs.decode("ascii"))
                pos = j + 1
        elif c == b">":
            if buf[pos + 1:pos + 2] == b">":
                yield ">>"
                pos += 2
            else:
                pos += 1
        elif c in (b"[", b"]"):
            yield c.decode()
            pos += 1
        elif c in (b"{", b"}", b")"):
            pos += 1
        else:
            j = pos
            while j < n and buf[j] not in _WS and buf[j] not in _DELIM:
                j += 1
            tok = buf[pos:j]
            pos = j
            try:
                yield int(tok)
            except ValueError:
                try:
                    yield float(tok)
                except ValueError:
                    yield Op(tok.decode("latin-1"))


def parse_value(toks: list, i: int):
    """Parse one object from a token list at index i. Returns (value, next index). R refs are folded in."""
    t = toks[i]
    if t == "<<":
        d, i = {}, i + 1
        while toks[i] != ">>":
            key = toks[i]
            val, i = parse_value(toks, i + 1)
            d[str(key)] = val
        return d, i + 1
    if t == "[":
        a, i = [], i + 1
        while toks[i] != "]":
            v, i = parse_value(toks, i)
            a.append(v)
        return a, i + 1
    if isinstance(t, int) and i + 2 < len(toks) and isinstance(toks[i + 1], int) and isinstance(toks[i + 2], Op) and toks[i + 2] == "R":
        return Ref(t), i + 3
    if isinstance(t, Op):
        return {"true": True, "false": False, "null": None}.get(str(t), str(t)), i + 1
    return t, i + 1


def parse_object(buf: bytes) -> object:
    toks = list(tokenize(buf))
    return parse_value(toks, 0)[0] if toks else None


class PdfDoc:
    def __init__(self, src):
        self.buf = Path(src).read_bytes() if not isinstance(src, (bytes, bytearray)) else bytes(src)
        self.raw: dict[int, tuple[int, int]] = {}  # object number -> (start of body, end of body)
        self.objs: dict[int, object] = {}
        self.stream_pos: dict[int, tuple[int, int]] = {}
        self._scan()
        self._objstm()
        self.pages = self._page_list()
        self._fonts: dict[int, dict] = {}

    # ---- object access
    def _scan(self):
        b = self.buf
        for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b", b):
            num = int(m.group(1))
            start = m.end()
            end = b.find(b"endobj", start)
            if end < 0:
                continue
            self.raw[num] = (start, end)  # later definitions replace earlier ones (incremental updates)
            self.objs.pop(num, None)
            self.stream_pos.pop(num, None)

    def _body(self, num: int):
        if num in self.objs:
            return self.objs[num]
        if num not in self.raw:
            return None
        start, end = self.raw[num]
        b = self.buf
        sidx = b.find(b"stream", start, end)
        head_end = sidx if sidx >= 0 else end
        # A stream's dictionary ends before the 'stream' keyword; strings could contain it, but not in practice.
        val = parse_object(b[start:head_end])
        if sidx >= 0:
            ds = sidx + 6
            if b[ds:ds + 2] == b"\r\n":
                ds += 2
            elif b[ds:ds + 1] in (b"\n", b"\r"):
                ds += 1
            de = b.rfind(b"endstream", ds, end)
            self.stream_pos[num] = (ds, de if de >= 0 else end)
        self.objs[num] = val
        return val

    def get(self, v):
        while isinstance(v, Ref):
            v = self._body(v.num)
        return v

    def stream(self, num_or_ref) -> bytes:
        num = num_or_ref.num if isinstance(num_or_ref, Ref) else num_or_ref
        d = self._body(num)
        if num not in self.stream_pos:
            return b""
        ds, de = self.stream_pos[num]
        data = self.buf[ds:de]
        filt = self.get(d.get("Filter")) if isinstance(d, dict) else None
        filters = filt if isinstance(filt, list) else [filt] if filt else []
        for f in filters:
            f = self.get(f)
            if f in ("FlateDecode", "Fl"):
                try:
                    data = zlib.decompressobj().decompress(data)
                except zlib.error:
                    data = zlib.decompressobj().decompress(data.rstrip(b"\r\n"))
            elif f in ("ASCIIHexDecode",):
                data = bytes.fromhex(re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0]).decode())
            else:
                return b""
        return data

    def _objstm(self):
        for num in list(self.raw):
            start, end = self.raw[num]
            if b"/ObjStm" not in self.buf[start:min(end, start + 300)]:
                continue
            d = self._body(num)
            if not isinstance(d, dict) or d.get("Type") != "ObjStm":
                continue
            data = self.stream(num)
            n, first = int(self.get(d["N"])), int(self.get(d["First"]))
            head = [t for t in tokenize(data[:first])]
            for k in range(n):
                onum, off = int(head[2 * k]), int(head[2 * k + 1])
                nxt = int(head[2 * k + 3]) if k + 1 < n else len(data) - first
                if onum in self.raw and onum not in self.objs and self.raw[onum][0] > self.raw[num][0]:
                    continue  # a newer top-level definition wins
                self.objs[onum] = parse_object(data[first + off:first + nxt])
                self.raw.setdefault(onum, (0, 0))

    def _page_list(self) -> list[int]:
        pages_nodes = {}
        for num in self.raw:
            d = self._body(num)
            if isinstance(d, dict) and d.get("Type") in ("Page", "Pages"):
                pages_nodes[num] = d
        root = None
        for num, d in pages_nodes.items():
            if d.get("Type") == "Pages" and "Parent" not in d:
                root = num
        out = []

        def walk(num):
            d = pages_nodes.get(num)
            if d is None:
                return
            if d.get("Type") == "Page":
                out.append(num)
                return
            for k in self.get(d.get("Kids")) or []:
                walk(k.num)

        if root is not None:
            walk(root)
        else:
            out = sorted(n for n, d in pages_nodes.items() if d.get("Type") == "Page")
        return out

    # ---- fonts
    def _cmap(self, num: int) -> dict:
        if num in self._fonts:
            return self._fonts[num]
        fd = self._body(num) or {}
        tu = fd.get("ToUnicode") if isinstance(fd, dict) else None
        cmap, two = {}, False
        sub = self.get(fd.get("Subtype")) if isinstance(fd, dict) else None
        two = sub == "Type0"
        if tu is not None:
            text = self.stream(tu)
            for blk in re.findall(rb"beginbfchar(.*?)endbfchar", text, re.S):
                for a, b2 in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                    cmap[int(a, 16)] = bytes.fromhex(b2.decode()).decode("utf-16-be", "replace")
            for blk in re.findall(rb"beginbfrange(.*?)endbfrange", text, re.S):
                for m in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])", blk):
                    lo, hi = int(m.group(1), 16), int(m.group(2), 16)
                    tgt = m.group(3)
                    if tgt.startswith(b"["):
                        for k, h in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", tgt)):
                            cmap[lo + k] = bytes.fromhex(h.decode()).decode("utf-16-be", "replace")
                    else:
                        base = bytes.fromhex(tgt[1:-1].decode()).decode("utf-16-be", "replace")
                        for k in range(hi - lo + 1):
                            cmap[lo + k] = base[:-1] + chr(ord(base[-1]) + k) if base else ""
            for m in re.finditer(rb"begincodespacerange\s*<([0-9A-Fa-f]+)>", text):
                two = two or len(m.group(1)) >= 4
        info = {"map": cmap, "two": two}
        self._fonts[num] = info
        return info

    def _page_resources(self, page_num: int):
        d = self._body(page_num)
        while isinstance(d, dict):
            r = self.get(d.get("Resources"))
            if r:
                return r
            d = self.get(d.get("Parent"))
        return {}

    # ---- text
    def page_runs(self, index: int) -> list[tuple[float, float, str, float, int]]:
        pnum = self.pages[index]
        page = self._body(pnum)
        res = self._page_resources(pnum)
        contents = self.get(page.get("Contents"))
        refs = contents if isinstance(contents, list) else [page.get("Contents")]
        data = b"\n".join(self.stream(r) for r in refs if isinstance(r, Ref))
        runs: list = []
        self._run_stream(data, res, [1, 0, 0, 1, 0, 0], runs, depth=0)
        return runs

    def _fonts_of(self, res) -> dict:
        f = self.get(res.get("Font")) if isinstance(res, dict) else None
        return f if isinstance(f, dict) else {}

    def _run_stream(self, data: bytes, res, ctm0, runs, depth):
        fonts = self._fonts_of(res)
        xobj = self.get(res.get("XObject")) if isinstance(res, dict) else None
        ctm = list(ctm0)
        stack = []
        tm = [1, 0, 0, 1, 0, 0]
        tlm = [1, 0, 0, 1, 0, 0]
        font = None
        fsize = [10.0]
        leading = 0.0
        ops: list = []

        def mul(a, b):
            return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
                    a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]

        def decode(raw: bytes) -> str:
            if font is None:
                return raw.decode("latin-1")
            cm, two = font["map"], font["two"]
            out = []
            if two:
                for k in range(0, len(raw) - 1, 2):
                    code = (raw[k] << 8) | raw[k + 1]
                    out.append(cm.get(code, ""))
            else:
                for byte in raw:
                    out.append(cm.get(byte, chr(byte)))
            return "".join(out)

        def emit(text: str):
            if not text:
                return
            m = mul(tm, ctm)
            rot = round(math.degrees(math.atan2(m[1], m[0])) / 90) % 4 * 90
            runs.append((m[4], m[5], text, abs(fsize[0]) * math.hypot(m[0], m[1]), rot))

        toks = tokenize(data)
        i = 0
        arr: list | None = None
        for t in toks:
            if isinstance(t, str) and not isinstance(t, (Op, Name)) and t == "[":
                arr = []
                continue
            if isinstance(t, str) and not isinstance(t, (Op, Name)) and t == "]":
                ops.append(arr if arr is not None else [])
                arr = None
                continue
            if not isinstance(t, Op):
                (arr if arr is not None else ops).append(t)
                continue
            op = str(t)
            a = ops
            try:
                if op == "q":
                    stack.append(list(ctm))
                elif op == "Q":
                    ctm = stack.pop() if stack else ctm
                elif op == "cm":
                    ctm = mul([float(v) for v in a[-6:]], ctm)
                elif op == "BT":
                    tm = [1, 0, 0, 1, 0, 0]
                    tlm = list(tm)
                elif op == "Tf":
                    ref = fonts.get(str(a[-2]))
                    font = self._cmap(ref.num) if isinstance(ref, Ref) else None
                    fsize[0] = float(a[-1])
                elif op == "Tm":
                    tm = [float(v) for v in a[-6:]]
                    tlm = list(tm)
                elif op in ("Td", "TD"):
                    tx, ty = float(a[-2]), float(a[-1])
                    if op == "TD":
                        leading = -ty
                    tlm = mul([1, 0, 0, 1, tx, ty], tlm)
                    tm = list(tlm)
                elif op == "TL":
                    leading = float(a[-1])
                elif op == "T*":
                    tlm = mul([1, 0, 0, 1, 0, -leading], tlm)
                    tm = list(tlm)
                elif op == "Tj":
                    emit(decode(a[-1]))
                elif op == "'" or op == '"':
                    tlm = mul([1, 0, 0, 1, 0, -leading], tlm)
                    tm = list(tlm)
                    emit(decode(a[-1]))
                elif op == "TJ":
                    parts = []
                    for el in a[-1]:
                        if isinstance(el, bytes):
                            parts.append(decode(el))
                        elif isinstance(el, (int, float)) and el < -250 and parts:
                            parts.append(" ")
                    emit("".join(parts))
                elif op == "Do" and depth < 3 and isinstance(xobj, dict):
                    ref = xobj.get(str(a[-1]))
                    d = self.get(ref)
                    if isinstance(d, dict) and d.get("Subtype") == "Form":
                        mtx = self.get(d.get("Matrix")) or [1, 0, 0, 1, 0, 0]
                        sub_res = self.get(d.get("Resources")) or res
                        self._run_stream(self.stream(ref), sub_res, mul([float(v) for v in mtx], ctm), runs, depth + 1)
            except (IndexError, ValueError, TypeError, KeyError):
                pass
            ops = []


def upright(runs) -> list[tuple[float, float, str, float]]:
    """Runs of the page's main text direction as (u, v, text, font size): u grows to the right, v grows upward."""
    if not runs:
        return []
    rots = [r[4] for r in runs]
    rot = max(set(rots), key=rots.count)
    pts = []
    for x, y, text, fs, r in runs:
        if r != rot:
            continue
        if rot == 0:
            u, v = x, y
        elif rot == 90:
            u, v = y, -x
        elif rot == 270:
            u, v = -y, x
        else:
            u, v = -x, -y
        pts.append((u, v, text, fs))
    return pts


def lines_of(runs, tol: float = 2.5) -> list[list[tuple[float, str]]]:
    """Group runs into text lines (top to bottom), each a list of (x, text) left to right. Runs that are single
    glyphs and touch are joined into words."""
    rows: list[list] = []
    for u, v, text, fs in sorted(upright(runs), key=lambda r: -r[1]):
        if rows and abs(rows[-1][0] - v) <= tol:
            rows[-1][1].append((u, text, fs))
        else:
            rows.append([v, [(u, text, fs)]])
    out = []
    for _, items in rows:
        items.sort()
        merged: list[list] = []
        for u, text, fs in items:
            if merged and len(text.strip()) <= 1 and len(merged[-1][1].strip()) <= 1 and 0 <= u - merged[-1][0] <= 0.9 * fs:
                merged[-1][1] += text
                merged[-1][0] = u
            else:
                merged.append([u, text, fs])
        out.append([(m[0], m[1]) for m in merged])
    return out


def label_rows(runs, label_width: float = 70.0, min_gap: float = 5.0) -> list[tuple[str, list[str]]]:
    """Table rows anchored on their left-hand label. A run with letters in the leftmost `label_width` points
    starts a row; every other non-blank run joins the label nearest in height, left to right. Cells that sit a few
    points off their row's baseline still join the right row. Returns [(label, [cell text, ...])] top to bottom."""
    pts = upright(runs)
    if not pts:
        return []
    u0 = min(u for u, v, t, fs in pts if re.search(r"[A-Za-z]", t))
    labels = [(v, u, t) for u, v, t, fs in pts if re.search(r"[A-Za-z]", t) and u <= u0 + label_width]
    labels.sort(key=lambda r: -r[0])
    cells = {k: [] for k in range(len(labels))}
    for u, v, t, fs in pts:
        if not t.strip() or (re.search(r"[A-Za-z]", t) and u <= u0 + label_width):
            continue
        if not labels:
            continue
        k = min(range(len(labels)), key=lambda j: abs(labels[j][0] - v))
        if abs(labels[k][0] - v) <= 9.0 and u > u0 + label_width * 0.5:
            cells[k].append((u, t.strip()))
    out = []
    for k, (v, u, t) in enumerate(labels):
        out.append((re.sub(r"\s+", " ", t).strip(), [c for _, c in sorted(cells[k])]))
    return out
