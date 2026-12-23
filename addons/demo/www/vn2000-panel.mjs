// VN-2000 box of the demo page. The calculations are in vn2000.mjs.
import {
  centralMeridians, formatMeridian, formatZone, fromVn2000, isInVietnam, MAP_ZONES, parseMetres, PROVINCES, vn2000Lines
} from './vn2000.mjs'

const $ = id => document.getElementById(id)

/** The chosen [meridian, zone width], null when none is. */
const chosenZone = () => $('vn2000-zone').value ? $('vn2000-zone').value.split(',').map(Number) : null

/** One entry per province and meridian, naming the former provinces that use it. */
function provinceOptions () {
  return Object.entries(PROVINCES).flatMap(([province, parts]) => centralMeridians(province).map(meridian => {
    const names = Object.keys(parts).filter(name => parts[name] === meridian)
    const text = Object.keys(parts).length > 1 ? `${province} (cũ: ${names.join(', ')})` : province
    return new Option(`${text}: ${formatMeridian(meridian)}`, `${meridian},3`)
  }))
}

function group (label, options) {
  const element = Object.assign(document.createElement('optgroup'), { label })
  element.append(...options)
  return element
}

/** Lines to add under the WGS 84 coordinates of a point. */
export const vn2000Text = (at, address) => vn2000Lines(at, address, chosenZone()).map(line => `\n${line}`).join('')

/** `goTo` receives the [lon, lat] of a typed coordinate, `onZone` is called when another meridian is chosen. */
export function startVn2000 (goTo, onZone) {
  $('vn2000-zone').append(
    group('Bản đồ địa chính, theo tỉnh', provinceOptions()),
    group('Bản đồ địa hình', MAP_ZONES.map(zone => new Option(zone[1] === 6 ? formatZone(zone) : `${formatZone(zone)} múi 3°`, zone)))
  )
  $('vn2000-zone').onchange = onZone
  // Enter and Escape belong to the drawing tools elsewhere on the page.
  $('vn2000').onkeydown = event => event.stopPropagation()
  $('vn2000-form').onsubmit = event => {
    event.preventDefault()
    const say = text => { $('vn2000-status').textContent = text }
    const zone = chosenZone()
    const [x, y] = [$('vn2000-x'), $('vn2000-y')].map(input => parseMetres(input.value))
    if (!zone) return say('Chọn kinh tuyến trục ghi trên giấy tờ.')
    if (x === null || y === null) return say('X và Y là số mét, ví dụ 1775651,16.')
    const at = fromVn2000({ x, y }, ...zone)
    if (!isInVietnam(at)) return say('Vị trí nằm ngoài Việt Nam. Kiểm tra X, Y có bị đổi chỗ không.')
    say('')
    goTo(at)
  }
}
