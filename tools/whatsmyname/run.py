"""Comprobador mínimo de WhatsMyName.

El proyecto WhatsMyName solo publica la base de datos (wmn-data.json), así que
este script aplica sus reglas: un perfil existe si el código HTTP coincide con
`e_code` y la respuesta contiene `e_string`, y no contiene `m_string`.

Que no coincida no basta para decir «no existe»: solo cuenta como «no encontrado»
si la respuesta es la de un perfil inexistente (`m_code` / `m_string`). Cualquier
otra cosa (403 de un cortafuegos, 429, 5xx, una página de captcha) es «no se pudo
comprobar».
"""
import asyncio
import json
import os
import sys

import aiohttp

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, emitir, item, log, no_consultada  # noqa: E402

H = "WhatsMyName"
tipo, alias = argumentos(["alias"])
NSFW = os.environ.get("WMN_NSFW", "0") == "1"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0 Safari/537.36")

with open("/app/wmn-data.json", encoding="utf-8") as f:
    sitios = json.load(f)["sites"]
if not NSFW:
    sitios = [s for s in sitios if "nsfw" not in s.get("cat", "").lower()]


def preparar(valor, sitio):
    for c in sitio.get("strip_bad_char", ""):
        valor = valor.replace(c, "")
    return valor


async def comprobar(sesion, sem, s):
    cuenta = preparar(alias, s)
    url = s["uri_check"].replace("{account}", cuenta)
    bonita = (s.get("uri_pretty") or s["uri_check"]).replace("{account}", cuenta)
    cab = {"User-Agent": UA, **(s.get("headers") or {})}
    async with sem:
        try:
            if s.get("post_body"):
                cuerpo = s["post_body"].replace("{account}", cuenta)
                resp = await sesion.post(url, data=cuerpo, headers=cab)
            else:
                resp = await sesion.get(url, headers=cab)
            async with resp:
                texto = await resp.text(errors="replace")
                codigo = resp.status
        except Exception as e:  # noqa: BLE001
            return ("error", s, bonita, str(e)[:80])
    falta = bool(s.get("m_string")) and s["m_string"] in texto and s["m_string"] != s["e_string"]
    if codigo == s["e_code"] and s["e_string"] in texto and not falta:
        return ("ok", s, bonita, codigo)
    if codigo == s.get("m_code") or falta:
        return ("no", s, bonita, codigo)
    return ("error", s, bonita, f"respuesta inesperada (HTTP {codigo})")


async def principal():
    sem = asyncio.Semaphore(40)
    tmo = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=tmo) as sesion:
        return await asyncio.gather(*(comprobar(sesion, sem, s) for s in sitios))


resultados = asyncio.run(principal())
items, errores = [], 0
for estado, s, url, info in resultados:
    if estado == "error":
        errores += 1
        no_consultada(s["name"], info or "no respondió")
        continue
    consultada()
    if estado != "ok":
        continue
    items.append(item(
        "cuenta",
        f"Cuenta «{alias}» en {s['name']}",
        f"Coincide con la firma de WhatsMyName (HTTP {info}) · categoría: {s.get('cat', '?')}",
        url=url,
        fuentes=[url],
        publicado_por=f"Titular de la cuenta en {s['name']} (perfil público)",
        confianza=55,
        datos={"sitio": s["name"], "categoria": s.get("cat")},
    ))
log(f"{len(sitios)} sitios comprobados, {len(items)} coincidencias, {errores} errores de red")
emitir(H, items, avisos=[f"{len(sitios)} sitios: {len(sitios) - errores} respondieron, "
                         f"{errores} no se pudieron comprobar."
                         + ("" if NSFW else " Sitios para adultos excluidos.")])
