"""Pruebas automáticas del proceso principal (CP-xxx = criterio CA-xxx del SRS 0.2).

Ejecutar desde la raíz:  python -m unittest tests.test_proceso -v
Cada prueba crea una base nueva con datos ficticios.
"""
import datetime as dt
import os
import tempfile
import threading
import time
import unittest

from src.clinicas import db
from src.clinicas.logica import ErrorNegocio, Sistema

HOY = dt.date(2026, 11, 30)            # reloj fijo: lunes
JUEVES = db.proximo_dia(HOY, 3).isoformat()


class Base(unittest.TestCase):
    def setUp(self):
        self.ruta = tempfile.mktemp(suffix=".sqlite3")
        db.crear(self.ruta, hoy=HOY).close()
        self.s = Sistema(self.ruta, hoy=lambda: HOY)

    def tearDown(self):
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(self.ruta + suf):
                os.remove(self.ruta + suf)

    def u(self, usuario):
        token, _ = self.s.iniciar_sesion(usuario, "demo1234")
        return self.s.usuario_de_token(token)

    def error(self, codigo, fn, *a):
        with self.assertRaises(ErrorNegocio) as cm:
            fn(*a)
        self.assertEqual(cm.exception.codigo, codigo)
        return cm.exception

    def q(self, sql, *args):
        c = db.conectar(self.ruta)
        try:
            return c.execute(sql, args).fetchone()
        finally:
            c.close()

    def estado(self, folio):
        return self.q("SELECT estado FROM citas WHERE folio = ?", folio)[0]

    def num_citas(self):
        return self.q("SELECT COUNT(*) FROM citas")[0]


PAC = {"nombres": "Ana", "primer_apellido": "López", "segundo_apellido": "García", "fecha_nacimiento": "1992-06-01", "telefono": "9515550001"}


class Pacientes(Base):
    def test_CP001_registrar_paciente_valido(self):
        """Entrada: nombre, apellido, nacimiento y teléfono válidos en Clínica A. Salida: paciente con ID único y origen A."""
        r = self.s.registrar_paciente(self.u("recepcion.a1"), PAC)
        self.assertTrue(r["nuevo"])
        self.assertEqual(r["id"], "P-000006")
        fila = self.q("SELECT clinica_origen FROM pacientes WHERE id = ?", r["id"])
        self.assertEqual(fila[0], "A")

    def test_CP002_sin_telefono_no_guarda(self):
        """Entrada: alta sin teléfono. Salida: ERR-003 y cero pacientes nuevos."""
        antes = self.q("SELECT COUNT(*) FROM pacientes")[0]
        e = self.error("ERR-003", self.s.registrar_paciente, self.u("recepcion.a1"), dict(PAC, telefono=""))
        self.assertIn("telefono", e.datos["campos"])
        self.assertEqual(antes, self.q("SELECT COUNT(*) FROM pacientes")[0])

    def test_CP003_curp_repetida_en_otra_clinica(self):
        """Entrada: Clínica B registra una CURP que ya existe en Clínica A. Salida: ERR-004 con el paciente existente."""
        e = self.error("ERR-004", self.s.registrar_paciente, self.u("recepcion.b2"),
                       dict(PAC, curp="HERM900315MPLRZR01"))
        self.assertEqual(e.datos["existente"]["id"], "P-000001")

    def test_CP004_posible_duplicado_y_decision(self):
        """Entrada: mismo nombre (sin acentos) y fecha, sin CURP. Salida: aviso; con «es otra persona» se crea y queda la decisión."""
        datos = {"nombres": "maria", "primer_apellido": "HERNANDEZ", "segundo_apellido": "ruiz", "fecha_nacimiento": "1990-03-15", "telefono": "9515550000"}
        e = self.error("DUPLICADO", self.s.registrar_paciente, self.u("recepcion.b2"), datos)
        self.assertEqual([c["id"] for c in e.datos["candidatos"]], ["P-000001"])
        r = self.s.registrar_paciente(self.u("recepcion.b2"), datos, "OTRA")
        self.assertTrue(r["nuevo"])
        dec = self.q("SELECT decision FROM decisiones_duplicado WHERE paciente_nuevo = ?", r["id"])
        self.assertEqual(dec[0], "OTRA")


class Citas(Base):
    def test_CP005_sin_traslape(self):
        """Entrada: Dr. Pérez ocupado 10:00-10:30; cita a 10:15 y luego a 10:30. Salida: ERR-006; la de 10:30 sí se crea."""
        a = self.u("recepcion.a1")
        self.error("ERR-006", self.s.crear_cita, a, "P-000003", "PRO-A1", JUEVES, "10:15", "SEGUIMIENTO")
        self.assertIn("folio", self.s.crear_cita(a, "P-000003", "PRO-A1", JUEVES, "10:30", "SEGUIMIENTO"))

    def test_CP006_fuera_de_disponibilidad(self):
        """Entrada: Dr. Pérez atiende 9:00-14:00; cita 13:45 de 30 min. Salida: ERR-005 y sin cita."""
        antes = self.num_citas()
        self.error("ERR-005", self.s.crear_cita, self.u("recepcion.a1"), "P-000003", "PRO-A1", JUEVES, "13:45", "SEGUIMIENTO")
        self.assertEqual(antes, self.num_citas())

    def test_CP007_dos_recepciones_mismo_horario(self):
        """Entrada: dos usuarios guardan a la vez la misma hora del mismo profesional. Salida: una sola cita."""
        a1, a2 = self.u("recepcion.a1"), self.u("recepcion.a1")
        res = []

        def guardar(u):
            try:
                res.append(self.s.crear_cita(u, "P-000003", "PRO-A1", JUEVES, "12:00", "SEGUIMIENTO"))
            except ErrorNegocio as e:
                res.append(e.codigo)
        hilos = [threading.Thread(target=guardar, args=(x,)) for x in (a1, a2)]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
        self.assertEqual(sorted(str(type(x).__name__) for x in res), ["dict", "str"])
        self.assertIn("ERR-006", res)


class Permisos(Base):
    def test_CP010_otra_clinica_no_ve_ni_traslada(self):
        """Entrada: recepción de B intenta ver la agenda de A y trasladar una cita de A. Salida: solo ve su clínica; ERR-001."""
        b = self.u("recepcion.b2")
        self.assertTrue(all(c["clinica"] == "B" for c in self.s.agenda(b, JUEVES)))
        self.error("ERR-001", self.s.trasladar, b, "F-000001", "C", "PRO-C1", JUEVES, "09:00", "Prueba de acceso")

    def test_CP011_medico_no_crea_ni_traslada(self):
        """Entrada: el médico intenta crear y trasladar citas. Salida: ERR-001 en ambos."""
        m = self.u("dr.perez")
        self.error("ERR-001", self.s.crear_cita, m, "P-000003", "PRO-A1", JUEVES, "12:00", "SEGUIMIENTO")
        self.error("ERR-001", self.s.trasladar, m, "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Prueba de acceso")

    def test_CP012_solo_el_medico_asignado_atiende(self):
        """Entrada: cita LLEGÓ del Dr. Pérez; la Dra. Ruiz intenta iniciarla. Salida: ERR-001 y estado sin cambio."""
        self.s.cambiar_estado(self.u("recepcion.a1"), "F-000001", "LLEGADA")
        self.error("ERR-001", self.s.cambiar_estado, self.u("dra.ruiz"), "F-000001", "INICIAR")
        self.assertEqual(self.estado("F-000001"), "LLEGO")

    def test_CP017_horarios_de_destino_sin_datos_de_pacientes(self):
        """Entrada: recepción de A consulta horarios de B. Salida: solo horarios libres, sin campos de pacientes ni citas ocupadas."""
        h = self.s.horarios_libres(self.u("recepcion.a1"), "B", JUEVES)
        claves = set().union(*[set(x) for x in h["horarios"]])
        self.assertEqual(claves, {"profesional", "profesional_nombre", "hora", "hora_en_mi_clinica"})
        self.assertNotIn(("PRO-B1", "09:30"), [(x["profesional"], x["hora"]) for x in h["horarios"]])

    def test_CP014_coordinacion_solo_consulta(self):
        """Entrada: coordinación intenta crear una cita. Salida: ERR-001."""
        self.error("ERR-001", self.s.crear_cita, self.u("coordinacion"), "P-000003", "PRO-A1", JUEVES, "12:00", "SEGUIMIENTO")


class Traslado(Base):
    def test_CP015_traslado_exitoso(self):
        """Entrada: cita PROGRAMADA de A; horario libre 10:30 en B; motivo. Salida: original TRASLADADA, destino PROGRAMADA, ligadas."""
        r = self.s.trasladar(self.u("recepcion.a1"), "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")
        self.assertEqual(self.estado("F-000001"), "TRASLADADA")
        self.assertEqual(self.estado(r["folio_destino"]), "PROGRAMADA")
        self.assertEqual(self.q("SELECT cita_origen FROM citas WHERE folio = ?", r["folio_destino"])[0], "F-000001")
        self.assertEqual(self.q("SELECT COUNT(*) FROM historial WHERE accion = 'TRASLADO'")[0], 2)
        libres = self.s.horarios_libres(self.u("recepcion.a1"), "A", JUEVES)["horarios"]
        self.assertIn(("PRO-A1", "10:00"), [(x["profesional"], x["hora"]) for x in libres])

    def test_CP016_horario_ocupado_conserva_original(self):
        """Entrada: otra recepción toma 10:30 de B justo antes de confirmar. Salida: ERR-010, original PROGRAMADA, sin cita nueva, alternativas."""
        self.s.crear_cita(self.u("recepcion.b2"), "P-000005", "PRO-B1", JUEVES, "10:30", "SEGUIMIENTO")
        antes = self.num_citas()
        e = self.error("ERR-010", self.s.trasladar, self.u("recepcion.a1"), "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")
        self.assertEqual(self.estado("F-000001"), "PROGRAMADA")
        self.assertEqual(antes, self.num_citas())
        self.assertTrue(e.datos["alternativas"])
        self.assertNotIn("10:30", [x["hora"] for x in e.datos["alternativas"] if x["profesional"] == "PRO-B1"])

    def test_CP016b_dos_traslados_simultaneos(self):
        """Entrada: dos recepciones trasladan citas distintas al mismo horario de B a la vez. Salida: solo una se guarda."""
        a, c = self.u("recepcion.a1"), self.u("recepcion.c1")
        cc = self.s.crear_cita(c, "P-000002", "PRO-C1", JUEVES, "09:00", "SEGUIMIENTO")["folio"]
        res = []

        def mover(u, folio):
            try:
                res.append(self.s.trasladar(u, folio, "B", "PRO-B1", JUEVES, "11:00", "Prueba simultánea"))
            except ErrorNegocio as e:
                res.append(e.codigo)
        hilos = [threading.Thread(target=mover, args=x) for x in ((a, "F-000001"), (c, cc))]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
        self.assertEqual(sum(isinstance(x, dict) for x in res), 1)
        self.assertIn("ERR-010", res)

    def test_CP018_hora_local_de_destino(self):
        """Entrada: B en UTC−5 y A en UTC−6; horario 10:30 en B. Salida: equivalencia 09:30 en A."""
        h = self.s.horarios_libres(self.u("recepcion.a1"), "B", JUEVES)
        par = [x for x in h["horarios"] if x["profesional"] == "PRO-B1" and x["hora"] == "10:30"][0]
        self.assertEqual((h["diferencia_horas"], par["hora_en_mi_clinica"]), (-1, "09:30"))

    def test_CP013_trasladada_no_registra_llegada(self):
        """Entrada: cita TRASLADADA; recepción intenta marcar llegada en origen. Salida: ERR-007 y estado sin cambio."""
        self.s.trasladar(self.u("recepcion.a1"), "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")
        self.error("ERR-007", self.s.cambiar_estado, self.u("recepcion.a1"), "F-000001", "LLEGADA")
        self.assertEqual(self.estado("F-000001"), "TRASLADADA")

    def test_CP021_sin_motivo_nada_cambia(self):
        """Entrada: traslado con motivo de 2 caracteres. Salida: ERR-003; cita original PROGRAMADA."""
        self.error("ERR-003", self.s.trasladar, self.u("recepcion.a1"), "F-000001", "B", "PRO-B1", JUEVES, "10:30", "ok")
        self.assertEqual(self.estado("F-000001"), "PROGRAMADA")

    def test_CP019_destino_ve_la_cita_y_registra_llegada(self):
        """Entrada: cita F-000001 trasladada de Clínica A a Clínica B; recepción de B abre su agenda y registra la llegada. Salida: la cita aparece marcada con origen Clínica A y pasa a LLEGO."""
        a, b = self.u("recepcion.a1"), self.u("recepcion.b2")
        f1 = self.s.trasladar(a, "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")["folio_destino"]
        agenda_b = self.s.agenda(b, JUEVES)
        self.assertEqual([x["origen_clinica"] for x in agenda_b if x["folio"] == f1], ["A"])
        self.s.cambiar_estado(b, f1, "LLEGADA")
        self.assertEqual(self.estado(f1), "LLEGO")

    def test_CP020_una_sola_llegada_por_cita_en_el_reporte(self):
        """Entrada: 3 traslados; uno pasa por Llegó, En atención y Finalizada; otro queda en Llegó; otro sin llegada. Salida: 3 trasladadas, 2 con llegada."""
        a, b, c = self.u("recepcion.a1"), self.u("recepcion.b2"), self.u("recepcion.c1")
        f1 = self.s.trasladar(a, "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")["folio_destino"]
        f2 = self.s.trasladar(a, "F-000004", "B", "PRO-B2", JUEVES, "14:00", "Ausencia del Dr. Pérez")["folio_destino"]
        cc = self.s.crear_cita(c, "P-000002", "PRO-C1", JUEVES, "09:00", "SEGUIMIENTO")["folio"]
        self.s.trasladar(c, cc, "B", "PRO-B1", JUEVES, "12:00", "Cambio solicitado por la paciente")
        self.s.cambiar_estado(b, f1, "LLEGADA")
        ruiz = self.u("dra.ruiz")
        self.s.cambiar_estado(ruiz, f1, "INICIAR")
        self.s.cambiar_estado(ruiz, f1, "FINALIZAR")
        self.s.cambiar_estado(b, f2, "LLEGADA")
        k = self.s.indicadores(self.u("coordinacion"))
        self.assertEqual((k["citas_trasladadas"], k["con_llegada"]), (3, 2))


class Rendimiento(Base):
    def test_REN001_busqueda_con_5000_pacientes(self):
        """Entrada: 5 000 pacientes ficticios y 200 búsquedas. Salida: percentil 95 ≤ 2 s (medido en la lógica, sin red)."""
        c = db.conectar(self.ruta)
        c.execute("BEGIN")
        for i in range(5000):
            c.execute("INSERT INTO pacientes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      ("P-%06d" % (100000 + i), "Nombre%d" % i, "Apellido%d" % (i % 97), None, "1990-01-01",
                       "99%08d" % i, None, None, "A", "NOMBRE%d APELLIDO%d" % (i, i % 97), "prueba", "2026-11-29"))
        c.execute("COMMIT")
        c.close()
        a = self.u("recepcion.a1")
        tiempos = []
        for i in range(200):
            t = time.perf_counter()
            self.s.buscar_pacientes(a, "apellido%d" % (i % 97))
            tiempos.append(time.perf_counter() - t)
        p95 = sorted(tiempos)[int(len(tiempos) * 0.95) - 1]
        Rendimiento.p95 = p95
        self.assertLessEqual(p95, 2.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
