import 'package:flutter/gestures.dart';
// Flutter 3.47 moved this to the package material_ui. flutter_map 8.4.0 still uses the old one, as do older
// versions of Flutter.
// ignore: deprecated_member_use
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:url_launcher/url_launcher.dart';

/// Address of the map as the phone sees it, see examples/README.md. Set it with --dart-define=SERVER=...
const server = String.fromEnvironment('SERVER', defaultValue: 'http://localhost:8080');

const credits = {
  'OpenMapTiles': 'https://openmaptiles.org/',
  'OpenStreetMap': 'https://www.openstreetmap.org/copyright',
  'chronical': 'https://github.com/DoTuanAnh2k1/vn-basemap',
};

void main() => runApp(const MaterialApp(title: 'vn-basemap', home: MapPage()));

class MapPage extends StatefulWidget {
  const MapPage({super.key});

  @override
  State<MapPage> createState() => _MapPageState();
}

class _MapPageState extends State<MapPage> {
  final links = {
    for (final MapEntry(key: name, value: url) in credits.entries)
      name: TapGestureRecognizer()..onTap = () => launchUrl(Uri.parse(url)),
  };

  @override
  void dispose() {
    for (final link in links.values) {
      link.dispose();
    }
    super.dispose();
  }

  void showPlace() => showModalBottomSheet<void>(
    context: context,
    builder: (context) => const ListTile(title: Text('Đà Nẵng'), subtitle: Text('Nội dung của bạn')),
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    body: FlutterMap(
      options: MapOptions(
        initialCenter: const LatLng(16, 108),
        initialZoom: 6,
        minZoom: 5,
        maxZoom: 20,
        // Outside this box the map is empty.
        cameraConstraint: CameraConstraint.containCenter(
          bounds: LatLngBounds(const LatLng(4, 100), const LatLng(24.5, 118.8)),
        ),
      ),
      children: [
        // {r} asks for sharp tiles. Dark colours: vn-dark instead of vn.
        TileLayer(
          urlTemplate: '$server/styles/vn/{z}/{x}/{y}{r}.png',
          retinaMode: RetinaMode.isHighDensity(context),
          maxNativeZoom: 20,
        ),
        MarkerLayer(
          markers: [
            Marker(
              point: const LatLng(16.0678, 108.2208),
              width: 48,
              height: 48,
              alignment: Alignment.topCenter,
              child: IconButton(
                onPressed: showPlace,
                tooltip: 'Đà Nẵng',
                icon: const Icon(Icons.location_on, color: Colors.deepOrange, size: 32),
              ),
            ),
          ],
        ),
        // The credits may fold into the "i" after five seconds, not before.
        SafeArea(
          child: ExpandableAttributionLayer(
            initialExpansionDuration: const Duration(seconds: 5),
            expandedBuilder: (context) => Text.rich(
              TextSpan(
                text: '© ',
                children: [
                  for (final (i, name) in credits.keys.indexed) ...[
                    if (i > 0) const TextSpan(text: ', '),
                    TextSpan(
                      text: name,
                      recognizer: links[name],
                      style: const TextStyle(decoration: TextDecoration.underline),
                    ),
                  ],
                ],
              ),
            ),
          ),
        ),
      ],
    ),
  );
}
