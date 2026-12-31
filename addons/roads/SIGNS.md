# Kiểm kê biển báo và thông tin giao thông

Mở hai lớp GeoJSON trong QGIS và lọc theo trường `category`.

- `traffic-points.geojson` chứa biển báo (`traffic_sign`), camera tốc độ (`speed_camera`), điểm dừng (`stop`), nhường đường (`give_way`) và đèn tín hiệu (`traffic_signals`).
- `traffic-lines.geojson` chứa đoạn đường có biển báo (`traffic_sign`) hoặc thông tin giao thông (`road_rules`), gồm tốc độ, làn đường, chiều lưu thông, giới hạn kích thước, tải trọng và quyền đi lại.

Trong QGIS, dùng `"category" = 'speed_camera'` để lọc camera tốc độ. Dùng `osm_type` và `osm_id` để tra đối tượng gốc. Các trường như `maxspeed:forward`, `oneway`, `turn:lanes` và `hgv:conditional` giữ nguyên giá trị OSM, kể cả đơn vị và điều kiện. Chiều `forward` theo thứ tự các nút của đường trong OSM.

Dữ liệu chỉ phản ánh những gì đã được gắn thẻ. Công cụ chưa xác minh biển thực địa, ghép điểm biển báo vào đường hay tính hiệu lực của quy tắc. Trường trống có nghĩa là thiếu thông tin, không thể suy ra được phép lưu thông hay tốc độ cho phép.
