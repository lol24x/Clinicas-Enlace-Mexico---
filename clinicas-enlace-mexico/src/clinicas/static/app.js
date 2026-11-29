// Interfaz del prototipo funcional. Sin dependencias externas.
"use strict";
const app = document.getElementById("app");
const S = { yo: null, clinicas: [], vista: "pacientes", pac: null, resultados: [], cita: null };
const ESTADO = { PROGRAMADA: "Programada", LLEGO: "Llegó", EN_ATENCION: "En atención", FINALIZADA: "Finalizada",
  CANCELADA: "Cancelada", NO_ASISTIO: "No asistió", TRASLADADA: "Trasladada" };
const TIPO = { PRIMERA_VEZ: "Primera vez", SEGUIMIENTO: "Seguimiento" };

const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const tag = (e) => `<span class="tag ${esc(e)}">${esc(ESTADO[e] || e)}</span>`;
const fechaLarga = (f) => new Date(f + "T12:00:00").toLocaleDateString("es-MX", { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" });
function proximoJueves() { const d = new Date(); d.setDate(d.getDate() + 1); while (d.getDay() !== 4) d.setDate(d.getDate() + 1); return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"); }
const clinica = (id) => S.clinicas.find((c) => c.id === id) || { nombre: id, ciudad: "", zona: "" };
const nombrePac = (p) => [p.nombres, p.primer_apellido, p.segundo_apellido].filter(Boolean).join(" ");

async function api(ruta, datos) {
  const r = await fetch(ruta, datos === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(datos) });
  const j = await r.json();
  if (!r.ok) { const e = new Error(j.mensaje); e.info = j; throw e; }
  return j;
}

// ---------------------------------------------------------------- sesión
async function arrancar() {
  try { S.yo = await api("/api/sesion"); S.clinicas = await api("/api/clinicas"); entrar(); }
  catch { pintarLogin(); }
}
function pintarLogin(msg) {
  document.getElementById("menu").hidden = true; document.getElementById("quien").innerHTML = "";
  app.innerHTML = `<form class="card login" id="f">
    <h1>Iniciar sesión</h1><p class="sub">Usuarios ficticios: recepcion.a1, recepcion.b2, dr.perez, dra.ruiz, coordinacion · contraseña demo1234</p>
    ${msg ? `<div class="alerta err">${esc(msg)}</div>` : ""}
    <label>Usuario<input name="usuario" autocomplete="username" required value="recepcion.a1"></label>
    <label>Contraseña<input name="password" type="password" autocomplete="current-password" required></label>
    <button class="btn">Entrar</button></form>`;
  document.getElementById("f").onsubmit = async (ev) => {
    ev.preventDefault(); const f = new FormData(ev.target);
    try { S.yo = await api("/api/sesion", { usuario: f.get("usuario"), password: f.get("password") }); S.clinicas = await api("/api/clinicas"); entrar(); }
    catch (e) { pintarLogin(e.message); }
  };
}
function entrar() {
  const menu = document.getElementById("menu"); menu.hidden = false;
  const rol = S.yo.rol;
  menu.querySelector('[data-vista="pacientes"]').hidden = rol !== "RECEPCION";
  menu.querySelector('[data-vista="agenda"]').hidden = rol === "COORDINACION";
  menu.querySelector('[data-vista="indicadores"]').hidden = rol !== "COORDINACION";
  menu.querySelectorAll("button").forEach((b) => (b.onclick = () => ir(b.dataset.vista)));
  document.getElementById("quien").innerHTML = `<span><b>${esc(S.yo.usuario)}</b> · ${esc(S.yo.clinica_nombre)}</span><button id="salir">Salir</button>`;
  document.getElementById("salir").onclick = async () => { await api("/api/sesion/salir", {}); S.yo = null; pintarLogin(); };
  ir(rol === "RECEPCION" ? "pacientes" : rol === "COORDINACION" ? "indicadores" : "agenda");
}
function ir(v) {
  S.vista = v;
  document.querySelectorAll("#menu button").forEach((b) => b.classList.toggle("activo", b.dataset.vista === v));
  ({ pacientes: vistaPacientes, agenda: vistaAgenda, indicadores: vistaIndicadores })[v]();
}

// ---------------------------------------------------------------- Tarea 1: encontrar o registrar al paciente
function vistaPacientes(msg) {
  app.innerHTML = `${msg || ""}<section class="card"><div><h1>Encontrar al paciente</h1>
    <p class="sub">Búsqueda en toda la red. Solo se muestran datos de identificación y contacto.</p></div>
    <form class="fila" id="fb"><label style="flex:1">Nombre, ID, CURP o teléfono<input name="q" id="q" required minlength="3"></label>
    <button class="btn">Buscar</button><button type="button" class="btn2" id="nuevo">Registrar paciente</button></form>
    <div id="res"></div></section><div id="detalle"></div>`;
  document.getElementById("fb").onsubmit = async (ev) => { ev.preventDefault(); buscar(document.getElementById("q").value); };
  document.getElementById("nuevo").onclick = formRegistro;
  if (S.resultados.length) pintarResultados();
  if (S.pac) pintarDetalle();
}
async function buscar(q) {
  try { S.resultados = await api("/api/pacientes?q=" + encodeURIComponent(q)); S.pac = null; pintarResultados(); document.getElementById("detalle").innerHTML = ""; }
  catch (e) { document.getElementById("res").innerHTML = `<div class="alerta err">${esc(e.message)}</div>`; }
}
function pintarResultados() {
  const r = S.resultados, el = document.getElementById("res");
  if (!r.length) { el.innerHTML = `<div class="alerta warn">Sin resultados en la red. Puede registrar al paciente.</div>`; return; }
  const iguales = new Set(r.map(nombrePac)).size < r.length;
  el.innerHTML = (iguales ? `<div class="alerta warn"><b>Hay posibles coincidencias.</b> Confirme con el paciente su fecha de nacimiento y teléfono antes de elegir.</div>` : "") +
    `<div class="grid">${r.map((p, i) => `<div class="pac ${S.pac && S.pac.id === p.id ? "sel" : ""}">
      <b>${esc(nombrePac(p))}</b><span class="muted">${esc(p.id)}</span>
      <span>Nacimiento: <b>${esc(p.fecha_nacimiento)}</b></span><span>Teléfono: ${esc(p.telefono)}</span>
      <span>CURP: ${esc(p.curp || "Sin CURP registrada")}</span><span>Clínica de origen: ${esc(clinica(p.clinica_origen).nombre)} · ${esc(clinica(p.clinica_origen).ciudad)}</span>
      <button class="${S.pac && S.pac.id === p.id ? "btn" : "btn2"}" data-i="${i}">${S.pac && S.pac.id === p.id ? "Paciente seleccionado" : "Es esta persona"}</button></div>`).join("")}</div>`;
  el.querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => { S.pac = r[b.dataset.i]; pintarResultados(); pintarDetalle(); }));
}
async function pintarDetalle() {
  const citas = await api(`/api/pacientes/${S.pac.id}/citas`);
  const d = document.getElementById("detalle");
  d.innerHTML = `<section class="card"><div class="fila" style="justify-content:space-between"><h2>Citas de ${esc(nombrePac(S.pac))} en ${esc(S.yo.clinica_nombre)}</h2>
    <button class="btn2" id="nc">Nueva cita</button></div>
    ${citas.length ? `<table><tr><th>Folio</th><th>Fecha y hora local</th><th>Profesional</th><th>Tipo</th><th>Estado</th><th></th></tr>
    ${citas.map((c, i) => `<tr><td>${esc(c.folio)}</td><td>${esc(fechaLarga(c.fecha))} · ${esc(c.hora)}</td><td>${esc(c.profesional_nombre)}</td><td>${esc(TIPO[c.tipo])}</td>
    <td>${tag(c.estado)}${c.cita_destino ? `<br><span class="muted">a ${esc(c.cita_destino)}</span>` : ""}</td>
    <td>${c.estado === "PROGRAMADA" ? `<button class="btn" data-t="${i}">Trasladar a otra clínica</button>` : ""}</td></tr>`).join("")}</table>`
    : `<p class="sub">Sin citas en esta clínica.</p>`}</section>`;
  d.querySelectorAll("[data-t]").forEach((b) => (b.onclick = () => vistaTraslado(citas[b.dataset.t])));
  document.getElementById("nc").onclick = () => vistaNuevaCita(S.pac);
}
function formRegistro(err, campos = [], datos = {}) {
  const v = (k) => esc(datos[k] || "");
  const m = (k) => (campos.includes(k) ? ' style="border:2px solid #E2614B"' : "");
  document.getElementById("detalle").innerHTML = `<form class="card" id="fr"><h2>Registrar paciente</h2>${err || ""}
    <div class="grid"><label>Nombre(s) *<input name="nombres" value="${v("nombres")}"${m("nombres")}></label>
    <label>Primer apellido *<input name="primer_apellido" value="${v("primer_apellido")}"${m("primer_apellido")}></label>
    <label>Segundo apellido<input name="segundo_apellido" value="${v("segundo_apellido")}"></label>
    <label>Fecha de nacimiento *<input type="date" name="fecha_nacimiento" value="${v("fecha_nacimiento")}"${m("fecha_nacimiento")}></label>
    <label>Teléfono (10 dígitos) *<input name="telefono" inputmode="numeric" value="${v("telefono")}"${m("telefono")}></label>
    <label>CURP<input name="curp" value="${v("curp")}"${m("curp")}></label></div>
    <div class="fila"><button class="btn">Guardar</button></div></form>`;
  document.getElementById("fr").onsubmit = (ev) => { ev.preventDefault(); guardarPaciente(Object.fromEntries(new FormData(ev.target))); };
}
async function guardarPaciente(datos, decision, candidato) {
  try {
    const r = await api("/api/pacientes", { ...datos, decision, candidato });
    S.resultados = await api("/api/pacientes?q=" + encodeURIComponent(r.id)); S.pac = S.resultados[0];
    vistaPacientes(`<div class="alerta ok">${r.nuevo ? "Paciente registrado con ID " : "Se usará el registro existente "}<b>${esc(r.id)}</b>.</div>`);
  } catch (e) {
    const i = e.info || {};
    if (i.error === "DUPLICADO") {
      document.getElementById("detalle").innerHTML = `<section class="card"><div class="alerta warn"><b>Posible duplicado (RN-003).</b> Ya existe en la red un paciente con el mismo nombre y fecha de nacimiento. Revise con el paciente antes de continuar.</div>
        ${i.candidatos.map((p) => `<div class="pac"><b>${esc(nombrePac(p))}</b><span>${esc(p.id)} · ${esc(p.fecha_nacimiento)} · Tel. ${esc(p.telefono)} · ${esc(clinica(p.clinica_origen).nombre)}</span>
        <button class="btn" data-m="${esc(p.id)}">Es la misma persona</button></div>`).join("")}
        <button class="btn2" id="otra">Es otra persona: registrar</button></section>`;
      document.querySelectorAll("[data-m]").forEach((b) => (b.onclick = () => guardarPaciente(datos, "MISMA", b.dataset.m)));
      document.getElementById("otra").onclick = () => guardarPaciente(datos, "OTRA");
    } else if (i.error === "ERR-004") {
      formRegistro(`<div class="alerta err">${esc(e.message)}: ${esc(i.existente.id)} · ${esc(nombrePac(i.existente))}. No se creó un segundo registro.</div>`, ["curp"], datos);
    } else {
      formRegistro(`<div class="alerta err">${esc(e.message)}</div>`, i.campos || [], datos);
    }
  }
}

// ---------------------------------------------------------------- Tarea 2: nueva cita en la propia clínica
async function vistaNuevaCita(p, fecha = proximoJueves(), tipo = "SEGUIMIENTO", aviso = "") {
  const h = await api(`/api/horarios?clinica=${S.yo.clinica}&fecha=${fecha}&tipo=${tipo}`);
  app.innerHTML = `<section class="card"><div><h1>Nueva cita · ${esc(nombrePac(p))}</h1><p class="sub">${esc(S.yo.clinica_nombre)} · solo horarios dentro de la disponibilidad y sin traslapes</p></div>${aviso}
    <div class="fila"><label>Fecha<input type="date" id="fe" value="${esc(fecha)}"></label>
    <label>Tipo<select id="ti"><option value="SEGUIMIENTO">Seguimiento (${30} min)</option><option value="PRIMERA_VEZ">Primera vez (60 min)</option></select></label>
    <button class="btn2" id="vol">Volver</button></div>
    <div class="slots">${h.horarios.map((s, i) => `<button class="slot" data-i="${i}"><strong>${esc(s.hora)}</strong>${esc(s.profesional_nombre)}</button>`).join("") || '<p class="sub">Sin horarios libres ese día.</p>'}</div></section>`;
  document.getElementById("ti").value = tipo;
  document.getElementById("fe").onchange = (e) => vistaNuevaCita(p, e.target.value, tipo);
  document.getElementById("ti").onchange = (e) => vistaNuevaCita(p, fecha, e.target.value);
  document.getElementById("vol").onclick = () => ir("pacientes");
  app.querySelectorAll("[data-i]").forEach((b) => (b.onclick = async () => {
    const s = h.horarios[b.dataset.i];
    try { const r = await api("/api/citas", { paciente: p.id, profesional: s.profesional, fecha, hora: s.hora, tipo });
      S.pac = p; vistaPacientes(`<div class="alerta ok">Cita ${esc(r.folio)} creada: ${esc(fechaLarga(fecha))} a las ${esc(s.hora)} con ${esc(s.profesional_nombre)}.</div>`);
    } catch (e) { vistaNuevaCita(p, fecha, tipo, `<div class="alerta err">${esc(e.message)}</div>`); }
  }));
}

// ---------------------------------------------------------------- Tarea 3: trasladar a otra clínica
async function vistaTraslado(cita, destino, fecha = cita.fecha, error = null, alternativas = null) {
  const otras = S.clinicas.filter((c) => c.id !== S.yo.clinica);
  destino = destino || otras[0].id;
  const h = await api(`/api/horarios?clinica=${destino}&fecha=${fecha}&tipo=${cita.tipo}`);
  const dest = clinica(destino), lista = alternativas || h.horarios;
  app.innerHTML = `<section class="card"><div><h1>Consultar un horario en otra clínica</h1>
    <p class="sub">Cita ${esc(cita.folio)} · ${esc(nombrePac(S.pac))}. Se muestran solo horarios libres, sin datos de otros pacientes.</p></div>
    ${error ? `<div class="alerta err" role="alert"><b>${esc(error)}</b><br>Elija otro horario libre.</div>` : ""}
    <div class="fila"><label>Clínica de destino<select id="cd">${otras.map((c) => `<option value="${c.id}" ${c.id === destino ? "selected" : ""}>${esc(c.nombre)} · ${esc(c.ciudad)} (${esc(c.zona)})</option>`).join("")}</select></label>
    <label>Fecha<input type="date" id="fe" value="${esc(fecha)}"></label><button class="btn2" id="vol">Volver</button></div>
    <div class="alerta ok">Horas en la hora local de ${esc(dest.ciudad)} (${esc(dest.zona)}).${h.diferencia_horas ? ` Va ${Math.abs(h.diferencia_horas)} h ${h.diferencia_horas < 0 ? "adelante" : "atrás"} de su clínica.` : " Misma hora que su clínica."}</div>
    <div class="slots">${lista.map((s, i) => `<button class="slot" data-i="${i}"><strong>${esc(s.hora)}</strong>${esc(s.profesional_nombre)}<br><small>${esc(s.hora_en_mi_clinica)} en su clínica</small></button>`).join("") || '<p class="sub">Sin horarios libres ese día.</p>'}</div></section>`;
  document.getElementById("cd").onchange = (e) => vistaTraslado(cita, e.target.value, fecha);
  document.getElementById("fe").onchange = (e) => vistaTraslado(cita, destino, e.target.value);
  document.getElementById("vol").onclick = () => ir("pacientes");
  app.querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => confirmarTraslado(cita, dest, fecha, lista[b.dataset.i])));
}
function confirmarTraslado(cita, dest, fecha, s, msg = "") {
  const orig = clinica(cita.clinica);
  app.innerHTML = `<section class="card"><h1>Confirmar traslado</h1>${msg}<div class="lado">
    <div class="card"><span class="muted">CITA ORIGINAL · SIGUE VIGENTE HASTA CONFIRMAR</span><h2>${esc(orig.nombre)} · ${esc(orig.ciudad)}</h2>
      <span>${esc(fechaLarga(cita.fecha))} · ${esc(cita.hora)} (${esc(orig.zona)})</span><span class="muted">${esc(cita.folio)} · ${esc(cita.profesional_nombre)} · ${esc(TIPO[cita.tipo])}</span><span>${tag(cita.estado)}</span></div>
    <div class="card destino"><span class="muted">NUEVA CITA · EL PACIENTE DEBE PRESENTARSE EN</span><h2>${esc(dest.nombre)} · ${esc(dest.ciudad)}</h2>
      <span>${esc(dest.direccion)}</span><span class="grande">${esc(fechaLarga(fecha))} · ${esc(s.hora)}</span>
      <b>Hora local de ${esc(dest.ciudad)} (${esc(dest.zona)})</b><span class="muted">${esc(s.hora_en_mi_clinica)} en su clínica · ${esc(s.profesional_nombre)}</span></div></div>
    <label>Motivo del traslado (obligatorio)<textarea id="mo" maxlength="200"></textarea></label>
    <div class="fila"><button class="btn" id="ok">Confirmar traslado</button><button class="btn2" id="otro">Elegir otro horario</button></div></section>`;
  document.getElementById("otro").onclick = () => vistaTraslado(cita, dest.id, fecha);
  document.getElementById("ok").onclick = async () => {
    try {
      const r = await api(`/api/citas/${cita.folio}/trasladar`, { clinica: dest.id, profesional: s.profesional, fecha, hora: s.hora, motivo: document.getElementById("mo").value });
      const hist = await api(`/api/citas/${cita.folio}/historial`);
      app.innerHTML = `<section class="card"><h1>Traslado confirmado</h1>
        <div class="alerta ok">Indique al paciente que se presente en <b>${esc(dest.nombre)} · ${esc(dest.ciudad)}</b> el ${esc(fechaLarga(fecha))} a las <b>${esc(s.hora)}, hora local de ${esc(dest.ciudad)}</b>. El horario original quedó libre.</div>
        <table><tr><th>Folio</th><th>Acción</th><th>Cambio</th><th>Usuario y momento</th><th>Motivo</th></tr>
        ${hist.map((x) => `<tr><td>${esc(x.folio)}</td><td>${esc(x.accion)}</td><td>${esc(x.anterior || "—")} → ${esc(x.nuevo)}${x.clinica_destino ? ` (${esc(x.clinica_origen)} → ${esc(x.clinica_destino)})` : ""}</td><td>${esc(x.usuario)} · ${esc(new Date(x.instante).toLocaleString("es-MX", { dateStyle: "short", timeStyle: "short" }))}</td><td>${esc(x.motivo || "")}</td></tr>`).join("")}</table>
        <p class="sub">Nueva cita en destino: <b>${esc(r.folio_destino)}</b>. La recepción de ${esc(dest.nombre)} ya la ve en su agenda.</p></section>`;
    } catch (e) {
      const i = e.info || {};
      if (i.error === "ERR-010") vistaTraslado(cita, dest.id, fecha, e.message, i.alternativas);
      else confirmarTraslado(cita, dest, fecha, s, `<div class="alerta err">${esc(e.message)}</div>`);
    }
  };
}

// ---------------------------------------------------------------- Tarea 4: agenda y llegada
async function vistaAgenda(fecha = proximoJueves(), msg = "") {
  const citas = await api("/api/agenda?fecha=" + fecha);
  const yo = S.yo;
  const accion = (c) => {
    if (yo.rol === "RECEPCION" && c.estado === "PROGRAMADA") return `<button class="btn" data-a="llegada" data-f="${esc(c.folio)}">Registrar llegada</button>`;
    if (yo.rol === "MEDICO" && c.estado === "LLEGO") return `<button class="btn" data-a="iniciar" data-f="${esc(c.folio)}">Iniciar atención</button>`;
    if (yo.rol === "MEDICO" && c.estado === "EN_ATENCION") return `<button class="btn" data-a="finalizar" data-f="${esc(c.folio)}">Finalizar</button>`;
    return "";
  };
  app.innerHTML = `<section class="card"><div><h1>${yo.rol === "MEDICO" ? "Mi agenda" : "Agenda de la clínica"}</h1><p class="sub">${esc(yo.clinica_nombre)} · hora local</p></div>${msg}
    <div class="fila"><label>Fecha<input type="date" id="fe" value="${esc(fecha)}"></label></div>
    <table><tr><th>Hora</th><th>Paciente</th><th>Profesional</th><th>Tipo</th><th>Estado</th><th></th></tr>
    ${citas.map((c) => `<tr><td><b>${esc(c.hora)}</b></td><td>${esc(c.paciente_nombre)}${c.origen_clinica ? `<br><span class="muted">Trasladada desde ${esc(clinica(c.origen_clinica).nombre)}</span>` : ""}</td>
    <td>${esc(c.profesional_nombre)}</td><td>${esc(TIPO[c.tipo])}</td><td>${tag(c.estado)}</td><td>${accion(c)}</td></tr>`).join("") || '<tr><td colspan="6">Sin citas ese día.</td></tr>'}</table></section>`;
  document.getElementById("fe").onchange = (e) => vistaAgenda(e.target.value);
  app.querySelectorAll("[data-a]").forEach((b) => (b.onclick = async () => {
    try { await api(`/api/citas/${b.dataset.f}/${b.dataset.a}`, {}); vistaAgenda(fecha, `<div class="alerta ok">Estado actualizado para la cita ${esc(b.dataset.f)}.</div>`); }
    catch (e) { vistaAgenda(fecha, `<div class="alerta err">${esc(e.message)}</div>`); }
  }));
}

// ---------------------------------------------------------------- Tarea 5: indicadores de traslado
async function vistaIndicadores() {
  const k = await api("/api/indicadores");
  app.innerHTML = `<section class="card"><div><h1>Reporte de la red · traslados</h1><p class="sub">Solo totales; sin datos de pacientes. Una cita cuenta una sola vez como llegada si en destino figura como Llegó, En atención o Finalizada.</p></div>
    <div class="kpis"><div class="kpi"><div class="num">${k.citas_trasladadas}</div>Citas trasladadas</div><div class="kpi"><div class="num">${k.con_llegada}</div>Con llegada en destino</div></div>
    <table><tr><th>Ruta</th><th>Traslados</th></tr>${Object.entries(k.por_ruta).map(([r, n]) => `<tr><td>${esc(r)}</td><td>${n}</td></tr>`).join("") || '<tr><td colspan="2">Sin traslados en el periodo.</td></tr>'}</table></section>`;
}

arrancar();
