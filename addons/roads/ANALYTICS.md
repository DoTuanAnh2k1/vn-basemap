# So sánh tuyến và kiểm tra sai số thời gian

Sau khi [chuẩn bị dữ liệu](../README.md#bắt-đầu), bật routing và chờ dựng xong đồ thị.
Tạo `cases.csv` với các cặp điểm đi và đến WGS84. Ví dụ sau dùng thời gian giả định để thử:

```csv
id,from_lon,from_lat,to_lon,to_lat,mode,actual_s
dn-1,108.2022,16.0544,108.2478,16.0610,auto,720
dn-2,108.2478,16.0610,108.2022,16.0544,motor_scooter,
```

Mỗi `id` là duy nhất. Chọn `auto`, `motor_scooter`, `bicycle` hoặc `pedestrian`.
Để trống hoặc bỏ cột `actual_s` nếu chưa đo được thời gian đi thực tế (giây).

```sh
docker compose -f addons/routing/compose.yml up -d --wait
python3 addons/roads/analytics.py cases.csv addons/roads/out/v1.geojson --version v1
```

Sau khi thay dữ liệu và dựng lại đồ thị, chạy cùng bộ ca thử. Đặt tên phiên bản theo dữ liệu và cấu hình
thực tế. Công cụ gọi Valhalla ở 127.0.0.1 (mặc định `--port 8082`), không tự nhận diện phiên bản đồ thị.

```sh
python3 addons/roads/analytics.py cases.csv addons/roads/out/v2.geojson --version v2 --baseline addons/roads/out/v1.geojson --fail-on-regression
```

- `summary` trong GeoJSON và trên terminal cho biết tỷ lệ tìm được đường (0–1), số lỗi và
  sai số tuyệt đối trung bình `eta_mae_s` trên các tuyến có kết quả và thời gian thực đo.
  `eta_error_s` dương nghĩa là dự báo lâu hơn thực tế.
- Mở cả hai tệp trên bản đồ. Lọc theo `id` để đối chiếu. Tuyến thất bại được đánh dấu ở điểm đi.
  Xem `diagnostics` và `hint` để điều tra. Kiểm tra nếu điểm khớp lệch trên 50 m, độ dài tuyến
  hơn hai lần đường chim bay xấp xỉ (với điểm cách nhau ít nhất 100 m), hoặc sai số ETA
  trên cả 25% và 60 giây. Sông, cầu hay đường một chiều có thể tạo đường vòng hợp lệ.
- `regression=true` khi mất tuyến cũ, dài hơn trên 20% và trên 100 m, chậm hơn trên 20% và
  trên 60 giây hoặc sai số tuyệt đối tăng trên 60 giây. Đây là ngưỡng rà soát, cần xem lại
  kết nối, biển báo và thay đổi dữ liệu trước khi kết luận nguyên nhân.
- Với `--fail-on-regression`, ghi xong báo cáo rồi trả mã 1 nếu có hồi quy. Lỗi đầu vào hoặc
  dịch vụ trả mã 2. Lưu CSV và báo cáo có tọa độ cá nhân ở nơi riêng tư.

Kiểm thử ngoại tuyến bằng `python3 -m unittest addons/tests/test_analytics.py`.
