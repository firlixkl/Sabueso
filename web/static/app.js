/* Sabueso · interfaz web (sin dependencias).
 * Todo el texto que viene de las herramientas se inserta con textContent:
 * los resultados son datos de terceros y nunca se interpretan como HTML. */
"use strict";

const TIPOS = { nombre: "Nombre", alias: "Alias", correo: "Correo", telefono: "Teléfono", imagen: "Imagen",
  empresa: "Empresa", dominio: "Dominio" };
// Pestañas de cada sección de la cabecera. Un caso guarda búsquedas de las dos secciones.
const SECCIONES = { personas: ["nombre", "alias", "correo", "telefono", "imagen"], empresas: ["empresa", "dominio"] };
// Lo que se muestra de cada búsqueda: en las de imagen, el nombre del archivo (el valor es su SHA-256).
const valorBusqueda = (b) => (b.tipo === "imagen" ? (b.extra || {}).nombre || `${b.valor.slice(0, 12)}…` : b.valor);
const RÓTULO = { alias: "ALIAS:", correo: "CORREO:", telefono: "TELÉFONO:", empresa: "EMPRESA O CIF:", dominio: "DOMINIO:" };
const EJEMPLO = { alias: "pacoperez84", correo: "nombre@dominio.es", telefono: "+34 612 345 678",
  empresa: "Construcciones Pérez SL  ·  o el CIF: B12345678", dominio: "empresa.es" };

const estado = {
  herramientas: [],
  caso: null,
  hallazgos: [],
  seccion: localStorage.getItem("sabueso.seccion") === "empresas" ? "empresas" : "personas",
  tipo: localStorage.getItem("sabueso.seccion") === "empresas" ? "empresa" : "nombre",
  rellenar: null, // datos para rellenar el formulario de nombre desde una pista
  filtro: "todos",
  // Fuentes ocultas en los resultados y paneles plegados: se recuerdan entre visitas.
  ocultas: new Set(JSON.parse(localStorage.getItem("sabueso.ocultas") || "[]")),
  plegados: new Set(JSON.parse(localStorage.getItem("sabueso.plegados") || "[]")),
  filtroBusqueda: null,
  abiertos: new Set(),
  sondeo: null,
};

// ---------- utilidades ----------
function h(tag, attrs, ...hijos) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of hijos.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}
const $ = (s) => document.querySelector(s);
const enlaceSeguro = (u) => (typeof u === "string" && /^https?:\/\//i.test(u) ? u : null);
const fecha = (iso) => (iso ? new Date(iso).toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" }) : "");
const num = (caso, orden) => `${String(caso.id).padStart(3, "0")}-${orden}`;

async function api(metodo, ruta, cuerpo) {
  const r = await fetch(ruta, {
    method: metodo,
    cache: "no-store",
    headers: cuerpo ? { "Content-Type": "application/json" } : {},
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
  });
  if (!r.ok) {
    let msg = `Error ${r.status}`;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : msg; } catch (_) { /* nada */ }
    throw new Error(msg);
  }
  return r.status === 204 ? null : r.json();
}

function confirmar(titulo, texto, { boton = "CONFIRMAR", extra = null, peligro = true } = {}) {
  const d = $("#dlg-confirmar");
  $("#conf-titulo").textContent = titulo;
  $("#conf-texto").textContent = texto;
  const ex = $("#conf-extra");
  ex.replaceChildren(...(extra ? [extra] : []));
  const si = $("#conf-si");
  si.textContent = boton;
  si.className = peligro ? "boton-peligro" : "boton-simple";
  return new Promise((res) => {
    const terminar = (valor) => {
      d.removeEventListener("click", fin);
      d.removeEventListener("cancel", cancelar);
      if (d.open) d.close();
      res(valor);
    };
    const fin = (e) => {
      const b = e.target.closest("button[data-r]");
      if (b) terminar(b.dataset.r === "si");
    };
    // Con Esc se cancela y se quitan los dos manejadores (antes se quedaba colgado el de clic).
    const cancelar = (e) => { e.preventDefault(); terminar(false); };
    d.addEventListener("click", fin);
    d.addEventListener("cancel", cancelar);
    d.showModal();
  });
}

// ---------- tema ----------
function pintarTema() {
  const t = document.documentElement.dataset.tema;
  $("#tema").textContent = t === "oscuro" ? "MODO CLARO" : "MODO OSCURO";
}
$("#tema").addEventListener("click", () => {
  const t = document.documentElement.dataset.tema === "oscuro" ? "claro" : "oscuro";
  document.documentElement.dataset.tema = t;
  localStorage.setItem("sabueso.tema", t);
  pintarTema();
});

// ---------- navegación ----------
function irA(ruta) { if (location.hash !== ruta) location.hash = ruta; else enrutar(); }
$("#ir-casos").addEventListener("click", () => irA("#/"));
$("#nav-casos").addEventListener("click", () => irA("#/"));
$("#nav-conexiones").addEventListener("click", () => irA("#/conexiones"));
$("#nav-grafo").addEventListener("click", () => irA(estado.ultimoCaso ? `#/grafo/${estado.ultimoCaso}` : "#/grafo"));
function irSeccion(seccion) {
  if (estado.seccion !== seccion) {
    estado.seccion = seccion;
    estado.tipo = SECCIONES[seccion][0];
    localStorage.setItem("sabueso.seccion", seccion);
  }
  irA(estado.ultimoCaso ? `#/caso/${estado.ultimoCaso}` : "#/");
}
const navSeccion = () => (estado.seccion === "empresas" ? "#nav-empresas" : "#nav-personas");
$("#nav-personas").addEventListener("click", () => irSeccion("personas"));
$("#nav-empresas").addEventListener("click", () => irSeccion("empresas"));
function marcarNav(id) {
  for (const b of document.querySelectorAll(".cabecera nav .pestana-nav")) {
    b.classList.remove("activa");
    b.removeAttribute("aria-current");
  }
  $(id).classList.add("activa");
  $(id).setAttribute("aria-current", "page");
}
window.addEventListener("hashchange", enrutar);

async function enrutar() {
  try {
    await enrutarSinCapturar();
  } catch (e) {
    $("#principal").replaceChildren(h("div", { class: "vacio" },
      `No se ha podido cargar esta página (${e.message}). Si acabas de reiniciar Sabueso, espera unos segundos y recarga.`));
  }
}

async function enrutarSinCapturar() {
  clearTimeout(estado.sondeo);
  const m = location.hash.match(/^#\/caso\/(\d+)/);
  const g = location.hash.match(/^#\/grafo(?:\/(\d+))?/);
  if (g) {
    await pintarVistaGrafo(g[1] ? Number(g[1]) : null); // grafo.js
  } else if (location.hash.startsWith("#/conexiones")) {
    estado.caso = null;
    await pintarConexiones();
  } else if (m) {
    estado.filtroBusqueda = null;
    await abrirCaso(Number(m[1]));
  } else {
    estado.caso = null;
    await pintarArchivo();
  }
}

// ---------- archivo de casos ----------
async function pintarArchivo() {
  marcarNav("#nav-casos");
  const casos = await api("GET", "/api/casos");
  const lat = $("#lateral");
  lat.replaceChildren(
    h("div", { class: "etiqueta" }, "Archivo"),
    h("p", {}, "Cada caso es una carpeta: guarda sus búsquedas, las fichas encontradas y si las has dado por válidas o descartadas."),
    h("div", { class: "acciones-caso" },
      casos.length ? h("button", { class: "boton-texto", type: "button", onclick: borrarTodo }, "Borrar todo el historial") : null,
      h("div", { class: "legal" }, "Uso legítimo: la responsabilidad es de quien inicia la búsqueda.")),
  );

  const entrada = h("input", { type: "text", id: "nombre-caso", placeholder: "Paco Pérez", maxlength: "120", autocomplete: "off" });
  const err = h("div", { class: "error-form", role: "alert" });
  const crear = async (ev) => {
    ev.preventDefault();
    try {
      const c = await api("POST", "/api/casos", { nombre: entrada.value });
      irA(`#/caso/${c.id}`);
    } catch (e) { err.textContent = e.message; }
  };
  const archivador = casos.length
    ? h("div", { class: "archivador" }, casos.map((c) =>
        h("button", { class: "caso-tarjeta", type: "button", onclick: () => irA(`#/caso/${c.id}`) },
          h("span", { class: "solapa" }, `EXP. Nº ${c.numero}`),
          h("span", { class: "carpeta" },
            h("span", { class: "nombre", style: "display:block" }, c.nombre.toUpperCase()),
            h("span", { class: "meta", style: "display:block" }, `Abierto: ${fecha(c.creado)} · ${c.resumen.busquedas} búsquedas`),
            h("span", { class: "cuentas", style: "display:block" },
              `${c.resumen.validos} válidos · ${c.resumen.descartados} descartados · ${c.resumen.pendientes} pendientes`)))))
    : h("div", { class: "vacio" }, "Todavía no hay ningún caso. Crea el primero con el nombre de la persona o del asunto que investigas.");

  $("#principal").replaceChildren(
    h("h1", {}, "Archivo de casos"),
    h("form", { class: "nuevo-caso", onsubmit: crear },
      h("label", { for: "nombre-caso", class: "rotulo muted" }, "NUEVO CASO:"),
      h("span", { class: "consulta-fila", style: "flex:1" }, entrada),
      h("button", { class: "flecha", type: "submit" }, "ABRIR")),
    err,
    archivador,
  );
  entrada.focus();
}

async function borrarTodo() {
  const campo = h("input", { type: "text", placeholder: "Escribe BORRAR", "aria-label": "Escribe BORRAR para confirmar" });
  const ok = await confirmar("Borrar todo el historial",
    "Se eliminarán TODOS los casos, búsquedas y fichas, y se reescribirá la base de datos para que no queden restos. No se puede deshacer.",
    { boton: "BORRAR TODO", extra: campo });
  if (!ok) return;
  try {
    await api("POST", "/api/borrar-todo", { confirmar: campo.value.trim().toUpperCase() });
    irA("#/");
  } catch (e) { alert(e.message); }
}

// ---------- caso ----------
async function abrirCaso(id) {
  marcarNav(navSeccion());
  try {
    estado.caso = await api("GET", `/api/casos/${id}`);
    estado.ultimoCaso = id;
  } catch (e) {
    irA("#/");
    return;
  }
  ponerHallazgos(await api("GET", `/api/casos/${id}/hallazgos`));
  estado.relacionados = await api("GET", `/api/casos/${id}/relacionados`);
  if (!estado.abiertos.size && estado.caso.busquedas[0]) estado.abiertos.add(estado.caso.busquedas[0].id);
  pintarCaso();
  programarSondeo();
}

// La ficha técnica de una imagen no es un hallazgo (no se valida ni se descarta): va aparte.
function ponerHallazgos(hs) {
  estado.tecnicas = Object.fromEntries(hs.filter((x) => x.tipo === "tecnica").map((x) => [x.busqueda_id, x]));
  estado.hallazgos = hs.filter((x) => x.tipo !== "tecnica");
}

function programarSondeo() {
  clearTimeout(estado.sondeo);
  if (!estado.caso || !(estado.caso.resumen.en_curso || estado.caso.resumen.capturando)) return;
  estado.sondeo = setTimeout(async () => {
    if (!estado.caso) return;
    const id = estado.caso.id;
    try {
      const [c, hs, rel] = await Promise.all([api("GET", `/api/casos/${id}`), api("GET", `/api/casos/${id}/hallazgos`),
        api("GET", `/api/casos/${id}/relacionados`)]);
      if (!estado.caso || estado.caso.id !== id) return;
      estado.caso = c;
      ponerHallazgos(hs);
      estado.relacionados = rel;
      pintarLateral();
      pintarResultados();
    } catch (_) { /* reintenta */ }
    programarSondeo();
  }, 2500);
}

function pintarCaso() {
  pintarLateral();
  const p = $("#principal");
  p.replaceChildren(
    h("h1", {}, "Nueva consulta"),
    formularioConsulta(),
    h("div", { id: "resultados", style: "display:flex;flex-direction:column;gap:14px" }),
  );
  pintarResultados();
}

function pintarLateral() {
  const c = estado.caso;
  const r = c.resumen;
  const filas = c.busquedas.map((b) => {
    const enCurso = b.ejecuciones.some((e) => e.estado === "pendiente" || e.estado === "ejecutando");
    return h("div", { class: "registro-fila" + (estado.filtroBusqueda === b.id ? " filtrada" : "") },
      h("button", { class: "ir", type: "button", title: "Ver solo esta búsqueda",
        onclick: () => { estado.filtroBusqueda = estado.filtroBusqueda === b.id ? null : b.id; estado.abiertos.add(b.id); pintarLateral(); pintarResultados(); } },
        h("span", { class: "t" }, `${TIPOS[b.tipo]}: `), h("span", { class: "v" }, valorBusqueda(b)),
        h("span", { class: "e" + (enCurso ? " en-curso" : "") },
          enCurso ? "buscando…" : `${b.n_hallazgos} fichas · ${fecha(b.creado)}`)),
      h("button", { class: "borrar-x", type: "button", "aria-label": `Borrar la búsqueda ${valorBusqueda(b)}`, title: "Borrar esta búsqueda y sus fichas",
        onclick: () => borrarBusqueda(b) }, "✕"));
  });
  $("#lateral").replaceChildren(
    h("div", { class: "solapa" }, `EXP. Nº ${c.numero}`),
    h("div", { class: "carpeta" },
      h("div", { class: "nombre" }, c.nombre.toUpperCase()),
      h("div", { class: "meta" }, `Abierto: ${fecha(c.creado)} · ${r.busquedas} búsquedas`),
      h("div", { class: "cuentas" }, `${r.validos} válidos · ${r.descartados} descartados · ${r.pendientes} pendientes`)),
    h("div", { class: "etiqueta", style: "margin:18px 0 6px" }, "Registro de búsquedas"),
    filas.length ? h("div", { class: "registro" }, filas) : h("div", { class: "muted", style: "font-size:13px" }, "Aún no hay búsquedas."),
    h("div", { class: "acciones-caso" },
      h("button", { class: "boton-doble", type: "button", onclick: exportarPDF, disabled: !r.total }, "EXPORTAR INFORME PDF"),
      h("button", { class: "boton-texto", type: "button", onclick: capturarCaso, style: "color:var(--sepia)",
        title: "Captura las páginas de las fichas que aún no tienen captura o cuya captura falló" },
        r.capturando ? `Capturando páginas… (${r.capturando})` : "Capturar las páginas que faltan"),
      h("button", { class: "boton-texto", type: "button", onclick: borrarCaso }, "Borrar este caso por completo"),
      h("div", { class: "legal" }, "Uso legítimo: la responsabilidad es de quien inicia la búsqueda.")),
  );
}

// Campos de la búsqueda por nombre: [clave, rótulo, ejemplo, obligatorio]
const CAMPOS_NOMBRE = [
  ["nombre", "Nombre", "José Luis", true], ["apellido1", "Primer apellido", "Pérez", true],
  ["apellido2", "Segundo apellido", "García", false],
];
const CONTEXTO_NOMBRE = [
  ["ciudad", "Ciudad o provincia", "Valencia"], ["empresa", "Empresa o centro", "Mercadona"],
  ["profesion", "Profesión", "enfermera"], ["pais", "País", "España"],
];
const AYUDA = {
  afinar: "Sirven para separar a las personas que se llaman igual: si aparecen en la misma página que el nombre, la ficha sube de confianza.",
  diminutivos: "Busca también Paco por Francisco, Pepe por José… Trae más resultados, y más de otras personas.",
  estricta: "Solo el nombre exactamente como lo escribes, sin variantes ni diminutivos. Con «Paco Pérez» descarta «Juan Paco Pérez» y «Paco Pérez Gómez»; con «Paco Pérez Gómez» descarta «Paco Pérez» a secas.",
  fuentes: "Todas usan el buscador local SearXNG. Cada búsqueda trae además enlaces preparados para abrir a mano (Google, LinkedIn con tu sesión, BOE…).",
};
const ayuda = (texto) => h("span", { class: "ayuda", title: texto, "aria-label": texto, tabindex: "0" }, "?");

function camposNombre() {
  const r = estado.rellenar || {};
  const entradas = {};
  const campo = ([k, , ej, obl], grande) => {
    const i = h("input", { type: "text", id: `n-${k}`, name: k, placeholder: ej, autocomplete: "off", spellcheck: "false",
      maxlength: grande ? "60" : "80", required: obl, value: r[k] || (k === "pais" ? "España" : null) });
    entradas[k] = i;
    return i;
  };
  const principales = h("div", { class: "nombre-campos" }, CAMPOS_NOMBRE.map((c) =>
    h("label", { class: "nombre-campo" },
      h("span", { class: "rotulo" }, c[1].toUpperCase(), c[3] ? null : h("span", { class: "opcional" }, " · opcional")),
      campo(c, true))));
  const contexto = h("div", { class: "nombre-contexto" }, CONTEXTO_NOMBRE.map((c) =>
    h("label", {}, h("span", {}, c[1]), campo([c[0], c[1], c[2], false], false))));
  const resumenAfinar = h("span", { class: "afinar-resumen" });
  const pintarResumen = () => {
    const v = CONTEXTO_NOMBRE.map(([k]) => entradas[k].value.trim()).filter((x, n) => x && !(n === 3 && x === "España"));
    resumenAfinar.textContent = v.length ? v.join(" · ") : "";
  };
  contexto.addEventListener("input", pintarResumen);
  pintarResumen();
  const casilla = (k, texto) => {
    const i = h("input", { type: "checkbox", id: `n-${k}`, checked: !!r[k] });
    entradas[k] = i;
    return h("label", { class: "opcion" }, i, ` ${texto}`, ayuda(AYUDA[k]));
  };
  return {
    entradas,
    persona: principales,
    afinar: h("details", { class: "afinar", open: CONTEXTO_NOMBRE.some(([k]) => k !== "pais" && r[k]) || null },
      h("summary", {}, "Afinar", ayuda(AYUDA.afinar), resumenAfinar),
      contexto),
    opciones: [casilla("diminutivos", "Diminutivos"), casilla("estricta", "Estricta")],
  };
}

AYUDA.empresa = "Escribe la denominación (mejor con su forma jurídica: SL, SA…) o el CIF. El BORME y los directorios se buscan con el buscador local; Sabueso descarga los BORME de boe.es y lee los nombramientos y ceses. Cada búsqueda trae además enlaces preparados (BOE, LibreBORME, Infocif, Registradores…).";
AYUDA.dominio = "Escribe el dominio (o pega la URL de la web). Whois y DNS consultan los registros públicos del dominio; los subdominios salen de los certificados públicos (crt.sh). No se ataca ni se escanea la web.";
AYUDA.imagen = "Los metadatos se leen sin conexión. La búsqueda inversa automática envía la imagen a Yandex, Bing y TinEye: viene marcada; desmárcala si no quieres que la imagen salga del equipo. Siempre tienes además búsquedas preparadas para hacerla a mano.";

function camposImagen() {
  let archivo = null;
  const vista = h("div", { class: "vista-imagen" }, h("span", { class: "muted" }, "Sin imagen"));
  const nombreArchivo = h("span", { class: "muted" });
  const fichero = h("input", { type: "file", id: "img-archivo", accept: "image/*,.heic,.heif", class: "oculto" });
  const url = h("input", { type: "text", id: "q", placeholder: "https://… (o pega aquí la URL de la imagen)", autocomplete: "off", spellcheck: "false" });
  const elegir = (f) => {
    if (!f) return;
    if (f.size > 25 * 1024 * 1024) { alert("La imagen pesa más de 25 MB."); return; }
    archivo = f;
    url.value = "";
    nombreArchivo.textContent = `${f.name} · ${(f.size / 1024).toFixed(0)} KB`;
    const u = URL.createObjectURL(f);
    const i = h("img", { src: u, alt: f.name });
    i.onerror = () => vista.replaceChildren(h("span", { class: "muted" }, "Sin vista previa (HEIC/TIFF): se analiza igual."));
    vista.replaceChildren(i);
  };
  fichero.addEventListener("change", () => elegir(fichero.files[0]));
  url.addEventListener("input", () => {
    if (url.value.trim()) { archivo = null; fichero.value = ""; nombreArchivo.textContent = ""; vista.replaceChildren(h("span", { class: "muted" }, "Se descargará al buscar")); }
  });
  const zona = h("label", { class: "zona-imagen", for: "img-archivo" },
    vista, h("div", {}, h("b", {}, "Elige una imagen"), " o arrástrala aquí", h("br"), nombreArchivo,
      h("div", { class: "muted", style: "font-size:12px" }, "JPG, PNG, HEIC, WebP, GIF, TIFF · hasta 25 MB")), fichero);
  for (const ev of ["dragover", "dragenter"]) zona.addEventListener(ev, (e) => { e.preventDefault(); zona.classList.add("encima"); });
  for (const ev of ["dragleave", "drop"]) zona.addEventListener(ev, () => zona.classList.remove("encima"));
  zona.addEventListener("drop", (e) => { e.preventDefault(); elegir(e.dataTransfer.files[0]); });
  const enviar = async (elegidas) => {
    const q = new URLSearchParams({ herramientas: elegidas.join(",") });
    if (!elegidas.length) throw new Error("Elige al menos una herramienta.");
    if (archivo) q.set("nombre", archivo.name);
    else if (url.value.trim()) q.set("url", url.value.trim());
    else throw new Error("Elige una imagen o pega su URL.");
    const r = await fetch(`/api/casos/${estado.caso.id}/imagen?${q}`, {
      method: "POST", cache: "no-store", body: archivo || undefined,
      headers: archivo ? { "Content-Type": "application/octet-stream" } : {},
    });
    if (!r.ok) {
      let msg = `Error ${r.status}`;
      try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : msg; } catch (_) { /* nada */ }
      throw new Error(msg);
    }
    archivo = null; fichero.value = ""; url.value = ""; nombreArchivo.textContent = "";
    vista.replaceChildren(h("span", { class: "muted" }, "Sin imagen"));
    return r.json();
  };
  return {
    enviar,
    campos: h("div", { class: "campos-imagen" }, zona,
      h("div", { class: "consulta-fila" }, h("label", { for: "q", class: "rotulo" }, "URL:"), url)),
    nota: h("div", { class: "muted", style: "font-size:12px" },
      "La imagen se guarda en este equipo con su SHA-256. Con una URL, Sabueso la descarga desde tu conexión."),
  };
}

function formularioConsulta() {
  if (!SECCIONES[estado.seccion].includes(estado.tipo)) estado.tipo = SECCIONES[estado.seccion][0];
  const porFuentes = ["nombre", "empresa", "dominio"].includes(estado.tipo);
  const herrs = estado.herramientas.filter((x) => x.tipos.includes(estado.tipo));
  const esNombre = estado.tipo === "nombre";
  const esImagen = estado.tipo === "imagen";
  const nom = esNombre ? camposNombre() : null;
  const img = esImagen ? camposImagen() : null;
  const origen = esNombre && estado.rellenar ? estado.rellenar.origen : null;
  const ctxOrigen = esNombre && estado.rellenar ? estado.rellenar.contexto : null;
  estado.rellenar = null;
  const entrada = h("input", { type: "text", id: "q", placeholder: EJEMPLO[estado.tipo], autocomplete: "off", spellcheck: "false" });
  const err = h("div", { class: "error-form", role: "alert" });
  const casillas = herrs.map((x) =>
    h("label", { title: x.descripcion + (x.conectada ? "" : ` · ${x.requiere}`), class: x.disponible ? "" : "no-disp" },
      h("input", { type: "checkbox", value: x.id, checked: x.disponible && x.conectada && !x.desmarcada, disabled: !x.disponible }),
      x.nombre + (x.disponible ? "" : " (sin construir)"),
      x.aviso ? h("span", { class: "aviso-herr" }, `⚠ ${x.aviso}`) : null,
      x.disponible && !x.conectada
        ? h("a", { href: "#/conexiones", class: "sin-conectar" }, "sin conectar")
        : null));
  const lanzar = async (ev) => {
    ev.preventDefault();
    const elegidas = casillas.map((l) => l.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
    if (esImagen) {
      try {
        const b = await img.enviar(elegidas);
        err.textContent = "";
        estado.abiertos.add(b.id);
        await refrescar();
      } catch (e) { err.textContent = e.message; }
      return;
    }
    const cuerpo = { tipo: estado.tipo, valor: entrada.value, herramientas: elegidas };
    if (esNombre) {
      cuerpo.datos = Object.fromEntries(Object.entries(nom.entradas).map(([k, i]) => [k, i.type === "checkbox" ? i.checked : i.value]));
      if (origen) cuerpo.origen_hallazgo_id = origen;
      if (origen && ctxOrigen) cuerpo.contexto = ctxOrigen;
    }
    try {
      const b = await api("POST", `/api/casos/${estado.caso.id}/busquedas`, cuerpo);
      entrada.value = "";
      if (esNombre) {
        for (const i of Object.values(nom.entradas)) if (i.type !== "checkbox" && i.name !== "pais") i.value = "";
        nom.afinar.querySelector(".afinar-resumen").textContent = "";
      }
      err.textContent = "";
      estado.abiertos.add(b.id);
      await refrescar();
    } catch (e) { err.textContent = e.message; }
  };
  const pestañas = [
    ...SECCIONES[estado.seccion].map((t) => h("button", {
      class: "pestana" + (t === estado.tipo ? " activa" : ""), type: "button", "aria-pressed": String(t === estado.tipo),
      onclick: () => { estado.tipo = t; const f = formularioConsulta(); $("#form-consulta").replaceWith(f); f.querySelector("input[type=text]").focus(); },
    }, TIPOS[t])),
  ];
  const buscar = h("button", { class: "flecha", type: "submit" }, "BUSCAR");
  const filaHerr = h("div", { class: "fila-herr" },
    h("span", { class: "rotulo-fila" }, porFuentes ? "FUENTES" : "HERRAMIENTAS",
      esNombre ? ayuda(AYUDA.fuentes) : esImagen ? ayuda(AYUDA.imagen) : AYUDA[estado.tipo] ? ayuda(AYUDA[estado.tipo]) : null),
    h("div", { class: "herramientas" }, casillas));
  return h("form", { id: "form-consulta", onsubmit: lanzar },
    h("div", { class: "pestanas", role: "group", "aria-label": "Tipo de búsqueda" }, pestañas),
    h("div", { class: "consulta" },
      esNombre
        ? [nom.persona,
           origen ? h("div", { class: "origen", style: "margin-top:8px" }, "↳ Pista de una ficha: revisa que el nombre y los apellidos estén cada uno en su casilla.",
             ctxOrigen && (ctxOrigen.relacion || ctxOrigen.motivo) ? h("div", { class: "conf-ctx" }, "Lo que se sabe: ", lineaContexto(ctxOrigen)) : null,
             ctxOrigen && (ctxOrigen.organizacion || ctxOrigen.cargo) ? h("div", {}, "La empresa y el puesto van en «Afinar»: si salen junto al nombre, la ficha sube de confianza.") : null) : null,
           nom.afinar,
           h("div", { class: "pie-consulta" },
             h("div", { class: "opciones" }, h("span", { class: "rotulo-fila" }, "OPCIONES"), nom.opciones),
             buscar),
           filaHerr]
        : esImagen
        ? [img.campos, h("div", { class: "pie-consulta" }, img.nota, buscar), filaHerr]
        : [h("div", { class: "consulta-fila" },
             h("label", { for: "q", class: "rotulo" }, RÓTULO[estado.tipo]), entrada, buscar),
           filaHerr],
      err));
}

async function refrescar() {
  const id = estado.caso.id;
  const [c, hs, rel] = await Promise.all([api("GET", `/api/casos/${id}`), api("GET", `/api/casos/${id}/hallazgos`),
    api("GET", `/api/casos/${id}/relacionados`)]);
  estado.caso = c;
  ponerHallazgos(hs);
  estado.relacionados = rel;
  pintarLateral();
  pintarResultados();
  programarSondeo();
}

// ---------- resultados ----------
function pintarResultados() {
  const cont = $("#resultados");
  if (!cont) return;
  const c = estado.caso;
  if (!c.busquedas.length) {
    cont.replaceChildren(h("div", { class: "vacio" },
      "Elige el tipo de dato, escríbelo y pulsa BUSCAR (las empresas y los dominios están en la pestaña EMPRESAS de arriba). Cada herramienta se ejecuta en su propio contenedor y sus resultados aparecen aquí como fichas."));
    return;
  }
  const herrs = [...new Set([...estado.hallazgos.map((x) => x.herramienta),
    ...c.busquedas.flatMap((b) => b.ejecuciones.map((e) => e.nombre))])].sort();
  const porHerr = (x) => estado.hallazgos.filter((y) => y.herramienta === x).length;
  const cambiarFuente = (x) => {
    if (estado.ocultas.has(x)) estado.ocultas.delete(x); else estado.ocultas.add(x);
    localStorage.setItem("sabueso.ocultas", JSON.stringify([...estado.ocultas]));
    pintarResultados();
  };
  const cuenta = (f) => estado.hallazgos.filter((x) => f === "todos" || x.estado === f).length;
  const filtros = [["todos", "Todas"], ["pendiente", "Pendientes"], ["valido", "Válidas"], ["descartado", "Descartadas"]];
  const barra = h("div", { class: "barra" },
    ...filtros.map(([k, t]) => h("button", { class: "filtro" + (estado.filtro === k ? " activo" : ""), type: "button",
      onclick: () => { estado.filtro = k; pintarResultados(); } }, `${t} (${cuenta(k)})`)),
    h("div", { class: "fuentes", role: "group", "aria-label": "Qué fuentes mostrar" },
      h("span", {}, "Mostrar:"),
      herrs.map((x) => h("button", { class: "chip-fuente" + (estado.ocultas.has(x) ? "" : " activa"), type: "button",
        "aria-pressed": String(!estado.ocultas.has(x)), title: estado.ocultas.has(x) ? "Oculta: pulsa para mostrarla" : "Pulsa para ocultarla",
        onclick: () => cambiarFuente(x) }, `${x} (${porHerr(x)})`)),
      estado.ocultas.size ? h("button", { class: "filtro", type: "button",
        onclick: () => { estado.ocultas.clear(); localStorage.removeItem("sabueso.ocultas"); pintarResultados(); } }, "ver todas") : null),
    estado.filtroBusqueda ? h("button", { class: "filtro activo", type: "button",
      onclick: () => { estado.filtroBusqueda = null; pintarLateral(); pintarResultados(); } }, "✕ quitar filtro de búsqueda") : null);

  const grupos = c.busquedas
    .filter((b) => !estado.filtroBusqueda || b.id === estado.filtroBusqueda)
    .map((b) => grupoBusqueda(b));
  cont.replaceChildren(barra, ...grupos);
}

function grupoBusqueda(b) {
  const fichas = estado.hallazgos
    .filter((x) => x.busqueda_id === b.id)
    .filter((x) => estado.filtro === "todos" || x.estado === estado.filtro)
    .filter((x) => !estado.ocultas.has(x.herramienta))
    .sort((a, z) => z.confianza_final - a.confianza_final || a.orden - z.orden);
  const det = h("details", { class: "grupo", open: estado.abiertos.has(b.id) || !!estado.filtroBusqueda });
  det.addEventListener("toggle", () => { if (det.open) estado.abiertos.add(b.id); else estado.abiertos.delete(b.id); });
  const visibles = b.ejecuciones.filter((e) => !estado.ocultas.has(e.nombre));
  // Las que no han encontrado nada van juntas en una línea gris, sin ocupar sitio.
  const sinNada = visibles.filter((e) => marcaResultado(e)[1] === "nada");
  const estados = visibles.filter((e) => !sinNada.includes(e)).map((e) => {
    const [marca, cls] = marcaResultado(e);
    return h("span", { class: cls, title: e.resultado_texto || "" }, `${e.nombre} ${marca} `,
      h("button", { type: "button", onclick: () => verRegistro(e.id) }, e.estado === "error" ? "ver por qué" : "registro"));
  });
  const errores = visibles.filter((e) => e.error).map((e) => h("li", { style: "color:var(--ko)" }, `${e.nombre} · no se pudo consultar: ${e.error}`));
  const avisos = visibles.flatMap((e) => (e.avisos || []).map((a) => h("li", {}, `${e.nombre}: ${a}`)));
  det.append(...[
    h("summary", {},
      h("span", { class: "gtitulo" }, `${TIPOS[b.tipo]}: ${valorBusqueda(b)}`),
      contextoNombre(b) ? h("span", { class: "gmeta" }, contextoNombre(b)) : null,
      h("span", { class: "gmeta" }, `${b.n_hallazgos} fichas · ${fecha(b.creado)}`),
      b.origen ? h("span", { class: "origen" }, `↳ pista de la ficha nº ${num(estado.caso, b.origen.orden)}`) : null),
    panelOrigen(b),
    estados.length ? h("div", { class: "estado-herr" }, estados) : null,
    sinNada.length ? h("div", { class: "sin-resultados" }, "Sin resultados en: ",
      sinNada.flatMap((e, i) => [i ? " · " : "", h("button", { type: "button", title: `${e.resultado_texto || "No encontrado"} · ver el registro`,
        onclick: () => verRegistro(e.id) }, e.nombre)])) : null,
    panelImagen(b),
    panelRelacionados(b),
    panelEnlaces(b),
    errores.length ? h("ul", { class: "avisos" }, errores) : null,
    panelCobertura(visibles),
    avisos.length ? plegable(`registro-${b.id}`, "registro-busqueda", false,
      h("summary", {}, `Registro de la búsqueda (${avisos.length} avisos): qué se buscó y qué se descartó`),
      h("ul", { class: "avisos" }, avisos)) : null,
    b.tipo === "imagen" ? galeriaCoincidencias(b, fichas)
    : fichas.length
      ? h("div", { class: "fichas" }, fichas.map(ficha))
      : h("div", { class: "muted", style: "font-size:13px;margin-top:8px" },
          b.ejecuciones.some((e) => e.estado === "pendiente" || e.estado === "ejecutando")
            ? "Las herramientas siguen trabajando…" : "Ninguna ficha con estos filtros."),
  ].filter(Boolean));
  return det;
}

// «No encontrado» (todas las fuentes respondieron y no hay nada) no es lo mismo que
// «no se pudo consultar» (caída, límite de consultas, bloqueo…): se marcan distinto.
function marcaResultado(e) {
  if (e.estado === "ejecutando") return ["[buscando…]", "en-curso"];
  if (e.estado === "pendiente") return ["[en cola]", "en-curso"];
  const fallidas = ((e.cobertura || {}).fallidas || []).length;
  switch (e.resultado || (e.estado === "error" ? "no_consultado" : "")) {
    case "encontrado": if (e.herramienta === "imagen_metadatos") return ["[ficha técnica]", "ok"];
      return [`[${e.n_hallazgos} fichas${fallidas ? ` · ${fallidas} fuentes sin consultar` : ""}]`, fallidas ? "parcial" : "ok"];
    case "no_encontrado": return ["[no encontrado]", "nada"];
    case "incompleto": return [`[no encontrado · ${fallidas} fuentes sin consultar]`, "parcial"];
    case "no_consultado": return ["[no se pudo consultar]", "err"];
    default: return ["[sin resultados · cobertura desconocida]", "parcial"];
  }
}

function panelCobertura(ejecuciones) {
  const con = ejecuciones.filter((e) => ((e.cobertura || {}).fallidas || []).length);
  if (!con.length) return null;
  const total = con.reduce((n, e) => n + e.cobertura.fallidas.length, 0);
  return h("details", { class: "cobertura" },
    h("summary", {}, `Fuentes que no se pudieron consultar (${total}): su silencio no significa «no encontrado»`),
    con.map((e) => h("div", { class: "cob-herr" },
      h("b", {}, `${e.nombre}`),
      h("span", { class: "muted" }, ` · ${e.cobertura.consultadas || 0} respondieron, ${e.cobertura.fallidas.length} no`),
      h("ul", {}, e.cobertura.fallidas.slice(0, 60).map((f) => h("li", {}, `${f.fuente}: ${f.motivo}`)),
        e.cobertura.fallidas.length > 60 ? h("li", { class: "muted" }, `… y ${e.cobertura.fallidas.length - 60} más`) : null))));
}

// <details> que recuerda si lo dejaste abierto o cerrado. abiertoPorDefecto: cómo aparece la primera vez.
function plegable(clave, clase, abiertoPorDefecto, ...hijos) {
  const marcado = estado.plegados.has(clave);   // marcado = el usuario lo cambió respecto al estado por defecto
  const d = h("details", { class: clase, open: abiertoPorDefecto !== marcado }, ...hijos);
  d.addEventListener("toggle", () => {
    if (d.open === abiertoPorDefecto) estado.plegados.delete(clave); else estado.plegados.add(clave);
    localStorage.setItem("sabueso.plegados", JSON.stringify([...estado.plegados]));
  });
  return d;
}

// De dónde viene una búsqueda lanzada desde una pista, con lo que ya se sabía del dato.
function panelOrigen(b) {
  const o = b.origen;
  if (!o) return null;
  const c = o.contexto;
  return h("div", { class: "panel-origen" },
    h("span", { class: "etiqueta" }, "De dónde viene"),
    c ? h("div", {}, c.sobre ? h("span", { class: "muted" }, `Relacionado con «${c.sobre}»: `) : null, lineaContexto({ ...c, ficha: c.ficha || o.orden }))
      : h("div", {}, `Pista de la ficha nº ${num(estado.caso, o.orden)}: ${o.titulo || ""}`,
          enlaceSeguro(o.url) ? [" · ", h("a", { href: o.url, target: "_blank", rel: "noopener noreferrer" }, "fuente ↗")] : null));
}

function contextoNombre(b) {
  const x = b.extra || {};
  if (b.tipo === "imagen") return `SHA-256 ${b.valor.slice(0, 16)}…`;
  return b.tipo === "nombre" ? [x.ciudad, x.empresa, x.profesion, x.estricta ? "estricta" : ""].filter(Boolean).join(" · ") : "";
}

function panelImagen(b) {
  if (b.tipo !== "imagen") return null;
  const x = b.extra || {};
  const t = (estado.tecnicas || {})[b.id];
  const d = (t && t.datos) || {};
  const ve = b.imagen_url && ["jpg", "png", "gif", "webp", "avif", "bmp"].includes(x.ext);
  const secs = Object.fromEntries((d.secciones || []).map((sc) => [sc.clave, sc]));
  const bloque = (titulo, contenido, cls) => (contenido ? h("div", { class: `tec-bloque ${cls || ""}` },
    h("div", { class: "tec-tit" }, titulo), contenido) : null);
  const texto = (sc) => (sc ? h("div", { class: "tec-texto" }, sc.texto) : null);
  const mapa = d.lat !== undefined && d.lat !== null
    ? h("div", {},
        h("iframe", { class: "tec-mapa", title: "Mapa de la ubicación GPS", loading: "lazy", referrerpolicy: "no-referrer",
          src: `https://www.openstreetmap.org/export/embed.html?bbox=${d.lon - 0.004},${d.lat - 0.0025},${d.lon + 0.004},${d.lat + 0.0025}&layer=mapnik&marker=${d.lat},${d.lon}` }),
        h("div", { class: "tec-texto" }, secs.gps ? secs.gps.texto : `${d.lat}, ${d.lon}`),
        h("a", { href: `https://www.openstreetmap.org/?mlat=${d.lat}&mlon=${d.lon}#map=18/${d.lat}/${d.lon}`, target: "_blank", rel: "noopener noreferrer" }, "Abrir el mapa grande ↗"))
    : null;
  const pistas = ((t && t.pistas) || []).map((p) => h("span", { class: "rel-valor" },
    h("b", {}, p.valor), h("span", { class: "muted" }, ` · ${p.motivo || TIPOS[p.tipo]}`),
    h("button", { class: "seguir", type: "button", disabled: p.ya_buscado, onclick: () => seguirPista(t, p) },
      p.ya_buscado ? "YA BUSCADO" : p.tipo === "nombre" ? "BUSCAR POR NOMBRE" : "SEGUIR")));
  const enCurso = b.ejecuciones.some((e) => e.herramienta === "imagen_metadatos" && (e.estado === "pendiente" || e.estado === "ejecutando"));
  const senales = d.senales || [];
  const derecha = t
    ? [
        d.sin_metadatos ? bloque("Sin metadatos", texto(secs.sin_metadatos), "aviso") : null,
        senales.length ? bloque("⚠ Señales de edición", h("ul", {}, senales.map((s2) => h("li", {}, s2))), "alerta") : null,
        bloque("Cámara", texto(secs.camara)),
        bloque("Fecha", texto(secs.fecha)),
        bloque("Ubicación GPS", mapa),
        bloque("Autor", texto(secs.autor)),
        bloque("Texto guardado en la imagen", texto(secs.texto)),
        !senales.length && secs.edicion ? bloque("Programa", texto(secs.edicion)) : null,
        bloque("Nombre del archivo", texto(secs.archivo)),
        pistas.length ? bloque("Personas y datos para seguir", h("div", { class: "rel-valores" }, pistas), "ancho") : null,
      ]
    : [h("div", { class: "muted" }, enCurso ? "Leyendo los metadatos…" : "Sin ficha técnica: no se lanzaron los metadatos o fallaron (mira «ver por qué»).")];
  const vinculos = (b.vinculos || []).map((v) => h("li", {}, `Con «${v.nombre}»: ${v.motivos.join("; ")}.`));
  return h("div", { class: "tecnica" },
    h("div", { class: "tec-foto" },
      ve ? h("a", { href: b.imagen_url, target: "_blank", rel: "noopener" }, h("img", { src: b.imagen_url, alt: x.nombre || "imagen" }))
         : h("div", { class: "muted" }, `Sin vista previa (${(x.ext || "").toUpperCase()})`),
      h("dl", {},
        h("dt", {}, "Archivo"), h("dd", {}, `${x.nombre || "?"} · ${(x.ext || "").toUpperCase()}` + (d.ancho ? ` · ${d.ancho}×${d.alto} px` : "") + ` · ${((x.bytes || 0) / 1024).toFixed(0)} KB`),
        h("dt", {}, "SHA-256"), h("dd", { class: "hash" }, b.valor),
        d.phash ? [h("dt", {}, "Hash perceptual"), h("dd", { class: "hash", title: "Reconoce la misma foto aunque esté recortada o recomprimida" }, `${d.phash} · ${d.dhash}`)] : null,
        h("dt", {}, "Recibida"), h("dd", {}, `${fecha(x.recibida)} · ${x.origen === "url" ? "descargada de la URL" : "archivo subido"}`),
        x.url ? [h("dt", {}, "URL"), h("dd", {}, enlaceSeguro(x.url) ? h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, x.url) : x.url)] : null),
      b.imagen_url ? h("a", { href: `${b.imagen_url}?descargar=1` }, "Descargar el original") : null),
    h("div", { class: "tec-datos" },
      vinculos.length ? bloque("Relación con otras imágenes del caso", h("ul", {}, vinculos), "vinculo") : null,
      derecha));
}

// Coincidencias de la búsqueda inversa: la foto encontrada junto a la tuya, ordenadas por parecido.
function galeriaCoincidencias(b, fichas) {
  const inversa = b.ejecuciones.filter((e) => e.herramienta === "imagen_inversa");
  const enCurso = inversa.some((e) => e.estado === "pendiente" || e.estado === "ejecutando");
  const fuertes = fichas.filter((x) => ["misma", "editada", "sin_miniatura"].includes((x.datos || {}).categoria));
  const debiles = fichas.filter((x) => !fuertes.includes(x));
  const lanzar = async () => {
    const ok = await confirmar("Búsqueda inversa",
      "La imagen se enviará a Yandex, Bing y TinEye para buscar dónde está publicada. ¿Seguro?", { boton: "BUSCAR", peligro: false });
    if (!ok) return;
    try { await api("POST", `/api/busquedas/${b.id}/inversa`); await refrescar(); } catch (e) { alert(e.message); }
  };
  const cabecera = h("div", { class: "etiqueta", style: "margin-top:14px" }, "Dónde aparece esta imagen");
  if (!inversa.length) {
    return h("div", { class: "sin-inversa" }, cabecera,
      h("p", { class: "muted" }, "No has lanzado la búsqueda inversa automática. Puedes hacerla a mano con las búsquedas preparadas, o lanzarla ahora."),
      h("button", { class: "filtro activo", type: "button", onclick: lanzar }, "LANZAR BÚSQUEDA INVERSA (envía la imagen fuera)"));
  }
  if (!fichas.length) {
    return h("div", {}, cabecera, h("div", { class: "muted", style: "font-size:13px" },
      enCurso ? "Buscando la imagen en Yandex, Bing y TinEye…" : "Ninguna coincidencia con estos filtros. Mira arriba qué respondió cada buscador."),
      !enCurso ? h("button", { class: "filtro", type: "button", onclick: lanzar }, "Repetir la búsqueda inversa") : null);
  }
  return h("div", {}, cabecera,
    fuertes.length ? h("div", { class: "fichas" }, fuertes.map(ficha))
      : h("div", { class: "muted", style: "font-size:13px" }, "Ninguna copia de esta foto: solo imágenes parecidas."),
    debiles.length ? plegable(`parecidas-${b.id}`, "parecidas", false,
      h("summary", {}, `Imágenes solo parecidas (${debiles.length}): probablemente no son la misma foto`),
      h("div", { class: "fichas" }, debiles.map(ficha))) : null);
}

// Tu imagen y la encontrada, una al lado de la otra.
function comparacion(x) {
  const d = x.datos || {};
  const b = estado.caso.busquedas.find((y) => y.id === x.busqueda_id) || {};
  const ETIQ = { misma: "MISMA FOTO", editada: "RECORTADA O EDITADA", parecida: "SOLO PARECIDA", sin_miniatura: "SIN COMPARAR" };
  const encontrada = d.miniatura
    ? h("a", { href: `/api/hallazgos/${x.id}/miniatura`, target: "_blank", rel: "noopener" }, h("img", { src: `/api/hallazgos/${x.id}/miniatura`, alt: "Imagen encontrada", loading: "lazy" }))
    : h("div", { class: "muted" }, "Sin miniatura");
  return h("div", { class: "comparacion" },
    h("figure", {}, b.imagen_url ? h("img", { src: b.imagen_url, alt: "Tu imagen", loading: "lazy" }) : h("div", { class: "muted" }, "—"), h("figcaption", {}, "Tu imagen")),
    h("div", { class: `parecido ${d.categoria || ""}` }, h("b", {}, ETIQ[d.categoria] || ""),
      d.similitud !== null && d.similitud !== undefined ? h("span", {}, `${d.similitud} %`) : null),
    h("figure", {}, encontrada, h("figcaption", {}, d.medidas ? `Encontrada · ${d.medidas} px` : "Encontrada")));
}

function panelEnlaces(b) {
  const lista = (b.enlaces || []).filter((e) => enlaceSeguro(e.url));
  if (!lista.length) return null;
  return h("details", { class: "preparadas" },
    h("summary", {}, `Búsquedas preparadas (${lista.length}): ábrelas a mano`),
    h("div", { class: "muted", style: "font-size:12px;margin:4px 0 6px" },
      "Sitios que no dejan buscar a los robots o que muestran más con tu sesión iniciada. Se abren en una pestaña nueva."),
    h("ul", {}, lista.map((e) => h("li", {},
      h("a", { href: e.url, target: "_blank", rel: "noopener noreferrer" }, `${e.nombre} ↗`),
      h("span", { class: "muted" }, ` · ${e.nota}`)))));
}

// Contexto de una pista: qué es respecto a lo buscado, su cargo, dónde y de dónde sale.
const CAMPOS_CTX = ["relacion", "cargo", "organizacion", "fuente", "fecha", "hasta", "segun", "sobre", "ficha", "herramienta", "motivo"];
const contextoDe = (p) => Object.fromEntries(CAMPOS_CTX.filter((k) => p && p[k] !== undefined && p[k] !== null && p[k] !== "").map((k) => [k, p[k]]));
function lineaContexto(c, { ficha = true } = {}) {
  if (!c) return null;
  const rel = c.relacion || c.motivo || "";
  const org = c.organizacion && !rel.toLowerCase().includes(String(c.organizacion).toLowerCase()) ? c.organizacion : null;
  const cargo = c.cargo && !rel.toLowerCase().includes(String(c.cargo).toLowerCase()) ? c.cargo : null;
  const partes = [rel, cargo, org ? `en ${org}` : null].filter(Boolean).join(" · ");
  const cuando = c.fecha ? (c.hasta ? ` (${c.fecha} → ${c.hasta})` : ` (${c.fecha})`) : "";
  const url = enlaceSeguro(c.fuente);
  let sitio = "";
  try { sitio = url ? new URL(url).hostname.replace(/^www\./, "") : ""; } catch (e) { sitio = ""; }
  return h("span", { class: "ctx" },
    h("span", { class: "ctx-rel" }, partes + cuando),
    c.segun && !partes.includes(c.segun) ? h("span", { class: "muted" }, ` · según ${c.segun}`) : null,
    url ? [" · ", h("a", { href: url, target: "_blank", rel: "noopener noreferrer", title: url }, `${sitio || "fuente"} ↗`)] : null,
    ficha && c.ficha ? h("span", { class: "muted" }, ` · ficha nº ${num(estado.caso, c.ficha)}`) : null);
}

function panelRelacionados(b) {
  const r = (estado.relacionados || {})[b.id];
  if (!r) return null;
  const filas = [["nombre", "Nombres"], ["empresa", "Empresas"], ["dominio", "Dominios"], ["alias", "Alias"],
    ["correo", "Correos"], ["telefono", "Teléfonos"]]
    .filter(([t]) => r[t] && r[t].length)
    .map(([t, rot]) => h("div", { class: "rel-fila" },
      h("div", { class: "rel-tipo" }, rot),
      h("div", { class: "rel-lista" }, r[t].map((e) => {
        const ctxs = e.contextos || [];
        const [primero, ...resto] = ctxs;
        return h("div", { class: "rel-item" },
          h("div", { class: "rel-cab" },
            h("b", { class: "rel-v" }, e.valor),
            h("span", { class: "muted" }, ` · ${e.herramientas.join(", ")}`),
            h("button", { class: "seguir", type: "button", disabled: e.ya_buscado,
              title: e.ya_buscado ? "Ya se ha buscado en este caso" : "Busca este dato llevándote lo que ya se sabe de él",
              onclick: () => seguirPista({ id: e.origen_id }, { tipo: t, valor: e.valor, ...contextoDe(primero) }) },
              e.ya_buscado ? "YA BUSCADO" : "SEGUIR")),
          primero ? h("div", { class: "rel-ctx" }, lineaContexto(primero)) : null,
          resto.length ? h("details", { class: "rel-mas" }, h("summary", {}, `${resto.length} relación${resto.length > 1 ? "es" : ""} más`),
            resto.map((c) => h("div", { class: "rel-ctx" }, lineaContexto(c)))) : null);
      }))));
  if (!filas.length) return null;
  return plegable(`relacionados-${b.id}`, "relacionados", true,
    h("summary", { class: "etiqueta" }, `Identidades relacionadas (${filas.length} tipos)`),
    h("div", { class: "muted", style: "font-size:12px;margin-bottom:6px" },
      "Todo lo que las herramientas han relacionado con este dato (sin contar fichas descartadas): qué es cada uno respecto a lo buscado y de dónde sale. «Seguir» lanza la búsqueda con ese contexto."),
    filas);
}

function ficha(x) {
  const c = estado.caso;
  const url = enlaceSeguro(x.url);
  const otras = (x.fuentes || []).filter((f) => f && f !== x.url);
  const pistas = (x.pistas || []).map((p) =>
    h("div", { class: "pista" },
      h("span", {}, h("span", { class: "muted" }, `${TIPOS[p.tipo]}: `), h("span", { class: "pv" }, p.valor),
        p.relacion || p.motivo ? h("span", { class: "pista-ctx" }, " — ", lineaContexto({ ...p, fuente: p.fuente !== x.url ? p.fuente : null }, { ficha: false })) : null),
      h("button", { class: "seguir", type: "button", disabled: p.ya_buscado, title: p.ya_buscado ? "Ya se ha buscado en este caso" : "",
        onclick: () => seguirPista(x, p) }, p.ya_buscado ? "YA BUSCADA" : "SEGUIR ESTA PISTA")));
  const sello = (est, txt, cls) => h("button", {
    class: `sello ${cls}` + (x.estado === est ? " puesto" : ""), type: "button", "aria-pressed": String(x.estado === est),
    onclick: () => marcar(x, x.estado === est ? "pendiente" : est),
  }, h("span", {}, txt));
  return h("article", { class: `ficha ${x.estado}`, id: `ficha-${x.id}` },
    h("div", { class: "lengueta" }, `${x.herramienta} / ${TIPOS[x.busqueda_tipo] || x.busqueda_tipo}`),
    h("div", { class: "hoja" },
      x.estado !== "pendiente" ? h("div", { class: `sello-grande ${x.estado}`, "aria-hidden": "true" }, x.estado === "valido" ? "VÁLIDO" : "DESCARTADO") : null,
      h("div", { class: "linea-meta" }, h("span", {}, `Ficha nº ${num(c, x.orden)}`),
        h("span", {}, "Confianza: ", h("b", {}, `${x.confianza_texto} (${x.confianza_final} %)`))),
      x.tipo === "coincidencia" ? comparacion(x) : null,
      h("div", { class: "titulo" }, x.titulo),
      x.detalle ? h("div", { class: "detalle" }, x.detalle) : null,
      url ? h("div", { class: "fuente" }, "Fuente: ", h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, url)) : null,
      x.publicado_por ? h("div", { class: "publica" }, `Publicado por: ${x.publicado_por}`) : null,
      x.corroborado_por && x.corroborado_por.length ? h("div", { class: "corrob" }, `Corroborado por ${x.corroborado_por.join(", ")}`) : null,
      otras.length ? h("details", { class: "mas" }, h("summary", {}, `${otras.length} URL de origen más`),
        h("ul", {}, otras.map((f) => h("li", {}, enlaceSeguro(f) ? h("a", { href: f, target: "_blank", rel: "noopener noreferrer" }, f) : f)))) : null,
      consultaContrasena(x),
      bloqueEvidencia(x),
      pistas.length ? h("div", { class: "pistas" }, h("div", { class: "etiqueta" }, "Pistas"), pistas) : null,
      h("div", { class: "botones" }, sello("valido", "VÁLIDO", "valido"), sello("descartado", "DESCARTAR", "descartar"))));
}

// Evidencia de la ficha: cuándo se obtuvo, su huella SHA-256 y la captura de la página.
const corto = (hash) => (hash ? `${hash.slice(0, 16)}…` : "");
function bloqueEvidencia(x) {
  const v = x.evidencia || {};
  const base = `/api/hallazgos/${x.id}/evidencia`;
  const filas = [
    h("div", {}, h("span", { class: "muted" }, "Obtenida: "), fecha(x.creado)),
    x.huella ? h("div", { title: `SHA-256 del contenido de la ficha tal como se obtuvo:\n${x.huella}` },
      h("span", { class: "muted" }, "Huella de la ficha: "), h("code", {}, corto(x.huella)),
      x.integra === false ? h("b", { class: "ko" }, " · ¡NO COINCIDE: la ficha ha cambiado!") : h("span", { class: "ok" }, " · íntegra"))
      : h("div", { class: "muted" }, "Ficha anterior a las huellas: sin SHA-256."),
  ];
  if (v.archivo) {
    const esImagen = v.tipo !== "documento";
    filas.push(h("div", { title: `SHA-256 del archivo:\n${v.sha256}` },
      h("span", { class: "muted" }, esImagen ? "Captura: " : "Documento original: "),
      h("a", { href: esImagen ? `${base}/archivo` : `${base}/archivo?descargar=1`, target: "_blank", rel: "noopener" },
        esImagen ? "ver" : "descargar"),
      esImagen ? [" · ", h("a", { href: `${base}/archivo?descargar=1` }, "descargar")] : null,
      v.html ? [" · ", h("a", { href: `${base}/html` }, "HTML")] : null,
      ` · ${fecha(v.fecha)} · `, h("code", {}, corto(v.sha256))));
    if (v.url_final && v.url_final !== x.url) filas.push(h("div", { class: "muted" }, `Redirigió a: ${v.url_final}`));
  }
  if (v.estado === "pendiente" || v.estado === "capturando") filas.push(h("div", { class: "en-curso" }, "Capturando la página…"));
  else if (v.estado === "error") filas.push(h("div", { class: "ko" }, `Captura fallida: ${v.error || "error"}`));
  else if (v.estado === "sin_url") filas.push(h("div", { class: "muted" }, "Sin página que capturar: la huella cubre los datos de la herramienta."));
  const puede = v.estado && v.estado !== "sin_url" && v.estado !== "pendiente" && v.estado !== "capturando";
  return plegable(`evidencia-${x.id}`, "evidencia", false,
    h("summary", {}, "Evidencia", v.archivo ? " · con captura" : v.estado === "error" ? " · captura fallida" : ""),
    filas,
    puede ? h("button", { class: "boton-texto", type: "button", onclick: () => recapturar(x) },
      v.archivo ? "Capturar de nuevo" : "Capturar ahora") : null);
}

async function capturarCaso() {
  try {
    const r = await api("POST", `/api/casos/${estado.caso.id}/capturas`);
    if (!r.en_cola) { alert("Todas las fichas con página ya tienen captura."); return; }
    await abrirCaso(estado.caso.id);
  } catch (e) { alert(e.message); }
}

async function recapturar(x) {
  try {
    await api("POST", `/api/hallazgos/${x.id}/captura`);
    x.evidencia = { ...(x.evidencia || {}), estado: "pendiente" };
    estado.caso.resumen.capturando = (estado.caso.resumen.capturando || 0) + 1;
    pintarResultados();
    programarSondeo();
  } catch (e) { alert(e.message); }
}

function consultaContrasena(x) {
  const lista = ((x.datos || {}).consultar || []).filter((c) => enlaceSeguro(c.url));
  if (!lista.length) return null;
  return h("div", { class: "consultar" },
    h("div", { class: "etiqueta" }, "Contraseña filtrada · dónde consultarla"),
    h("ul", {}, lista.map((c) => h("li", {},
      h("a", { href: c.url, target: "_blank", rel: "noopener noreferrer" }, `${c.nombre} ↗`),
      h("span", { class: "muted" }, ` · ${c.nota}`)))),
    h("div", { class: "muted", style: "font-size:11px" },
      "Sabueso no descarga ni guarda contraseñas. Al abrir el enlace, el correo se envía a ese servicio y lo consultas bajo tu responsabilidad."));
}

async function marcar(x, nuevo) {
  try {
    await api("PATCH", `/api/hallazgos/${x.id}`, { estado: nuevo });
    x.estado = nuevo;
    api("GET", `/api/casos/${estado.caso.id}/relacionados`).then((rel) => { estado.relacionados = rel; pintarResultados(); }).catch(() => {});
    const r = estado.caso.resumen;
    r.validos = estado.hallazgos.filter((y) => y.estado === "valido").length;
    r.descartados = estado.hallazgos.filter((y) => y.estado === "descartado").length;
    r.pendientes = estado.hallazgos.filter((y) => y.estado === "pendiente").length;
    pintarLateral();
    pintarResultados();
  } catch (e) { alert(e.message); }
}

function separarNombre(valor) {
  // «José Luis Pérez García» → nombre «José Luis», apellidos «Pérez» y «García». Se puede corregir en el formulario.
  const p = valor.trim().split(/\s+/);
  if (p.length <= 2) return { nombre: p[0] || "", apellido1: p[1] || "", apellido2: "" };
  // Agrupa partículas con su apellido: «de la Fuente», «del Río», «San Martín»
  const part = new Set(["de", "del", "la", "las", "los", "y", "san", "santa"]);
  const g = [];
  let usadas = 0;
  for (const w of [...p].reverse()) {
    if (g.length && g.length <= 2 && part.has(w.toLowerCase()) && p.length - usadas > 1) g[g.length - 1].unshift(w);
    else g.push([w]);
    usadas++;
  }
  const gs = g.reverse().map((x) => x.join(" "));
  if (gs.length === 2) return { nombre: gs[0], apellido1: gs[1], apellido2: "" };
  return { nombre: gs.slice(0, -2).join(" "), apellido1: gs[gs.length - 2], apellido2: gs[gs.length - 1] };
}

async function seguirPista(x, p) {
  if (p.tipo === "nombre") {
    // El nombre se revisa antes de buscar: hay que confirmar qué es nombre y qué apellidos.
    const c = contextoDe(p);
    const ok = await confirmar("Seguir esta pista",
      `Se preparará la búsqueda por nombre de «${p.valor}» en Personas. Revisa que el nombre y los apellidos estén cada uno en su casilla y pulsa BUSCAR. ` +
      ((c.organizacion || c.cargo) ? "La empresa y el puesto ya van en «Afinar» para separarla de otras personas que se llamen igual. " : "") +
      "La nueva búsqueda quedará enlazada a la ficha de origen. Recuerda que puede ser otra persona con el mismo nombre.",
      { boton: "PREPARAR", peligro: false, extra: c.relacion || c.motivo ? h("div", { class: "conf-ctx" }, lineaContexto(c)) : null });
    if (!ok) return;
    estado.tipo = "nombre";
    estado.seccion = "personas";
    localStorage.setItem("sabueso.seccion", "personas");
    marcarNav("#nav-personas");
    // La empresa y el cargo de la pista rellenan «Afinar»: así se separa a esta persona de otras que se llamen igual.
    const org = p.organizacion && !/^[\w.-]+\.[a-z]{2,}$/i.test(p.organizacion) ? p.organizacion : "";
    estado.rellenar = { ...separarNombre(p.valor), empresa: org.slice(0, 80), profesion: (p.cargo || "").slice(0, 80), origen: x.id, contexto: contextoDe(p) };
    const f = formularioConsulta();
    $("#form-consulta").replaceWith(f);
    window.scrollTo({ top: 0, behavior: "smooth" });
    f.querySelector("#n-nombre").focus();
    f.classList.add("resaltado");
    setTimeout(() => f.classList.remove("resaltado"), 1600);
    return;
  }
  const herrs = estado.herramientas.filter((t) => t.tipos.includes(p.tipo) && t.disponible).map((t) => t.nombre);
  const ctx = contextoDe(p);
  const ok = await confirmar("Seguir esta pista",
    `Se buscará ${TIPOS[p.tipo].toLowerCase()} «${p.valor}» con ${herrs.join(", ") || "ninguna herramienta disponible"}. ` +
    "La nueva búsqueda quedará enlazada a la ficha de origen y llevará lo que ya se sabe del dato. Recuerda que un mismo dato puede pertenecer a otra persona.",
    { boton: "BUSCAR", peligro: false, extra: ctx.relacion || ctx.motivo ? h("div", { class: "conf-ctx" }, lineaContexto(ctx)) : null });
  if (!ok) return;
  try {
    const b = await api("POST", `/api/casos/${estado.caso.id}/busquedas`, { tipo: p.tipo, valor: p.valor, origen_hallazgo_id: x.id, contexto: ctx });
    estado.abiertos.add(b.id);
    await refrescar();
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (e) { alert(e.message); }
}

async function borrarBusqueda(b) {
  const ok = await confirmar("Borrar búsqueda",
    `Se borrará la búsqueda «${b.valor}» con sus ${b.n_hallazgos} fichas y su registro técnico. No se puede deshacer.`, { boton: "BORRAR" });
  if (!ok) return;
  try {
    await api("DELETE", `/api/busquedas/${b.id}`);
    if (estado.filtroBusqueda === b.id) estado.filtroBusqueda = null;
    await refrescar();
  } catch (e) { alert(e.message); }
}

async function borrarCaso() {
  const c = estado.caso;
  const ok = await confirmar("Borrar caso por completo",
    `Se eliminará el caso «${c.nombre}» con todas sus búsquedas, fichas y registros. La base de datos se reescribe para que no queden restos. No se puede deshacer.`,
    { boton: "BORRAR CASO" });
  if (!ok) return;
  try {
    await api("DELETE", `/api/casos/${c.id}`);
    if (estado.ultimoCaso === c.id) estado.ultimoCaso = null;
    irA("#/");
  } catch (e) { alert(e.message); }
}

async function exportarPDF() {
  // Por defecto el informe recoge lo validado; si aún no hay nada validado, incluye lo pendiente.
  const pend = h("input", { type: "checkbox", checked: !estado.caso.resumen.validos });
  const desc = h("input", { type: "checkbox" });
  const extra = h("div", { class: "opciones-pdf" },
    h("label", {}, pend, " Incluir las fichas pendientes de revisar"),
    h("label", {}, desc, " Incluir las fichas descartadas"));
  const ok = await confirmar("Exportar informe PDF",
    "El informe incluye las fichas válidas (qué se encontró, de dónde, cómo y quién lo publicó), el registro de búsquedas y un anexo técnico con los comandos ejecutados.",
    { boton: "DESCARGAR", extra, peligro: false });
  if (!ok) return;
  const q = new URLSearchParams({ pendientes: pend.checked, descartados: desc.checked });
  location.href = `/api/casos/${estado.caso.id}/informe.pdf?${q}`;
}

async function verRegistro(id) {
  const r = await api("GET", `/api/ejecuciones/${id}/registro`);
  $("#registro-texto").textContent = [r.comando && `$ ${r.comando}`, r.error && `ERROR: ${r.error}`, r.registro || "(sin registro todavía)"]
    .filter(Boolean).join("\n\n");
  const d = $("#dlg-registro");
  // Un solo manejador para siempre: con «once», un clic fuera del botón lo gastaba y CERRAR dejaba de funcionar.
  if (!d.dataset.listo) {
    d.addEventListener("click", (e) => { if (e.target.closest("button[data-r]")) d.close(); });
    d.dataset.listo = "1";
  }
  d.showModal();
}

// ---------- conexiones ----------
async function pintarConexiones() {
  marcarNav("#nav-conexiones");
  const a = await api("GET", "/api/ajustes");
  $("#lateral").replaceChildren(
    h("div", { class: "etiqueta" }, "Conexiones"),
    h("p", {}, "Aquí conectas las herramientas que necesitan una clave o una cuenta. Todo es opcional: lo que no configures, simplemente no se usa."),
    h("p", { class: "muted", style: "font-size:13px" }, "Las claves se guardan solo en este equipo (data/ajustes.json) y nunca se muestran completas. Borrar el historial de casos no las borra."),
    h("div", { class: "acciones-caso" },
      h("div", { class: "legal" }, "Maigret, Sherlock, WhatsMyName, Holehe, Filtraciones, Búsqueda web, PhoneInfoga e Ignorant funcionan sin configurar nada.")),
  );
  const err = h("div", { class: "error-form", role: "alert" });
  const ok = h("div", { class: "ok-form", role: "status" });

  // GHunt
  const g = a.ghunt || {};
  const textoG = h("textarea", { id: "ghunt-texto", rows: "3", placeholder: "Pega aquí el texto de GHunt Companion…", spellcheck: "false" });
  const errG = h("div", { class: "error-form", role: "alert" });
  const btnG = h("button", { class: "flecha", type: "button" }, "CONECTAR");
  btnG.addEventListener("click", async () => {
    errG.textContent = "";
    btnG.disabled = true; btnG.textContent = "CONECTANDO…";
    try { await api("POST", "/api/ajustes/ghunt", { texto: textoG.value }); await pintarConexiones(); estado.herramientas = await api("GET", "/api/herramientas"); }
    catch (e) { errG.textContent = e.message; btnG.disabled = false; btnG.textContent = "CONECTAR"; }
  });
  const tarjetaGHunt = conexionTarjeta({
    nombre: "GHunt · cuenta de Google",
    resumen: "Saca información pública de la cuenta de Google de un correo: nombre, foto, reseñas de Maps, calendario público… Necesita una sesión de Google. Usa mejor una cuenta secundaria, no la personal.",
    estadoTxt: g.conectado ? "CONECTADA" : "SIN CONECTAR", conectada: !!g.conectado,
    cuerpo: g.conectado
      ? [h("p", {}, `Sesión guardada${g.desde ? " el " + fecha(g.desde) : ""}.`),
         h("button", { class: "boton-texto", type: "button", onclick: async () => {
           if (!(await confirmar("Desconectar GHunt", "Se borrará la sesión de Google guardada. Podrás volver a conectarla cuando quieras.", { boton: "DESCONECTAR" }))) return;
           await api("DELETE", "/api/ajustes/ghunt"); pintarConexiones(); } }, "Desconectar y borrar la sesión")]
      : [pasosLista([
          "Instala la extensión «GHunt Companion» en Firefox o Chrome (enlace abajo).",
          "En ese mismo navegador, inicia sesión en Google con la cuenta que quieras usar.",
          "Pulsa el icono de la extensión y elige el método 2: copiar en base64 (no el 1, que no funciona aquí).",
          "Pega el texto en el recuadro y pulsa CONECTAR. Tarda unos segundos.",
        ], "https://github.com/mxrch/ghunt_companion"),
        h("label", { for: "ghunt-texto", class: "etiqueta" }, "Texto de GHunt Companion"),
        textoG, h("div", { class: "fila-boton" }, btnG), errG],
  });

  // Claves
  const entradas = {};
  const tarjetas = a.conexiones.map((c) => {
    const gratis = c.campos.filter((f) => f.gratis);
    const pago = c.campos.filter((f) => !f.gratis);
    const campo = (f) => {
      const inp = h("input", { type: f.secreto ? "password" : "text", id: `k-${f.clave}`, autocomplete: "off", spellcheck: "false",
        placeholder: f.configurada ? (f.secreto ? `guardada (${f.valor})` : "") : "sin configurar", value: f.secreto ? "" : f.valor });
      entradas[f.clave] = { inp, f };
      return h("div", { class: "campo" },
        h("div", { class: "campo-cab" },
          h("label", { for: `k-${f.clave}` }, f.nombre),
          h("span", { class: f.configurada ? "chapa ok" : "chapa" }, f.configurada ? "GUARDADA" : "VACÍA")),
        inp,
        f.configurada && f.secreto ? h("button", { class: "boton-texto", type: "button", onclick: () => guardarAjustes({ [f.clave]: "" }) }, "Quitar esta clave") : null,
        h("details", { class: "como" }, h("summary", {}, "Cómo conseguirla"), pasosLista(f.pasos, f.enlace)));
    };
    return conexionTarjeta({
      nombre: c.nombre, resumen: c.resumen,
      estadoTxt: c.activas ? `${c.activas} ${c.activas === 1 ? "CLAVE" : "CLAVES"}` : "SIN CLAVES", conectada: c.activas > 0,
      cuerpo: [
        ...gratis.map(campo),
        pago.length ? h("details", { class: "como" }, h("summary", {}, `Servicios de pago (${pago.length})`), ...pago.map(campo)) : null,
      ],
    });
  });

  // Preferencias
  const prefs = a.preferencias.map((p) => {
    let inp;
    if (p.tipo === "si_no") {
      inp = h("input", { type: "checkbox", id: `k-${p.clave}`, checked: p.valor === "1" });
    } else {
      inp = h("input", { type: p.tipo === "numero" ? "number" : "text", id: `k-${p.clave}`, value: p.valor,
        min: p.min, max: p.max, maxlength: p.tipo === "texto" ? "2" : null, style: "max-width:140px" });
    }
    entradas[p.clave] = { inp, f: p, pref: true };
    return h("div", { class: "campo" }, h("label", { for: `k-${p.clave}` }, p.nombre), inp, h("div", { class: "muted", style: "font-size:12px" }, p.ayuda));
  });

  async function guardarAjustes(valores) {
    err.textContent = ""; ok.textContent = "";
    try {
      await api("PUT", "/api/ajustes", { valores });
      await pintarConexiones();
      estado.herramientas = await api("GET", "/api/herramientas");
      const m = $(".ok-form"); if (m) m.textContent = "Guardado.";
    } catch (e) { err.textContent = e.message; }
  }
  const guardar = () => {
    const valores = {};
    for (const [k, { inp, f, pref }] of Object.entries(entradas)) {
      if (pref) valores[k] = f.tipo === "si_no" ? (inp.checked ? "1" : "0") : inp.value;
      else if (f.secreto) { if (inp.value.trim()) valores[k] = inp.value; }  // vacío = no tocar
      else valores[k] = inp.value;
    }
    guardarAjustes(valores);
  };

  $("#principal").replaceChildren(
    h("h1", {}, "Conexiones de herramientas"),
    h("p", { class: "muted", style: "margin:0" }, "Rellena solo las que quieras usar. Pulsa GUARDAR al final para aplicar los cambios; se usan en la siguiente búsqueda."),
    h("div", { class: "conexiones" }, tarjetaGHunt, ...tarjetas,
      conexionTarjeta({ nombre: "Preferencias de búsqueda", resumen: "Ajustes generales de algunas herramientas.", estadoTxt: "", conectada: true, cuerpo: prefs })),
    h("div", { class: "pie-ajustes" }, h("button", { class: "boton-doble", type: "button", onclick: guardar, style: "max-width:320px" }, "GUARDAR CAMBIOS"), ok, err),
    h("section", { class: "zona-peligro" },
      h("h2", {}, "Borrar toda la información"),
      h("p", {}, "Deja Sabueso como recién instalado: borra todos los casos, búsquedas y fichas, todas las claves, la sesión de GHunt y tus preferencias. La base de datos se reescribe para que no queden restos. Los informes PDF que hayas descargado no se tocan."),
      h("button", { class: "boton-peligro", type: "button", onclick: restablecerTodo }, "BORRAR TODA LA INFORMACIÓN")),
  );
}

async function restablecerTodo() {
  const campo = h("input", { type: "text", placeholder: "Escribe BORRAR", "aria-label": "Escribe BORRAR para confirmar" });
  const ok = await confirmar("Borrar toda la información",
    "Se borrarán todos los casos, las claves de las herramientas, la sesión de GHunt y las preferencias. No se puede deshacer.",
    { boton: "BORRAR TODO", extra: campo });
  if (!ok) return;
  try {
    await api("POST", "/api/restablecer", { confirmar: campo.value.trim().toUpperCase() });
    estado.ultimoCaso = null;
    estado.herramientas = await api("GET", "/api/herramientas");
    await pintarConexiones();
    const m = $(".ok-form"); if (m) m.textContent = "Toda la información se ha borrado. Sabueso está como recién instalado.";
  } catch (e) { alert(e.message); }
}

function pasosLista(pasos, enlace) {
  return h("div", {},
    h("ol", { class: "pasos" }, pasos.map((p) => h("li", {}, p))),
    enlace ? h("a", { href: enlace, target: "_blank", rel: "noopener noreferrer" }, `Abrir ${new URL(enlace).host} ↗`) : null);
}

function conexionTarjeta({ nombre, resumen, estadoTxt, conectada, cuerpo }) {
  return h("article", { class: "ficha conexion" },
    h("div", { class: "lengueta" }, nombre),
    h("div", { class: "hoja" },
      estadoTxt ? h("div", { class: `sello-estado ${conectada ? "ok" : ""}` }, estadoTxt) : null,
      h("div", { class: "detalle", style: "padding-right:150px" }, resumen),
      ...cuerpo.filter(Boolean)));
}

// ---------- arranque ----------
(async function inicio() {
  pintarTema();
  if (!localStorage.getItem("sabueso.aviso")) {
    const d = $("#dlg-aviso");
    $("#aceptar-aviso").addEventListener("click", () => { localStorage.setItem("sabueso.aviso", "1"); d.close(); }, { once: true });
    d.showModal();
  }
  try {
    estado.herramientas = await api("GET", "/api/herramientas");
  } catch (_) { estado.herramientas = []; }
  enrutar();
})();
