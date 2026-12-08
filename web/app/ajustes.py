"""Conexiones de herramientas: claves, sesiones y preferencias que se configuran desde la web.

Se guardan en data/ajustes.json (fuera de la base de datos de casos, así que
«Borrar todo el historial» no las toca). La primera vez se importan los valores
que hubiera en config/credenciales.env.
"""
import json
import os
import threading

RUTA = os.path.join(os.path.dirname(os.environ.get("SABUESO_DB", "/data/sabueso.db")), "ajustes.json")
_lock = threading.Lock()

# Cada conexión: qué herramienta usa la clave, si es secreta y cómo conseguirla.
CONEXIONES = [
    {
        "id": "h8mail",
        "nombre": "h8mail · filtraciones de correo",
        "herramienta": "h8mail",
        "resumen": "Busca el correo en bases de filtraciones. Sin ninguna clave no encuentra nada; "
                   "con la clave pública de Leak-Lookup ya devuelve en qué filtraciones aparece.",
        "campos": [
            {"clave": "H8_LEAKLOOKUP_PUB", "nombre": "Leak-Lookup · clave pública", "secreto": False,
             "gratis": True, "defecto": "1bf94ff907f68d511de9a610a6ff9263",
             "pasos": ["Ya viene rellena con la clave pública de ejemplo que trae h8mail.",
                       "Solo devuelve el nombre de las filtraciones, no su contenido.",
                       "Puedes dejarla así o borrarla si no quieres usar Leak-Lookup."],
             "enlace": "https://leak-lookup.com"},
            {"clave": "H8_LEAKLOOKUP_PRIV", "nombre": "Leak-Lookup · clave de tu cuenta", "secreto": True,
             "gratis": True,
             "pasos": ["Entra en leak-lookup.com y pulsa «Register» (es gratis).",
                       "Confirma el correo y entra con tu cuenta.",
                       "En tu cuenta (Account / API) copia tu clave de API.",
                       "Pégala aquí. Con cuenta gratuita sigue mostrando solo nombres de filtraciones."],
             "enlace": "https://leak-lookup.com/account/register"},
            {"clave": "H8_HUNTERIO", "nombre": "Hunter.io", "secreto": True, "gratis": True,
             "pasos": ["Crea una cuenta gratuita en hunter.io.",
                       "Ve a «API» en el menú de tu cuenta (hunter.io/api-keys).",
                       "Copia la clave que aparece («API key») y pégala aquí.",
                       "Sirve para encontrar otros correos de la misma empresa o dominio. También la usa "
                       "«Correos y empleados» (búsqueda por dominio) para sacar los correos y el patrón."],
             "enlace": "https://hunter.io/api-keys"},
            {"clave": "H8_EMAILREP", "nombre": "EmailRep", "secreto": True, "gratis": True,
             "pasos": ["Abre emailrep.io/key y rellena el formulario para pedir una clave gratuita.",
                       "Te llegará por correo (puede tardar).",
                       "Pégala aquí. Da la reputación del correo: si es nuevo, si aparece en filtraciones, "
                       "si tiene perfiles sociales…"],
             "enlace": "https://emailrep.io/key"},
            {"clave": "H8_INTELX_KEY", "nombre": "Intelligence X", "secreto": True, "gratis": True,
             "pasos": ["Regístrate gratis en intelx.io.",
                       "Con la sesión iniciada, abre intelx.io/account?tab=developer.",
                       "Copia tu «API Key» y pégala aquí.",
                       "Las cuentas gratuitas devuelven muy pocos resultados."],
             "enlace": "https://intelx.io/account?tab=developer"},
            {"clave": "H8_HIBP", "nombre": "Have I Been Pwned", "secreto": True, "gratis": False,
             "pasos": ["Es de pago (suscripción mensual).",
                       "Cómprala en haveibeenpwned.com/API/Key y pega la clave aquí."],
             "enlace": "https://haveibeenpwned.com/API/Key"},
            {"clave": "H8_SNUSBASE_TOKEN", "nombre": "Snusbase", "secreto": True, "gratis": False,
             "pasos": ["Es de pago. Con una suscripción, copia tu token de API desde snusbase.com."],
             "enlace": "https://snusbase.com"},
            {"clave": "H8_DEHASHED_EMAIL", "nombre": "DeHashed · correo de la cuenta", "secreto": False,
             "gratis": False, "pasos": ["Es de pago. Escribe el correo con el que te registraste en DeHashed."],
             "enlace": "https://dehashed.com"},
            {"clave": "H8_DEHASHED_KEY", "nombre": "DeHashed · clave de API", "secreto": True, "gratis": False,
             "pasos": ["En tu cuenta de DeHashed, sección API, copia la clave y pégala aquí."],
             "enlace": "https://dehashed.com"},
        ],
    },
    {
        "id": "perfiles",
        "nombre": "Perfiles enlazados · GitHub",
        "herramienta": "perfiles",
        "resumen": "Funciona sin clave. Con un token de GitHub las búsquedas no se cortan por límite de consultas.",
        "campos": [
            {"clave": "GITHUB_TOKEN", "nombre": "Token de GitHub (sin permisos)", "secreto": True, "gratis": True,
             "pasos": ["Entra en GitHub con tu cuenta (o crea una gratis).",
                       "Abre github.com/settings/tokens/new («Generate new token (classic)»).",
                       "Ponle un nombre, por ejemplo «Sabueso», y una caducidad.",
                       "NO marques ninguna casilla de permisos: no hace falta ninguno.",
                       "Pulsa «Generate token», copia el código que empieza por ghp_ y pégalo aquí."],
             "enlace": "https://github.com/settings/tokens/new?description=Sabueso"},
        ],
    },
]

CONEXIONES.append({
    "id": "opencorporates",
    "nombre": "OpenCorporates · registros mercantiles",
    "herramienta": "empresa_opencorporates",
    "resumen": "Opcional. La búsqueda de empresas funciona sin ella (BORME y directorios). Con un token, añade "
               "los datos y cargos que OpenCorporates tiene de cada empresa.",
    "campos": [
        {"clave": "OPENCORPORATES_API_TOKEN", "nombre": "Token de la API de OpenCorporates", "secreto": True,
         "gratis": True,
         "pasos": ["Entra en opencorporates.com/api_accounts/new y pide una cuenta de API.",
                   "Para periodistas, ONG e investigación sin ánimo de lucro hay acceso gratuito («public benefit»); "
                   "para uso comercial es de pago.",
                   "Cuando te la aprueben, copia tu «API token» desde tu cuenta y pégalo aquí."],
         "enlace": "https://opencorporates.com/api_accounts/new"},
    ],
})

PREFERENCIAS = [
    {"clave": "MAIGRET_TOP_SITES", "nombre": "Sitios que revisa Maigret", "tipo": "numero", "defecto": "500",
     "min": 50, "max": 3000, "ayuda": "Los más populares primero. Más sitios = más resultados, pero más lento."},
    {"clave": "WMN_NSFW", "nombre": "Incluir sitios para adultos en WhatsMyName", "tipo": "si_no", "defecto": "0",
     "ayuda": "Desactivado por defecto."},
    {"clave": "CAPTURAS_AUTO", "nombre": "Capturar la página de cada ficha", "tipo": "si_no", "defecto": "1",
     "ayuda": "Guarda una captura de la página de cada ficha con su fecha y su huella SHA-256 (evidencia). "
              "Abre cada página desde tu conexión, sin sesión iniciada."},
    {"clave": "REGION_TELEFONO", "nombre": "País por defecto de los teléfonos", "tipo": "texto", "defecto": "ES",
     "ayuda": "Se usa cuando escribes un número sin prefijo internacional (+34…). Código de dos letras: ES, MX, AR…"},
]

TODAS = {c["clave"]: c for con in CONEXIONES for c in con["campos"]} | {p["clave"]: p for p in PREFERENCIAS}


def _leer():
    try:
        with open(RUTA, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _escribir(datos):
    tmp = RUTA + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, RUTA)


def cargar():
    with _lock:
        datos = _leer()
        if datos is None:
            # Primera vez: importar lo que hubiera en credenciales.env (o los valores por defecto).
            datos = {}
            for k, c in TODAS.items():
                v = os.environ.get(k, "").strip() or c.get("defecto", "")
                if v:
                    datos[k] = v
            _escribir(datos)
        return datos


def guardar(cambios: dict):
    with _lock:
        datos = _leer() or {}
        for k, v in cambios.items():
            if k not in TODAS:
                continue
            v = (v or "").strip()
            if v:
                datos[k] = v[:500]
            else:
                datos.pop(k, None)
        _escribir(datos)
        return datos


def entorno(prefijos):
    """Variables que se pasan al contenedor de una herramienta."""
    datos = cargar()
    return {k: v for k, v in datos.items() if any(k.startswith(p) for p in prefijos)}


def _mascara(v):
    return "•" * 6 + v[-4:] if len(v) > 8 else "•" * len(v)


def vista():
    """Lo que ve la web: nunca devuelve una clave secreta completa."""
    datos = cargar()
    conexiones = []
    for con in CONEXIONES:
        campos = []
        for c in con["campos"]:
            v = datos.get(c["clave"], "")
            campos.append({**{k: c[k] for k in ("clave", "nombre", "secreto", "gratis", "pasos", "enlace")},
                           "configurada": bool(v),
                           "valor": (_mascara(v) if c["secreto"] else v) if v else ""})
        conexiones.append({**{k: con[k] for k in ("id", "nombre", "herramienta", "resumen")},
                           "campos": campos, "activas": sum(1 for c in campos if c["configurada"])})
    prefs = [{**p, "valor": datos.get(p["clave"], p["defecto"])} for p in PREFERENCIAS]
    return {"conexiones": conexiones, "preferencias": prefs}


def restablecer():
    """Vuelve a los valores de fábrica (sin importar nada de credenciales.env)."""
    with _lock:
        _escribir({k: c["defecto"] for k, c in TODAS.items() if c.get("defecto")})
