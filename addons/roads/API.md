# Lưu lớp giao thông bằng PostGIS

Dừng trang tĩnh ở cổng 8093 nếu đang chạy. Từ thư mục gốc:

```sh
docker compose -f addons/roads/compose.yml up -d --build --wait
```

Mở [trang rà soát](http://127.0.0.1:8093/). Bản đồ nền dùng cổng 8080 như bản tĩnh.
Máy chủ chỉ công bố cổng trên máy này, không có tài khoản. Không chuyển tiếp cổng ra Internet.
Đặt `ROADS_PORT` để đổi cổng. Đặt `ROADS_PASSWORD` trước lần khởi tạo nếu muốn đổi mật khẩu nội bộ.
Dữ liệu nằm trong volume PostGIS riêng, có thể chứa GPS cá nhân. Lệnh `down` giữ lại dữ liệu,
`down -v` xóa cả lịch sử. Mỗi lần lưu tạo một bản đầy đủ.

| Yêu cầu | Kết quả |
|---|---|
| GET /api/datasets | `datasets` gồm thông tin từng lớp mới nhất |
| GET /api/datasets/demo | GeoJSON mới nhất của lớp demo |
| PUT /api/datasets/demo | Lưu bản mới và trả thông tin phiên bản |
| GET /api/datasets/demo/history | `versions` từ mới đến cũ |
| GET /api/datasets/demo/versions/1 | GeoJSON của phiên bản 1 |

Tên lớp dùng 1–64 chữ Latin không dấu, số, gạch dưới hoặc gạch ngang. Gửi JSON tối đa 32 MiB.
Ví dụ tạo lớp rỗng:

```sh
curl -X PUT http://127.0.0.1:8093/api/datasets/demo -H 'Content-Type: application/json' \
  -d '{"version":0,"note":"Đợt 1","data":{"type":"FeatureCollection","features":[]}}'
```

Lần sau gửi `version` mới nhất và toàn bộ lớp gồm Point, LineString WGS84 hoặc hình học null.
Mã 409 nghĩa là có bản mới hơn, cần tải lại và đối chiếu. Để phục hồi, đọc nội dung bản cũ rồi
lưu lại với số phiên bản hiện tại. `name` và `version` cấp ngoài của GeoJSON dành cho kho dữ liệu.
Xem `stats` trong thông tin phiên bản để đếm theo mã lỗi, loại, trạng thái duyệt và số hồi quy.
Dữ liệu không tự động ghi lên OSM hoặc cập nhật đồ thị định tuyến.
