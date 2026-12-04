# Sabueso

Herramienta OSINT local para investigar **personas** a partir de un alias, un correo o un teléfono.
Todo funciona en este equipo: una web en `http://127.0.0.1:8000` y una herramienta por contenedor de Docker,
que solo se enciende mientras busca.

> **Uso legítimo.** Sabueso solo consulta fuentes abiertas. Una coincidencia no prueba que dos cuentas sean de la
> misma persona. La responsabilidad sobre la búsqueda y el uso de los resultados es de quien la realiza.

## Interfaz

<img width="2559" height="1285" alt="image" src="https://github.com/user-attachments/assets/0dd30274-ed8e-40ba-bfe3-7dd44303456e" />


## Arranque rápido

Necesitas Docker con el plugin Compose (en Kali: `sudo apt install docker.io docker-compose` y estar en el grupo `docker`).

```bash
./sabueso.sh instalar      # primera vez: crea config/credenciales.env, construye todo y arranca la web
```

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
2. **Nueva consulta** → pestaña *Alias*, *Correo* o *Teléfono*, escribe el dato, marca las herramientas y pulsa **BUSCAR**.

   | Dato | Herramientas |
   |---|---|
   | Alias | Maigret, Sherlock, WhatsMyName |
   | Correo | Holehe (servicios donde está registrado), Filtraciones (brechas, fechas y datos expuestos), Perfiles enlazados (Gravatar, GitHub y alias sugerido), Búsqueda web, h8mail, GHunt |
   | Teléfono | PhoneInfoga (numeración), Búsqueda web (páginas que mencionan el número), Ignorant |
3. Cada resultado es una **ficha** con: herramienta, lo encontrado, URL de origen, quién lo publicó y nivel de confianza
   (sube cuando varias herramientas coinciden en el mismo sitio).
4. Sella cada ficha como **VÁLIDO** o **DESCARTAR** (vuelve a pulsar para quitar el sello).
5. **Pistas**: si una ficha contiene otro correo, alias o teléfono, aparece **SEGUIR ESTA PISTA**. Nunca se lanza sola:
   tú decides, y la nueva búsqueda queda enlazada a la ficha de origen.
6. **EXPORTAR INFORME PDF**: portada, resumen, registro de búsquedas, fichas (qué, de dónde, cómo y quién lo publicó)
   y un anexo técnico con los comandos ejecutados.
7. **Borrado**: la ✕ de cada búsqueda, «Borrar este caso por completo» o «Borrar todo el historial».
   El borrado es real: SQLite sobrescribe lo eliminado (`secure_delete`) y se reescribe el archivo (`VACUUM`).
   Los contenedores de cada búsqueda se eliminan al terminar, junto con sus registros.

## Cómo está hecho

```
docker-compose.yml        web + 11 herramientas (perfil "herramientas": no arrancan solas)
sabueso.sh                órdenes de instalación y mantenimiento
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

Búsqueda por nombre completo con SearXNG local y búsquedas preparadas (LinkedIn, BOE, PDF, redes), búsqueda inversa de
imagen y EXIF, y un apartado de Empresas (dominio, IP, CIF/BORME, theHarvester).

## Licencias de terceros

Fuentes Special Elite (Apache 2.0) y Courier Prime (OFL) en `web/static/fonts/`. Base de datos de WhatsMyName (CC BY-SA 4.0).
Cada herramienta mantiene su propia licencia.
