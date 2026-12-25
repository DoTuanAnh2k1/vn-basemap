// Offline place search and "which commune is this point in" for vn-basemap.
//
//   import { VnPlaces } from 'http://localhost:8080/files/vn-places.js'
//   const places = new VnPlaces('http://localhost:8080/files/')
//   await places.search('nguyen hue da nang')   // [{ name, type, lon, lat, commune, province }, ...]
//   await places.locate(108.22, 16.07)          // { commune, province, geometry } or null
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

/** The text as typed, with its abbreviations written out, and with its long forms abbreviated. */
function spellings (text) {
  const words = plain(text).split(' ')
  const keys = words.map(fold)
  const long = words.map((w, i) => {
    // Two letters at the end may be the start of a longer word: "th" of "thanh".
    if (keys[i].length < 3 && i === words.length - 1) return w
    return ABBREVIATIONS.find(a => a.shortKey === keys[i])?.full || w
  })
  const short = []
  for (let i = 0; i < words.length;) {
    const a = ABBREVIATIONS.find(({ fullKey }) => fullKey.every((w, n) => keys[i + n] === w))
    short.push(a ? a.short : words[i])
    i += a ? a.fullKey.length : 1
  }
  return [...new Set([words, long, short].map(w => w.join(' ')))]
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
    const found = new Map()
    const size = plain(text).split(' ').length
    for (const places of await Promise.all(spellings(text).map(s => this.match(index, s, near, size)))) {
      for (const [key, place] of places) if (!(found.get(key)?.score >= place.score)) found.set(key, place)
    }
    return [...found.values()].sort((a, b) => b.score - a.score || a.name.length - b.name.length)
      .slice(0, limit).map(({ score, ...place }) => place)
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
