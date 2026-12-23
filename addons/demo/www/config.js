// Addresses of the services, as the browser sees them.
const at = port => `${location.protocol}//${location.hostname}:${port}`
window.SERVICES = {
  map: at(8080),
  search: at(8081),
  routing: at(8082),
  features: at(8083),
  tiles: at(8084),
  terrain: at(8085),
  address: at(8086),
  imagery: at(8089)
}
