#!/bin/sh
# Writes the part of the nginx configuration that depends on .env. The container runs it before nginx.
#
#   sh configure.sh <directory>
#
# A mistake stops the gateway: better closed than open to the wrong people.
set -euf
out=$1
certs=${CERTS:-/certs}
all="search routing features tiles terrain imagery wms address api demo"
mkdir -p "$out"

fail () { echo "gateway: $*" >&2; exit 1; }
words () { printf '%s' "$1" | tr ',;\r\n' '    '; }
has () { case " $1 " in *" $2 "*) true;; *) false;; esac; }
number () {
  case $2 in ''|*[!0-9]*) fail "$1 is a number, not \"$2\"";; esac
}

# ---------- Address ----------

domain=$(printf '%s' "${DOMAIN:-}" | tr '[:upper:]' '[:lower:]')
case $domain in
  *[!a-z0-9.-]*|.*|-*) fail "DOMAIN is only a name, such as map.example.vn, without https:// or a port";;
esac
https_port=${HTTPS_PORT:-443}
number HTTPS_PORT "$https_port"
number CACHE_GB "${CACHE_GB:-5}"
number ADDRESS_MAX_MB "${ADDRESS_MAX_MB:-100}"

scheme=http
site=\$http_host
hsts='""'
acme=
: > "$out/redirect.conf"
if [ -z "$domain" ]; then
  echo "listen 80 default_server;" > "$out/listen.conf"
else
  scheme=https
  site=$domain
  [ "$https_port" = 443 ] || site=$domain:$https_port
  # A month: long enough to protect visitors, short enough to go back to http.
  hsts=max-age=2592000
  if [ -f "$certs/cert.pem" ] || [ -f "$certs/key.pem" ]; then
    { [ -f "$certs/cert.pem" ] && [ -f "$certs/key.pem" ]; } || fail "certs/ needs both cert.pem and key.pem"
    certificate="ssl_certificate $certs/cert.pem;
ssl_certificate_key $certs/key.pem;"
  else
    url=${ACME_URL:-https://acme-v02.api.letsencrypt.org/directory}
    case $url in https://*[!A-Za-z0-9.:/_-]*) fail "ACME_URL has a character that is not allowed";; https://?*) ;; *) fail "ACME_URL starts with https://";; esac
    case ${EMAIL:-} in *[!A-Za-z0-9.@_+-]*) fail "EMAIL is one address";; esac
    # One directory for each server, so that the certificates of a test server are not taken for real ones.
    acme="resolver 127.0.0.11 ipv6=off;
acme_issuer public {
    uri $url;
    ${EMAIL:+contact $EMAIL;}
    state_path /var/lib/acme/$(printf '%s' "$url" | sha256sum | cut -c1-12);
    accept_terms_of_service;"
    [ -f "$certs/acme-ca.pem" ] && acme="$acme
    ssl_trusted_certificate $certs/acme-ca.pem;"
    acme="$acme
}"
    certificate="acme_certificate public;
ssl_certificate \$acme_certificate;
ssl_certificate_key \$acme_certificate_key;
ssl_certificate_cache max=2;"
  fi
  cat > "$out/listen.conf" <<END
listen 443 ssl;
http2 on;
server_name $domain;
$certificate
ssl_session_cache shared:tls:5m;
END
  # Requests for other names learn nothing, not even the domain from its certificate.
  cat > "$out/redirect.conf" <<END
server {
    listen 80 default_server;
    return 301 https://$site\$request_uri;
}
server {
    listen 443 ssl default_server;
    ssl_reject_handshake on;
    return 421;
}
END
fi

# ---------- Who may use what ----------

open=$(words "${OPEN:-}")
protected=$(words "${PROTECTED:-}")
for name in $open $protected; do
  [ "$name" != gis ] || fail "gis is two services: features (GeoJSON) and tiles"
  has "$all" "$name" || fail "no service \"$name\" to open. Choose from: $all"
done
for name in $open; do
  ! has "$protected" "$name" || fail "$name is in both OPEN and PROTECTED"
done

digests=
for token in $(words "${TOKENS:-}"); do
  case $token in *[!A-Za-z0-9._~+/=-]*) fail "TOKENS may only have letters, digits and . _ ~ + / = -";; esac
  [ ${#token} -ge 20 ] || fail "every one of the TOKENS needs at least 20 characters"
  digests="$digests${digests:+ }$(printf '%s' "$token" | sha256sum | cut -c1-64)"
done
[ -z "${protected# }" ] || [ -n "$digests" ] || fail "PROTECTED needs TOKENS"

for name in $all; do
  if has "$open" "$name"; then echo "# open"
  elif has "$protected" "$name"; then echo "if (\$allowed != 1) { return 401; }"
  else echo "return 403;"
  fi > "$out/access-$name.conf"
done

# The page asks for what is in this list, and a service with a token would make the browser ask every
# visitor for a password. Whoever has opened a protected page has given it already.
{
  echo "window.SERVICES = { map: location.origin }"
  for name in search routing features tiles terrain imagery address; do
    if has "$open" "$name" || { has "$protected" "$name" && has "$protected" demo; }; then
      echo "window.SERVICES.$name = location.origin + '/$name'"
    fi
  done
} > "$out/demo-config.js"

# ---------- Services ----------

echo "client_max_body_size ${ADDRESS_MAX_MB:-100}m;" > "$out/upload.conf"
{
  cat <<END
map "" \$site_scheme { default $scheme; }
map "" \$site_host { default $site; }
map "" \$hsts { default $hsts; }
map "" \$token_digests { default "$digests"; }
proxy_cache_path /var/cache/gateway levels=1:2 keys_zone=tiles:20m max_size=${CACHE_GB:-5}g inactive=30d use_temp_path=off;
$acme
END
  while read -r name variable port; do
    eval "port=\${$variable:-$port}"
    number "$variable" "$port"
    # The name is in /etc/hosts, so nginx starts whether or not the service runs.
    echo "upstream $name { server host.docker.internal:$port max_fails=0; }"
  done <<END
map MAP_PORT 8080
search SEARCH_PORT 8081
routing ROUTING_PORT 8082
features GIS_FEATURES_PORT 8083
tiles GIS_TILES_PORT 8084
terrain TERRAIN_PORT 8085
imagery IMAGERY_PORT 8089
wms WMS_PORT 8087
address ADDRESS_PORT 8086
api API_PORT 8092
END
} > "$out/http.conf"

echo "gateway: $scheme://${domain:-localhost}, open: map $open"
echo "gateway: with a token: ${protected:-none}"
