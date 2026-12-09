"""Informe PDF del caso (WeasyPrint + plantilla Jinja2)."""
import base64
import io
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from .analisis import TIPOS

BASE = Path(__file__).resolve().parent
_env = Environment(loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape(["html"]))


def _fecha(iso):
    if not iso:
        return ""
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


_env.filters["fecha"] = _fecha
_env.globals["TIPOS"] = TIPOS


def miniatura(ruta, ancho=900, alto=1000):
    """Parte superior de la captura, reducida, como data: URI (para que el PDF no pese demasiado)."""
    try:
        from PIL import Image
        with Image.open(ruta) as im:
            im = im.convert("RGB")
            im = im.crop((0, 0, im.width, min(im.height, int(im.width * alto / ancho))))
            im.thumbnail((ancho, alto))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=78, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    except Exception:  # noqa: BLE001 (sin miniatura, el informe sigue con la huella y la ruta)
        return None


def generar(caso, hallazgos, pendientes=True, descartados=False, relacionados=None, relaciones=None):
    grupos = {
        "valido": [h for h in hallazgos if h["estado"] == "valido"],
        "pendiente": [h for h in hallazgos if h["estado"] == "pendiente"] if pendientes else [],
        "descartado": [h for h in hallazgos if h["estado"] == "descartado"] if descartados else [],
    }
    html = _env.get_template("informe.html").render(
        caso=caso, grupos=grupos, todos=hallazgos, relacionados=relacionados or {}, relaciones=relaciones or [],
        generado=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        incluye_pendientes=pendientes, incluye_descartados=descartados,
        fuentes_dir=(BASE.parent / "static" / "fonts").as_uri(),
    )
    return HTML(string=html, base_url=str(BASE)).write_pdf()
