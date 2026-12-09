"""Búsqueda por dominio: quién lo registró, dónde está alojado y qué subdominios tiene.

Uso: run.py dominio <dominio>
La fuente llega en SABUESO_FUENTE:
  whois        Datos de registro por RDAP (el sustituto moderno de whois) y, si el dominio no tiene RDAP,
               por whois clásico: titular (si no está oculto), registrador, fechas, servidores DNS y correos.
  dns          Registros DNS (A, AAAA, MX, NS, TXT, SOA, CAA, DMARC): alojamiento, proveedor de correo y
               servicios que la empresa ha verificado (Google, Microsoft, Facebook…). De cada IP, su red y dueño.
  subdominios  Subdominios que aparecen en los certificados públicos (crt.sh y Cert Spotter) y si siguen activos.

Cada ficha guarda en datos.entidades y datos.relaciones los nodos y aristas para el grafo:
dominio, subdominio, ip, organizacion (registrador, alojamiento), servicio, correo, persona y empresa.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, "/app")
from sabueso_out import EMAIL_RE, consultada, emitir, entidad, item, log, no_consultada, relacion  # noqa: E402

FUENTES = {"whois": "Whois / RDAP", "dns": "DNS y alojamiento", "subdominios": "Subdominios",
           "web": "Web actual", "historico": "Histórico (Wayback)"}
FUENTE = os.environ.get("SABUESO_FUENTE", "dns")
H = FUENTES.get(FUENTE, "Dominio")
UA = "Sabueso-OSINT/1.0"
OCULTO = re.compile(r"redact|privacy|protected|not disclosed|withheld|gdpr|data protected|contact privacy|"
                    r"proxy|whoisguard|domains by proxy|non-public|statutory masking", re.I)

if len(sys.argv) < 3 or sys.argv[1] != "dominio":
    emitir(H, error="Uso: run.py dominio <dominio>")
    sys.exit(2)
DOMINIO = sys.argv[2].strip().lower().removeprefix("www.")
if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", DOMINIO):
    emitir(H, error=f"«{DOMINIO}» no parece un dominio válido.")
    sys.exit(0)
ID = f"dominio:{DOMINIO}"
avisos = []


def pedir_json(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rdap+json, application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ---------- whois / RDAP ----------
def vcard(ent):
    """Campos legibles de la vCard de una entidad RDAP."""
    d = {}
    for campo in (ent.get("vcardArray") or [None, []])[1]:
        nombre, params, _, valor = (campo + [None] * 4)[:4]
        if nombre in ("fn", "org", "email", "tel", "kind"):
            v = valor[0] if isinstance(valor, list) else valor
            if v and str(v).strip():
                d[nombre] = str(v).strip()
        elif nombre == "adr":
            etiqueta = (params or {}).get("label")
            if etiqueta:
                d["direccion"] = " ".join(str(etiqueta).split())
            elif isinstance(valor, list):
                partes = [", ".join(x) if isinstance(x, list) else x for x in valor]
                d["direccion"] = ", ".join(p for p in partes if p)
    return d


def entidades_rdap(obj, salida=None):
    salida = [] if salida is None else salida
    for e in obj.get("entities") or []:
        salida.append({"roles": e.get("roles") or [], **vcard(e), "handle": e.get("handle")})
        entidades_rdap(e, salida)
    return salida


def rdap_dominio():
    tld = DOMINIO.rsplit(".", 1)[1]
    try:
        boot = pedir_json("https://data.iana.org/rdap/dns.json", timeout=30)
    except Exception as e:  # noqa: BLE001
        log(f"Bootstrap RDAP: {e}")
        boot = {"services": []}
    bases = next((s[1] for s in boot.get("services", []) if tld in s[0]), None)
    if not bases:
        return None
    for b in bases:
        try:
            return pedir_json(b.rstrip("/") + "/domain/" + DOMINIO)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"_no_existe": True}
            log(f"RDAP {b}: {e}")
        except Exception as e:  # noqa: BLE001
            log(f"RDAP {b}: {e}")
    raise RuntimeError("el servidor RDAP del registro no respondió")


def whois_clasico():
    try:
        p = subprocess.run(["whois", DOMINIO], capture_output=True, text=True, timeout=40, errors="replace")
    except subprocess.TimeoutExpired:
        raise RuntimeError("whois no respondió a tiempo")
    texto = p.stdout or ""
    log(texto[-4000:])
    if len(texto.strip()) < 80 or re.search(r"access denied|not authori[sz]ed|conexi[oó]n rechazada|"
                                            r"connection refused|limit exceeded|IP address .* not", texto, re.I):
        raise RuntimeError("el registro no ofrece whois público a esta conexión")
    return texto


def campo_whois(texto, *claves):
    for c in claves:
        m = re.search(rf"^\s*{c}\s*:\s*(.+)$", texto, re.I | re.M)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def fuente_whois():
    ents, rels, pistas, txt, datos = [entidad("dominio", DOMINIO)], [], [], [], {}
    try:
        r = rdap_dominio()
    except Exception as e:  # noqa: BLE001
        no_consultada("RDAP", str(e))
        r = None
    if r and r.get("_no_existe"):
        consultada()
        return [item("registro", f"{DOMINIO} · no está registrado", "El registro (RDAP) responde que este dominio no existe.",
                     confianza=85, datos={"fuente": "whois", "registrado": False, "entidades": ents, "relaciones": []})]
    if r:
        datos["origen"] = "RDAP"
        for ev in r.get("events") or []:
            datos[{"registration": "creado", "expiration": "caduca", "last changed": "modificado"}.get(
                ev.get("eventAction"), ev.get("eventAction"))] = (ev.get("eventDate") or "")[:10]
        datos["estado"] = r.get("status") or []
        datos["servidores_dns"] = sorted({(n.get("ldhName") or "").lower() for n in r.get("nameservers") or []} - {""})
        for e in entidades_rdap(r):
            roles = set(e["roles"])
            nombre = e.get("org") or e.get("fn")
            if "registrar" in roles and nombre:
                datos["registrador"] = nombre
            elif roles & {"registrant", "administrative", "technical"}:
                clave = "titular" if "registrant" in roles else "contacto_" + sorted(roles & {"administrative", "technical"})[0]
                datos[clave] = {k: v for k, v in e.items() if k in ("fn", "org", "email", "tel", "direccion") and v}
    else:
        try:
            t = whois_clasico()
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if DOMINIO.endswith(".es"):
                msg = ("el registro de .es (Red.es) no da whois público ni RDAP: consulta el titular a mano en "
                       "dominios.es (búsquedas preparadas)")
            no_consultada("Whois", msg)
            return []
        datos["origen"] = "whois"
        datos["registrador"] = campo_whois(t, "Registrar", "Registrar Name", "registrar")
        datos["creado"] = (campo_whois(t, "Creation Date", "Created", "created", "Registered on") or "")[:10]
        datos["caduca"] = (campo_whois(t, "Registry Expiry Date", "Expiration Date", "Expiry Date", "expires",
                                       "paid-till") or "")[:10]
        datos["modificado"] = (campo_whois(t, "Updated Date", "Last Modified", "changed") or "")[:10]
        datos["servidores_dns"] = sorted({m.lower().rstrip(".") for m in re.findall(
            r"^\s*(?:Name Server|nserver|Nameservers?)\s*:\s*(\S+)", t, re.I | re.M)})
        tit = {k: v for k, v in {"fn": campo_whois(t, "Registrant Name", "Registrant", "person"),
                                 "org": campo_whois(t, "Registrant Organization", "Registrant Organisation", "org"),
                                 "email": campo_whois(t, "Registrant Email"),
                                 "direccion": ", ".join(x for x in (campo_whois(t, "Registrant City"),
                                                                    campo_whois(t, "Registrant Country")) if x)}.items() if v}
        if tit:
            datos["titular"] = tit
        datos["correos"] = sorted({m.lower() for m in EMAIL_RE.findall(t)})
    datos = {k: v for k, v in datos.items() if v}
    # Algunos registros (p. ej. .es) contestan con un aviso legal y ningún dato: eso no es una ficha.
    utiles = ("registrador", "creado", "caduca", "servidores_dns", "titular", "contacto_administrative",
              "contacto_technical", "correos")
    if not any(datos.get(k) for k in utiles):
        no_consultada("Whois" if datos.get("origen") == "whois" else "RDAP",
                      "el registro de .es (Red.es) no da whois público ni RDAP: consulta el titular a mano en "
                      "dominios.es (búsquedas preparadas)" if DOMINIO.endswith(".es")
                      else "el registro respondió sin ningún dato del dominio")
        return []
    consultada()  # solo cuenta como consultado si el registro dio algún dato
    # Lectura humana y pistas
    for k, rot in (("registrador", "Registrador"), ("creado", "Registrado el"), ("caduca", "Caduca el"),
                   ("modificado", "Último cambio"), ("estado", "Estado")):
        if datos.get(k):
            txt.append(f"{rot}: {', '.join(datos[k]) if isinstance(datos[k], list) else datos[k]}")
    if datos.get("servidores_dns"):
        txt.append("Servidores DNS: " + ", ".join(datos["servidores_dns"]))
    correos = set(datos.get("correos") or [])
    for clave, rot in (("titular", "Titular"), ("contacto_administrative", "Contacto administrativo"),
                       ("contacto_technical", "Contacto técnico")):
        c = datos.get(clave)
        if not c:
            continue
        visibles = {k: v for k, v in c.items() if not OCULTO.search(v)}
        if not visibles:
            txt.append(f"{rot}: oculto por privacidad")
            continue
        txt.append(f"{rot}: " + " · ".join(visibles.values()))
        if visibles.get("email"):
            correos.add(visibles["email"].lower())
        if clave == "titular":
            if visibles.get("org"):
                pistas.append({"tipo": "empresa", "valor": visibles["org"], "motivo": "Titular del dominio (whois)",
                               "relacion": f"Titular del dominio {DOMINIO}", "organizacion": DOMINIO,
                               "fuente": datos.get("url"), "segun": datos["origen"]})
                ents.append(entidad("empresa", visibles["org"].upper(), nombre=visibles["org"]))
                rels.append(relacion(f"empresa:{visibles['org'].upper()}", ID, "titular_de", segun=datos["origen"]))
            if visibles.get("fn") and visibles.get("fn") != visibles.get("org") and len(visibles["fn"].split()) >= 2:
                pistas.append({"tipo": "nombre", "valor": visibles["fn"], "motivo": "Titular del dominio (whois)",
                               "relacion": f"Titular del dominio {DOMINIO}", "cargo": visibles.get("title"),
                               "organizacion": visibles.get("org") or DOMINIO, "fuente": datos.get("url"),
                               "segun": datos["origen"]})
                ents.append(entidad("persona", visibles["fn"]))
                rels.append(relacion(f"persona:{visibles['fn']}", ID, "titular_de", segun=datos["origen"]))
    for c in sorted(correos):
        if OCULTO.search(c) or re.search(r"abuse|registrar|whois|privacy|proxy", c):
            continue
        pistas.append({"tipo": "correo", "valor": c, "motivo": "Correo de contacto en el registro del dominio",
                       "relacion": f"Correo de contacto del dominio {DOMINIO}", "organizacion": DOMINIO,
                       "fuente": datos.get("url"), "segun": datos["origen"]})
        ents.append(entidad("correo", c))
        rels.append(relacion(f"correo:{c}", ID, "contacto_de"))
    if datos.get("registrador"):
        ents.append(entidad("organizacion", datos["registrador"], papel="registrador"))
        rels.append(relacion(ID, f"organizacion:{datos['registrador']}", "registrado_con", desde=datos.get("creado")))
    for ns in datos.get("servidores_dns") or []:
        ents.append(entidad("dominio", ns, papel="servidor DNS"))
        rels.append(relacion(ID, f"dominio:{ns}", "usa_dns"))
    return [item("registro", f"{DOMINIO} · registro del dominio ({datos['origen']})", "\n".join(txt), confianza=85,
                 publicado_por=f"Registro del dominio ({datos['origen']})", pistas=pistas,
                 datos={"fuente": "whois", **datos, "entidades": ents, "relaciones": rels})]


# ---------- DNS ----------
CORREO = {"google.com": "Google Workspace (Gmail)", "googlemail.com": "Google Workspace (Gmail)",
          "outlook.com": "Microsoft 365 (Outlook)", "protection.outlook.com": "Microsoft 365 (Outlook)",
          "zoho.com": "Zoho Mail", "zoho.eu": "Zoho Mail", "ovh.net": "OVH", "ionos.es": "IONOS (1&1)",
          "ionos.com": "IONOS (1&1)", "1and1.com": "IONOS (1&1)", "arsys.es": "Arsys", "dondominio.com": "DonDominio",
          "hostinger.com": "Hostinger", "secureserver.net": "GoDaddy", "mimecast.com": "Mimecast",
          "pphosted.com": "Proofpoint", "messagelabs.com": "Broadcom (Symantec)", "barracudanetworks.com": "Barracuda",
          "icloud.com": "iCloud Mail", "yandex.net": "Yandex Mail", "protonmail.ch": "Proton Mail",
          "webempresa.eu": "Webempresa", "raiolanetworks.es": "Raiola Networks", "cdmon.com": "cdmon",
          "acens.net": "Acens (Telefónica)", "nominalia.com": "Nominalia", "loading.es": "Loading"}
VERIFICA = {"google-site-verification": "Google (Search Console / Workspace)", "MS=": "Microsoft 365",
            "facebook-domain-verification": "Facebook / Meta Business", "apple-domain-verification": "Apple",
            "atlassian-domain-verification": "Atlassian (Jira, Confluence)", "docusign": "DocuSign",
            "zoom-domain-verification": "Zoom", "stripe-verification": "Stripe", "adobe-idp-site-verification": "Adobe",
            "globalsign": "GlobalSign", "hubspot": "HubSpot", "mailru-verification": "Mail.ru",
            "yandex-verification": "Yandex", "pinterest-site-verification": "Pinterest", "dropbox-domain-verification": "Dropbox",
            "slack-domain-verification": "Slack", "openai-domain-verification": "OpenAI", "notion-domain-verification": "Notion",
            "teamviewer-sso-verification": "TeamViewer", "brevo-code": "Brevo (Sendinblue)", "mailchimp": "Mailchimp",
            "shopify-verification": "Shopify", "wix-verification": "Wix", "cisco-ci-domain-verification": "Cisco Webex",
            "onetrust-domain-verification": "OneTrust", "amazonses": "Amazon SES", "_github-challenge": "GitHub"}
SPF = {"_spf.google.com": "Google Workspace", "spf.protection.outlook.com": "Microsoft 365",
       "servers.mcsv.net": "Mailchimp", "sendgrid.net": "SendGrid", "mailgun.org": "Mailgun",
       "amazonses.com": "Amazon SES", "spf.brevo.com": "Brevo", "sendinblue.com": "Brevo",
       "zoho": "Zoho", "mailjet.com": "Mailjet", "hubspotemail.net": "HubSpot", "salesforce.com": "Salesforce",
       "ovh.com": "OVH", "ionos": "IONOS", "acumbamail": "Acumbamail", "zendesk.com": "Zendesk", "freshdesk": "Freshdesk"}


def resolver():
    import dns.resolver
    r = dns.resolver.Resolver()
    r.lifetime, r.timeout = 12, 6
    return r


def consulta(r, nombre, tipo):
    import dns.exception
    import dns.resolver
    try:
        return [x.to_text() for x in r.resolve(nombre, tipo)]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.resolver.NoNameservers:
        raise RuntimeError(f"{tipo}: los servidores DNS fallaron (SERVFAIL)")
    except dns.exception.Timeout:
        raise RuntimeError(f"{tipo}: el servidor DNS no respondió")


def info_ip(ip):
    """Dueño de la red de una IP (RDAP de los registros regionales) y su nombre inverso (PTR)."""
    d = {"ip": ip}
    try:
        import dns.reversename
        d["ptr"] = (consulta(resolver(), dns.reversename.from_address(ip), "PTR") or [""])[0].rstrip(".")
    except Exception:  # noqa: BLE001
        pass
    try:
        r = pedir_json(f"https://rdap.org/ip/{ip}", timeout=25)
        d["red"] = r.get("name")
        d["pais"] = r.get("country")
        orgs = [e.get("org") or e.get("fn") for e in entidades_rdap(r) if set(e["roles"]) & {"registrant", "administrative"}]
        d["dueño"] = next((o for o in orgs if o), None) or r.get("name")
        consultada()
    except Exception as e:  # noqa: BLE001
        no_consultada(f"RDAP de la IP {ip}", str(e)[:100])
    return {k: v for k, v in d.items() if v}


def fuente_dns():
    r = resolver()
    reg, txt, pistas, ents, rels = {}, [], [], [entidad("dominio", DOMINIO)], []
    for t in ("A", "AAAA", "MX", "NS", "TXT", "SOA", "CAA"):
        try:
            reg[t] = consulta(r, DOMINIO, t)
            consultada()
        except Exception as e:  # noqa: BLE001
            no_consultada(f"DNS {t}", str(e))
    for nombre, t in ((f"_dmarc.{DOMINIO}", "TXT"), (f"www.{DOMINIO}", "CNAME"), (f"www.{DOMINIO}", "A")):
        try:
            reg[f"{nombre.split('.')[0]} {t}"] = consulta(r, nombre, t)
        except Exception as e:  # noqa: BLE001
            log(f"{nombre} {t}: {e}")
    if not any(reg.get(t) for t in ("A", "AAAA", "MX", "NS", "SOA")):
        if reg:
            return [item("dato", f"{DOMINIO} · sin registros DNS",
                         "El dominio no resuelve: no existe, está caducado o aparcado sin DNS.", confianza=70,
                         datos={"fuente": "dns", "registros": reg, "entidades": ents, "relaciones": []})]
        return []
    # Correo
    mx = sorted(reg.get("MX") or [], key=lambda x: int(x.split()[0]) if x.split()[0].isdigit() else 99)
    hosts_mx = [x.split()[-1].rstrip(".").lower() for x in mx]
    proveedor = next((n for h in hosts_mx for k, n in CORREO.items() if h == k or h.endswith("." + k)), None)
    if mx:
        txt.append("Correo (MX): " + ", ".join(hosts_mx) + (f" → {proveedor}" if proveedor else ""))
    if proveedor:
        ents.append(entidad("servicio", proveedor, uso="correo"))
        rels.append(relacion(ID, f"servicio:{proveedor}", "correo_en"))
    # TXT: SPF y verificaciones de servicios
    servicios = set()
    for t in reg.get("TXT") or []:
        t = t.strip('"').replace('" "', "")
        for k, n in VERIFICA.items():
            if t.lower().startswith(k.lower()):
                servicios.add(n)
        if t.lower().startswith("v=spf1"):
            txt.append(f"SPF: {t[:300]}")
            for k, n in SPF.items():
                if k in t.lower():
                    servicios.add(f"{n} (envía correo)")
    if servicios:
        txt.append("Servicios que usa (verificaciones en DNS): " + ", ".join(sorted(servicios)))
        for s in sorted(servicios):
            ents.append(entidad("servicio", s))
            rels.append(relacion(ID, f"servicio:{s}", "usa"))
    for t in reg.get("_dmarc TXT") or []:
        t = t.strip('"')
        txt.append(f"DMARC: {t[:300]}")
        for c in EMAIL_RE.findall(t):
            if not c.lower().endswith("." + DOMINIO) and not c.lower().endswith("@" + DOMINIO):
                txt.append(f"  (los informes DMARC van a {c}: un proveedor externo)")
    soa = (reg.get("SOA") or [""])[0].split()
    if len(soa) >= 2:
        rname = soa[1].rstrip(".")
        correo_soa = rname.replace(".", "@", 1) if "@" not in rname else rname
        txt.append(f"Responsable técnico (SOA): {correo_soa}")
        genericos = ("hostmaster", "dns", "root", "noc", "admin", "postmaster", "dnsadmin", "domains", "soporte", "support")
        if EMAIL_RE.fullmatch(correo_soa) and correo_soa.split("@")[1].endswith(DOMINIO) \
                and correo_soa.split("@")[0].lower() not in genericos:
            pistas.append({"tipo": "correo", "valor": correo_soa, "motivo": "Correo del responsable de la zona DNS (SOA)",
                           "relacion": f"Responsable técnico del dominio {DOMINIO}", "organizacion": DOMINIO})
    if reg.get("NS"):
        txt.append("Servidores DNS: " + ", ".join(x.rstrip(".") for x in reg["NS"]))
    if reg.get("CAA"):
        txt.append("Autoridades de certificación permitidas (CAA): " + ", ".join(reg["CAA"]))
    # Alojamiento: de quién son las IP
    ips = sorted(set((reg.get("A") or []) + (reg.get("www A") or [])))[:8]
    if ips:
        with ThreadPoolExecutor(4) as p:
            infos = list(p.map(info_ip, ips))
        txt.append("\nAlojamiento:")
        for i in infos:
            txt.append(f"  · {i['ip']}" + (f" ({i['ptr']})" if i.get("ptr") else "")
                       + (f" · {i['dueño']}" if i.get("dueño") else "") + (f" · {i['pais']}" if i.get("pais") else ""))
            ents.append(entidad("ip", i["ip"], ptr=i.get("ptr"), red=i.get("red"), pais=i.get("pais")))
            rels.append(relacion(ID, f"ip:{i['ip']}", "resuelve_a"))
            if i.get("dueño"):
                ents.append(entidad("organizacion", i["dueño"], papel="alojamiento"))
                rels.append(relacion(f"ip:{i['ip']}", f"organizacion:{i['dueño']}", "pertenece_a"))
        reg["ips"] = infos
    if reg.get("AAAA"):
        txt.append("IPv6: " + ", ".join(reg["AAAA"]))
    if reg.get("www CNAME"):
        txt.append("www apunta a: " + ", ".join(x.rstrip(".") for x in reg["www CNAME"]))
    return [item("dato", f"{DOMINIO} · DNS, correo y alojamiento", "\n".join(txt), url=f"https://{DOMINIO}",
                 confianza=90, publicado_por="Servidores DNS del dominio", pistas=pistas,
                 datos={"fuente": "dns", "registros": reg, "proveedor_correo": proveedor, "servicios": sorted(servicios),
                        "entidades": ents, "relaciones": rels})]


# ---------- Subdominios ----------
INTERESANTES = re.compile(r"(^|[.-])(admin|panel|cpanel|plesk|intranet|extranet|portal|vpn|remote|rdp|citrix|owa|"
                          r"webmail|mail|correo|dev|desa|test|pre|preprod|stag|staging|qa|uat|beta|demo|old|antiguo|"
                          r"backup|git|gitlab|jenkins|jira|confluence|wiki|api|sso|auth|login|crm|erp|sap|ftp|db|"
                          r"files|nas|cloud|grafana|kibana)([.-]|\d|$)", re.I)


def de_crtsh():
    req = urllib.request.Request(f"https://crt.sh/?q=%25.{DOMINIO}&output=json", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        datos = json.loads(r.read() or b"[]")
    nombres = set()
    for c in datos:
        for n in (c.get("name_value") or "").split("\n"):
            nombres.add(n)
    return nombres


def de_certspotter():
    d = pedir_json("https://api.certspotter.com/v1/issuances?" + urllib.parse.urlencode(
        {"domain": DOMINIO, "include_subdomains": "true", "expand": "dns_names"}), timeout=60)
    return {n for c in d for n in c.get("dns_names") or []}


def fuente_subdominios():
    nombres, fuentes = set(), []
    for nombre, f in (("crt.sh", de_crtsh), ("Cert Spotter", de_certspotter)):
        for intento in range(2):
            try:
                nombres |= f()
                consultada()
                fuentes.append(nombre)
                break
            except Exception as e:  # noqa: BLE001
                log(f"{nombre}: {e}")
                if intento:
                    no_consultada(nombre, str(e)[:150])
                else:
                    time.sleep(5)
    if not fuentes:
        return []
    subs = sorted({n.strip().lower().lstrip("*.").rstrip(".") for n in nombres}
                  - {DOMINIO, ""})
    subs = [s for s in subs if s.endswith("." + DOMINIO) and re.fullmatch(r"[a-z0-9.-]+", s)]
    if not subs:
        return [item("dato", f"{DOMINIO} · sin subdominios en los certificados",
                     f"Consultado en {', '.join(fuentes)}: ningún certificado público nombra subdominios.", confianza=60,
                     datos={"fuente": "subdominios", "subdominios": [], "entidades": [], "relaciones": []})]
    if len(subs) > 400:
        avisos.append(f"{len(subs)} subdominios: se comprueban los 400 primeros.")
    r = resolver()

    def vivo(s):
        try:
            return s, consulta(r, s, "A")
        except Exception:  # noqa: BLE001
            return s, None

    with ThreadPoolExecutor(16) as p:
        estado = dict(p.map(vivo, subs[:400]))
    activos = {s: ips for s, ips in estado.items() if ips}
    ents, rels = [entidad("dominio", DOMINIO)], []
    for s, ips in activos.items():
        ents.append(entidad("subdominio", s, interesante=bool(INTERESANTES.search(s.removesuffix("." + DOMINIO))) or None))
        rels.append(relacion(f"subdominio:{s}", ID, "subdominio_de"))
        for ip in ips[:3]:
            ents.append(entidad("ip", ip))
            rels.append(relacion(f"subdominio:{s}", f"ip:{ip}", "resuelve_a"))
    inter = [s for s in activos if INTERESANTES.search(s.removesuffix("." + DOMINIO))]
    txt = [f"{len(subs)} subdominios en certificados públicos ({', '.join(fuentes)}); {len(activos)} siguen resolviendo."]
    if inter:
        txt.append("\nLlamativos (paneles, correo, pruebas, accesos remotos…):")
        txt += [f"  · {s} → {', '.join(activos[s][:3])}" for s in inter[:40]]
    txt.append("\nActivos:")
    txt += [f"  · {s} → {', '.join(ips[:3])}" for s, ips in list(activos.items())[:150]]
    muertos = [s for s in subs[:400] if not estado.get(s)]
    if muertos:
        txt.append(f"\nYa no resuelven ({len(muertos)}): " + ", ".join(muertos[:80]) + (" …" if len(muertos) > 80 else ""))
    return [item("dato", f"{DOMINIO} · {len(activos)} subdominios activos de {len(subs)}", "\n".join(txt),
                 confianza=85, publicado_por="Registros públicos de certificados (Certificate Transparency)",
                 fuentes=[f"https://crt.sh/?q=%25.{DOMINIO}"],
                 datos={"fuente": "subdominios", "subdominios": subs, "activos": activos, "llamativos": inter,
                        "entidades": ents, "relaciones": rels})]


# ---------- Datos de una página: redes, correos, teléfonos, CIF y titular ----------
UA_WEB = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
REDES = {
    "LinkedIn": re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:company|school|showcase|in)/([^/?#\"'\s]+)", re.I),
    "Facebook": re.compile(r"https?://(?:www\.|m\.)?facebook\.com/(?!sharer|share|dialog|plugins|tr\b|groups/|events/|watch)"
                           r"([A-Za-z0-9.\-]{3,80})", re.I),
    "Instagram": re.compile(r"https?://(?:www\.)?instagram\.com/(?!p/|reel|explore|stories)([A-Za-z0-9._]{2,30})", re.I),
    "X (Twitter)": re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/(?!intent|share|search|hashtag|i/|home)([A-Za-z0-9_]{2,15})\b", re.I),
    "YouTube": re.compile(r"https?://(?:www\.)?youtube\.com/(?:@|c/|channel/|user/)([A-Za-z0-9._\-]{2,60})", re.I),
    "TikTok": re.compile(r"https?://(?:www\.)?tiktok\.com/@([A-Za-z0-9._]{2,30})", re.I),
    "GitHub": re.compile(r"https?://(?:www\.)?github\.com/([A-Za-z0-9\-]{2,39})(?:[/?#\"'\s]|$)", re.I),
    "WhatsApp": re.compile(r"https?://(?:wa\.me|api\.whatsapp\.com/send\?phone=)/?\+?(\d{8,15})", re.I),
    "Telegram": re.compile(r"https?://(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,32})", re.I),
}
TELEFONO_ES = re.compile(r"(?<![\d+])(?:\+34|0034)?[\s.\-]?([6789]\d{2})[\s.\-]?(\d{2,3})[\s.\-]?(\d{2,3})[\s.\-]?(\d{0,3})(?!\d)")
CIF_RE = re.compile(r"\b([ABCDEFGHJNPQRSUVW])[-\s.]?(\d{7})[-\s.]?([0-9A-J])\b")
# Razón social: palabras que empiezan por mayúscula (con «y», «de»…) seguidas de la forma jurídica.
TITULAR_RE = re.compile(r"((?:[A-ZÁÉÍÓÚÑ0-9][\w&'’\-]*\.?(?:\s+(?:y|e|de|del|la|las|los))*\s+){0,7}[A-ZÁÉÍÓÚÑ0-9][\w&'’\-]*)"
                        r",?\s+(S\.\s?L\.(?:\s?U\.)?|S\.\s?A\.(?:\s?U\.)?|SLU|SAU|SL|SA|SOCIEDAD LIMITADA|"
                        r"SOCIEDAD AN[OÓ]NIMA|S\.\s?COOP\.?|SLL|SLP)(?=[\s,.;:)]|$)")
PAGINAS = re.compile(r"aviso[-_ ]?legal|legal|privacidad|privacy|contact|quienes|qui[eé]nes|about|nosotros|empresa|"
                     r"equipo|team|imprint|impressum|condiciones", re.I)


def cif_valido(cif):
    m = re.fullmatch(r"([ABCDEFGHJNPQRSUVW])(\d{7})([0-9A-J])", cif or "")
    if not m:
        return False
    d = m.group(2)
    suma = sum(int(d[i]) for i in (1, 3, 5)) + sum(sum(divmod(int(d[i]) * 2, 10)) for i in (0, 2, 4, 6))
    digito = (10 - suma % 10) % 10
    ctrl = m.group(3)
    if m.group(1) in "PQRSNW":
        return ctrl == "JABCDEFGHI"[digito]
    if m.group(1) in "ABEH":
        return ctrl == str(digito)
    return ctrl in (str(digito), "JABCDEFGHI"[digito])


def bajar(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA_WEB, "Accept": "text/html,*/*", "Accept-Language": "es-ES,es"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


def texto_html(html):
    import html as h
    t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return " ".join(h.unescape(t).split())


def datos_pagina(html):
    """Redes enlazadas, correos, teléfonos, CIF y titular (razón social) de una página."""
    import html as h
    crudo = h.unescape(html)
    texto = texto_html(html)
    redes = {}
    for red, rx in REDES.items():
        for m in rx.finditer(crudo):
            redes.setdefault(red, set()).add(urllib.parse.unquote(m.group(1)).rstrip("/"))
    correos = {c.lower() for c in EMAIL_RE.findall(crudo.replace("mailto:", " "))
               if not re.search(r"\.(png|jpe?g|gif|webp|svg)$|example\.|sentry|wixpress|@\d", c, re.I)}
    telefonos = set()
    for m in TELEFONO_ES.finditer(texto):
        n = "".join(m.groups())
        if len(n) == 9:
            telefonos.add("+34" + n)
    cifs = {c for c in ("".join(m.groups()) for m in CIF_RE.finditer(texto.upper())) if cif_valido(c)}
    titulares = set()
    for m in TITULAR_RE.finditer(texto):
        palabras = m.group(1).split()
        while palabras and palabras[0].lower().strip(".") in ("el", "la", "los", "las", "de", "por", "con", "en", "este",
                                                              "esta", "todos", "copyright", "©", "aviso", "titular") \
                or palabras[0].isdigit():
            palabras.pop(0)
        t = " ".join(palabras + [m.group(2)])
        if palabras and 3 < len(t) < 90:
            titulares.add(t)
    return {"redes": {k: sorted(v) for k, v in redes.items()}, "correos": sorted(correos), "telefonos": sorted(telefonos),
            "cifs": sorted(cifs), "titulares": sorted(titulares)[:5], "titulo": (re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
                                                                                 or [None, ""])[1].strip()[:200]}


def enlaces_internos(html, base):
    vistos = []
    for m in re.finditer(r"""href=["']([^"'#]+)["']""", html, re.I):
        u = urllib.parse.urljoin(base, m.group(1))
        p = urllib.parse.urlparse(u)
        if p.scheme in ("http", "https") and p.netloc.lower().removeprefix("www.") == DOMINIO and PAGINAS.search(p.path) \
                and u not in vistos and not re.search(r"\.(pdf|jpe?g|png|zip)$", p.path, re.I):
            vistos.append(u)
    return vistos


def ficha_pagina(url, d, titulo, publica, url_ficha=None, fecha=None):
    """Ficha con lo que dice una página (actual o archivada) y sus pistas para el grafo."""
    pistas, ents, rels, txt = [], [entidad("dominio", DOMINIO)], [], []
    id_web = f"web:{url_ficha or url}"
    ents.append(entidad("web", url_ficha or url, fecha=fecha))
    rels.append(relacion(id_web, ID, "pagina_de"))
    if d["titulares"]:
        txt.append("Titular que figura: " + "; ".join(d["titulares"]))
        for t in d["titulares"][:2]:
            pistas.append({"tipo": "empresa", "valor": t, "motivo": "Titular de la web (aviso legal)"})
            ents.append(entidad("empresa", t.upper(), nombre=t))
            rels.append(relacion(f"empresa:{t.upper()}", ID, "titular_de", segun="aviso legal", fecha=fecha))
    if d["cifs"]:
        txt.append("CIF: " + ", ".join(d["cifs"]))
        for c in d["cifs"][:2]:
            pistas.append({"tipo": "empresa", "valor": c, "motivo": "CIF que figura en la web"})
    for red, cuentas in d["redes"].items():
        txt.append(f"{red}: " + ", ".join(cuentas[:5]))
        for a in cuentas[:3]:
            if red in ("WhatsApp",):
                pistas.append({"tipo": "telefono", "valor": "+" + a.lstrip("+"), "motivo": "WhatsApp enlazado en la web"})
                continue
            if red != "LinkedIn" and re.fullmatch(r"[A-Za-z0-9._\-]{2,64}", a):
                pistas.append({"tipo": "alias", "valor": a, "motivo": f"Cuenta de {red} enlazada en la web"})
            ents.append(entidad("cuenta", f"{red}/{a}", red=red, alias=a))
            rels.append(relacion(f"cuenta:{red}/{a}", ID, "cuenta_de", segun="enlace en la web", fecha=fecha))
    if d["correos"]:
        txt.append("Correos: " + ", ".join(d["correos"][:15]))
        for c in d["correos"][:15]:
            pistas.append({"tipo": "correo", "valor": c, "motivo": "Publicado en la web"})
            ents.append(entidad("correo", c))
            rels.append(relacion(f"correo:{c}", id_web, "publicado_en", fecha=fecha))
    if d["telefonos"]:
        txt.append("Teléfonos: " + ", ".join(d["telefonos"][:8]))
        for t in d["telefonos"][:8]:
            pistas.append({"tipo": "telefono", "valor": t, "motivo": "Publicado en la web"})
            ents.append(entidad("telefono", t))
            rels.append(relacion(f"telefono:{t}", id_web, "publicado_en", fecha=fecha))
    if not txt:
        return None
    # Contexto de cada pista: de qué web sale, en qué página y de qué fecha (si es una copia archivada)
    donde = f"la web de {DOMINIO}" + (f" (copia archivada de {fecha})" if fecha else "")
    rel = {"Titular de la web (aviso legal)": f"Titular de {donde}", "CIF que figura en la web": f"CIF que figura en {donde}",
           "WhatsApp enlazado en la web": f"WhatsApp de contacto en {donde}",
           "Publicado en la web": None}
    for p in pistas:
        if p["motivo"].startswith("Cuenta de "):
            p["relacion"] = f"Cuenta de {p['motivo'][10:].split(' enlazada')[0]} enlazada en {donde}"
        elif rel.get(p["motivo"]):
            p["relacion"] = rel[p["motivo"]]
        else:
            p["relacion"] = f"{'Correo' if p['tipo'] == 'correo' else 'Teléfono'} de contacto publicado en {donde}"
        p.update(organizacion=DOMINIO, fuente=url_ficha or url, **({"fecha": fecha} if fecha else {}))
    return item("dato", titulo, "\n".join(txt), url=url_ficha or url, confianza=80, publicado_por=publica, pistas=pistas,
                datos={**d, "pagina": url, "fecha": fecha, "entidades": ents, "relaciones": rels})


# ---------- Web actual ----------
def fuente_web():
    items, html, base = [], None, None
    for u in (f"https://{DOMINIO}/", f"https://www.{DOMINIO}/", f"http://{DOMINIO}/"):
        try:
            base, html = bajar(u)
            consultada()
            break
        except Exception as e:  # noqa: BLE001
            log(f"{u}: {e}")
    if html is None:
        no_consultada("Web del dominio", "no responde por https ni por http")
        return []
    paginas = [(base, html)]
    for u in enlaces_internos(html, base)[:5]:
        try:
            paginas.append(bajar(u))
            consultada()
        except Exception as e:  # noqa: BLE001
            no_consultada(u, str(e)[:100])
    for u, h in paginas:
        d = datos_pagina(h)
        f = ficha_pagina(u, d, f"Web de {DOMINIO}: {urllib.parse.urlparse(u).path or '/'} · {d['titulo'][:90]}",
                         f"Titular de {DOMINIO}")
        if f:
            items.append(f)
    avisos.append(f"Leídas {len(paginas)} páginas de la web (portada y aviso legal, contacto, quiénes somos…).")
    return items


# ---------- Histórico (Wayback Machine) ----------
def cdx(params):
    req = urllib.request.Request("https://web.archive.org/cdx/search/cdx?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        filas = json.loads(r.read() or b"[]")
    return filas[1:] if filas else []


def fecha_wb(ts):
    return f"{ts[6:8]}/{ts[4:6]}/{ts[:4]}"


def fuente_historico():
    try:
        meses = cdx({"url": DOMINIO, "output": "json", "fl": "timestamp,statuscode", "filter": "statuscode:200",
                     "collapse": "timestamp:6"})
        consultada()
    except Exception as e:  # noqa: BLE001
        no_consultada("Wayback Machine", str(e)[:150])
        return []
    if not meses:
        return [item("dato", f"{DOMINIO} · sin capturas en Wayback Machine",
                     "Internet Archive no tiene ninguna copia de la portada de este dominio.", confianza=70,
                     url=f"https://web.archive.org/web/*/{DOMINIO}", datos={"capturas": 0, "entidades": [], "relaciones": []})]
    años = Counter(ts[:4] for ts, _ in meses)
    primera, ultima = meses[0][0], meses[-1][0]
    txt = [f"Primera copia: {fecha_wb(primera)} · última: {fecha_wb(ultima)}.",
           "Meses con copia, por año: " + ", ".join(f"{a}: {n}" for a, n in sorted(años.items()))]
    huecos = [a for a in range(int(primera[:4]), int(ultima[:4]) + 1) if str(a) not in años]
    if huecos:
        txt.append("Años sin ninguna copia (¿web caída o cambio de dueño?): " + ", ".join(map(str, huecos)))
    items = [item("dato", f"{DOMINIO} · en Internet Archive desde {primera[:4]}", "\n".join(txt), confianza=90,
                  url=f"https://web.archive.org/web/{primera}/{DOMINIO}", fuentes=[f"https://web.archive.org/web/*/{DOMINIO}"],
                  publicado_por="Internet Archive (Wayback Machine)",
                  datos={"primera": primera, "ultima": ultima, "por_año": dict(años),
                         "entidades": [entidad("dominio", DOMINIO, desde=primera[:8])], "relaciones": []})]
    # Páginas antiguas que suelen dar el titular y los contactos: la portada más antigua y el aviso legal,
    # contacto, quiénes somos… en su primera copia.
    try:
        todas = cdx({"url": f"{DOMINIO}/*", "output": "json", "fl": "timestamp,original", "filter": "statuscode:200",
                     "collapse": "urlkey", "limit": "5000"})
        consultada()
    except Exception as e:  # noqa: BLE001
        no_consultada("Wayback Machine (páginas)", str(e)[:150])
        todas = []
    elegidas, rutas = [(primera, f"http://{DOMINIO}/")], set()
    for ts, orig in todas:
        ruta = urllib.parse.urlparse(orig).path.lower().rstrip("/")
        clave = re.sub(r"\.(html?|php|aspx?)$", "", ruta)
        if PAGINAS.search(ruta) and clave not in rutas and not re.search(r"\.(pdf|jpe?g|png|gif|css|js|zip)$", ruta):
            rutas.add(clave)
            elegidas.append((ts, orig))
        if len(elegidas) >= 8:
            break
    if ultima != primera:
        elegidas.insert(1, (ultima, f"http://{DOMINIO}/"))
    for ts, orig in elegidas:
        crudo = f"https://web.archive.org/web/{ts}id_/{orig}"
        vista = f"https://web.archive.org/web/{ts}/{orig}"
        try:
            _, h = bajar(crudo, timeout=60)
            consultada()
        except Exception as e:  # noqa: BLE001
            no_consultada(f"Copia de {orig} ({fecha_wb(ts)})", str(e)[:100])
            continue
        d = datos_pagina(h)
        f = ficha_pagina(orig, d, f"Copia del {fecha_wb(ts)} de {urllib.parse.urlparse(orig).path or '/'} · {d['titulo'][:80]}",
                         f"Titular de {DOMINIO} en {ts[:4]} (copia de Internet Archive)", url_ficha=vista, fecha=ts[:8])
        if f:
            items.append(f)
        time.sleep(1)
    avisos.append(f"{len(meses)} meses con copia; se leen {len(elegidas)} páginas antiguas (portada, aviso legal, contacto…).")
    return items


try:
    items = {"whois": fuente_whois, "dns": fuente_dns, "subdominios": fuente_subdominios, "web": fuente_web,
             "historico": fuente_historico}[FUENTE]()
    emitir(H, items, avisos)
except Exception as e:  # noqa: BLE001
    log(f"Error: {e!r}")
    emitir(H, avisos=avisos, error=f"Fallo inesperado: {e}"[:400])
