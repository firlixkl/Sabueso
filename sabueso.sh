#!/usr/bin/env bash
# Sabueso · utilidad de instalación y arranque.  Uso: ./sabueso.sh <orden>
#
# `./sabueso.sh instalar` deja todo listo en Kali, Debian o Ubuntu: instala Docker y
# Docker Compose si faltan, da permisos al usuario, construye las imágenes y arranca la web.
set -euo pipefail
cd "$(dirname "$0")"

COMPOSE_MIN="2.24.0"        # env_file con «required» necesita Compose 2.24 o superior
COMPOSE_DESCARGA="v2.40.3"  # versión que se descarga si el sistema no trae una válida
HERRAMIENTAS="maigret sherlock whatsmyname holehe ghunt h8mail filtraciones perfiles buscaweb phoneinfoga ignorant"

# ---------- Mensajes ----------
if [ -t 1 ]; then A=$'\033[1;34m'; V=$'\033[1;32m'; M=$'\033[1;33m'; R=$'\033[1;31m'; N=$'\033[0m'
else A=""; V=""; M=""; R=""; N=""; fi
paso()  { printf '\n%s==>%s %s\n' "$A" "$N" "$*"; }
bien()  { printf '%s ✓%s %s\n' "$V" "$N" "$*"; }
aviso() { printf '%s !%s %s\n' "$M" "$N" "$*" >&2; }
fallo() { printf '\n%s ✗ %s%s\n' "$R" "$*" "$N" >&2; exit 1; }
preguntar() {  # preguntar "texto" → 0 si acepta (por defecto sí). SABUESO_SI=1 responde sí a todo.
  [ "${SABUESO_SI:-0}" = "1" ] && return 0
  [ -t 0 ] || return 0
  local r; read -r -p "$1 [S/n] " r || true
  case "${r,,}" in n|no) return 1 ;; *) return 0 ;; esac
}

# ---------- Usuario real (aunque se ejecute con sudo) ----------
YO_UID="${SUDO_UID:-$(id -u)}"
YO_USUARIO="${SUDO_USER:-$(id -un)}"
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
como_root() {
  if [ -n "$SUDO" ] && ! command -v sudo >/dev/null 2>&1; then
    fallo "Hace falta permiso de administrador y no está instalado sudo. Ejecuta: su -c 'apt install sudo'"
  fi
  $SUDO "$@"
}

# ---------- Comprobaciones de Docker ----------
version_ok() {  # version_ok actual mínima
  [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" = "$2" ]
}
compose_version() {
  local o; o="$(docker compose version --short 2>/dev/null || true)"
  o="${o#v}"; echo "${o%%$'\n'*}"
}
compose_valido() {
  local v; v="$(compose_version)"
  [ -n "$v" ] && version_ok "$v" "$COMPOSE_MIN"
}
docker_responde() { docker info >/dev/null 2>&1; }
docker_sin_permiso() { local o; o="$(docker info 2>&1 || true)"; grep -qi 'permission denied' <<<"$o"; }

distro() {
  # Imprime: kali | debian | ubuntu | otro
  local id="" like=""
  if [ -r /etc/os-release ]; then . /etc/os-release; id="${ID:-}"; like="${ID_LIKE:-}"; fi
  case "$id" in
    kali) echo kali ;;
    ubuntu|linuxmint|pop|elementary|zorin) echo ubuntu ;;
    debian|raspbian|parrot) echo debian ;;
    *) case " $like " in *" ubuntu "*) echo ubuntu ;; *" debian "*) echo debian ;; *) echo otro ;; esac ;;
  esac
}

instalar_docker() {
  local d; d="$(distro)"
  if [ "$d" = "otro" ]; then
    fallo "No sé instalar Docker automáticamente en este sistema (solo Kali, Debian y Ubuntu).
   Instálalo siguiendo https://docs.docker.com/engine/install/ y vuelve a ejecutar ./sabueso.sh instalar"
  fi
  paso "Instalando Docker (sistema: $d). Puede pedirte tu contraseña."
  como_root apt-get update || fallo "No se pudo actualizar la lista de paquetes (apt). ¿Hay conexión a Internet?"
  local paquetes="docker.io"
  # Compose v2 desde los repositorios del sistema, si existe ahí.
  if [ "$d" = "ubuntu" ] && apt-cache show docker-compose-v2 >/dev/null 2>&1; then
    paquetes="$paquetes docker-compose-v2"
  elif apt-cache policy docker-compose 2>/dev/null | grep -Eq 'Candidate: *2\.'; then
    paquetes="$paquetes docker-compose"   # Kali y Debian 13 traen Compose v2 con este nombre
  fi
  # shellcheck disable=SC2086
  como_root env DEBIAN_FRONTEND=noninteractive apt-get install -y $paquetes \
    || fallo "No se pudo instalar Docker con apt. Revisa el mensaje de arriba y la conexión a Internet."
  bien "Docker instalado."
}

instalar_compose_binario() {
  # Instalación manual oficial del plugin: https://docs.docker.com/compose/install/linux/
  local arq
  case "$(uname -m)" in
    x86_64|amd64) arq=x86_64 ;;
    aarch64|arm64) arq=aarch64 ;;
    armv7l) arq=armv7 ;;
    *) fallo "No hay Docker Compose para la arquitectura $(uname -m)." ;;
  esac
  command -v curl >/dev/null 2>&1 || como_root env DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates
  local url="https://github.com/docker/compose/releases/download/${COMPOSE_DESCARGA}/docker-compose-linux-${arq}"
  local tmp; tmp="$(mktemp -d)"
  paso "Descargando Docker Compose ${COMPOSE_DESCARGA} (el del sistema es antiguo o no existe)"
  curl -fsSL "$url" -o "$tmp/docker-compose" || fallo "No se pudo descargar Docker Compose. ¿Hay conexión a Internet?"
  curl -fsSL "$url.sha256" -o "$tmp/docker-compose.sha256" || fallo "No se pudo descargar la suma de comprobación de Docker Compose."
  (cd "$tmp" && sha256sum -c --status <(awk '{print $1"  docker-compose"}' docker-compose.sha256)) \
    || fallo "La descarga de Docker Compose está corrupta (la suma SHA-256 no coincide)."
  como_root install -D -m 0755 "$tmp/docker-compose" /usr/local/lib/docker/cli-plugins/docker-compose
  rm -rf "$tmp"
  bien "Docker Compose $(compose_version) instalado."
}

arrancar_servicio_docker() {
  if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    como_root systemctl enable --now docker >/dev/null 2>&1 || como_root systemctl start docker || true
  elif command -v service >/dev/null 2>&1; then
    como_root service docker start || true
  fi
  local _; for _ in $(seq 1 20); do
    [ -S /var/run/docker.sock ] && break; sleep 1
  done
}

# Se asegura de que Docker y Compose funcionan para el usuario actual.
# Si hace falta, instala, arranca el servicio y añade el usuario al grupo docker.
preparar_docker() {
  paso "Comprobando Docker"
  if ! command -v docker >/dev/null 2>&1; then
    aviso "Docker no está instalado."
    preguntar "¿Instalo Docker ahora?" || fallo "Sabueso necesita Docker. Instálalo y vuelve a ejecutar ./sabueso.sh instalar"
    instalar_docker
  fi
  if [ ! -S /var/run/docker.sock ] || ! { docker_responde || docker_sin_permiso; }; then
    paso "Arrancando el servicio de Docker"
    arrancar_servicio_docker
  fi
  [ -S /var/run/docker.sock ] || fallo "Docker no está en marcha y no se pudo arrancar.
   Prueba: sudo systemctl start docker
   (Sabueso necesita el Docker del sistema en /var/run/docker.sock; Docker Desktop y Docker «rootless» no sirven.)"

  if ! docker_responde && docker_sin_permiso; then
    if ! id -nG "$YO_USUARIO" | tr ' ' '\n' | grep -qx docker; then
      paso "Dando permiso a «$YO_USUARIO» para usar Docker (grupo docker)"
      como_root usermod -aG docker "$YO_USUARIO"
      bien "Añadido. En las próximas sesiones ya no hará falta nada más."
    fi
    # La sesión actual no ve el grupo nuevo: se repite la orden dentro del grupo docker.
    if [ "${SABUESO_EN_GRUPO:-0}" != "1" ] && command -v sg >/dev/null 2>&1; then
      export SABUESO_EN_GRUPO=1
      exec sg docker -c "$(printf '%q ' bash "$0" "$@")"
    fi
    fallo "Tu usuario ya tiene permiso, pero esta sesión aún no lo ve.
   Cierra sesión y vuelve a entrar (o reinicia) y ejecuta otra vez: ./sabueso.sh instalar"
  fi
  docker_responde || fallo "Docker no responde: $(docker info 2>&1 | tail -n1)"
  bien "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null) en marcha."
  # Si se ejecutó con sudo, que la próxima vez funcione también sin sudo.
  if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] \
     && ! id -nG "$SUDO_USER" | tr ' ' '\n' | grep -qx docker; then
    usermod -aG docker "$SUDO_USER" && bien "«$SUDO_USER» podrá usar Sabueso sin sudo a partir de su próxima sesión."
  fi

  if ! compose_valido; then
    local v; v="$(compose_version)"
    if [ -n "$v" ]; then aviso "Docker Compose $v es demasiado antiguo (hace falta $COMPOSE_MIN o superior)."
    else aviso "Docker Compose v2 no está instalado (la orden «docker compose»)."; fi
    preguntar "¿Instalo Docker Compose ${COMPOSE_DESCARGA}?" || fallo "Sabueso necesita Docker Compose $COMPOSE_MIN o superior."
    instalar_compose_binario
    compose_valido || fallo "Docker Compose sigue sin funcionar: $(docker compose version 2>&1 | tail -n1)"
  fi
  bien "Docker Compose $(compose_version)."
}

# Comprobación ligera para las órdenes del día a día.
requiere_docker() {
  command -v docker >/dev/null 2>&1 || fallo "Docker no está instalado. Ejecuta primero: ./sabueso.sh instalar"
  if ! docker_responde; then
    if docker_sin_permiso; then
      fallo "Tu usuario no puede usar Docker. Ejecuta ./sabueso.sh instalar (lo arregla) o cierra sesión y vuelve a entrar."
    fi
    fallo "Docker no está en marcha. Arráncalo con: sudo systemctl start docker"
  fi
  compose_valido || fallo "Falta Docker Compose $COMPOSE_MIN o superior. Ejecuta: ./sabueso.sh instalar"
}

# La carpeta data/ tiene que ser del usuario, porque la web se ejecuta con su UID.
preparar_datos() {
  mkdir -p data
  if [ "$(stat -c %u data)" != "$YO_UID" ] || find data -mindepth 1 ! -uid "$YO_UID" -print -quit | grep -q .; then
    paso "Corrigiendo el propietario de la carpeta data/"
    como_root chown -R "$YO_UID" data
  fi
}

entorno_compose() {
  export SABUESO_UID="$YO_UID"
  SABUESO_DOCKER_GID="$(stat -c %g /var/run/docker.sock 2>/dev/null)" \
    || fallo "No se encuentra /var/run/docker.sock. ¿Está Docker en marcha?"
  export SABUESO_DOCKER_GID
  docker volume inspect sabueso_ghunt >/dev/null 2>&1 || docker volume create sabueso_ghunt >/dev/null
}

dc() { if [ -f config/credenciales.env ]; then docker compose --env-file config/credenciales.env "$@"; else docker compose "$@"; fi; }
puerto() {
  local p=""
  p="$(grep -E '^SABUESO_PUERTO=' config/credenciales.env 2>/dev/null | cut -d= -f2 | tr -d '[:space:]')" || true
  echo "${p:-8000}"
}

construir() {  # construir [--pull] imágenes… — sigue aunque falle una herramienta
  local pull="" fallidas=""
  if [ "${1:-}" = "--pull" ]; then pull="--pull"; shift; fi
  local img
  for img in "$@"; do
    paso "Construyendo $img"
    # shellcheck disable=SC2086
    if dc --profile herramientas build $pull "$img"; then bien "$img lista."
    else
      [ "$img" = "web" ] && fallo "No se pudo construir la web. Revisa el mensaje de arriba."
      aviso "No se pudo construir $img: esa herramienta no estará disponible."
      fallidas="$fallidas $img"
    fi
  done
  FALLIDAS="$fallidas"
}

case "${1:-ayuda}" in
  instalar)
    preparar_docker "$@"
    [ -f config/credenciales.env ] || cp config/credenciales.env.example config/credenciales.env
    preparar_datos
    entorno_compose
    if command -v ss >/dev/null 2>&1 && ! docker ps --format '{{.Names}}' | grep -qx sabueso-web \
       && ss -ltn "( sport = :$(puerto) )" | grep -q LISTEN; then
      fallo "El puerto $(puerto) está ocupado por otro programa. Cámbialo en config/credenciales.env (SABUESO_PUERTO)."
    fi
    paso "Construyendo Sabueso (la primera vez tarda varios minutos)"
    # shellcheck disable=SC2086
    construir web $HERRAMIENTAS
    paso "Arrancando la web"
    dc up -d web
    echo
    bien "Sabueso listo en http://127.0.0.1:$(puerto)"
    echo "   Las claves opcionales se configuran en la web, sección «Conexiones»."
    if [ -n "$FALLIDAS" ]; then
      aviso "No se construyeron:$FALLIDAS. Puedes reintentarlo con: ./sabueso.sh construir <nombre>"
    fi
    ;;
  construir)   # reconstruye las imágenes (también actualiza las herramientas)
    requiere_docker; preparar_datos; entorno_compose
    shift
    # shellcheck disable=SC2086,SC2048
    construir --pull ${*:-web $HERRAMIENTAS}
    [ -z "$FALLIDAS" ] || fallo "No se construyeron:$FALLIDAS"
    ;;
  arrancar)    requiere_docker; preparar_datos; entorno_compose; dc up -d web && bien "http://127.0.0.1:$(puerto)" ;;
  parar)       requiere_docker; entorno_compose; dc stop web ;;
  reiniciar)   requiere_docker; preparar_datos; entorno_compose; dc up -d --force-recreate web ;;
  registro)    requiere_docker; entorno_compose; dc logs -f --tail 100 web ;;
  comprobar)   preparar_docker "$@"; bien "Todo listo para usar Sabueso." ;;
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
  ./sabueso.sh instalar      Primera vez: instala Docker si falta, construye todo y arranca la web
  ./sabueso.sh arrancar      Arranca la web (las herramientas se lanzan solas al buscar)
  ./sabueso.sh parar         Para la web
  ./sabueso.sh reiniciar     Reinicia la web (tras cambiar config/credenciales.env)
  ./sabueso.sh construir     Reconstruye y actualiza las imágenes (o una: construir maigret)
  ./sabueso.sh comprobar     Comprueba (y arregla) Docker, Compose y los permisos
  ./sabueso.sh ghunt-login   Inicia sesión de Google para GHunt (también desde la web: Conexiones)
  ./sabueso.sh registro      Muestra el registro de la web
  ./sabueso.sh espacio       Cuánto ocupa cada imagen
  ./sabueso.sh limpiar       Elimina restos de Docker que ya no se usan
  ./sabueso.sh desinstalar   Lo borra todo (imágenes, sesión de GHunt y casos)
AYUDA
    ;;
esac
