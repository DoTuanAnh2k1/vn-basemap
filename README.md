# vn-basemap

**vn-basemap ra đời để tạo một bản đồ Việt Nam dùng được offline, thể hiện rõ Hoàng Sa và Trường Sa thuộc Việt Nam.**
Bản đồ được dựng từ OpenStreetMap, có nhãn tiếng Việt cho hai quần đảo, từng đảo, đá và 34 tỉnh, thành phố.

Từ bản đồ nền đó, dự án phát triển thành **bộ công cụ GIS và dẫn đường mã nguồn mở cho Việt Nam**.
Bạn có thể [chạy riêng bản đồ](#cài-đặt-nhanh) mà không cần API key, hoặc [tự triển khai các tiện ích](addons/README.md)
để tìm địa chỉ, tính lộ trình và phân tích dữ liệu không gian.

*vn-basemap is an open-source, offline-first geospatial and navigation toolkit for Vietnam.
At its core is a self-hosted OpenStreetMap basemap that shows Hoàng Sa (Paracel Islands)
and Trường Sa (Spratly Islands) as part of Vietnam.*

| Hoàng Sa | Trường Sa |
|---|---|
| ![Hoàng Sa](docs/images/hoang-sa.png) | ![Trường Sa](docs/images/truong-sa.png) |

| Bắc Bộ | Hà Nội |
|---|---|
| ![Bắc Bộ](docs/images/bac-bo.png) | ![Hà Nội](docs/images/ha-noi.png) |

Ảnh: © [OpenMapTiles](https://openmaptiles.org/), [OpenStreetMap](https://www.openstreetmap.org/copyright), [chronical](https://github.com/DoTuanAnh2k1/vn-basemap)

## Khác gì bản đồ OSM có sẵn

- **Hoàng Sa, Trường Sa**: tên và ranh hành chính nước ngoài, tuyến phà từ Hải Nam được bỏ ngay từ
  dữ liệu gốc, nên tile sạch với mọi style. Nhãn tiếng Việt của hai quần đảo và từng đảo, đá nằm
  trong `build/sovereignty-labels.geojson`.
- **Biển Đông** chỉ mang tên tiếng Việt. Tên tiếng Trung của núi ngầm, bãi ngầm trên biển được bỏ.
- **Rạn san hô, bãi cạn** có lớp tile riêng, vì schema OpenMapTiles không có.
- **Hành chính hiện hành**: nhãn 34 tỉnh/thành và cấp xã sinh từ ranh OSM, bỏ nhãn tỉnh cũ.
- **Tìm địa điểm và tra xã, tỉnh** ngay trên máy: khoảng 290.000 địa điểm, gõ có dấu hay không dấu đều
  được, có cả số nhà ở nơi OpenStreetMap đã có. Bấm vào một địa điểm để xem tên, loại, tọa độ, bấm chỗ khác để biết
  điểm đó thuộc xã, phường nào.
- **Tìm quanh đây**: bệnh viện, cây xăng, ATM, chợ, quán ăn, bến xe... gần chỗ đang xem nhất.
- **Đo khoảng cách, chép và dán tọa độ, vị trí của tôi** có sẵn trên trang bản đồ.
- **Nền sáng và nền tối**, cùng một bộ tile.
- **Offline**: tile, font, sprite, dữ liệu tìm kiếm đều nằm trong một gói.

Vùng phủ là hình chữ nhật 100-118,8°Đ, 4-24,5°B, zoom 0-14. Ngoài khung này bản đồ trống, nên giới
hạn vùng xem ở phía web như ví dụ bên dưới.

## Hai phiên bản

| | Đầy đủ | Chỉ Việt Nam |
|---|---|---|
| Nội dung | Việt Nam và các nước xung quanh | Đất liền, biển đảo Việt Nam, đủ Hoàng Sa và Trường Sa. Nước khác chỉ còn hình nền trống |
| Dung lượng tải | 1,2 GB | 360 MB |
| Lệnh chạy | `docker compose up -d` | `docker compose -f compose.vietnam.yml up -d` |

Độ chi tiết trong lãnh thổ Việt Nam của hai bản như nhau.

![Bản chỉ Việt Nam](docs/images/vietnam-only.png)

## Yêu cầu kỹ thuật

**Để chạy bản đồ** (đa số người dùng chỉ cần phần này):

| | Yêu cầu |
|---|---|
| Hệ điều hành | Windows 10/11, macOS (Intel hoặc Apple Silicon), Linux (x86_64 hoặc arm64) |
| Phần mềm | [Docker Desktop](https://www.docker.com/products/docker-desktop/) trên Windows/macOS, hoặc Docker Engine kèm Compose v2 trên Linux |
| RAM trống | 2 GB (đo thực tế khoảng 1 GB khi tải nặng) |
| Đĩa trống | Bản đầy đủ: 6 GB lúc cài, còn khoảng 3 GB sau khi cài. Bản chỉ Việt Nam: 3 GB |
| Mạng | Chỉ cần lần đầu để tải bản đồ và image Docker |

**Để tự dựng lại từ dữ liệu OSM** (không bắt buộc):

| | Yêu cầu |
|---|---|
| Hệ điều hành | Linux x86_64, hoặc Windows với WSL2. Chưa hỗ trợ macOS |
| Phần mềm | Docker, `bash`, `curl`, `unzip`, `git` |
| RAM | 16 GB trở lên |
| Đĩa trống | 120 GB, riêng file planet khoảng 96 GB. Dùng vùng cắt sẵn thì chỉ cần khoảng 15 GB |

## Cài đặt nhanh

Cài Docker, mở terminal (trên Windows là PowerShell) rồi chạy:

```
git clone https://github.com/DoTuanAnh2k1/vn-basemap.git
cd vn-basemap
```

Rồi chọn một trong hai:

```
docker compose up -d                            # bản đầy đủ
docker compose -f compose.vietnam.yml up -d     # bản chỉ Việt Nam
```

Không có `git` thì [tải file ZIP](https://github.com/DoTuanAnh2k1/vn-basemap/archive/refs/heads/main.zip),
giải nén rồi mở terminal trong thư mục đó. Đổi qua lại giữa hai bản chỉ cần chạy lệnh của bản kia, nó
sẽ tải và thay bản đang chạy.

Lần đầu Docker tải bản đồ dựng sẵn, nhanh hay chậm tuỳ mạng. Xong thì mở
**[http://localhost:8080](http://localhost:8080)** để xem.

| Việc | Lệnh |
|---|---|
| Xem trạng thái tải | `docker compose logs -f download` |
| Dừng | `docker compose down` |
| Gỡ, xoá cả dữ liệu bản đồ | `docker compose down -v` |
| Cập nhật bản mới | `git pull` rồi chạy lại lệnh `up -d` ở trên |

Cổng 8080 đã có chương trình khác dùng thì tạo file `.env` cạnh `compose.yml` với nội dung
`PORT=9000`, rồi chạy lại lệnh `up -d` ở trên.

### Máy không có Internet

Ở máy có mạng, tải `vn-basemap.tar.gz` (hoặc `vn-basemap-vietnam.tar.gz`) từ [trang Releases](https://github.com/DoTuanAnh2k1/vn-basemap/releases/latest)
và lưu image. Hai máy khác loại chip thì thêm `--platform` của máy đích vào lệnh `pull`, ví dụ
`--platform linux/amd64`:

```
docker pull maptiler/tileserver-gl:v5.6.0
docker save -o tileserver.tar maptiler/tileserver-gl:v5.6.0
```

Chép hai file sang máy kia, mở terminal ở thư mục chứa chúng:

```
docker load -i tileserver.tar
mkdir map
tar -xf vn-basemap.tar.gz -C map
docker run -d --name vn-basemap --restart unless-stopped -p 8080:8080 -v "${PWD}/map:/data:ro" maptiler/tileserver-gl:v5.6.0 --config /data/config.json
```

### Không dùng Docker

Chỉ cần [Python](https://www.python.org/downloads/) 3.8 trở lên, không phải cài thêm gói nào. Hợp với máy yếu, hoặc máy không cài được Docker:

```
python3 serve.py            # bản chỉ Việt Nam
python3 serve.py --full     # bản đầy đủ
```

Trên Windows, gõ `python` thay cho `python3`. Lần đầu script tải bản đồ về thư mục `map-vietnam/` (hoặc `map/`), những lần sau chạy
không cần mạng. Máy không có Internet thì giải nén file tải ở trang Releases rồi chạy `serve.py` nằm trong đó.

| Việc | Cách làm |
|---|---|
| Đổi cổng | `--port 9000` |
| Mở từ điện thoại, máy khác cùng Wi-Fi | `--host 0.0.0.0`, rồi mở `http://<IP của máy>:8080` |

Địa chỉ của trang bản đồ, style vector, tile vector và tìm địa điểm giống hệt bản Docker. Cách này **không có tile ảnh và WMTS**, nên
Leaflet, OpenLayers, QGIS, ArcGIS dùng tile ảnh vẫn cần Docker. Để đưa lên Internet cho nhiều người dùng thì cũng nên dùng Docker.

Nút "vị trí của tôi" chỉ hiện khi mở bằng `localhost` hoặc HTTPS, do trình duyệt quy định.

## Nhúng vào web

Đổi `localhost:8080` thành địa chỉ máy chủ của bạn.

| Dùng cho | Địa chỉ |
|---|---|
| Tile ảnh (Leaflet, OpenLayers, QGIS...) | `http://localhost:8080/styles/vn/{z}/{x}/{y}.png` |
| Style vector (MapLibre GL) | `http://localhost:8080/styles/vn/style.json` |
| Nền tối | thay `vn` bằng `vn-dark` trong hai địa chỉ trên |
| WMTS (QGIS, ArcGIS...) | `http://localhost:8080/styles/vn/wmts.xml`, nền tối `http://localhost:8080/styles/vn-dark/wmts.xml` |
| Tìm địa điểm, tra xã và tỉnh | `http://localhost:8080/files/vn-places.js` |

Leaflet:

```js
const map = L.map('map', {
  center: [16, 108], zoom: 6, minZoom: 5, maxBounds: [[4, 100], [24.5, 118.8]]
})
L.tileLayer('http://localhost:8080/styles/vn/{z}/{x}/{y}.png', {
  attribution: '<details open id="credit"><summary>i</summary>© <a href="https://openmaptiles.org/">OpenMapTiles</a>, ' +
    '<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>, ' +
    '<a href="https://github.com/DoTuanAnh2k1/vn-basemap">chronical</a></details>'
}).addTo(map)
map.attributionControl.setPrefix(false)
setTimeout(() => { document.getElementById('credit').open = false }, 5000)
```

MapLibre GL JS:

```js
new maplibregl.Map({
  container: 'map',
  style: 'http://localhost:8080/styles/vn/style.json',
  center: [108, 16], zoom: 5, minZoom: 4, maxBounds: [[100, 4], [118.8, 24.5]],
  attributionControl: { compact: true }   // dòng ghi nguồn tự có trong style, thu vào nút "i"
})
```

Tìm địa điểm và tra xã, tỉnh theo tọa độ, dùng được với mọi thư viện bản đồ:

```js
import { VnPlaces } from 'http://localhost:8080/files/vn-places.js'
const places = new VnPlaces('http://localhost:8080/files/')

await places.search('nguyen hue da nang')
// [{ name: 'Đường Nguyễn Huệ', type: 'Đường', lon, lat, commune: 'Phường Hội An', province: 'Thành phố Đà Nẵng' }, ...]
await places.locate(106.698, 10.7725)
// { commune: 'Phường Bến Thành', province: 'Thành phố Hồ Chí Minh', geometry }
await places.nearby('fuel', [106.698, 10.7725], { limit: 5 })
// [{ name, type: 'Cây xăng', lon, lat, commune, province, distance }, ...] gần nhất trước, mét theo đường chim bay
await places.kinds()
// [{ id: 'health', label: 'Bệnh viện' }, { id: 'pharmacy', label: 'Nhà thuốc' }, ...]
```

Trang mẫu chép về dùng ngay cho Leaflet, OpenLayers, MapLibre, React và Flutter: [`examples/`](examples/README.md).

Gõ viết tắt hay đầy đủ đều được: `THPT`, `THCS`, `UBND`, `BV`, `ĐH`, `QL`...

Tên và vị trí lấy từ OpenStreetMap. Trường học, y tế, trụ sở, chợ, nơi thờ tự... mà OpenStreetMap chưa có thì lấy thêm từ
[Overture Maps](https://overturemaps.org), ở cả 34 tỉnh, thành. Các điểm thêm này chưa được khảo sát thực địa. So với những nơi
OpenStreetMap cũng có, một nửa lệch dưới 50 m, khoảng 1/8 lệch trên 500 m, 4% lệch trên 2 km. Chữ "(cũ)" là trụ sở của xã, huyện trước 1/7/2025. Vẫn có nơi còn thiếu. Thấy điểm nào sai thì bấm vào
nó rồi chọn "Báo sai", trình duyệt mở sẵn một mẫu trên GitHub để bạn điền và gửi.

Số nhà chỉ có ở nơi OpenStreetMap đã ghi, khoảng vài chục nghìn số, chủ yếu trong các thành phố lớn. Không có đúng số cần tìm thì kết quả là
con đường và vài số gần nhất. Ranh giới xã chỉ để
tham khảo, không thay cho hồ sơ địa giới.

## Bộ công cụ GIS và dẫn đường

Bản phát hành chỉ gồm bản đồ nền và các tính năng offline đi kèm. Bạn có thể tự chạy từng
[tiện ích](addons/README.md) trên máy của mình và dùng [mã mẫu](examples/README.md) để tích hợp vào ứng dụng.

- **Tìm địa chỉ và tính lộ trình** với Nominatim, Valhalla và API dùng chung.
- **Phân tích dữ liệu không gian** trong QGIS hoặc PostGIS với các lớp hành chính, địa hình và ảnh vệ tinh.
- **Xây dựng ứng dụng bản đồ** với MapLibre, Leaflet, React hoặc Flutter.

| Tiện ích | Làm được gì |
|---|---|
| `data` | Ranh giới 34 tỉnh/thành, cấp xã, đảo dạng GeoPackage và GeoJSON, kèm dự án QGIS |
| `search` | API tìm kiếm chuẩn Nominatim, có cả số nhà, và từ toạ độ ra địa chỉ đầy đủ |
| [`roads`](addons/roads/README.md) | Rà soát mạng đường, biển báo, khớp GPS, so sánh tuyến và mô phỏng cảnh báo |
| `routing` | Tìm đường ô tô, xe máy, xe đạp, đi bộ, vùng đi tới được trong X phút |
| `gis` | PostGIS, API GeoJSON có lọc, vector tile, nạp lớp dữ liệu riêng |
| `terrain` | Độ cao, đổ bóng, địa hình 3D, đường đồng mức |
| `imagery` | Ảnh vệ tinh và lớp phủ mặt đất năm 2021, chi tiết tới 10 m |
| `address` | Đổi địa chỉ trước 1/7/2025 sang 34 tỉnh, thành mới, cả file CSV |
| `wms` | WMS và WMTS cho phần mềm GIS, CAD, có hệ toạ độ VN-2000 |
| `api` | Một API chung, ổn định cho search, gis, routing, address: OpenAPI 3.1, có trang thử, đổi toạ độ VN-2000, danh sách tỉnh, xã |
| `demo` | Trang web dùng thử các phần trên, kèm đo đạc, vẽ, nhập và xuất GeoJSON, đổi toạ độ VN-2000, đổi địa chỉ cũ |
| `gateway` | Đưa lên máy chủ: một địa chỉ HTTPS chung, chọn phần nào mở, phần nào cần token |
| `mcp` | Cho trợ lý AI tìm địa điểm, tra xã, tìm đường, đổi địa chỉ cũ bằng các tiện ích đang chạy |

Mọi tiện ích đều trả về Hoàng Sa thuộc thành phố Đà Nẵng, Trường Sa thuộc tỉnh Khánh Hòa, Việt Nam.

## Tự dựng bản đồ

Chỉ cần khi muốn dữ liệu OSM mới hơn, đổi style hoặc vùng phủ.

```bash
scripts/build.sh                  # tải planet, cắt vùng, làm sạch, sinh tile, kiểm
scripts/package.sh 2026.1222.1    # đóng gói vào out/package, phiên bản dạng số.số.số
docker run --rm -p 8080:8080 -v "$PWD/out/package:/data:ro" \
  maptiler/tileserver-gl:v5.6.0 --config /data/config.json
```

Lâu nhất là tải planet. Đứt giữa chừng thì chạy lại, script tải tiếp chỗ dở. Phải dùng planet vì bản
trích Việt Nam của Geofabrik không chứa Hoàng Sa và Trường Sa.

Những lần sau nếu không cần dữ liệu mới, chạy `scripts/build.sh --from-region` để dùng lại vùng đã cắt.
Muốn thử nhanh mà không tải planet thì chạy `scripts/download-region.sh` trước, sẽ có sẵn vùng đã cắt.

Bản chỉ Việt Nam: thêm `--vietnam-only` khi dựng, kết quả ở `out-vietnam/`, rồi đóng gói bằng
`scripts/package.sh 2026.1222.1 out-vietnam`.

| Muốn đổi | Sửa ở |
|---|---|
| Tên, vị trí nhãn đảo và quần đảo | `build/sovereignty-labels.geojson` |
| Màu sắc, cỡ chữ, thứ tự lớp | `build/build_style.py`, `build/base-style.json` |
| Màu nền tối | `build/dark_style.py` |
| Địa điểm bổ sung ngoài OSM | `build/extra-places.tsv`, cách chọn ở `build/pick_places.py`, lấy bản mới bằng `scripts/update-extra-places.sh` |
| Địa điểm nào tìm được, thứ tự ưu tiên | `build/place_index.py`, `web/files/vn-places.js` |
| Trang bản đồ | `web/` |
| Vùng phủ (phải dựng đầy đủ lại) | cả `build/coverage.geojson` và `build/coverage.poly` |

Cuối mỗi lần dựng, `tests/check_basemap.py` báo lỗi nếu tile còn tên hoặc chữ nước ngoài trong vùng
hai quần đảo, thiếu nhãn chủ quyền, sai danh sách 34 tỉnh/thành, hoặc style còn trỏ ra Internet.
`scripts/render-offline.sh <thư mục>` chụp vài ảnh từ container không có mạng.

## Bố cục

```
compose.yml            chạy bản đầy đủ
compose.vietnam.yml    chạy bản chỉ Việt Nam
build/                 làm sạch dữ liệu, nhãn hành chính, style, vùng phủ, lớp rạn
web/                   trang bản đồ, tìm địa điểm
scripts/               dựng, tải planet và font/sprite, đóng gói, chụp thử offline
tests/                 kiểm bản đồ sau khi dựng
docker/                image công cụ (osmium, pyosmium, test)
addons/                tiện ích GIS tuỳ chọn, không nằm trong bản phát hành
```

## Đóng góp

Mọi góp ý và pull request đều được hoan nghênh, viết tiếng Việt hay tiếng Anh đều được.

- **Sai tên đảo, nhãn hoặc địa giới**: [mở issue](https://github.com/DoTuanAnh2k1/vn-basemap/issues/new/choose)
  kèm vị trí và nguồn.
- **Sai đường, nhà cửa, địa danh khác**: sửa thẳng trên [OpenStreetMap](https://www.openstreetmap.org/fixthemap),
  bản đồ này sẽ có ở lần dựng sau.
- **Trường, trạm y tế, trụ sở... sai vị trí hoặc không còn**: nếu OpenStreetMap không có điểm đó thì nó nằm trong
  `build/extra-places.tsv`. Sửa hoặc xoá dòng tương ứng, hoặc mở issue.
- **Gửi code**: tạo nhánh từ `develop`, sửa, dựng thử rồi mở pull request. Code, comment và commit viết tiếng Anh.
  Không cần tải planet:

```bash
scripts/download-region.sh        # dữ liệu vùng đã cắt sẵn, khoảng 920 MB
scripts/build.sh --from-region    # dựng và kiểm
```

Không nhận thay đổi làm sai chủ quyền Việt Nam ở Hoàng Sa và Trường Sa. Hướng dẫn đầy đủ (tiếng Anh):
[CONTRIBUTING.md](CONTRIBUTING.md).

Người đóng góp: [@DoTuanAnh2k1](https://github.com/DoTuanAnh2k1), [@chronnie](https://github.com/chronnie).

## Giấy phép

Mã nguồn theo [MIT](LICENSE). Style, dữ liệu và font có giấy phép riêng, xem [NOTICE.md](NOTICE.md).
Khi hiển thị bản đồ phải ghi `© OpenMapTiles, OpenStreetMap, chronical` kèm link. Có thể thu dòng này
vào nút "i" sau 5 giây hoặc khi người xem di chuyển bản đồ, như các ví dụ ở trên.
