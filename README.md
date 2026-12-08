# Sabueso

Herramienta OSINT local para investigar **personas** a partir de su nombre y apellidos, un alias, un correo o un teléfono.
Todo funciona en este equipo: una web en `http://127.0.0.1:8000` y una herramienta por contenedor de Docker,
que solo se enciende mientras busca.

> **Uso legítimo.** Sabueso solo consulta fuentes abiertas. Una coincidencia no prueba que dos cuentas sean de la
> misma persona. La responsabilidad sobre la búsqueda y el uso de los resultados es de quien la realiza.

## Interfaz

<img width="2559" height="1285" alt="image" src="https://github.com/user-attachments/assets/0dd30274-ed8e-40ba-bfe3-7dd44303456e" />


## Arranque rápido

### 1. Instalar

> ¿Usas **Windows**? Salta a [Sabueso en Windows](#sabueso-en-windows).

En **Kali, Debian o Ubuntu** no hace falta instalar nada antes. `./sabueso.sh instalar` primero revisa el equipo y
te enseña qué hay (Docker, Docker Compose, permisos, puerto, espacio en disco, conexión y si Sabueso ya estaba
instalado), qué sirve tal cual y qué va a cambiar. Después eliges el modo:

| Modo | Qué hace |
|---|---|
| **1. Automática** (recomendada) | Lo hace todo de un tirón. Solo te pide la contraseña una vez, al principio, si hace falta. |
| **2. Paso a paso** | Antes de cada cambio te explica qué va a hacer (y si usa `sudo` o es delicado) y te pregunta. |

También puedes elegirlo directamente: `./sabueso.sh instalar --auto` o `./sabueso.sh instalar --paso-a-paso`.
Para ver la revisión sin cambiar nada: `./sabueso.sh comprobar`.

Lo que ya tienes y sirve **no se toca**: si Docker o Docker Compose ya están instalados en una versión válida se dejan
tal cual; si tu Compose es antiguo se añade uno nuevo sin quitar el tuyo; Docker Desktop, Docker sin root o Podman no se
modifican nunca. Tus casos (`data/`) y tu configuración (`config/credenciales.env`) se conservan siempre. Si el puerto
8000 está ocupado, se usa el siguiente libre. Todo queda anotado en `instalacion.log`.

Descarga el proyecto (mejor con `git clone`, que conserva los permisos) y entra en la carpeta. Si lo bajaste como zip
o lo copiaste desde una carpeta compartida, el script pierde el permiso de ejecución: dáselo con `chmod +x`
(con **+**, no con -).

```bash
cd Sabueso                 # o Sabueso-main si lo descargaste como zip
chmod +x sabueso.sh        # dar permiso de ejecución (solo hace falta una vez)
./sabueso.sh instalar      # primera vez: crea config/credenciales.env, construye todo y arranca la web
```

Si `./sabueso.sh` sigue dando «permission denied», ejecútalo con `bash sabueso.sh instalar`: funciona igual sin el
permiso. Si la carpeta está en una carpeta compartida de la máquina virtual (`/media/sf_…`), cópiala antes a tu home.

No hace falta `sudo` para ejecutar `sabueso.sh`: ya lo pide él cuando lo necesita.

La primera instalación tarda varios minutos: descarga y construye 13 imágenes, más el buscador local SearXNG. Si alguna herramienta no se puede
construir, la web arranca igual y al final se indica cuál falló, para reintentarla con `./sabueso.sh construir <nombre>`.

**Otros sistemas** (Fedora, Arch…): instala tú Docker y Docker Compose 2.24 o superior siguiendo
<https://docs.docker.com/engine/install/> y después ejecuta `./sabueso.sh instalar`. En Linux, Docker Desktop y Docker
«rootless» no sirven: Sabueso usa el Docker del sistema (`/var/run/docker.sock`).

Si algo falla, `./sabueso.sh comprobar` revisa el equipo y te dice qué falta, y `instalacion.log` guarda el detalle.

### Sabueso en Windows

Funciona en **Windows 10 (21H2 o posterior) y Windows 11** con [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/).
La web y las herramientas son exactamente las mismas que en Linux; solo cambia el script de instalación, que aquí es
`sabueso.bat` (por dentro, `sabueso.ps1` en PowerShell).

1. Descarga el proyecto: botón verde **Code → Download ZIP** en GitHub y descomprímelo, o `git clone`.
2. Haz **doble clic en `sabueso.bat`**. La primera vez revisa el equipo y te enseña qué hay y qué va a cambiar
   (WSL 2, Docker Desktop, Compose, puerto, espacio en disco, Internet). Eliges modo automático o paso a paso, igual que
   en Linux. Si falta Docker Desktop lo instala con `winget`; Windows te pedirá permiso de administrador.
3. Si se ha instalado WSL 2 o Docker Desktop, **reinicia el equipo**, abre Docker Desktop, acepta sus condiciones
   (no hace falta crear cuenta) y vuelve a hacer doble clic en `sabueso.bat`.
4. Al terminar se abre **http://127.0.0.1:8000** en el navegador. A partir de ahí, el doble clic en `sabueso.bat`
   solo abre Docker Desktop si estaba cerrado, arranca la web y el buscador local (SearXNG) y abre la web.

Las mismas órdenes que en Linux, desde una terminal (PowerShell o CMD) en la carpeta de Sabueso:

```powershell
.\sabueso.bat instalar      # o: instalar --auto / instalar --paso-a-paso
.\sabueso.bat comprobar     # revisa el equipo sin cambiar nada
.\sabueso.bat arrancar      # enciende la web y la abre
.\sabueso.bat parar
.\sabueso.bat               # lista todas las órdenes
```

Diferencias con Linux:

- Necesita **Docker Desktop** en modo *contenedores de Linux* (el normal). Es gratis para uso personal, educativo y
  empresas pequeñas; las grandes necesitan licencia de pago.
- La web arranca sola cuando se abre Docker Desktop. Para que arranque al encender el equipo, activa en Docker Desktop
  *Settings → General → Start Docker Desktop when you sign in*.
- La hora de las búsquedas y del informe se toma de la zona horaria de Windows. Si sale mal, ponla a mano en
  `config\credenciales.env`, por ejemplo `SABUESO_TZ=Europe/Madrid`.
- `sabueso.bat` lanza PowerShell sin cambiar la directiva de ejecución del sistema (`-ExecutionPolicy Bypass` solo
  para ese script).

**Alternativa para quien ya trabaja con Linux dentro de Windows (WSL 2):** abre tu Ubuntu o Kali de WSL, clona el
proyecto dentro de Linux (en `~`, no en `/mnt/c/…`, que es mucho más lento) y usa `./sabueso.sh instalar` como en
cualquier Linux. Necesita systemd activado en WSL (lo está por defecto en las instalaciones nuevas de Ubuntu). No mezcles
las dos formas: si tienes Docker Desktop con la integración de WSL activada, usa `sabueso.bat`.

### 2. Usar

Abre **http://127.0.0.1:8000**. A partir de ahí:

```bash
./sabueso.sh arrancar      # enciende la web
./sabueso.sh parar         # la apaga
./sabueso.sh               # lista todas las órdenes
```

La web arranca sola al encender el equipo (`restart: unless-stopped`) hasta que la pares.

### Conexiones (opcional, desde la web)

Todo lo que necesita una clave o una cuenta se configura en la web, pestaña **Conexiones**, sin tocar la terminal.
Cada clave trae sus pasos para conseguirla y todas son opcionales: lo que no configures simplemente no se usa.
Se guardan solo en este equipo, en `data/ajustes.json` (permisos 600), y la web nunca las muestra completas.

| Herramienta | ¿Necesita algo? |
|---|---|
| Maigret, Sherlock, WhatsMyName, Holehe, Filtraciones, Búsqueda web, PhoneInfoga, Ignorant | Nada. |
| **h8mail** | Claves de fuentes de filtraciones. Viene puesta la clave pública de Leak-Lookup; puedes añadir Hunter.io, EmailRep o Intelligence X (gratuitas) y otras de pago. |
| **Perfiles enlazados** | Nada. Opcional: token de GitHub sin permisos para que no limite las consultas. |
| **GHunt** | Conectar una cuenta de Google: extensión *GHunt Companion* → método 2 (base64) → pegar el texto en Conexiones. Mejor una cuenta secundaria. La sesión se guarda en el volumen `sabueso_ghunt`. |

`config/credenciales.env` solo sirve para el puerto (`SABUESO_PUERTO`) y el paralelismo (`SABUESO_PARALELO`).

## Cómo se usa

1. **Archivo de casos** → crea un caso (p. ej. «Paco Pérez»). Cada caso es una carpeta.
2. **Nueva consulta** → pestaña *Nombre*, *Alias*, *Correo* o *Teléfono*, escribe el dato, marca las herramientas y pulsa **BUSCAR**.

   | Dato | Herramientas |
   |---|---|
   | Nombre | Web general, LinkedIn, Boletines y BORME, Documentos (PDF), Redes sociales. Todas usan el buscador local SearXNG |
   | Alias | Maigret, Sherlock, WhatsMyName |
   | Correo | Holehe (servicios donde está registrado), Filtraciones (brechas, fechas y datos expuestos), Perfiles enlazados (Gravatar, GitHub y alias sugerido), Búsqueda web, h8mail, GHunt |
   | Teléfono | PhoneInfoga (numeración), Búsqueda web (páginas que mencionan el número), Ignorant |
   **Búsqueda por nombre.** Nombre y primer apellido son obligatorios; el segundo apellido, la ciudad, la empresa,
   la profesión y el país son opcionales y sirven para separar a las personas que se llaman igual (si aparecen en la
   misma página que el nombre, la ficha sube de confianza). Se reconocen las variantes habituales: con o sin tildes,
   «Apellidos, Nombre» (como en el BOE), inicial y apellidos, y, si lo marcas, diminutivos (Paco por Francisco).
   Además de las fichas, cada búsqueda trae **búsquedas preparadas** para abrir a mano: Google, Google Imágenes,
   LinkedIn y Facebook con tu sesión, X, TikTok, BOE, BORME, PDF, Google Académico y esquelas.
3. Cada resultado es una **ficha** con: herramienta, lo encontrado, URL de origen, quién lo publicó y nivel de confianza
   (sube cuando varias herramientas coinciden en el mismo sitio).
4. Sella cada ficha como **VÁLIDO** o **DESCARTAR** (vuelve a pulsar para quitar el sello).
5. **Pistas**: si una ficha contiene otro correo, alias o teléfono, aparece **SEGUIR ESTA PISTA**. Si otra herramienta
   encuentra el nombre real de una cuenta, en *Identidades relacionadas* puedes lanzar con él una búsqueda por nombre. Nunca se lanza sola:
   tú decides, y la nueva búsqueda queda enlazada a la ficha de origen.
6. **EXPORTAR INFORME PDF**: portada, resumen, registro de búsquedas, fichas (qué, de dónde, cómo y quién lo publicó)
   y un anexo técnico con los comandos ejecutados.
7. **Borrado**: la ✕ de cada búsqueda, «Borrar este caso por completo» o «Borrar todo el historial».
   El borrado es real: SQLite sobrescribe lo eliminado (`secure_delete`) y se reescribe el archivo (`VACUUM`).
   Los contenedores de cada búsqueda se eliminan al terminar, junto con sus registros.

## Cómo está hecho

```
docker-compose.yml        web + buscador SearXNG + 12 herramientas (perfil "herramientas": no arrancan solas)
searxng/settings.yml      configuración del buscador local (sin puertos abiertos, red interna sabueso_buscador)
sabueso.sh                órdenes de instalación y mantenimiento en Linux (código en scripts/)
sabueso.bat / sabueso.ps1 lo mismo para Windows con Docker Desktop
docker-compose.windows.yml ajustes que sabueso.ps1 añade en Windows (hora local por TZ)
config/                   credenciales.env.example → credenciales.env
data/sabueso.db           todos los casos (SQLite). Borra esta carpeta y no queda nada.
web/                      FastAPI + interfaz sin dependencias + informe PDF (WeasyPrint)
  app/runner.py           lanza cada herramienta en un contenedor efímero
  app/analisis.py         validación, pistas y confianza
tools/<herramienta>/      Dockerfile + run.py que traduce la salida a fichas
tools/common/             contrato común: el contenedor imprime una línea @@SABUESO@@{json}
```

- La web solo escucha en `127.0.0.1`. Para lanzar las herramientas usa el socket de Docker del equipo
  (`/var/run/docker.sock`), lo que equivale a permisos de administrador sobre Docker: no la expongas a la red.
- Maigret se ejecuta con `--no-recursion`, para que no siga por su cuenta otros alias que encuentre.
- Ocupa alrededor de **1,1 GB** en total: todas las imágenes comparten la misma base de Python.
  `./sabueso.sh espacio` lo muestra y `./sabueso.sh limpiar` elimina restos.
- `./sabueso.sh construir` actualiza las herramientas a su última versión (y la base de WhatsMyName).

### Añadir una herramienta

1. Crea `tools/<nombre>/Dockerfile` y `run.py` (copia uno existente) que reciba `<tipo> <valor>` y llame a `emitir()`.
2. Añade el servicio en `docker-compose.yml` y la entrada en `HERRAMIENTAS` de `web/app/runner.py`.
3. `./sabueso.sh construir <nombre>` y `./sabueso.sh reiniciar`.

## Limitaciones conocidas

- **Holehe** e **Ignorant** dependen de que los servicios no limiten las consultas; si repites mucho, verás avisos de
  «límite de consultas». Espera un rato o cambia de IP.
- **PhoneInfoga** está sin mantenimiento por su autor: se usa solo su escáner local (país, tipo, operador, zona).
- **Ignorant**: su comprobación de Instagram dice «sí» a cualquier número. Sabueso prueba también un número de control
  inventado y descarta los servicios que responden «sí» a ambos.
- **Búsqueda web** depende de los buscadores públicos: si se repite mucho, pueden devolver 0 resultados durante un rato.
- **Filtraciones** nunca muestra contraseñas, solo si se filtraron y cómo estaban guardadas.
- **h8mail** solo encuentra lo que permiten las claves configuradas.

## Próximamente

Búsqueda inversa de imagen y EXIF, y un apartado de Empresas (dominio, IP, CIF/BORME, theHarvester).

## Licencias de terceros

Fuentes Special Elite (Apache 2.0) y Courier Prime (OFL) en `web/static/fonts/`. Base de datos de WhatsMyName (CC BY-SA 4.0).
Cada herramienta mantiene su propia licencia.
