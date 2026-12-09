"""Lanza cada herramienta en un contenedor efímero y guarda sus hallazgos."""
import io
import json
import os
import re
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import docker
from docker.errors import DockerException, ImageNotFound, NotFound

from . import ajustes, db, evidencias, imagenes

MARCA = "@@SABUESO@@"

HERRAMIENTAS = {
    "maigret": {"nombre": "Maigret", "tipos": ["alias"], "timeout": 1000,
                "descripcion": "Busca el alias en ~500 sitios populares y extrae datos del perfil."},
    "sherlock": {"nombre": "Sherlock", "tipos": ["alias"], "timeout": 1000,
                 "descripcion": "Comprueba el alias en ~400 redes sociales y webs."},
    "whatsmyname": {"nombre": "WhatsMyName", "tipos": ["alias"], "timeout": 600,
                    "descripcion": "Usa la base de firmas de WhatsMyName (~650 sitios)."},
    "holehe": {"nombre": "Holehe", "tipos": ["correo"], "timeout": 600,
               "descripcion": "Averigua en qué servicios está registrado un correo, sin avisar al titular."},
    "ghunt": {"nombre": "GHunt", "tipos": ["correo"], "timeout": 400,
              "descripcion": "Datos públicos de la cuenta de Google (requiere iniciar sesión una vez).",
              "volumenes": {"sabueso_ghunt": {"bind": "/root/.malfrats", "mode": "rw"}}},
    "h8mail": {"nombre": "h8mail", "tipos": ["correo"], "timeout": 600,
               "descripcion": "Busca el correo en bases de filtraciones (usa las claves de credenciales.env).",
               "entorno": ["H8_"]},
    "filtraciones": {"nombre": "Filtraciones", "tipos": ["correo"], "timeout": 180,
                     "descripcion": "Filtraciones en las que aparece el correo y qué datos se expusieron (XposedOrNot y LeakCheck, gratis y sin clave)."},
    "perfiles": {"nombre": "Perfiles enlazados", "tipos": ["correo", "alias"], "timeout": 180,
                 "descripcion": "Relaciona correos y alias: Gravatar, GitHub, GitLab, Keybase y Duolingo.",
                 "entorno": ["GITHUB_TOKEN"]},
    "buscaweb": {"nombre": "Búsqueda web", "tipos": ["correo", "telefono", "alias"], "timeout": 300,
                 "descripcion": "Busca el dato exacto en la web (DuckDuckGo, Bing, Brave…) y solo muestra páginas que lo contienen.",
                 "entorno": ["REGION_TELEFONO"]},
    "phoneinfoga": {"nombre": "PhoneInfoga", "tipos": ["telefono"], "timeout": 400,
                    "descripcion": "Datos de numeración y búsquedas preparadas del teléfono.",
                    "entorno": ["REGION_TELEFONO"]},
    "ignorant": {"nombre": "Ignorant", "tipos": ["telefono"], "timeout": 400,
                 "descripcion": "Comprueba si el teléfono está asociado a Instagram, Snapchat o Amazon.",
                 "entorno": ["REGION_TELEFONO"]},
}
# Búsqueda por nombre: una misma imagen (sabueso/nombre) con cinco fuentes, que pasan
# por el buscador local SearXNG. Cada fuente es una herramienta para poder elegirla.
NOMBRE = {
    "web": ("Web general", "Busca el nombre (y sus variantes) en la web con el buscador local SearXNG."),
    "linkedin": ("LinkedIn", "Perfiles profesionales de LinkedIn con ese nombre: cargo, empresa y ciudad."),
    "oficial": ("Boletines y BORME", "BOE, boletines autonómicos y provinciales, y cargos en empresas (BORME)."),
    "documentos": ("Documentos", "PDF y documentos públicos donde aparece el nombre (listas, actas, currículos…)."),
    "redes": ("Redes sociales", "Cuentas de Facebook, Instagram, X y TikTok con ese nombre."),
}
RED_BUSCADOR = "sabueso_buscador"
CONTENEDOR_BUSCADOR = "sabueso-searxng"
for _f, (_n, _d) in NOMBRE.items():
    HERRAMIENTAS[f"nombre_{_f}"] = {"nombre": _n, "tipos": ["nombre"], "timeout": 300, "descripcion": _d,
                                    "imagen": "sabueso/nombre:latest", "red": RED_BUSCADOR,
                                    "fijo": {"SABUESO_FUENTE": _f}}
# Búsqueda por imagen: una imagen (sabueso/imagen) con dos fuentes. La imagen se copia dentro del
# contenedor antes de arrancarlo. Los metadatos se leen sin red; la búsqueda inversa envía la imagen
# fuera: viene marcada, con aviso, y se puede desmarcar en cada búsqueda.
HERRAMIENTAS["imagen_metadatos"] = {
    "nombre": "Metadatos (EXIF)", "tipos": ["imagen"], "timeout": 300, "imagen": "sabueso/imagen:latest",
    "sin_red": True, "archivo": True, "fijo": {"SABUESO_FUENTE": "metadatos"},
    "descripcion": "Huella (SHA-256 y hash perceptual), cámara, fechas, GPS, autor y señales de edición. "
                   "Se ejecuta sin conexión: la imagen no sale del equipo."}
HERRAMIENTAS["imagen_inversa"] = {
    "nombre": "Búsqueda inversa", "tipos": ["imagen"], "timeout": 400, "imagen": "sabueso/imagen:latest",
    "archivo": True, "fijo": {"SABUESO_FUENTE": "inversa"},
    "aviso": "Envía la imagen a Yandex, Bing y TinEye.",
    "descripcion": "Páginas donde aparece la imagen según Yandex, Bing y TinEye. Envía la imagen a esos servicios."}
# Búsqueda de empresas: una imagen (sabueso/empresa) con tres fuentes. BORME y directorios pasan por el
# buscador local SearXNG para encontrar las páginas; OpenCorporates necesita token y viene desmarcada sin él.
EMPRESA = {
    "borme": ("Registro mercantil (BORME)", "Lee los BORME donde sale la empresa: constitución, domicilio, objeto, "
              "capital, nombramientos y ceses de administradores y apoderados.", RED_BUSCADOR, 400),
    "directorios": ("Directorios y CIF", "Fichas en infocif, empresia, librebor…: CIF (con su dígito de control y VIES) "
                    "y posible web oficial.", RED_BUSCADOR, 300),
    "opencorporates": ("OpenCorporates", "Datos registrales y cargos desde la API de OpenCorporates (necesita token).",
                       None, 200),
    "redes": ("Redes sociales", "Perfiles de la empresa en LinkedIn, Facebook, Instagram, X, YouTube y TikTok "
              "(buscador local).", RED_BUSCADOR, 300),
    "sanciones": ("Listas de sanciones", "Comprueba si aparece en las listas de sanciones de la UE, la ONU y OFAC "
                  "(EE. UU.). También en la búsqueda por nombre.", None, 300),
}
for _f, (_n, _d, _red, _t) in EMPRESA.items():
    HERRAMIENTAS[f"empresa_{_f}"] = {"nombre": _n, "tipos": ["empresa"], "timeout": _t, "descripcion": _d,
                                     "imagen": "sabueso/empresa:latest", "red": _red, "fijo": {"SABUESO_FUENTE": _f}}
HERRAMIENTAS["empresa_sanciones"]["tipos"] = ["empresa", "nombre"]
HERRAMIENTAS["empresa_opencorporates"].update(entorno=["OPENCORPORATES_"], requiere="Necesita un token de OpenCorporates")
# Búsqueda por dominio: una imagen (sabueso/dominio) con tres fuentes, sin pasar por el buscador.
DOMINIO = {
    "whois": ("Whois / RDAP", "Titular (si no está oculto), registrador, fechas de alta y caducidad, servidores DNS "
              "y correos de contacto.", 200),
    "dns": ("DNS y alojamiento", "Registros DNS: dónde está alojada la web, proveedor de correo y servicios verificados "
            "(Google, Microsoft, Meta…). De cada IP, su red y su dueño.", 200),
    "subdominios": ("Subdominios", "Subdominios que aparecen en los certificados públicos (crt.sh y Cert Spotter) "
                    "y cuáles siguen activos.", 400),
    "web": ("Web actual", "Lee la portada, el aviso legal y el contacto: redes sociales enlazadas, titular, CIF, "
            "correos y teléfonos.", 200),
    "historico": ("Histórico (Wayback)", "Desde cuándo existe la web y sus copias antiguas en Internet Archive: "
                  "titular, correos, teléfonos y redes que tenía antes.", 400),
}
for _f, (_n, _d, _t) in DOMINIO.items():
    HERRAMIENTAS[f"dominio_{_f}"] = {"nombre": _n, "tipos": ["dominio"], "timeout": _t, "descripcion": _d,
                                     "imagen": "sabueso/dominio:latest", "fijo": {"SABUESO_FUENTE": _f}}
# Correos y empleados de un dominio: theHarvester, buscador local, LinkedIn y Hunter.io (si hay clave).
HERRAMIENTAS["dominio_correos"] = {
    "nombre": "Correos y empleados", "tipos": ["dominio"], "timeout": 700, "imagen": "sabueso/correos:latest",
    "red": RED_BUSCADOR, "entorno": ["H8_HUNTERIO"],
    "descripcion": "Correos publicados del dominio (theHarvester, buscadores y Hunter.io si tienes clave), empleados "
                   "con perfil de LinkedIn y el patrón de los correos, con el correo probable de cada empleado."}
for _k, _h in HERRAMIENTAS.items():
    _h.setdefault("imagen", f"sabueso/{_k}:latest")
HERRAMIENTAS["maigret"]["entorno"] = ["MAIGRET_TOP_SITES"]
HERRAMIENTAS["h8mail"]["requiere"] = "Necesita al menos una clave de filtraciones"
HERRAMIENTAS["ghunt"]["requiere"] = "Necesita conectar una cuenta de Google"
HERRAMIENTAS["whatsmyname"]["entorno"] = ["WMN_NSFW"]

_pool = ThreadPoolExecutor(max_workers=int(os.environ.get("SABUESO_PARALELO", "4")))
_cliente = None
_cliente_lock = threading.Lock()


def cliente():
    global _cliente
    with _cliente_lock:
        if _cliente is None:
            _cliente = docker.from_env()
        return _cliente


def disponibles():
    """Qué imágenes están construidas."""
    estado = {}
    try:
        c = cliente()
        for k, h in HERRAMIENTAS.items():
            try:
                c.images.get(h["imagen"])
                estado[k] = True
            except ImageNotFound:
                estado[k] = False
    except DockerException:
        return {k: False for k in HERRAMIENTAS}
    return estado


def _entorno(h):
    return {**ajustes.entorno(h.get("entorno", [])), **h.get("fijo", {})}


def _buscador_listo():
    """Comprueba que SearXNG está encendido (y lo enciende si estaba parado)."""
    try:
        ct = cliente().containers.get(CONTENEDOR_BUSCADOR)
    except NotFound:
        raise RuntimeError("El buscador local (SearXNG) no está instalado. Ejecuta ./sabueso.sh arrancar (sabueso.bat arrancar en Windows) "
                           "para crearlo y vuelve a buscar.")
    if ct.status != "running":
        ct.start()
        time.sleep(6)  # SearXNG tarda unos segundos en aceptar consultas


# ---------- Sesión de GHunt (desde la web) ----------
def _ghunt(args, env=None, timeout=200):
    h = HERRAMIENTAS["ghunt"]
    ct = cliente().containers.run(h["imagen"], args, detach=True, environment=env or {},
                                  volumes=h["volumenes"], labels={"sabueso.ejecucion": "ghunt-sesion"})
    try:
        res = ct.wait(timeout=timeout)
        return res.get("StatusCode", 1), ct.logs(stdout=True, stderr=False).decode("utf-8", "replace")
    finally:
        ct.remove(force=True)


_ghunt_cache = {"t": 0.0, "v": None}


def ghunt_estado(forzar=False):
    """Consulta (con caché de 60 s) si hay sesión de GHunt guardada."""
    import time
    if not forzar and _ghunt_cache["v"] is not None and time.time() - _ghunt_cache["t"] < 60:
        return _ghunt_cache["v"]
    try:
        _, out = _ghunt(["estado"], timeout=60)
        v = json.loads(out.strip().splitlines()[-1])
    except ImageNotFound:
        v = {"conectado": False, "error": "La imagen de GHunt no está construida."}
    except Exception as e:  # noqa: BLE001
        v = {"conectado": False, "error": str(e)[:200]}
    _ghunt_cache.update(t=time.time(), v=v)
    return v


def ghunt_conectar(texto):
    codigo, out = _ghunt(["login"], env={"GHUNT_LOGIN_DATA": texto})
    ghunt_estado(forzar=True)
    return codigo == 0, out.strip()


def ghunt_desconectar():
    _ghunt(["salir"], timeout=60)
    ghunt_estado(forzar=True)


def recuperar_interrumpidas():
    db.ejecutar("UPDATE ejecuciones SET estado='error', resultado='no_consultado', "
                "error='Interrumpida al reiniciar Sabueso', fin=? "
                "WHERE estado IN ('pendiente','ejecutando')", db.ahora())
    db.ejecutar("UPDATE evidencias SET estado='error', error='Interrumpida al reiniciar Sabueso' "
                "WHERE estado IN ('pendiente','capturando')")
    try:
        for ct in cliente().containers.list(all=True, filters={"label": "sabueso.ejecucion"}):
            ct.remove(force=True)
    except DockerException:
        pass


def lanzar(ejecucion_id: int):
    _pool.submit(_ejecutar, ejecucion_id)


def _ejecutar(ejecucion_id: int):
    e = db.una("SELECT e.*, b.tipo, b.valor, b.extra, b.caso_id FROM ejecuciones e "
               "JOIN busquedas b ON b.id = e.busqueda_id WHERE e.id = ?", ejecucion_id)
    if not e:
        return  # se borró antes de empezar
    h = HERRAMIENTAS.get(e["herramienta"])
    if not h:
        _fallo(ejecucion_id, f"La herramienta «{e['herramienta']}» ya no existe en esta versión de Sabueso.")
        return
    args = [e["tipo"], e["valor"]]
    archivo = None
    if h.get("archivo"):  # búsqueda por imagen: la herramienta recibe la ruta de la copia
        archivo = imagenes.de_busqueda({**e, "id": e["busqueda_id"]})
        args = [e["tipo"], f"/entrada/{e['valor']}.{(e.get('extra') or {}).get('ext', 'img')}"]
    # El contexto de la pista de origen es para la persona, no para la herramienta.
    extra = {k: v for k, v in (e.get("extra") or {}).items() if k != "contexto"}
    if extra:
        args.append(json.dumps(extra, ensure_ascii=False))
    fijo = "".join(f"-e {k}={v} " for k, v in h.get("fijo", {}).items())
    red = "--network none " if h.get("sin_red") else f"--network {h['red']} " if h.get("red") else ""
    copia = f"-v data/imagenes/{e['caso_id']}/{os.path.basename(args[1])}:{args[1]}:ro " if archivo else ""
    comando = f"docker run --rm {red}{copia}{fijo}{h['imagen']} " + " ".join(
        a if re.fullmatch(r"[\w@.+\-/]+", a) else "'" + a.replace("'", "'\\''") + "'" for a in args)
    db.ejecutar("UPDATE ejecuciones SET estado='ejecutando', inicio=?, comando=? WHERE id=?",
                db.ahora(), comando, ejecucion_id)
    ct = None
    entorno = _entorno(h)
    if h.get("fijo", {}).get("SABUESO_FUENTE"):  # qué otras fuentes de nombre se lanzaron a la vez
        hermanas = db.todas("SELECT herramienta FROM ejecuciones WHERE busqueda_id=?", e["busqueda_id"])
        entorno["SABUESO_FUENTES_ACTIVAS"] = ",".join(
            HERRAMIENTAS[x["herramienta"]]["fijo"]["SABUESO_FUENTE"] for x in hermanas
            if HERRAMIENTAS.get(x["herramienta"], {}).get("fijo", {}).get("SABUESO_FUENTE"))
    try:
        if h.get("red"):
            _buscador_listo()
        if h.get("archivo") and not archivo:
            raise RuntimeError("La imagen de esta búsqueda ya no está en data/imagenes.")
        red_ct = {"network_mode": "none"} if h.get("sin_red") else {"network": h.get("red")}
        ct = cliente().containers.create(
            h["imagen"], args, environment=entorno, volumes=h.get("volumenes"),
            labels={"sabueso.ejecucion": str(ejecucion_id)},
            name=f"sabueso-ejecucion-{ejecucion_id}", mem_limit="1g", **red_ct,
        )
        if archivo:  # se copia dentro (sin montar carpetas): funciona igual con Docker Desktop en Windows
            ct.put_archive("/entrada", _tar(archivo, os.path.basename(args[1])))
        ct.start()
        res = ct.wait(timeout=h["timeout"])
        salida = ct.logs(stdout=True, stderr=False).decode("utf-8", "replace")
        registro = ct.logs(stdout=False, stderr=True).decode("utf-8", "replace")[-20000:]
        linea = next((l for l in reversed(salida.splitlines()) if l.startswith(MARCA)), None)
        if not linea:
            raise RuntimeError(f"La herramienta terminó sin resultados (código {res.get('StatusCode')}). "
                               + registro[-400:])
        r = json.loads(linea[len(MARCA):])
        _guardar(e, r, registro, evidencias.sha256(linea.encode("utf-8")))
    except ImageNotFound:
        _fallo(ejecucion_id, f"La imagen {h['imagen']} no está construida. Ejecuta ./sabueso.sh construir (sabueso.bat construir en Windows)")
    except Exception as ex:  # noqa: BLE001
        msg = str(ex)
        if "Read timed out" in msg or "timed out" in msg.lower():
            msg = f"Se superó el tiempo máximo ({h['timeout']} s)."
        _fallo(ejecucion_id, msg[:1500])
    finally:
        if ct is not None:
            try:
                ct.remove(force=True)
            except DockerException:
                pass


def _tar(ruta, nombre):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = t.gettarinfo(str(ruta), arcname=nombre)
        info.uid = info.gid = 0
        info.mode = 0o444
        with open(ruta, "rb") as f:
            t.addfile(info, f)
    return buf.getvalue()


def _fallo(ejecucion_id, msg):
    # Un fallo de la ejecución (imagen sin construir, tiempo agotado…) nunca es «no encontrado».
    db.ejecutar("UPDATE ejecuciones SET estado='error', resultado='no_consultado', error=?, fin=? WHERE id=?",
                msg, db.ahora(), ejecucion_id)


def _resultado(r):
    """Resultado de la ejecución. Las imágenes antiguas no lo traen: se deduce sin suponer «no encontrado»."""
    if r.get("resultado") in ("encontrado", "no_encontrado", "incompleto", "no_consultado"):
        return r["resultado"]
    if r.get("error"):
        return "no_consultado"
    return "encontrado" if r.get("items") else "sin_cobertura"


def _guardar(e, r, registro, salida_sha256=None):
    if not db.una("SELECT id FROM ejecuciones WHERE id=?", e["id"]):
        return  # el usuario borró la búsqueda mientras se ejecutaba
    nuevas = []
    with db.tx() as c:
        orden = c.execute("SELECT COALESCE(MAX(orden),0) FROM hallazgos WHERE caso_id=?",
                          (e["caso_id"],)).fetchone()[0]
        for it in r.get("items", []):
            orden += 1
            f = {"caso_id": e["caso_id"], "ejecucion_id": e["id"], "orden": orden,
                 "herramienta": HERRAMIENTAS.get(e["herramienta"], {}).get("nombre", e["herramienta"]), "tipo": it.get("tipo", "dato"),
                 "titulo": (it.get("titulo") or "")[:500], "detalle": (it.get("detalle") or "")[:4000],
                 "url": it.get("url"), "fuentes": it.get("fuentes") or [],
                 "publicado_por": it.get("publicado_por", ""), "confianza": int(it.get("confianza", 50)),
                 "pistas": it.get("pistas") or [],
                 # Las miniaturas de la búsqueda inversa se guardan como archivo, no dentro de la ficha.
                 "datos": imagenes.sacar_miniatura(it.get("datos") or {}, e["caso_id"], e["id"], orden),
                 "creado": db.ahora()}
            # Ida y vuelta por JSON: la huella se calcula sobre lo mismo que se lee luego de la base de datos.
            for k in ("fuentes", "pistas", "datos"):
                f[k] = json.loads(json.dumps(f[k], ensure_ascii=False, default=str))
            hid = c.execute(
                "INSERT INTO hallazgos (caso_id, ejecucion_id, orden, herramienta, tipo, titulo, detalle, url,"
                " fuentes, publicado_por, confianza, pistas, datos, creado, huella)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f["caso_id"], f["ejecucion_id"], f["orden"], f["herramienta"], f["tipo"], f["titulo"],
                 f["detalle"], f["url"], json.dumps(f["fuentes"], ensure_ascii=False), f["publicado_por"],
                 f["confianza"], json.dumps(f["pistas"], ensure_ascii=False),
                 json.dumps(f["datos"], ensure_ascii=False), f["creado"], evidencias.huella(f))).lastrowid
            capturable = _capturable(f["url"])
            c.execute("INSERT INTO evidencias (hallazgo_id, estado, url) VALUES (?,?,?)",
                      (hid, "pendiente" if capturable else "sin_url", f["url"] if capturable else None))
            if capturable:
                nuevas.append(hid)
        c.execute("UPDATE ejecuciones SET estado=?, resultado=?, cobertura=?, salida_sha256=?, error=?, avisos=?,"
                  " registro=?, fin=? WHERE id=?",
                  ("error" if r.get("error") else "ok", _resultado(r),
                   json.dumps(r.get("cobertura") or {}, ensure_ascii=False), salida_sha256, r.get("error"),
                   json.dumps(r.get("avisos") or [], ensure_ascii=False), registro, db.ahora(), e["id"]))
    if nuevas and capturas_automaticas():
        capturar(nuevas)


# ---------- Capturas de las páginas de cada ficha ----------
IMAGEN_CAPTURA = "sabueso/captura:latest"
LOTE_CAPTURAS = 25
_pool_capturas = ThreadPoolExecutor(max_workers=1)  # de una en una: no compiten con las búsquedas


def _capturable(url):
    return isinstance(url, str) and re.match(r"https?://[^/\s]+\.[^/\s]+", url) is not None


def capturas_automaticas():
    return ajustes.cargar().get("CAPTURAS_AUTO", "1") == "1"


def captura_disponible():
    try:
        cliente().images.get(IMAGEN_CAPTURA)
        return True
    except (ImageNotFound, DockerException):
        return False


def capturar(hallazgo_ids):
    """Pone en cola la captura de estas fichas (por lotes, en un único contenedor por lote)."""
    ids = list(hallazgo_ids)
    for i in range(0, len(ids), LOTE_CAPTURAS):
        _pool_capturas.submit(_capturar, ids[i:i + LOTE_CAPTURAS])


def _capturar(ids):
    import io
    import tarfile
    filas = [f for f in (db.una("SELECT v.*, h.caso_id FROM evidencias v JOIN hallazgos h ON h.id=v.hallazgo_id "
                                "WHERE v.hallazgo_id=? AND v.estado='pendiente'", i) for i in ids) if f]
    if not filas:
        return
    for f in filas:
        db.ejecutar("UPDATE evidencias SET estado='capturando' WHERE hallazgo_id=?", f["hallazgo_id"])
    pedidos = [{"id": f["hallazgo_id"], "url": f["url"]} for f in filas]
    ct = None
    try:
        ct = cliente().containers.run(
            IMAGEN_CAPTURA, [], detach=True, environment={"SABUESO_CAPTURAS": json.dumps(pedidos)},
            labels={"sabueso.ejecucion": "captura"}, mem_limit="1500m", shm_size="512m")
        ct.wait(timeout=90 + 40 * len(pedidos))
        salida = ct.logs(stdout=True, stderr=False).decode("utf-8", "replace")
        linea = next((l for l in reversed(salida.splitlines()) if l.startswith(MARCA)), None)
        if not linea:
            raise RuntimeError("La herramienta de capturas terminó sin resultados.")
        resultados = {r["id"]: r for r in json.loads(linea[len(MARCA):]).get("capturas", [])}
        flujo, _ = ct.get_archive("/salida")
        tar = tarfile.open(fileobj=io.BytesIO(b"".join(flujo)))
        archivos = {os.path.basename(m.name): m for m in tar.getmembers() if m.isfile()}
        for f in filas:
            hid, r = f["hallazgo_id"], resultados.get(f["hallazgo_id"]) or {}
            if not db.una("SELECT hallazgo_id FROM evidencias WHERE hallazgo_id=?", hid):
                continue  # la ficha se borró mientras tanto
            guardados = {}
            if r.get("archivo"):  # la captura nueva sustituye a la anterior
                evidencias.borrar_archivos([f])
            for clave in ("archivo", "html"):
                nombre = os.path.basename(r.get(clave) or "")
                if nombre and nombre in archivos:
                    destino = os.path.join(evidencias.carpeta_caso(f["caso_id"]), nombre)
                    with tar.extractfile(archivos[nombre]) as src, open(destino, "wb") as dst:
                        dst.write(src.read())
                    # La huella la calcula la web sobre el archivo guardado, no se fía de la del contenedor.
                    guardados[clave] = (os.path.relpath(destino, evidencias.DIR), evidencias.sha256_archivo(destino))
            if "archivo" in guardados:
                db.ejecutar("UPDATE evidencias SET estado='ok', url_final=?, titulo=?, http=?, archivo=?, sha256=?,"
                            " html=?, html_sha256=?, tipo=?, fecha=?, error=NULL WHERE hallazgo_id=?",
                            r.get("url_final"), (r.get("titulo") or "")[:300], r.get("http"),
                            *guardados["archivo"], *(guardados.get("html") or (None, None)),
                            r.get("tipo", "captura"), r.get("fecha") or db.ahora(), hid)
            else:
                # Si ya había una captura anterior, se conserva con su fecha y su huella.
                db.ejecutar("UPDATE evidencias SET estado='error', error=? WHERE hallazgo_id=?",
                            (r.get("error") or "No se pudo capturar la página.")[:500], hid)
    except ImageNotFound:
        _captura_fallida(filas, "La herramienta de capturas no está construida. Ejecuta ./sabueso.sh construir captura (sabueso.bat construir captura en Windows)")
    except Exception as ex:  # noqa: BLE001
        _captura_fallida(filas, str(ex)[:500])
    finally:
        if ct is not None:
            try:
                ct.remove(force=True)
            except DockerException:
                pass


def _captura_fallida(filas, msg):
    for f in filas:
        db.ejecutar("UPDATE evidencias SET estado='error', error=? WHERE hallazgo_id=? AND estado='capturando'",
                    msg, f["hallazgo_id"])
