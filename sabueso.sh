#!/usr/bin/env bash
# Sabueso · utilidad de instalación y arranque.  Uso: ./sabueso.sh <orden>
#   (también funciona sin permiso de ejecución: bash sabueso.sh <orden>)
set -euo pipefail
cd "$(dirname "$0")"
# shellcheck source=scripts/comun.sh
. scripts/comun.sh

case "${1:-ayuda}" in
  instalar)
    # shellcheck source=scripts/instalar.sh
    . scripts/instalar.sh
    instalar "$@" ;;
  comprobar)   # revisa el equipo sin cambiar nada
    # shellcheck source=scripts/instalar.sh
    . scripts/instalar.sh
    detectar; mostrar_diagnostico
    echo; info "No se ha cambiado nada. Para instalar o arreglar lo marcado con →: ./sabueso.sh instalar" ;;
  construir)   # reconstruye las imágenes (también actualiza las herramientas)
    requiere_docker; preparar_datos; entorno_compose
    shift
    # shellcheck disable=SC2086,SC2048
    construir --pull ${*:-web searxng $HERRAMIENTAS}
    [ -z "$FALLIDAS" ] || fallo "No se construyeron:$FALLIDAS"
    ;;
  arrancar)    requiere_docker; preparar_datos; entorno_compose; dc up -d $SERVICIOS && bien "http://127.0.0.1:$(puerto)" ;;
  parar)       requiere_docker; entorno_compose; dc stop $SERVICIOS ;;
  reiniciar)   requiere_docker; preparar_datos; entorno_compose; dc up -d --force-recreate $SERVICIOS ;;
  registro)    requiere_docker; entorno_compose; dc logs -f --tail 100 web ;;
  ghunt-login)
    requiere_docker; entorno_compose
    cat <<'TXT'
── Iniciar sesión en GHunt ─────────────────────────────────────────
 (Más fácil desde la web: sección «Conexiones».)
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
    requiere_docker
    docker images 'sabueso/*' --format 'table {{.Repository}}\t{{.Size}}'
    echo; docker system df ;;
  limpiar)     # borra contenedores huérfanos y capas de compilación sobrantes
    requiere_docker
    docker ps -aq --filter label=sabueso.ejecucion | xargs -r docker rm -f
    docker image prune -f && docker builder prune -f ;;
  desinstalar)
    requiere_docker; entorno_compose
    read -r -p "Esto borra las imágenes de Sabueso, la sesión de GHunt y la carpeta data/ (todos los casos). ¿Seguro? [escribe SI] " r
    [ "$r" = "SI" ] || exit 1
    dc --profile herramientas down --rmi all
    docker volume rm sabueso_ghunt >/dev/null 2>&1 || true
    rm -rf data || como_root rm -rf data
    bien "Sabueso desinstalado. Docker se queda instalado en el sistema." ;;
  *)
    cat <<AYUDA
Sabueso · órdenes disponibles
  ./sabueso.sh instalar      Primera vez: revisa el equipo, instala lo que falte y arranca la web
                             (--auto: sin preguntas · --paso-a-paso: pregunta cada cambio)
  ./sabueso.sh comprobar     Revisa Docker, Compose, permisos, puerto y disco sin cambiar nada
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
