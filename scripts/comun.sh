# shellcheck shell=bash
# shellcheck disable=SC2034  # variables usadas por sabueso.sh y scripts/instalar.sh
# Sabueso · funciones comunes de sabueso.sh (se carga con «source», no se ejecuta).

COMPOSE_MIN="2.24.0"        # env_file con «required» necesita Compose 2.24 o superior
COMPOSE_DESCARGA="v2.40.3"  # versión que se descarga si el sistema no trae una válida
DISCO_MIN_GB=8              # espacio libre recomendado para construir las imágenes (ocupan unos 3 GB más la caché de construcción)
HERRAMIENTAS="maigret sherlock whatsmyname holehe ghunt h8mail filtraciones perfiles buscaweb phoneinfoga ignorant nombre captura imagen empresa dominio correos"
SERVICIOS="web searxng"        # lo que queda encendido: la web y el buscador local (búsqueda por nombre y de empresas)
SOCKET=/var/run/docker.sock
# Sabueso usa siempre el Docker del sistema (el que monta la web), aunque haya
# Docker Desktop u otro contexto activo. No cambia tu configuración de Docker.
export DOCKER_HOST="unix://$SOCKET"

# ---------- Mensajes ----------
if [ -t 1 ]; then A=$'\033[1;34m'; V=$'\033[1;32m'; M=$'\033[1;33m'; R=$'\033[1;31m'; G=$'\033[2m'; B=$'\033[1m'; N=$'\033[0m'
else A=""; V=""; M=""; R=""; G=""; B=""; N=""; fi
paso()  { printf '\n%s==>%s %s%s%s\n' "$A" "$N" "$B" "$*" "$N"; }
bien()  { printf '%s ✓%s %s\n' "$V" "$N" "$*"; }
info()  { printf '%s ·%s %s\n' "$G" "$N" "$*"; }
aviso() { printf '%s !%s %s\n' "$M" "$N" "$*" >&2; }
fallo() { printf '\n%s ✗ %s%s\n' "$R" "$*" "$N" >&2; exit 1; }

# ---------- Usuario real (aunque se ejecute con sudo) ----------
YO_UID="${SUDO_UID:-$(id -u)}"
YO_USUARIO="${SUDO_USER:-$(id -un)}"
if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
como_root() {
  if [ -n "$SUDO" ] && ! command -v sudo >/dev/null 2>&1; then
    fallo "Hace falta permiso de administrador y no está instalado sudo.
   Como root, ejecuta: apt install sudo && usermod -aG sudo $YO_USUARIO   (y vuelve a entrar)"
  fi
  $SUDO "$@"
}
en_grupo() {  # en_grupo usuario grupo
  id -nG "$1" 2>/dev/null | tr ' ' '\n' | grep -qx "$2"
}

# ---------- Docker y Compose ----------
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

requiere_docker() {  # comprobación ligera para las órdenes del día a día
  command -v docker >/dev/null 2>&1 || fallo "Docker no está instalado. Ejecuta primero: ./sabueso.sh instalar"
  if ! docker_responde; then
    if docker_sin_permiso; then
      fallo "Tu usuario no puede usar Docker. Ejecuta ./sabueso.sh instalar (lo arregla) o cierra sesión y vuelve a entrar."
    fi
    fallo "Docker no está en marcha. Arráncalo con: sudo systemctl start docker"
  fi
  compose_valido || fallo "Falta Docker Compose $COMPOSE_MIN o superior. Ejecuta: ./sabueso.sh instalar"
}

# ---------- Sabueso ----------
preparar_datos() {  # data/ tiene que ser del usuario, porque la web se ejecuta con su UID
  mkdir -p data 2>/dev/null || como_root mkdir -p data
  if [ "$(stat -c %u data)" != "$YO_UID" ] || find data -mindepth 1 ! -uid "$YO_UID" -print -quit | grep -q .; then
    info "Corrigiendo el propietario de la carpeta data/ (era de otro usuario)"
    como_root chown -R "$YO_UID" data
  fi
}

entorno_compose() {
  export SABUESO_UID="$YO_UID"
  SABUESO_DOCKER_GID="$(stat -c %g "$SOCKET" 2>/dev/null)" \
    || fallo "No se encuentra $SOCKET. ¿Está Docker en marcha?"
  export SABUESO_DOCKER_GID
  docker volume inspect sabueso_ghunt >/dev/null 2>&1 || docker volume create sabueso_ghunt >/dev/null
}

dc() { if [ -f config/credenciales.env ]; then docker compose --env-file config/credenciales.env "$@"; else docker compose "$@"; fi; }

puerto() {
  local p=""
  p="$(grep -E '^SABUESO_PUERTO=' config/credenciales.env 2>/dev/null | tail -n1 | cut -d= -f2 | tr -d "[:space:]\"'")" || true
  case "$p" in ''|*[!0-9]*) p=8000 ;; esac   # vacío o no numérico: el de siempre
  echo "$p"
}

FALLIDAS=""
construir() {  # construir [--pull] imágenes… — sigue aunque falle una herramienta
  local pull="" img
  FALLIDAS=""
  if [ "${1:-}" = "--pull" ]; then pull="--pull"; shift; fi
  for img in "$@"; do
    if [ "$img" = "searxng" ]; then  # el buscador local no se construye: se descarga ya hecho
      paso "Descargando el buscador local (SearXNG)"
      if dc pull searxng; then bien "searxng listo."
      else aviso "No se pudo descargar SearXNG: la búsqueda por nombre no funcionará."; FALLIDAS="$FALLIDAS searxng"; fi
      continue
    fi
    paso "Construyendo $img"
    # shellcheck disable=SC2086
    if dc --profile herramientas build $pull "$img"; then bien "$img lista."
    else
      [ "$img" = "web" ] && fallo "No se pudo construir la web. Revisa el mensaje de arriba."
      aviso "No se pudo construir $img: esa herramienta no estará disponible."
      FALLIDAS="$FALLIDAS $img"
    fi
  done
}
