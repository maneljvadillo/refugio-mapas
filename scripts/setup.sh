#!/usr/bin/env bash
# Instala `pmtiles` (Protomaps, oficial) y descarga los contornos de Natural Earth (dominio público).
set -euo pipefail
mkdir -p /tmp/pm data
gh release download v1.31.2 -R protomaps/go-pmtiles -p '*Linux_x86_64*' -D /tmp/pm --clobber
cd /tmp/pm
for f in *.tar.gz; do [ -e "$f" ] && tar xzf "$f"; done
for f in *.zip; do [ -e "$f" ] && unzip -oq "$f"; done
sudo install -m 755 pmtiles /usr/local/bin/pmtiles
cd - > /dev/null
pmtiles version
[ -s data/ne10.geojson ] || curl -fLsS "$NE/ne_10m_admin_0_countries.geojson" -o data/ne10.geojson
[ -s data/ne10-admin1.geojson ] || curl -fLsS "$NE/ne_10m_admin_1_states_provinces.geojson" -o data/ne10-admin1.geojson
