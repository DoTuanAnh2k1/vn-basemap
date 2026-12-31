# Khớp vệt GPS vào đường

Sau khi [chuẩn bị dữ liệu](../README.md#bắt-đầu), chạy từ thư mục gốc của repo.
Chờ Valhalla dựng xong mạng đường ở lần đầu. Công cụ dùng Python 3.9 trở lên, không cần cài thư viện.

```sh
docker compose -f addons/routing/compose.yml up -d --wait
python3 addons/roads/match.py trip.csv result.geojson --mode motor_scooter
```

Dùng một hành trình liên tục, theo thứ tự di chuyển, tọa độ WGS84.
CSV cần hai cột `lon,lat` (kinh độ, vĩ độ). Cũng có thể dùng GPX có một `trkseg`
hoặc GeoJSON chứa một LineString hay một Feature dạng LineString. Công cụ bỏ qua thời gian và độ cao.

Chọn `--mode auto` (mặc định), `motor_scooter`, `bicycle` hoặc `pedestrian`.
Nếu đổi cổng của routing, thêm `--port 8082` với số cổng mới.
Tọa độ chỉ được gửi đến `127.0.0.1` qua `/trace_route` của Valhalla.

Mở kết quả trong QGIS, phân loại theo trường `kind` để so sánh vệt gốc (`gps`)
với từng chặng ước tính (`matched`, số thứ tự `leg`, độ dài `distance_m` tính bằng mét).
Khi GPS mất tín hiệu lâu, nên tách thành các tệp riêng để tránh suy đoán sai tuyến.
Tệp kết quả chứa cả tọa độ gốc, nên lưu ngoài repo.

Với một hành trình liên tục, thêm `--way-ids` để gọi
[trace_attributes của Valhalla](https://valhalla.github.io/valhalla/api/map-matching/api-reference/)
và ghi ID đường OSM theo từng đoạn trong `way_ids`. Dùng tệp này làm đầu vào cho
[trình mô phỏng](ALERTS.md). Công cụ từ chối khi chỉ số các cạnh không liên tục.
