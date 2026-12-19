// Asistente ccpgpt para los anexos de Mercado Público.
// Marca los documentos, destaca el campo del código y el botón de descarga, y hace que Enter
// use «Descargar seleccionados» en vez del primer «Ver». El código de la imagen lo escribe
// la persona: este script no lee la imagen ni rellena el campo.
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  const ENVIADO = "ccpgpt-envio";

  function panel(titulo, pasos, nota, extra = []) {
    let p = $("#ccpgpt-panel");
    if (!p) {
      p = document.createElement("aside");
      p.id = "ccpgpt-panel";
      p.setAttribute("role", "status");
      document.body.appendChild(p);
    }
    p.innerHTML = "";
    const h = document.createElement("header");
    h.innerHTML = '<span class="ccpgpt-logo">ccpgpt</span>';
    const cerrar = document.createElement("button");
    cerrar.type = "button";
    cerrar.className = "ccpgpt-cerrar";
    cerrar.setAttribute("aria-label", "Cerrar el asistente");
    cerrar.textContent = "×";
    cerrar.addEventListener("click", () => p.remove());
    h.appendChild(cerrar);
    const t = document.createElement("h2");
    t.textContent = titulo;
    const ol = document.createElement("ol");
    for (const { texto, estado } of pasos) {
      const li = document.createElement("li");
      li.className = `ccpgpt-${estado}`;         // hecho | actual | pendiente
      li.textContent = texto;
      ol.appendChild(li);
    }
    p.append(h, t, ol);
    if (nota) {
      const n = document.createElement("p");
      n.className = "ccpgpt-nota";
      n.textContent = nota;
      p.appendChild(n);
    }
    p.append(...extra);
  }

  // --- Qué archivos bajar: mismas reglas que el extractor (reglas.js) ----------------------
  const R = globalThis.CCPGPT_REGLAS;
  const plano = (s) => (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toUpperCase()
    .replace(/[^A-Z0-9]+/g, " ").trim().replace(/\s+/g, " ");
  const tallo = (n) => n.replace(/\.[^.]+$/, "");
  const ext = (n) => (n.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  const ROMANOS = { I: 1, II: 2, III: 3, IV: 4, V: 5, VI: 6, VII: 7, VIII: 8, IX: 9, X: 10 };
  const numero = (t) => (/^\d+$/.test(t) ? Number(t) : ROMANOS[t] ?? null);

  function clasificar(nombre, descripcion, kb) {
    const a = { nombre, kb, categoria: "otro", texto: "Otros documentos", prioridad: 3, orden: 99, descartado: null, grupo: null, parte: null, partido: false };
    // «Anexo Técnico» o «Anexos Administrativos de Adquisición» no dicen qué es: solo cuenta el nombre
    const util = new RegExp(R.descripcion_generica).test(plano(descripcion)) ? "" : descripcion;
    const texto = plano(`${tallo(nombre)} ${util}`);
    const c = R.categorias.find((x) => new RegExp(x.patron).test(texto));
    if (c) Object.assign(a, { categoria: c.id, texto: c.texto, prioridad: c.prioridad, orden: c.orden });
    if (R.descartar.extensiones.includes(ext(nombre)) || (a.prioridad > 1 && new RegExp(R.descartar.patron).test(texto))) {
      Object.assign(a, { descartado: R.descartar.motivo, prioridad: 9 });
    }
    const crudo = nombre.toUpperCase();
    const m = crudo.match(new RegExp(R.partes.archivo_partido));
    if (m) {
      Object.assign(a, { partido: true, grupo: plano(crudo.slice(0, m.index)), parte: Number((m[1].match(/\d+/) || [0])[0]) });
    } else {
      const base = plano(tallo(nombre));
      const p = base.match(new RegExp(R.partes.texto));
      if (p) {
        const f = p[0].split(" ");
        a.grupo = base.replace(p[0], " ").trim().replace(/\s+/g, " ");
        a.parte = /^\d+$/.test(f[0]) ? Number(f[0]) : numero(f[1]);
      }
    }
    return a;
  }

  function unirPartidos(lista) {
    const partidos = new Map(lista.filter((a) => a.partido).map((a) => [a.grupo, a]));
    for (const a of lista) {
      const g = plano(tallo(a.nombre));
      if (!a.partido && [".zip", ".rar"].includes(ext(a.nombre)) && partidos.has(g)) {
        a.partido = true; a.grupo = g;
        a.parte = Math.max(0, ...lista.filter((x) => x.grupo === g && x !== a).map((x) => x.parte || 0)) + 1;
        a.prioridad = Math.min(a.prioridad, partidos.get(g).prioridad);
      }
    }
    return lista;
  }

  /** Tandas que caben en el límite, lo esencial primero; cada archivo entra en la primera donde cabe. */
  function tandas(lista) {
    const limite = R.limite_kb - R.margen_kb;
    const utiles = unirPartidos(lista).filter((a) => !a.descartado);
    // dentro de una prioridad: bases, EETT, itemizado, aclaraciones…; el más liviano primero. Las partes
    // de un documento se ordenan como un todo (su mejor parte y su peso total) para que vayan seguidas.
    const pg = new Map();
    for (const a of utiles) {
      if (!a.grupo) continue;
      const [p, o, kb] = pg.get(a.grupo) ?? [9, 99, 0];
      pg.set(a.grupo, [Math.min(p, a.prioridad), Math.min(o, a.orden), kb + (a.kb || 0)]);
    }
    const clave = (a) => [...(a.grupo ? pg.get(a.grupo) : [a.prioridad, a.orden, a.kb || 0]), a.grupo || a.nombre, a.parte || 0];
    utiles.sort((x, y) => {
      const a = clave(x), b = clave(y);
      for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
      return 0;
    });
    const salida = [], usado = [], grandes = [], sinTamano = [];
    for (const a of utiles) {
      if (a.kb == null) { sinTamano.push(a); continue; }
      if (a.kb > limite) { grandes.push(a); continue; }
      let i = usado.findIndex((u) => u + a.kb <= limite);
      if (i < 0) { salida.push([]); usado.push(0); i = salida.length - 1; }
      salida[i].push(a); usado[i] += a.kb;
    }
    return { salida, usado, grandes, sinTamano, descartados: lista.filter((a) => a.descartado) };
  }

  /** Tamaño en KB desde «1.234 Kb», «1,5 MB», «980 bytes». */
  function aKb(texto) {
    const m = (texto || "").trim().match(/^([\d.,]+)\s*(kb|kbytes|mb|bytes?|b)$/i);
    if (!m) return null;
    let n = m[1];
    if (n.includes(".") && n.includes(",")) n = n.replace(/\./g, "").replace(",", ".");
    else if (n.includes(",")) n = n.replace(",", ".");
    else if (/\.\d{3}$/.test(n)) n = n.replace(/\./g, "");
    const v = Number(n), u = m[2].toLowerCase();
    return u.startsWith("m") ? v * 1024 : u.startsWith("k") ? v : v / 1024;
  }

  /** Nombre, descripción y tamaño de la fila de un archivo: se reconocen por su forma, no por la columna. */
  function leerFila(chk) {
    const tr = chk.closest ? chk.closest("tr") : null;
    const celdas = tr ? [...tr.cells].map((c) => (c.innerText || c.textContent || "").trim()).filter(Boolean) : [];
    let kb = null, nombre = "";
    const resto = [];
    for (const t of celdas) {
      if (kb == null && aKb(t) != null) kb = aKb(t);
      else if (!nombre && /\.[a-z0-9]{2,5}$/i.test(t)) nombre = t;
      else if (!/^(ver|descargar)$/i.test(t) && !/^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}/.test(t)) resto.push(t);
    }
    if (!nombre) nombre = resto.shift() || chk.id || "documento";
    // columnas Tipo y Descripción: sirve la que dice algo concreto («Especificaciones Tecnicas»)
    const descripcion = resto.filter((t) => !new RegExp(R.descripcion_generica).test(plano(t))).join(" ");
    return { chk, ...clasificar(nombre, descripcion, kb) };
  }

  const mb = (kb) => `${(kb / 1024).toFixed(1).replace(".", ",")} MB`;

  // --- Ficha de la licitación: señalar dónde están los documentos -----------------------
  // Las ramas se separan por la ruta: una ficha sin ícono de anexos no es la página de anexos.
  if (!location.pathname.includes("/Attachment/")) {
    const iconoAnexos = $("#imgAdjuntos");
    const activo = iconoAnexos && !iconoAnexos.disabled && iconoAnexos.getAttribute("disabled") === null;
    if (activo) {
      iconoAnexos.classList.add("ccpgpt-destacado");
      panel("Documentos de la licitación", [
        { texto: "Haz clic en el ícono destacado para ver los documentos.", estado: "actual" },
      ]);
    } else if (/DetailsAcquisition/i.test(location.pathname)) {
      panel("Esta licitación no tiene documentos adjuntos", [
        { texto: "Mercado Público no publica anexos para esta licitación (el ícono está desactivado).",
          estado: "actual" },
      ]);
    }
    return;
  }

  // --- Listado de anexos ------------------------------------------------------------------
  const filas = $$('input[type=checkbox][id^="DWNL_grdId_"][id$="_chk"]');
  const todos = $("#DWNL_ctl03");
  const campo = $('input[type=text][name="DWNL$ctl10"]');
  const boton = $$('input[type=submit]').find((b) => /descargar/i.test(b.value));
  if (!filas.length || !campo || !boton) {
    panel("No reconozco esta página", [
      { texto: "Mercado Público cambió la página. Descarga los documentos a mano con «Ver».",
        estado: "actual" },
    ]);
    return;
  }

  // 1. Marcar solo lo que sirve, en tandas que caben en el límite de descarga.
  // Lo ya bajado se recuerda solo en esta pestaña: al abrir el listado de nuevo se parte de cero.
  const CLAVE_HECHAS = `ccpgpt:hechas:${location.search}`;
  const hechas = new Set(JSON.parse(sessionStorage.getItem(CLAVE_HECHAS) || "[]"));
  const archivos = filas.map(leerFila);
  const pendientes = archivos.filter((a) => !hechas.has(a.nombre));
  const plan = tandas(pendientes);
  function hechasTandas() { return Number(sessionStorage.getItem(`${CLAVE_HECHAS}:n`) || 0); }
  const totalTandas = plan.salida.length + hechasTandas();
  const actual = plan.salida[0] || [];
  const marcar = (c, si) => { if (c.checked !== si) c.click(); };
  if (todos && todos.checked) todos.click();
  // sin tamaños legibles no se puede repartir: se marca lo esencial y se avisa
  const sinTamanos = archivos.every((a) => a.kb == null);
  const elegidos = new Set(sinTamanos ? pendientes.filter((a) => a.prioridad === 1).map((a) => a.chk) : actual.map((a) => a.chk));
  archivos.forEach((a) => marcar(a.chk, elegidos.has(a.chk)));

  const reintento = sessionStorage.getItem(ENVIADO) === "1";
  // si la página se recargó tras enviar (código errado), la tanda sigue pendiente; si no se recargó, la
  // descarga partió y se puede pasar a la siguiente
  let descargada = false;
  sessionStorage.removeItem(ENVIADO);

  // 2. Destacar el campo y dejar el cursor ahí.
  campo.classList.add("ccpgpt-destacado");
  campo.setAttribute("placeholder", "Escribe aquí las letras");
  campo.setAttribute("autocomplete", "off");
  campo.focus();
  boton.classList.add("ccpgpt-boton");

  function lista(titulo, items) {
    const d = document.createElement("details");
    const s = document.createElement("summary");
    s.textContent = titulo;
    const ul = document.createElement("ul");
    for (const t of items) {
      const li = document.createElement("li");
      li.textContent = t;
      ul.appendChild(li);
    }
    d.append(s, ul);
    return d;
  }

  function detalle() {
    const extra = [];
    const marcados = archivos.filter((a) => a.chk.checked);
    if (marcados.length) {
      const d = lista(`Marcados ahora (${marcados.length})`, marcados.map((a) => `${a.texto}: ${a.nombre}${a.kb != null ? ` · ${mb(a.kb)}` : ""}`));
      d.open = true;
      extra.push(d);
    }
    const despues = plan.salida.slice(1).flat();
    if (despues.length) extra.push(lista(`En las próximas tandas (${despues.length})`, despues.map((a) => a.nombre)));
    if (plan.grandes.length) extra.push(lista(`Muy pesados para descargar juntos: bájalos con «Ver» (${plan.grandes.length})`,
      plan.grandes.map((a) => `${a.nombre} · ${mb(a.kb)}`)));
    if (plan.descartados.length) extra.push(lista(`No se bajan: fotos, videos o CAD (${plan.descartados.length})`, plan.descartados.map((a) => a.nombre)));
    // pasar a la siguiente tanda solo después de pulsar «Descargar seleccionados» en esta
    if (descargada && plan.salida.length > 1) {
      const sig = document.createElement("button");
      sig.type = "button";
      sig.className = "ccpgpt-siguiente";
      sig.textContent = "Ya bajó esta tanda: marcar la siguiente";
      sig.addEventListener("click", () => {
        actual.forEach((a) => hechas.add(a.nombre));
        sessionStorage.removeItem(ENVIADO);
        sessionStorage.setItem(CLAVE_HECHAS, JSON.stringify([...hechas]));
        sessionStorage.setItem(`${CLAVE_HECHAS}:n`, String(hechasTandas() + 1));
        location.reload();
      });
      extra.push(sig);
    }
    if (hechas.size) {
      const reiniciar = document.createElement("button");
      reiniciar.type = "button";
      reiniciar.className = "ccpgpt-reiniciar";
      reiniciar.textContent = "Empezar de nuevo";
      reiniciar.addEventListener("click", () => {
        sessionStorage.removeItem(CLAVE_HECHAS);
        sessionStorage.removeItem(`${CLAVE_HECHAS}:n`);
        location.reload();
      });
      extra.push(reiniciar);
    }
    return extra;
  }

  function nota(reintentoNota) {
    const marcados = archivos.filter((a) => a.chk.checked);
    const kb = marcados.reduce((s, a) => s + (a.kb || 0), 0);
    if (kb > R.limite_kb) return `Marcaste ${mb(kb)}: Mercado Público baja hasta ${mb(R.limite_kb)} por vez. Desmarca algo o la descarga fallará.`;
    if (reintentoNota) return "Si la descarga no empezó, las letras no coincidían: el sitio puso una imagen nueva. Escríbelas otra vez.";
    if (sinTamanos) return "No pude leer el tamaño de los archivos: marqué solo lo esencial (bases, EETT, itemizado y aclaraciones).";
    if (!plan.salida.length && hechas.size) return "Si te falta algo, pulsa «Empezar de nuevo» o márcalo a mano.";
    return `Marqué ${marcados.length} de ${archivos.length} documentos (${mb(kb)}). Cuando termine la descarga, el sistema los toma solo.`;
  }

  function titulo() {
    if (!plan.salida.length) return hechas.size ? "Ya bajaste todas las tandas" : "Nada que bajar";
    const n = hechasTandas() + 1;
    return totalTandas > 1 ? `Tanda ${n} de ${totalTandas}` : `Bajar ${archivos.filter((a) => a.chk.checked).length} documentos`;
  }

  function refrescar() {
    const listo = campo.value.trim().length >= 4;
    const marcados = archivos.filter((a) => a.chk.checked).length;
    boton.classList.toggle("ccpgpt-latido", listo);
    panel(titulo(), [
      { texto: marcados ? `${marcados} documentos marcados` : "Marca los documentos que quieres bajar", estado: marcados ? "hecho" : "actual" },
      { texto: "Escribe las letras de la imagen en el cuadro destacado", estado: listo ? "hecho" : "actual" },
      { texto: "Pulsa «Descargar seleccionados» (o Enter)", estado: listo ? "actual" : "pendiente" },
    ], nota(reintento), detalle());
  }
  campo.addEventListener("input", refrescar);
  archivos.forEach((a) => a.chk.addEventListener("change", refrescar));

  // 3. Enter descarga lo marcado en vez de bajar el primer documento.
  campo.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      // Con el campo vacío, enviar haría que el sitio cambie la imagen: no se envía (A10-20).
      if (!campo.value.trim()) {
        campo.focus();
        refrescar();
        return;
      }
      boton.click();
    }
  });
  boton.addEventListener("click", () => {
    sessionStorage.setItem(ENVIADO, "1");
    descargada = true;
    const marcados = archivos.filter((a) => a.chk.checked).length;
    panel("Descargando…", [
      { texto: `${marcados} documentos marcados`, estado: "hecho" },
      { texto: "Letras escritas", estado: "hecho" },
      { texto: "Descarga en curso: revisa la barra de descargas de Chrome", estado: "actual" },
    ], plan.salida.length > 1
      ? "Cuando termine, pulsa «Ya bajó esta tanda» para marcar la siguiente: te pedirá otro código."
      : "El sistema toma los archivos de tu carpeta Descargas. Puedes cerrar esta pestaña al terminar.", detalle());
  });
  refrescar();
})();
