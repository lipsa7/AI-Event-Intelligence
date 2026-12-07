"""Read one sheet of an .xlsx file as rows of strings, with the standard library only (v13.42.1, 7 Dec 2026).

Why: the EIA-860M monthly generator file is an .xlsx workbook, and openpyxl is not in requirements.txt. An .xlsx
file is a zip of XML parts (ECMA-376): xl/workbook.xml names the sheets, xl/_rels/workbook.xml.rels maps each to
its XML part, xl/sharedStrings.xml holds the text, and each cell <c r="B4" t="s"><v>12</v></c> carries either a
number or an index into the shared strings. Rows are read one at a time (iterparse), so a large sheet does not
load whole.
"""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Iterator

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_COL = re.compile(r"([A-Z]+)")


def _col_index(ref: str) -> int:
    letters = _COL.match(ref or "A").group(1)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def sheet_names(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ET.fromstring(z.read("xl/workbook.xml"))
        return [s.get("name", "") for s in root.iter(NS + "sheet")]


def _sheet_part(z: zipfile.ZipFile, wanted: str) -> str:
    root = ET.fromstring(z.read("xl/workbook.xml"))
    rid = ""
    for s in root.iter(NS + "sheet"):
        if s.get("name", "").strip().casefold() == wanted.strip().casefold():
            rid = s.get(REL + "id", "")
            break
    if not rid:
        raise KeyError(f"no sheet named {wanted!r}")
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    for r in rels.iter(PKG_REL + "Relationship"):
        if r.get("Id") == rid:
            target = r.get("Target", "").lstrip("/")
            return target if target.startswith("xl/") else "xl/" + target
    raise KeyError(f"sheet {wanted!r} has no part")


def _shared(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out = []
    for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si"):
        out.append("".join(t.text or "" for t in si.iter(NS + "t")))
    return out


def rows(data: bytes, sheet: str) -> Iterator[list[str]]:
    """Each row of the named sheet as a list of cell texts (empty string for a blank cell)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        strings = _shared(z)
        part = _sheet_part(z, sheet)
        with z.open(part) as handle:
            for _, element in ET.iterparse(handle):
                if element.tag != NS + "row":
                    continue
                cells: dict[int, str] = {}
                for c in element.iter(NS + "c"):
                    kind = c.get("t", "")
                    if kind == "inlineStr":
                        value = "".join(t.text or "" for t in c.iter(NS + "t"))
                    else:
                        v = c.find(NS + "v")
                        value = v.text if v is not None and v.text is not None else ""
                        if kind == "s" and value:
                            value = strings[int(value)] if int(value) < len(strings) else ""
                    cells[_col_index(c.get("r", ""))] = value.strip()
                element.clear()
                if cells:
                    width = max(cells) + 1
                    yield [cells.get(i, "") for i in range(width)]
