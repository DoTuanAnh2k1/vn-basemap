# Thử quy tắc tĩnh trên đồ thị Valhalla riêng

Sau khi [chuẩn bị dữ liệu](../README.md#bắt-đầu), xuất một FeatureCollection GeoJSON từ
trang rà soát. Lưu thành `addons/roads/out/reviewed.geojson`. Dùng cùng phiên bản dữ liệu
khi kiểm tra và dựng đồ thị. Chỉ dùng để so sánh tuyến, không tải tệp lên OSM.

Chỉ các đối tượng có `review=confirmed` được chọn. Chuẩn bị riêng từ 1 đến 1000 quy tắc.

- **Đường**. Dùng LineString của `traffic-lines.geojson` với `osm_type=way` và
  `osm_id`. Giữ nguyên tất cả tọa độ theo thứ tự gốc. Đặt `maxspeed` dạng số nguyên
  từ 1 đến 199 km/h hoặc `access=no` để thử đóng đường. Áp dụng cho toàn bộ way.
  Không tự suy ra phạm vi hiệu lực từ một điểm biển báo.
- **Lượt rẽ**. Dùng Point đúng tọa độ nút chung duy nhất ở đầu mút hai đường.
  Đặt `way_id` là đường đi vào và `to_way_id` là đường đi ra. Dùng `restriction`
  dạng `no_left_turn`, `no_right_turn`, `no_straight_on`, `only_left_turn`,
  `only_right_turn` hoặc `only_straight_on`. Để sửa quan hệ hiện hữu, giữ nguyên
  `osm_type=relation`, `osm_id` và các thành viên. Từ chối khi đường đi vào
  có nhiều quan hệ hạn chế hoặc đã có một quan hệ khác. Kiểm tra thủ công hướng lưu thông.
- Mặc định từ chối điều kiện theo giờ, ngoại lệ phương tiện, hướng riêng, đổi hình học hay xóa
  quy tắc. Bỏ khỏi tệp các đối tượng đã xác nhận ngoài phạm vi trên. Khi lỗi, dừng quy trình
  và sửa tệp. Bản PBF kết quả cũ nếu có vẫn còn nguyên.

Từ gốc repo, tạo `addons/roads/out/overlay.osm.pbf`. Dành chỗ cho bản PBF mới và đồ thị thứ hai.
Chỉ chạy lệnh tiếp theo sau khi tạo thành công. Dùng Docker Compose 2.24.4 trở lên.

```sh
docker compose -f addons/data/compose.yml run --rm prepare python3 -m addons.roads.overlay addons/roads/out/reviewed.geojson
docker compose -p vn-basemap-overlay -f addons/routing/compose.yml -f addons/roads/compose.overlay.yml up -d --wait
```

Cổng thử nghiệm là `127.0.0.1:8094` (đổi qua `OVERLAY_PORT`). So sánh cùng yêu cầu
`/route` với Valhalla gốc ở cổng 8082 bằng [bộ kiểm thử tuyến](ANALYTICS.md).
Kiểm tra thực tế tuyến và thời gian vì mỗi chế độ định tuyến có thể diễn giải thẻ khác nhau.

Trước mỗi lần dựng lại hoặc khi kết thúc thử nghiệm, xóa **riêng đồ thị thử nghiệm**
bằng lệnh dưới đây. Không bỏ `-p vn-basemap-overlay`. Bản đồ và PBF nguồn vẫn giữ nguyên.

```sh
docker compose -p vn-basemap-overlay -f addons/routing/compose.yml -f addons/roads/compose.overlay.yml down -v
```

## So sánh hai thời điểm

Thêm `--at 2026-12-31T08:00:00` vào lệnh tạo PBF để cố định giá trị theo giờ Việt Nam.
Ví dụ với `maxspeed=50` và `maxspeed:conditional=30 @ (Mo-Fr 07:00-09:00)`, đồ thị
lúc 08 giờ thứ Năm nhận 30, lúc 09 giờ nhận 50. Cần dựng lại đồ thị riêng cho mỗi lần.
Chỉ hỗ trợ một khung giờ cho từng khóa access, maxspeed, restriction như [mô phỏng](ALERTS.md).
Nếu quy tắc không hoạt động và không có giá trị mặc định, bỏ bản ghi đó khỏi tệp rồi chạy lại.
Không thay đổi điều kiện tự động khi xe di chuyển hoặc khi đồng hồ qua khung giờ.
