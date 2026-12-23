# Ví dụ nhúng bản đồ

Chép về, đổi địa chỉ máy chủ, sửa thành của bạn. Mọi ví dụ đều cần bản đồ đang chạy (`docker compose up -d`).

| Ví dụ | Cho thấy | Cách chạy |
|---|---|---|
| [`leaflet.html`](leaflet.html) | Leaflet: tile ảnh, điểm đánh dấu, popup | Mở file bằng trình duyệt |
| [`openlayers.html`](openlayers.html) | OpenLayers: như trên | Mở file |
| [`maplibre.html`](maplibre.html) | MapLibre GL JS: như trên, thêm tìm địa điểm, bấm để tra xã và vẽ ranh giới | Mở file |
| [`directions.html`](directions.html) | Tìm đường xe máy giữa hai điểm kéo được | Bật [`routing`](../addons/README.md), mở file |
| [`geojson-layer.html`](geojson-layer.html) | Lớp GeoJSON riêng nằm dưới nhãn, bấm để xem thuộc tính | Bật [`gis`](../addons/README.md), mở file |
| [`react/`](react/VnBasemap.jsx) | Component React dùng MapLibre: dọn dẹp đúng, chạy được trong strict mode, đổi nền sáng, tối | `cd react`, `npm install`, `npm run dev` |
| [`api.mjs`](api.mjs), [`api.py`](api.py) | Gọi [API chung](../addons/README.md#một-api-chung-api) từ JavaScript và Python: tìm địa điểm, tra xã, đổi địa chỉ cũ, tìm đường | Bật `api` và các tiện ích nó cần, `node examples/api.mjs`, `python3 examples/api.py` |
| [`flutter/`](flutter/lib/main.dart) | Ứng dụng Flutter dùng `flutter_map`: điểm đánh dấu, ghi nguồn | Xem [bên dưới](#flutter) |

Nền tối (`vn-dark`) và tìm địa điểm (`files/vn-places.js`) cần bản đồ mới hơn 2026.1222.1811. Với bản cũ, `maplibre.html`
tắt ô tìm kiếm, còn nút "Nền tối" của React không đổi gì. Các phần khác chạy bình thường.

## Hoàng Sa và Trường Sa

Hoàng Sa thuộc thành phố Đà Nẵng, Trường Sa thuộc tỉnh Khánh Hòa, Việt Nam. Bản đồ đã thể hiện đúng, đừng làm mất khi nhúng:

- **Không thêm tile của nhà cung cấp khác** (OpenStreetMap, Google, Esri, Carto...), kể cả làm lớp nền thứ hai để chuyển qua lại
  hay lớp phủ trong suốt. Các lớp đó hiện tên nước ngoài ở hai quần đảo. Muốn có nền thứ hai thì dùng `vn-dark`.
- **Đặt lớp của bạn dưới nhãn.** Với MapLibre, truyền id của lớp `symbol` đầu tiên vào `addLayer` như trong các ví dụ.
- Leaflet, OpenLayers và `flutter_map` dùng tile ảnh, chữ nằm sẵn trong ảnh nên lớp nào cũng đè lên nhãn. Hãy để màu tô thật
  trong, và đừng đặt hình lớn lên hai quần đảo. Cần lớp nằm dưới nhãn thì dùng MapLibre.

## Đổi địa chỉ máy chủ

Sửa hằng `SERVER` ở đầu đoạn script (`ROUTING`, `DATA` với hai tiện ích). React nhận qua `<VnBasemap server="...">`, Flutter qua
`--dart-define=SERVER=...`. `localhost` luôn là chính máy đang mở trang: mở từ máy khác thì phải dùng IP hoặc tên miền của máy
chạy bản đồ.

## Flutter

Cần Flutter 3.41 trở lên. Trong thư mục `flutter/`, tạo phần Android và iOS một lần rồi chạy:

```
flutter create --empty --project-name vn_basemap_example --platforms=android,ios .
flutter run --dart-define=SERVER=http://10.0.2.2:8080
```

| Chạy trên | `SERVER` |
|---|---|
| Máy ảo Android | `http://10.0.2.2:8080`, vì `localhost` là chính máy ảo |
| Simulator iOS | `http://localhost:8080` |
| Điện thoại thật, cùng Wi-Fi | `http://<IP của máy tính>:8080`, ví dụ `http://192.168.1.10:8080` |
| Điện thoại Android cắm cáp | `http://localhost:8080` sau khi chạy `adb reverse tcp:8080 tcp:8080` |

Trước khi phát hành:

- **Android**: thêm `<uses-permission android:name="android.permission.INTERNET"/>` vào `android/app/src/main/AndroidManifest.xml`.
  Flutter chỉ thêm sẵn cho bản debug và profile, nên bản release sẽ không có bản đồ.
- **iOS**: máy chủ nằm trong mạng nội bộ thì iOS hỏi xin quyền ở lần đầu. Thêm `NSLocalNetworkUsageDescription` vào
  `ios/Runner/Info.plist` để nói lý do.
- **HTTP không mã hoá**: `flutter_map` tải tile bằng socket của Dart, không bị luật chặn HTTP của Android (`usesCleartextTraffic`) và iOS
  (App Transport Security), nên không cần cấu hình gì. Thư viện dùng mạng của hệ điều hành như `maplibre_gl` hay WebView thì cần.
  Dù vậy, phát hành cho người dùng thì nên dùng HTTPS.

Ví dụ dùng `flutter_map` vì viết hoàn toàn bằng Dart và có sẵn khung ghi nguồn mở 5 giây rồi mới thu lại. `maplibre_gl` vẽ được
style vector, đặt được lớp dưới nhãn, nhưng trên điện thoại chỉ có nút "i" thu sẵn: phải tự hiện dòng ghi nguồn lúc đầu.

## Đưa lên mạng

- **Tên miền và HTTPS**: trang `https://` không tải được bản đồ `http://`. Đặt một reverse proxy có chứng chỉ trước cổng 8080, và chuyển
  tiếp `Host` cùng `X-Forwarded-Proto`, nếu không địa chỉ tile trong `style.json` vẫn là `http://`. Ví dụ với nginx:

  ```nginx
  server {
    listen 443 ssl;
    server_name map.example.vn;
    ssl_certificate     /etc/ssl/map.example.vn.crt;
    ssl_certificate_key /etc/ssl/map.example.vn.key;
    location / {
      proxy_pass http://127.0.0.1:8080;
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-Proto $scheme;
    }
  }
  ```

  Tiện ích [`gateway`](../addons/README.md#đưa-lên-máy-chủ-gateway) làm sẵn việc này, tự xin chứng chỉ, dùng được cho cả các tiện ích khác.

- **CORS**: máy chủ bản đồ cho phép mọi trang web, không cần cấu hình. Đừng để proxy thêm `Access-Control-Allow-Origin` lần nữa, trình duyệt
  sẽ từ chối khi có hai dòng. Muốn chỉ trang của bạn dùng được thì chặn theo `Referer` ở proxy.
- **Tiện ích** không có đăng nhập. Chỉ mở những cổng thật sự cần, cũng qua proxy hoặc `gateway`.
- **Ghi nguồn**: mọi bản đồ phải hiện `© OpenMapTiles, OpenStreetMap, chronical` kèm link, chỉ được thu vào nút "i" sau 5 giây hoặc khi
  người xem di chuyển bản đồ. Ảnh chụp, bản in cũng phải ghi. Chi tiết ở [NOTICE.md](../NOTICE.md).
- **Vùng xem**: giữ giới hạn 100-118,8°Đ, 4-24,5°B như trong ví dụ, ngoài khung này bản đồ trống.

## Chạy không cần Internet

Các trang HTML tải thư viện từ CDN jsDelivr, khoá đúng phiên bản và mã băm `integrity`. Mạng nội bộ thì tải về, đặt cạnh trang rồi sửa
`href`, `src`. Giữ nguyên `integrity` để biết file tải về đúng, và mở trang qua máy chủ web thay vì mở thẳng file.

```
curl -O https://cdn.jsdelivr.net/npm/maplibre-gl@5.22.0/dist/maplibre-gl.js
curl -O https://cdn.jsdelivr.net/npm/maplibre-gl@5.22.0/dist/maplibre-gl.css
```

- MapLibre 5.22.0 đã có sẵn trên máy chủ bản đồ: `http://localhost:8080/maplibre-gl.js` và `http://localhost:8080/maplibre-gl.css`.
- Leaflet cần thêm các ảnh trong `leaflet@1.9.4/dist/images/`, đặt trong thư mục `images/` cạnh `leaflet.css`.
- Đổi phiên bản thì phải tính lại mã băm: `openssl dgst -sha384 -binary maplibre-gl.js | openssl base64 -A`.

## Kiểm tra

```
node tests/check_examples.mjs images                             # các trang HTML, cần Chrome, không cần Docker
node tests/check_examples.mjs images http://localhost:5173       # thêm React đang chạy bằng npm run dev
```
