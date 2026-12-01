# refugio-mapas

Archivos de mapa y de puntos de referencia para la app Refugio (paquetes que se descargan aparte de la app).

- Datos: © colaboradores de [OpenStreetMap](https://www.openstreetmap.org/copyright), licencia [ODbL](https://opendatacommons.org/licenses/odbl/). Teselas de [Protomaps](https://protomaps.com); contornos de países y regiones de [Natural Earth](https://www.naturalearthdata.com/) (dominio público).
- Los archivos se publican como assets de las Releases, con su SHA-256 indicado en cada una y en `catalogo-mapas.json`.
- Este repositorio no contiene código de la app ni datos de usuarios. Solo los scripts que generan los mapas (`scripts/`) y el flujo de GitHub Actions que los ejecuta (`.github/workflows/mapas.yml`).

## Cómo se generan

El flujo **Generar mapas** (Actions → *Run workflow*) hace tres cosas:

1. **Planificar:** mide cada país con `pmtiles extract --dry-run`. Si un país pesa más de ~1,6 GB lo reparte por estados o provincias, de oeste a este. Estados Unidos y Brasil usan divisiones fijas; Francia se limita a la metrópoli y Córcega con zoom 13.
2. **Construir:** extrae cada paquete de la compilación diaria de Protomaps, comprueba que cabe en una versión de GitHub (< 2 GB), calcula su SHA-256 y lo sube.
3. **Catálogo:** publica `catalogo-mapas.json` con título, continente, tamaño, huella, posición inicial y palabras de búsqueda de cada paquete.

Opciones: `build` (compilación de Protomaps, `AAAAMMDD`), `tag` (versión de destino), `only` (códigos ADM0_A3 para probar con pocos países) y `maxzoom`.
Los paquetes que ya existen en la versión se reutilizan sin volver a construirlos.
