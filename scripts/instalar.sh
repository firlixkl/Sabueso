# shellcheck shell=bash
# Sabueso · instalación (se carga desde sabueso.sh con «source»).
#
#   ./sabueso.sh instalar                 pregunta el modo
#   ./sabueso.sh instalar --auto          automática: lo hace todo sin preguntar
#   ./sabueso.sh instalar --paso-a-paso   pregunta antes de cada cambio
#
# Antes de tocar nada revisa el equipo y enseña qué hay, qué sirve tal cual y qué
# va a cambiar. Nunca desinstala ni sustituye nada que ya funcione.

LOG="instalacion.log"
HECHO=()      # lo que se ha cambiado, para el resumen final
SIN_TOCAR=()  # lo que se ha dejado tal cual

# ---------- Detección ----------
distro() {  # kali | debian | ubuntu | otro
  local id="" like=""
  if [ -r /etc/os-release ]; then id="$(. /etc/os-release; echo "${ID:-}")"; like="$(. /etc/os-release; echo "${ID_LIKE:-}")"; fi
  case "$id" in
    kali) echo kali ;;
    ubuntu|linuxmint|pop|elementary|zorin) echo ubuntu ;;
    debian|raspbian|parrot) echo debian ;;
    *) case " $like " in *" ubuntu "*) echo ubuntu ;; *" debian "*) echo debian ;; *) echo otro ;; esac ;;
  esac
}

origen_docker() {  # de dónde viene el binario docker
  local real pkg
  real="$(readlink -f "$(command -v docker)")"
  case "$real" in /snap/*) echo "snap"; return ;; esac
  pkg="$(dpkg -S "$real" 2>/dev/null | head -n1 | cut -d: -f1)" || true
  echo "${pkg:-instalación manual}"
}

puerto_ocupado() {  # puerto_ocupado N → 0 si otro programa escucha en N
  if command -v ss >/dev/null 2>&1; then ss -ltnH "( sport = :$1 )" 2>/dev/null | grep -q .
  else (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; fi
}

detectar() {
  SO="$(distro)"
  SO_NOMBRE="$( (. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-Linux}") )"

  # Permisos de administrador
  if [ -z "$SUDO" ]; then ADMIN="root"
  elif ! command -v sudo >/dev/null 2>&1; then ADMIN="sin_sudo"
  elif sudo -n true 2>/dev/null; then ADMIN="sudo"
  else ADMIN="sudo_clave"; fi

  # Otros Docker que no son el del sistema (no se tocan)
  OTROS_DOCKER=""
  local ctx; ctx="$(env -u DOCKER_HOST -u DOCKER_CONTEXT docker context show 2>/dev/null || true)"
  [ -n "$ctx" ] && [ "$ctx" != "default" ] && OTROS_DOCKER="contexto «$ctx» (Docker Desktop u otro)"
  [ -S "$HOME/.docker/desktop/docker.sock" ] && OTROS_DOCKER="${OTROS_DOCKER:+$OTROS_DOCKER, }Docker Desktop"
  [ -S "${XDG_RUNTIME_DIR:-/run/user/$YO_UID}/docker.sock" ] && OTROS_DOCKER="${OTROS_DOCKER:+$OTROS_DOCKER, }Docker sin root (rootless)"

  # Docker del sistema
  DK="falta"; DK_TXT="no instalado"; DK_ORIGEN=""
  if command -v docker >/dev/null 2>&1; then
    if docker --version 2>/dev/null | grep -qi podman; then DK="podman"; DK_TXT="es Podman, no Docker"
    else
      DK_ORIGEN="$(origen_docker)"
      DK_TXT="$(docker --version 2>/dev/null | sed -E 's/^Docker version ([^,]+).*/\1/') ($DK_ORIGEN)"
      if [ ! -S "$SOCKET" ]; then DK="parado"
      elif docker_responde; then DK="ok"
      elif docker_sin_permiso; then DK="sin_permiso"
      else DK="parado"; fi
    fi
  fi

  # Grupo docker
  GRUPO="no"
  if [ "$(id -u)" -eq 0 ] && [ -z "${SUDO_USER:-}" ]; then GRUPO="si"   # root de verdad: no necesita el grupo
  elif en_grupo "$YO_USUARIO" docker; then
    if [ "$(id -u)" -eq 0 ] || id -nG | tr ' ' '\n' | grep -qx docker; then GRUPO="si"; else GRUPO="sesion"; fi
  fi

  # Compose
  CP="falta"; CP_TXT="no instalado"
  if [ "$DK" != "falta" ] && [ "$DK" != "podman" ]; then
    local v; v="$(compose_version)"
    if [ -n "$v" ]; then
      CP_TXT="$v"
      if version_ok "$v" "$COMPOSE_MIN"; then CP="ok"; else CP="viejo"; fi
    fi
  fi
  CP_V1=""; command -v docker-compose >/dev/null 2>&1 && docker-compose version 2>/dev/null | grep -q 'version 1\.' && CP_V1="si"

  # Puerto
  PUERTO="$(puerto)"; PUERTO_NUEVO=""
  WEB_EN_MARCHA=""
  [ "$DK" = "ok" ] && docker ps --format '{{.Names}}' 2>/dev/null | grep -qx sabueso-web && WEB_EN_MARCHA="si"
  if [ -z "$WEB_EN_MARCHA" ] && puerto_ocupado "$PUERTO"; then
    local p; for p in $(seq $((PUERTO + 1)) $((PUERTO + 20))); do
      puerto_ocupado "$p" || { PUERTO_NUEVO="$p"; break; }
    done
  fi

  # Disco (donde Docker guarda las imágenes)
  local dir=/var/lib/docker; [ -d "$dir" ] || dir=/var/lib
  DISCO_GB="$(df -BG --output=avail "$dir" 2>/dev/null | tail -n1 | tr -dc '0-9')"; DISCO_GB="${DISCO_GB:-0}"

  # Conexión a Internet (registro de Docker Hub)
  RED="si"
  if command -v curl >/dev/null 2>&1; then
    curl -s -o /dev/null -m 10 https://registry-1.docker.io/v2/ || RED="no"
  elif command -v getent >/dev/null 2>&1; then
    getent hosts registry-1.docker.io >/dev/null || RED="no"
  fi

  # Sabueso ya instalado
  IMAGENES=0
  [ "$DK" = "ok" ] && IMAGENES="$(docker images -q 'sabueso/*' 2>/dev/null | sort -u | wc -l | tr -d ' ')"
  DATOS=""; [ -s data/sabueso.db ] && DATOS="$(du -h data/sabueso.db | cut -f1)"
  CONFIG=""; [ -f config/credenciales.env ] && CONFIG="si"
  DATOS_AJENOS=""
  if [ -d data ] && { [ "$(stat -c %u data)" != "$YO_UID" ] || find data -mindepth 1 ! -uid "$YO_UID" -print -quit 2>/dev/null | grep -q .; }; then
    DATOS_AJENOS="si"
  fi
}

# ---------- Diagnóstico y plan ----------
linea() { printf '  %-22s %s\n' "$1" "$2"; }
estado() {  # estado ok|cambia|bloquea texto
  case "$1" in
    ok) printf '%s✓ %s%s' "$V" "$2" "$N" ;;
    cambia) printf '%s→ %s%s' "$M" "$2" "$N" ;;
    bloquea) printf '%s✗ %s%s' "$R" "$2" "$N" ;;
    *) printf '%s· %s%s' "$G" "$2" "$N" ;;
  esac
}

planificar() {
  ACCIONES=(); BLOQUEOS=(); NECESITA_ADMIN=""
  case "$DK" in
    falta)
      if [ "$SO" = "otro" ]; then BLOQUEOS+=("No sé instalar Docker en $SO_NOMBRE. Instálalo con https://docs.docker.com/engine/install/ y repite.")
      elif [ -n "$OTROS_DOCKER" ] && [ "$MODO" = "auto" ]; then
        BLOQUEOS+=("Tienes $OTROS_DOCKER, pero Sabueso necesita el Docker del sistema. No instalo un segundo Docker sin preguntarte: usa ./sabueso.sh instalar --paso-a-paso.")
      else ACCIONES+=(instalar_docker arrancar_docker); NECESITA_ADMIN="si"; fi ;;
    podman) BLOQUEOS+=("«docker» es Podman. Sabueso necesita Docker de verdad; no toco tu Podman. Instala Docker (https://docs.docker.com/engine/install/) y repite.") ;;
    parado) ACCIONES+=(arrancar_docker); NECESITA_ADMIN="si" ;;
  esac
  if [ "$DK" != "podman" ] && [ "$GRUPO" != "si" ]; then
    if [ "$GRUPO" = "no" ]; then ACCIONES+=(grupo_docker); NECESITA_ADMIN="si"; else ACCIONES+=(activar_grupo); fi
  fi
  if [ "$DK" != "podman" ] && [ "$CP" != "ok" ]; then ACCIONES+=(instalar_compose); NECESITA_ADMIN="si"; fi
  [ -n "$PUERTO_NUEVO" ] && ACCIONES+=(cambiar_puerto)
  if [ -z "$WEB_EN_MARCHA" ] && puerto_ocupado "$PUERTO" && [ -z "$PUERTO_NUEVO" ]; then
    BLOQUEOS+=("El puerto $PUERTO y los 20 siguientes están ocupados. Pon uno libre en config/credenciales.env (SABUESO_PUERTO).")
  fi
  [ -n "$DATOS_AJENOS" ] && { ACCIONES+=(arreglar_datos); NECESITA_ADMIN="si"; }
  [ "$RED" = "no" ] && BLOQUEOS+=("No hay conexión con Docker Hub (registry-1.docker.io). Hace falta Internet para descargar las imágenes.")
  if [ "$NECESITA_ADMIN" = "si" ] && [ "$ADMIN" = "sin_sudo" ]; then
    BLOQUEOS+=("Hacen falta permisos de administrador y no está instalado sudo. Como root: apt install sudo && usermod -aG sudo $YO_USUARIO")
  fi
  ACCIONES+=(construir_imagenes arrancar_web)
}

mostrar_diagnostico() {
  paso "Revisión del equipo"
  linea "Sistema" "$(estado info "$SO_NOMBRE ($(uname -m))")"
  case "$DK" in
    ok) linea "Docker" "$(estado ok "$DK_TXT · se deja tal cual")" ;;
    sin_permiso) linea "Docker" "$(estado ok "$DK_TXT · se deja tal cual")" ;;
    parado) linea "Docker" "$(estado cambia "$DK_TXT · está parado: se arrancará")" ;;
    falta) linea "Docker" "$(estado cambia "no instalado: se instalará (paquete docker.io)")" ;;
    podman) linea "Docker" "$(estado bloquea "$DK_TXT")" ;;
  esac
  [ -n "$OTROS_DOCKER" ] && linea "Otros Docker" "$(estado info "$OTROS_DOCKER · no se toca; Sabueso usa el del sistema")"
  case "$GRUPO" in
    si) linea "Permiso de Docker" "$(estado ok "tu usuario ya puede usar Docker")" ;;
    sesion) linea "Permiso de Docker" "$(estado cambia "ya concedido, se activa en esta sesión")" ;;
    no) linea "Permiso de Docker" "$(estado cambia "se añadirá «$YO_USUARIO» al grupo docker")" ;;
  esac
  case "$CP" in
    ok) linea "Docker Compose" "$(estado ok "$CP_TXT · sirve, se deja tal cual")" ;;
    viejo) linea "Docker Compose" "$(estado cambia "$CP_TXT es antiguo: se añadirá $COMPOSE_DESCARGA sin quitar el tuyo")" ;;
    falta) linea "Docker Compose" "$(estado cambia "no instalado: se instalará")" ;;
  esac
  [ -n "$CP_V1" ] && linea "docker-compose v1" "$(estado info "instalado; Sabueso no lo usa y no se toca")"
  if [ -n "$WEB_EN_MARCHA" ]; then linea "Puerto" "$(estado ok "$PUERTO (lo usa Sabueso)")"
  elif [ -n "$PUERTO_NUEVO" ]; then linea "Puerto" "$(estado cambia "$PUERTO ocupado por otro programa: se usará $PUERTO_NUEVO")"
  else linea "Puerto" "$(estado ok "$PUERTO libre")"; fi
  if [ "$DISCO_GB" -lt "$DISCO_MIN_GB" ]; then linea "Espacio en disco" "$(estado bloquea "${DISCO_GB} GB libres (se recomiendan $DISCO_MIN_GB GB)")"
  else linea "Espacio en disco" "$(estado ok "${DISCO_GB} GB libres")"; fi
  if [ "$RED" = "si" ]; then linea "Internet" "$(estado ok "Docker Hub accesible")"; else linea "Internet" "$(estado bloquea "sin conexión con Docker Hub")"; fi
  if [ -n "$DATOS" ] || [ -n "$CONFIG" ] || [ "$IMAGENES" -gt 0 ]; then
    local hay=()
    [ "$IMAGENES" -gt 0 ] && hay+=("$IMAGENES imágenes")
    [ -n "$DATOS" ] && hay+=("casos ($DATOS)")
    [ -n "$CONFIG" ] && hay+=("configuración")
    linea "Sabueso" "$(estado ok "ya instalado ($(IFS=,; echo "${hay[*]}" | sed 's/,/, /g')) · se conserva")"
  else
    linea "Sabueso" "$(estado info "instalación nueva")"
  fi
  [ -n "$DATOS_AJENOS" ] && linea "Carpeta data/" "$(estado cambia "es de otro usuario: se pasará a «$YO_USUARIO»")"
  return 0
}

describir() {  # texto que se enseña en el plan y antes de cada paso
  case "$1" in
    instalar_docker)  echo "Instalar Docker con apt (paquete docker.io$( [ "$SO" = ubuntu ] && echo " y docker-compose-v2" ))" ;;
    arrancar_docker)  echo "Arrancar Docker y dejarlo activo al encender el equipo" ;;
    grupo_docker)     echo "Añadir a «$YO_USUARIO» al grupo docker para usarlo sin sudo" ;;
    activar_grupo)    echo "Activar el grupo docker en esta sesión (sin cerrar sesión)" ;;
    instalar_compose) echo "Instalar Docker Compose $COMPOSE_DESCARGA (descarga oficial de GitHub, con su suma SHA-256 comprobada)" ;;
    cambiar_puerto)   echo "Cambiar el puerto de la web a $PUERTO_NUEVO en config/credenciales.env" ;;
    arreglar_datos)   echo "Pasar la carpeta data/ a tu usuario («$YO_USUARIO»)" ;;
    construir_imagenes) echo "Construir las 15 imágenes de Sabueso y descargar el buscador SearXNG$( [ "$IMAGENES" -gt 0 ] && echo " (las existentes se actualizan)")" ;;
    arrancar_web)     echo "Arrancar la web en http://127.0.0.1:${PUERTO_NUEVO:-$PUERTO}" ;;
  esac
}
nota_sensible() {  # avisos de lo que conviene saber antes de aceptar
  case "$1" in
    instalar_docker)  echo "Usa sudo. Instala paquetes del sistema desde los repositorios oficiales de tu distribución." ;;
    arrancar_docker)  echo "Usa sudo (systemctl enable --now docker)." ;;
    grupo_docker)     echo "Usa sudo. Ojo: estar en el grupo docker equivale a tener permisos de administrador en este equipo." ;;
    instalar_compose) echo "Usa sudo. Se guarda en /usr/local/lib/docker/cli-plugins; no sustituye ni borra el Compose que tengas." ;;
    arreglar_datos)   echo "Usa sudo (chown). No borra ni cambia el contenido de tus casos." ;;
  esac
}

mostrar_plan() {
  paso "Qué se va a hacer"
  local a n=1
  for a in "${ACCIONES[@]}"; do
    printf '  %d. %s\n' "$n" "$(describir "$a")"
    n=$((n + 1))
  done
  if [ "$NECESITA_ADMIN" = "si" ] && [ "$ADMIN" = "sudo_clave" ]; then
    info "Algunos pasos necesitan permisos de administrador: se te pedirá tu contraseña (la de tu usuario)."
  fi
  info "Nunca se borran tus casos (data/) ni tu configuración (config/credenciales.env)."
}

elegir_modo() {
  [ -n "$MODO" ] && return 0
  if [ ! -t 0 ]; then MODO="auto"; return 0; fi
  paso "¿Cómo quieres instalar?"
  echo "  1) Automática   (recomendada) hace todo lo de arriba sin preguntar nada más"
  echo "  2) Paso a paso  te pregunta antes de cada cambio"
  echo "  3) Cancelar"
  local r; read -r -p "Elige [1]: " r || r=3
  case "${r:-1}" in
    1|a|A|auto*) MODO="auto" ;;
    2|p|P|paso*) MODO="pasos" ;;
    *) echo "Instalación cancelada. No se ha cambiado nada."; exit 0 ;;
  esac
}

confirmar_paso() {  # en modo paso a paso, pregunta antes de cada acción
  [ "$MODO" = "auto" ] && return 0
  local nota; nota="$(nota_sensible "$1")"
  [ -n "$nota" ] && info "$nota"
  local r; read -r -p "   ¿Lo hago? [S/n] " r || true
  case "${r,,}" in n|no) return 1 ;; *) return 0 ;; esac
}

# ---------- Acciones ----------
hacer_instalar_docker() {
  como_root apt-get update || fallo "No se pudo actualizar la lista de paquetes (apt). ¿Hay conexión a Internet?"
  local paquetes="docker.io"
  if [ "$SO" = "ubuntu" ] && apt-cache show docker-compose-v2 >/dev/null 2>&1; then
    paquetes="$paquetes docker-compose-v2"
  elif apt-cache policy docker-compose 2>/dev/null | grep -Eq 'Candidate: *2\.'; then
    paquetes="$paquetes docker-compose"   # Kali y Debian 13 traen Compose v2 con este nombre
  fi
  # shellcheck disable=SC2086
  como_root env DEBIAN_FRONTEND=noninteractive apt-get install -y $paquetes \
    || fallo "No se pudo instalar Docker con apt. Revisa el mensaje de arriba."
  HECHO+=("Instalado Docker ($paquetes)")
}

hacer_arrancar_docker() {
  if command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    como_root systemctl enable --now docker >/dev/null 2>&1 || como_root systemctl start docker || true
  elif command -v service >/dev/null 2>&1; then
    como_root service docker start || true
  fi
  local _ listo=""
  for _ in $(seq 1 30); do
    if docker_responde; then listo="si"; break; fi
    # Si aún no hay permiso (falta el grupo), basta con que el servicio esté activo.
    if docker_sin_permiso && { ! command -v systemctl >/dev/null 2>&1 || systemctl is-active --quiet docker; }; then
      listo="si"; break
    fi
    sleep 1
  done
  [ -n "$listo" ] || fallo "Docker no arranca. Mira qué pasa con: sudo systemctl status docker"
  HECHO+=("Docker arrancado y activado al encender")
}

hacer_grupo_docker() {
  como_root usermod -aG docker "$YO_USUARIO"
  HECHO+=("«$YO_USUARIO» añadido al grupo docker")
  hacer_activar_grupo
}

hacer_activar_grupo() {
  # La sesión actual no ve el grupo nuevo: se sigue dentro del grupo docker con «sg».
  [ "$(id -u)" -eq 0 ] && return 0
  id -nG | tr ' ' '\n' | grep -qx docker && return 0
  if [ "${SABUESO_EN_GRUPO:-0}" != "1" ] && command -v sg >/dev/null 2>&1; then
    export SABUESO_EN_GRUPO=1 SABUESO_HECHO="${HECHO[*]+$(printf '%s|' "${HECHO[@]}")}"
    info "Continuando la instalación con el permiso nuevo…"
    exec sg docker -c "$(printf '%q ' bash "$0" instalar "--$MODO" )"
  fi
  fallo "Tu usuario ya tiene permiso, pero esta sesión aún no lo ve.
   Cierra sesión y vuelve a entrar (o reinicia) y ejecuta otra vez: ./sabueso.sh instalar"
}

hacer_instalar_compose() {
  if compose_valido; then bien "Docker Compose $(compose_version) ya está (lo instaló apt)."; return 0; fi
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
  curl -fsSL "$url" -o "$tmp/docker-compose" || fallo "No se pudo descargar Docker Compose. ¿Hay conexión a Internet?"
  curl -fsSL "$url.sha256" -o "$tmp/docker-compose.sha256" || fallo "No se pudo descargar la suma de comprobación de Docker Compose."
  (cd "$tmp" && sha256sum -c --status <(awk '{print $1"  docker-compose"}' docker-compose.sha256)) \
    || fallo "La descarga de Docker Compose está corrupta (la suma SHA-256 no coincide)."
  como_root install -D -m 0755 "$tmp/docker-compose" /usr/local/lib/docker/cli-plugins/docker-compose
  rm -rf "$tmp"
  compose_valido || fallo "Docker Compose sigue sin funcionar: $(docker compose version 2>&1 | tail -n1)"
  HECHO+=("Instalado Docker Compose $(compose_version)")
}

hacer_cambiar_puerto() {
  [ -f config/credenciales.env ] || cp config/credenciales.env.example config/credenciales.env
  if grep -qE '^SABUESO_PUERTO=' config/credenciales.env; then
    sed -i "s/^SABUESO_PUERTO=.*/SABUESO_PUERTO=$PUERTO_NUEVO/" config/credenciales.env
  else
    echo "SABUESO_PUERTO=$PUERTO_NUEVO" >> config/credenciales.env
  fi
  HECHO+=("Puerto de la web cambiado a $PUERTO_NUEVO (el $PUERTO estaba ocupado)")
}

hacer_arreglar_datos() { preparar_datos; HECHO+=("Carpeta data/ pasada a «$YO_USUARIO»"); }

hacer_construir_imagenes() {
  [ -f config/credenciales.env ] || { cp config/credenciales.env.example config/credenciales.env; HECHO+=("Creado config/credenciales.env"); }
  preparar_datos
  entorno_compose
  # shellcheck disable=SC2086
  construir web searxng $HERRAMIENTAS
  HECHO+=("Imágenes de Sabueso construidas")
}

hacer_arrancar_web() {
  entorno_compose
  # shellcheck disable=SC2086
  dc up -d $SERVICIOS
  HECHO+=("Web y buscador local en marcha")
}

# ---------- Orden «instalar» ----------
instalar() {
  MODO="${SABUESO_MODO:-}"
  local a
  for a in "$@"; do
    case "$a" in
      --auto|-y|--automatica) MODO="auto" ;;
      --paso-a-paso|--pasos|-p) MODO="pasos" ;;
      instalar) ;;
      *) fallo "Opción desconocida: $a  (usa --auto o --paso-a-paso)" ;;
    esac
  done

  # Todo lo que sale por pantalla se guarda también en instalacion.log (sin colores).
  if [ "${SABUESO_LOG_ACTIVO:-0}" != "1" ]; then
    export SABUESO_LOG_ACTIVO=1
    { echo; echo "===== $(date '+%F %T') · ./sabueso.sh $*"; } >> "$LOG"
    exec > >(tee >(sed -u 's/\x1b\[[0-9;]*m//g' >> "$LOG")) 2>&1
  fi
  # Lo que se hizo antes de continuar con el permiso nuevo del grupo docker
  if [ -n "${SABUESO_HECHO:-}" ]; then IFS='|' read -r -a HECHO <<<"${SABUESO_HECHO%|}"; unset SABUESO_HECHO; fi

  printf '%sSabueso · instalación%s\n' "$B" "$N"
  detectar
  mostrar_diagnostico
  elegir_modo
  planificar
  if [ "${#BLOQUEOS[@]}" -gt 0 ]; then
    paso "No se puede continuar"
    for a in "${BLOQUEOS[@]}"; do aviso "$a"; done
    echo; echo "No se ha cambiado nada. El detalle queda en $LOG."
    exit 1
  fi
  if [ "$DISCO_GB" -lt "$DISCO_MIN_GB" ]; then
    aviso "Hay poco espacio en disco (${DISCO_GB} GB). La construcción puede fallar."
    if [ "$MODO" = "pasos" ]; then confirmar_paso disco || exit 1; fi
  fi
  mostrar_plan
  if [ "$MODO" = "auto" ] && [ "$NECESITA_ADMIN" = "si" ] && [ "$ADMIN" = "sudo_clave" ]; then
    echo; info "Escribe tu contraseña una vez y el resto se hace solo."
    sudo -v || fallo "Sin permisos de administrador no se puede continuar."
  fi

  local n=1 total="${#ACCIONES[@]}"
  for a in "${ACCIONES[@]}"; do
    paso "[$n/$total] $(describir "$a")"
    if confirmar_paso "$a"; then
      "hacer_$a"
    else
      case "$a" in
        cambiar_puerto) SIN_TOCAR+=("Puerto: se deja el $PUERTO"); PUERTO_NUEVO="" ;;
        arreglar_datos) fallo "Sin ese cambio la web no puede abrir los casos. Puedes hacerlo tú: sudo chown -R $YO_USUARIO data" ;;
        *) fallo "Sabueso necesita este paso. Puedes hacerlo tú y volver a ejecutar ./sabueso.sh instalar" ;;
      esac
    fi
    n=$((n + 1))
  done

  # Si se ejecutó con sudo, que la próxima vez funcione también sin sudo.
  if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] && ! en_grupo "$SUDO_USER" docker; then
    usermod -aG docker "$SUDO_USER" && HECHO+=("«$SUDO_USER» añadido al grupo docker (para no necesitar sudo)")
  fi

  [ "$DK" = "ok" ] || [ "$DK" = "sin_permiso" ] && SIN_TOCAR+=("Docker $DK_TXT")
  [ "$CP" = "ok" ] && SIN_TOCAR+=("Docker Compose $CP_TXT")
  [ -n "$OTROS_DOCKER" ] && SIN_TOCAR+=("$OTROS_DOCKER")
  [ -n "$DATOS" ] && SIN_TOCAR+=("Tus casos (data/sabueso.db)")

  paso "Resumen"
  for a in "${HECHO[@]}"; do bien "$a"; done
  for a in "${SIN_TOCAR[@]+"${SIN_TOCAR[@]}"}"; do info "Sin tocar: $a"; done
  [ -n "$FALLIDAS" ] && aviso "No se construyeron:$FALLIDAS. Reinténtalo con: ./sabueso.sh construir <nombre>"
  echo
  bien "Sabueso listo en ${B}http://127.0.0.1:$(puerto)${N}"
  echo "   Las claves opcionales se configuran en la web, sección «Conexiones»."
  echo "   Registro completo de la instalación: $LOG"
}
