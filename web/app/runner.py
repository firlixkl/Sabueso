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

from . import ajustes, db, imagenes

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
# fuera y por eso viene desmarcada.
HERRAMIENTAS["imagen_metadatos"] = {
    "nombre": "Metadatos (EXIF)", "tipos": ["imagen"], "timeout": 300, "imagen": "sabueso/imagen:latest",
    "sin_red": True, "archivo": True, "fijo": {"SABUESO_FUENTE": "metadatos"},
    "descripcion": "Huella (SHA-256 y hash perceptual), cámara, fechas, GPS, autor y señales de edición. "
                   "Se ejecuta sin conexión: la imagen no sale del equipo."}
HERRAMIENTAS["imagen_inversa"] = {
    "nombre": "Búsqueda inversa", "tipos": ["imagen"], "timeout": 400, "imagen": "sabueso/imagen:latest",
    "archivo": True, "desmarcada": True, "fijo": {"SABUESO_FUENTE": "inversa"},
    "aviso": "Envía la imagen a Yandex, Bing y TinEye.",
    "descripcion": "Páginas donde aparece la imagen según Yandex, Bing y TinEye. Envía la imagen a esos servicios."}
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
        raise RuntimeError("El buscador local (SearXNG) no está instalado. Ejecuta ./sabueso.sh arrancar "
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
    db.ejecutar("UPDATE ejecuciones SET estado='error', error='Interrumpida al reiniciar Sabueso', fin=? "
                "WHERE estado IN ('pendiente','ejecutando')", db.ahora())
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
    h = HERRAMIENTAS[e["herramienta"]]
    args = [e["tipo"], e["valor"]]
    archivo = None
    if h.get("archivo"):  # búsqueda por imagen: la herramienta recibe la ruta de la copia
        archivo = imagenes.de_busqueda({**e, "id": e["busqueda_id"]})
        args = [e["tipo"], f"/entrada/{e['valor']}.{(e.get('extra') or {}).get('ext', 'img')}"]
    if e.get("extra"):
        args.append(json.dumps(e["extra"], ensure_ascii=False))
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
            if HERRAMIENTAS.get(x["herramienta"], {}).get("fijo"))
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
        _guardar(e, r, registro)
    except ImageNotFound:
        _fallo(ejecucion_id, f"La imagen {h['imagen']} no está construida. Ejecuta ./sabueso.sh construir")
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
    db.ejecutar("UPDATE ejecuciones SET estado='error', error=?, fin=? WHERE id=?", msg, db.ahora(), ejecucion_id)


def _guardar(e, r, registro):
    if not db.una("SELECT id FROM ejecuciones WHERE id=?", e["id"]):
        return  # el usuario borró la búsqueda mientras se ejecutaba
    with db.tx() as c:
        orden = c.execute("SELECT COALESCE(MAX(orden),0) FROM hallazgos WHERE caso_id=?",
                          (e["caso_id"],)).fetchone()[0]
        for it in r.get("items", []):
            orden += 1
            c.execute(
                "INSERT INTO hallazgos (caso_id, ejecucion_id, orden, herramienta, tipo, titulo, detalle, url,"
                " fuentes, publicado_por, confianza, pistas, datos, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (e["caso_id"], e["id"], orden, HERRAMIENTAS[e["herramienta"]]["nombre"], it.get("tipo", "dato"),
                 it.get("titulo", "")[:500], it.get("detalle", "")[:4000], it.get("url"),
                 json.dumps(it.get("fuentes") or [], ensure_ascii=False), it.get("publicado_por", ""),
                 int(it.get("confianza", 50)), json.dumps(it.get("pistas") or [], ensure_ascii=False),
                 json.dumps(it.get("datos") or {}, ensure_ascii=False), db.ahora()))
        c.execute("UPDATE ejecuciones SET estado=?, error=?, avisos=?, registro=?, fin=? WHERE id=?",
                  ("error" if r.get("error") else "ok", r.get("error"),
                   json.dumps(r.get("avisos") or [], ensure_ascii=False), registro, db.ahora(), e["id"]))
