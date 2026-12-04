#!/usr/bin/env bash
# Sabueso · utilidad de arranque.  Uso: ./sabueso.sh <orden>
set -euo pipefail
cd "$(dirname "$0")"

export SABUESO_UID="$(id -u)"
export SABUESO_DOCKER_GID="$(stat -c %g /var/run/docker.sock 2>/dev/null || echo 0)"
docker volume create sabueso_ghunt >/dev/null 2>&1 || true
HERRAMIENTAS="maigret sherlock whatsmyname holehe ghunt h8mail filtraciones perfiles buscaweb phoneinfoga ignorant"
dc() { if [ -f config/credenciales.env ]; then docker compose --env-file config/credenciales.env "$@"; else docker compose "$@"; fi; }
puerto() { grep -E '^SABUESO_PUERTO=' config/credenciales.env 2>/dev/null | cut -d= -f2 || true; }

case "${1:-ayuda}" in
  instalar)
    [ -f config/credenciales.env ] || cp config/credenciales.env.example config/credenciales.env
    mkdir -p data
    dc --profile herramientas build web $HERRAMIENTAS
    dc up -d web
    echo; echo "Sabueso listo en http://127.0.0.1:$(puerto || echo 8000)"
    echo "Las claves opcionales se configuran en la web, sección «Conexiones»."
    ;;
  construir)   # reconstruye las imágenes (también actualiza las herramientas)
    dc --profile herramientas build --pull ${2:-web $HERRAMIENTAS} ;;
  arrancar)    dc up -d web && echo "http://127.0.0.1:$(puerto || echo 8000)" ;;
  parar)       dc stop web ;;
  reiniciar)   dc up -d --force-recreate web ;;
  registro)    dc logs -f --tail 100 web ;;
  ghunt-login)
    cat <<'TXT'
── Iniciar sesión en GHunt ─────────────────────────────────────────
 1. Instala la extensión «GHunt Companion» en Firefox o Chrome:
      https://github.com/mxrch/ghunt_companion
 2. En ese navegador, inicia sesión en Google (mejor una cuenta secundaria).
 3. Pulsa el icono de la extensión y elige el MÉTODO 2 (no el 1):
    copia las cookies en base64 al portapapeles.
 4. Pégalo aquí abajo y pulsa Intro. (También vale un oauth_token
    «oauth2_4/…» o un master token «aas_et/…».)
────────────────────────────────────────────────────────────────────
TXT
    read -r -s -p "Texto de GHunt Companion: " dato; echo
    printf '%s\n' "$dato" | dc run --rm -T ghunt login ;;
  espacio)
    docker images 'sabueso/*' --format 'table {{.Repository}}\t{{.Size}}'
    echo; docker system df ;;
  limpiar)     # borra contenedores huérfanos y capas de compilación sobrantes
    docker ps -aq --filter label=sabueso.ejecucion | xargs -r docker rm -f
    docker image prune -f && docker builder prune -f ;;
  desinstalar)
    read -r -p "Esto borra las imágenes de Sabueso, la sesión de GHunt y la carpeta data/ (todos los casos). ¿Seguro? [escribe SI] " r
    [ "$r" = "SI" ] || exit 1
    dc --profile herramientas down --rmi all -v
    rm -rf data ;;
  *)
    cat <<AYUDA
Sabueso · órdenes disponibles
  ./sabueso.sh instalar      Primera vez: crea la configuración, construye todo y arranca la web
  ./sabueso.sh arrancar      Arranca la web (las herramientas se lanzan solas al buscar)
  ./sabueso.sh parar         Para la web
  ./sabueso.sh reiniciar     Reinicia la web (tras cambiar config/credenciales.env)
  ./sabueso.sh construir     Reconstruye y actualiza las imágenes (o una: construir maigret)
  ./sabueso.sh ghunt-login   Inicia sesión de Google para GHunt (también desde la web: Conexiones)
  ./sabueso.sh registro      Muestra el registro de la web
  ./sabueso.sh espacio       Cuánto ocupa cada imagen
  ./sabueso.sh limpiar       Elimina restos de Docker que ya no se usan
  ./sabueso.sh desinstalar   Lo borra todo (imágenes, sesión de GHunt y casos)
AYUDA
    ;;
esac
