# Mô phỏng cảnh báo theo hành trình

Chạy offline bằng Python 3.9+. Chỉ dùng để kiểm tra dữ liệu, không dùng khi lái xe.
Ví dụ giả lập dưới đây không mô tả biển báo hay quy định có thật. Lưu thành `demo.geojson`.

```json
{"type":"FeatureCollection","features":[
  {"type":"Feature","properties":{"way_ids":[1,1,2]},
   "geometry":{"type":"LineString","coordinates":[[108,16],[108.001,16],[108.002,16],[108.002,16.001]]}},
  {"type":"Feature","id":"demo","geometry":{"type":"Point","coordinates":[108.002,16]},
   "properties":{"way_id":1,"heading":90,"review":"confirmed","category":"speed_camera",
                 "maxspeed":30,"access:conditional":"no @ (Mo-Fr 08:00-09:00)",
                 "restriction":"no_left_turn","to_way_id":2}}
]}
```

```sh
python3 addons/roads/alerts.py demo.geojson demo.geojson alerts.geojson --start 2026-12-31T08:00:00 --speed 40 --ahead 150 --vehicle motorcar
```

Có thể thay tệp đầu bằng một LineString hoặc đầu ra [khớp GPS](MATCH.md) có một chặng.
Tệp thứ hai là FeatureCollection chứa các Point. Mỗi đoạn giữa hai đỉnh liên tiếp có thể
gán một mã đường OSM trong `way_ids`. Dùng `way_id` trên điểm và `heading` theo hướng xe chạy
(độ từ Bắc, quay thuận kim đồng hồ). Bỏ qua điểm lệch quá 15 m, sai đường, sai hướng quá 45°,
`review=dismissed` hoặc `applies_to` khác loại xe. Loại xe gồm motorcar, motorcycle, bicycle, hgv.

Mỗi điểm đầu ra là vị trí xe tại đỉnh đầu tiên trong phạm vi `--ahead` mét trước biển.
`index` đếm từ 0, `distance_m` tính dọc tuyến và `message` là nội dung mô phỏng. Ví dụ sinh
4 sự kiện ở đỉnh 1, cách biển khoảng 107 m. Thiếu hướng, thiếu mã đường, nhiều vị trí khả dĩ
hoặc chưa xác nhận bằng `review=confirmed` hay `reviewed=true` thì cần kiểm tra lại (`review=true`).

- Dùng vận tốc không đổi (km/h), giờ Việt Nam không kèm múi giờ. So sánh với `maxspeed` dạng số.
- `access=no` mô phỏng đóng đường, xét thêm vehicle, motor_vehicle và loại xe cụ thể.
- `restriction` dạng no_* hoặc only_* cần `to_way_id` và điểm tại nút đổi đường. Chỉ so mã đường kế tiếp.
- Ba khóa chính nhận hậu tố `:conditional` với một khung giờ như ví dụ. Xét lúc dự kiến tới biển,
  hỗ trợ qua nửa đêm, không tính phút kết thúc. Cú pháp thời gian khác cần rà soát.

Nên dùng tuyến ngắn có đỉnh đủ dày. Bỏ qua biển nếu không có mẫu trong phạm vi báo trước.
Nếu đi qua một biển nhiều lần, chỉ xét một vị trí khớp. Chưa xét làn, ngoại lệ, lịch ngày lễ
hoặc toàn bộ cú pháp OSM. Không sửa đồ thị định tuyến.
