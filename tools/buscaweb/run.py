"""Búsqueda web real (metabuscador ddgs: DuckDuckGo, Bing, Brave…) de un teléfono o un correo.

Solo crea una ficha cuando el dato aparece de verdad en el título o el extracto del resultado.
"""
import os
import re
import sys
import time
from urllib.parse import urlparse

import phonenumbers
from ddgs import DDGS

sys.path.insert(0, "/app")
from sabueso_out import EMAIL_RE, argumentos, consultada, emitir, item, log, no_consultada  # noqa: E402

H = "Búsqueda web"
tipo, valor = argumentos(["telefono", "correo", "alias"])
REGION = os.environ.get("REGION_TELEFONO", "ES")
avisos = []

if tipo == "telefono":
    try:
        num = phonenumbers.parse(valor, REGION)
    except phonenumbers.NumberParseException as e:
        emitir(H, error=f"Número no válido: {e}")
        sys.exit(0)
    nacional = str(num.national_number)
    e164 = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
    formato_nac = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.NATIONAL)
    formas = {e164, formato_nac, nacional}
    if len(nacional) == 9:  # formatos habituales en España
        formas |= {f"{nacional[:3]} {nacional[3:5]} {nacional[5:7]} {nacional[7:]}",
                   f"{nacional[:3]} {nacional[3:6]} {nacional[6:]}"}
    consultas = [f'"{f}"' for f in sorted(formas)]

    def coincide(texto):
        digitos = re.sub(r"\D", "", texto)
        return nacional in digitos
elif tipo == "alias":
    alias_l = valor.lower()
    consultas = [f'"{valor}"', f'"{valor}" email OR correo OR contacto', f'"{valor}@"']
    patron_alias = re.compile(r"(?<![\w.])@?" + re.escape(alias_l) + r"(?![\w])", re.I)

    def coincide(texto):
        return bool(patron_alias.search(texto))
else:
    correo = valor.lower()
    usuario, dominio_correo = correo.split("@", 1)
    consultas = [f'"{correo}"', correo, f'"{usuario}" "{dominio_correo}"']

    def coincide(texto):
        return correo in texto.lower()

resultados = {}
buscador = DDGS(timeout=20)
for q in consultas:
    for intento in range(2):
        try:
            for r in buscador.text(q, region="es-es", safesearch="off", max_results=20):
                url = r.get("href")
                if url and "/aclick?" not in url and url not in resultados:  # fuera anuncios
                    resultados[url] = {**r, "consulta": q}
            consultada()
            break
        except Exception as e:  # noqa: BLE001 (ddgs lanza varias excepciones según el motor)
            log(f"{q}: {e}")
            if "no results" in str(e).lower():
                consultada()
                break  # cero resultados no es un error
            if intento == 0:
                time.sleep(4)
            else:
                no_consultada(f"Búsqueda {q}", str(e)[:120] or "sin respuesta")
    time.sleep(1.5)

items = []
descartados = 0
MAX_MENCIONES = 25 if tipo == "alias" else 60
for url, r in resultados.items():
    texto = f"{r.get('title', '')} {r.get('body', '')}"
    if not coincide(texto):
        descartados += 1
        continue
    if len(items) >= MAX_MENCIONES:
        break
    dominio = urlparse(url).netloc.removeprefix("www.")
    correos = set(EMAIL_RE.findall(texto))
    if tipo == "alias":
        # Solo correos que contienen el alias: son los que probablemente sean de la misma persona.
        correos = {m for m in correos if alias_l in m.lower().split("@")[0]}
    pistas = [{"tipo": "correo", "valor": m,
               "motivo": f"Correo que contiene el alias, visto en {dominio}" if tipo == "alias"
               else f"Aparece junto al dato en {dominio}"}
              for m in correos if m.lower() != valor.lower()]
    items.append(item(
        "mencion", f"Mencionado en {dominio}: {r.get('title', '')[:140]}",
        (r.get("body") or "")[:600],
        url=url, fuentes=[url, f"Búsqueda: {r['consulta']}"],
        publicado_por=f"Autor o administrador de {dominio}",
        confianza=40 if tipo == "alias" else 60, pistas=pistas,
        datos={"dominio": dominio, "consulta": r["consulta"]},
    ))

avisos.insert(0, f"{len(consultas)} búsquedas: {', '.join(consultas)}. {len(resultados)} resultados, "
                 f"{len(items)} mencionan el dato exacto"
                 + (f" ({descartados} descartados por no contenerlo)." if descartados else "."))
emitir(H, items, avisos)
