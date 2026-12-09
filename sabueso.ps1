# Sabueso · utilidad de instalación y arranque para Windows (Docker Desktop).
#
#   .\sabueso.bat <orden>                 (lo más fácil: también con doble clic)
#   powershell -ExecutionPolicy Bypass -File .\sabueso.ps1 <orden>
#
# Funciona con Windows PowerShell 5.1 (el que trae Windows) y con PowerShell 7.
# Hace lo mismo que sabueso.sh en Linux, pero sobre Docker Desktop.

$ErrorActionPreference = 'Continue'
Set-Location -LiteralPath $PSScriptRoot
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false } catch { }
$OutputEncoding = New-Object System.Text.UTF8Encoding $false

$COMPOSE_MIN  = [version]'2.24.4'   # «!override» en docker-compose.windows.yml necesita Compose 2.24.4
$DISCO_MIN_GB = 8                   # espacio libre recomendado (las imágenes ocupan unos 3 GB más la caché de construcción)
$WIN_BUILD_MIN = 19044              # Docker Desktop pide Windows 10 21H2 o superior
$HERRAMIENTAS = @('maigret','sherlock','whatsmyname','holehe','ghunt','h8mail','filtraciones','perfiles','buscaweb','phoneinfoga','ignorant','nombre','captura','imagen','empresa','dominio','correos')
# Lo que queda encendido: la web y el buscador local (SearXNG) de la búsqueda por nombre.
# (Se escribe tal cual en cada «Dc up/stop web searxng».)
$DD_DIR = Join-Path $env:ProgramFiles 'Docker\Docker'
$DD_EXE = Join-Path $DD_DIR 'Docker Desktop.exe'
$DD_CLI = Join-Path $DD_DIR 'DockerCli.exe'
$DD_BIN = Join-Path $DD_DIR 'resources\bin'
$URL_DD = 'https://docs.docker.com/desktop/setup/install/windows-install/'
$LOG = Join-Path $PSScriptRoot 'instalacion.log'

# Si Docker Desktop se acaba de instalar, esta ventana aún no tiene docker en el PATH.
if (-not (Get-Command docker -ErrorAction SilentlyContinue) -and (Test-Path (Join-Path $DD_BIN 'docker.exe'))) {
  $env:Path = "$DD_BIN;$env:Path"
}

# ---------- Mensajes ----------
function Paso($t)  { Write-Host ''; Write-Host '==> ' -ForegroundColor Blue -NoNewline; Write-Host $t -ForegroundColor White }
function Bien($t)  { Write-Host ' ✓ ' -ForegroundColor Green -NoNewline; Write-Host $t }
function Info($t)  { Write-Host ' · ' -ForegroundColor DarkGray -NoNewline; Write-Host $t }
function Aviso($t) { Write-Host ' ! ' -ForegroundColor Yellow -NoNewline; Write-Host $t }
function Fallo($t) {
  Write-Host ''; Write-Host " ✗ $t" -ForegroundColor Red
  if ($script:Transcribiendo) { try { Stop-Transcript | Out-Null } catch { } }
  Pausa-SiDobleClic
  exit 1
}
function Pausa-SiDobleClic {
  # Con doble clic en sabueso.bat la ventana se cerraría sin dejar leer nada.
  if ($env:SABUESO_DOBLE_CLIC -eq '1') { Write-Host ''; Read-Host 'Pulsa Intro para cerrar' | Out-Null }
}

# ---------- Docker y Compose ----------
function Hay-Docker { [bool](Get-Command docker -ErrorAction SilentlyContinue) }
function Motor-Docker {  # linux | windows | '' (no responde)
  if (-not (Hay-Docker)) { return '' }
  $o = & docker info --format '{{.OSType}}' 2>$null
  if ($LASTEXITCODE -ne 0) { return '' }
  return "$o".Trim()
}
function Compose-Version {
  if (-not (Hay-Docker)) { return $null }
  $o = & docker compose version --short 2>$null
  if ($LASTEXITCODE -ne 0 -or -not $o) { return $null }
  $v = ("$o".Trim() -replace '^v', '') -replace '[-+].*$', ''
  try { return [version]$v } catch { return $null }
}
function Compose-Valido { $v = Compose-Version; return ($v -and $v -ge $COMPOSE_MIN) }

function Requiere-Docker {  # comprobación ligera para las órdenes del día a día
  if (-not (Hay-Docker)) { Fallo 'Docker Desktop no está instalado. Ejecuta primero: .\sabueso.bat instalar' }
  $m = Motor-Docker
  if ($m -eq '') { Fallo 'Docker Desktop no está en marcha. Ábrelo desde el menú Inicio, espera a que diga «Engine running» y repite.' }
  if ($m -ne 'linux') { Fallo 'Docker Desktop está en modo «contenedores de Windows». Cámbialo: icono de la ballena → «Switch to Linux containers…».' }
  if (-not (Compose-Valido)) { Fallo "Falta Docker Compose $COMPOSE_MIN o superior. Actualiza Docker Desktop (o ejecuta: .\sabueso.bat instalar)." }
}

# ---------- Sabueso ----------
function Valor-Config($clave) {
  if (-not (Test-Path 'config\credenciales.env')) { return $null }
  $l = Get-Content 'config\credenciales.env' | Where-Object { $_ -match "^\s*$clave=" } | Select-Object -Last 1
  if (-not $l) { return $null }
  return ($l -replace "^\s*$clave=", '').Trim()
}
function Puerto { $p = Valor-Config 'SABUESO_PUERTO'; if ($p) { return $p } else { return '8000' } }

function Zona-Iana {  # la hora local de Windows, en el formato que entiende Linux
  $tz = [TimeZoneInfo]::Local
  try { $iana = $null; if ([TimeZoneInfo]::TryConvertWindowsIdToIanaId($tz.Id, [ref]$iana)) { return $iana } } catch { }
  $mapa = @{
    'Romance Standard Time' = 'Europe/Madrid'; 'W. Europe Standard Time' = 'Europe/Berlin'
    'Central European Standard Time' = 'Europe/Warsaw'; 'Central Europe Standard Time' = 'Europe/Budapest'
    'GMT Standard Time' = 'Europe/London'; 'Greenwich Standard Time' = 'Atlantic/Reykjavik'
    'E. Europe Standard Time' = 'Europe/Chisinau'; 'GTB Standard Time' = 'Europe/Bucharest'
    'Morocco Standard Time' = 'Africa/Casablanca'; 'UTC' = 'UTC'
    'Central Standard Time (Mexico)' = 'America/Mexico_City'; 'SA Pacific Standard Time' = 'America/Bogota'
    'Argentina Standard Time' = 'America/Argentina/Buenos_Aires'; 'Pacific SA Standard Time' = 'America/Santiago'
    'SA Western Standard Time' = 'America/La_Paz'; 'Venezuela Standard Time' = 'America/Caracas'
    'E. South America Standard Time' = 'America/Sao_Paulo'; 'Central America Standard Time' = 'America/Guatemala'
    'Paraguay Standard Time' = 'America/Asuncion'; 'Montevideo Standard Time' = 'America/Montevideo'
    'Cuba Standard Time' = 'America/Havana'; 'Eastern Standard Time' = 'America/New_York'
    'Central Standard Time' = 'America/Chicago'; 'Mountain Standard Time' = 'America/Denver'
    'Pacific Standard Time' = 'America/Los_Angeles'
  }
  if ($mapa.ContainsKey($tz.Id)) { return $mapa[$tz.Id] }
  # Último recurso: desfase fijo (sin cambio de horario). En POSIX el signo va al revés.
  $o = $tz.BaseUtcOffset
  $signo = if ($o -lt [TimeSpan]::Zero) { '+' } else { '-' }
  return ('UTC{0}{1:00}:{2:00}' -f $signo, [math]::Abs($o.Hours), [math]::Abs($o.Minutes))
}

function Entorno-Compose {
  if (-not (Valor-Config 'SABUESO_TZ')) { $env:SABUESO_TZ = Zona-Iana }
  & docker volume inspect sabueso_ghunt *> $null
  if ($LASTEXITCODE -ne 0) { & docker volume create sabueso_ghunt *> $null }
}
function Preparar-Datos { if (-not (Test-Path 'data')) { New-Item -ItemType Directory 'data' | Out-Null } }

function Args-Dc {
  $a = @('compose', '-f', 'docker-compose.yml', '-f', 'docker-compose.windows.yml')
  if (Test-Path 'config\credenciales.env') { $a += @('--env-file', 'config/credenciales.env') }
  return $a
}
function Dc { $a = Args-Dc; & docker @a @args }

$script:Fallidas = @()
function Construir([string[]]$imagenes, [switch]$Pull) {  # sigue aunque falle una herramienta
  $script:Fallidas = @()
  foreach ($img in $imagenes) {
    if ($img -eq 'searxng') {  # el buscador local no se construye: se descarga ya hecho
      Paso 'Descargando el buscador local (SearXNG)'
      Dc pull searxng
      if ($LASTEXITCODE -eq 0) { Bien 'searxng listo.' }
      else { Aviso 'No se pudo descargar SearXNG: la búsqueda por nombre no funcionará.'; $script:Fallidas += 'searxng' }
      continue
    }
    Paso "Construyendo $img"
    if ($Pull) { Dc --profile herramientas build --pull $img } else { Dc --profile herramientas build $img }
    if ($LASTEXITCODE -eq 0) { Bien "$img lista." }
    else {
      if ($img -eq 'web') { Fallo 'No se pudo construir la web. Revisa el mensaje de arriba.' }
      Aviso "No se pudo construir ${img}: esa herramienta no estará disponible."
      $script:Fallidas += $img
    }
  }
}

function Abrir-Web { Start-Process "http://127.0.0.1:$(Puerto)" }

# ---------- Detección ----------
function Puerto-Ocupado([int]$p) {
  if (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue)
  }
  try { $c = New-Object System.Net.Sockets.TcpClient; $c.Connect('127.0.0.1', $p); $c.Close(); return $true } catch { return $false }
}

function Saltos-Crlf {  # ¿Git ha convertido los archivos de Linux a saltos de línea de Windows?
  $muestras = @('docker-compose.yml', 'web\Dockerfile', 'tools\common\sabueso_out.py')
  foreach ($f in $muestras) {
    if ((Test-Path $f) -and ([IO.File]::ReadAllText((Resolve-Path $f).Path) -match "`r`n")) { return $true }
  }
  return $false
}

function Detectar {
  $os = Get-CimInstance Win32_OperatingSystem
  $script:SO_NOMBRE = "$($os.Caption) (compilación $($os.BuildNumber), $env:PROCESSOR_ARCHITECTURE)"
  $script:SO_BUILD = [int]$os.BuildNumber
  $script:ES_ADMIN = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  $script:WINGET = [bool](Get-Command winget -ErrorAction SilentlyContinue)

  # Virtualización (Docker Desktop la necesita activada en la BIOS/UEFI)
  $script:VIRT = 'si'
  try {
    $cs = Get-CimInstance Win32_ComputerSystem
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    if (-not $cs.HypervisorPresent -and -not $cpu.VirtualizationFirmwareEnabled) { $script:VIRT = 'no' }
  } catch { $script:VIRT = '?' }

  # WSL 2 (lo usa Docker Desktop por debajo)
  $script:WSL = 'falta'
  if (Get-Command wsl.exe -ErrorAction SilentlyContinue) {
    & wsl.exe --version *> $null
    if ($LASTEXITCODE -eq 0) { $script:WSL = 'ok' }
  }

  # Docker Desktop
  $script:DK = 'falta'; $script:DK_TXT = 'no instalado'
  if ((Hay-Docker) -or (Test-Path $DD_EXE)) {
    $script:DK_TXT = 'Docker Desktop'
    if (Hay-Docker) {
      $v = & docker version --format '{{.Client.Version}}' 2>$null
      if ($v) { $script:DK_TXT = "Docker $("$v".Trim())" }
    }
    switch (Motor-Docker) {
      'linux'   { $script:DK = 'ok' }
      'windows' { $script:DK = 'windows' }
      default   { $script:DK = 'parado' }
    }
  }

  # Compose (viene con Docker Desktop)
  $script:CP = 'falta'; $script:CP_TXT = 'no disponible'
  if ($script:DK -eq 'ok') {
    $v = Compose-Version
    if ($v) { $script:CP_TXT = "$v"; if ($v -ge $COMPOSE_MIN) { $script:CP = 'ok' } else { $script:CP = 'viejo' } }
  }

  # Puerto
  $script:PUERTO = [int](Puerto); $script:PUERTO_NUEVO = $null; $script:WEB_EN_MARCHA = $false
  if ($script:DK -eq 'ok') { $script:WEB_EN_MARCHA = [bool]((& docker ps --format '{{.Names}}' 2>$null) -contains 'sabueso-web') }
  if (-not $script:WEB_EN_MARCHA -and (Puerto-Ocupado $script:PUERTO)) {
    foreach ($p in ($script:PUERTO + 1)..($script:PUERTO + 20)) { if (-not (Puerto-Ocupado $p)) { $script:PUERTO_NUEVO = $p; break } }
  }

  # Disco (Docker Desktop guarda las imágenes en %LOCALAPPDATA%\Docker)
  $unidad = (Split-Path -Qualifier $env:LOCALAPPDATA).TrimEnd(':')
  $script:DISCO_GB = [int][math]::Floor((Get-PSDrive $unidad).Free / 1GB)

  # Conexión a Docker Hub (responde 401 sin credenciales: eso ya cuenta como conectado)
  $script:RED = 'no'
  try { Invoke-WebRequest 'https://registry-1.docker.io/v2/' -UseBasicParsing -TimeoutSec 10 | Out-Null; $script:RED = 'si' }
  catch { if ($_.Exception.Response) { $script:RED = 'si' } }

  # Sabueso ya instalado
  $script:IMAGENES = 0
  if ($script:DK -eq 'ok') { $script:IMAGENES = @(& docker images -q 'sabueso/*' 2>$null | Sort-Object -Unique).Count }
  $script:DATOS = $null
  if ((Test-Path 'data\sabueso.db') -and (Get-Item 'data\sabueso.db').Length -gt 0) {
    $script:DATOS = '{0:N1} MB' -f ((Get-Item 'data\sabueso.db').Length / 1MB)
  }
  $script:CONFIG = Test-Path 'config\credenciales.env'
  $script:CRLF = Saltos-Crlf
}

# ---------- Diagnóstico y plan ----------
function Linea($nombre, $estado, $texto) {
  Write-Host ('  {0,-22} ' -f $nombre) -NoNewline
  switch ($estado) {
    'ok'      { Write-Host "✓ $texto" -ForegroundColor Green }
    'cambia'  { Write-Host "→ $texto" -ForegroundColor Yellow }
    'bloquea' { Write-Host "✗ $texto" -ForegroundColor Red }
    default   { Write-Host "· $texto" -ForegroundColor DarkGray }
  }
}

function Mostrar-Diagnostico {
  Paso 'Revisión del equipo'
  if ($SO_BUILD -lt $WIN_BUILD_MIN) { Linea 'Sistema' 'bloquea' "$SO_NOMBRE · Docker Desktop necesita Windows 10 21H2 o superior" }
  else { Linea 'Sistema' 'info' $SO_NOMBRE }
  if ($VIRT -eq 'no') { Linea 'Virtualización' 'bloquea' 'desactivada: actívala en la BIOS/UEFI (Intel VT-x o AMD-V)' }
  switch ($DK) {
    'ok'      { Linea 'Docker Desktop' 'ok' "$DK_TXT · se deja tal cual" }
    'parado'  { Linea 'Docker Desktop' 'cambia' "$DK_TXT · está parado: se abrirá" }
    'windows' { Linea 'Docker Desktop' 'cambia' "$DK_TXT · en modo contenedores de Windows: se pasará a Linux" }
    'falta'   {
      if ($WSL -ne 'ok') { Linea 'WSL 2' 'cambia' 'no instalado: se instalará (pedirá reiniciar)' }
      if ($WINGET) { Linea 'Docker Desktop' 'cambia' 'no instalado: se instalará con winget' }
      else { Linea 'Docker Desktop' 'bloquea' 'no instalado y no hay winget para instalarlo solo' }
    }
  }
  switch ($CP) {
    'ok'    { Linea 'Docker Compose' 'ok' "$CP_TXT · sirve" }
    'viejo' { Linea 'Docker Compose' 'cambia' "$CP_TXT es antiguo: se actualizará Docker Desktop" }
    default { Linea 'Docker Compose' 'info' 'viene con Docker Desktop: se comprobará al arrancarlo' }
  }
  if ($WEB_EN_MARCHA) { Linea 'Puerto' 'ok' "$PUERTO (lo usa Sabueso)" }
  elseif ($PUERTO_NUEVO) { Linea 'Puerto' 'cambia' "$PUERTO ocupado por otro programa: se usará $PUERTO_NUEVO" }
  else { Linea 'Puerto' 'ok' "$PUERTO libre" }
  if ($DISCO_GB -lt $DISCO_MIN_GB) { Linea 'Espacio en disco' 'bloquea' "$DISCO_GB GB libres (se recomiendan $DISCO_MIN_GB GB)" }
  else { Linea 'Espacio en disco' 'ok' "$DISCO_GB GB libres" }
  if ($RED -eq 'si') { Linea 'Internet' 'ok' 'Docker Hub accesible' } else { Linea 'Internet' 'bloquea' 'sin conexión con Docker Hub' }
  if ($CRLF) { Linea 'Saltos de línea' 'cambia' 'Git los pasó a formato Windows: se devolverán a formato Linux' }
  $hay = @()
  if ($IMAGENES -gt 0) { $hay += "$IMAGENES imágenes" }
  if ($DATOS) { $hay += "casos ($DATOS)" }
  if ($CONFIG) { $hay += 'configuración' }
  if ($hay.Count) { Linea 'Sabueso' 'ok' "ya instalado ($($hay -join ', ')) · se conserva" }
  else { Linea 'Sabueso' 'info' 'instalación nueva' }
}

function Planificar {
  $script:ACCIONES = @(); $script:BLOQUEOS = @(); $script:REINICIO = $false
  if ($SO_BUILD -lt $WIN_BUILD_MIN) { $script:BLOQUEOS += 'Docker Desktop necesita Windows 10 21H2 (compilación 19044) o Windows 11. Actualiza Windows y repite.' }
  if ($VIRT -eq 'no' -and $DK -ne 'ok') { $script:BLOQUEOS += 'La virtualización está desactivada. Actívala en la BIOS/UEFI del equipo (Intel VT-x o AMD-V) y repite.' }
  switch ($DK) {
    'falta' {
      if (-not $WINGET) { $script:BLOQUEOS += "No está winget para instalar Docker Desktop. Instálalo a mano desde $URL_DD y repite." }
      else {
        if ($WSL -ne 'ok') { $script:ACCIONES += 'instalar_wsl' }
        $script:ACCIONES += @('instalar_docker', 'arrancar_docker')
      }
    }
    'parado'  { $script:ACCIONES += 'arrancar_docker' }
    'windows' { $script:ACCIONES += 'motor_linux' }
  }
  if ($CP -eq 'viejo') {
    if ($WINGET) { $script:ACCIONES += 'actualizar_docker' }
    else { $script:BLOQUEOS += "Tu Docker Compose ($CP_TXT) es antiguo. Actualiza Docker Desktop desde $URL_DD y repite." }
  }
  if ($CRLF) { $script:ACCIONES += 'arreglar_saltos' }
  if ($PUERTO_NUEVO) { $script:ACCIONES += 'cambiar_puerto' }
  elseif (-not $WEB_EN_MARCHA -and (Puerto-Ocupado $PUERTO)) {
    $script:BLOQUEOS += "El puerto $PUERTO y los 20 siguientes están ocupados. Pon uno libre en config\credenciales.env (SABUESO_PUERTO)."
  }
  if ($RED -ne 'si') { $script:BLOQUEOS += 'No hay conexión con Docker Hub (registry-1.docker.io). Hace falta Internet para descargar las imágenes.' }
  $script:ACCIONES += @('construir_imagenes', 'arrancar_web')
}

function Describir($a) {
  switch ($a) {
    'instalar_wsl'       { 'Instalar WSL 2 (el subsistema de Linux que usa Docker Desktop)' }
    'instalar_docker'    { 'Instalar Docker Desktop con winget (paquete oficial Docker.DockerDesktop)' }
    'actualizar_docker'  { 'Actualizar Docker Desktop con winget' }
    'arrancar_docker'    { 'Abrir Docker Desktop y esperar a que esté listo' }
    'motor_linux'        { 'Pasar Docker Desktop a contenedores de Linux' }
    'arreglar_saltos'    { 'Devolver los archivos de Sabueso a saltos de línea de Linux' }
    'cambiar_puerto'     { "Cambiar el puerto de la web a $PUERTO_NUEVO en config\credenciales.env" }
    'construir_imagenes' { $t = 'Construir las 18 imágenes de Sabueso y descargar el buscador SearXNG'; if ($IMAGENES -gt 0) { $t += ' (las existentes se actualizan)' }; $t }
    'arrancar_web'       { $p = if ($PUERTO_NUEVO) { $PUERTO_NUEVO } else { $PUERTO }; "Arrancar la web en http://127.0.0.1:$p y abrirla en el navegador" }
  }
}
function Nota-Sensible($a) {
  switch ($a) {
    'instalar_wsl'      { 'Pide permiso de administrador (ventana de Windows). Después hay que REINICIAR el equipo y volver a ejecutar la instalación.' }
    'instalar_docker'   { 'Pide permiso de administrador. Docker Desktop es gratis para uso personal, educativo y empresas pequeñas (menos de 250 empleados y 10 M$ de facturación).' }
    'actualizar_docker' { 'Pide permiso de administrador. Docker Desktop se cerrará y se volverá a abrir.' }
    'arreglar_saltos'   { 'Solo cambia el final de línea de los archivos del proyecto; no toca tus casos ni tu configuración.' }
  }
}

function Mostrar-Plan {
  Paso 'Qué se va a hacer'
  $n = 1
  foreach ($a in $ACCIONES) { Write-Host ('  {0}. {1}' -f $n, (Describir $a)); $n++ }
  if ($ACCIONES -contains 'instalar_docker' -or $ACCIONES -contains 'instalar_wsl') {
    Info 'Windows te pedirá permiso de administrador para instalar.'
  }
  Info 'Nunca se borran tus casos (data\) ni tu configuración (config\credenciales.env).'
}

function Elegir-Modo {
  if ($script:MODO) { return }
  if ([Console]::IsInputRedirected) { $script:MODO = 'auto'; return }
  Paso '¿Cómo quieres instalar?'
  Write-Host '  1) Automática   (recomendada) hace todo lo de arriba sin preguntar nada más'
  Write-Host '  2) Paso a paso  te pregunta antes de cada cambio'
  Write-Host '  3) Cancelar'
  $r = Read-Host 'Elige [1]'
  if (-not $r) { $r = '1' }
  switch -Regex ($r) {
    '^(1|a)' { $script:MODO = 'auto' }
    '^(2|p)' { $script:MODO = 'pasos' }
    default  { Write-Host 'Instalación cancelada. No se ha cambiado nada.'; Pausa-SiDobleClic; exit 0 }
  }
}

function Confirmar-Paso($a) {
  if ($script:MODO -eq 'auto') { return $true }
  $nota = Nota-Sensible $a
  if ($nota) { Info $nota }
  $r = Read-Host '   ¿Lo hago? [S/n]'
  return -not ($r -match '^(n|no)$')
}

# ---------- Acciones ----------
function Esperar-Docker([int]$segundos = 240) {
  $fin = (Get-Date).AddSeconds($segundos)
  Write-Host '   Esperando a Docker Desktop' -NoNewline
  while ((Get-Date) -lt $fin) {
    if ((Motor-Docker) -ne '') { Write-Host ''; return $true }
    Write-Host '.' -NoNewline; Start-Sleep -Seconds 3
  }
  Write-Host ''; return $false
}

function Hacer-instalar_wsl {
  $p = Start-Process wsl.exe -ArgumentList '--install', '--no-distribution' -Verb RunAs -Wait -PassThru
  if ($p.ExitCode -ne 0) { Fallo "No se pudo instalar WSL (código $($p.ExitCode)). Prueba en una terminal de administrador: wsl --install --no-distribution" }
  $script:HECHO += 'Instalado WSL 2'
  $script:REINICIO = $true
}

function Hacer-instalar_docker {
  & winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements
  if ($LASTEXITCODE -ne 0 -and -not (Test-Path $DD_EXE)) { Fallo "No se pudo instalar Docker Desktop con winget. Instálalo a mano desde $URL_DD y repite." }
  if (Test-Path (Join-Path $DD_BIN 'docker.exe')) { $env:Path = "$DD_BIN;$env:Path" }
  $script:HECHO += 'Instalado Docker Desktop'
  if ($script:REINICIO) {
    Paso 'Hace falta reiniciar'
    Bien 'WSL 2 y Docker Desktop están instalados.'
    Write-Host '   Reinicia el equipo, abre Docker Desktop, acepta sus condiciones y vuelve a ejecutar:'
    Write-Host '      .\sabueso.bat instalar' -ForegroundColor White
    Pausa-SiDobleClic
    exit 0
  }
}

function Hacer-actualizar_docker {
  & winget upgrade -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements
  if (-not (Esperar-Docker)) { Fallo 'Docker Desktop no ha vuelto a arrancar. Ábrelo desde el menú Inicio y repite.' }
  if (-not (Compose-Valido)) { Fallo "Docker Compose sigue siendo antiguo ($(Compose-Version)). Actualiza Docker Desktop desde $URL_DD." }
  $script:HECHO += "Docker Desktop actualizado (Compose $(Compose-Version))"
}

function Hacer-arrancar_docker {
  if (-not (Test-Path $DD_EXE)) { Fallo "No encuentro Docker Desktop en $DD_DIR. Ábrelo desde el menú Inicio y repite." }
  Start-Process $DD_EXE
  Info 'La primera vez Docker Desktop enseña sus condiciones de uso: acéptalas en su ventana (no hace falta crear cuenta).'
  if (-not (Esperar-Docker)) {
    Fallo 'Docker Desktop no termina de arrancar. Ábrelo, acepta sus condiciones, espera a que diga «Engine running» y vuelve a ejecutar: .\sabueso.bat instalar
   Si acaba de instalarse, puede que haga falta cerrar sesión o reiniciar el equipo.'
  }
  if ((Motor-Docker) -eq 'windows') { Hacer-motor_linux; return }
  if (-not (Compose-Valido)) { Fallo "Docker Compose $(Compose-Version) es antiguo. Actualiza Docker Desktop y repite." }
  $script:HECHO += 'Docker Desktop en marcha'
}

function Hacer-motor_linux {
  if (-not (Test-Path $DD_CLI)) { Fallo 'Cámbialo tú: icono de la ballena → «Switch to Linux containers…», y repite.' }
  & $DD_CLI -SwitchLinuxEngine
  $fin = (Get-Date).AddSeconds(120)
  while ((Get-Date) -lt $fin -and (Motor-Docker) -ne 'linux') { Start-Sleep -Seconds 3 }
  if ((Motor-Docker) -ne 'linux') { Fallo 'Docker Desktop no ha cambiado a contenedores de Linux. Hazlo desde el icono de la ballena y repite.' }
  $script:HECHO += 'Docker Desktop pasado a contenedores de Linux'
}

function Hacer-arreglar_saltos {
  $n = 0
  $archivos = Get-ChildItem -Recurse -File -Path 'docker-compose*.yml', 'web', 'tools', 'config', 'scripts', 'searxng', 'sabueso.sh' -ErrorAction SilentlyContinue |
    Where-Object { $_.Extension -notin '.ttf', '.png', '.jpg', '.ico', '.woff', '.woff2', '.ps1', '.bat', '.cmd' }
  foreach ($f in $archivos) {
    $t = [IO.File]::ReadAllText($f.FullName)
    if ($t -match "`r`n") { [IO.File]::WriteAllText($f.FullName, ($t -replace "`r`n", "`n"), (New-Object System.Text.UTF8Encoding $false)); $n++ }
  }
  $script:HECHO += "Saltos de línea corregidos en $n archivos"
  Info 'Para que no vuelva a pasar al actualizar: git config core.autocrlf input'
}

function Hacer-cambiar_puerto {
  if (-not (Test-Path 'config\credenciales.env')) { Copy-Item 'config\credenciales.env.example' 'config\credenciales.env' }
  $l = @(Get-Content 'config\credenciales.env')
  if ($l -match '^SABUESO_PUERTO=') { $l = $l -replace '^SABUESO_PUERTO=.*', "SABUESO_PUERTO=$PUERTO_NUEVO" }
  else { $l += "SABUESO_PUERTO=$PUERTO_NUEVO" }
  [IO.File]::WriteAllLines((Join-Path $PSScriptRoot 'config\credenciales.env'), [string[]]$l)
  $script:HECHO += "Puerto de la web cambiado a $PUERTO_NUEVO (el $PUERTO estaba ocupado)"
}

function Hacer-construir_imagenes {
  if (-not (Test-Path 'config\credenciales.env')) {
    Copy-Item 'config\credenciales.env.example' 'config\credenciales.env'; $script:HECHO += 'Creado config\credenciales.env'
  }
  Preparar-Datos; Entorno-Compose
  Construir (@('web', 'searxng') + $HERRAMIENTAS)
  $script:HECHO += 'Imágenes de Sabueso construidas'
}

function Hacer-arrancar_web {
  Entorno-Compose
  Dc up -d web searxng
  if ($LASTEXITCODE -ne 0) { Fallo 'No se pudo arrancar la web. Revisa el mensaje de arriba.' }
  $script:HECHO += 'Web y buscador local en marcha'
}

# ---------- Orden «instalar» ----------
function Instalar([string[]]$opciones) {
  $script:MODO = $env:SABUESO_MODO
  $script:HECHO = @(); $script:SIN_TOCAR = @()
  foreach ($o in $opciones) {
    switch -Regex ($o) {
      '^(--?auto|-y|--?automatica)$'       { $script:MODO = 'auto' }
      '^(--?paso-?a-?paso|--?pasos|-p)$'  { $script:MODO = 'pasos' }
      default { Fallo "Opción desconocida: $o  (usa --auto o --paso-a-paso)" }
    }
  }
  try { Start-Transcript -Path $LOG -Append | Out-Null; $script:Transcribiendo = $true } catch { }

  Write-Host 'Sabueso · instalación (Windows)' -ForegroundColor White
  Detectar
  Mostrar-Diagnostico
  Elegir-Modo
  Planificar
  if ($BLOQUEOS.Count) {
    Paso 'No se puede continuar'
    foreach ($b in $BLOQUEOS) { Aviso $b }
    Write-Host ''; Write-Host "No se ha cambiado nada. El detalle queda en $LOG."
    if ($script:Transcribiendo) { Stop-Transcript | Out-Null }
    Pausa-SiDobleClic; exit 1
  }
  if ($DISCO_GB -lt $DISCO_MIN_GB) {
    Aviso "Hay poco espacio en disco ($DISCO_GB GB). La construcción puede fallar."
    if ($script:MODO -eq 'pasos' -and -not (Confirmar-Paso 'disco')) { exit 1 }
  }
  Mostrar-Plan

  $n = 1; $total = $ACCIONES.Count
  foreach ($a in $ACCIONES) {
    Paso "[$n/$total] $(Describir $a)"
    if (Confirmar-Paso $a) { & "Hacer-$a" }
    elseif ($a -eq 'cambiar_puerto') { $script:SIN_TOCAR += "Puerto: se deja el $PUERTO"; $script:PUERTO_NUEVO = $null }
    elseif ($a -eq 'arreglar_saltos') { $script:SIN_TOCAR += 'Saltos de línea (puede que alguna herramienta no se construya)' }
    else { Fallo 'Sabueso necesita este paso. Puedes hacerlo tú y volver a ejecutar .\sabueso.bat instalar' }
    $n++
  }

  if ($DK -eq 'ok') { $script:SIN_TOCAR += "$DK_TXT" }
  if ($CP -eq 'ok') { $script:SIN_TOCAR += "Docker Compose $CP_TXT" }
  if ($DATOS) { $script:SIN_TOCAR += 'Tus casos (data\sabueso.db)' }

  Paso 'Resumen'
  foreach ($h in $script:HECHO) { Bien $h }
  foreach ($s in $script:SIN_TOCAR) { Info "Sin tocar: $s" }
  if ($script:Fallidas.Count) { Aviso "No se construyeron: $($script:Fallidas -join ', '). Reinténtalo con: .\sabueso.bat construir <nombre>" }
  Write-Host ''
  Bien "Sabueso listo en http://127.0.0.1:$(Puerto)"
  Write-Host '   Las claves opcionales se configuran en la web, sección «Conexiones».'
  Write-Host '   La web arranca sola cuando se abre Docker Desktop (Ajustes → General → «Start Docker Desktop when you sign in»).'
  Write-Host "   Registro completo de la instalación: $LOG"
  if ($script:Transcribiendo) { Stop-Transcript | Out-Null }
  Abrir-Web
  Pausa-SiDobleClic
}

function Arrancar {
  Requiere-Docker; Preparar-Datos; Entorno-Compose
  Dc up -d web searxng
  if ($LASTEXITCODE -eq 0) { Bien "Sabueso en marcha: http://127.0.0.1:$(Puerto)"; Abrir-Web } else { Fallo 'No se pudo arrancar la web.' }
}

# ---------- Órdenes ----------
$orden = if ($args.Count) { "$($args[0])" } else { 'ayuda' }
$resto = @($args | Select-Object -Skip 1)

switch ($orden) {
  'instalar' { Instalar $resto }
  'comprobar' {
    Detectar; Mostrar-Diagnostico
    Write-Host ''; Info 'No se ha cambiado nada. Para instalar o arreglar lo marcado con →: .\sabueso.bat instalar'
    Pausa-SiDobleClic
  }
  'construir' {  # reconstruye las imágenes (también actualiza las herramientas)
    Requiere-Docker; Preparar-Datos; Entorno-Compose
    $lista = if ($resto.Count) { $resto } else { @('web', 'searxng') + $HERRAMIENTAS }
    Construir $lista -Pull
    if ($script:Fallidas.Count) { Fallo "No se construyeron: $($script:Fallidas -join ', ')" }
  }
  'arrancar' { Arrancar }
  'inicio' {  # doble clic en sabueso.bat: arranca si ya está instalado; si no, instala
    if ((Test-Path $DD_EXE) -and (Motor-Docker) -eq '') {
      Info 'Abriendo Docker Desktop…'; Start-Process $DD_EXE; Esperar-Docker | Out-Null
    }
    $lista = $false
    if ((Motor-Docker) -eq 'linux' -and (Compose-Valido)) { $lista = [bool](& docker images -q 'sabueso/web' 2>$null) }
    if ($lista) { Arrancar; Info 'Puedes cerrar esta ventana: la web sigue funcionando.'; Pausa-SiDobleClic }
    else { Instalar @() }
  }
  'parar'     { Requiere-Docker; Entorno-Compose; Dc stop web searxng }
  'reiniciar' { Requiere-Docker; Preparar-Datos; Entorno-Compose; Dc up -d --force-recreate web searxng }
  'registro'  { Requiere-Docker; Entorno-Compose; Dc logs -f --tail 100 web }
  'ghunt-login' {
    Requiere-Docker; Entorno-Compose
    Write-Host @'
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
'@
    $seguro = Read-Host 'Texto de GHunt Companion' -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($seguro)
    try { $dato = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    $a = Args-Dc
    $dato | & docker @a run --rm -T ghunt login
  }
  'espacio' {
    Requiere-Docker
    & docker images 'sabueso/*' --format 'table {{.Repository}}\t{{.Size}}'
    Write-Host ''; & docker system df
  }
  'limpiar' {  # borra contenedores huérfanos y capas de compilación sobrantes
    Requiere-Docker
    $ids = @(& docker ps -aq --filter label=sabueso.ejecucion)
    if ($ids.Count) { & docker rm -f @ids | Out-Null }
    & docker image prune -f; & docker builder prune -f
  }
  'desinstalar' {
    Requiere-Docker; Entorno-Compose
    $r = Read-Host 'Esto borra las imágenes de Sabueso, la sesión de GHunt y la carpeta data\ (todos los casos). ¿Seguro? [escribe SI]'
    if ($r -cne 'SI') { exit 1 }
    Dc --profile herramientas down --rmi all
    & docker volume rm sabueso_ghunt *> $null
    if (Test-Path 'data') { Remove-Item -Recurse -Force 'data' }
    Bien 'Sabueso desinstalado. Docker Desktop se queda instalado.'
  }
  default {
    Write-Host @'
Sabueso · órdenes disponibles (Windows)
  .\sabueso.bat instalar      Primera vez: revisa el equipo, instala lo que falte y arranca la web
                              (--auto: sin preguntas · --paso-a-paso: pregunta cada cambio)
  .\sabueso.bat comprobar     Revisa Docker Desktop, Compose, puerto, disco e Internet sin cambiar nada
  .\sabueso.bat arrancar      Arranca la web y el buscador local, y abre la web en el navegador
  .\sabueso.bat parar         Para la web y el buscador
  .\sabueso.bat reiniciar     Reinicia la web (tras cambiar config\credenciales.env)
  .\sabueso.bat construir     Reconstruye y actualiza las imágenes (o una: construir maigret)
  .\sabueso.bat ghunt-login   Inicia sesión de Google para GHunt (también desde la web: Conexiones)
  .\sabueso.bat registro      Muestra el registro de la web
  .\sabueso.bat espacio       Cuánto ocupa cada imagen
  .\sabueso.bat limpiar       Elimina restos de Docker que ya no se usan
  .\sabueso.bat desinstalar   Lo borra todo (imágenes, sesión de GHunt y casos)
'@
    Pausa-SiDobleClic
  }
}
