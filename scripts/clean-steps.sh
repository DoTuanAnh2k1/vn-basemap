# Cleaning steps shared by scripts/build.sh and addons/data/prepare.sh, so that the map and the
# add-ons follow the same sovereignty rules. Source it from the repository root, after defining:
#
#   step <name> <command...>   run a command and log it
#   osm <arguments...>         osmium
#   py <arguments...>          python
# shellcheck shell=bash

# region/region.osm.pbf -> region/final.osm.pbf, region/admin.geojsonseq, the outline of Vietnam in
# region/vietnam.geojson and <admin-labels.geojson>
clean_region() {  # clean_region <admin-labels.geojson>
  # 1. Clean Hoang Sa and Truong Sa. sovereignty-areas.geojson MUST hold a single MultiPolygon:
  #    osmium only reads the first feature.
  step "extract sovereignty areas" osm extract -s complete_ways -p build/sovereignty-areas.geojson region/region.osm.pbf -o region/inside.osm.pbf -O
  step "clean" py build/clean_osm.py build/sovereignty-areas.geojson region/inside.osm.pbf region/clean.osc region/clean-report.json
  step "apply cleaning" osm apply-changes region/region.osm.pbf region/clean.osc -o region/islands-clean.osm.pbf -O
  # Same for foreign names in the open sea around them.
  step "extract East Sea" osm extract -s complete_ways -p build/east-sea.geojson region/islands-clean.osm.pbf -o region/sea.osm.pbf -O
  step "filter seas and bays" osm tags-filter -R region/islands-clean.osm.pbf nwr/place=sea,ocean nwr/natural=bay,strait -o region/waters.osm.pbf -O
  step "clean East Sea" py build/clean_sea.py build/east-sea.geojson region/sea.osm.pbf region/waters.osm.pbf region/sea.osc
  step "apply sea cleaning" osm apply-changes region/islands-clean.osm.pbf region/sea.osc -o region/region-clean.osm.pbf -O

  # 2. Administrative units: labels from the current boundaries, former province nodes removed
  step "filter boundaries" osm tags-filter region/region-clean.osm.pbf r/boundary=administrative -o region/admin.osm.pbf -O
  step "export boundaries" osm export region/admin.osm.pbf --geometry-types=polygon -f geojsonseq -o region/admin.geojsonseq -O
  step "admin labels" py build/admin_labels.py region/admin.geojsonseq "$1" region/admin-report.json
  step "filter province nodes" osm tags-filter region/region-clean.osm.pbf n/place=state,province -R -o region/province-nodes.osm.pbf -O
  step "find former provinces" py build/drop_old_province_labels.py region/admin.geojsonseq region/province-nodes.osm.pbf region/old-provinces.osc
  step "drop former provinces" osm apply-changes region/region-clean.osm.pbf region/old-provinces.osc -o region/final.osm.pbf -O

  step "Vietnam outline" py build/vietnam_area.py region/admin.geojsonseq build/sovereignty-areas.geojson region/vietnam.geojson region/band.geojson
}

# region/final.osm.pbf -> region/vietnam.osm.pbf, neighbouring countries removed
cut_vietnam() {
  step "extract border band" osm extract -s smart -S types=multipolygon,boundary -p region/band.geojson region/final.osm.pbf -o region/band.osm.pbf -O
  step "find neighbours" py build/trim_neighbours.py region/vietnam.geojson region/band.osm.pbf region/trim.osc
  step "trim neighbours" osm apply-changes region/final.osm.pbf region/trim.osc -o region/trimmed.osm.pbf -O
  step "extract Vietnam" osm extract -p region/vietnam.geojson region/trimmed.osm.pbf -o region/vietnam.osm.pbf -O
}
