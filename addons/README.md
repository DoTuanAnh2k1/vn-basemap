# Tiện ích GIS

Các phần tuỳ chọn chạy thêm bên cạnh bản đồ. Mỗi thư mục độc lập: bật cái nào dùng cái đó, tắt đi không
ảnh hưởng tới bản đồ. Chỉ cần Docker, chạy được trên Windows, macOS và Linux.

## Chủ quyền

Hoàng Sa thuộc thành phố Đà Nẵng, Trường Sa thuộc tỉnh Khánh Hòa, Việt Nam. Phần mềm và dữ liệu có sẵn
thường không thể hiện đúng như vậy, nên các tiện ích sửa lại từ gốc:

- Dữ liệu OSM thô có tên nước ngoài ở hai quần đảo. Các tiện ích chỉ dùng dữ liệu đã làm sạch, cùng quy tắc
  với bản đồ.
- Ranh giới trong OSM thiếu Đặc khu Hoàng Sa, và ranh giới Việt Nam, Đà Nẵng, Khánh Hòa không phủ đủ hai quần
  đảo. `data` bổ sung các phần thiếu, cùng tên tiếng Việt của từng đảo, đá.
- Nominatim kèm sẵn một bảng quốc gia gán Hoàng Sa và một phần Trường Sa cho nước khác. `search` thay bảng này.

`addons/tests/` kiểm từng đảo và cả vùng biển giữa các đảo trên mọi tiện ích. Nâng phiên bản image thì chạy lại.

Phần ranh giới bổ sung là vùng dự án dùng để vẽ hai quần đảo, không phải đường cơ sở hay ranh giới pháp lý.

## Bắt đầu

Chuẩn bị dữ liệu một lần. Lần đầu tải khoảng 920 MB dữ liệu OSM đã cắt sẵn:

```
docker compose -f addons/data/compose.yml run --rm prepare
```

Rồi bật phần cần dùng:

```
docker compose -f addons/search/compose.yml up -d
docker compose -f addons/routing/compose.yml up -d
docker compose -f addons/gis/compose.yml up -d
docker compose -f addons/terrain/compose.yml up -d
docker compose -f addons/imagery/compose.yml up -d      # lần đầu tải 2 GB
docker compose -f addons/wms/compose.yml up -d
docker compose -f addons/address/compose.yml up -d      # không cần bước chuẩn bị dữ liệu
docker compose -f addons/demo/compose.yml up -d
docker compose -f addons/api/compose.yml up -d          # một API chung cho search, gis, routing, address
docker compose -f addons/mcp/compose.yml up -d
docker compose -f addons/gateway/compose.yml up -d      # khi đưa lên máy chủ
```

| Tiện ích | Địa chỉ | Đổi cổng trong `.env` |
|---|---|---|
| Bản đồ (`docker compose up -d`) | http://localhost:8080 | `PORT` |
| `search` | http://localhost:8081 | `SEARCH_PORT` |
| `routing` | http://localhost:8082 | `ROUTING_PORT` |
| `gis`: API GeoJSON | http://localhost:8083 | `GIS_FEATURES_PORT` |
| `gis`: vector tile | http://localhost:8084 | `GIS_TILES_PORT` |
| `gis`: PostGIS | localhost:5433, chỉ từ máy này | `GIS_DB_PORT` |
| `terrain` | http://localhost:8085 | `TERRAIN_PORT` |
| `imagery` | http://localhost:8089 | `IMAGERY_PORT` |
| `wms` | http://localhost:8087/mapproxy/service | `WMS_PORT` |
| `address` | http://localhost:8086 | `ADDRESS_PORT` |
| `demo` | http://localhost:8090 | `DEMO_PORT` |
| `api` | http://localhost:8092 | `API_PORT` |
| `mcp` | http://localhost:8088/mcp, chỉ từ máy này | `MCP_PORT` |
| `gateway` | http://localhost, hoặc tên miền của bạn | `HTTP_PORT`, `HTTPS_PORT` |

File `.env` đặt trong thư mục của tiện ích, ví dụ `addons/search/.env`. Đổi cổng thì sửa cả
`addons/demo/www/config.js` để trang demo tìm thấy.

`search` và `routing` xử lý dữ liệu ở lần chạy đầu nên phải chờ. Xem tiến độ bằng `logs -f`, ví dụ
`docker compose -f addons/search/compose.yml logs -f`. Tắt bằng `down`, xoá cả dữ liệu bằng `down -v`.

Sau khi tải ảnh Docker và dữ liệu, mọi tiện ích chạy không cần Internet.

## Dữ liệu (`data`)

Kết quả nằm trong `addons/data/out/`:

| File | Nội dung |
|---|---|
| `vietnam-admin.gpkg` | 4 lớp `country`, `provinces`, `communes`, `islands`. Kéo thẳng vào QGIS |
| `country.geojson`, `provinces.geojson`, `communes.geojson`, `islands.geojson` | Cùng các lớp đó, mỗi lớp một file |
| `vietnam.osm.pbf` | OSM Việt Nam đã làm sạch, dùng được với các công cụ OSM khác |

File này có thêm các địa điểm mà OSM thiếu, lấy từ [Overture Maps](https://overturemaps.org) và chưa khảo sát
thực địa ([`build/extra-places.tsv`](../build/extra-places.tsv)). Chúng là các node có ID từ 21.000.000.000 trở lên. `search`,
`gis` đều dùng.

Ranh giới tỉnh ven biển trong OSM gồm cả vùng biển, đừng dùng để tính diện tích đất liền.

## Tìm kiếm (`search`)

[Nominatim](https://nominatim.org/release-docs/latest/api/Overview/). Tìm theo tên, và từ toạ độ ra địa chỉ:

```
http://localhost:8081/search?q=Đảo Song Tử Tây&format=jsonv2
http://localhost:8081/reverse?lat=16.534&lon=111.608&format=jsonv2
```

Bản đồ đã có sẵn tìm địa điểm offline (`vn-places.js`), nhẹ hơn và gợi ý khi đang gõ. Cần `search` khi muốn tìm
theo số nhà, muốn API cho backend, hoặc dùng thư viện đã hỗ trợ Nominatim. Máy yếu thì đặt `SEARCH_STYLE=street` (chỉ địa danh và
đường) hoặc `address` trong `addons/search/.env` trước lần chạy đầu.

## Kiểm tra mạng đường (`roads`)

[Kiểm tra kết nối, số làn, quan hệ cấm rẽ và xuất lớp biển báo](roads/README.md)
từ dữ liệu đã chuẩn bị. Có thể [khớp vệt GPS vào đường](roads/MATCH.md) khi bật Valhalla.

## Tìm đường (`routing`)

[Valhalla](https://valhalla.github.io/valhalla/api/). `costing` nhận `auto` (ô tô), `motor_scooter` (xe máy),
`bicycle`, `pedestrian`:

```
http://localhost:8082/route?json={"locations":[{"lat":16.0544,"lon":108.2022},{"lat":16.061,"lon":108.2478}],"costing":"motor_scooter","language":"vi-VN"}
http://localhost:8082/isochrone?json={"locations":[{"lat":16.0544,"lon":108.2022}],"costing":"motor_scooter","contours":[{"time":15}],"polygons":true}
```

Còn có bảng khoảng cách nhiều điểm (`sources_to_targets`), sắp thứ tự điểm giao hàng (`optimized_route`) và
khớp vệt GPS vào đường (`trace_route`). Hai điểm cách nhau tối đa 500 km theo đường chim bay với xe máy và xe đạp,
250 km với đi bộ, 5.000 km với ô tô.

## PostGIS và API (`gis`)

Lớp có sẵn: `vn.country`, `vn.provinces`, `vn.communes`, `vn.islands`, và OSM trong `osm.points`, `osm.lines`,
`osm.multipolygons`. Bảng mới có cột hình học sẽ tự được phát.

```
http://localhost:8083/collections/vn.communes/items.json?province=Thành phố Đà Nẵng&limit=200
http://localhost:8083/functions/locate/items.json?lon=111.92&lat=8.645
http://localhost:8083/functions/nearby/items.json?lon=105.8525&lat=21.0288&radius=500&tag=amenity&value=cafe
http://localhost:8084/provinces
```

`locate` cho biết xã, tỉnh của một toạ độ. `nearby` tìm điểm OSM theo bán kính mét. Địa chỉ cuối là TileJSON,
dán vào MapLibre hoặc QGIS.

Nạp lớp của bạn (GeoJSON, GeoPackage, Shapefile nén `.zip`, KML, CSV có cột `lon`, `lat`...): chép file vào
`addons/gis/import/`, rồi

```
docker compose -f addons/gis/compose.yml run --rm load cua-hang.geojson cua_hang
docker compose -f addons/gis/compose.yml restart features tiles
```

Kết nối QGIS: máy chủ `localhost`, cổng `5433`, cơ sở dữ liệu, tài khoản và mật khẩu đều là `gis`. Trước khi mở
cho máy khác truy cập, đặt `GIS_PASSWORD` và `GIS_READER_PASSWORD` trong `addons/gis/.env` trước lần chạy đầu,
chỉ gồm chữ cái và chữ số.
Mở http://localhost:8083 bằng trình duyệt thì có trang xem thử, dùng nền là bản đồ ở cổng 8080. Bản đồ ở địa chỉ khác thì
đặt `GIS_MAP_URL` trong `addons/gis/.env`. Trang này tải thư viện từ Internet và không hiện dòng ghi nguồn, chỉ để xem thử.
API và tile chỉ đọc, nhưng không có đăng nhập: ai truy cập được cổng thì xem được mọi bảng.
Đưa lên máy chủ thì xem [`gateway`](#đưa-lên-máy-chủ-gateway).

### Dân số (tuỳ chọn)

Ước tính số người sống trong từng ô khoảng 100 m, ngày 1/1/2025, của
[WorldPop R2025A](https://hub.worldpop.org/geodata/summary?id=75407). `up` không tải phần này. Tải 75 MB, chiếm khoảng
100 MB trong PostGIS, sau đó không cần Internet. Đứt mạng thì chạy lại lệnh đầu, phần đã tải được giữ:

```
docker compose -f addons/gis/compose.yml run --rm population
docker compose -f addons/gis/compose.yml restart features tiles
```

```
http://localhost:8083/functions/population/items.json?lon=108.2022&lat=16.0544&radius=2000
http://localhost:8083/functions/population/items.json?area={"type":"Polygon","coordinates":[[[108.2,16.05],[108.22,16.05],[108.22,16.07],[108.2,16.05]]]}
http://localhost:8083/collections/vn.communes_population/items.json?province=Thành phố Đà Nẵng&limit=200
```

`radius` tính bằng mét, tối đa 50 km. `area` là hình GeoJSON. Tổng theo tỉnh và xã nằm trong `vn.provinces_population` và
`vn.communes_population`, có cả vector tile. Ô bị cắt ngang được tính theo tỉ lệ diện tích nằm trong vùng, như thể dân
sống đều trong ô, nên cộng các vùng kề nhau không bị trùng.

| Trong câu trả lời | Nghĩa |
|---|---|
| `people` | Số người ước tính. `null` là **không có dữ liệu**, không phải không có người |
| `no_data` | Phần diện tích không có dữ liệu, từ 0 đến 1 |
| `note` | Nơi không có dữ liệu |

**Hoàng Sa, Trường Sa, Thổ Châu không có dữ liệu.** File của WorldPop dừng ở kinh độ 109,47°Đ, và tài liệu của họ xếp Trường
Sa vào nhóm lãnh thổ không lập mô hình. Thổ Châu có trong file nhưng gần như trống. Đó là thiếu sót của nguồn, không phải số
dân: hai quần đảo thuộc Việt Nam và có người sinh sống. Tổng của Đà Nẵng, Khánh Hòa, An Giang vì vậy chưa gồm các đặc khu này.

**Đây là mô hình, không phải số đếm.** WorldPop lấy số dân cấp huyện của Tổng điều tra 2019, kéo về tổng quốc gia do Liên Hợp Quốc
ước tính, rồi chia xuống từng ô theo nhà cửa, ánh sáng đêm, đường sá. Bản này còn được ghi là alpha.

- So với dân số trung bình năm 2025 trong [Niên giám thống kê tóm tắt 2025](https://www.nso.gov.vn/default/2026/09/nien-giam-thong-ke-tom-tat-2025/)
  của Cục Thống kê: cả nước 101,3 so với 102,3 triệu (-1,0%, một phần do khác thời điểm).
- Từng tỉnh lệch trung bình 2,2%, từ -6,5% (Bắc Ninh) đến +4,0% (Đồng Tháp). Hà Nội -4,3%, TP. Hồ Chí Minh -4,1%, Đà Nẵng
  -3,0%, Khánh Hòa +1,0%. Các tỉnh, thành đông và nhiều khu công nghiệp thường bị tính thiếu, Đồng bằng sông Cửu Long bị tính thừa.
- Số của xã, và của vùng nhỏ hơn 1 km, chưa có gì để đối chiếu và có thể sai nhiều. Không dùng thay số liệu chính thức để lập kế
  hoạch, phân bổ ngân sách, bầu cử hay cứu hộ.
- Là nơi cư trú, không phải nơi có mặt ban ngày. Khi công bố phải ghi nguồn WorldPop (CC BY 4.0).

Có raster riêng (WGS 84, số người mỗi ô) thì chép vào `addons/gis/import/` rồi chạy
`run --rm population file.tif 2026`.

### Công trình (tuỳ chọn)

Đường viền nhà cửa do máy nhận ra trên ảnh vệ tinh, của [Google Open Buildings v3](https://sites.research.google/gr/open-buildings/)
(2023). Không có tên, số nhà hay loại nhà. Nạp theo tỉnh, hoặc `all` cho cả nước:

```
docker compose -f addons/gis/compose.yml run --rm buildings Huế
docker compose -f addons/gis/compose.yml restart tiles
```

| | Tải về | Trong PostGIS |
|---|---|---|
| Huế | 0,3 GB | khoảng 0,2 GB |
| Đà Nẵng | 0,6 GB | khoảng 0,5 GB |
| Hà Nội | 1,4 GB | khoảng 0,8 GB |
| Cả nước, khoảng 66 triệu công trình | 7,0 GB | khoảng 14 GB |

Google chia file theo ô khoảng 160 km, nên tỉnh nhỏ cũng phải tải cả ô, và tỉnh bên cạnh phải tải lại. File tải về được xoá sau khi nạp.
Đứt giữa chừng thì chạy lại, phần đã nạp được giữ. Cột phải là ước tính từ mẫu 279 nghìn công trình; khi nạp cả nước hãy để trống
gấp đôi.

```js
map.addSource('buildings', { type: 'vector', url: 'http://localhost:8084/buildings' })   // từ zoom 15
map.addLayer({ id: 'google-buildings', type: 'fill', source: 'buildings', 'source-layer': 'buildings',
  filter: ['>=', ['get', 'confidence'], 0.75], paint: { 'fill-color': '#c9b8a6', 'fill-opacity': 0.6 } })
```

- `confidence` từ 0,65 đến 1 là độ chắc chắn của máy, đặt ngưỡng cao hơn thì ít nhầm hơn nhưng sót nhiều hơn. `area_m2` là diện tích.
- **Trùng với OpenStreetMap:** nhà đã vẽ trên OSM thường cũng có ở đây, lệch vài mét, nên chồng hai lớp sẽ thấy viền đôi và đếm
  chung sẽ thừa. Dữ liệu được giữ nguyên, không tự gộp. Chỉ lấy nhà mà OSM chưa có:

```sql
SELECT g.* FROM vn.google_buildings g WHERE NOT EXISTS (
  SELECT 1 FROM osm.multipolygons o WHERE o.building IS NOT NULL AND ST_Intersects(o.geom, g.geom));
```

- **Hoàng Sa, Trường Sa không có dữ liệu**: Google không có file nào ở Hoàng Sa, và các file chạm vào Trường Sa không có công trình
  nào ở đó. Đó là thiếu dữ liệu, không phải không có công trình.
- Bảng `vn.google_buildings` chỉ đọc được bằng tài khoản `gis`, không phát qua API GeoJSON. Khi hiển thị phải ghi nguồn Google.

## Địa hình (`terrain`)

Tile độ cao [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) của vùng phủ, tải một lần. Trong MapLibre:

```js
map.addSource('elevation', { type: 'raster-dem', url: 'http://localhost:8085/elevation', encoding: 'terrarium', tileSize: 256 })
map.addSource('contours', { type: 'vector', url: 'http://localhost:8085/contours' })   // lớp `contour`: ele, major
```

Mặc định tới zoom 11. Muốn chi tiết hơn thì đặt `TERRAIN_MAX_ZOOM=12` trong `addons/terrain/.env`.

## Ảnh vệ tinh và lớp phủ mặt đất (`imagery`)

Hai lớp ảnh năm 2021 của [ESA WorldCover](https://esa-worldcover.org/en/data-access), tải một lần từ AWS, chỉ phần nằm
trong vùng phủ:

- `satellite`: ảnh Sentinel-2 màu tự nhiên, ghép từ ảnh cả năm nên ít mây.
- `landcover`: 11 loại lớp phủ, độ phân giải 10 m. Khi thu nhỏ, mỗi điểm ảnh lấy loại chiếm đa số, không trộn màu.

```js
map.addSource('satellite', { type: 'raster', url: 'http://localhost:8089/satellite', tileSize: 256 })
map.addSource('landcover', { type: 'raster', url: 'http://localhost:8089/landcover', tileSize: 256 })
const label = map.getStyle().layers.find(l => l.type === 'symbol').id   // đặt dưới nhãn để tên đảo luôn hiện
map.addLayer({ id: 'landcover', type: 'raster', source: 'landcover', paint: { 'raster-resampling': 'nearest' } }, label)
```

Phần mềm khác, như QGIS (XYZ Tiles), dùng `http://localhost:8089/satellite/{z}/{x}/{y}`. Trang demo có sẵn hai lớp này kèm chú
giải: bấm lên bản đồ để xem loại lớp phủ, vẽ vùng để xem tỉ lệ từng loại. Muốn làm vậy trong trang của bạn thì chép
`addons/demo/www/landcover.mjs`.

Chọn độ chi tiết trong `addons/imagery/.env`. Lượng tải tính từ kích thước thật của các file nguồn:

| Đặt trong `.env` | Một điểm ảnh | Tải về | Còn lại trên đĩa | Tải ở 50 Mbps |
|---|---|---|---|---|
| `LANDCOVER_MAX_ZOOM=14` (mặc định) | 10 m | 0,24 GB | 0,4 GB | 1 phút |
| `SATELLITE_MAX_ZOOM=12` (mặc định) | 38 m | 1,8 GB | 0,08 GB | 5 phút |
| `SATELLITE_MAX_ZOOM=13` | 19 m | 5,6 GB | khoảng 0,25 GB | 15 phút |
| `SATELLITE_MAX_ZOOM=14` | 10 m | 16 GB | khoảng 0,6 GB | 45 phút |

Vừa tải vừa cắt ảnh, nên máy yếu sẽ lâu hơn. Chạy thử mức mặc định mất 19 phút trên một máy đang bận việc khác. Trong lúc làm cần
trống thêm khoảng 1 GB, mức 14 khoảng 3 GB. Bị ngắt giữa chừng thì chạy lại `up -d`, phần đã tải không tải lại. Đổi mức sau khi
xong thì lớp đó tải lại từ đầu.

**Hoàng Sa, Trường Sa:** nguồn không có ảnh cho mọi đảo. Chỗ thiếu thì trong suốt, vẫn thấy bản đồ và nhãn bên dưới.

- Không có cả hai lớp: đảo An Bang, đảo Bến Lạc, đá Bông Bay, đá Chữ Thập, đá Núi Le, đá Tiên Nữ.
- Chỉ thiếu ảnh vệ tinh: đá Đông, đá En Ca, đá Lát, đá Lồi, đá Lớn, đá Su Bi, đá Tốc Tan.
- Ở bảy đá vừa kể và đá Thuyền Chài, lớp phủ chỉ ghi mặt nước. Điều đó không có nghĩa là ở đó không có gì.

Lớp phủ do máy phân loại, đúng khoảng 77% trên toàn cầu và 82% ở châu Á theo
[tài liệu của ESA](https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/docs/WorldCover_PUM_V2.0.pdf). Cây lâu năm như cao su
tính là cây thân gỗ hoặc cây bụi, không phải đất trồng. Đừng dùng thay số liệu kiểm kê đất đai. Ảnh vệ tinh có vài điểm trống ở chỗ rất sáng như bãi cát, mái nhà.

Hiển thị thì phải ghi nguồn (giấy phép [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), MapLibre tự hiện dòng này:

> © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium

## QGIS và phần mềm GIS khác

**QGIS**: bật bản đồ, chạy `prepare`, rồi mở `addons/data/qgis/vn-basemap.qgs` (QGIS 3.34 trở lên). Trong đó có
nền sáng, nền tối (cần bản đồ 2026.1223.1414 trở lên), ranh giới tỉnh, xã, và các đảo, đá nằm trên cùng. Từ tỉ lệ 1:3.000.000 trở vào mọi đảo đều
có nhãn, nhỏ hơn thì hiện tên quần đảo và tên những đảo còn chỗ. Nhóm "Độ cao" tắt sẵn, cần `terrain`.

Thêm lớp OSM trong PostGIS: Layer > Add from Layer Definition File, chọn `addons/data/qgis/postgis.qlr`. QGIS sẽ hỏi
mật khẩu của tài khoản chỉ đọc `reader`, mặc định là `reader`. Lớp này để riêng vì QGIS kết nối ngay khi mở dự
án: chưa bật `gis` thì lần mở nào cũng bị hỏi mật khẩu.

File dự án viết theo mã nguồn QGIS và chỉ được kiểm bằng script, **chưa mở thử trong QGIS**. Thấy lỗi thì mở issue.

Đừng chồng lên lớp OpenStreetMap có sẵn của QGIS (XYZ Tiles): lớp đó hiện tên nước ngoài ở Hoàng Sa và Trường Sa.

**Phần mềm đọc được WMTS**: không cần tiện ích, dùng thẳng `http://localhost:8080/styles/vn/wmts.xml`.

**Phần mềm chỉ có WMS, hoặc cần hệ toạ độ khác**: bật `wms` ([MapProxy](https://mapproxy.org/)), cần bản đồ đang chạy:

```
http://localhost:8087/mapproxy/service?SERVICE=WMS&REQUEST=GetCapabilities
http://localhost:8087/mapproxy/service?SERVICE=WMTS&REQUEST=GetCapabilities
```

- Lớp `vn` (nền sáng) và `vn-dark` (nền tối, cũng cần bản đồ mới như trên), phủ 100-118,8°Đ, 4-24,5°B.
- WMS 1.1.1 và 1.3.0: EPSG:3857, EPSG:4326, và VN-2000 gồm UTM 48N, 49N (EPSG:3405, 3406), các múi 3°
  (EPSG:5896-5899, 9205-9218). Sai số chuyển hệ khoảng 1 m, chỉ để làm nền.
- WMTS: EPSG:3857 và EPSG:4326.
- Chữ trên ảnh WMS to nhỏ từ 70% đến 140% tuỳ tỉ lệ. WMTS giữ đúng cỡ chữ.
- Ảnh đã vẽ được lưu lại. **Cập nhật bản đồ xong phải xoá**, không thì vẫn thấy ảnh cũ:

```
docker compose -f addons/wms/compose.yml down -v
docker compose -f addons/wms/compose.yml up -d
```

Bản đồ ở cổng hoặc máy khác thì đặt `WMS_MAP_URL` trong `addons/wms/.env`, ví dụ
`WMS_MAP_URL=http://host.docker.internal:9000`. Khi hiển thị vẫn phải ghi nguồn như [bản đồ](../README.md#giấy-phép).

## Đổi địa chỉ cũ sang mới (`address`)

Đổi địa chỉ trước 1/7/2025 (tỉnh, huyện, xã) sang đơn vị hiện nay (34 tỉnh, thành phố, không còn cấp huyện).
Nhận địa chỉ có dấu hoặc không dấu, viết tắt (`P.`, `Q1`, `TX.`, `TT.`, `TPHCM`), thiếu quận, huyện.

**Trên trang web:** bật bản đồ và `demo`, mở http://localhost:8090, chọn "Đổi địa chỉ cũ sang mới". Đổi được từng địa chỉ,
hoặc cả file CSV (trong Excel chọn Lưu thành, CSV UTF-8): chọn file, chọn cột nếu trang không tự nhận ra, rồi tải kết quả
về. File chỉ được gửi tới tiện ích `address` của bạn. Mỗi giây đổi vài nghìn dòng, giữ trang mở tới khi xong. Trợ lý AI
đổi được từng địa chỉ qua [`mcp`](#trợ-lý-ai-mcp).

**Gọi từ phần mềm:**

```
http://localhost:8086/convert?q=12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM
```

| `status` | Nghĩa |
|---|---|
| `exact` | Chỉ có một đơn vị mới, xem `address` |
| `ambiguous` | Có nhiều khả năng, xem `candidates`. 441 xã, phường cũ bị chia cho nhiều đơn vị mới; có khi địa chỉ thiếu hoặc sai quận, huyện |
| `geocoded` | Như trên, nhưng tuyến đường chỉ có ở một đơn vị trên bản đồ. Cần `search` và `gis` đang chạy, nên kiểm lại |
| `already_new` | Đã là địa chỉ mới |
| `not_found` | Không nhận ra |

Kết quả không bao giờ tự chọn giữa các khả năng: `note` cho biết lý do và điều cần kiểm lại.

Với bảng tính, gửi cả file CSV UTF-8. Kết quả giữ nguyên các cột cũ, thêm `trang_thai`, `dia_chi_moi`,
`xa_moi`, `ma_xa`, `tinh_moi`, `ma_tinh`, `kha_nang`, `ghi_chu`, và mở được ngay bằng Excel:

```
curl --data-binary @khach-hang.csv "http://localhost:8086/batch" -o ket-qua.csv
```

Cột địa chỉ tên là "Địa chỉ" hoặc "address" thì tự nhận, tên khác thì thêm `?column=T%C3%AAn%20c%E1%BB%99t`. Địa chỉ nằm ở
nhiều cột thì lặp lại `column` theo thứ tự từ số nhà đến tỉnh. Không rõ cột nào thì API báo
lỗi 400 kèm danh sách `columns`. Thêm `geocode=1` để dùng bản đồ, chậm hơn nhiều. Không có
Docker thì dùng Python: `python3 addons/address/batch.py khach-hang.csv ket-qua.csv --column "Tên cột"`. Excel bỏ số 0 ở đầu
mã xã khi mở CSV, cần mã thì nhập bằng Data, From Text và chọn kiểu Text.

Nguồn là bảng chuyển đổi của Cục Thống kê, đã đối chiếu với toàn văn 34 nghị quyết ngày 16/6/2025 của Ủy ban Thường vụ
Quốc hội. Thay đổi sau đó, như xã lên phường, nằm trong `addons/address/changes.tsv`: thêm một dòng rồi chạy lại
`docker compose -f addons/address/compose.yml restart`. Quận, huyện đã sáp nhập trước 1/7/2025 có thể không nhận ra.
Kết quả để tham khảo, không thay giấy xác nhận của cơ quan nhà nước.

## Trang demo (`demo`)

Cần bản đồ đang chạy. Trang tự nhận tiện ích nào đang bật và chỉ hiện công cụ tương ứng. Chưa bật
`search` thì trang dùng tìm kiếm có sẵn của bản đồ. Đo, vẽ, nhập và xuất
GeoJSON không cần tiện ích nào.

Bật `routing` và đã nạp [dân số](#dân-số-tuỳ-chọn) vào `gis` thì mục "Vùng đi tới được" cho biết ước tính số người sống trong
vùng đó, làm tròn hai chữ số.

Mục "Đổi địa chỉ cũ sang mới" cần `address`. Nút "Xem trên bản đồ" tìm bằng `search` hoặc tìm kiếm có sẵn của bản đồ, và nói
rõ đó là vị trí số nhà, chỉ là tuyến đường, hay chỉ là vị trí chung của xã, phường. Không có kết quả nào khớp xã và tỉnh thì
không chỉ vị trí.

Hình vẽ không được lưu trên máy chủ, nhớ xuất ra file trước khi đóng trang.

## Toạ độ VN-2000

**Kết quả chỉ để tham khảo, không thay thế hồ sơ đo đạc, trích lục hay bản đồ địa chính của cơ quan có thẩm
quyền.** Đừng dùng để cắm mốc, tách thửa hay giải quyết tranh chấp.

Trong trang demo, bấm lên bản đồ để xem VN-2000 cạnh toạ độ WGS 84, hoặc mở mục "Toạ độ VN-2000" để nhập X (Bắc),
Y (Đông) và kinh tuyến trục. Dùng trong trang của bạn thì chép `addons/demo/www/vn2000.mjs`. Trong `gis`:

```
http://localhost:8083/functions/from_vn2000/items.json?x=957952.94&y=903962.41&meridian=108.25
```

`meridian` tính bằng độ (108°15′ là 108.25), thêm `zone=6` cho bản đồ múi 6°. Trong SQL dùng được các mã EPSG 3405,
3406, 5896 đến 5899 và 9205 đến 9218. Tạo điểm bằng `ST_MakePoint(y, x)`, Y đứng trước.

- **Kinh tuyến trục:** dùng số ghi trên giấy tờ. Thông tư 23/2025/TT-BNNMT giữ nguyên kinh tuyến của bản đồ địa chính
  lập trước khi sáp nhập, nên một tỉnh có thể có tới ba kinh tuyến. Khi đó trang demo hiện đủ các kết quả. Chọn sai
  thì vị trí lệch hàng chục km. Bản đồ hành chính cấp tỉnh theo bảng khác, ở Thông tư 24/2025/TT-BNNMT.
- **Độ chính xác:** 7 tham số của Quyết định 05/2007/QĐ-BTNMT đúng tới khoảng 1 m. Phép tính khớp với dịch vụ của Esri
  dưới 1 mm. `ST_Transform` theo mã EPSG có thể lệch thêm 0,8 m ở Đồng bằng sông Cửu Long và TP. Hồ Chí Minh,
  `from_vn2000` thì không.
- **Hoàng Sa, Trường Sa:** tính được như trên đất liền, nhưng mức 1 m chỉ được EPSG công bố cho đất liền. Hai quần đảo
  ở xa kinh tuyến trục của Đà Nẵng và Khánh Hòa, nên khoảng cách đo trên toạ độ phẳng dài hơn thực tế 2 m mỗi km ở
  Trường Sa Lớn, 3 m mỗi km ở Phú Lâm, và nhiều hơn nữa về phía đông. Múi 6°, kinh tuyến 111° lệch chưa tới 0,3 m mỗi km.

## Một API chung (`api`)

Để phần mềm khác chỉ phải tích hợp một lần, thay vì học riêng Nominatim, Valhalla, pg_featureserv và `address`. Bật `api` cùng những
tiện ích cần dùng, rồi mở http://localhost:8092: trang tài liệu cho thử từng yêu cầu, không cần Internet.

| Đường dẫn | Việc | Cần bật |
|---|---|---|
| `GET /v1/places` | Tìm địa điểm theo tên | `search` |
| `GET /v1/address` | Địa chỉ của một toạ độ | `search` |
| `GET /v1/locate` | Xã, tỉnh của một toạ độ, kể cả trên biển | `gis` |
| `GET /v1/nearby` | Điểm OSM xung quanh, có phân trang | `gis` |
| `GET /v1/route` | Đường đi, chỉ dẫn từng bước | `routing` |
| `GET /v1/isochrone` | Vùng đi tới được trong thời gian cho trước | `routing` |
| `POST /v1/matrix` | Bảng khoảng cách, tối đa 50 x 50 điểm | `routing` |
| `GET`, `POST /v1/convert-address` | Đổi một địa chỉ cũ, hoặc danh sách tối đa 100 địa chỉ | `address` |
| `GET /v1/vn2000/to-wgs84`, `/v1/vn2000/from-wgs84` | Đổi toạ độ VN-2000, [chỉ để tham khảo](#toạ-độ-vn-2000) | |
| `GET /v1/provinces`, `/v1/provinces/{code}/communes` | Danh sách tỉnh, xã và mã | |
| `GET /v1/status` | Tiện ích nào đang chạy | |

```
http://localhost:8092/v1/places?q=Đảo Phú Lâm
http://localhost:8092/v1/locate?lon=111.92&lat=8.645
http://localhost:8092/v1/route?from_lon=108.2022&from_lat=16.0544&to_lon=108.2478&to_lat=16.061&mode=motorbike
```

- `lon` là kinh độ, `lat` là vĩ độ, WGS 84. Chỉ `geometry` (GeoJSON) và `bbox` là mảng, kinh độ đứng trước. Đơn vị nằm trong tên trường:
  `distance_m`, `duration_s`, `area_km2`.
- Tên, địa chỉ, chỉ dẫn bằng tiếng Việt. Tên trường, mã lỗi và phần giải thích lỗi bằng tiếng Anh.
- Địa chỉ cũ có nhiều khả năng thì `status` là `ambiguous`, `result` là `null` và `candidates` có đủ mọi khả năng, không tự chọn. Kết quả chỉ
  dựa vào văn bản; thêm `geocode=true` để dò tuyến đường trên bản đồ, cần `search` và `gis`.
- Lỗi theo RFC 9457, phần mềm dựa vào `code`. Tiện ích chưa chạy thì lỗi 503 `addon_unavailable`, `addon` cho biết là cái nào. Các phần khác
  vẫn dùng được.
- Không có tài khoản, khoá hay hạn mức: mở ra ngoài thì đặt sau [`gateway`](#đưa-lên-máy-chủ-gateway). Nhật ký không ghi toạ độ, địa chỉ.
- Không có trong API này: tile bản đồ, độ cao, ranh giới, lớp dữ liệu riêng, sắp thứ tự giao hàng, khớp vệt GPS và file CSV. Dùng thẳng tiện
  ích tương ứng.

**Mã mẫu:** [`examples/api.mjs`](../examples/api.mjs) và [`examples/api.py`](../examples/api.py), không cần thư viện. Hoặc sinh thư viện từ
[`openapi.json`](api/openapi.json) (OpenAPI 3.1):

```
npx -p typescript@5.9.3 -p openapi-typescript@7.13.0 openapi-typescript http://localhost:8092/openapi.json -o vn-basemap.d.ts
pipx run openapi-python-client==0.30.0 generate --url http://localhost:8092/openapi.json
```

**Cam kết ổn định.** Trong v1:

- Có thể thêm: đường dẫn, tham số không bắt buộc, trường trong kết quả, mã lỗi, và nới giới hạn. Phần mềm của bạn nên bỏ qua trường lạ, và
  coi mã lỗi lạ theo mã HTTP.
- Không đổi: tên, kiểu, đơn vị, ý nghĩa và giá trị mặc định của những gì đã có; không bỏ trường, không siết giới hạn, không thêm tham số
  bắt buộc. Cần đổi thì thêm `/v2/` bên cạnh.
- Không nằm trong cam kết: nội dung dữ liệu (đổi theo OpenStreetMap và nghị quyết mới), câu chữ của `detail`, `note` và chỉ dẫn, thứ tự các
  trường, và phần mềm phía sau.

Tiện ích ở cổng khác thì đặt `SEARCH_URL`, `GIS_URL`, `ROUTING_URL`, `ADDRESS_URL` trong `addons/api/.env`, ví dụ
`GIS_URL=http://host.docker.internal:9083`. Khi hiển thị phải ghi nguồn © OpenStreetMap contributors.

## Trợ lý AI (`mcp`)

Máy chủ [MCP](https://modelcontextprotocol.io) để trợ lý AI dùng các tiện ích đang chạy trên máy bạn. Chỉ đọc, chỉ gọi
bốn tiện ích dưới đây, không gọi dịch vụ bản đồ nào trên Internet.

| Công cụ | Việc | Cần bật |
|---|---|---|
| `search_place`, `reverse_geocode` | Tìm địa danh, từ toạ độ ra địa chỉ | `search` |
| `locate`, `nearby` | Xã, tỉnh của toạ độ; điểm OSM quanh đó | `gis` |
| `population` | Ước tính số người sống trong bán kính cho trước | `gis`, đã nạp [dân số](#dân-số-tuỳ-chọn) |
| `route`, `isochrone` | Chỉ đường, vùng đi tới được trong số phút cho trước | `routing` |
| `convert_address` | Đổi địa chỉ trước 1/7/2025 sang đơn vị hiện nay | `address` |

Địa chỉ có nhiều khả năng thì `convert_address` trả về tất cả và dặn trợ lý hỏi lại bạn, không tự chọn.
Tiện ích chưa bật thì công cụ trả lời cần chạy lệnh nào. Hình vẽ trong câu trả lời đã rút gọn, chỉ để hình dung; cần
hình đầy đủ thì gọi thẳng API ở trên. Câu hỏi và kết quả vẫn được gửi tới nhà cung cấp của trợ lý bạn dùng.

**Claude Code**

```
claude mcp add --transport http vn-basemap --scope user http://localhost:8088/mcp
```

**VS Code** (Copilot): `~/.copilot/mcp-config.json`

```json
{"mcpServers": {"vn-basemap": {"type": "http", "url": "http://localhost:8088/mcp", "tools": ["*"]}}}
```

**Cursor**: `~/.cursor/mcp.json`, hoặc `.cursor/mcp.json` trong dự án

```json
{"mcpServers": {"vn-basemap": {"url": "http://localhost:8088/mcp"}}}
```

**Claude Desktop**: Settings > Developer > Edit Config, sửa đường dẫn, rồi thoát hẳn và mở lại. Mục Connectors không dùng
được vì kết nối từ máy chủ của Anthropic, không tới được `localhost`. Chạy `docker compose -f addons/mcp/compose.yml build`
trước. Không tìm thấy `docker` thì ghi đường dẫn đầy đủ, xem bằng `which docker`.

```json
{"mcpServers": {"vn-basemap": {"command": "docker", "args": [
  "compose", "-f", "/duong/dan/vn-basemap/addons/mcp/compose.yml", "run", "--rm", "-T", "mcp", "--stdio"]}}}
```

Tiện ích chạy ở cổng khác: đặt `SEARCH_URL`, `ROUTING_URL`, `GIS_URL`, `ADDRESS_URL` trong `addons/mcp/.env`, ví dụ
`GIS_URL=http://host.docker.internal:9083`. Không có đăng nhập, đừng mở cổng này cho máy khác.

## Đưa lên máy chủ (`gateway`)

Một địa chỉ chung cho bản đồ và các tiện ích: HTTPS với chứng chỉ tự xin và tự gia hạn, token, giới hạn tần suất, lưu tile đã vẽ.
Dùng nginx vì image chính thức có đủ các phần đó cho cả amd64 và arm64. **Mặc định chỉ bản đồ được mở.**

1. Trỏ bản ghi A của tên miền về máy chủ. Trong tường lửa của nhà cung cấp chỉ mở cổng 22, 80 và 443.
2. Chạy bản đồ và các tiện ích cần dùng như ở trên. Không cần chạy `demo`, `gateway` có sẵn trang này.
3. Tạo `addons/gateway/.env`, thay `<token>` bằng kết quả của
   `docker run --rm alpine:3.22 sh -c "head -c 24 /dev/urandom | base64 | tr '+/' '-_'"`. Nhiều token thì cách nhau bằng dấu cách:

   ```
   DOMAIN=map.example.vn
   EMAIL=ban@example.vn
   OPEN=search demo
   PROTECTED=routing features tiles
   TOKENS=<token>
   ```

4. Chạy `docker compose -f addons/gateway/compose.yml up -d`, chờ chừng một phút rồi mở `https://map.example.vn`. Không được thì xem
   `docker compose -f addons/gateway/compose.yml logs`. Sửa `.env` xong thì chạy lại `up -d`.
5. [Đóng các cổng còn lại](#đóng-các-cổng-còn-lại).

| Dịch vụ | Địa chỉ, sau `https://map.example.vn` |
|---|---|
| Bản đồ | `/styles/vn/style.json`, như ở cổng 8080 |
| `search` | `/search/search?q=...`, `/search/reverse?lat=...&lon=...` |
| `routing` | `/routing/route?json=...` |
| `features`, `tiles` (hai phần của `gis`) | `/features/collections/vn.communes/items.json`, `/tiles/provinces` |
| `terrain` | `/terrain/elevation`, `/terrain/contours` |
| `imagery` | `/imagery/satellite`, `/imagery/landcover` |
| `wms` | `/wms/service?SERVICE=WMS&REQUEST=GetCapabilities` |
| `address` | `/address/convert?q=...` |
| `api` | `/api/`, `/api/v1/places?q=...` |
| `demo` | `/demo/` |

- `OPEN`: ai cũng dùng được. `PROTECTED`: cần một trong các `TOKENS`. Không có trong cả hai thì đóng. PostGIS và `mcp` không bao giờ được
  đưa ra ngoài. Lớp bạn tự nạp vào `gis` cũng nằm trong `features` và `tiles`.
- **Dùng token**: header `Authorization: Bearer <token>`, hoặc đăng nhập (QGIS: Basic) với tên bất kỳ và mật khẩu là token. Không nhận token
  trong địa chỉ, vì địa chỉ nằm lại trong nhật ký. Leaflet không gửi được header, MapLibre thì được, nhưng ai mở trang của bạn cũng đọc được
  token đó:

  ```js
  transformRequest: url => url.startsWith('https://map.example.vn/tiles/') ? { url, headers: { Authorization: `Bearer ${token}` } } : { url }
  ```

- **Trang demo** trong `OPEN` chỉ hiện công cụ của các dịch vụ `OPEN`. Trong `PROTECTED` thì hỏi mật khẩu một lần, rồi dùng được cả hai loại.
- **Giới hạn** cho mỗi IP, mỗi dịch vụ: mỗi giây 5 yêu cầu, riêng `tiles` và `wms` là 30, `terrain`, `imagery` và tile bản đồ không giới hạn; mỗi phút 10 file
  CSV. Có cho dồn thêm một ít, quá nữa thì báo lỗi 429. File CSV tối đa 100 MB, đổi bằng `ADDRESS_MAX_MB`. Khách dùng IPv6, và mọi khách nếu
  chạy bằng Docker Desktop, bị tính chung là một IP: chưa cần IPv6 thì đừng tạo bản ghi AAAA.
- **Cập nhật bản đồ xong thì xoá tile đã lưu**, không thì có thể thấy tile cũ tới một ngày. Dung lượng tối đa là `CACHE_GB`, mặc định 5:

  ```
  docker compose -f addons/gateway/compose.yml exec gateway find /var/cache/gateway -type f -delete
  ```

- **Chứng chỉ riêng**, ví dụ trong mạng nội bộ: đặt `cert.pem` (cả chuỗi) và `key.pem` vào `addons/gateway/certs/`, vẫn cần `DOMAIN`.
- **Chạy thử trên máy mình**: không đặt `DOMAIN`, mở http://localhost. Cổng 80 hay 443 đã có chương trình khác dùng thì đổi `HTTP_PORT`,
  `HTTPS_PORT`. Xin chứng chỉ tự động thì phải giữ cổng 80.
- Tiện ích chạy ở cổng khác thì đặt lại số cổng, ví dụ `SEARCH_PORT=9081`. Cổng của bản đồ là `MAP_PORT`.
- Nhật ký của `gateway` ghi IP và đường dẫn, không ghi token hay nội dung tìm kiếm. Các tiện ích có nhật ký riêng.

### Đóng các cổng còn lại

**Bật `gateway` không đóng cổng nào.** Bản đồ và từng tiện ích vẫn mở cổng riêng cho mọi máy, không cần token. `ufw` không chặn được vì Docker
đi vòng qua nó, tường lửa của nhà cung cấp thì chặn được. Chắc chắn nhất là chỉ mở các cổng đó trên địa chỉ nội bộ của Docker, thường là
`172.17.0.1`. Xem bằng:

```
docker network inspect bridge --format "{{(index .IPAM.Config 0).Gateway}}"
```

| File | Nội dung |
|---|---|
| `.env` cạnh `compose.yml` | `PORT=172.17.0.1:8080` |
| `addons/search/.env` | `SEARCH_PORT=172.17.0.1:8081` |
| `addons/routing/.env` | `ROUTING_PORT=172.17.0.1:8082` |
| `addons/gis/.env` | `GIS_FEATURES_PORT=172.17.0.1:8083`, dòng sau `GIS_TILES_PORT=172.17.0.1:8084` |
| `addons/terrain/.env` | `TERRAIN_PORT=172.17.0.1:8085` |
| `addons/imagery/.env` | `IMAGERY_PORT=172.17.0.1:8089` |
| `addons/address/.env` | `ADDRESS_PORT=172.17.0.1:8086` |
| `addons/wms/.env` | `WMS_PORT=172.17.0.1:8087` |
| `addons/demo/.env` | `DEMO_PORT=172.17.0.1:8090`, nếu có chạy |
| `addons/api/.env` | `API_PORT=172.17.0.1:8092` |

Rồi chạy lại `up -d` của từng phần. `gateway` và các tiện ích vẫn gọi được nhau. Trong `addons/gateway/.env` chỉ ghi số cổng.

- Trên Linux đừng dùng `127.0.0.1`: container không tới được, `gateway` sẽ báo lỗi 502. Với Docker Desktop thì ngược lại, phải dùng `127.0.0.1`.
- Đang bật `ufw` thì cho container gọi vào địa chỉ này: `sudo ufw allow proto tcp to 172.17.0.1`.
- Kiểm tra từ **một máy khác**: `curl -m 5 http://<IP máy chủ>:8080` phải báo lỗi, rồi thử lần lượt các cổng 8081 đến 8092.

## Cập nhật dữ liệu

Xoá `region/region.osm.pbf`, `git pull`, chạy lại `prepare`. `gis` tự nạp lại khi `up -d`. `search` và `routing`
cần `down -v` rồi `up -d`.

## Kiểm tra

```
python3 addons/tests/check_services.py search      # hoặc routing, gis, population, buildings, terrain, wms, address, imagery
docker compose -f addons/data/compose.yml run --rm prepare python3 -B -m unittest discover -s addons/tests   # các script, trên dữ liệu mẫu
python3 addons/tests/check_mcp.py search,gis,routing,address    # các tiện ích đang chạy
node addons/tests/check_demo.mjs http://localhost:8090 images routing,terrain,address     # các tiện ích đang bật
python3 addons/tests/check_qgis_project.py         # dự án QGIS, không cần QGIS
python3 -m unittest addons/tests/test_address.py   # không cần Docker
python3 -m unittest addons/tests/test_api.py       # API chung trước các dịch vụ giả
python3 addons/tests/check_api.py gis,routing,address           # trước các tiện ích đang chạy
node addons/tests/check_api_page.mjs http://localhost:8092 images gis,routing,address      # trang tài liệu, cần Chrome
node addons/tests/check_gateway.mjs                # gateway trước các dịch vụ giả
node addons/tests/check_gateway.mjs real map,search    # trước các dịch vụ đang chạy
```
