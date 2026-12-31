"""Stream the country's complete PBF, measuring road tag validation separately from local topology."""
from collections import Counter
import json
from pathlib import Path
import resource
import time

from .audit import DATA, ROADS, tag_errors


def measure(source, version):
    import osmium

    start = time.monotonic()
    counts, flags = Counter(), Counter()
    for obj in osmium.FileProcessor(str(source), osmium.osm.WAY | osmium.osm.RELATION):
        if obj.is_way():
            counts["ways"] += 1
            if obj.tags.get("highway") in ROADS and obj.tags.get("area") != "yes":
                counts["road_ways"] += 1
                flags.update(tag_errors(dict(obj.tags)))
        elif obj.tags.get("type", "").split(":")[0] == "restriction":
            counts["restrictions"] += 1
    elapsed = time.monotonic() - start
    if not counts["road_ways"]:
        raise ValueError("No roads in input")
    return dict(version=version, input_bytes=source.stat().st_size, counts=counts, tag_flags=flags,
                elapsed_s=round(elapsed, 3), ways_per_s=round(counts["ways"] / elapsed),
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


if __name__ == "__main__":
    print(json.dumps(measure(DATA / "vietnam.osm.pbf", (DATA / "version.txt").read_text().strip()), indent=2))
