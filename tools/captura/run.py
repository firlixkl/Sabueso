"""Captura de las páginas de las fichas (evidencias).

Recibe en SABUESO_CAPTURAS una lista JSON [{"id": n, "url": "https://…"}]. Para cada una abre
la página en Chromium sin interfaz, sin sesión ni cookies, y guarda en /salida:

- <id>.png: imagen de la página (hasta 6000 px de alto), tal cual, sin marcas añadidas.
- <id>.html: el HTML que se recibió en ese momento.
- <id>.<ext>: si la URL es un documento que se descarga (PDF, DOCX…), el archivo original.

Escribe una línea MARCA con {"capturas": [{"id", "archivo", "html", "url_final", "titulo",
"http", "tipo", "fecha", "sha256", "html_sha256", "error"}]}. La web vuelve a calcular las
huellas sobre los archivos que guarda.
"""
import asyncio
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

from playwright.async_api import Error as PWError
from playwright.async_api import async_playwright

sys.path.insert(0, "/app")
from sabueso_out import MARCA, log  # noqa: E402

SALIDA = os.environ.get("SABUESO_SALIDA", "/salida")
ANCHO, ALTO_MAX = 1280, 6000
MAX_HTML = 5 * 1024 * 1024
MAX_DOC = 25 * 1024 * 1024
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")
EXTENSIONES = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
               "image/webp": ".webp", "application/msword": ".doc", "application/json": ".json",
               "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
               "application/vnd.oasis.opendocument.text": ".odt"}
os.makedirs(SALIDA, exist_ok=True)


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


async def capturar(navegador, sem, p):
    hid, url = int(p["id"]), p["url"]
    r = {"id": hid, "url": url, "fecha": ahora()}
    async with sem:
        ctx = await navegador.new_context(viewport={"width": ANCHO, "height": 900}, user_agent=UA,
                                          locale="es-ES", accept_downloads=True, ignore_https_errors=True)
        pagina = await ctx.new_page()
        descarga = asyncio.get_running_loop().create_future()
        pagina.on("download", lambda d: descarga.done() or descarga.set_result(d))
        try:
            es_descarga = False
            try:
                resp = await pagina.goto(url, wait_until="domcontentloaded", timeout=35000)
            except PWError as e:
                if "Download is starting" not in str(e) and not descarga.done():
                    raise
                resp, es_descarga = None, True
            if es_descarga or descarga.done():
                d = await asyncio.wait_for(descarga, 30)
                ext = (os.path.splitext(d.suggested_filename or "")[1] or ".bin").lower()
                ext = ext if re.fullmatch(r"\.[a-z0-9]{1,6}", ext) else ".bin"
                ruta = os.path.join(SALIDA, f"{hid}{ext}")
                await d.save_as(ruta)
                if os.path.getsize(ruta) > MAX_DOC:
                    os.remove(ruta)
                    raise RuntimeError("El documento pesa más de 25 MB: no se guarda.")
                r.update(tipo="documento", archivo=os.path.basename(ruta), sha256=sha(ruta), url_final=d.url,
                         titulo=d.suggested_filename, fecha=ahora())
                return r
            tipo_mime = ((resp.headers.get("content-type") if resp else "") or "").split(";")[0].strip().lower()
            if resp and tipo_mime and "html" not in tipo_mime and not tipo_mime.startswith("text/"):
                # PDF, imagen u otro documento: se guarda el archivo original, que es la mejor evidencia.
                # Se pide otra vez el archivo tal cual: resp.body() devolvería el visor del navegador.
                crudo = await ctx.request.get(resp.url, timeout=30000, max_redirects=5)
                cuerpo = await crudo.body()
                if len(cuerpo) > MAX_DOC:
                    raise RuntimeError("El documento pesa más de 25 MB: no se guarda.")
                ext = EXTENSIONES.get(tipo_mime) or (os.path.splitext(url.split("?")[0])[1].lower() or ".bin")
                ext = ext if re.fullmatch(r"\.[a-z0-9]{1,6}", ext) else ".bin"
                ruta = os.path.join(SALIDA, f"{hid}{ext}")
                with open(ruta, "wb") as f:
                    f.write(cuerpo)
                r.update(tipo="documento", archivo=os.path.basename(ruta), sha256=sha(ruta), url_final=resp.url,
                         titulo=os.path.basename(url.split("?")[0])[:300], http=resp.status, fecha=ahora())
                return r
            # Deja que terminen de cargar las imágenes y los scripts (sin esperar eternamente).
            try:
                await pagina.wait_for_load_state("networkidle", timeout=8000)
            except PWError:
                pass
            await pagina.wait_for_timeout(1000)
            alto = await pagina.evaluate("Math.max(document.body ? document.body.scrollHeight : 0, "
                                         "document.documentElement.scrollHeight)")
            png = os.path.join(SALIDA, f"{hid}.png")
            await pagina.screenshot(path=png, full_page=True,
                                    clip={"x": 0, "y": 0, "width": ANCHO, "height": max(600, min(alto or 900, ALTO_MAX))})
            r.update(tipo="captura", archivo=os.path.basename(png), sha256=sha(png), fecha=ahora(),
                     url_final=pagina.url, titulo=(await pagina.title())[:300],
                     http=resp.status if resp else None)
            html = (await pagina.content()).encode("utf-8")
            if len(html) <= MAX_HTML:
                ruta = os.path.join(SALIDA, f"{hid}.html")
                with open(ruta, "wb") as f:
                    f.write(html)
                r.update(html=os.path.basename(ruta), html_sha256=sha(ruta))
        except Exception as e:  # noqa: BLE001
            log(f"{url}: {e}")
            msg = str(e).splitlines()[0] if str(e) else e.__class__.__name__
            if "ERR_NAME_NOT_RESOLVED" in msg:
                msg = "El dominio no existe o no resuelve."
            elif "Timeout" in msg:
                msg = "La página tardó demasiado en cargar."
            r["error"] = msg[:300]
        finally:
            await ctx.close()
    return r


async def principal(pedidos):
    async with async_playwright() as pw:
        navegador = await pw.chromium.launch(
            executable_path=os.environ.get("CHROMIUM") or None,
            args=["--no-sandbox", "--disable-dev-shm-usage"])
        sem = asyncio.Semaphore(3)
        try:
            return await asyncio.gather(*(capturar(navegador, sem, p) for p in pedidos))
        finally:
            await navegador.close()


try:
    pedidos = json.loads(os.environ.get("SABUESO_CAPTURAS", "[]"))
except ValueError:
    pedidos = []
pedidos = [p for p in pedidos if str(p.get("url", "")).startswith(("http://", "https://"))]
capturas = asyncio.run(principal(pedidos)) if pedidos else []
log(f"{len(capturas)} capturas, {sum(1 for c in capturas if c.get('error'))} con error")
sys.stdout.write(MARCA + json.dumps({"herramienta": "Captura", "capturas": capturas}, ensure_ascii=False) + "\n")
sys.stdout.flush()
