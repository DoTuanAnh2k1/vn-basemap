// Offline place search and "which commune is this point in" for vn-basemap.
//
//   import { VnPlaces } from 'http://localhost:8080/files/vn-places.js'
//   const places = new VnPlaces('http://localhost:8080/files/')
//   await places.search('nguyen hue da nang')   // [{ name, type, lon, lat, commune, province }, ...]
//   await places.search('12 nguyen hue')        // house numbers too, where OpenStreetMap has them
//   await places.locate(108.22, 16.07)          // { commune, province, geometry } or null
//   await places.nearby('fuel', [108.22, 16.07])  // the closest first, see kinds() for the others
//
// Everything is a static JSON file made by build/place_index.py, fetched on demand and kept in memory.

const MAX_COMPLETIONS = 6

export function fold (s) {
  return s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd')
    .replace(/[^a-z0-9]+/g, ' ').trim()
}

// "Phường Bến Thành" is also found as an exact match for "ben thanh".
const PREFIX = /^(tinh|thanh pho|phuong|xa|dac khu|duong|pho|quan dao|dao) /

// OSM has the full name of some places and the abbreviation of others, so both are searched for.
const ABBREVIATIONS = Object.entries({
  thpt: 'trung học phổ thông',
  thcs: 'trung học cơ sở',
  th: 'tiểu học',
  mn: 'mầm non',
  đh: 'đại học',
  cđ: 'cao đẳng',
  ttgdtx: 'trung tâm giáo dục thường xuyên',
  bv: 'bệnh viện',
  bvđk: 'bệnh viện đa khoa',
  ttyt: 'trung tâm y tế',
  ubnd: 'ủy ban nhân dân',
  hđnd: 'hội đồng nhân dân',
  kcn: 'khu công nghiệp',
  kđt: 'khu đô thị',
  tttm: 'trung tâm thương mại',
  ql: 'quốc lộ',
  tl: 'tỉnh lộ',
  tp: 'thành phố',
  tphcm: 'thành phố hồ chí minh',
  hcm: 'hồ chí minh'
}).map(([short, full]) => ({ short, full, shortKey: fold(short), fullKey: fold(full).split(' ') }))
  .sort((a, b) => b.fullKey.length - a.fullKey.length)

// Lower case with diacritics, only spaces between words.
const plain = s => s.toLowerCase().normalize('NFC').replace(/[^\p{L}\p{N}]+/gu, ' ').trim()

/** Words with their abbreviations written out. */
const writeOut = words => words.map((w, i) => {
  const key = fold(w)
  // Two letters at the end may be the start of a longer word: "th" of "thanh".
  if (key.length < 3 && i === words.length - 1) return w
  return ABBREVIATIONS.find(a => a.shortKey === key)?.full || w
})

/** The text as typed, with its abbreviations written out, and with its long forms abbreviated. */
function spellings (text) {
  const words = plain(text).split(' ')
  const keys = words.map(fold)
  const long = writeOut(words)
  const short = []
  for (let i = 0; i < words.length;) {
    const a = ABBREVIATIONS.find(({ fullKey }) => fullKey.every((w, n) => keys[i + n] === w))
    short.push(a ? a.short : words[i])
    i += a ? a.fullKey.length : 1
  }
  return [...new Set([words, long, short].map(w => w.join(' ')))]
}

const HOUSE = /^\s*(?:số\s+nhà\s+|số\s+|so\s+nha\s+|so\s+)?(\d+[a-z]?(?:\s?[/-]\s?\d+[a-z]?)*)[\s,]+(.*\S)/iu
const houseKey = number => number.toLowerCase().replace(/\s+/g, '')
// The next two are the same in build/place_index.py.
const streetKey = street => street.replace(/^(duong|pho) (?=.)/, '')
const houseFile = (key, files) => [...key].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 65521, 0) % files

/** Metres between two points, good enough within Vietnam. */
function metres (a, b) {
  const rad = Math.PI / 180
  return Math.hypot((a[0] - b[0]) * 111320 * Math.cos((a[1] + b[1]) / 2 * rad), (a[1] - b[1]) * 110574)
}

/**
 * [lon, lat] of a text like "21.0285, 105.8542" or 21°01'42"N 105°51'15"E, null for any other text or a place off
 * the map. The order does not matter: no latitude of the map can be a longitude of it.
 */
export function parseCoordinates (text) {
  const number = String.raw`([+-]?\d{1,3}(?:[.,]\d+)?)\s*(?:°\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*['′’]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:"|″|”|'')\s*)?)?)?\s*([NSEWBĐ])?`
  const m = text.trim().replace(/^\(|\)$/g, '').match(new RegExp(`^${number}(?:\\s*[,;]\\s*|\\s+|(?<=[NSEWBĐ]))${number}$`, 'iu'))
  if (!m) return null
  const value = i => [m[i], m[i + 1], m[i + 2]].reduce((sum, x, n) => sum + (x ? Number(x.replace(',', '.')) / 60 ** n : 0), 0)
  const [a, b] = [value(1), value(5)]
  const onMap = (lon, lat) => lon >= 100 && lon <= 118.8 && lat >= 4 && lat <= 24.5
  return onMap(b, a) ? [b, a] : onMap(a, b) ? [a, b] : null
}

function inRing (x, y, ring) {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

export class VnPlaces {
  constructor (baseUrl, fetchJson) {
    this.base = String(baseUrl).replace(/\/?$/, '/')
    this.fetchJson = fetchJson || (async url => {
      const r = await fetch(url)
      if (!r.ok) throw new Error(`${r.status} ${url}`)
      return r.json()
    })
    this.files = new Map()
  }

  load (path) {
    if (!this.files.has(path)) {
      const file = this.fetchJson(this.base + path)
      this.files.set(path, file)
      file.catch(() => this.files.delete(path)) // try again next time
    }
    return this.files.get(path)
  }

  /** Diacritics are optional. `near: [lon, lat]` prefers places close to that point. */
  async search (text, { limit = 8, near = null } = {}) {
    if (!fold(text)) return []
    const index = await this.load('search/index.json')
    const [houses, street] = await this.houses(index, text, near)
    const found = new Map()
    const size = plain(text).split(' ').length
    for (const places of await Promise.all(spellings(text).map(s => this.match(index, s, near, size)))) {
      for (const [key, place] of places) if (!(found.get(key)?.score >= place.score)) found.set(key, place)
    }
    const others = [...found.values()].sort((a, b) => b.score - a.score || a.name.length - b.name.length)
      .map(({ score, ...place }) => place)
    // A number that OpenStreetMap lacks: the street, then the closest numbers it has.
    if (street && !houses.exact && !others.length) others.push(...(await this.search(street, { limit: 3, near })))
    return (houses.exact ? [...houses.found, ...others] : [...others, ...houses.found]).slice(0, limit)
  }

  /** Houses of "12 nguyen hue, da nang", and the text without the number. */
  async houses (index, text, near) {
    const none = { exact: false, found: [] }
    const [, number, rest] = text.match(HOUSE) || []
    if (!number || !index.houses) return [none, null] // a map from before house numbers
    // "quận 1" and the like are not in the areas any more.
    const words = fold(writeOut(plain(rest).split(' ')).join(' ')).replace(/ (quan|q) ?\d+\b/g, '').split(' ')
    const wanted = houseKey(number)
    // Where the street ends and the area starts is not known. The longest street that exists wins.
    const ends = words.map((_, i) => i + 1).slice(0, 8).reverse()
    const files = await Promise.all(ends.map(async n => {
      const key = streetKey(words.slice(0, n).join(' '))
      return (await this.load(`house/${houseFile(key, index.houses)}.json`))[key] || []
    }))
    for (const [i, streets] of files.entries()) {
      const area = words.slice(ends[i])
      const found = []
      for (const [street, unit, houses] of streets) {
        const [commune, province] = index.admin[unit]
        const areaWords = fold(`${commune} ${province}`).split(' ')
        if (!area.every((w, n) => areaWords.some(x => x === w || (n === area.length - 1 && x.startsWith(w))))) continue
        for (const [n, lon, lat] of houses) {
          const off = houseKey(n) === wanted ? 0 : 1 + Math.abs(parseInt(n.match(/\d+/)) - parseInt(wanted))
          const far = near ? metres(near, [lon, lat]) : 0
          found.push({ off, far, place: { name: `${n} ${street}`, type: 'Số nhà', lon, lat, commune, province } })
        }
      }
      if (!found.length) continue
      const exact = found.filter(h => !h.off).sort((a, b) => a.far - b.far)
      const close = exact.length ? exact : found.filter(h => h.off <= 20).sort((a, b) => a.off - b.off || a.far - b.far).slice(0, 3)
      return [{ exact: exact.length > 0, found: close.map(h => h.place) }, rest]
    }
    return [none, rest]
  }

  /** What nearby() knows: [{ id, label }, ...] */
  async kinds () {
    return (await this.load('nearby/index.json')).kinds.map(({ id, label }) => ({ id, label }))
  }

  /** The places of a kind closest to `at`, [lon, lat], within `radius` metres. `distance` is in metres, in a straight line. */
  async nearby (id, at, { limit = 20, radius = 30000 } = {}) {
    const [index, { admin }] = await Promise.all([this.load('nearby/index.json'), this.load('search/index.json')])
    const kind = index.kinds.find(k => k.id === id)
    if (!kind) throw new Error(`Unknown kind: ${id}`)
    const { step } = index
    const cells = kind.cells.map(name => {
      const [x, y] = name.split('_').map(Number)
      const clamp = (v, low) => Math.min(Math.max(v, low), low + step)
      return { name, far: metres(at, [clamp(at[0], x * step), clamp(at[1], y * step)]) }
    }).filter(c => c.far <= radius).sort((a, b) => a.far - b.far)
    let found = []
    for (let i = 0; i < cells.length;) {
      // Four cells at a time, until no other one can have anything closer.
      if (found.length >= limit && cells[i].far > found[limit - 1].distance) break
      const next = cells.slice(i, i + 4)
      i += next.length
      for (const entries of await Promise.all(next.map(c => this.load(`nearby/${id}/${c.name}.json`)))) {
        for (const [name, type, lon, lat, unit] of entries) {
          const distance = metres(at, [lon, lat])
          if (distance > radius) continue
          const [commune, province] = admin[unit]
          found.push({ name: name || index.types[type], type: index.types[type], lon, lat, commune, province, distance })
        }
      }
      found = found.sort((a, b) => a.distance - b.distance).slice(0, limit)
    }
    return found
  }

  /** Places with every word of the text in their name or area, and their score. `size`: words the user typed. */
  async match (index, text, near, size) {
    const query = fold(text)
    const found = new Map()
    const typed = query.split(' ')
    const accented = text.split(' ')
    const last = typed[typed.length - 1]

    // The last word may still be unfinished: complete it with the most prominent words.
    const completions = Object.keys(index.words).filter(w => w.startsWith(last) && w !== last)
      .sort((a, b) => index.words[b][1] - index.words[a][1] || a.length - b.length).slice(0, MAX_COMPLETIONS)
    const known = w => Object.hasOwn(index.words, w)
    const choices = typed.map((w, i) => (known(w) ? [w] : []).concat(i === typed.length - 1 ? completions : []))
    if (choices.some(c => !c.length)) return found

    // Very common words only list their best places: a street called "nguyen hue" comes from "hue".
    const lists = await Promise.all([...new Set(choices.flat())].map(async w =>
      (await this.load(`search/${index.words[w][0]}.json`))[w]))

    for (const e of lists.flat()) {
      const key = `${e[0]}|${e[2]}|${e[3]}`
      if (found.has(key)) continue
      const [name, type, lon, lat, unit, rank, others = ''] = e
      const [commune, province] = index.admin[unit] || ['', '']
      const folded = fold(name)
      const nameWords = `${folded} ${fold(others)}`.split(' ')
      const areaWords = fold(`${commune} ${province}`).split(' ')
      let score = 0
      const plainName = plain(name)
      const plainWords = plainName.split(' ')
      let matches = true
      typed.forEach((w, i) => {
        const hit = x => x === w || (i === typed.length - 1 && x.startsWith(w))
        if (nameWords.some(hit)) score += (nameWords.includes(w) ? 20 : 12) + (plainWords.includes(accented[i]) ? 3 : 0)
        else if (!areaWords.some(hit)) matches = false
      })
      if (!matches) continue
      // Writing out an abbreviation adds words, which must not add to the score.
      score = rank + score * size / typed.length
      const bare = folded.replace(PREFIX, '')
      if (folded === query || bare === query) score += 40
      else if (folded.startsWith(query) || bare.startsWith(query)) score += 20
      else if (query.startsWith(folded + ' ') || query.startsWith(bare + ' ')) score += 25
      if (plainName.includes(text)) score += 10
      if (near) score -= Math.min(20, Math.hypot(lon - near[0], lat - near[1]) * 4)
      found.set(key, { score, name, type: index.types[type], lon, lat, commune, province })
    }
    return found
  }

  /** `geometry` is the outline of the commune, null inside Hoang Sa and Truong Sa where OSM has none. */
  async locate (lon, lat) {
    const cells = await this.load('admin/index.json')
    this.cells ||= new Set(cells.cells)
    const cell = `${Math.floor(lon / cells.step)}_${Math.floor(lat / cells.step)}`
    if (!this.cells.has(cell)) return null
    const [{ admin }, units] = await Promise.all([this.load('search/index.json'), this.load(`admin/${cell}.json`)])
    for (const [unit, polygons] of units) {
      if (polygons.some(rings => inRing(lon, lat, rings[0]) && !rings.slice(1).some(r => inRing(lon, lat, r)))) {
        const [commune, province] = admin[unit]
        const exact = unit < admin.length - 2 // the last two are the archipelagos
        const outline = exact ? (await this.load(`outline/${Math.floor(unit / cells.group)}.json`))[unit] : null
        return { commune, province, geometry: outline && { type: 'MultiPolygon', coordinates: outline } }
      }
    }
    return null
  }
}
