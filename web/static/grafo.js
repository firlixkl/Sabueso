/* Sabueso · grafo de relaciones del caso.
 * Dibuja con Cytoscape.js (web/static/vendor, licencia MIT) todo lo que las herramientas
 * han relacionado en un caso. Los textos de terceros solo se pintan en el lienzo o con
 * textContent: nunca se interpretan como HTML. Usa las utilidades de app.js (h, $, api, estado…). */
"use strict";

// replaceChildren convierte null en el texto «null»: se filtra antes.
const grafoPoner = (el, ...hijos) => el.replaceChildren(...hijos.flat().filter((x) => x !== null && x !== undefined && x !== false));

const GRAFO_TIPOS = {
  persona: { t: "Persona", c: "#9B3022", f: "ellipse" },
  empresa: { t: "Empresa", c: "#2E5578", f: "round-rectangle" },
  organizacion: { t: "Organización", c: "#5A5550", f: "rectangle" },
  correo: { t: "Correo", c: "#8A5A26", f: "round-tag" },
  alias: { t: "Alias", c: "#6A4F96", f: "diamond" },
  telefono: { t: "Teléfono", c: "#3D6E35", f: "diamond" },
  cuenta: { t: "Cuenta", c: "#7D5E9C", f: "ellipse" },
  dominio: { t: "Dominio", c: "#1E7470", f: "hexagon" },
  subdominio: { t: "Subdominio", c: "#5C9A95", f: "hexagon" },
  ip: { t: "IP", c: "#7C7C7C", f: "hexagon" },
  servicio: { t: "Servicio", c: "#A3612F", f: "barrel" },
  web: { t: "Página web", c: "#9C8259", f: "rectangle" },
  filtracion: { t: "Filtración", c: "#C0392B", f: "octagon" },
  imagen: { t: "Imagen", c: "#B9872A", f: "rectangle" },
  lugar: { t: "Lugar", c: "#4F7F3A", f: "triangle" },
  dispositivo: { t: "Dispositivo", c: "#5F6B73", f: "barrel" },
  programa: { t: "Programa", c: "#6B6B6B", f: "barrel" },
  grupo: { t: "Grupo", c: "#9A8A70", f: "round-rectangle" },
};
const GRAFO_REL = {
  administrador_de: "administrador de", apoderado_de: "apoderado de", socio_unico_de: "socio único de",
  consejero_de: "consejero de", liquidador_de: "liquidador de", auditor_de: "auditor de", cargo_en: "cargo en",
  antes_llamada: "antes se llamaba", ahora_llamada: "ahora se llama", web_de: "web de", cuenta_de: "cuenta de",
  sancionada_en: "en lista de sanciones", titular_de: "titular de", contacto_de: "contacto de",
  registrado_con: "registrado con", usa_dns: "usa DNS", correo_en: "correo en", usa: "usa", resuelve_a: "resuelve a",
  pertenece_a: "pertenece a", subdominio_de: "subdominio de", pagina_de: "página de", publicado_en: "publicado en",
  de_dominio: "del dominio", correo_de: "correo de", posible_correo_de: "posible correo de", trabaja_en: "trabaja en",
  descargada_de: "descargada de", hecha_con: "hecha con", propietario_de: "propietario de", tomada_en: "tomada en",
  autor_de: "autor de", aparece_en: "aparece en", editada_con: "editada con", publica: "publica",
  tiene_cuenta: "tiene cuenta", posible_perfil: "posible perfil", registrado_en: "registrado en",
  aparece_en_filtracion: "en filtración", mencionado_en: "mencionado en", pista: "pista", resultado: "resultado",
  pista_seguida: "pista seguida", relacionado: "relacionado",
};
// Lo que se puede buscar desde el grafo: tipo de nodo → tipo de búsqueda.
const GRAFO_BUSCABLE = { persona: "nombre", alias: "alias", correo: "correo", telefono: "telefono", empresa: "empresa",
  dominio: "dominio", subdominio: "dominio" };
// Infraestructura técnica: oculta al abrir el grafo para que no tape lo importante.
const GRAFO_TECNICOS = new Set(["ip", "subdominio"]);
const GRAFO_AGRUPAR_DESDE = 12;
const GRAFO_AGRUPABLES = new Set(["cuenta", "web", "servicio", "subdominio", "ip", "correo", "filtracion"]);

const grafo = {
  datos: null, firma: "", cy: null, caja: null, panel: null, casoId: null,
  ocultos: new Set(JSON.parse(localStorage.getItem("sabueso.grafo.ocultos") || JSON.stringify([...GRAFO_TECNICOS]))),
  expandidos: new Set(), foco: null, seleccion: null, posiciones: {}, buscando: false,
  vinculando: null, // id del dato desde el que se está creando una relación a mano
  numeros: {}, etiquetas: {},
};
// Tipos de relación que puede crear el investigador («otra…» deja escribirla).
const GRAFO_VINCULOS = ["es suyo", "es el mismo que", "trabaja en / con", "conoce a", "familiar de", "aparece junto a"];
const GRAFO_NODO = { w: 150, h: 46 }; // tamaño de la etiqueta de prueba en el lienzo

const grafoCss = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const grafoCorto = (s, n = 30) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const grafoRel = (t) => GRAFO_REL[t] || String(t || "").replace(/_/g, " ");

function grafoRotulo(n) {
  if (n.tipo === "grupo") return n.valor;
  if (n.tipo === "imagen") return grafoCorto(n.props.nombre || `${n.valor.slice(0, 10)}…`, 24);
  if (n.tipo === "empresa") return grafoCorto(n.props.nombre || n.valor);
  if (n.tipo === "web") return grafoCorto(n.props.sitio || n.valor.replace(/^https?:\/\/(www\.)?/, ""), 26);
  return grafoCorto(n.valor);
}

// ---------- datos → elementos (filtros, foco y agrupación) ----------
function grafoElementos() {
  const d = grafo.datos;
  let nodos = d.nodos.filter((n) => n.raiz || !grafo.ocultos.has(n.tipo));
  let ids = new Set(nodos.map((n) => n.id));
  let aristas = d.aristas.filter((a) => ids.has(a.origen) && ids.has(a.destino));
  // Fuera lo que se queda suelto al filtrar (salvo las búsquedas).
  const grado = {};
  for (const a of aristas) { grado[a.origen] = (grado[a.origen] || 0) + 1; grado[a.destino] = (grado[a.destino] || 0) + 1; }
  nodos = nodos.filter((n) => grado[n.id] || (n.raiz && n.fichas.length));
  ids = new Set(nodos.map((n) => n.id));

  if (grafo.foco && ids.has(grafo.foco)) {
    const vecinos = new Set([grafo.foco]);
    for (const a of aristas) {
      if (a.origen === grafo.foco) vecinos.add(a.destino);
      if (a.destino === grafo.foco) vecinos.add(a.origen);
    }
    nodos = nodos.filter((n) => vecinos.has(n.id));
    aristas = aristas.filter((a) => vecinos.has(a.origen) && vecinos.has(a.destino));
  } else {
    grafo.foco = null;
  }

  // Agrupa lo que cuelga igual del mismo nodo («22 × cuenta»). Las demás relaciones de los
  // agrupados pasan al grupo, para no perder ninguna conexión.
  const aristasDe = {};
  for (const a of aristas) {
    (aristasDe[a.origen] = aristasDe[a.origen] || []).push(a);
    (aristasDe[a.destino] = aristasDe[a.destino] || []).push(a);
  }
  const cubos = {};
  for (const n of nodos) {
    const ar = aristasDe[n.id] || [];
    if (n.raiz || !GRAFO_AGRUPABLES.has(n.tipo) || !ar.length || n.id === grafo.foco || ar.length > 4) continue;
    const a = ar.find((x) => x.tipo !== "pista") || ar[0];
    const padre = a.origen === n.id ? a.destino : a.origen;
    const clave = `${padre}|${n.tipo}|${a.tipo}`;
    (cubos[clave] = cubos[clave] || []).push(n);
  }
  const miembroDe = {};
  const grupos = [];
  for (const [clave, hijos] of Object.entries(cubos)) {
    if (hijos.length < GRAFO_AGRUPAR_DESDE || grafo.expandidos.has(clave)) continue;
    const gid = `grupo:${clave}`;
    for (const x of hijos) miembroDe[x.id] = gid;
    const nombreTipo = (GRAFO_TIPOS[hijos[0].tipo] || { t: hijos[0].tipo }).t.toLowerCase();
    grupos.push({ id: gid, tipo: "grupo", valor: `${hijos.length} × ${nombreTipo}`, props: {}, raiz: false,
      estado: hijos.some((x) => x.estado === "valido") ? "valido" : "pendiente",
      fichas: hijos.flatMap((x) => x.fichas), busquedas: [], clave, hijos });
  }
  if (grupos.length) {
    nodos = nodos.filter((n) => !miembroDe[n.id]).concat(grupos);
    const vistas = {};
    for (const a of aristas) {
      const o = miembroDe[a.origen] || a.origen, d = miembroDe[a.destino] || a.destino;
      if (o === d) continue;
      if (o === a.origen && d === a.destino) { vistas[a.id] = a; continue; }
      const k = `${o}|${d}|${a.tipo}`;
      const v = vistas[k] = vistas[k] || { id: `a-${k}`, origen: o, destino: d, tipo: a.tipo, props: {}, fichas: [], estado: "pendiente", n: 0 };
      v.n += 1;
      v.fichas = v.fichas.concat(a.fichas);
      if (a.estado === "valido") v.estado = "valido";
      if (a.props.deducido) v.props.deducido = true;
    }
    aristas = Object.values(vistas);
  }

  return {
    nodos, aristas,
    els: [
      ...nodos.map((n) => ({ group: "nodes", data: { id: n.id, rotulo: grafoRotulo(n), tipo: n.tipo,
        peso: n.tipo === "grupo" ? 8 : Math.min(8, n.fichas.length) },
        classes: [n.tipo, n.raiz ? "raiz" : "", n.estado].filter(Boolean).join(" ") })),
      ...aristas.map((a) => ({ group: "edges", data: { id: a.id, source: a.origen, target: a.destino, rotulo: grafoRel(a.tipo) + (a.n > 1 ? ` (${a.n})` : "") },
        classes: [a.estado, a.manual ? "manual" : "", a.props.deducido || ["posible_perfil", "posible_correo_de", "pista"].includes(a.tipo) ? "deducida" : "",
          a.tipo === "sancionada_en" ? "sancion" : "", a.tipo === "pista_seguida" ? "seguida" : ""].filter(Boolean).join(" ") })),
    ],
  };
}

// Aspecto «archivo confidencial»: lo automático va a lápiz y lo tuyo con rotulador rojo.
// Las etiquetas de prueba son HTML encima del lienzo (grafoCapa): aquí los nodos son invisibles.
function grafoEstilo() {
  const lapiz = grafoCss("--f-lapiz"), rojo = grafoCss("--f-rojo"), papel = grafoCss("--f-papel"), tinta = grafoCss("--f-tinta");
  const maquina = "Courier Prime, Courier New, monospace", rotulador = "Permanent Marker, Courier Prime, cursive";
  return [
    { selector: "node", style: { shape: "rectangle", width: GRAFO_NODO.w, height: GRAFO_NODO.h, "background-opacity": 0,
      "border-width": 0, label: "", "overlay-opacity": 0, "overlay-padding": 0 } },
    { selector: "edge", style: {
      width: 1.3, "line-color": lapiz, "line-style": "dashed", "line-dash-pattern": [5, 4], "target-arrow-color": lapiz,
      "target-arrow-shape": "triangle", "arrow-scale": 0.7, "curve-style": "bezier", label: "data(rotulo)",
      "font-family": maquina, "font-size": 9, "font-weight": "bold", color: tinta, "text-rotation": "none",
      "text-background-color": papel, "text-background-opacity": 0.92, "text-background-padding": 2, "min-zoomed-font-size": 7,
      "overlay-opacity": 0 } },
    { selector: "edge.seguida", style: { "line-style": "dotted" } },
    { selector: "edge.sancion", style: { "line-color": rojo, "target-arrow-color": rojo, width: 2.5, color: rojo } },
    { selector: "edge.manual", style: { "line-style": "solid", "line-color": rojo, width: 4, "line-cap": "round",
      "target-arrow-shape": "none", "font-family": rotulador, "font-size": 14, "font-weight": "normal", color: rojo,
      "text-background-padding": 3, "text-rotation": "none" } },
    { selector: "edge:selected", style: { width: 5, "underlay-color": rojo, "underlay-opacity": 0.18, "underlay-padding": 4 } },
    { selector: "edge.atenuado", style: { opacity: 0.12 } },
  ];
}

// ---------- pintado ----------
async function pintarGrafo(cont) {
  const c = estado.caso;
  if (grafo.casoId !== c.id) {
    grafo.casoId = c.id; grafo.firma = ""; grafo.posiciones = {}; grafo.expandidos.clear(); grafo.foco = null; grafo.seleccion = null;
  }
  const montado = grafo.caja && cont.contains(grafo.caja);
  if (!montado) grafoMontar(cont);
  if (grafo.buscando) return;
  grafo.buscando = true;
  let datos;
  try { datos = await api("GET", `/api/casos/${c.id}/grafo`); } catch (e) {
    grafoPoner(grafo.lienzo, h("div", { class: "vacio" }, `No se pudo cargar el grafo: ${e.message}`));
    return;
  } finally { grafo.buscando = false; }
  if (!estado.caso || estado.caso.id !== c.id) return;
  const firma = JSON.stringify(datos);
  if (montado && firma === grafo.firma && grafo.cy) return;
  grafo.firma = firma;
  grafo.datos = datos;
  grafoRedibujar();
}

function grafoMontar(cont) {
  if (grafo.cy) {
    for (const n of grafo.cy.nodes()) grafo.posiciones[n.id()] = { ...n.position() };
    grafo.cy.destroy();
    grafo.cy = null;
  }
  grafo.lienzo = h("div", { class: "grafo-lienzo", role: "img", tabindex: "0", "aria-label": "Grafo de relaciones del caso. Rueda o + y − para acercar, flechas para moverte, 0 para encajar." });
  grafoZoomSuave(grafo.lienzo);
  grafo.panel = h("aside", { class: "grafo-panel" });
  grafo.barra = h("div", { class: "barra grafo-barra" });
  grafo.leyenda = h("div", { class: "grafo-leyenda" });
  grafo.caja = h("div", { class: "grafo" }, grafo.barra, grafo.leyenda, h("div", { class: "grafo-cuerpo" }, grafo.lienzo, grafo.panel));
  cont.replaceChildren(grafo.caja);
}

function grafoRedibujar({ reordenar = false } = {}) {
  if (typeof cytoscape !== "function") {
    grafoPoner(grafo.lienzo, h("div", { class: "vacio" }, "Falta la biblioteca del grafo (web/static/vendor/cytoscape.min.js)."));
    return;
  }
  const { nodos, aristas, els } = grafoElementos();
  grafo.visibles = { nodos: Object.fromEntries(nodos.map((n) => [n.id, n])), aristas: Object.fromEntries(aristas.map((a) => [a.id, a])) };
  grafoBarra();
  grafoLeyenda();
  if (grafo.cy) {
    for (const n of grafo.cy.nodes()) grafo.posiciones[n.id()] = { ...n.position() };
    grafo.cy.destroy();
    grafo.cy = null;
  }
  if (!grafo.lienzo.isConnected) return;
  if (!grafo.datos.nodos.length) {
    grafo.cy = null;
    grafoPoner(grafo.lienzo, h("div", { class: "grafo-vacio" },
      "Aún no hay nada validado en este caso. El grafo solo muestra las fichas marcadas como VÁLIDO: ",
      "ábrelas en el caso, revísalas y séllalas; aparecerán aquí con sus relaciones."));
    grafoPoner(grafo.panel, h("div", { class: "etiqueta" }, "Grafo del caso"), h("p", { class: "muted" }, "Sin fichas válidas todavía."));
    return;
  }
  grafoPoner(grafo.lienzo, );
  grafoNumerar();
  const cy = grafo.cy = cytoscape({ container: grafo.lienzo, elements: els, style: grafoEstilo(),
    minZoom: 0.05, maxZoom: 5, boxSelectionEnabled: false });
  grafoCapa(cy, nodos);

  // Lo que ya tenía sitio se queda donde estaba; lo nuevo aparece junto a un vecino.
  const nuevos = cy.nodes().filter((n) => !grafo.posiciones[n.id()]);
  for (const n of cy.nodes()) {
    const p = grafo.posiciones[n.id()];
    if (p) n.position(p);
  }
  for (const n of nuevos) {
    const v = n.neighborhood("node").filter((x) => grafo.posiciones[x.id()])[0];
    if (v) { const p = v.position(); n.position({ x: p.x + (Math.random() - 0.5) * 120, y: p.y + (Math.random() - 0.5) * 120 }); }
  }
  const todoNuevo = nuevos.length === cy.nodes().length;
  if (reordenar || todoNuevo || nuevos.length) {
    cy.layout({ name: "cose", animate: !todoNuevo && cy.nodes().length < 250, randomize: todoNuevo || reordenar, fit: todoNuevo || reordenar,
      padding: 40, nodeRepulsion: () => 26000, idealEdgeLength: () => 150, edgeElasticity: () => 80, gravity: 0.3,
      numIter: 1500, componentSpacing: 120, nodeOverlap: 20, nodeDimensionsIncludeLabels: true }).run();
  }

  cy.on("tap", "node", (ev) => {
    const id = ev.target.id();
    // «Vincular con…»: el segundo dato que pinchas completa el acta.
    if (grafo.vinculando && grafo.vinculando !== id && !id.startsWith("grupo:")) {
      const desde = grafo.vinculando;
      grafo.vinculando = null;
      grafo.lienzo.classList.remove("vinculando");
      grafoQuitarSeleccion();
      return grafoPanelActa({ desde, hasta: id });
    }
    grafoSeleccionar(id);
  });
  cy.on("tap", "edge", (ev) => grafoPanelArista(ev.target.id()));
  cy.on("tap", (ev) => {
    if (ev.target !== cy) return;
    grafo.vinculando = null;
    grafo.lienzo.classList.remove("vinculando");
    grafoQuitarSeleccion();
    grafoPanelActa();
  });
  cy.on("dbltap", "node", (ev) => {
    const n = grafo.visibles.nodos[ev.target.id()];
    if (n && n.tipo === "grupo") return grafoExpandir(n);
    grafo.foco = grafo.foco === ev.target.id() ? null : ev.target.id();
    grafoRedibujar({ reordenar: true });
  });
  cy.on("dragfree", "node", (ev) => { grafo.posiciones[ev.target.id()] = { ...ev.target.position() }; });

  if (grafo.seleccion && cy.getElementById(grafo.seleccion).length) grafoSeleccionar(grafo.seleccion);
  else if (grafo.seleccionArista && grafo.visibles.aristas[grafo.seleccionArista]) grafoPanelArista(grafo.seleccionArista);
  else grafoPanelActa(grafo.acta || {});
}

function grafoQuitarSeleccion() {
  grafo.seleccion = null;
  grafo.seleccionArista = null;
  if (grafo.cy) { grafo.cy.elements().removeClass("atenuado"); grafo.cy.elements().unselect(); }
}

// Número de prueba estable de cada dato (por orden de aparición en el caso).
function grafoNumerar() {
  let n = 0;
  grafo.numeros = {};
  for (const x of grafo.datos.nodos) if (!x.raiz) grafo.numeros[x.id] = ++n;
}
const grafoGiro = (id) => { let h = 0; for (const ch of id) h = (h * 31 + ch.charCodeAt(0)) | 0; return ((Math.abs(h) % 50) - 25) / 10; };
function grafoTextos(n) {
  const tipo = n.tipo === "grupo" ? "Lote" : (GRAFO_TIPOS[n.tipo] || { t: n.tipo }).t;
  const num = n.raiz ? "OBJETIVO" : n.tipo === "grupo" ? "LOTE DE PRUEBAS" : `PRUEBA Nº ${String(grafo.numeros[n.id] || 0).padStart(2, "0")}`;
  return { num, tipo, valor: grafoRotulo(n) };
}

// Zoom: la rueda va a pasos de ~25 % y se anima hacia el punto del ratón; el pellizco del
// trackpad (llega como rueda con Ctrl) va proporcional; además hay botones y teclado.
const grafoZoom = { objetivo: null, punto: null, raf: 0 };

function grafoZoomAnimar() {
  const cy = grafo.cy, z0 = grafoZoom;
  if (!cy || z0.objetivo == null) { z0.objetivo = null; z0.raf = 0; return; }
  const z = cy.zoom();
  const nz = z + (z0.objetivo - z) * 0.3;
  const fin = Math.abs(z0.objetivo - nz) < z0.objetivo * 0.003;
  cy.zoom({ level: fin ? z0.objetivo : nz, renderedPosition: z0.punto });
  if (fin) { z0.objetivo = null; z0.raf = 0; } else z0.raf = requestAnimationFrame(grafoZoomAnimar);
}

function grafoZoomA(nivel, punto) {
  const cy = grafo.cy;
  if (!cy) return;
  grafoZoom.punto = punto || { x: cy.width() / 2, y: cy.height() / 2 };
  grafoZoom.objetivo = Math.min(cy.maxZoom(), Math.max(cy.minZoom(), nivel));
  if (!grafoZoom.raf) grafoZoom.raf = requestAnimationFrame(grafoZoomAnimar);
}

function grafoZoomPaso(dir, punto) {
  const cy = grafo.cy;
  if (cy) grafoZoomA((grafoZoom.objetivo ?? cy.zoom()) * (dir > 0 ? 1.3 : 1 / 1.3), punto);
}

function grafoEncajar() {
  const cy = grafo.cy;
  if (!cy) return;
  grafoZoom.objetivo = null;
  cy.animate({ fit: { eles: cy.elements(":visible"), padding: 40 } }, { duration: 280, easing: "ease-out-cubic" });
}

function grafoZoomSuave(el) {
  el.addEventListener("wheel", (e) => {
    const cy = grafo.cy;
    if (!cy) return;
    e.preventDefault();
    e.stopPropagation();
    const r = el.getBoundingClientRect();
    const punto = { x: e.clientX - r.left, y: e.clientY - r.top };
    let dy = e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 400 : 1);
    dy = Math.max(-240, Math.min(240, dy));
    // Ratón: una muesca (~100) ≈ 25 %. Pellizco del trackpad: deltas pequeños, más sensibles.
    const k = e.ctrlKey ? 0.012 : 0.0025;
    grafoZoomA((grafoZoom.objetivo ?? cy.zoom()) * Math.exp(-dy * k), punto);
  }, { capture: true, passive: false });
  el.addEventListener("keydown", (e) => {
    const cy = grafo.cy;
    if (!cy || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.ctrlKey || e.metaKey || e.altKey) return;
    const mover = { ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60] }[e.key];
    if (e.key === "+" || e.key === "=") grafoZoomPaso(1);
    else if (e.key === "-" || e.key === "_") grafoZoomPaso(-1);
    else if (e.key === "0") grafoEncajar();
    else if (mover) cy.panBy({ x: mover[0], y: mover[1] });
    else return;
    e.preventDefault();
  });
  // Al pinchar el lienzo coge el foco para que funcionen las teclas, sin hacer saltar la página.
  el.addEventListener("pointerdown", () => { if (document.activeElement !== el) el.focus({ preventScroll: true }); });
}

// Etiquetas de prueba en HTML encima del lienzo, que siguen a cada nodo al mover y hacer zoom.
function grafoCapa(cy, nodos) {
  const capa = h("div", { class: "grafo-capa", "aria-hidden": "true" });
  const porId = {};
  for (const n of nodos) {
    const t = grafoTextos(n);
    porId[n.id] = { giro: grafoGiro(n.id), base: "prueba" + (n.raiz ? " raiz" : "") + (n.tipo === "grupo" ? " grupo" : ""),
      el: h("div", { class: "prueba" }, h("div", { class: "prueba-cuerpo" }, h("span", { class: "ojal" }),
        h("span", { class: "num" }, t.num), h("span", { class: "tipo" }, t.tipo), h("span", { class: "val" }, t.valor))) };
    capa.append(porId[n.id].el);
  }
  const nivel = h("span", { class: "zoom-nivel", title: "Volver al 100 %" }, "100 %");
  nivel.addEventListener("click", () => grafoZoomA(1));
  const mandos = h("div", { class: "grafo-zoom", role: "group", "aria-label": "Zoom" },
    h("button", { type: "button", title: "Acercar (+)", "aria-label": "Acercar", onclick: () => grafoZoomPaso(1) }, "+"),
    nivel,
    h("button", { type: "button", title: "Alejar (−)", "aria-label": "Alejar", onclick: () => grafoZoomPaso(-1) }, "−"),
    h("button", { type: "button", class: "encajar", title: "Encajar todo (0)", "aria-label": "Encajar todo", onclick: grafoEncajar }, "⤢"));
  // Que los clics en los mandos no lleguen al grafo como clic en el fondo.
  for (const ev of ["mousedown", "pointerdown", "touchstart", "click", "dblclick"]) mandos.addEventListener(ev, (e) => e.stopPropagation());
  grafo.lienzo.append(capa, h("div", { class: "grafo-sello", "aria-hidden": "true" }, "CONFIDENCIAL"), mandos);
  let pendiente = false;
  const pintar = () => {
    pendiente = false;
    const z = cy.zoom();
    const pct = Math.round(z * 100) + " %";
    if (nivel.textContent !== pct) nivel.textContent = pct;
    cy.nodes().forEach((n) => {
      const x = porId[n.id()];
      if (!x) return;
      const p = n.renderedPosition();
      x.el.style.transform = `translate(${p.x}px, ${p.y}px) scale(${z}) rotate(${x.giro}deg)`;
      const cls = x.base + (n.selected() ? " sel" : "") + (n.hasClass("atenuado") ? " atenuado" : "") + (n.hasClass("resalte") ? " resalte" : "")
        + (grafo.vinculando === n.id() ? " origen" : "");
      if (x.el.className !== cls) x.el.className = cls;
    });
  };
  cy.on("render", () => { if (!pendiente) { pendiente = true; requestAnimationFrame(pintar); } });
  pintar();
}

function grafoBarra() {
  const d = grafo.datos;
  const cuenta = {};
  for (const n of d.nodos) cuenta[n.tipo] = (cuenta[n.tipo] || 0) + 1;
  const tipos = Object.keys(cuenta).sort((a, z) => cuenta[z] - cuenta[a]);
  const cambiar = (t) => {
    if (grafo.ocultos.has(t)) grafo.ocultos.delete(t); else grafo.ocultos.add(t);
    localStorage.setItem("sabueso.grafo.ocultos", JSON.stringify([...grafo.ocultos]));
    grafoRedibujar();
  };
  const buscador = h("input", { type: "search", class: "grafo-buscar", placeholder: "Buscar en el grafo…", "aria-label": "Buscar un dato en el grafo",
    value: grafo.texto || "" });
  buscador.addEventListener("input", () => { grafo.texto = buscador.value; grafoResaltar(); });
  grafoPoner(grafo.barra, 
    buscador,
    h("div", { class: "fuentes", role: "group", "aria-label": "Qué tipos mostrar" }, h("span", {}, "Mostrar:"),
      tipos.map((t) => h("button", { class: "chip-fuente" + (grafo.ocultos.has(t) ? "" : " activa"), type: "button",
        "aria-pressed": String(!grafo.ocultos.has(t)), onclick: () => cambiar(t),
        title: GRAFO_TECNICOS.has(t) ? "Infraestructura técnica: oculta al principio para que no tape lo demás" : "" },
        `${(GRAFO_TIPOS[t] || { t }).t} (${cuenta[t]})`))),
    grafo.foco ? h("button", { class: "filtro activo", type: "button", onclick: () => { grafo.foco = null; grafoRedibujar({ reordenar: true }); } }, "✕ salir del foco") : null,
    h("button", { class: "filtro", type: "button", onclick: grafoEncajar }, "Encajar"),
    h("button", { class: "filtro", type: "button", onclick: () => { grafo.posiciones = {}; grafoRedibujar({ reordenar: true }); } }, "Reordenar"),
    h("button", { class: "filtro", type: "button", onclick: grafoExportar }, "Exportar PNG"));
  if (grafo.texto) setTimeout(grafoResaltar, 0);
}

function grafoLeyenda() {
  grafoPoner(grafo.leyenda,
    h("span", { class: "grafo-ley" }, h("i", { class: "ley-lapiz" }), "lo encontró una herramienta"),
    h("span", { class: "grafo-ley" }, h("i", { class: "ley-rojo" }), "lo has unido tú"),
    h("span", { class: "grafo-ley" }, h("b", {}, "OBJETIVO"), " búsqueda del caso · ", h("b", {}, "PRUEBA Nº"), " dato validado"),
    h("span", { class: "grafo-ley muted" }, "· doble clic: ver solo sus vecinos"));
}

function grafoResaltar() {
  const cy = grafo.cy;
  if (!cy) return;
  cy.nodes().removeClass("resalte");
  const q = (grafo.texto || "").trim().toLowerCase();
  if (!q) return;
  const hits = cy.nodes().filter((n) => {
    const d = grafo.visibles.nodos[n.id()];
    return d && (d.valor.toLowerCase().includes(q) || String(d.props.nombre || "").toLowerCase().includes(q));
  });
  hits.addClass("resalte");
  if (hits.length && hits.length < 15) cy.animate({ fit: { eles: hits, padding: 80 } }, { duration: 300 });
}

function grafoExpandir(n) {
  grafo.expandidos.add(n.clave);
  grafo.seleccion = null;
  grafoRedibujar();
}

// ---------- panel lateral ----------
// ---------- Acta de vinculación: relaciones creadas a mano ----------
function grafoOpcionesNodo(sel) {
  const nodos = Object.values(grafo.visibles.nodos).filter((n) => n.tipo !== "grupo")
    .sort((a, z) => (z.raiz - a.raiz) || a.tipo.localeCompare(z.tipo) || grafoRotulo(a).localeCompare(grafoRotulo(z)));
  return [h("option", { value: "" }, "— elige un dato —"),
    ...nodos.map((n) => h("option", { value: n.id, selected: n.id === sel }, `${grafoRotulo(n)} · ${(GRAFO_TIPOS[n.tipo] || { t: n.tipo }).t.toLowerCase()}`))];
}

function grafoCampoTipo(valor, id) {
  const otro = valor && !GRAFO_VINCULOS.includes(valor);
  const sel = h("select", { id, class: "acta-campo" },
    ...GRAFO_VINCULOS.map((t) => h("option", { value: t, selected: t === valor }, t)),
    h("option", { value: "otra", selected: otro }, "otra…"));
  const libre = h("input", { type: "text", class: "acta-campo", maxlength: "60", placeholder: "Escribe la relación", "aria-label": "Otra relación",
    value: otro ? valor : "", style: otro ? "" : "display:none" });
  sel.addEventListener("change", () => { libre.style.display = sel.value === "otra" ? "" : "none"; if (sel.value === "otra") libre.focus(); });
  return { nodos: [sel, libre], leer: () => (sel.value === "otra" ? libre.value.trim() : sel.value) };
}

function grafoPanelActa({ desde = "", hasta = "" } = {}) {
  grafo.acta = { desde, hasta };
  const d = grafo.datos;
  const v = grafo.visibles;
  const selDesde = h("select", { id: "acta-desde", class: "acta-campo" }, grafoOpcionesNodo(desde));
  const selHasta = h("select", { id: "acta-hasta", class: "acta-campo" }, grafoOpcionesNodo(hasta));
  const tipo = grafoCampoTipo("es suyo", "acta-tipo");
  const nota = h("textarea", { id: "acta-nota", class: "acta-campo acta-nota", maxlength: "1000", placeholder: "Qué has visto que los une" });
  const error = h("div", { class: "error-form", role: "alert" });
  const enviar = async (ev) => {
    ev.preventDefault();
    const o = grafo.datos.nodos.find((n) => n.id === selDesde.value), de = grafo.datos.nodos.find((n) => n.id === selHasta.value);
    if (!o || !de) { error.textContent = "Elige los dos datos que quieres unir."; return; }
    if (o.id === de.id) { error.textContent = "Elige dos datos distintos."; return; }
    if (!tipo.leer()) { error.textContent = "Escribe qué relación tienen."; return; }
    try {
      await api("POST", `/api/casos/${estado.caso.id}/relaciones`, { origen: o.id, origen_tipo: o.tipo, origen_valor: o.valor,
        destino: de.id, destino_tipo: de.tipo, destino_valor: de.valor, tipo: tipo.leer(), nota: nota.value });
      grafo.acta = {};
      await grafoRecargar();
    } catch (e) { error.textContent = e.message; }
  };
  grafoPoner(grafo.panel,
    h("form", { class: "acta", onsubmit: enviar },
      h("h2", { class: "acta-titulo" }, "Acta de vinculación"),
      h("label", { class: "acta-rotulo", for: "acta-desde" }, "Desde"), selDesde,
      h("label", { class: "acta-rotulo", for: "acta-tipo" }, "Qué relación"), tipo.nodos,
      h("label", { class: "acta-rotulo", for: "acta-hasta" }, "Hasta"), selHasta,
      h("label", { class: "acta-rotulo", for: "acta-nota" }, "Por qué"), nota,
      h("button", { class: "acta-sello", type: "submit" }, "VINCULAR"),
      error,
      h("p", { class: "acta-ley" }, "Rotulador rojo: lo has unido tú · lápiz discontinuo: lo encontró una herramienta. ",
        "También puedes pinchar un dato y pulsar «Vincular con…»."),
      h("p", { class: "acta-ley" }, `${Object.keys(v.nodos).length} de ${d.nodos.length} datos a la vista. Solo salen las fichas marcadas como VÁLIDO.`)));
}

async function grafoRecargar() {
  grafo.firma = "";
  const cont = document.getElementById("grafo-vista");
  if (cont) await pintarGrafo(cont);
}

function grafoSeleccionar(id) {
  const cy = grafo.cy;
  const n = grafo.visibles.nodos[id];
  if (!n) return;
  grafo.seleccion = id;
  grafo.seleccionArista = null;
  const el = cy.getElementById(id);
  cy.elements().removeClass("atenuado");
  cy.elements().not(el.closedNeighborhood()).addClass("atenuado");
  el.select();
  const tipo = (GRAFO_TIPOS[n.tipo] || { t: n.tipo }).t;
  if (n.tipo === "grupo") {
    grafoPoner(grafo.panel, 
      h("div", { class: "etiqueta" }, "Grupo"),
      h("div", { class: "grafo-valor" }, n.valor),
      h("button", { class: "boton-simple", type: "button", onclick: () => grafoExpandir(n) }, "DESPLEGAR"),
      h("ul", { class: "grafo-lista" }, n.hijos.slice(0, 80).map((x) => h("li", {}, grafoRotulo(x)))));
    return;
  }
  // Relaciones del nodo con todo el grafo (no solo lo visible).
  const rels = grafo.datos.aristas.filter((a) => a.origen === n.id || a.destino === n.id);
  const porId = Object.fromEntries(grafo.datos.nodos.map((x) => [x.id, x]));
  const props = Object.entries(n.props).filter(([, val]) => ["string", "number", "boolean"].includes(typeof val));
  const destino = GRAFO_BUSCABLE[n.tipo];
  const buscado = n.raiz || estado.caso.busquedas.some((b) => b.tipo === destino && b.valor.toLowerCase() === n.valor.toLowerCase());
  const url = enlaceSeguro(n.props.url) || (n.tipo === "web" ? enlaceSeguro(n.valor) : null);
  grafoPoner(grafo.panel, 
    h("div", { class: "etiqueta" }, tipo + (n.raiz ? " · búsqueda del caso" : "")),
    h("div", { class: "grafo-valor" }, n.tipo === "empresa" && n.props.nombre ? n.props.nombre : n.valor),
    url ? h("div", { class: "fuente" }, h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, grafoCorto(url, 60))) : null,
    props.length ? h("dl", { class: "grafo-props" }, props.slice(0, 12).flatMap(([k, val]) =>
      [h("dt", {}, k.replace(/_/g, " ")), h("dd", {}, val === true ? "sí" : String(val))])) : null,
    destino && !buscado && n.fichas.length ? h("button", { class: "boton-simple", type: "button",
      onclick: () => grafoBuscar(n, destino) }, "BUSCAR ESTE DATO") : null,
    buscado && destino ? h("div", { class: "muted" }, "Ya se ha buscado en este caso.") : null,
    rels.length ? h("div", { class: "etiqueta", style: "margin-top:10px" }, `Relaciones (${rels.length})`) : null,
    rels.length ? h("ul", { class: "grafo-lista" }, rels.slice(0, 60).map((a) => {
      const otro = porId[a.origen === n.id ? a.destino : a.origen];
      const texto = a.origen === n.id ? `→ ${grafoRel(a.tipo)} ` : `← ${grafoRel(a.tipo)} `;
      const extra = [a.props.cargo, a.props.fecha, a.props.segun ? `según ${a.props.segun}` : null].filter(Boolean).join(" · ");
      return h("li", {}, texto, h("button", { class: "boton-texto", type: "button", onclick: () => grafoIrNodo(otro.id) },
        grafoRotulo(otro)), extra ? h("span", { class: "muted" }, ` (${extra})`) : null);
    })) : null,
    grafoListaFichas(n.fichas),
    h("div", { class: "grafo-acciones" },
      h("button", { class: "acta-sello pequeno", type: "button", onclick: () => {
        grafo.vinculando = n.id;
        grafo.lienzo.classList.add("vinculando");
        grafo.cy.elements().removeClass("atenuado");
        grafoPoner(grafo.panel, h("h2", { class: "acta-titulo" }, "Vincular con…"),
          h("p", {}, `Ahora pincha en el grafo el dato que quieres unir con «${grafoRotulo(n)}».`),
          h("button", { class: "filtro", type: "button", onclick: () => { grafo.vinculando = null; grafo.lienzo.classList.remove("vinculando"); grafoSeleccionar(n.id); } }, "Cancelar"));
        grafo.cy.emit("render");
      } }, "VINCULAR CON…"),
      h("button", { class: "filtro", type: "button", onclick: () => { grafo.foco = n.id; grafoRedibujar({ reordenar: true }); } }, "Ver solo sus vecinos"),
      h("button", { class: "filtro", type: "button", onclick: () => { grafoQuitarSeleccion(); grafoPanelActa(); } }, "Cerrar")),
  );
}

function grafoPanelArista(id) {
  const a = grafo.visibles.aristas[id];
  if (!a) return;
  grafo.seleccion = null;
  grafo.seleccionArista = id;
  if (a.manual) return grafoPanelManual(a);
  const porId = Object.fromEntries(grafo.datos.nodos.map((x) => [x.id, x]));
  const o = porId[a.origen], d = porId[a.destino];
  const props = Object.entries(a.props).filter(([, v]) => ["string", "number", "boolean"].includes(typeof v));
  grafo.cy.elements().removeClass("atenuado");
  grafoPoner(grafo.panel, 
    h("div", { class: "etiqueta" }, "Relación"),
    h("div", { class: "grafo-valor" }, o ? grafoRotulo(o) : a.origen, h("span", { class: "muted" }, ` ${grafoRel(a.tipo)} `), d ? grafoRotulo(d) : a.destino),
    props.length ? h("dl", { class: "grafo-props" }, props.flatMap(([k, v]) => [h("dt", {}, k.replace(/_/g, " ")), h("dd", {}, v === true ? "sí" : String(v))])) : null,
    grafoListaFichas(a.fichas));
}

// Relación creada a mano: se puede cambiar el tipo y la nota, o borrarla.
function grafoPanelManual(a) {
  const porId = Object.fromEntries(grafo.datos.nodos.map((x) => [x.id, x]));
  const o = porId[a.origen], d = porId[a.destino];
  grafo.cy.elements().removeClass("atenuado");
  const tipo = grafoCampoTipo(a.tipo, "rel-tipo");
  const nota = h("textarea", { id: "rel-nota", class: "acta-campo acta-nota", maxlength: "1000" });
  nota.value = a.props.nota || "";
  const error = h("div", { class: "error-form", role: "alert" });
  const guardar = async (ev) => {
    ev.preventDefault();
    if (!tipo.leer()) { error.textContent = "Escribe qué relación tienen."; return; }
    try { await api("PATCH", `/api/relaciones/${a.relacion_id}`, { tipo: tipo.leer(), nota: nota.value }); await grafoRecargar(); }
    catch (e) { error.textContent = e.message; }
  };
  const borrar = async () => {
    if (!await confirmar("Borrar la relación", `Se borrará la relación «${a.tipo}» entre «${o ? grafoRotulo(o) : a.origen}» y «${d ? grafoRotulo(d) : a.destino}». Los datos se quedan.`, { boton: "BORRAR" })) return;
    try { await api("DELETE", `/api/relaciones/${a.relacion_id}`); grafoQuitarSeleccion(); grafo.acta = {}; await grafoRecargar(); }
    catch (e) { error.textContent = e.message; }
  };
  grafoPoner(grafo.panel,
    h("form", { class: "acta", onsubmit: guardar },
      h("h2", { class: "acta-titulo" }, "Relación tuya"),
      h("div", { class: "grafo-valor" }, o ? grafoRotulo(o) : a.origen, h("span", { class: "acta-rojo" }, ` ${a.tipo} `), d ? grafoRotulo(d) : a.destino),
      h("div", { class: "acta-ley" }, `Creada ${fecha(a.props.creado)}` + (a.props.editado ? ` · editada ${fecha(a.props.editado)}` : "")),
      h("label", { class: "acta-rotulo", for: "rel-tipo" }, "Qué relación"), tipo.nodos,
      h("label", { class: "acta-rotulo", for: "rel-nota" }, "Por qué"), nota,
      h("button", { class: "acta-sello", type: "submit" }, "GUARDAR CAMBIOS"),
      error,
      h("div", { class: "grafo-acciones" },
        h("button", { class: "boton-texto", type: "button", onclick: borrar }, "Borrar esta relación"),
        h("button", { class: "filtro", type: "button", onclick: () => { grafoQuitarSeleccion(); grafoPanelActa(); } }, "Cerrar"))));
}

function grafoListaFichas(fichas) {
  if (!fichas || !fichas.length) return null;
  return h("div", {},
    h("div", { class: "etiqueta", style: "margin-top:10px" }, `Fichas que lo respaldan (${fichas.length})`),
    h("ul", { class: "grafo-lista" }, fichas.slice(0, 40).map((f) => h("li", { class: f.estado },
      h("button", { class: "boton-texto", type: "button", title: "Ver la ficha", onclick: () => grafoIrFicha(f) },
        `Nº ${num(estado.caso, f.orden)}`), ` ${f.herramienta} · ${grafoCorto(f.titulo, 70)}`,
      f.estado === "valido" ? h("b", { class: "grafo-ok" }, " ✓") : null))));
}

function grafoIrNodo(id) {
  if (!grafo.cy.getElementById(id).length) { grafo.foco = id; grafoRedibujar({ reordenar: true }); }
  grafoSeleccionar(id);
  grafo.cy.animate({ center: { eles: grafo.cy.getElementById(id) } }, { duration: 300 });
}

// Del grafo al caso: se abre la vista de fichas del caso sin pasar por el enrutador.
async function grafoAbrirCaso() {
  const id = estado.caso.id;
  history.pushState(null, "", `#/caso/${id}`);
  clearTimeout(estado.sondeo);
  await abrirCaso(id);
}

async function grafoIrFicha(f) {
  estado.filtro = "todos";
  estado.filtroBusqueda = null;
  estado.ocultas.delete(f.herramienta);
  estado.abiertos.add(f.busqueda_id);
  await grafoAbrirCaso();
  setTimeout(() => {
    const el = document.getElementById(`ficha-${f.id}`);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    el.classList.add("destello");
    setTimeout(() => el.classList.remove("destello"), 2200);
  }, 50);
}

async function grafoBuscar(n, destino) {
  const f = n.fichas[0];
  const valor = n.tipo === "empresa" && n.props.nombre ? n.props.nombre : n.valor;
  const seccion = ["empresa", "dominio"].includes(destino) ? "empresas" : "personas";
  estado.seccion = seccion;
  estado.tipo = destino;
  localStorage.setItem("sabueso.seccion", seccion);
  await grafoAbrirCaso();
  const x = estado.hallazgos.find((y) => y.id === f.id) || { id: f.id };
  seguirPista(x, { tipo: destino, valor });
}

// ---------- pestaña «Grafo» de la cabecera ----------
async function pintarVistaGrafo(id) {
  marcarNav("#nav-grafo");
  const casos = await api("GET", "/api/casos");
  if (!id || !casos.some((c) => c.id === id)) {
    estado.caso = null;
    grafoPoner($("#lateral"), h("div", { class: "etiqueta" }, "Grafo de relaciones"),
      h("p", {}, "Elige un caso para ver cómo se relaciona todo lo que se ha encontrado en él."));
    grafoPoner($("#principal"), h("h1", {}, "Grafo de relaciones"),
      casos.length ? grafoListaCasos(casos, null) : h("div", { class: "vacio" }, "Todavía no hay ningún caso."));
    return;
  }
  estado.caso = await api("GET", `/api/casos/${id}`);
  estado.ultimoCaso = id;
  const c = estado.caso;
  grafoPoner($("#lateral"),
    h("div", { class: "solapa" }, `EXP. Nº ${c.numero}`),
    h("div", { class: "carpeta" },
      h("div", { class: "nombre" }, c.nombre.toUpperCase()),
      h("div", { class: "meta" }, `${c.resumen.busquedas} búsquedas · ${c.resumen.validos} válidos · ${c.resumen.pendientes} pendientes`)),
    h("button", { class: "boton-simple", type: "button", style: "margin-top:12px;width:100%",
      onclick: () => irA(`#/caso/${id}`) }, "ABRIR EL CASO"),
    h("div", { class: "etiqueta", style: "margin:18px 0 6px" }, "Otros casos"),
    grafoListaCasos(casos, id));
  const cont = h("div", { id: "grafo-vista" });
  grafoPoner($("#principal"), h("h1", {}, `Grafo · ${c.nombre}`), cont);
  await pintarGrafo(cont);
  // Mientras haya búsquedas en marcha, el grafo se va completando solo.
  const seguir = () => {
    estado.sondeo = setTimeout(async () => {
      if (!location.hash.startsWith(`#/grafo/${id}`) || !document.getElementById("grafo-vista")) return;
      try {
        estado.caso = await api("GET", `/api/casos/${id}`);
        await pintarGrafo(document.getElementById("grafo-vista"));
      } catch (_) { /* reintenta */ }
      if (estado.caso && (estado.caso.resumen.en_curso || estado.caso.resumen.capturando)) seguir();
    }, 4000);
  };
  if (c.resumen.en_curso) seguir();
}

function grafoListaCasos(casos, actual) {
  return h("div", { class: "grafo-casos" }, casos.filter((c) => c.id !== actual).map((c) =>
    h("button", { class: "grafo-caso", type: "button", onclick: () => irA(`#/grafo/${c.id}`) },
      h("span", { class: "n" }, `EXP. Nº ${c.numero}`), " ", h("b", {}, c.nombre),
      h("span", { class: "muted" }, ` · ${c.resumen.busquedas} búsquedas`))));
}

// PNG del grafo: el lienzo de Cytoscape más las etiquetas de prueba dibujadas encima.
async function grafoExportar() {
  const cy = grafo.cy;
  if (!cy) return;
  const escala = 2, bb = cy.elements().boundingBox();
  const fondo = await new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.src = cy.png({ full: true, scale: escala, bg: grafoCss("--f-papel") }); });
  const lienzo = document.createElement("canvas");
  lienzo.width = fondo.width; lienzo.height = fondo.height;
  const ctx = lienzo.getContext("2d");
  ctx.drawImage(fondo, 0, 0);
  const W = GRAFO_NODO.w, H = GRAFO_NODO.h;
  const recortar = (t, max) => { if (ctx.measureText(t).width <= max) return t; while (t.length > 1 && ctx.measureText(t + "…").width > max) t = t.slice(0, -1); return t + "…"; };
  cy.nodes().forEach((nodo) => {
    const n = grafo.visibles.nodos[nodo.id()];
    if (!n) return;
    const t = grafoTextos(n), p = nodo.position();
    ctx.save();
    ctx.translate((p.x - bb.x1) * escala, (p.y - bb.y1) * escala);
    ctx.scale(escala, escala);
    ctx.rotate(grafoGiro(n.id) * Math.PI / 180);
    ctx.translate(-W / 2, -H / 2);
    ctx.beginPath();
    ctx.moveTo(14, 0); ctx.lineTo(W, 0); ctx.lineTo(W, H); ctx.lineTo(14, H); ctx.lineTo(0, H / 2); ctx.closePath();
    ctx.fillStyle = grafoCss(n.raiz ? "--f-objetivo" : "--f-etiqueta"); ctx.fill();
    ctx.lineWidth = 1.5; ctx.strokeStyle = grafoCss("--f-marco"); ctx.stroke();
    ctx.beginPath(); ctx.arc(12, H / 2, 4, 0, Math.PI * 2); ctx.fillStyle = grafoCss("--f-papel"); ctx.fill(); ctx.stroke();
    ctx.textBaseline = "top";
    ctx.fillStyle = grafoCss("--f-rojo"); ctx.font = "bold 9px 'Courier Prime', monospace"; ctx.fillText(t.num, 22, 5);
    ctx.fillStyle = grafoCss(n.raiz ? "--f-objetivo-suave" : "--f-etiqueta-suave"); ctx.font = "9px 'Courier Prime', monospace"; ctx.fillText(t.tipo.toUpperCase(), 22, 16);
    ctx.fillStyle = grafoCss(n.raiz ? "--f-objetivo-tinta" : "--f-etiqueta-tinta"); ctx.font = `${n.raiz ? "bold " : ""}11.5px 'Courier Prime', monospace`;
    ctx.fillText(recortar(t.valor, W - 28), 22, 28);
    ctx.restore();
  });
  lienzo.toBlob((png) => {
    const a = h("a", { href: URL.createObjectURL(png), download: `sabueso-${estado.caso.numero}-grafo.png` });
    document.body.append(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }, "image/png");
}

// El rotulador se dibuja en el lienzo: en cuanto carga la letra, se repinta.
if (document.fonts) document.fonts.load("14px 'Permanent Marker'").then(() => { if (grafo.cy) grafo.cy.style(grafoEstilo()); }).catch(() => {});

// Al cambiar entre modo claro y oscuro, el lienzo coge los colores nuevos.
new MutationObserver(() => { if (grafo.cy) grafo.cy.style(grafoEstilo()); })
  .observe(document.documentElement, { attributes: true, attributeFilter: ["data-tema"] });
