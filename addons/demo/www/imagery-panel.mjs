// Satellite imagery and land cover of the demo page: layers, legend, credit, class at the clicked point, shares in a drawn area.
import { classAt, CLASSES, sharesIn } from './landcover.mjs'

const $ = id => document.getElementById(id)
const say = text => { $('landcover-status').textContent = text }
const percent = share => share < 0.001 ? '< 0,1%' : `${(share * 100).toLocaleString('vi-VN', { maximumFractionDigits: 1 })}%`

/** Both layers go below everything else that this page draws, land cover above the satellite. Labels stay on top. */
export function addImagery (map, url, name) {
  map.addSource(name, { type: 'raster', url: `${url}/${name}`, tileSize: 256 })
  map.addLayer({
    id: name,
    type: 'raster',
    source: name,
    // Smooth pixels would show colours that are no class.
    paint: name === 'landcover' ? { 'raster-resampling': 'nearest', 'raster-fade-duration': 0 } : {}
  }, name === 'satellite' && map.getLayer('landcover') ? 'landcover' : 'reach')
}

/** Returns a function to call with each area drawn. */
export function startImagery ({ map, url, getJson }) {
  const shares = new Map() // class: element
  $('landcover-classes').replaceChildren(...CLASSES.map(found => {
    const item = document.createElement('li')
    const colour = document.createElement('i')
    colour.style.background = found.colour
    const share = document.createElement('b')
    shares.set(found, share)
    item.append(colour, found.name, share)
    return item
  }))
  $('layers').addEventListener('change', ({ target }) => {
    if (target.dataset.layer === 'landcover') $('landcover').hidden = !target.checked
  })

  let source
  let last = 0
  /** Shows the text that `work` gives, unless something newer was asked. */
  async function show (work) {
    if ($('landcover').hidden) return
    const id = ++last
    for (const share of shares.values()) share.textContent = ''
    say('Đang xem lớp phủ...')
    let text
    try {
      source ??= await getJson(`${url}/landcover`)
      text = await work(() => id === last)
    } catch (error) {
      text = `Không đọc được lớp phủ: ${error.message}`
    }
    if (id === last) say(text)
  }

  map.on('click', event => show(async () => {
    const found = await classAt(source, event.lngLat.toArray())
    return found ? `Điểm vừa bấm: ${found.name}` : 'Điểm vừa bấm không có dữ liệu lớp phủ.'
  }))
  return geometry => show(async newest => {
    const { zoom, known, shares: found } = await sharesIn(source, geometry)
    if (!found.size) return 'Vùng vừa vẽ không có dữ liệu lớp phủ.'
    if (newest()) for (const [one, share] of found) shares.get(one).textContent = percent(share)
    // Zoom 14 shows every pixel of the data.
    return ['Tỉ lệ trong vùng vừa vẽ', known < 0.995 && `chỉ ${percent(known)} vùng có dữ liệu`, zoom < 14 && 'tính gần đúng'].filter(Boolean).join(', ')
  })
}
