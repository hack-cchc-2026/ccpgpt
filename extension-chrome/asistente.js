// Asistente ccpgpt para los anexos de Mercado Público.
// Marca los documentos, destaca el campo del código y el botón de descarga, y hace que Enter
// use «Descargar seleccionados» en vez del primer «Ver». El código de la imagen lo escribe
// la persona: este script no lee la imagen ni rellena el campo.
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  const ENVIADO = "ccpgpt-envio";

  function panel(titulo, pasos, nota) {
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
  }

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

  // 1. Marcar todos (con un clic, para que corra la lógica propia del sitio).
  if (todos && !todos.checked) todos.click();
  filas.forEach((c) => { if (!c.checked) c.click(); });

  const reintento = sessionStorage.getItem(ENVIADO) === "1";
  sessionStorage.removeItem(ENVIADO);

  // 2. Destacar el campo y dejar el cursor ahí.
  campo.classList.add("ccpgpt-destacado");
  campo.setAttribute("placeholder", "Escribe aquí las letras");
  campo.setAttribute("autocomplete", "off");
  campo.focus();
  boton.classList.add("ccpgpt-boton");

  function refrescar() {
    const listo = campo.value.trim().length >= 4;
    boton.classList.toggle("ccpgpt-latido", listo);
    panel(`Bajar ${filas.length} documentos`, [
      { texto: `${filas.length} documentos marcados`, estado: "hecho" },
      { texto: "Escribe las letras de la imagen en el cuadro destacado", estado: listo ? "hecho" : "actual" },
      { texto: "Pulsa «Descargar seleccionados» (o Enter)", estado: listo ? "actual" : "pendiente" },
    ], reintento
      ? "Si la descarga no empezó, las letras no coincidían: el sitio puso una imagen nueva. Escríbelas otra vez."
      : "Cuando termine la descarga, el sistema toma los archivos solo.");
  }
  campo.addEventListener("input", refrescar);

  // 3. Enter descarga todo en vez de bajar el primer documento.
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
    panel("Descargando…", [
      { texto: `${filas.length} documentos marcados`, estado: "hecho" },
      { texto: "Letras escritas", estado: "hecho" },
      { texto: "Descarga en curso: revisa la barra de descargas de Chrome", estado: "actual" },
    ], "El sistema toma los archivos de tu carpeta Descargas. Puedes cerrar esta pestaña al terminar.");
  });
  refrescar();
})();
