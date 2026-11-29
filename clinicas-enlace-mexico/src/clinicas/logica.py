"""Reglas de negocio del proceso principal del Incremento 1.

Proceso: buscar o registrar al paciente → crear su cita → trasladarla a otra clínica →
registrar la llegada en destino → consultar los indicadores de traslado.
Cada función cita los requisitos del SRS 0.2 que implementa.
"""
import datetime as dt
import json
import os
import functools
import secrets
import threading
import unicodedata

from . import db

ACTIVAS = ("PROGRAMADA", "LLEGO", "EN_ATENCION")          # RN-004
LLEGADA = ("LLEGO", "EN_ATENCION", "FINALIZADA")          # RN-010
CONFIG = json.load(open(os.path.join(os.path.dirname(__file__), "config.json"), encoding="utf-8"))


class ErrorNegocio(Exception):
    def __init__(self, codigo, mensaje, http=400, datos=None):
        super().__init__(mensaje)
        self.codigo, self.mensaje, self.http, self.datos = codigo, mensaje, http, datos or {}


def normalizar(texto):
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn")
    return " ".join(sin_acentos.upper().split())


def minutos(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def hhmm(total):
    return "%02d:%02d" % (total // 60, total % 60)


def ahora_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class Sistema:
    def __init__(self, ruta_db, hoy=None):
        self.ruta = ruta_db
        self.hoy = hoy or (lambda: dt.date.today())

    _hilo = threading.local()

    def con(self):
        """Conexión que se cierra al terminar la operación pública (corrige DEF-04)."""
        c = db.conectar(self.ruta)
        getattr(self._hilo, "abiertas", []).append(c)
        return c

    # ------------------------------------------------------------ sesión (RF-001)
    def iniciar_sesion(self, usuario, password):
        c = self.con()
        u = c.execute("SELECT * FROM usuarios WHERE usuario = ?", (usuario,)).fetchone()
        if not u or not u["activo"] or db.hash_password(password, u["sal"])[1] != u["hash"]:
            raise ErrorNegocio("ERR-002", "Usuario o contraseña incorrectos", 401)
        token = secrets.token_urlsafe(24)
        expira = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=CONFIG["sesion_minutos"])
        c.execute("INSERT INTO sesiones VALUES (?,?,?)", (token, usuario, expira.isoformat()))
        return token, self.perfil(dict(u))

    def usuario_de_token(self, token):
        c = self.con()
        s = c.execute("SELECT * FROM sesiones WHERE token = ?", (token or "",)).fetchone()
        if not s or dt.datetime.fromisoformat(s["expira"]) < dt.datetime.now(dt.timezone.utc):
            raise ErrorNegocio("ERR-001", "Inicie sesión para continuar", 401)
        u = c.execute("SELECT * FROM usuarios WHERE usuario = ? AND activo = 1", (s["usuario"],)).fetchone()
        if not u:
            raise ErrorNegocio("ERR-001", "No tiene acceso a este recurso", 403)
        nueva = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=CONFIG["sesion_minutos"])
        c.execute("UPDATE sesiones SET expira = ? WHERE token = ?", (nueva.isoformat(), token))
        return dict(u)

    def cerrar_sesion(self, token):
        self.con().execute("DELETE FROM sesiones WHERE token = ?", (token,))

    def perfil(self, u):
        c = self.con()
        cl = c.execute("SELECT * FROM clinicas WHERE id = ?", (u["clinica"],)).fetchone() if u["clinica"] else None
        return {"usuario": u["usuario"], "nombre": u["nombre"], "rol": u["rol"], "clinica": u["clinica"],
                "clinica_nombre": ("%s · %s" % (cl["nombre"], cl["ciudad"])) if cl else "Red nacional"}

    @staticmethod
    def exigir(u, *roles):
        if u["rol"] not in roles:
            raise ErrorNegocio("ERR-001", "No tiene acceso a este recurso", 403)

    def clinicas(self):
        return [dict(r) for r in self.con().execute("SELECT * FROM clinicas ORDER BY id")]

    # ------------------------------------------------------------ Tarea 1: pacientes (RF-002 a RF-005)
    @staticmethod
    def _publico(p):
        """Solo identificación y contacto (PER-002)."""
        return {k: p[k] for k in ("id", "nombres", "primer_apellido", "segundo_apellido", "fecha_nacimiento",
                                  "telefono", "curp", "clinica_origen")}

    def buscar_pacientes(self, u, q):
        self.exigir(u, "RECEPCION")
        q = (q or "").strip()
        if len(q) < 3:
            raise ErrorNegocio("ERR-003", "Escriba al menos 3 caracteres para buscar")
        n = normalizar(q)
        filas = self.con().execute(
            "SELECT * FROM pacientes WHERE nombre_normalizado LIKE ? OR id = ? OR curp = ? OR telefono = ? "
            "ORDER BY nombre_normalizado, fecha_nacimiento LIMIT 20", ("%" + n + "%", q.upper(), q.upper(), q)).fetchall()
        return [self._publico(f) for f in filas]

    def registrar_paciente(self, u, d, decision=None, candidato=None):
        """RF-002, RF-003, RF-004, RN-001 a RN-003. decision: None | 'MISMA' | 'OTRA'."""
        self.exigir(u, "RECEPCION")
        obligatorios = ("nombres", "primer_apellido", "fecha_nacimiento", "telefono")
        faltan = [k for k in obligatorios if not (d.get(k) or "").strip()]
        tel = (d.get("telefono") or "").strip()
        curp = (d.get("curp") or "").strip().upper() or None
        if faltan or not (tel.isdigit() and len(tel) == 10) or (curp and len(curp) != 18):
            raise ErrorNegocio("ERR-003", "Revise los campos marcados", 400,
                               {"campos": faltan + (["telefono"] if tel and not (tel.isdigit() and len(tel) == 10) else [])
                                + (["curp"] if curp and len(curp) != 18 else [])})
        try:
            nac = dt.date.fromisoformat(d["fecha_nacimiento"])
        except ValueError:
            raise ErrorNegocio("ERR-003", "Revise los campos marcados", 400, {"campos": ["fecha_nacimiento"]})
        if nac > self.hoy() or nac.year < self.hoy().year - 120:
            raise ErrorNegocio("ERR-003", "Revise los campos marcados", 400, {"campos": ["fecha_nacimiento"]})
        nombre = " ".join(x.strip() for x in (d["nombres"], d["primer_apellido"], d.get("segundo_apellido") or "") if x and x.strip())
        norm = normalizar(nombre)
        c = self.con()
        c.execute("BEGIN IMMEDIATE")
        try:
            if curp:
                ex = c.execute("SELECT * FROM pacientes WHERE curp = ?", (curp,)).fetchone()
                if ex:
                    raise ErrorNegocio("ERR-004", "Esa CURP ya está registrada en la red", 409, {"existente": self._publico(ex)})
            cands = c.execute("SELECT * FROM pacientes WHERE nombre_normalizado = ? AND fecha_nacimiento = ?",
                              (norm, d["fecha_nacimiento"])).fetchall()
            if cands and decision is None:
                raise ErrorNegocio("DUPLICADO", "Posible duplicado en la red (RN-003)", 409,
                                   {"candidatos": [self._publico(x) for x in cands]})
            if cands and decision == "MISMA":
                elegido = candidato or cands[0]["id"]
                c.execute("INSERT INTO decisiones_duplicado VALUES (?,?,?,?,?)", (None, elegido, "MISMA", u["usuario"], ahora_iso()))
                c.execute("COMMIT")
                return {"id": elegido, "nuevo": False}
            ultimo = c.execute("SELECT MAX(id) FROM pacientes").fetchone()[0] or "P-000000"
            nuevo = "P-%06d" % (int(ultimo[2:]) + 1)
            c.execute("INSERT INTO pacientes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (nuevo, d["nombres"].strip(), d["primer_apellido"].strip(), (d.get("segundo_apellido") or "").strip() or None,
                       d["fecha_nacimiento"], tel, curp, (d.get("correo") or "").strip() or None, u["clinica"], norm,
                       u["usuario"], ahora_iso()))
            for x in cands:
                c.execute("INSERT INTO decisiones_duplicado VALUES (?,?,?,?,?)", (nuevo, x["id"], "OTRA", u["usuario"], ahora_iso()))
            c.execute("COMMIT")
            return {"id": nuevo, "nuevo": True}
        except Exception:
            c.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------ disponibilidad y horarios (RF-007, RF-021)
    def _libres(self, c, clinica, fecha, tipo):
        dur = CONFIG["duracion_minutos"][tipo]
        paso = CONFIG["paso_horarios_minutos"]
        dia = dt.date.fromisoformat(fecha).weekday()
        res = []
        for p in c.execute("SELECT * FROM profesionales WHERE clinica = ? ORDER BY nombre", (clinica,)):
            ocupadas = [(minutos(x["hora"]), minutos(x["hora"]) + x["duracion"]) for x in c.execute(
                "SELECT hora, duracion FROM citas WHERE profesional = ? AND fecha = ? AND estado IN (?,?,?)",
                (p["id"], fecha) + ACTIVAS)]
            for b in c.execute("SELECT * FROM disponibilidad WHERE profesional = ? AND dia_semana = ?", (p["id"], dia)):
                t, fin = minutos(b["inicio"]), minutos(b["fin"])
                while t + dur <= fin:
                    if all(t + dur <= a or t >= z for a, z in ocupadas):
                        res.append({"profesional": p["id"], "profesional_nombre": p["nombre"], "hora": hhmm(t), "min": t})
                    t += paso
        return sorted(res, key=lambda r: (r["min"], r["profesional_nombre"]))

    def horarios_libres(self, u, clinica, fecha, tipo="SEGUIMIENTO"):
        """Solo horarios libres, nunca datos de pacientes (PER-013). Hora local y equivalencia (RN-009)."""
        self.exigir(u, "RECEPCION", "ADMIN")
        if tipo not in CONFIG["duracion_minutos"]:
            raise ErrorNegocio("ERR-003", "Tipo de consulta no válido")
        c = self.con()
        dest = c.execute("SELECT * FROM clinicas WHERE id = ?", (clinica,)).fetchone()
        if not dest:
            raise ErrorNegocio("ERR-001", "No tiene acceso a este recurso", 404)
        org = c.execute("SELECT * FROM clinicas WHERE id = ?", (u["clinica"],)).fetchone()
        dif = (org["utc_offset"] - dest["utc_offset"]) * 60
        libres = self._libres(c, clinica, fecha, tipo)
        for r in libres:
            r["hora_en_mi_clinica"] = hhmm(r.pop("min") + dif)
        return {"clinica": dict(dest), "fecha": fecha, "tipo": tipo, "duracion": CONFIG["duracion_minutos"][tipo],
                "diferencia_horas": dif // 60, "horarios": libres}

    # ------------------------------------------------------------ Tarea 2: crear cita (RF-008)
    def _validar_horario(self, c, clinica, profesional, fecha, hora, tipo, excluir=None):
        p = c.execute("SELECT * FROM profesionales WHERE id = ?", (profesional,)).fetchone()
        if not p or p["clinica"] != clinica:
            raise ErrorNegocio("ERR-003", "El profesional no pertenece a esa clínica")
        dur = CONFIG["duracion_minutos"][tipo]
        t = minutos(hora)
        dia = dt.date.fromisoformat(fecha).weekday()
        dentro = any(minutos(b["inicio"]) <= t and t + dur <= minutos(b["fin"]) for b in c.execute(
            "SELECT * FROM disponibilidad WHERE profesional = ? AND dia_semana = ?", (profesional, dia)))
        if not dentro:
            raise ErrorNegocio("ERR-005", "El profesional no atiende en ese horario", 409)
        for x in c.execute("SELECT folio, hora, duracion FROM citas WHERE profesional = ? AND fecha = ? AND estado IN (?,?,?)",
                           (profesional, fecha) + ACTIVAS):
            if x["folio"] != excluir and not (t + dur <= minutos(x["hora"]) or t >= minutos(x["hora"]) + x["duracion"]):
                return False
        return dur

    def _folio(self, c):
        ultimo = c.execute("SELECT MAX(folio) FROM citas").fetchone()[0] or "F-000000"
        return "F-%06d" % (int(ultimo[2:]) + 1)

    def crear_cita(self, u, paciente, profesional, fecha, hora, tipo, observacion=None):
        self.exigir(u, "RECEPCION", "ADMIN")
        if dt.date.fromisoformat(fecha) < self.hoy():
            raise ErrorNegocio("ERR-003", "La fecha no puede estar en el pasado")
        if observacion and len(observacion) > 200:
            raise ErrorNegocio("ERR-003", "La observación admite hasta 200 caracteres")
        c = self.con()
        c.execute("BEGIN IMMEDIATE")
        try:
            if not c.execute("SELECT 1 FROM pacientes WHERE id = ?", (paciente,)).fetchone():
                raise ErrorNegocio("ERR-003", "Paciente no encontrado")
            dur = self._validar_horario(c, u["clinica"], profesional, fecha, hora, tipo)
            if dur is False:
                raise ErrorNegocio("ERR-006", "El horario ya está ocupado", 409)
            folio = self._folio(c)
            c.execute("INSERT INTO citas (folio,paciente,clinica,profesional,tipo,fecha,hora,duracion,estado,observacion) "
                      "VALUES (?,?,?,?,?,?,?,?,'PROGRAMADA',?)", (folio, paciente, u["clinica"], profesional, tipo, fecha, hora, dur, observacion))
            c.execute("INSERT INTO historial (folio,accion,nuevo,usuario,instante) VALUES (?,?,?,?,?)",
                      (folio, "CREADA", "PROGRAMADA", u["usuario"], ahora_iso()))
            c.execute("COMMIT")
            return {"folio": folio}
        except Exception:
            c.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------ Tarea 3: trasladar (RF-020, RN-009)
    def trasladar(self, u, folio, clinica_destino, profesional, fecha, hora, motivo):
        self.exigir(u, "RECEPCION")
        motivo = (motivo or "").strip()
        if not (CONFIG["motivo_min"] <= len(motivo) <= CONFIG["motivo_max"]):
            raise ErrorNegocio("ERR-003", "Escriba el motivo (de 5 a 200 caracteres)", 400, {"campos": ["motivo"]})
        if clinica_destino == u["clinica"]:
            raise ErrorNegocio("ERR-003", "Para cambiar dentro de su clínica use Reprogramar")
        c = self.con()
        c.execute("BEGIN IMMEDIATE")      # una sola operación: o se hace todo o nada
        try:
            orig = c.execute("SELECT * FROM citas WHERE folio = ?", (folio,)).fetchone()
            if not orig or orig["clinica"] != u["clinica"]:
                raise ErrorNegocio("ERR-001", "No tiene acceso a este recurso", 403)
            if orig["estado"] != "PROGRAMADA":
                raise ErrorNegocio("ERR-007", "La cita no puede pasar a ese estado", 409)
            dur = self._validar_horario(c, clinica_destino, profesional, fecha, hora, orig["tipo"])
            if dur is False:
                ofs = {r["id"]: r["utc_offset"] for r in c.execute("SELECT id, utc_offset FROM clinicas")}
                dif = (ofs[u["clinica"]] - ofs[clinica_destino]) * 60
                alternativas = []
                for a in self._libres(c, clinica_destino, fecha, orig["tipo"]):
                    a["hora_en_mi_clinica"] = hhmm(a.pop("min") + dif)
                    alternativas.append(a)
                raise ErrorNegocio("ERR-010", "El horario de las %s acaba de ocuparse. No se hizo ningún cambio: "
                                   "la cita original sigue vigente." % hora, 409, {"alternativas": alternativas})
            nuevo = self._folio(c)
            momento = ahora_iso()
            c.execute("INSERT INTO citas (folio,paciente,clinica,profesional,tipo,fecha,hora,duracion,estado,observacion,cita_origen) "
                      "VALUES (?,?,?,?,?,?,?,?,'PROGRAMADA',?,?)",
                      (nuevo, orig["paciente"], clinica_destino, profesional, orig["tipo"], fecha, hora, dur, orig["observacion"], folio))
            c.execute("UPDATE citas SET estado = 'TRASLADADA', cita_destino = ? WHERE folio = ?", (nuevo, folio))
            for f, ant, nue in ((folio, "PROGRAMADA", "TRASLADADA"), (nuevo, None, "PROGRAMADA")):
                c.execute("INSERT INTO historial (folio,accion,anterior,nuevo,usuario,instante,motivo,clinica_origen,clinica_destino) "
                          "VALUES (?,?,?,?,?,?,?,?,?)", (f, "TRASLADO", ant, nue, u["usuario"], momento, motivo, u["clinica"], clinica_destino))
            c.execute("COMMIT")
            return {"folio_origen": folio, "folio_destino": nuevo}
        except Exception:
            c.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------ agenda (RF-011, RF-012)
    def agenda(self, u, fecha):
        self.exigir(u, "RECEPCION", "ADMIN", "MEDICO")
        c = self.con()
        sql = ("SELECT ci.*, p.nombres || ' ' || p.primer_apellido || COALESCE(' ' || p.segundo_apellido, '') AS paciente_nombre, "
               "pr.nombre AS profesional_nombre, o.clinica AS origen_clinica FROM citas ci "
               "JOIN pacientes p ON p.id = ci.paciente JOIN profesionales pr ON pr.id = ci.profesional "
               "LEFT JOIN citas o ON o.folio = ci.cita_origen WHERE ci.clinica = ? AND ci.fecha = ?")
        args = [u["clinica"], fecha]
        if u["rol"] == "MEDICO":                      # PER-007: solo sus citas
            sql += " AND pr.usuario = ?"
            args.append(u["usuario"])
        return [dict(r) for r in c.execute(sql + " ORDER BY ci.hora", args)]

    def citas_de_paciente(self, u, paciente):
        self.exigir(u, "RECEPCION", "ADMIN")
        c = self.con()
        return [dict(r) for r in c.execute(
            "SELECT ci.*, pr.nombre AS profesional_nombre FROM citas ci JOIN profesionales pr ON pr.id = ci.profesional "
            "WHERE ci.paciente = ? AND ci.clinica = ? ORDER BY ci.fecha, ci.hora", (paciente, u["clinica"]))]

    def profesionales(self, u):
        return [dict(r) for r in self.con().execute("SELECT id, nombre FROM profesionales WHERE clinica = ?", (u["clinica"],))]

    # ------------------------------------------------------------ Tarea 4: llegada y atención (RF-013, RF-014)
    TRANSICIONES = {"LLEGADA": ("PROGRAMADA", "LLEGO", ("RECEPCION",)),
                    "INICIAR": ("LLEGO", "EN_ATENCION", ("MEDICO",)),
                    "FINALIZAR": ("EN_ATENCION", "FINALIZADA", ("MEDICO",))}

    def cambiar_estado(self, u, folio, evento):
        if evento not in self.TRANSICIONES:
            raise ErrorNegocio("ERR-007", "La cita no puede pasar a ese estado", 409)
        desde, hacia, roles = self.TRANSICIONES[evento]
        self.exigir(u, *roles)
        c = self.con()
        c.execute("BEGIN IMMEDIATE")
        try:
            ci = c.execute("SELECT ci.*, pr.usuario AS medico FROM citas ci JOIN profesionales pr ON pr.id = ci.profesional "
                           "WHERE folio = ?", (folio,)).fetchone()
            if not ci or ci["clinica"] != u["clinica"] or (u["rol"] == "MEDICO" and ci["medico"] != u["usuario"]):
                raise ErrorNegocio("ERR-001", "No tiene acceso a este recurso", 403)
            if ci["estado"] != desde:
                raise ErrorNegocio("ERR-007", "La cita no puede pasar a ese estado", 409)
            extra = ", hora_llegada = ?" if evento == "LLEGADA" else ""
            args = [hacia] + ([ahora_iso()] if extra else []) + [folio]
            c.execute("UPDATE citas SET estado = ?" + extra + " WHERE folio = ?", args)
            c.execute("INSERT INTO historial (folio,accion,anterior,nuevo,usuario,instante) VALUES (?,?,?,?,?,?)",
                      (folio, evento, desde, hacia, u["usuario"], ahora_iso()))
            c.execute("COMMIT")
            return {"folio": folio, "estado": hacia}
        except Exception:
            c.execute("ROLLBACK")
            raise

    def historial(self, u, folio):
        c = self.con()
        ci = c.execute("SELECT * FROM citas WHERE folio = ?", (folio,)).fetchone()
        if not ci or (u["clinica"] and ci["clinica"] != u["clinica"]):
            raise ErrorNegocio("ERR-001", "No tiene acceso a este recurso", 403)
        folios = [f for f in (folio, ci["cita_origen"], ci["cita_destino"]) if f]   # el traslado se ve en las dos citas
        marcas = ",".join("?" * len(folios))
        return [dict(r) for r in c.execute("SELECT * FROM historial WHERE folio IN (%s) ORDER BY id" % marcas, folios)]

    # ------------------------------------------------------------ Tarea 5: indicadores (RF-022, RN-010)
    def indicadores(self, u, desde=None, hasta=None):
        self.exigir(u, "COORDINACION")
        c = self.con()
        desde = desde or "0000-01-01"
        hasta = hasta or "9999-12-31"
        filas = c.execute(
            "SELECT o.folio, o.clinica AS origen, d.clinica AS destino, d.estado AS estado_destino FROM citas o "
            "JOIN citas d ON d.folio = o.cita_destino WHERE o.estado = 'TRASLADADA' AND d.fecha BETWEEN ? AND ?",
            (desde, hasta)).fetchall()
        trasladadas = len(filas)
        con_llegada = sum(1 for f in filas if f["estado_destino"] in LLEGADA)   # una sola vez por cita
        por_clinica = {}
        for f in filas:
            k = "%s → %s" % (f["origen"], f["destino"])
            por_clinica[k] = por_clinica.get(k, 0) + 1
        return {"citas_trasladadas": trasladadas, "con_llegada": con_llegada, "por_ruta": por_clinica}


def _cerrar_al_final(fn):
    @functools.wraps(fn)
    def envoltura(self, *a, **k):
        h = Sistema._hilo
        externa = not hasattr(h, "abiertas")
        if externa:
            h.abiertas = []
        try:
            return fn(self, *a, **k)
        finally:
            if externa:
                for c in h.abiertas:
                    c.close()
                del h.abiertas
    return envoltura


for _n in ("iniciar_sesion", "usuario_de_token", "cerrar_sesion", "perfil", "clinicas", "buscar_pacientes",
           "registrar_paciente", "horarios_libres", "crear_cita", "trasladar", "agenda", "citas_de_paciente",
           "profesionales", "cambiar_estado", "historial", "indicadores"):
    setattr(Sistema, _n, _cerrar_al_final(getattr(Sistema, _n)))
