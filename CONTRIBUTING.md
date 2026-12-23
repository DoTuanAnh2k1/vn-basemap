# Contributing

Thank you for helping. Issues and pull requests are welcome in Vietnamese or English.

## Where to fix what

| Problem | Where |
|---|---|
| Road, building, shop, village or street name | [OpenStreetMap](https://www.openstreetmap.org/fixthemap). It reaches this map in a later release |
| Name or position of an island or reef in Hoang Sa and Truong Sa | `build/sovereignty-labels.geojson` |
| Missing or wrong province or commune | The boundary on OpenStreetMap, or `build/admin_labels.py` if OpenStreetMap is right |
| Colours, fonts, label sizes, what shows at which zoom | `build/build_style.py` |
| Foreign name or boundary still visible in Hoang Sa or Truong Sa | `build/clean_osm.py`, and add a check to `tests/check_basemap.py` |
| Foreign name elsewhere in the East Sea | `build/clean_sea.py`, area in `build/east-sea.geojson` |
| Search results, commune lookup | `build/place_index.py`, `web/files/vn-places.js`, checked by `tests/check_places.mjs` |
| Map page, dark colours | `web/`, `build/dark_style.py` |
| Search API, routing, PostGIS, terrain, WMS, addresses, MCP, HTTP API, demo page, gateway | `addons/`, see [addons/README.md](addons/README.md) |
| Commune or province changed by a new resolution, in the address conversion | `addons/address/changes.tsv` |
| Installation | `compose.yml`, `compose.vietnam.yml`, `README.md` |

Not sure? Open an issue first. Please also do so before starting a large change.

## Sovereignty

Hoang Sa and Truong Sa belong to Vietnam, and this map shows them that way. Changes that remove or
weaken their Vietnamese labels, or bring back another country's names, boundaries or claim lines
there, are not accepted. `tests/check_basemap.py` enforces the main rules: do not loosen a check to
make a build pass.

Every changed name or coordinate needs a source, such as an official document or a published map. Do
not take names from `name:vi` on OpenStreetMap in this area, many are transliterated from Chinese. Do
not copy from Google Maps or other maps whose license does not allow it.

## Build and test your change

You need Linux x86_64 or Windows with WSL2, Docker, `git`, `curl`, `unzip`, 16 GB of RAM and about
15 GB of free disk. You do not need the 96 GB planet file: a ready-cut region is available.

```bash
git clone https://github.com/<you>/vn-basemap.git
cd vn-basemap
git checkout -b my-change

scripts/download-region.sh                       # OSM data of the region, about 920 MB
scripts/build.sh --from-region                   # add --vietnam-only for the smaller map
```

The first build also downloads about 900 MB of coastline and Natural Earth data. A build takes from a
few minutes on an SSD to much longer on a hard disk. It runs `tests/check_basemap.py` at the end and
prints `BUILD COMPLETE` when everything passes.

Look at the result:

```bash
scripts/package.sh 0.0.1                         # add out-vietnam for the smaller map
docker run --rm -p 8080:8080 -v "$PWD/out/package:/data:ro" \
  maptiler/tileserver-gl:v5.6.0 --config /data/config.json
```

Then open http://localhost:8080. Check Hoang Sa and Truong Sa at zoom 5, 7 and 9:
labels compete for space, so a style change elsewhere can hide one of them.

Changed the coverage area? The ready-cut region does not extend past it, so run
`scripts/build.sh` without `--from-region`.

## Add-ons

Each directory in `addons/` runs on its own and must not change the released map. They all read
`addons/data/out/`, never the raw `region/region.osm.pbf`. An add-on that returns places needs checks in
`addons/tests/` showing that Hoang Sa and Truong Sa are in Vietnam: third-party software often ships its own
country data that says otherwise.

```bash
docker compose -f addons/data/compose.yml run --rm prepare
docker compose -f addons/gis/compose.yml up -d
python3 addons/tests/check_services.py gis
```

## Pull requests

GitHub Actions checks every pull request: linting always, a Vietnam-only build with
`tests/check_basemap.py` when the map changes, a real installation when a compose file changes, and every add-on when `addons/` or the data steps change. The
rendered images are attached to the build run as `map-images`. On your first pull request the
maintainer has to approve the run.

- One topic per pull request, branched from `main`.
- Code, comments, script output and commit messages are in English. `README.md` is in Vietnamese.
- Commit messages are short and say what changes, for example `Move the Truong Sa label below the reefs`.
- Python follows the style of the
  existing files and pins any new dependency in `docker/`.
- The final map must not need the Internet: no external URL in the style.
- Do not commit generated files (`sources/`, `region/`, `out/`...). The maintainer publishes releases
  and updates the checksums in the compose files.

## License

Your code is released under the [MIT license](LICENSE). Map data stays under ODbL and the style under
the licenses listed in [NOTICE.md](NOTICE.md).
