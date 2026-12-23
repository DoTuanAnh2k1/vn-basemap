import { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'

/**
 * Fills its parent, which needs a height.
 * `dark` needs a map newer than release 2026.1222.1811. `marker`: { lon, lat, text }.
 */
export default function VnBasemap ({ server = 'http://localhost:8080', dark = false, marker }) {
  const container = useRef(null)
  const map = useRef(null)

  // Strict mode runs every effect twice during development: each one must undo all it did.
  useEffect(() => {
    map.current = new maplibregl.Map({
      container: container.current,
      center: [108, 16],
      zoom: 5,
      minZoom: 4,
      maxBounds: [[100, 4], [118.8, 24.5]], // outside this box the map is empty
      attributionControl: { compact: true } // the credits are in the style, and fold when the visitor drags the map
    })
    return () => map.current.remove()
  }, [])

  // Changes the style of the same map, so the visitor stays where they were. This drops layers added by the
  // page: add those in map.on('style.load', ...), below the first layer of type `symbol`.
  useEffect(() => {
    map.current.setStyle(`${server}/styles/${dark ? 'vn-dark' : 'vn'}/style.json`)
  }, [server, dark])

  const { lon, lat, text } = marker ?? {}
  useEffect(() => {
    if (lon === undefined) return
    const pin = new maplibregl.Marker().setLngLat([lon, lat])
      .setPopup(new maplibregl.Popup({ focusAfterOpen: false }).setText(text)).addTo(map.current).togglePopup()
    return () => pin.remove()
  }, [lon, lat, text])

  return <div ref={container} style={{ height: '100%' }} />
}
