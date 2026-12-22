#!/usr/bin/env python3
"""Count Vietnamese administrative boundaries in an OSM file by level and name prefix.

    python count_admin_units.py <file.osm.pbf>
"""
import sys
from collections import Counter, defaultdict

import osmium

PREFIXES = ["Thành phố", "Tỉnh", "Đặc khu", "Phường", "Xã", "Thị trấn", "Huyện", "Quận", "Thị xã"]


def main(path):
    count, examples, provinces = Counter(), defaultdict(list), []
    for o in osmium.FileProcessor(path, osmium.osm.RELATION):
        t = o.tags
        if t.get("boundary") != "administrative":
            continue
        level, name = t.get("admin_level", "?"), t.get("name", "")
        prefix = next((p for p in PREFIXES if name.startswith(p + " ")), None)
        if prefix is None and not t.get("ISO3166-2", "").startswith("VN"):
            continue
        key = (level, prefix or "other")
        count[key] += 1
        if len(examples[key]) < 6:
            examples[key].append(name)
        if level == "4":
            provinces.append(name)
    for k in sorted(count):
        print(f"admin_level={k[0]:>2} {k[1]:<10} {count[k]:>5}  e.g. {', '.join(examples[k])}")
    print("level 4 units:", len(provinces))
    print(" | ".join(sorted(provinces)))


if __name__ == "__main__":
    main(sys.argv[1])
