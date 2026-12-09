# Sabueso

> 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: LOGO O BANNER DE SABUESO ]]]** 🟥🟥🟥
> Una imagen ancha (por ejemplo 1280×320) con el nombre y la estética de expediente de la web. Opcional, pero queda muy bien arriba del todo.

**Versión 1.0** · Linux (Kali, Debian, Ubuntu) y Windows 10/11 · todo en local, con Docker · licencia AGPL v3

Herramienta OSINT local para investigar **personas** (nombre y apellidos, alias, correo, teléfono o imagen) y
**empresas** (denominación o CIF, y su dominio).
Todo funciona en este equipo: una web en `http://127.0.0.1:8000` y una herramienta por contenedor de Docker,
que solo se enciende mientras busca.

> **Uso legítimo.** Sabueso solo consulta fuentes abiertas. Una coincidencia no prueba que dos cuentas sean de la
> misma persona. La responsabilidad sobre la búsqueda y el uso de los resultados es de quien la realiza.

## Interfaz

<img width="2559" height="1285" alt="Archivo de casos de Sabueso" src="https://github.com/user-attachments/assets/0dd30274-ed8e-40ba-bfe3-7dd44303456e" />

<p align="center">
  <a href="docs/media/sabueso-demo.mp4"><img src="docs/media/sabueso-demo.gif" alt="Demostración de Sabueso: caso, búsqueda, fichas, pistas y grafo" width="100%"></a>
</p>
<p align="center"><sub>Un caso de principio a fin: búsqueda, fichas, pistas y grafo (datos ficticios) · <a href="docs/media/sabueso-demo.mp4">vídeo en alta calidad (MP4)</a></sub></p>

## Índice

- [Arranque rápido](#arranque-rápido): [Linux](#1-instalar) · [Windows](#sabueso-en-windows) · [Usar](#2-usar) · [Conexiones](#conexiones-opcional-desde-la-web)
- [Cómo se usa](#cómo-se-usa): personas, empresas, fichas y evidencias, pistas, [grafo de relaciones](#grafo-de-relaciones), informe PDF
- [Cómo está hecho](#cómo-está-hecho) · [Añadir una herramienta](#añadir-una-herramienta)
- [Limitaciones conocidas](#limitaciones-conocidas) · [Licencia](#licencia) · [Licencias de terceros](#licencias-de-terceros)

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

> 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: TERMINAL DE LINUX CON LA REVISIÓN DEL EQUIPO ]]]** 🟥🟥🟥
> La salida de `./sabueso.sh instalar`: la tabla «Revisión del equipo» con los ✓ y → y la pregunta «¿Cómo quieres instalar?».

Si `./sabueso.sh` sigue dando «permission denied», ejecútalo con `bash sabueso.sh instalar`: funciona igual sin el
permiso. Si la carpeta está en una carpeta compartida de la máquina virtual (`/media/sf_…`), cópiala antes a tu home.

No hace falta `sudo` para ejecutar `sabueso.sh`: ya lo pide él cuando lo necesita.

La primera instalación tarda varios minutos: descarga y construye 18 imágenes, más el buscador local SearXNG
(unos 3 GB; el instalador pide al menos 8 GB libres porque la construcción usa espacio temporal). Si alguna herramienta
no se puede construir, la web arranca igual y al final se indica cuál falló, para reintentarla con `./sabueso.sh construir <nombre>`.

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

> 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: VENTANA DE SABUESO.BAT EN WINDOWS ]]]** 🟥🟥🟥
> La revisión del equipo en Windows (Sistema, WSL 2, Docker Desktop, Compose, puerto, disco, Internet) y la elección de modo.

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
./sabueso.sh arrancar      # enciende la web y el buscador local    (Windows: .\sabueso.bat arrancar)
./sabueso.sh parar         # los apaga                              (Windows: .\sabueso.bat parar)
./sabueso.sh               # lista todas las órdenes                (Windows: .\sabueso.bat ayuda)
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
| **OpenCorporates** | Token gratuito (opcional) para la búsqueda de empresas. |
| **Hunter.io** | La misma clave de h8mail sirve para «Correos y empleados» de un dominio. |

`config/credenciales.env` solo sirve para el puerto (`SABUESO_PUERTO`), el paralelismo (`SABUESO_PARALELO`) y, en
Windows, la zona horaria si la hora sale mal (`SABUESO_TZ`).

> 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: PESTAÑA CONEXIONES ]]]** 🟥🟥🟥
> La pantalla de Conexiones con alguna clave configurada (enmascarada) y GHunt sin conectar, para que se vea que todo se hace desde la web.

## Cómo se usa

1. **Archivo de casos** → crea un caso (p. ej. «Paco Pérez»). Cada caso es una carpeta.
2. **Nueva consulta** → en **Personas**, pestaña *Nombre*, *Alias*, *Correo*, *Teléfono* o *Imagen*; en **Empresas**,
   pestaña *Empresa* o *Dominio*. Escribe el dato, marca las herramientas y pulsa **BUSCAR**. Un caso guarda las dos.

   > 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: FORMULARIO DE NUEVA CONSULTA ]]]** 🟥🟥🟥
   > Personas → pestaña Nombre con los campos opcionales (ciudad, empresa…) y las herramientas marcadas. Si cabe, otra con Empresas → Dominio.

   | Dato | Herramientas |
   |---|---|
   | Nombre | Web general, LinkedIn, Boletines y BORME, Documentos (PDF), Redes sociales. Todas usan el buscador local SearXNG |
   | Alias | Maigret, Sherlock, WhatsMyName |
   | Correo | Holehe (servicios donde está registrado), Filtraciones (brechas, fechas y datos expuestos), Perfiles enlazados (Gravatar, GitHub y alias sugerido), Búsqueda web, h8mail, GHunt |
   | Teléfono | PhoneInfoga (numeración), Búsqueda web (páginas que mencionan el número), Ignorant |
   | Imagen | Metadatos (EXIF), Búsqueda inversa (opcional: Yandex, Bing y TinEye) |
   | Empresa | Registro mercantil (BORME), Directorios y CIF, Redes sociales, Listas de sanciones (UE, ONU, OFAC), OpenCorporates (opcional, con token) |
   | Dominio | Whois / RDAP, DNS y alojamiento, Subdominios (certificados públicos), Correos y empleados (theHarvester, buscador, Hunter.io), Web actual, Histórico (Wayback) |
   **Búsqueda por nombre.** Nombre y primer apellido son obligatorios; el segundo apellido, la ciudad, la empresa,
   la profesión y el país son opcionales y sirven para separar a las personas que se llaman igual (si aparecen en la
   misma página que el nombre, la ficha sube de confianza). Se reconocen las variantes habituales: con o sin tildes,
   «Apellidos, Nombre» (como en el BOE), inicial y apellidos, y, si lo marcas, diminutivos (Paco por Francisco).
   Además de las fichas, cada búsqueda trae **búsquedas preparadas** para abrir a mano: Google, Google Imágenes,
   LinkedIn y Facebook con tu sesión, X, TikTok, BOE, BORME, PDF, Google Académico y esquelas.

   > 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: RESULTADOS DE UNA BÚSQUEDA POR NOMBRE ]]]** 🟥🟥🟥
   > Las fichas (LinkedIn, BORME…) de un nombre de prueba y la caja de búsquedas preparadas. Usa un nombre ficticio o el tuyo.

   **Búsqueda por imagen.** Sube un archivo (JPG, PNG, HEIC, WebP, GIF, TIFF, AVIF o BMP, hasta 25 MB) o pega la URL
   de la imagen. El original se guarda sin tocar en `data/imagenes/<caso>/<sha256>.<ext>`, con su SHA-256, la fecha
   en que entró y de dónde vino; la herramienta vuelve a comprobar el hash antes de analizarla.
   - **Metadatos (EXIF)** se ejecuta **sin red** (`--network none`): la imagen no sale del equipo. Saca la huella
     (SHA-256, MD5 y hash perceptual, que reconoce la misma foto recortada o recomprimida), la cámara y su número de
     serie, las fechas, la ubicación GPS con enlace al mapa, el autor y el copyright, el texto guardado en la imagen,
     los programas de edición y **señales de manipulación** (miniatura interna distinta de la imagen, medidas que no
     cuadran, fechas de modificación, marca FBMD de Facebook) y lo que dice el nombre del archivo (WhatsApp, Telegram,
     capturas…). Si la imagen no tiene metadatos, la ficha lo dice: no es un fallo de la herramienta.
   - **Búsqueda inversa** viene **marcada**; desmárcala si no quieres que la imagen salga a Yandex, Bing y TinEye. Distingue «consultado,
     sin coincidencias» de «no se pudo consultar» (captcha, bloqueo o cambio en la web del buscador).
   - Siempre hay **búsquedas preparadas** para hacerla a mano en Google Lens, Bing, Yandex, TinEye y FotoForensics
     (con URL, la imagen ya va cargada; con archivo, usa «Descargar el original» y arrástrala).
   - No se usa reconocimiento facial (PimEyes, FaceCheck…): trata datos biométricos.

   > 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: FICHA DE METADATOS DE UNA IMAGEN ]]]** 🟥🟥🟥
   > Una foto tuya de prueba con GPS: la ficha con cámara, fechas, el enlace al mapa y alguna señal de manipulación.

   **Búsqueda de empresas.** Escribe la denominación (mejor con su forma jurídica: SL, SA…) o el CIF.
   - **Registro mercantil (BORME)** busca con el buscador local los BORME (PDF de boe.es) donde sale la empresa,
     los descarga y lee su asiento: constitución, domicilio, objeto social, capital, hoja registral, web declarada,
     disolución o concurso y, sobre todo, **nombramientos y ceses** (administradores, apoderados, consejeros, socio
     único). Una ficha resumen junta los cargos vigentes y los anteriores; cada BORME es además su propia ficha con
     el texto del asiento. Los cargos salen como pistas: las personas, para buscarlas por nombre (el BORME pone
     primero los apellidos: revisa el orden antes de buscar) y las sociedades administradoras, como empresas.
     Solo lee los BORME que encuentra el buscador (los 15 más recientes): puede faltar algún acto.
   - **Directorios y CIF** busca las fichas de la empresa en infocif, empresia, librebor, datoscif…; saca el CIF
     (comprueba su dígito de control y si está en VIES, el censo de IVA europeo) y la posible web oficial, que
     queda como pista de dominio. Con un CIF, averigua la denominación.
   - **OpenCorporates** necesita un token (Conexiones); sin él viene desmarcada.
   - **Redes sociales** busca los perfiles de la empresa en LinkedIn, Facebook, Instagram, X, YouTube y TikTok
     (buscador local). Las cuentas que enlaza su propia web salen en el dominio («Web actual»).
   - **Listas de sanciones** comprueba la denominación en las listas de la **UE**, la **ONU** y **OFAC** (EE. UU.), tal
     como las publica OpenSanctions (se descargan en cada búsqueda). También está en la búsqueda por **nombre**, para
     personas. Distingue coincidencia exacta (con el nombre en otro orden, en personas) y parcial; una coincidencia de
     nombre no prueba que sea la misma empresa o persona. Si no aparece, la búsqueda queda como «no encontrado» con
     las listas revisadas y su fecha.
   - Búsquedas preparadas: BORME en Google, buscador del BOE, LibreBORME, Infocif, Empresia, eInforma,
     OpenCorporates, nota simple de Registradores, noticias y sentencias, LinkedIn.

   > 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: FICHA RESUMEN DEL BORME DE UNA EMPRESA ]]]** 🟥🟥🟥
   > La ficha con los cargos vigentes y anteriores, el CIF comprobado y las pistas de personas.

   **Búsqueda por dominio.** Escribe el dominio o pega la URL de la web. No se escanea ni se ataca la web.
   - **Whois / RDAP**: registrador, fechas de alta y caducidad, servidores DNS y, si no está oculto, el titular
     y sus correos (pistas de nombre, empresa y correo). El registro de los **.es** (Red.es) no ofrece whois
     público: sale como «no se pudo consultar» y queda el enlace a dominios.es.
   - **DNS y alojamiento**: IP y dueño de cada red (RDAP), proveedor de correo (MX), servicios verificados en los TXT
     (Google, Microsoft 365, Meta, Mailchimp…), SPF, DMARC y responsable de la zona. Captura la portada de la web.
   - **Subdominios**: los que aparecen en los certificados públicos (crt.sh y Cert Spotter), cuáles siguen
     activos y cuáles llaman la atención (vpn, webmail, intranet, pruebas…).
   - **Correos y empleados**: correos «@dominio» que encuentran theHarvester (fuentes gratuitas) y el buscador local
     (páginas y PDF, con la página como evidencia), empleados con perfil de LinkedIn que nombran a la empresa y, si
     tienes la clave de Hunter.io (Conexiones → h8mail), su lista de correos y cargos. Con los correos y los nombres
     deduce el **patrón** (nombre.apellido@, inicial+apellido@…) y propone el correo probable de cada empleado, como
     pista para comprobarlo con Holehe o Filtraciones. Un correo deducido **no está comprobado** y la pista lo dice; solo
     se proponen si al menos 2 correos confirman el patrón. Los correos genéricos (info@, rrhh@…) se listan aparte.
   - **Web actual**: lee la portada y las páginas de aviso legal, contacto, quiénes somos… y saca las redes sociales
     enlazadas, el titular (razón social) y su CIF, correos y teléfonos, todo como pistas.
   - **Histórico (Wayback)**: desde cuándo tiene copias en Internet Archive, cuántas por año y los años sin ninguna, y
     lee la portada más antigua y la más reciente y la primera copia del aviso legal, contacto… para sacar los datos
     que tenía antes (otro titular, correos o teléfonos que ya no están). Cada copia es una ficha con su enlace.

   > 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: RESULTADOS DE UN DOMINIO ]]]** 🟥🟥🟥
   > Subdominios destacados y la ficha del patrón de correo (nombre.apellido@…) con los correos deducidos marcados como «no comprobado».

3. Cada resultado es una **ficha** con: herramienta, lo encontrado, URL de origen, quién lo publicó y nivel de confianza
   (sube cuando varias herramientas coinciden en el mismo sitio).
4. Sella cada ficha como **VÁLIDO** o **DESCARTAR** (vuelve a pulsar para quitar el sello).
5. **Pistas**: si una ficha contiene otro correo, alias o teléfono, aparece **SEGUIR ESTA PISTA**. Si otra herramienta
   encuentra el nombre real de una cuenta, en *Identidades relacionadas* puedes lanzar con él una búsqueda por nombre. Nunca se lanza sola:
   tú decides, y la nueva búsqueda queda enlazada a la ficha de origen.
6. **EXPORTAR INFORME PDF**: portada, resumen, registro de búsquedas, fichas (qué, de dónde, cómo y quién lo publicó)
   y un anexo técnico con los comandos ejecutados.
7. **Fiabilidad y evidencias.** Cada herramienta indica su resultado: *encontrado*, *no encontrado* (todas sus
   fuentes respondieron y ninguna tenía el dato), *no encontrado en lo consultado* (algunas fuentes no respondieron)
   o *no se pudo consultar* (caída, límite de consultas, bloqueo, imagen sin construir). Las fuentes que no se
   pudieron consultar se listan en cada búsqueda y en el anexo del informe. Cada ficha guarda la **fecha** en que se
   obtuvo, una **huella SHA-256** de su contenido (si alguien la cambiara, deja de coincidir) y, si tiene página, una
   **captura** (o el documento original, si es un PDF) con su fecha y su SHA-256, en `data/evidencias/<caso>/`.
   Las capturas se hacen solas (se puede desactivar en Conexiones) con un navegador sin sesión iniciada.

   > 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: UNA FICHA CON SU EVIDENCIA ]]]** 🟥🟥🟥
   > Una ficha sellada como VÁLIDO con la captura de la página, la fecha y la huella SHA-256 a la vista. Al lado, una herramienta en «no se pudo consultar», para que se vea la diferencia con «no encontrado».

8. **Grafo de relaciones**: ver [más abajo](#grafo-de-relaciones).
9. **Borrado**: la ✕ de cada búsqueda, «Borrar este caso por completo» o «Borrar todo el historial».
   El borrado es real: SQLite sobrescribe lo eliminado (`secure_delete`) y se reescribe el archivo (`VACUUM`).
   Los contenedores de cada búsqueda se eliminan al terminar, junto con sus registros.

> 🟥🟥🟥 **[[[ 📸 PON AQUÍ UNA FOTO: PORTADA Y UNA PÁGINA DEL INFORME PDF ]]]** 🟥🟥🟥
> La portada «CONFIDENCIAL» del informe y una página de fichas con su evidencia, una al lado de la otra.

### Grafo de relaciones

La pestaña **Grafo** dibuja todo lo que se ha encontrado en un caso y cómo se relaciona: personas, empresas, correos,
alias, teléfonos, cuentas, dominios, IP, páginas, imágenes, lugares, dispositivos… Cada tipo tiene su color y su forma.

- Solo entran las fichas que has dado por **VÁLIDAS**: lo pendiente y lo descartado no aparece.
- Los datos iguales se unen aunque vengan de búsquedas distintas: así se ve qué tienen en común dos líneas de investigación.
- Pincha un dato para ver de qué fichas sale, **ver solo sus vecinos**, **buscar ese dato** como búsqueda nueva o
  **vincularlo** con otro.
- **Relaciones manuales**: une dos datos con «Vincular con…», escribe qué relación tienen y qué has visto que los une.
  Se dibujan con rotulador rojo; lo que encontró una herramienta va en lápiz discontinuo. Se pueden cambiar o borrar,
  y salen en el informe PDF.
- Filtra por tipos (la infraestructura técnica empieza oculta para no tapar lo demás), busca un dato, reordena,
  encaja todo en pantalla y **exporta el grafo como PNG**.

<p align="center">
  <a href="docs/media/sabueso-grafo.mp4"><img src="docs/media/sabueso-grafo.gif" alt="El grafo de relaciones de un caso" width="100%"></a>
</p>
<p align="center"><sub>El grafo de relaciones: vecinos de un dato y relación manual (datos ficticios) · <a href="docs/media/sabueso-grafo.mp4">vídeo en alta calidad (MP4)</a></sub></p>

## Cómo está hecho

```
docker-compose.yml        web + buscador SearXNG + 17 herramientas (incluidas «captura», «imagen», «empresa», «dominio» y «correos») (perfil "herramientas": no arrancan solas)
searxng/settings.yml      configuración del buscador local (sin puertos abiertos, red interna sabueso_buscador)
sabueso.sh                órdenes de instalación y mantenimiento en Linux (código en scripts/)
sabueso.bat / sabueso.ps1 lo mismo para Windows con Docker Desktop
docker-compose.windows.yml ajustes que sabueso.ps1 añade en Windows (hora local por TZ)
config/                   credenciales.env.example → credenciales.env
data/sabueso.db           todos los casos (SQLite). Borra esta carpeta y no queda nada.
data/evidencias/          capturas y documentos de cada ficha, por caso
web/                      FastAPI + interfaz sin dependencias + informe PDF (WeasyPrint)
  app/runner.py           lanza cada herramienta en un contenedor efímero
  app/analisis.py         validación, pistas y confianza
  app/grafo.py            grafo de relaciones del caso (lo dibuja static/grafo.js con Cytoscape.js)
  app/evidencias.py       capturas, documentos y huellas SHA-256 de cada ficha
tools/<herramienta>/      Dockerfile + run.py que traduce la salida a fichas
tools/common/             contrato común: el contenedor imprime una línea @@SABUESO@@{json}
data/imagenes/            imágenes de las búsquedas por imagen (se sobrescriben al borrarlas)
docs/media/               vídeos y GIF de este README
```

**Datos del grafo.** Las fichas guardan en `datos.entidades` los nodos que encuentran
(`{"id": "tipo:valor", "tipo", "valor", …}`: imagen por su SHA-256, dispositivo, lugar, persona, correo, web, cuenta,
programa) y en `datos.relaciones` las aristas (`{"origen", "destino", "tipo"}`: `hecha_con`, `tomada_en`, `autor_de`,
`aparece_en`, `publica`, `editada_con`, `descargada_de`). Dos fotos con el mismo número de serie de cámara apuntan al
mismo nodo `dispositivo:…`.
Las empresas y dominios añaden los nodos `empresa` (por su denominación normalizada: `empresa:ACME SERVICIOS SL`),
`dominio`, `subdominio`, `ip`, `organizacion` (registrador, alojamiento) y `servicio` (Google Workspace…), y las
aristas `administrador_de`, `apoderado_de`, `consejero_de`, `socio_unico_de`, `liquidador_de`, `cargo_en` (con cargo,
fecha y si fue nombramiento o cese), `antes_llamada`, `web_de`, `titular_de`, `contacto_de`, `registrado_con`,
`usa_dns`, `resuelve_a`, `pertenece_a`, `subdominio_de`, `correo_en`, `usa`, `de_dominio`, `trabaja_en`, `correo_de`,
`publicado_en`, `posible_correo_de` (correo deducido, marcado con `deducido`), `pagina_de`, `cuenta_de` y
`sancionada_en` (con la coincidencia: exacta o parcial). Las personas del BORME van como
`persona:Nombre Apellidos` (con el nombre delante, como en el resto de Sabueso).

- La web solo escucha en `127.0.0.1`. Para lanzar las herramientas usa el socket de Docker del equipo
  (`/var/run/docker.sock`), lo que equivale a permisos de administrador sobre Docker: no la expongas a la red.
- Maigret se ejecuta con `--no-recursion`, para que no siga por su cuenta otros alias que encuentre.
- Ocupa unos **3 GB** (estimación). La mayoría de imágenes comparten la misma base de Python; las que más pesan son
  la de capturas, que lleva Chromium, y la de correos, con theHarvester. `./sabueso.sh espacio` da la cifra real de
  tu equipo y `./sabueso.sh limpiar` elimina restos.
- `./sabueso.sh construir` actualiza las herramientas a su última versión (y la base de WhatsMyName).

### Añadir una herramienta

1. Crea `tools/<nombre>/Dockerfile` y `run.py` (copia uno existente) que reciba `<tipo> <valor>` y llame a `emitir()`.
   Usa `consultada()` por cada fuente que responda y `no_consultada(fuente, motivo)` por cada una que falle:
   así Sabueso no confunde «no encontrado» con «no se pudo consultar».
2. Añade el servicio en `docker-compose.yml` y la entrada en `HERRAMIENTAS` de `web/app/runner.py`.
3. Añádela también a `HERRAMIENTAS` en `scripts/comun.sh` (Linux) y en `sabueso.ps1` (Windows), para que la instalen.
4. `./sabueso.sh construir <nombre>` y `./sabueso.sh reiniciar`.

## Limitaciones conocidas

- **Holehe** e **Ignorant** dependen de que los servicios no limiten las consultas; si repites mucho, verás avisos de
  «límite de consultas». Espera un rato o cambia de IP.
- **PhoneInfoga** está sin mantenimiento por su autor: se usa solo su escáner local (país, tipo, operador, zona).
- **Ignorant**: su comprobación de Instagram dice «sí» a cualquier número. Sabueso prueba también un número de control
  inventado y descarta los servicios que responden «sí» a ambos.
- **Búsqueda web** depende de los buscadores públicos: si se repite mucho, pueden devolver 0 resultados durante un rato.
- **Filtraciones** nunca muestra contraseñas, solo si se filtraron y cómo estaban guardadas.
- **h8mail** solo encuentra lo que permiten las claves configuradas.
- **Búsqueda inversa** depende de las webs de Yandex, Bing y TinEye (con la librería PicImageSearch): si cambian o
  piden captcha, ese buscador aparece como «no se pudo consultar» y quedan las búsquedas preparadas.

- **BORME**: depende de que el buscador encuentre los PDF del BORME. Los asientos se leen del texto del PDF; si el
  BOE cambiara el formato, la ficha resumen saldría vacía y quedan las búsquedas preparadas.
- **Whois** de los **.es**: Red.es no lo ofrece de forma pública.
- **Correos y empleados**: theHarvester necesita Python 3.14 y se instala desde su repositorio; si su instalación
  fallara, la herramienta avisa y sigue con el buscador (y Hunter.io). Los empleados salen de lo que LinkedIn deja ver
  en los buscadores: no es la plantilla completa. Los correos deducidos hay que comprobarlos.
- **Subdominios**: crt.sh se satura a menudo; si no responde, se usa Cert Spotter (con límite de consultas por hora).

## Licencia

Sabueso es software libre con licencia **GNU AGPL v3** ([LICENSE](LICENSE)): puedes usarlo, estudiarlo, modificarlo y
redistribuirlo como quieras, también con fines comerciales. A cambio, todo lo que distribuyas basado en Sabueso (una
versión modificada o un programa que lo incluya) tiene que publicarse con la misma licencia y con su código fuente.
Lo mismo si ofreces una versión modificada como servicio en la red: quien la use tiene derecho a su código fuente.

## Licencias de terceros

Fuentes Special Elite y Permanent Marker (Apache 2.0) y Courier Prime (OFL) en `web/static/fonts/`.
Cytoscape.js (MIT) en `web/static/vendor/`. Base de datos de WhatsMyName (CC BY-SA 4.0).
Cada herramienta mantiene su propia licencia.
