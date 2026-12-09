"""Imágenes de la búsqueda por imagen: se guardan en data/imagenes/<caso>/<sha256>.<ext>.

El original nunca se modifica: su SHA-256 se calcula al recibirlo y la herramienta lo vuelve
a comprobar antes de analizarlo. Al borrar, el archivo se sobrescribe antes de eliminarse.
"""
import base64
import hashlib
import io
import ipaddress
import os
import re
import shutil
import socket
import time
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import db

MAX_BYTES = 25 * 1024 * 1024
BASE = Path(os.path.dirname(db.RUTA)) / "imagenes"

# Firma de los primeros bytes → (extensión, tipo MIME)
_FIRMAS = [
    (rb"^\xff\xd8\xff", "jpg", "image/jpeg"),
    (rb"^\x89PNG\r\n\x1a\n", "png", "image/png"),
    (rb"^GIF8[79]a", "gif", "image/gif"),
    (rb"^RIFF....WEBP", "webp", "image/webp"),
    (rb"^(II\*\x00|MM\x00\*)", "tif", "image/tiff"),
    (rb"^....ftyp(heic|heix|hevc|heim|heis|mif1|msf1)", "heic", "image/heic"),
    (rb"^....ftypavif", "avif", "image/avif"),
    (rb"^BM", "bmp", "image/bmp"),
]
SE_VE_EN_NAVEGADOR = {"jpg", "png", "gif", "webp", "avif", "bmp"}


def formato(contenido):
    for firma, ext, mime in _FIRMAS:
        if re.match(firma, contenido[:16], re.S):
            return ext, mime
    return None, None


def ruta(caso_id, sha, ext):
    return BASE / str(int(caso_id)) / f"{sha}.{ext}"


def _nombre_seguro(nombre, ext):
    nombre = os.path.basename(unquote(nombre or "")).strip()
    nombre = re.sub(r"[\x00-\x1f<>\"\\/|?*]", "_", nombre)[:120]
    return nombre or f"imagen.{ext}"


def guardar(caso_id, contenido, nombre="", url=None):
    """Guarda la imagen y devuelve los datos que acompañan a la búsqueda (busquedas.extra)."""
    if not contenido:
        raise ValueError("No ha llegado ninguna imagen.")
    if len(contenido) > MAX_BYTES:
        raise ValueError("La imagen pesa más de 25 MB.")
    ext, mime = formato(contenido)
    if not ext:
        raise ValueError("Ese archivo no es una imagen reconocible (JPG, PNG, HEIC, WebP, GIF, TIFF, AVIF o BMP).")
    sha = hashlib.sha256(contenido).hexdigest()
    destino = ruta(caso_id, sha, ext)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.exists():
        tmp = destino.with_suffix(".tmp")
        with open(tmp, "wb") as f:
            f.write(contenido)
        os.chmod(tmp, 0o600)
        tmp.replace(destino)
    return {"sha256": sha, "ext": ext, "mime": mime, "bytes": len(contenido),
            "nombre": _nombre_seguro(nombre or (urlparse(url).path if url else ""), ext),
            "origen": "url" if url else "archivo", "url": url, "recibida": db.ahora()}


def _ip_privada(host):
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return True
    except (socket.gaierror, ValueError):
        return False
    return False


class _SoloPublicas(urllib.request.HTTPRedirectHandler):
    """Sigue las redirecciones solo hacia direcciones públicas (una URL pública no puede llevar a la red local)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlparse(newurl)
        if u.scheme not in ("http", "https") or _ip_privada(u.hostname or ""):
            raise ValueError("La URL redirige a una dirección local o privada.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def descargar(url):
    """Descarga la imagen de una URL (como máximo 25 MB). Devuelve (bytes, nombre)."""
    u = urlparse(url or "")
    if u.scheme not in ("http", "https") or not u.netloc:
        raise ValueError("La URL tiene que empezar por http:// o https://.")
    if _ip_privada(u.hostname or ""):
        raise ValueError("Esa URL apunta a una dirección local o privada: descarga la imagen y súbela como archivo.")
    pet = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
        "Accept": "image/avif,image/webp,image/png,image/jpeg,image/*;q=0.8,*/*;q=0.5"})
    try:
        with urllib.request.build_opener(_SoloPublicas).open(pet, timeout=25) as r:  # noqa: S310 (solo http/https)
            datos = r.read(MAX_BYTES + 1)
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"No se pudo descargar la imagen: {str(e)[:200]}") from e
    if len(datos) > MAX_BYTES:
        raise ValueError("La imagen de esa URL pesa más de 25 MB.")
    return datos, os.path.basename(u.path)


def _sobrescribir(p):
    try:
        n = p.stat().st_size
        with open(p, "r+b") as f:
            while n > 0:
                bloque = min(n, 1 << 20)
                f.write(b"\0" * bloque)
                n -= bloque
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    p.unlink(missing_ok=True)


def borrar_carpeta(carpeta):
    if not carpeta.exists():
        return
    for p in carpeta.rglob("*"):
        if p.is_file():
            _sobrescribir(p)
    shutil.rmtree(carpeta, ignore_errors=True)


def borrar_caso(caso_id):
    borrar_carpeta(BASE / str(int(caso_id)))


def borrar_todo():
    borrar_carpeta(BASE)


def borrar_si_no_se_usa(b):
    p = ruta(b["caso_id"], b["valor"], (b.get("extra") or {}).get("ext", "")) if b.get("tipo") == "imagen" else None
    if p and p.exists() and not db.una("SELECT id FROM busquedas WHERE caso_id=? AND tipo='imagen' AND valor=?",
                                       b["caso_id"], b["valor"]):
        _sobrescribir(p)


def _dir_coincidencias(caso_id, ejecucion_id):
    return BASE / str(int(caso_id)) / "coincidencias" / str(int(ejecucion_id))


def sacar_miniatura(datos, caso_id, ejecucion_id, n):
    """Guarda en disco la miniatura que trae una coincidencia (base64) y deja en la ficha su ruta y su SHA-256."""
    b64 = datos.pop("miniatura_b64", None) if isinstance(datos, dict) else None
    if not b64:
        return datos
    try:
        contenido = base64.b64decode(b64)
    except ValueError:
        return datos
    if formato(contenido)[0] != "jpg":
        return datos
    d = _dir_coincidencias(caso_id, ejecucion_id)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{int(n)}.jpg"
    p.write_bytes(contenido)
    os.chmod(p, 0o600)
    datos["miniatura"] = str(p.relative_to(BASE))
    datos["miniatura_sha256"] = hashlib.sha256(contenido).hexdigest()
    return datos


def ruta_miniatura(relativa):
    base = BASE.resolve()
    p = (BASE / (relativa or "")).resolve()
    return p if relativa and str(p).startswith(str(base) + os.sep) and p.is_file() else None


def miniatura_uri(relativa):
    p = ruta_miniatura(relativa)
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode() if p else None


def borrar_coincidencias(caso_id, ejecuciones):
    for eid in ejecuciones:
        borrar_carpeta(_dir_coincidencias(caso_id, eid))


def limpiar_huerfanas():
    """Borra las imágenes que ya no usa ninguna búsqueda (p. ej. si Sabueso se cerró a medias)."""
    if not BASE.exists():
        return
    usadas = {(str(b["caso_id"]), b["valor"]) for b in db.todas("SELECT caso_id, valor FROM busquedas WHERE tipo='imagen'")}
    for p in BASE.glob("*/*"):
        # las de menos de un minuto pueden ser de una subida que aún no ha creado su búsqueda
        if p.is_file() and (p.parent.name, p.stem) not in usadas and time.time() - p.stat().st_mtime > 60:
            _sobrescribir(p)
    vivas = {str(e["id"]) for e in db.todas("SELECT id FROM ejecuciones")}
    for d in BASE.glob("*/coincidencias/*"):
        if d.is_dir() and d.name not in vivas and time.time() - d.stat().st_mtime > 60:
            borrar_carpeta(d)
    for c in BASE.iterdir():
        if c.is_dir() and not any(c.iterdir()):
            c.rmdir()


def de_busqueda(b):
    """Ruta del archivo de una búsqueda por imagen (o None)."""
    x = b.get("extra") or {}
    if b.get("tipo") != "imagen" or not x.get("ext"):
        return None
    p = ruta(b["caso_id"], b["valor"], x["ext"])
    return p if p.exists() else None


def miniatura(b, lado=360):
    """data: URI con una miniatura JPEG para el informe PDF (o None)."""
    p = de_busqueda(b)
    if not p:
        return None
    try:
        from PIL import Image, ImageOps
        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass
        img = ImageOps.exif_transpose(Image.open(p))
        img.thumbnail((lado, lado))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=85)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001
        return None
