# Third-party licenses

| Component | Origin | License |
|---|---|---|
| Code in `build/*.py`, `build/reefs.yml`, `web/`, `serve.py`, `scripts/`, `tests/`, `docker/`, `addons/`, `examples/`, `compose*.yml` | this repository | MIT |
| `build/base-style.json` and the style generated from it | [OSM Bright](https://github.com/openmaptiles/osm-bright-gl-style) by OpenMapTiles, [OpenFreeMap](https://github.com/hyperknot/openfreemap-styles) fork, modified to prefer Vietnamese names | code BSD 3-Clause, design CC-BY 4.0 |
| `build/sovereignty-labels.geojson` (some coordinates come from OSM), the tiles, the administrative labels and the place search data | [OpenStreetMap](https://www.openstreetmap.org/copyright) | ODbL 1.0 |
| `build/extra-places.tsv`, places that OpenStreetMap lacks, added to the tiles, the place search and the data of `addons/data` | [Overture Maps](https://docs.overturemaps.org/attribution/) (mostly from Meta), release 2026-12-16.0: selected with OpenStreetMap, names edited | [CDLA-Permissive 2.0](LICENSES/cdla-permissive-2.0.md), a few places CC0 1.0. The map with them is under ODbL 1.0 |
| Tile schema | [OpenMapTiles](https://github.com/openmaptiles/openmaptiles) | code BSD 3-Clause, design CC-BY 4.0 |
| Noto Sans fonts (in the released map, without the Chinese, Japanese and Korean characters that the map does not use) | [openmaptiles/fonts](https://github.com/openmaptiles/fonts) | SIL OFL 1.1 |
| Data produced by `addons/data` | [OpenStreetMap](https://www.openstreetmap.org/copyright), completed by this repository | ODbL 1.0 |
| Elevation tiles downloaded by `addons/terrain`, not distributed here | [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) | see their [attribution](https://github.com/tilezen/joerd/blob/master/docs/attribution.md) |
| Population grid downloaded by `addons/gis`, not distributed here | [WorldPop R2025A](https://hub.worldpop.org/geodata/summary?id=75407), University of Southampton, [10.5258/SOTON/WP00839](https://doi.org/10.5258/SOTON/WP00839) | CC BY 4.0, as marked in the file. The WorldPop site also says that data derived from Microsoft building footprints is under ODbL, and this grid uses them among others: ask WorldPop before you redistribute it |
| Building footprints downloaded by `addons/gis`, not distributed here | [Google Open Buildings v3](https://sites.research.google/gr/open-buildings/) | CC BY 4.0 or ODbL 1.0, as you choose |
| Satellite imagery and land cover downloaded by `addons/imagery`, not distributed here | [ESA WorldCover 2021 v200](https://esa-worldcover.org/en/data-access) and its Sentinel-2 composite. © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `addons/address/table.json` | Conversion table of the [National Statistics Office](https://danhmuchanhchinh.nso.gov.vn/) (Decision 19/2025/QĐ-TTg), corrected from the resolutions | official document, outside copyright (Article 15 of the Law on Intellectual Property) |
| Names of the units merged before 2025 in the same file, and the pinned copy of that table | [vietnam-address-kit](https://github.com/zindont/vietnam-address-kit) | [MIT](LICENSES/vietnam-address-kit.md) |
| MapLibre GL JS 5.22.0 (in the released map) | [maplibre-gl-js](https://github.com/maplibre/maplibre-gl-js) | [BSD 3-Clause](LICENSES/maplibre-gl.md) |
| Sprite (in the released map) | OpenFreeMap, from OSM Bright | same as OSM Bright, Maki icons CC0 |

Full license texts of the style: [OSM Bright](LICENSES/osm-bright-gl-style.md),
[OpenFreeMap styles](LICENSES/openfreemap-styles.md).

Any map shown to users must display:

> © [OpenMapTiles](https://openmaptiles.org/), [OpenStreetMap](https://www.openstreetmap.org/copyright), [chronical](https://github.com/DoTuanAnh2k1/vn-basemap)

It may fold into an "i" button after five seconds or once the user moves the map, as the bundled map
page does. Keep the links, and do not shorten the names: "OSM" does not credit OpenMapTiles.
