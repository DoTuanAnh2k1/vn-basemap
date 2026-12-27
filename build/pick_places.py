#!/usr/bin/env python3
"""Pick places that OpenStreetMap lacks from Overture Maps. Python only.

    python pick_places.py overture.json.gz <out-dir>/files addons/address/table.json extra-places.tsv

Run by scripts/update-extra-places.sh. The result is committed as build/extra-places.tsv, because
Overture keeps a release for two months only. add_places.py puts it into the map.

Most of these places come from Facebook pages: many are no places at all, and some are pinned in the
wrong town. A place is kept only if

  - its name starts with the word for its kind: "Trường ...", "Chợ ...", "Trạm y tế ...";
  - something else confirms the position: its name or address has the commune it lies in, by the name
    before or after July 2025, or a street of that commune;
  - its name and address have no other commune, district or province;
  - few others share its exact position, which would be the middle of a town.

Offices of a commune or district that no longer exists get "(cũ)" after their name.
"""
import gzip
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

from vn_names import fold, plain, proper_words, same_name, tidy

# Their names come from build/sovereignty-labels.geojson only.
NOT_HERE = ("Đặc khu Hoàng Sa", "Đặc khu Trường Sa")
# Kind: start of the name as plain() writes it, Overture categories that fit, lowest confidence.
KINDS = {
    "kindergarten": ("(trường )?(mầm non|mẫu giáo|mn)|truong mam non", "education family_service geographic_entities", 0.6),
    "college": ("(trường )?(đại học|đh|cao đẳng|cđ|trung cấp|"
                "học viện(?! (tóc|thẩm mỹ|đào tạo|phun xăm|nối mi|chăm sóc|chữa lành|giọng nói|tiksell|doanh nhân|phát triển)))", "college_university", 0.6),
    "school": ("(trường )?(thpt|thcs|th|tiểu học|trung học|phổ thông|pt ?dt\\w*|dtnt|dân tộc nội trú|liên cấp|cấp [123])"
               "|truong (thpt|thcs|tieu hoc|trung hoc)|trung tâm (giáo dục|gdtx|gdnn)|ttgdtx",
               "education geographic_entities community_and_government", 0.6),
    "hospital": ("bệnh viện|bv|bvđk", "health_care", 0.6),
    "clinic": ("trạm y tế|trung tâm y tế|ttyt|phòng khám đa khoa", "health_care", 0.5),
    "townhall": ("ubnd|ủy ban nhân dân", "community_and_government geographic_entities", 0.5),
    "police": ("công an (xã|phường|thị trấn|huyện|quận|thành phố|tỉnh)", "police_station government_office", 0.5),
    "post_office": ("bưu điện|bưu cục", "post_office government_office", 0.6),
    "marketplace": ("chợ", "market grocery_store shopping_mall farmers_market", 0.6),
    "supermarket": ("siêu thị|trung tâm thương mại|tttm|vincom|big c|winmart|co ?opmart|lotte mart|aeon",
                    "grocery_store shopping_mall supermarket department_store superstore", 0.8),
    "fuel": ("cửa hàng xăng dầu|chxd|cây xăng|trạm xăng", "fueling_station", 0.5),
    "bus_station": ("bến xe", "travel_and_transportation", 0.6),
    "ferry_terminal": ("bến phà|bến tàu|bến đò", "travel_and_transportation", 0.6),
    "temple": ("chùa|thiền viện|tịnh xá|tu viện|tịnh thất", "cultural_and_historic", 0.6),
    "church": ("nhà thờ|giáo xứ|giáo họ|đan viện", "cultural_and_historic", 0.6),
    "shrine": ("đền|đình|miếu|phủ|từ đường", "cultural_and_historic", 0.6),
    "stadium": ("sân vận động", "sports_and_recreation arts_and_entertainment", 0.5),
    "sports_centre": ("nhà thi đấu", "sports_and_recreation arts_and_entertainment", 0.6),
    "park": ("công viên", "park", 0.6),
    "community_centre": ("nhà văn hóa|trung tâm văn hóa|cung văn hóa", "community_center cultural_center community_and_government "
                         "performing_arts_venue", 0.6),
    "library": ("thư viện", "library", 0.6),
    "museum": ("bảo tàng", "museum", 0.6),
    "attraction": ("khu du lịch|kdl|thác|khu di tích|di tích|danh thắng", "arts_and_entertainment geographic_entities "
                   "cultural_and_historic sports_and_recreation travel_and_transportation", 0.6),
    "hotel": ("khách sạn|resort", "hotel resort", 0.8),
}
KINDS = {k: (re.compile(rf"({p}) "), set(c.split()), n) for k, (p, c, n) in KINDS.items()}
OFFICES = ("townhall", "police")
# For these the province at the end of the name only says where it is: "Trường THPT Nậm Nhùn - Lai Châu".
LOCAL = ("kindergarten", "school", "clinic", "marketplace", "temple", "church", "shrine", "fuel")
# Pages of groups and people, sales, and military sites, which do not belong on a public map.
NOT_PLACES = re.compile(
    r" (quân sự|quân đội|quân khu|quân y|trung đoàn|sư đoàn|lữ đoàn|tiểu đoàn|bộ đội|biên phòng|quốc phòng|binh chủng|quân chủng|hải quân|lục quân|không quân|bqp|pk kq|"
    r"hội (cựu|phụ|đồng hương|những|người)|clb|câu lạc bộ|đoàn trường|đoàn thanh niên|chi đoàn|liên đội|học sinh|sinh viên|phụ huynh|cựu|khóa|niên khóa|k\d+|lớp|"
    r"confessions?|cfs|fanpage|fan|page|group|official|tuyển sinh|tuyển dụng|bán(?! trú)|cho thuê|thuê|giá rẻ|online|shop|ship|order|"
    r"studio|nhóm|yêu|tôi|chúng tôi|những|điện thoại|thời trang|mỹ phẩm|di động|điện máy|khuyến mãi|update|tin tức|review|"
    r"đang xây|sắp khai trương|dự án|căn hộ|mặt bằng|đất nền|nhà đất|smartphone|thú cưng|nội thất|sữa|ô tô|xe máy|xe tải|"
    r"sim|hàng nhập khẩu|phụ kiện|phụ tùng|vải|trái cây|hải sản|đồ cũ|nhà bếp|giày|máy tính|laptop|thuốc|spa|nail|"
    r"việt nam|vé|tour|thú y|tốt nhất|hàng đầu|pha chế|tiệm|karaoke|cafe|coffee|bất động sản|cũ) ")
SAID = re.compile(r" (xa|phuong|thi tran|tt|p|x|huyen|h|quan|q|thi xa|tx|tinh) (?=(\w+(?: \w+){0,3}))")
MAX_AT_ONE_POSITION = 3
# Where few places are known, pages that Overture is less sure of count too if they name their commune.
SPARSE = ("Tỉnh Cao Bằng", "Tỉnh Điện Biên", "Tỉnh Lai Châu", "Tỉnh Lạng Sơn", "Tỉnh Sơn La")
SPARSE_CONFIDENCE = 0.5
# A street alone says less: below this, OSM puts one place in five more than 2 km away.
STREET_CONFIDENCE = 0.7
STEP = 0.25  # as in place_index.py


def bare(unit):
    """"Xã Nậm Cuổi" -> "nam cuoi"."""
    return re.sub(r"^(xa|phuong|dac khu|thi tran|huyen|quan|thi xa|thanh pho|tinh) ", "", fold(unit))


def in_ring(x, y, ring):
    inside, (xj, yj) = False, ring[-1]
    for xi, yi in ring:
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        xj, yj = xi, yi
    return inside


class Area:
    """What place_index.py knows of the communes, with their former units."""

    def __init__(self, files, table_path):
        self.files, self.cells = files, {}
        self.admin = self.read("search/index.json")["admin"]
        with open(table_path, encoding="utf-8") as f:
            table = json.load(f)
        names = {code: {name} for code, name in table["provinces"].items()}
        names |= {code: {name} for code, (name, _) in table["communes"].items()}
        with open(os.path.join(os.path.dirname(table_path), "changes.tsv"), encoding="utf-8") as f:
            for line in f:
                if not line.startswith("#") and line.strip():
                    _, code, name, _ = line.split("\t")
                    names[code].add(name)
        # The map has the names of today, or of some weeks ago.
        codes = {(fold(name), bare(table["provinces"][p])): code for code, (_, p) in table["communes"].items()
                 for name in names[code]}
        former, districts, provinces, written = (defaultdict(set) for _ in range(4))
        for name, district, targets, aliases in table["old_communes"].values():
            district, province = table["old_districts"][district]
            for code, _ in targets:
                former[code] |= {bare(n) for n in (name, *aliases)}
                districts[code].add(bare(district))
                provinces[code].add(bare(table["old_provinces"][province]))
                written[code] |= {name, *aliases, district}
        self.units, self.written, unknown = [], [], []
        self.provinces = {bare(n) for n in (*table["old_provinces"].values(), *table["provinces"].values())}
        for name, province in self.admin:
            code = codes.get((fold(name), bare(province)))
            if code is None:
                unknown.append(f"{name}, {province}")
            self.units.append(({bare(name)} | former[code], districts[code], {bare(province)} | provinces[code]))
            self.written.append({name, province} | written[code])  # with diacritics
        if unknown:
            print(f"not in {table_path}, known by their present name only: {'; '.join(unknown)}", file=sys.stderr)
        self.streets = defaultdict(set)
        n = 0
        while os.path.exists(os.path.join(files, f"search/{n}.json")):
            for entries in self.read(f"search/{n}.json").values():
                for name, kind, _, _, unit, *_ in entries:
                    if kind == 5:  # ROAD of place_index.py
                        street = re.sub(r"^(duong|pho) ", "", fold(name))
                        if " " in street and not re.match(r"(ngo|ngach|hem|kiet|quoc lo|tinh lo|duong tinh) ", street):
                            self.streets[unit].add(street)
            n += 1

    def read(self, path):
        with open(os.path.join(self.files, path), encoding="utf-8") as f:
            return json.load(f)

    def find(self, x, y):
        cell = f"admin/{int(x // STEP)}_{int(y // STEP)}.json"
        if cell not in self.cells:
            exists = os.path.exists(os.path.join(self.files, cell))
            self.cells[cell] = [(unit, p, min(c[0] for c in p[0]), min(c[1] for c in p[0]), max(c[0] for c in p[0]),
                                 max(c[1] for c in p[0])) for unit, ps in (self.read(cell) if exists else []) for p in ps]
        for unit, rings, x0, y0, x1, y1 in self.cells[cell]:
            if x0 <= x <= x1 and y0 <= y <= y1 and in_ring(x, y, rings[0]) and not any(in_ring(x, y, r) for r in rings[1:]):
                return unit
        return None

    def evidence(self, unit, name, address):
        """What confirms that the place lies in this commune: "name", "address", "street", "" for nothing, None
        if something denies it."""
        names, districts, provinces = self.units[unit]
        text = f" {fold(name)} | {fold(address)} "
        for m in SAID.finditer(text):
            kind, words = m[1], m[2] + " "
            if kind in ("xa", "x", "phuong", "p", "thi tran", "tt"):
                known = names
                if kind in ("p", "x", "tt") and not words[0].isdigit():
                    continue  # too short to be sure
            elif kind == "tinh":
                if not any(words.startswith(w + " ") for w in self.provinces):
                    continue
                known = provinces
            else:
                known = districts | names
                if kind in ("h", "q", "tx") and not words[0].isdigit():
                    continue
            if known and not any(words.startswith(k + " ") for k in known):
                return None
        for source, where in (("name", f" {fold(name)} "), ("address", text)):
            for n in names:
                if (" " in n and f" {n} " in where) or re.search(rf" (xa|phuong|thi tran|p|x|tt) {n} ", where):
                    return source
        street = f" {fold(address)} "
        if any(f" {s} " in street for s in self.streets[unit]):
            return "street"
        return ""


def kind_of(name, categories):
    text = plain(name) + " "
    for kind, (pattern, fits, confidence) in KINDS.items():
        if pattern.match(text):
            return (kind, confidence) if not categories or fits.intersection(categories) else None
    return None


def main(places_path, files, table, out):
    area = Area(files, table)
    found, positions, dropped = [], Counter(), Counter()
    with gzip.open(places_path, "rt", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            positions[round(p["lon"], 5), round(p["lat"], 5)] += 1
            name = unicodedata.normalize("NFC", p["names"]["primary"])
            kind = kind_of(name, (p.get("taxonomy") or {}).get("hierarchy"))
            if kind is None:
                continue
            unit = area.find(p["lon"], p["lat"])
            if unit is None or area.admin[unit][0] in NOT_HERE:
                continue
            found.append((p, name, *kind, unit))
    rows = []
    for p, name, kind, confidence, unit in found:
        if p["sources"][0]["license"] not in ("CDLA-Permissive-2.0", "CC0-1.0"):
            dropped["license"] += 1
            continue
        sparse = area.admin[unit][1] in SPARSE
        if p["confidence"] < (min(confidence, SPARSE_CONFIDENCE) if sparse else confidence) or (p.get("operating_status") or "open") != "open":
            dropped["confidence"] += 1
            continue
        if positions[round(p["lon"], 5), round(p["lat"], 5)] > MAX_AT_ONE_POSITION:
            dropped["shared position"] += 1
            continue
        a = (p.get("addresses") or [{}])[0]
        address = " , ".join(filter(None, (a.get("freeform"), a.get("locality"))))
        evidence = area.evidence(unit, name, address)
        if evidence == "street" and p["confidence"] < max(confidence, STREET_CONFIDENCE):
            evidence = ""
        if not evidence:
            dropped["position denied" if evidence is None else "position not confirmed"] += 1
            continue
        commune, province = area.admin[unit]
        nice = tidy(name, area.written[unit], province if kind in LOCAL else None)
        if nice is None or not proper_words(nice) or NOT_PLACES.search(f" {plain(name)} "):
            dropped["name"] += 1
            continue
        if kind in OFFICES:
            nice = nice if is_current(nice, commune, province) else f"{nice} (cũ)"
        rows.append([kind, nice, round(p["lon"], 5), round(p["lat"], 5), commune, province, round(p["confidence"], 2),
                     evidence, p["id"]])
    # One place often has several pages: keep the surest one in a commune.
    rows.sort(key=lambda r: (-r[6], r[8]))
    best = {}
    for r in rows:
        best.setdefault((same_name(r[1]), r[4], r[5]), r)
    dropped["same place twice"] = len(rows) - len(best)
    rows = sorted(best.values(), key=lambda r: (r[5], r[4], r[0], r[1], r[8]))
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("kind\tname\tlon\tlat\tcommune\tprovince\tconfidence\tconfirmed_by\tsource\n")
        for r in rows:
            f.write("\t".join(map(str, r)) + "\n")
    print(f"{len(rows)} places of {len(found)}; dropped: {dict(dropped)}")
    print(json.dumps(Counter(r[5] for r in rows), ensure_ascii=False))
    print(json.dumps(Counter(r[0] for r in rows), ensure_ascii=False))


def is_current(name, commune, province):
    """Whether this office is that of a unit that exists today. There are no districts since July 2025."""
    text = f" {fold(name)} "
    if re.search(r" (thi tran|huyen|quan|thi xa) ", text):
        return False
    return f" {fold(commune)} " in text or f" {fold(province)} " in text


if __name__ == "__main__":
    main(*sys.argv[1:5])
