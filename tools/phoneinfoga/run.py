import os
import re
import sys

import phonenumbers
from phonenumbers import carrier, geocoder, number_type, PhoneNumberType, timezone

sys.path.insert(0, "/app")
from sabueso_out import argumentos, consultada, ejecutar, emitir, item, no_consultada  # noqa: E402

H = "PhoneInfoga"
tipo, valor = argumentos(["telefono"])
region = os.environ.get("REGION_TELEFONO", "ES")
try:
    num = phonenumbers.parse(valor, region)
except phonenumbers.NumberParseException as e:
    emitir(H, error=f"Número no válido: {e}")
    sys.exit(0)
e164 = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)

codigo, out, err = ejecutar(["phoneinfoga", "scan", "-n", e164], timeout=300)

TIPOS = {PhoneNumberType.MOBILE: "móvil", PhoneNumberType.FIXED_LINE: "fijo",
         PhoneNumberType.FIXED_LINE_OR_MOBILE: "fijo o móvil", PhoneNumberType.VOIP: "VoIP",
         PhoneNumberType.TOLL_FREE: "gratuito", PhoneNumberType.PREMIUM_RATE: "tarificación especial",
         PhoneNumberType.SHARED_COST: "coste compartido", PhoneNumberType.PERSONAL_NUMBER: "personal"}

consultada()  # el plan de numeración es local: siempre responde
# --- Escáner local ---
local = dict(re.findall(r"^(Raw local|Local|E164|International|Country|Carrier):\s*(.+)$", out, re.M))
partes = [
    f"Válido: {'sí' if phonenumbers.is_valid_number(num) else 'no'}",
    f"Tipo: {TIPOS.get(number_type(num), 'desconocido')}",
    f"País: {local.get('Country') or phonenumbers.region_code_for_number(num)}",
]
op = carrier.name_for_number(num, "es")
if op:
    partes.append(f"Operador original: {op} (puede haber portabilidad)")
zona = geocoder.description_for_number(num, "es")
if zona:
    partes.append(f"Zona: {zona}")
partes.append("Formato nacional: " + (local.get("Local") or phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.NATIONAL)))
items = [item(
    "dato", f"Datos de numeración de {e164}", " · ".join(partes),
    fuentes=["Escáner local de PhoneInfoga", "Plan de numeración (libphonenumber)"],
    publicado_por="Plan de numeración oficial (no identifica al titular)",
    confianza=95 if phonenumbers.is_valid_number(num) else 30,
    datos={"e164": e164, "zonas_horarias": list(timezone.time_zones_for_number(num)), **local},
)]

# Las búsquedas de Google que prepara PhoneInfoga no se muestran: la herramienta
# «Búsqueda web» de Sabueso lanza esas búsquedas de verdad y solo enseña coincidencias.

avisos = []
m = re.search(r"returned errors:\n(.+?)(?:\n\d+ scanner|\Z)", out, re.S)
if m:
    # El escáner de OVH solo admite números de Francia, Bélgica, Suiza y similares: su error es ruido.
    errores = [x.strip() for x in m.group(1).splitlines() if x.strip() and "NumberCountryEnum" not in x]
    for x in errores:
        escaner, _, motivo = x.partition(":")
        no_consultada(f"Escáner {escaner.strip()}", motivo.strip() or "error")
emitir(H, items, avisos)
