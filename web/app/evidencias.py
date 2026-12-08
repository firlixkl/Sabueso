"""Evidencias de cada ficha: huella SHA-256 del contenido y captura de la página con su fecha.

- Huella de la ficha: SHA-256 de su contenido tal como lo devolvió la herramienta (título,
  detalle, URL, fuentes, datos…) más la fecha en que se obtuvo. Si alguien cambiara la
  ficha en la base de datos, la huella dejaría de coincidir.
- Captura: la herramienta «captura» abre la URL de la ficha en un navegador sin interfaz y
  guarda la imagen de la página (o el documento original, si es un PDF) y su HTML. Cada
  archivo se guarda en data/evidencias/<caso>/ con su SHA-256 y la fecha de la captura.
"""
import hashlib
import json
import os
import shutil

from . import db

DIR = os.path.join(os.path.dirname(db.RUTA), "evidencias")
CAMPOS = ("caso_id", "ejecucion_id", "orden", "herramienta", "tipo", "titulo", "detalle", "url", "fuentes",
          "publicado_por", "confianza", "pistas", "datos", "creado")


def sha256(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def sha256_archivo(ruta) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def huella(ficha: dict) -> str:
    """SHA-256 del contenido original de la ficha (JSON canónico: claves ordenadas, sin espacios)."""
    contenido = {k: ficha.get(k) for k in CAMPOS}
    texto = json.dumps(contenido, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(texto.encode("utf-8"))


def integra(ficha: dict):
    """True si la ficha no ha cambiado desde que se obtuvo; None si es antigua y no tiene huella."""
    if not ficha.get("huella"):
        return None
    return huella(ficha) == ficha["huella"]


def ruta(relativa: str) -> str:
    """Ruta absoluta de un archivo de evidencias, sin salir de la carpeta."""
    base = os.path.realpath(DIR)
    r = os.path.realpath(os.path.join(base, relativa))
    if not r.startswith(base + os.sep):
        raise ValueError("Ruta de evidencia no válida")
    return r


def carpeta_caso(caso_id: int) -> str:
    d = os.path.join(DIR, str(int(caso_id)))
    os.makedirs(d, exist_ok=True)
    return d


def borrar_archivos(filas):
    """Borra del disco los archivos de las evidencias indicadas (filas con archivo y html)."""
    for f in filas:
        for k in ("archivo", "html"):
            if f.get(k):
                try:
                    os.remove(ruta(f[k]))
                except (OSError, ValueError):
                    pass


def borrar_caso(caso_id: int):
    shutil.rmtree(os.path.join(DIR, str(int(caso_id))), ignore_errors=True)


def borrar_todo():
    shutil.rmtree(DIR, ignore_errors=True)
