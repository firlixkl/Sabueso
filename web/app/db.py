"""Base de datos SQLite de Sabueso (un único archivo en data/sabueso.db)."""
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

RUTA = os.environ.get("SABUESO_DB", "/data/sabueso.db")
_lock = threading.RLock()

ESQUEMA = """
CREATE TABLE IF NOT EXISTS casos (
    id INTEGER PRIMARY KEY,
    numero TEXT NOT NULL,
    nombre TEXT NOT NULL,
    notas TEXT DEFAULT '',
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS busquedas (
    id INTEGER PRIMARY KEY,
    caso_id INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    tipo TEXT NOT NULL,
    valor TEXT NOT NULL,
    origen_hallazgo_id INTEGER REFERENCES hallazgos(id) ON DELETE SET NULL,
    extra TEXT DEFAULT '{}',
    creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ejecuciones (
    id INTEGER PRIMARY KEY,
    busqueda_id INTEGER NOT NULL REFERENCES busquedas(id) ON DELETE CASCADE,
    herramienta TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendiente',
    inicio TEXT, fin TEXT,
    comando TEXT,
    avisos TEXT DEFAULT '[]',
    error TEXT,
    registro TEXT,
    resultado TEXT,               -- encontrado | no_encontrado | incompleto | no_consultado
    cobertura TEXT DEFAULT '{}',  -- {"consultadas": n, "fallidas": [{"fuente", "motivo"}]}
    salida_sha256 TEXT            -- huella de la respuesta original de la herramienta
);
CREATE TABLE IF NOT EXISTS hallazgos (
    id INTEGER PRIMARY KEY,
    caso_id INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    ejecucion_id INTEGER NOT NULL REFERENCES ejecuciones(id) ON DELETE CASCADE,
    orden INTEGER NOT NULL,
    herramienta TEXT NOT NULL,
    tipo TEXT NOT NULL,
    titulo TEXT NOT NULL,
    detalle TEXT DEFAULT '',
    url TEXT,
    fuentes TEXT DEFAULT '[]',
    publicado_por TEXT DEFAULT '',
    confianza INTEGER DEFAULT 50,
    pistas TEXT DEFAULT '[]',
    datos TEXT DEFAULT '{}',
    estado TEXT NOT NULL DEFAULT 'pendiente',
    nota TEXT DEFAULT '',
    creado TEXT NOT NULL,
    huella TEXT                   -- SHA-256 del contenido de la ficha tal como se obtuvo
);
-- Captura de la página de cada ficha: archivo, fecha y huella SHA-256.
CREATE TABLE IF NOT EXISTS evidencias (
    hallazgo_id INTEGER PRIMARY KEY REFERENCES hallazgos(id) ON DELETE CASCADE,
    estado TEXT NOT NULL DEFAULT 'pendiente',  -- pendiente | capturando | ok | error | sin_url
    url TEXT,
    url_final TEXT,
    titulo TEXT,
    http INTEGER,
    archivo TEXT,                 -- ruta relativa a data/evidencias
    sha256 TEXT,
    html TEXT,
    html_sha256 TEXT,
    tipo TEXT,                    -- captura | documento
    fecha TEXT,
    error TEXT
);
-- Relaciones que crea el investigador en el grafo, entre dos datos del caso.
CREATE TABLE IF NOT EXISTS relaciones (
    id INTEGER PRIMARY KEY,
    caso_id INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    origen TEXT NOT NULL, origen_tipo TEXT NOT NULL, origen_valor TEXT NOT NULL,
    destino TEXT NOT NULL, destino_tipo TEXT NOT NULL, destino_valor TEXT NOT NULL,
    tipo TEXT NOT NULL,
    nota TEXT DEFAULT '',
    creado TEXT NOT NULL,
    editado TEXT
);
CREATE INDEX IF NOT EXISTS ix_h_caso ON hallazgos(caso_id);
CREATE INDEX IF NOT EXISTS ix_b_caso ON busquedas(caso_id);
CREATE INDEX IF NOT EXISTS ix_e_busqueda ON ejecuciones(busqueda_id);
CREATE INDEX IF NOT EXISTS ix_h_ejecucion ON hallazgos(ejecucion_id);
CREATE INDEX IF NOT EXISTS ix_r_caso ON relaciones(caso_id);
"""

JSON_CAMPOS = {"fuentes", "pistas", "datos", "avisos", "extra", "cobertura"}


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _conectar():
    os.makedirs(os.path.dirname(RUTA), exist_ok=True)
    c = sqlite3.connect(RUTA, check_same_thread=False, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    # Al borrar, SQLite sobrescribe con ceros el contenido eliminado.
    c.execute("PRAGMA secure_delete = ON")
    c.execute("PRAGMA journal_mode = DELETE")
    return c


_con = None


def con():
    global _con
    if _con is None:
        _con = _conectar()
        _con.executescript(ESQUEMA)
        _migrar(_con)
    return _con


def _migrar(c):
    """Añade a las bases de datos antiguas las columnas nuevas, sin tocar lo que ya hay."""
    nuevas = {
        "busquedas": {"extra": "TEXT DEFAULT '{}'"},  # datos de la búsqueda por nombre (apellidos, ciudad…)
        "ejecuciones": {"resultado": "TEXT", "cobertura": "TEXT DEFAULT '{}'", "salida_sha256": "TEXT"},
        "hallazgos": {"huella": "TEXT"},
    }
    for tabla, cols in nuevas.items():
        existentes = {r["name"] for r in c.execute(f"PRAGMA table_info({tabla})")}
        for col, tipo in cols.items():
            if col not in existentes:
                c.execute(f"ALTER TABLE {tabla} ADD COLUMN {col} {tipo}")


@contextmanager
def tx():
    with _lock:
        c = con()
        c.execute("BEGIN")
        try:
            yield c
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise


def fila(r):
    if r is None:
        return None
    d = dict(r)
    for k in JSON_CAMPOS & d.keys():
        try:
            d[k] = json.loads(d[k] or "null")
        except ValueError:
            pass
    return d


def todas(sql, *args):
    with _lock:
        return [fila(r) for r in con().execute(sql, args).fetchall()]


def una(sql, *args):
    with _lock:
        return fila(con().execute(sql, args).fetchone())


def ejecutar(sql, *args):
    with _lock:
        cur = con().execute(sql, args)
        return cur.lastrowid


def compactar():
    """Reescribe el archivo para que no queden restos de lo borrado."""
    with _lock:
        con().execute("VACUUM")
