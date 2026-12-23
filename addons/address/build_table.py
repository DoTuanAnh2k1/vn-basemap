#!/usr/bin/env python3
"""Rebuild table.json from the official conversion table. Needs Python only.

    python3 addons/address/build_table.py

The source is the spreadsheet of the National Statistics Office (danhmuchanhchinh.nso.gov.vn), read
from a pinned copy because that site is not reachable from everywhere. table.json is committed, so
this is only needed to change the source. Changes after 1 July 2025 go to changes.tsv.
"""
import hashlib
import io
import json
import os
import re
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

COPY = "https://raw.githubusercontent.com/zindont/vietnam-address-kit/f584592cbd8233647affad82e005caece4f6d485/"
TABLE = ("data/source/conversion-table.xlsx", "213966723785859dedd7c88965d6f12f8c3c508c91796e003804cf60a1054fc2")
# Only for the names of units merged in 2023-2025, before the reform.
FORMER = ("src/data/official/legacy-wards.json", "ab18058053e4e52e2e3e56801210d71b4e759d237f4045168aa50ce59ff442a0")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "table.json")

# Slips of the spreadsheet, found by comparing it with the text of the 34 resolutions.
# (old name, code in the spreadsheet): right code
CODES = {
    ("Xã Mỹ Hưng", "01615"): "01651",  # 1657/NQ-UBTVQH15, clause 38
    ("Xã Phú Thịnh", "02485"): "02482",  # 1684/NQ-UBTVQH15, clause 28
    ("Xã Đặng Xá", "00553"): "00556",  # 1656/NQ-UBTVQH15, clause 110
}
NAMES = {  # as written in the resolutions 1658/73, 1660/94, 1671/17 and 1655/36
    "09383": "Phường Trang Hạ", "22267": "Xã Hòa Tân Đông", "24889": "Xã Đạ K'Nàng", "31843": "Thị trấn Ngan Dừa"}
# 1671/NQ-UBTVQH15, clauses 46 and 51: part of the area of Hòa Thắng goes to Hồng Thái.
SPLIT = {"23053": [["23041", "area"], ["23053", "part"]]}

XML = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def download(path, sha256):
    with urllib.request.urlopen(COPY + path, timeout=120) as r:
        data = r.read()
    found = hashlib.sha256(data).hexdigest()
    if found != sha256:
        raise SystemExit(f"{path}: sha256 {found}, expected {sha256}")
    return data


def read_rows(data):
    """Rows of the sheet with one line per pair of units, as {column letter: text}."""
    z = zipfile.ZipFile(io.BytesIO(data))
    strings = ["".join(t.text or "" for t in si.iter(XML + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
    sheets = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(XML + "sheet")]
    number = next(i for i, n in enumerate(sheets, 1) if "không merge" in unicodedata.normalize("NFC", n))
    for row in ET.fromstring(z.read(f"xl/worksheets/sheet{number}.xml")).iter(XML + "row"):
        cells = {}
        for c in row:
            v = c.find(XML + "v")
            if v is not None:
                text = strings[int(v.text)] if c.get("t") == "s" else v.text
                cells[c.get("r").rstrip("0123456789")] = re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()
        yield cells


TYPES = ["Phường", "Xã", "Thị trấn", "Đặc khu", "Quận", "Huyện", "Thị xã", "Thành phố", "Tỉnh"]


def tidy(name, default):
    """`Thị Xã Sa Pa` -> `Thị xã Sa Pa`. A few names lack their type or have `Xa` for `Xã`.
    The spreadsheet writes both Hoà and Hòa: use the second."""
    def move_tone(m):
        base, tone = unicodedata.normalize("NFD", m[2])
        return unicodedata.normalize("NFC", m[1] + tone + base)
    name = re.sub(r"([oO]|(?<![qQ])[uU])([àáảãạèéẻẽẹýỳỷỹỵ])(?!\w)", move_tone, name)
    name = re.sub(r"^Xa ", "Xã ", name).replace("’", "'")
    for t in TYPES:
        if name.lower().startswith(t.lower() + " "):
            return t + name[len(t):]
    return f"{default} {name}"


def split_code(cell, default):
    m = re.fullmatch(r"(.*?)\s*\((\d+)\)", cell)
    return m[2], tidy(m[1], default)


def part_of(note):
    note = note.lower().replace("nhâp", "nhập")
    if "toàn bộ dân số" in note:
        return "people"
    if "một phần diện tích" in re.sub(r"\s+", " ", note):
        return "area"
    return "part" if re.search(r"một\s+phần", note) else "all"


def main():
    provinces, communes, old_provinces, old_districts, whole, old = {}, {}, {}, {}, {}, {}
    for c in read_rows(download(*TABLE)):
        if not c.get("C", "").isdigit():
            continue
        p, province = split_code(c["A"], "Tỉnh")
        provinces[p] = province
        communes.setdefault(c["C"].zfill(5), [tidy(c["B"], "Xã"), p])
        op, province = split_code(c["H"], "Tỉnh")
        old_provinces.setdefault(op, province)
        d, district = split_code(c["G"], "Huyện")
        old_districts.setdefault(d, [district, op])
        if not c.get("E"):
            if not c.get("D"):  # a district without communes. The other one is a mud flat nobody lives on.
                whole[d] = c["C"].zfill(5)
            continue
        name = tidy(c["D"], "Xã")
        code = CODES.pop((name, c["E"].zfill(5)), c["E"].zfill(5))
        name = NAMES.get(code, name)
        unit = old.setdefault(code, [name, d, [], []])
        if unit[:2] != [name, d]:
            raise SystemExit(f"code {code} is used for {unit[:2]} and {[name, d]}")
        unit[2].append([c["C"].zfill(5), part_of(c.get("F", ""))])
    for code, targets in SPLIT.items():
        old[code][2] = targets
    if CODES:
        raise SystemExit(f"not in the spreadsheet any more: {CODES}")
    for w in json.loads(download(*FORMER)):
        for f in w.get("formerNames", []):
            old[w["code"]][3].append(unicodedata.normalize("NFC", f["name"]))

    for code, (name, _, targets, _) in old.items():
        if (len(targets) > 1) != any(part != "all" for _, part in targets):
            print(f"check {code} {name}: {[(communes[n][0], part) for n, part in targets]}")
    print(len(provinces), "provinces,", len(communes), "communes,", len(old), "old communes,",
          sum(len(o[2]) > 1 for o in old.values()), "of them split")
    table = {"provinces": provinces, "communes": communes, "old_provinces": old_provinces,
             "old_districts": old_districts, "old_whole_districts": whole, "old_communes": old}
    with open(OUT, "w", encoding="utf-8") as f:
        # One unit per line, for readable differences.
        f.write("{" + ",\n".join(
            f'"{key}": {{\n' + ",\n".join(f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in sorted(units.items())) + "}"
            for key, units in table.items()) + "}\n")


if __name__ == "__main__":
    main()
