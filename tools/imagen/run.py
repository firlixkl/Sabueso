"""Sabueso · búsqueda por imagen.

Uso: run.py imagen <ruta> [extra_json]

La web copia la imagen en /entrada antes de arrancar el contenedor. SABUESO_FUENTE elige qué hacer:

- metadatos: huella (SHA-256, MD5, hash perceptual), EXIF/XMP/IPTC, GPS, autor, programas de edición
  y señales de manipulación. Se ejecuta SIN RED: la imagen no sale del equipo.
- inversa: búsqueda inversa automática en Yandex, Bing y TinEye (envía la imagen a esos servicios).

Cada ficha guarda en datos.entidades y datos.relaciones los nodos y aristas para el grafo de relaciones.
"""
import asyncio
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
from datetime import datetime
from urllib.parse import urlparse

from sabueso_out import consultada, ejecutar, emitir, entidad, item, log, no_consultada, relacion

HERRAMIENTA = {"metadatos": "Metadatos (EXIF)", "inversa": "Búsqueda inversa"}
FUENTE = os.environ.get("SABUESO_FUENTE", "metadatos")


# ---------- utilidades ----------
def _valor(d, *nombres, grupos_excluidos=("File", "System", "ExifTool")):
    """Primer valor no vacío de una etiqueta, sea cual sea su grupo (IFD0:Make, XMP-tiff:Make…)."""
    for n in nombres:
        for k, v in d.items():
            grupo, _, etiqueta = k.rpartition(":")
            if etiqueta == n and grupo not in grupos_excluidos and v not in (None, "", [], "0000:00:00 00:00:00"):
                if isinstance(v, list):
                    v = ", ".join(str(x) for x in v)
                v = str(v).strip()
                if v and not re.fullmatch(r"[\s\x00?]*", v):
                    return v
    return None


def _todos(d, nombres):
    """[(etiqueta, valor)] de las etiquetas pedidas que existen, sin repetir valores."""
    vistos, res = set(), []
    for n, rot in nombres:
        v = _valor(d, n)
        if v and v.lower() not in vistos:
            vistos.add(v.lower())
            res.append((rot, v))
    return res


def _fecha_exif(v):
    """'2023:05:14 18:32:10+02:00' → datetime (o None)."""
    if not v:
        return None
    m = re.match(r"(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})", v)
    if not m:
        return None
    try:
        return datetime(*map(int, m.groups()))
    except ValueError:
        return None


# ---------- huella perceptual (solo Pillow) ----------
def _abrir(ruta_o_bytes):
    from PIL import Image, ImageOps
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    img = Image.open(io.BytesIO(ruta_o_bytes) if isinstance(ruta_o_bytes, bytes) else ruta_o_bytes)
    img.load()
    return ImageOps.exif_transpose(img)


def dhash(img):
    from PIL import Image
    g = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    p = list(g.getdata())
    bits = "".join("1" if p[f * 9 + c] > p[f * 9 + c + 1] else "0" for f in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


_COS = [[math.cos((2 * x + 1) * u * math.pi / 64) for x in range(32)] for u in range(32)]


def phash(img):
    """Hash perceptual (DCT 32×32 → 8×8): igual aunque la foto se recomprima o se redimensione."""
    from PIL import Image
    g = img.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
    p = list(g.getdata())
    filas = [p[i * 32:(i + 1) * 32] for i in range(32)]
    # DCT por filas y luego por columnas, solo las 8 primeras frecuencias
    t = [[sum(_COS[u][x] * fila[x] for x in range(32)) for u in range(8)] for fila in filas]
    dct = [[sum(_COS[v][y] * t[y][u] for y in range(32)) for u in range(8)] for v in range(8)]
    valores = [dct[v][u] for v in range(8) for u in range(8)]
    mediana = sorted(valores[1:])[31]
    bits = "".join("1" if x > mediana else "0" for x in valores)
    return f"{int(bits, 2):016x}"


def distancia(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


# ---------- nombre del archivo ----------
PATRONES_ARCHIVO = [
    (r"IMG-(\d{8})-WA\d+", "WhatsApp", "Imagen recibida o enviada por WhatsApp (WhatsApp borra los metadatos de cámara)."),
    (r"WhatsApp Image (\d{4}-\d{2}-\d{2})", "WhatsApp", "Imagen guardada desde WhatsApp Web o de escritorio."),
    (r"photo_\d+@(\d{2}-\d{2}-\d{4})", "Telegram", "Imagen guardada desde Telegram de escritorio."),
    (r"received_\d{10,}", "Facebook Messenger", "Imagen recibida por Facebook Messenger."),
    (r"\d+_\d+_\d+_[no]\.jpe?g", "Facebook", "Nombre típico de las fotos descargadas de Facebook (el número intermedio puede ser el id de la foto)."),
    (r"PXL_(\d{8})_\d+", "Google Pixel", "Foto hecha con un móvil Google Pixel."),
    (r"IMG_(\d{8})_\d{6}", "Android", "Foto hecha con la cámara de un móvil Android."),
    (r"^(\d{8})_\d{6}", "Samsung", "Foto hecha con un móvil Samsung."),
    (r"Screenshot_(\d{8})", "Captura de pantalla (Android)", "Captura de pantalla de un móvil Android."),
    (r"Captura de pantalla (\d{4}-\d{2}-\d{2})", "Captura de pantalla", "Captura de pantalla de un ordenador."),
    (r"Screenshot (\d{4}-\d{2}-\d{2})", "Captura de pantalla", "Captura de pantalla de un ordenador."),
    (r"^IMG_\d{4}\.", "iPhone / cámara", "Nombre típico de un iPhone o de una cámara digital."),
    (r"^(DSC|DSCN|DSCF|_DSC|P\d{3})\d+", "Cámara digital", "Nombre típico de una cámara digital (Sony, Nikon, Fujifilm, Panasonic…)."),
]


def pista_archivo(nombre):
    for patron, origen, nota in PATRONES_ARCHIVO:
        m = re.search(patron, nombre or "", re.I)
        if m:
            fecha = None
            if m.groups():
                g = re.sub(r"\D", "", m.group(1))
                try:
                    fecha = (datetime.strptime(g, "%d%m%Y") if "@" in patron else datetime.strptime(g, "%Y%m%d")).strftime("%d/%m/%Y")
                except ValueError:
                    fecha = None
            return origen, nota, fecha
    return None


# ---------- metadatos ----------
EDITORES = re.compile(r"photoshop|lightroom|gimp|snapseed|picsart|facetune|canva|affinity|pixelmator|photopea|"
                      r"meitu|vsco|paint\.net|krita|luminar|capture one|darktable|faceapp|remini|inshot|"
                      r"airbrush|photodirector|polarr|lensa", re.I)
NOMBRE_PERSONA = re.compile(r"^[^\W\d_]{2,}(?:[ '’\-][^\W\d_]{2,}){1,4}$")
CORREO = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def metadatos(ruta, extra):
    items, avisos = [], []
    with open(ruta, "rb") as f:
        contenido = f.read()
    sha = hashlib.sha256(contenido).hexdigest()
    if extra.get("sha256") and extra["sha256"] != sha:
        return emitir(HERRAMIENTA["metadatos"], error="La copia de la imagen no coincide con su SHA-256: no se analiza.")
    md5 = hashlib.md5(contenido).hexdigest()  # noqa: S324 (solo para buscarla en otras bases)
    id_img = f"imagen:{sha}"

    codigo, out, err = ejecutar(["exiftool", "-j", "-G1", "-a", "-struct", ruta], timeout=120)
    try:
        d = json.loads(out)[0]
    except (ValueError, IndexError):
        return emitir(HERRAMIENTA["metadatos"], error=f"exiftool no pudo leer la imagen (código {codigo}): {err[-300:]}")
    consultada()
    _, out_n, _ = ejecutar(["exiftool", "-j", "-n", "-G1", "-a", "-GPSLatitude", "-GPSLongitude", "-GPSAltitude",
                             "-GPSImgDirection", "-GPSHPositioningError", ruta], timeout=60)
    try:
        dn = json.loads(out_n)[0]
    except (ValueError, IndexError):
        dn = {}

    # --- 1. Huella de la imagen ---
    formato = _valor(d, "FileType", grupos_excluidos=()) or "?"
    ancho = _valor(d, "ImageWidth", grupos_excluidos=())
    alto = _valor(d, "ImageHeight", grupos_excluidos=())
    ph = dh = None
    img = None
    try:
        img = _abrir(ruta)
        ph, dh = phash(img), dhash(img)
        ancho, alto = img.size
    except Exception as e:  # noqa: BLE001
        avisos.append(f"No se pudo calcular el hash perceptual ({str(e)[:120]}).")
    nombre = extra.get("nombre") or os.path.basename(ruta)
    lineas = [f"SHA-256: {sha}", f"MD5: {md5}",
              f"Formato: {formato} · {ancho}×{alto} px · {len(contenido):,} bytes".replace(",", "."),
              f"Archivo: {nombre}"]
    if extra.get("url"):
        lineas.append(f"Descargada de: {extra['url']}")
    if ph:
        lineas.append(f"Hash perceptual: pHash {ph} · dHash {dh} (reconoce la misma foto recortada o recomprimida)")
    items.append(item("dato", f"Huella de la imagen «{nombre}»", "\n".join(lineas), url=extra.get("url"),
                      confianza=95, datos={
                          "sha256": sha, "md5": md5, "phash": ph, "dhash": dh, "formato": formato,
                          "ancho": ancho, "alto": alto, "bytes": len(contenido),
                          "entidades": [entidad("imagen", sha, nombre=nombre, phash=ph, dhash=dh, url=extra.get("url"))],
                          "relaciones": [relacion(id_img, f"web:{extra['url']}", "descargada_de")] if extra.get("url") else [],
                      }))
    log(json.dumps(d, ensure_ascii=False, indent=1)[:15000])

    hay_metadatos = False

    # --- 2. Cámara o dispositivo ---
    marca, modelo = _valor(d, "Make"), _valor(d, "Model")
    serie = _valor(d, "SerialNumber", "BodySerialNumber", "InternalSerialNumber", "CameraSerialNumber")
    camara = _todos(d, [("Make", "Marca"), ("Model", "Modelo"), ("SerialNumber", "Número de serie"),
                        ("BodySerialNumber", "Número de serie del cuerpo"), ("InternalSerialNumber", "Número de serie interno"),
                        ("LensMake", "Marca del objetivo"), ("LensModel", "Objetivo"), ("LensSerialNumber", "Serie del objetivo"),
                        ("HostComputer", "Equipo"), ("OwnerName", "Propietario"), ("CameraOwnerName", "Propietario de la cámara")])
    if camara:
        hay_metadatos = True
        if marca and modelo and modelo.lower().startswith(marca.lower()):
            disp = modelo
        else:
            disp = " ".join(x for x in (marca, modelo) if x) or "Dispositivo"
        valor_disp = disp + (f" #{serie}" if serie else "")
        id_disp = f"dispositivo:{valor_disp}"
        propietario = _valor(d, "OwnerName", "CameraOwnerName")
        pistas = []
        ents = [entidad("dispositivo", valor_disp, marca=marca, modelo=modelo, serie=serie)]
        rels = [relacion(id_img, id_disp, "hecha_con")]
        if propietario:
            ents.append(entidad("persona", propietario))
            rels.append(relacion(f"persona:{propietario}", id_disp, "propietario_de"))
            if NOMBRE_PERSONA.match(propietario):
                pistas.append({"tipo": "nombre", "valor": propietario, "motivo": "Propietario anotado en la cámara"})
        nota = ("\nEl número de serie identifica la cámara concreta: si aparece en otras fotos, las hizo la misma cámara."
                if serie else "")
        items.append(item("dato", f"Hecha con: {valor_disp}", "\n".join(f"{r}: {v}" for r, v in camara) + nota,
                          confianza=80, pistas=pistas,
                          datos={"marca": marca, "modelo": modelo, "serie": serie,
                                 "nombre": propietario if propietario and NOMBRE_PERSONA.match(propietario) else None,
                                 "entidades": ents, "relaciones": rels}))

    # --- 3. Fechas ---
    fechas = _todos(d, [("DateTimeOriginal", "Hecha"), ("SubSecDateTimeOriginal", "Hecha (exacta)"),
                        ("CreateDate", "Digitalizada"), ("DateCreated", "Creada (XMP/IPTC)"),
                        ("OffsetTimeOriginal", "Zona horaria"), ("GPSDateTime", "Hora del GPS (UTC)"),
                        ("ModifyDate", "Modificada"), ("MetadataDate", "Metadatos cambiados")])
    if fechas:
        hay_metadatos = True
        hecha = _valor(d, "DateTimeOriginal", "CreateDate", "DateCreated")
        dt = _fecha_exif(hecha or fechas[0][1])
        items.append(item("dato", f"Fecha de la foto: {dt:%d/%m/%Y %H:%M}" if dt else f"Fecha de la foto: {hecha or fechas[0][1]}",
                          "\n".join(f"{r}: {v}" for r, v in fechas) +
                          "\nSon las fechas que guardó el dispositivo: dependen de que su reloj estuviera en hora.",
                          confianza=70, datos={"fechas": dict(fechas), "hecha": hecha,
                                               "entidades": [], "relaciones": []}))

    # --- 4. Ubicación GPS ---
    # Composite lleva el signo (sur y oeste en negativo); GPS:GPSLongitude no.
    lat = dn.get("Composite:GPSLatitude", _valor(dn, "GPSLatitude"))
    lon = dn.get("Composite:GPSLongitude", _valor(dn, "GPSLongitude"))
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        lat = lon = None
    if lat is not None and lon is not None and not (lat == 0 and lon == 0):
        hay_metadatos = True
        alt, rumbo, err_m = _valor(dn, "GPSAltitude"), _valor(dn, "GPSImgDirection"), _valor(dn, "GPSHPositioningError")
        coords = f"{lat:.6f}, {lon:.6f}"
        osm = f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=18/{lat:.6f}/{lon:.6f}"
        gmaps = f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}"
        lineas = [f"Coordenadas: {coords}"]
        if alt:
            lineas.append(f"Altitud: {float(alt):.0f} m")
        if rumbo:
            lineas.append(f"Dirección de la cámara: {float(rumbo):.0f}° (0 = norte)")
        if err_m:
            lineas.append(f"Precisión: ±{float(err_m):.0f} m")
        lineas.append("Las coordenadas se pueden falsear o pertenecer a otra foto si la imagen se editó: compruébalo "
                      "con lo que se ve en la foto.")
        lugar = f"{lat:.5f},{lon:.5f}"
        items.append(item("dato", f"Ubicación GPS: {coords}", "\n".join(lineas), url=osm, fuentes=[osm, gmaps],
                          confianza=75, datos={"lat": lat, "lon": lon, "altitud": alt, "rumbo": rumbo,
                                               "entidades": [entidad("lugar", lugar, lat=lat, lon=lon)],
                                               "relaciones": [relacion(id_img, f"lugar:{lugar}", "tomada_en")]}))

    # --- 5. Autor y derechos ---
    autor = _todos(d, [("Artist", "Autor"), ("Creator", "Creador"), ("By-line", "Autor (IPTC)"), ("XPAuthor", "Autor (Windows)"),
                       ("Copyright", "Copyright"), ("Rights", "Derechos"), ("CopyrightNotice", "Aviso de copyright"),
                       ("Credit", "Crédito"), ("Source", "Fuente"), ("CreatorWorkEmail", "Correo del autor"),
                       ("CreatorWorkURL", "Web del autor"), ("CreatorWorkTelephone", "Teléfono del autor"),
                       ("Contact", "Contacto")])
    if autor:
        hay_metadatos = True
        principal = _valor(d, "Artist", "Creator", "By-line", "XPAuthor") or autor[0][1]
        pistas, ents, rels = [], [], []
        for _, v in autor:
            limpio = re.sub(r"(?i)^(©|\(c\)|copyright)\s*(\d{4}\s*)?", "", v).strip(" ,.")
            if NOMBRE_PERSONA.match(limpio) and limpio.lower() not in {p["valor"].lower() for p in pistas}:
                pistas.append({"tipo": "nombre", "valor": limpio, "motivo": "Autor anotado en los metadatos de la imagen"})
                ents.append(entidad("persona", limpio))
                rels.append(relacion(f"persona:{limpio}", id_img, "autor_de"))
            for c in CORREO.findall(v):
                ents.append(entidad("correo", c.lower()))
                rels.append(relacion(f"correo:{c.lower()}", id_img, "autor_de"))
        web = _valor(d, "CreatorWorkURL")
        items.append(item("dato", f"Autor: {principal}", "\n".join(f"{r}: {v}" for r, v in autor) +
                          "\nEstos campos los escribe quien edita la foto: pueden ser de un fotógrafo, una agencia o un programa.",
                          url=web if web and web.startswith("http") else None, confianza=60, pistas=pistas,
                          datos={"nombre": pistas[0]["valor"] if pistas else None, "entidades": ents, "relaciones": rels}))

    # --- 6. Descripción, título y lugar escritos a mano ---
    desc = _todos(d, [("Title", "Título"), ("ObjectName", "Título (IPTC)"), ("XPTitle", "Título (Windows)"),
                      ("Headline", "Titular"), ("ImageDescription", "Descripción"), ("Description", "Descripción (XMP)"),
                      ("Caption-Abstract", "Pie de foto"), ("UserComment", "Comentario"), ("XPComment", "Comentario (Windows)"),
                      ("Keywords", "Palabras clave"), ("Subject", "Etiquetas"), ("XPKeywords", "Etiquetas (Windows)"),
                      ("PersonInImage", "Personas en la imagen"), ("City", "Ciudad"), ("Sub-location", "Lugar"),
                      ("Location", "Lugar (XMP)"), ("Province-State", "Provincia"), ("Country", "País")])
    desc = [(r, v) for r, v in desc if not re.fullmatch(r"(?i)(default|ascii|unicode|charset=\w+|\s*|OLYMPUS DIGITAL CAMERA|SONY DSC)", v)]
    if desc:
        hay_metadatos = True
        personas = [p.strip() for r, v in desc if r == "Personas en la imagen" for p in v.split(",") if p.strip()]
        items.append(item("dato", "Texto guardado en la imagen", "\n".join(f"{r}: {v}" for r, v in desc), confianza=55,
                          pistas=[{"tipo": "nombre", "valor": p, "motivo": "Persona etiquetada en la imagen"}
                                  for p in personas if NOMBRE_PERSONA.match(p)],
                          datos={"entidades": [entidad("persona", p) for p in personas],
                                 "relaciones": [relacion(f"persona:{p}", id_img, "aparece_en") for p in personas]}))

    # --- 7. Programas y señales de edición ---
    programas = _todos(d, [("Software", "Programa"), ("ProcessingSoftware", "Procesado con"), ("CreatorTool", "Creada con"),
                           ("HistorySoftwareAgent", "Historial de programas"), ("HistoryAction", "Historial de acciones")])
    senales = []
    todos_prog = " ".join(v for _, v in programas)
    m = EDITORES.search(todos_prog)
    if m:
        senales.append(f"Pasó por un editor de fotos ({m.group(0)}).")
    hecha_dt = _fecha_exif(_valor(d, "DateTimeOriginal"))
    mod_dt = _fecha_exif(_valor(d, "ModifyDate"))
    if hecha_dt and mod_dt and abs((mod_dt - hecha_dt).total_seconds()) > 120:
        senales.append(f"Se modificó después de hacerse: hecha el {hecha_dt:%d/%m/%Y %H:%M}, modificada el {mod_dt:%d/%m/%Y %H:%M}.")
    ew, eh = _valor(d, "ExifImageWidth"), _valor(d, "ExifImageHeight")
    try:
        if ew and eh and img is not None and {int(ew), int(eh)} != set(img.size):
            senales.append(f"Las medidas que anotó la cámara ({ew}×{eh}) no coinciden con las de la imagen "
                           f"({img.size[0]}×{img.size[1]}): se recortó o se redimensionó.")
    except ValueError:
        pass
    if img is not None and dh:
        for etiqueta in ("ThumbnailImage", "PreviewImage"):
            try:
                p = subprocess.run(["exiftool", "-b", f"-{etiqueta}", ruta], capture_output=True, timeout=60)
                mini = p.stdout
            except Exception:  # noqa: BLE001
                mini = b""
            if len(mini) > 200:
                try:
                    dist = distancia(dhash(_abrir(mini)), dh)
                    if dist > 12:
                        senales.append(f"La miniatura interna ({etiqueta}) no se parece a la imagen (diferencia {dist}/64): "
                                       "la foto se editó después de hacerse y la miniatura conserva la versión original.")
                except Exception:  # noqa: BLE001
                    pass
                break
    if re.search(r"FBMD", " ".join(str(v) for v in d.values())):
        senales.append("Tiene la marca FBMD de Facebook: la imagen se descargó de Facebook o Instagram.")
    if programas or senales:
        hay_metadatos = hay_metadatos or bool(programas)
        texto = "\n".join(f"{r}: {v}" for r, v in programas)
        if senales:
            texto += ("\n" if texto else "") + "Señales:\n" + "\n".join(f"· {s}" for s in senales)
        prog = programas[0][1] if programas else None
        items.append(item("dato", "Señales de edición" if senales else f"Programa: {prog}", texto,
                          confianza=65 if senales else 55,
                          datos={"senales": senales, "programas": dict(programas),
                                 "entidades": [entidad("programa", prog)] if prog else [],
                                 "relaciones": [relacion(id_img, f"programa:{prog}", "editada_con")] if prog else []}))

    # --- 8. Pistas del nombre del archivo ---
    pa = pista_archivo(nombre)
    if pa:
        origen, nota, fecha = pa
        items.append(item("dato", f"Nombre de archivo típico de {origen}",
                          f"«{nombre}»: {nota}" + (f"\nFecha que lleva el nombre: {fecha}." if fecha else ""),
                          confianza=50, datos={"origen": origen, "fecha_nombre": fecha, "entidades": [], "relaciones": []}))

    if not hay_metadatos:
        items.append(item("dato", "La imagen no conserva metadatos",
                          "No tiene datos de cámara, fecha, GPS ni autor. Es lo normal en fotos que han pasado por WhatsApp, "
                          "Instagram, Facebook, X o Telegram, o por una captura de pantalla: esas aplicaciones los borran. "
                          "Si consigues el archivo original (por correo, en una nube o «como documento» en WhatsApp), puede tenerlos.",
                          confianza=60, datos={"entidades": [], "relaciones": []}))
    avisos.append(f"Analizada sin conexión a Internet. SHA-256 comprobado: {sha}.")
    emitir(HERRAMIENTA["metadatos"], [ficha_tecnica(nombre, items)], avisos)


SECCIONES = [("Huella de la imagen", "huella"), ("Hecha con", "camara"), ("Fecha de la foto", "fecha"),
             ("Ubicación GPS", "gps"), ("Autor", "autor"), ("Texto guardado", "texto"), ("Señales de edición", "edicion"),
             ("Programa", "edicion"), ("Nombre de archivo", "archivo"), ("La imagen no conserva", "sin_metadatos")]


def ficha_tecnica(nombre, items):
    """Junta todo lo leído en UNA ficha técnica: son datos del archivo, no hallazgos que validar o descartar."""
    secciones, pistas, ents, rels, datos = [], [], [], [], {}
    for it in items:
        d = dict(it["datos"])
        clave = next((k for pref, k in SECCIONES if it["titulo"].startswith(pref)), "otro")
        ents += d.pop("entidades", []) or []
        rels += d.pop("relaciones", []) or []
        for k, v in d.items():
            if v not in (None, "", [], {}):
                datos.setdefault(k, v)
        pistas += it["pistas"]
        secciones.append({"clave": clave, "titulo": it["titulo"], "texto": it["detalle"],
                          "url": it["url"], "fuentes": it["fuentes"]})
    detalle = "\n\n".join(f"■ {x['titulo']}\n{x['texto']}" for x in secciones)
    return item("tecnica", f"Ficha técnica de «{nombre}»", detalle, confianza=95, pistas=pistas,
                datos={**datos, "secciones": secciones, "entidades": ents, "relaciones": rels,
                       "sin_metadatos": any(x["clave"] == "sin_metadatos" for x in secciones)})


# ---------- búsqueda inversa ----------
REDES = [
    (r"(?:www\.)?instagram\.com/([A-Za-z0-9._]{2,30})/?$", "Instagram"),
    (r"(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{2,15})/?$", "X"),
    (r"(?:www\.)?tiktok\.com/@([A-Za-z0-9._]{2,24})", "TikTok"),
    (r"(?:[a-z]+\.)?facebook\.com/([A-Za-z0-9.]{5,50})/?$", "Facebook"),
    (r"(?:www\.)?pinterest\.[a-z.]+/([A-Za-z0-9_]{3,30})/?$", "Pinterest"),
    (r"(?:www\.)?youtube\.com/@([A-Za-z0-9._\-]{3,30})", "YouTube"),
    (r"(?:www\.)?reddit\.com/u(?:ser)?/([A-Za-z0-9_\-]{3,20})", "Reddit"),
    (r"(?:www\.)?github\.com/([A-Za-z0-9\-]{2,39})/?$", "GitHub"),
    (r"(?:www\.)?flickr\.com/(?:photos|people)/([A-Za-z0-9@_\-]{3,40})", "Flickr"),
    (r"(?:www\.)?vk\.com/([A-Za-z0-9_.]{3,32})/?$", "VK"),
]
NO_ALIAS = {"p", "reel", "explore", "stories", "photo", "photos", "watch", "search", "hashtag", "groups", "pages",
            "share", "i", "home", "login", "pin", "status", "media", "people", "permalink.php", "profile.php"}


def alias_de(url):
    s = re.sub(r"^https?://", "", url or "", flags=re.I).split("?")[0]
    for patron, red in REDES:
        m = re.match(patron, s, re.I)
        if m and m.group(1).lower() not in NO_ALIAS:
            return m.group(1), red
    return None


def _norm(url):
    u = urlparse(url or "")
    return (u.netloc.lower().removeprefix("www.") + u.path.rstrip("/")).lower()


async def _yandex(cliente, ruta):
    from PicImageSearch import Yandex
    r = await Yandex(client=cliente).search(file=ruta)
    res = [{"url": x.url, "titulo": x.title, "texto": x.content, "sitio": x.source, "miniatura": x.thumbnail,
            "medidas": x.size} for x in (getattr(r, "raw", None) or [])]
    return res, r.url, None


async def _bing(cliente, ruta):
    from PicImageSearch import Bing
    r = await Bing(client=cliente).search(file=ruta)
    res = [{"url": x.url, "titulo": x.name, "miniatura": x.thumbnail, "imagen": x.image_url}
           for x in r.pages_including]
    extra = {"suposicion": r.best_guess,
             "entidades": [{"nombre": e.name, "descripcion": e.description, "perfiles": e.profiles} for e in r.entities]}
    return res, r.url, extra


async def _tineye(cliente, ruta):
    from PicImageSearch import Tineye
    r = await Tineye(client=cliente).search(file=ruta, sort="crawl_date", order="asc")
    res = [{"url": x.url, "sitio": x.domain, "miniatura": x.thumbnail, "imagen": x.image_url,
            "medidas": "x".join(map(str, x.size)), "visto": x.crawl_date} for x in r.raw]
    return res, r.url, None


MOTORES = [("Yandex", _yandex, 55), ("Bing", _bing, 65), ("TinEye", _tineye, 75)]
MAX_POR_MOTOR = 25


async def _inversa(ruta):
    from PicImageSearch import Network
    salida = {}
    async with Network(timeout=45) as cliente:
        for nombre, fn, conf in MOTORES:
            try:
                res, url, extra = await asyncio.wait_for(fn(cliente, ruta), timeout=90)
                salida[nombre] = {"ok": True, "res": res[:MAX_POR_MOTOR], "total": len(res), "url": url, "extra": extra,
                                  "conf": conf}
            except Exception as e:  # noqa: BLE001
                motivo = str(e) or type(e).__name__
                if "captcha" in motivo.lower() or "data-state" in motivo:
                    motivo = "pide un captcha o cambió su página"
                log(f"{nombre}: {type(e).__name__}: {e}")
                salida[nombre] = {"ok": False, "motivo": motivo[:200]}
    return salida


CATEGORIAS = {
    "misma": ("Misma foto", 90),
    "editada": ("Misma foto, recortada o editada", 75),
    "parecida": ("Solo parecida", 30),
    "sin_miniatura": ("Sin miniatura para comparar", None),
}


async def _miniaturas(urls):
    """Descarga las miniaturas encontradas (como máximo 2 MB cada una). {url: bytes}"""
    import httpx
    sem = asyncio.Semaphore(6)

    async def una(cliente, u):
        async with sem:
            try:
                r = await cliente.get(u, timeout=15)
                if r.status_code == 200 and len(r.content) < 2_000_000:
                    return u, r.content
            except Exception as e:  # noqa: BLE001
                log(f"miniatura {u[:80]}: {type(e).__name__}")
            return u, None

    async with httpx.AsyncClient(follow_redirects=True, headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"}) as c:
        return dict(await asyncio.gather(*(una(c, u) for u in urls)))


def comparar(contenido, ph_propio, dh_propio):
    """(categoría, similitud %, distancia, miniatura JPEG en base64, (phash, dhash) de la encontrada)."""
    import base64
    try:
        img = _abrir(contenido)
        huella = (phash(img), dhash(img))
        dist = min(distancia(huella[0], ph_propio), distancia(huella[1], dh_propio))
        img.thumbnail((320, 320))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=82)
        b64 = base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        return "sin_miniatura", None, None, None, None
    cat = "misma" if dist <= 8 else "editada" if dist <= 20 else "parecida"
    # 0 bits distintos = 100 %; dos fotos sin relación suelen estar en torno a 32 bits (≈ 30 %)
    return cat, max(0, round(100 * (1 - (min(dist, 40) / 40) ** 1.5))), dist, b64, huella


def _limpiar_url(u):
    """Quita los parámetros de seguimiento que añaden los buscadores (utm_*, yandex…)."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    try:
        x = urlsplit(u)
        q = [(k, v) for k, v in parse_qsl(x.query, keep_blank_values=True)
             if not k.lower().startswith(("utm_", "fbclid", "gclid", "yclid"))]
        return urlunsplit((x.scheme, x.netloc, x.path, urlencode(q), x.fragment))
    except ValueError:
        return u


def _misma_imagen(a, b):
    """¿Dos miniaturas encontradas son la misma imagen? (para no repetirla una vez por página)."""
    return a and b and min(distancia(a[0], b[0]), distancia(a[1], b[1])) <= 6


def inversa(ruta, extra):
    with open(ruta, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    id_img = f"imagen:{sha}"
    try:
        propia = _abrir(ruta)
        ph_propio, dh_propio = phash(propia), dhash(propia)
    except Exception:  # noqa: BLE001
        ph_propio = dh_propio = None
    resultados = asyncio.run(_inversa(ruta))
    avisos, items, paginas = [], [], {}
    for motor, r in resultados.items():
        if not r["ok"]:
            no_consultada(motor, r["motivo"])
            avisos.append(f"{motor}: no se pudo consultar ({r['motivo']}). No significa que no haya coincidencias.")
            continue
        consultada()
        avisos.append(f"{motor}: consultado, {r['total']} página(s) con la imagen" +
                      (f" (se muestran {MAX_POR_MOTOR})" if r["total"] > MAX_POR_MOTOR else "") +
                      (f". Resultados completos: {r['url']}" if r.get("url") else "."))
        for x in r["res"]:
            if not (x.get("url") or "").startswith("http"):
                continue
            p = paginas.setdefault(_norm(x["url"]), {"url": x["url"], "motores": [], "conf": 0, "datos": {}})
            p["motores"].append(motor)
            p["conf"] = max(p["conf"], r["conf"])
            for k, v in x.items():
                if v and k not in p["datos"]:
                    p["datos"][k] = v
        ex = r.get("extra") or {}
        if ex.get("suposicion"):
            items.append(item("dato", f"Bing cree que la imagen muestra: {ex['suposicion']}",
                              "Es la descripción que Bing propone para la imagen. Úsala como idea para buscar, no como prueba.",
                              url=r.get("url"), confianza=35, datos={"motor": motor, "entidades": [], "relaciones": []}))
        for e in ex.get("entidades") or []:
            perfiles = [p for p in e.get("perfiles") or [] if (p.get("url") or "").startswith("http")]
            items.append(item("perfil", f"Bing la relaciona con: {e['nombre']}",
                              (e.get("descripcion") or "") + "\nBing reconoce a personajes conocidos; con una persona "
                              "corriente puede equivocarse.",
                              url=perfiles[0]["url"] if perfiles else r.get("url"),
                              fuentes=[p["url"] for p in perfiles], confianza=40,
                              datos={"motor": motor, "nombre": e["nombre"],
                                     "entidades": [entidad("persona", e["nombre"])],
                                     "relaciones": [relacion(f"persona:{e['nombre']}", id_img, "aparece_en", segun="Bing")]}))
    if not any(r["ok"] for r in resultados.values()):
        return emitir(HERRAMIENTA["inversa"], [], avisos,
                      error="Ningún buscador respondió (Yandex, Bing y TinEye). Prueba con las búsquedas preparadas, a mano.")

    minis = asyncio.run(_miniaturas([p["datos"]["miniatura"] for p in paginas.values()
                                     if (p["datos"].get("miniatura") or "").startswith("http")])) if ph_propio else {}
    # 1) Cada página con su comparación. 2) Las páginas que muestran la MISMA imagen encontrada se
    # juntan en una sola coincidencia: «esta foto aparece en estas N páginas».
    grupos = []
    for p in paginas.values():
        d = p["datos"]
        cat, similitud, dist, b64, huella = (comparar(minis[d["miniatura"]], ph_propio, dh_propio)
                                             if minis.get(d.get("miniatura")) else ("sin_miniatura", None, None, None, None))
        pag = {"url": _limpiar_url(p["url"]), "sitio": d.get("sitio") or urlparse(p["url"]).netloc.removeprefix("www."),
               "titulo": d.get("titulo"), "texto": d.get("texto"), "visto": d.get("visto"),
               "motores": list(dict.fromkeys(p["motores"])), "imagen": d.get("imagen")}
        g = next((g for g in grupos if (huella and _misma_imagen(g["huella"], huella))
                  or (d.get("imagen") and d.get("imagen") == g.get("imagen"))), None)
        if g is None:
            g = {"huella": huella, "imagen": d.get("imagen"), "cat": cat, "similitud": similitud, "dist": dist,
                 "b64": b64, "medidas": d.get("medidas"), "miniatura": d.get("miniatura"), "conf": p["conf"],
                 "paginas": []}
            grupos.append(g)
        g["paginas"].append(pag)
        g["conf"] = max(g["conf"], p["conf"])

    for g in grupos:
        paginas_g = g["paginas"]
        motores = list(dict.fromkeys(m for x in paginas_g for m in x["motores"]))
        sitios = list(dict.fromkeys(x["sitio"] for x in paginas_g))
        etiqueta, conf = CATEGORIAS[g["cat"]]
        conf = min(95, (conf or g["conf"]) + 5 * (len(motores) - 1))
        vistos = sorted(str(x["visto"])[:10] for x in paginas_g if x.get("visto"))
        principal = next((x for x in paginas_g if "TinEye" in x["motores"]), paginas_g[0])
        donde = sitios[0] if len(sitios) == 1 else f"{len(sitios)} webs"
        titulo = f"{etiqueta} · en {donde}" + (f" ({len(paginas_g)} páginas)" if len(paginas_g) > 1 else "")
        lineas = [f"Por qué sale: la encontró {', '.join(motores)}" +
                  (f"; se parece a tu imagen un {g['similitud']} %" if g["similitud"] is not None
                   else "; no se pudo descargar la imagen encontrada para compararla") + "."]
        if vistos:
            lineas.append(f"Publicada al menos desde el {vistos[0]} (primera vez que la vio TinEye).")
        lineas.append(f"Aparece en {len(paginas_g)} página(s):")
        for x in paginas_g[:12]:
            lineas.append(f"· {x['sitio']}" + (f" — {x['titulo'][:120]}" if x.get("titulo") else ""))
        if len(paginas_g) > 12:
            lineas.append(f"· … y {len(paginas_g) - 12} más")
        pistas, ents, rels = [], [], []
        for x in paginas_g:
            ents.append(entidad("web", x["url"], sitio=x["sitio"]))
            rels.append(relacion(id_img, f"web:{x['url']}", "aparece_en", motores=x["motores"], visto=x.get("visto"),
                                 parecido=g["similitud"], categoria=g["cat"]))
            a = alias_de(x["url"])
            if a and a[0].lower() not in {pp["valor"].lower() for pp in pistas}:
                pistas.append({"tipo": "alias", "valor": a[0], "motivo": f"Cuenta de {a[1]} donde aparece la imagen"})
                ents.append(entidad("cuenta", f"{a[1]}/{a[0]}", red=a[1], alias=a[0]))
                rels.append(relacion(f"cuenta:{a[1]}/{a[0]}", f"web:{x['url']}", "publica"))
        items.append(item("coincidencia", titulo, "\n".join(lineas), url=principal["url"],
                          fuentes=[x["url"] for x in paginas_g] + ([g["imagen"]] if g.get("imagen") else []),
                          publicado_por=", ".join(sitios[:3]) + (" …" if len(sitios) > 3 else ""),
                          confianza=conf, pistas=pistas,
                          datos={"categoria": g["cat"], "similitud": g["similitud"], "distancia": g["dist"],
                                 "motores": motores, "sitio": sitios[0], "sitios": sitios, "paginas": paginas_g,
                                 "visto": vistos[0] if vistos else None, "imagen": g.get("imagen"),
                                 "medidas": g.get("medidas"), "miniatura_url": g.get("miniatura"),
                                 "miniatura_b64": g["b64"], "entidades": ents, "relaciones": rels}))
    orden = {"misma": 0, "editada": 1, "sin_miniatura": 2, "parecida": 3}
    items.sort(key=lambda x: (orden.get(x["datos"].get("categoria"), 4), -(x["datos"].get("similitud") or 0)))
    avisos.append("La imagen se envió a Yandex, Bing y TinEye para esta búsqueda.")
    emitir(HERRAMIENTA["inversa"], items, avisos)


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "imagen":
        emitir(HERRAMIENTA.get(FUENTE, "?"), error="Uso: run.py imagen <ruta> [extra_json]")
        sys.exit(2)
    ruta = sys.argv[2]
    try:
        extra = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
    except ValueError:
        extra = {}
    if not os.path.isfile(ruta):
        emitir(HERRAMIENTA.get(FUENTE, "?"), error="No llegó la imagen al contenedor.")
        sys.exit(1)
    if FUENTE == "inversa":
        inversa(ruta, extra)
    else:
        metadatos(ruta, extra)


if __name__ == "__main__":
    main()
