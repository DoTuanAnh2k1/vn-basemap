# Kiểm tra mạng đường và dữ liệu giao thông

## Thử ngay bằng Python 3.9+

Từ thư mục gốc, chạy lệnh sau rồi mở [bản thử](http://127.0.0.1:8093/?demo).

```sh
python3 -m http.server 8093 --bind 127.0.0.1 --directory addons/roads/www
```

Chọn **Phát** để xem bốn cảnh báo giả lập. Các điểm và quy tắc mẫu không phản ánh giao thông
thực tế. Khi cổng 8080 có bản đồ của dự án, trang tự tải nền và cho phép đặt biển trên bản đồ.
Nếu chưa bật bản đồ, trang vẽ sơ đồ tương đối và cho phép nhập tọa độ biển bằng tay. Không tải GPS lên máy chủ.
Chọn **Nhập GeoJSON** và chọn cùng lúc các tệp muốn xem. Mỗi lần nhập sẽ thay bộ dữ liệu cũ.
Chọn một đối tượng, sửa, lưu vào phiên rồi **Xuất GeoJSON** trước khi đóng trang.
Thay đổi chỉ nằm trong tệp xuất. Cần chạy lại công cụ mô phỏng để tính lại sự kiện.

## Kiểm tra dữ liệu OSM

Chạy từ thư mục gốc sau khi [chuẩn bị dữ liệu](../README.md#bắt-đầu). Công cụ đọc
`addons/data/out/vietnam.osm.pbf` đã làm sạch, không sửa OSM. Ví dụ kiểm tra một phần Đà Nẵng:

```sh
docker compose -f addons/data/compose.yml run --rm prepare python3 -m addons.roads.audit --bbox 108.19 16.04 108.25 16.09
```

Nhập lần lượt kinh độ tây, vĩ độ nam, kinh độ đông và vĩ độ bắc (WGS84).
Nên chạy từng khu vực nhỏ vì đồ thị nằm trong RAM. Osmium lấy toàn bộ đường có ít nhất
một nút trong khung nên một số đường kéo dài ra ngoài khung. Đường đi xuyên khung
mà không có nút bên trong có thể bị bỏ qua.

Lệnh in thống kê và ghi đè ba lớp trong `addons/roads/out/`. Thêm
`--out addons/roads/out/danang` để lưu riêng. Mở các tệp GeoJSON trong QGIS.

| Lớp | Nội dung |
|---|---|
| `issues.geojson` | Điểm cần rà soát, lọc theo `code` |
| `traffic-points.geojson` | Biển báo, camera và tín hiệu |
| `traffic-lines.geojson` | Thuộc tính giao thông của đường |

## Cách đọc kết quả

- `possible_crossing` đánh dấu hai đoạn đường cắt nhau ở phần trong của cả hai đoạn
  nhưng không có nút chung tại giao điểm. Chỉ xét các đường mặt đất cùng tầng 0.
- `isolated_component` đánh dấu một đường đại diện của mỗi cụm nhỏ hơn cụm lớn nhất
  và nằm trọn trong khung. Trường `ways` đếm số đường. Bãi xe, đảo và đường nội bộ
  có thể tách biệt hợp lệ. Phép kiểm tra bỏ qua hướng lưu thông.

- `possible_gap` là nút đầu mút cách nút đường khác tối đa 3 m. Kiểm tra `other_node`
  và `distance_m`. Bỏ qua cầu, hầm, đường khác tầng mặt đất, nút có rào chắn hoặc
  `noexit=yes`. Đường cụt hợp lệ và đường song song vẫn có thể bị đánh dấu.
- `duplicate_road` là hai đường dùng cùng chuỗi nút, kể cả ngược chiều.
  `repeated_node` là nút lặp liên tiếp.
- `check_oneway`, `check_lane_count`, `conflicting_lane_counts` yêu cầu xem lại
  chiều đường, số làn hoặc tổng số làn theo hướng vượt số làn khai báo.
- `missing_*` và `invalid_*` chỉ thành phần thiếu hoặc sai trong quan hệ hạn chế rẽ.
  `disconnected_restriction` báo các thành phần liên tiếp không chung nút.
  Bỏ qua kiểm tra kết nối nếu thiếu đường sau khi cắt vùng. Chưa xét hướng và giờ hiệu lực.

Đối chiếu `osm_type`, `osm_id` với dữ liệu nguồn và kiểm tra vùng rộng hơn trước khi sửa.
Đối tượng thiếu tọa độ chỉ có trong bảng thuộc tính. Không tự động nối đường.
Ghi nguồn © OpenStreetMap contributors khi sử dụng dữ liệu, xem [NOTICE](../../NOTICE.md).

Xem thêm [kiểm kê biển báo](SIGNS.md) và [khớp vệt GPS bằng Valhalla](MATCH.md).

## Quy trình rà soát và cập nhật

1. Chạy audit với cùng khung cho hai phiên bản dữ liệu, mỗi lần chỉ định `--out` khác nhau.
   Ghi lại `addons/data/out/version.txt` và khung đã dùng. Mở các lớp trên trang rà soát hoặc QGIS.
2. Với biển báo, kiểm tra `way_id`, hướng xe, nguồn khảo sát và khung giờ. Công cụ đề xuất đường
   gần nhất trong 15 m. Nếu hai ứng viên chênh dưới 3 m, xem `candidates` và tự chọn đường.
   `heading` chỉ được gợi ý từ hướng forward/backward của OSM. Kiểm tra lại tại đường song song,
   giao lộ, cầu và hầm. Lớp điểm còn có quan hệ hạn chế rẽ đơn giản qua một nút, không có ngoại lệ.
3. Ghi lý do vào ô ghi chú, đánh dấu đã xác nhận hoặc loại trừ rồi xuất dữ liệu.
   Dùng lệnh sau để so sánh. Có thể bỏ `--previous` trong lần đầu.

```sh
python3 addons/roads/review.py addons/roads/out/issues.geojson --previous addons/roads/out/old/issues.geojson
```

4. Trong `addons/roads/out/`, mở `review.csv` để xem trạng thái theo loại đối tượng, ID, mã lỗi và
   ID liên quan. `absent` chỉ cho biết lần sau không còn phát hiện. Mở `review.gpx` trong JOSM
   để xem vị trí. Khi đã bật Remote Control của JOSM, có thể bấm liên kết JOSM trên giao diện.
   Thao tác này có thể khiến JOSM tải dữ liệu gốc từ OSM. Không tải lên dữ liệu đã biến đổi của dự án.
5. `review.ql` là truy vấn Overpass theo các ID chưa bị loại. Nếu có Overpass cục bộ, thêm
   `--overpass-port 12345` với cổng thực tế để gọi `/api/interpreter` và lưu `review.osm`.
   Chỉ đối chiếu dữ liệu theo ID thật. Không dùng kết quả Overpass thay cho PBF đã làm sạch.
6. Kiểm tra tuyến bị ảnh hưởng bằng [so sánh phiên bản và ETA](ANALYTICS.md). Đối chiếu
   [vệt GPS](MATCH.md), điểm đi và đến, quy tắc rẽ và dữ liệu nguồn trước khi kết luận.
   Sau khi cập nhật dữ liệu, dựng lại đồ thị rồi chạy lại cùng bộ ca thử.
   [Mô phỏng cảnh báo](ALERTS.md) chỉ để kiểm tra ngoại tuyến, không dùng khi lái xe.

Ví dụ tạo lại bốn sự kiện mẫu mà không cần Valhalla:

```sh
mkdir -p addons/roads/out
sample=addons/roads/www/sample.geojson
python3 addons/roads/alerts.py "$sample" "$sample" addons/roads/out/events.geojson --start 2026-12-31T08:00:00 --ahead 200
```

## Lưu phiên bản và thử trên dữ liệu thật

- [Chạy giao diện và PostGIS bằng Docker Compose](API.md). Mở bảng thống kê để lưu
  phiên bản, xem lịch sử và mở lại dữ liệu. Bản chạy bằng Python tĩnh chỉ xuất tệp.
- [Tạo đồ thị Valhalla riêng](OVERLAY.md) để so sánh ảnh hưởng của quy tắc tĩnh đã xác nhận.
  Có thể cố định quy tắc theo giờ tại thời điểm thử bằng tùy chọn `--at`.
- Tạo hành trình bằng [khớp GPS](MATCH.md) với `--way-ids`, sau đó tạo [cảnh báo](ALERTS.md).
  Nhập đồng thời hành trình và các sự kiện, chọn **Bật GPS** và cấp quyền vị trí khi dùng
  localhost. Trình duyệt đối chiếu vị trí với các sự kiện đã tính trước trên tuyến.
  Chỉ thử nghiệm với sự kiện đã xác minh. Không dùng để điều khiển phương tiện.
  Dữ liệu mẫu bị chặn ở chế độ GPS. Sau khi đổi quy tắc, tạo lại sự kiện.
- Đo thời gian, bộ nhớ đỉnh và số way mỗi giây trên toàn bộ PBF bằng lệnh dưới.
  Phép đo chỉ quét thẻ và đếm quan hệ. Kiểm tra hình học và kết nối chạy theo khu vực.

```sh
docker compose -f addons/data/compose.yml run --rm -T prepare python3 -m addons.roads.benchmark
```
