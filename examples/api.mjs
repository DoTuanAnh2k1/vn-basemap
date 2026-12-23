// Ask addons/api from JavaScript, in a browser or in Node 18 and later, without a package.
//
//   node examples/api.mjs [http://localhost:8092]
const SERVER = globalThis.process?.argv[2] ?? 'http://localhost:8092' // behind the gateway: https://map.example.vn/api

/** ask('places', { q: 'Hà Nội' }), or ask('matrix', {}, { origins, destinations }) to send a body. */
async function ask (path, parameters = {}, body) {
  const options = body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
  const response = await fetch(`${SERVER}/v1/${path}?${new URLSearchParams(parameters)}`, options)
  const answer = await response.json()
  // Decide by the code, not by the text.
  if (!response.ok) throw Object.assign(new Error(answer.detail), { code: answer.code })
  return answer
}

try {
  for (const { address, lon, lat } of (await ask('places', { q: 'Đảo Phú Lâm', limit: 1 })).items) console.log(`${address}: ${lon}, ${lat}`)

  const { commune, province, country } = await ask('locate', { lon: 111.92, lat: 8.645 })
  if (country) console.log(`${commune.name}, ${province.name}`)

  const addresses = ['12 Lê Lợi, P. Bến Nghé, Q1, TP.HCM', 'Phường Đa Kao, Quận 1, TP.HCM']
  for (const { input, result, candidates } of (await ask('convert-address', {}, { addresses })).items) {
    // Several units may fit: let a person choose.
    console.log(input, '->', result ? result.address : `? ${candidates.map(c => c.address).join(' | ')}`)
  }

  const route = await ask('route', { from_lon: 108.2022, from_lat: 16.0544, to_lon: 108.2478, to_lat: 16.061, mode: 'motorbike' })
  console.log(`${(route.distance_m / 1000).toFixed(1)} km, ${Math.floor(route.duration_s / 60)} min`)
  // route.geometry is GeoJSON: map.getSource('route').setData(route.geometry)
} catch (error) {
  console.error(`${error.code ?? 'no answer'}: ${error.message}`)
  if (globalThis.process) process.exitCode = 1
}
