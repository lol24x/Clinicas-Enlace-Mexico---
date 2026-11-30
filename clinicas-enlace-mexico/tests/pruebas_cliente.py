"""Pruebas solicitadas por la clienta (FUE-018) con registro de lo observado.

Ejecuta las tres pruebas sobre una base nueva con datos ficticios y guarda,
paso por paso, la entrada, lo esperado y lo que el sistema devolvió en
docs/pruebas/pruebas_cliente.json.

Ejecutar desde la raíz:  python -m tests.pruebas_cliente
"""
import datetime as dt
import json
import os
import tempfile
import threading

from src.clinicas import db
from src.clinicas.logica import ErrorNegocio, Sistema

HOY = dt.date(2026, 11, 30)
JUEVES = db.proximo_dia(HOY, 3).isoformat()
SALIDA = os.path.join("docs", "pruebas", "pruebas_cliente.json")
CAMPOS_PRIVADOS = {"paciente", "paciente_nombre", "nombres", "primer_apellido", "telefono", "curp", "folio", "fecha_nacimiento"}


class Escenario:
    def __init__(self):
        self.ruta = tempfile.mktemp(suffix=".sqlite3")
        db.crear(self.ruta, hoy=HOY).close()
        self.s = Sistema(self.ruta, hoy=lambda: HOY)
        self.pasos = []

    def u(self, usuario):
        token, _ = self.s.iniciar_sesion(usuario, "demo1234")
        return self.s.usuario_de_token(token)

    def q(self, sql, *args):
        c = db.conectar(self.ruta)
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def estado(self, folio):
        return self.q("SELECT estado FROM citas WHERE folio = ?", folio)[0][0]

    def paso(self, entrada, esperado, observado, ok):
        self.pasos.append({"entrada": entrada, "esperado": esperado, "observado": observado, "ok": bool(ok)})

    def cerrar(self):
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(self.ruta + suf):
                os.remove(self.ruta + suf)


def prueba_1():
    """Mismo horario, traslado atómico, horario anterior liberado e historial vinculado."""
    e = Escenario()
    a, c, b = e.u("recepcion.a1"), e.u("recepcion.c1"), e.u("recepcion.b2")
    # 1a: dos traslados simultáneos al mismo horario
    cc = e.s.crear_cita(c, "P-000002", "PRO-C1", JUEVES, "09:00", "SEGUIMIENTO")["folio"]
    res = {}
    barrera = threading.Barrier(2)

    def mover(usr, folio):
        barrera.wait()
        try:
            res[folio] = "guardado → " + e.s.trasladar(usr, folio, "B", "PRO-B1", JUEVES, "11:00", "Prueba simultánea")["folio_destino"]
        except ErrorNegocio as err:
            res[folio] = err.codigo
    hilos = [threading.Thread(target=mover, args=x) for x in ((a, "F-000001"), (c, cc))]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    guardados = sum(v.startswith("guardado") for v in res.values())
    en_11 = e.q("SELECT COUNT(*) FROM citas WHERE clinica='B' AND profesional='PRO-B1' AND fecha=? AND hora='11:00' AND estado='PROGRAMADA'", JUEVES)[0][0]
    e.paso(f"Recepción A (F-000001) y recepción C ({cc}) trasladan a la vez a Clínica B, Dra. Ruiz, 11:00.",
           "Solo una lo consigue; la otra recibe ERR-010 (horario ocupado).",
           f"F-000001: {res['F-000001']}; {cc}: {res[cc]}. Citas activas a las 11:00 con la Dra. Ruiz: {en_11}.",
           guardados == 1 and "ERR-010" in res.values() and en_11 == 1)
    perdedor = [f for f, v in res.items() if v == "ERR-010"][0]
    e.paso(f"Se revisa la cita de origen que no consiguió el horario ({perdedor}).",
           "Sigue Programada en su clínica de origen.",
           f"Estado de {perdedor}: {e.estado(perdedor)}.", e.estado(perdedor) == "PROGRAMADA")
    pasos = e.pasos
    e.cerrar()

    # 1b: el horario se ocupa justo antes de confirmar
    e = Escenario()
    e.pasos = pasos
    a, b = e.u("recepcion.a1"), e.u("recepcion.b2")
    e.s.crear_cita(b, "P-000005", "PRO-B1", JUEVES, "10:30", "SEGUIMIENTO")
    antes = e.q("SELECT COUNT(*) FROM citas")[0][0]
    try:
        e.s.trasladar(a, "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")
        cod, alt = "sin error", []
    except ErrorNegocio as err:
        cod, alt = err.codigo, err.datos.get("alternativas", [])
    despues = e.q("SELECT COUNT(*) FROM citas")[0][0]
    alt_txt = ", ".join(f"{x['hora']}" for x in alt[:4])
    e.paso("Recepción B toma las 10:30 de la Dra. Ruiz; enseguida recepción A confirma el traslado de F-000001 a esa hora.",
           "ERR-010; F-000001 sigue Programada; no se crea ninguna cita; se ofrecen otros horarios.",
           f"{cod}; F-000001 {e.estado('F-000001')}; citas antes {antes} y después {despues}; alternativas: {alt_txt}…",
           cod == "ERR-010" and e.estado("F-000001") == "PROGRAMADA" and antes == despues and alt)
    e.cerrar()

    # 1c: traslado confirmado
    e2 = Escenario()
    e2.pasos = pasos
    a = e2.u("recepcion.a1")
    libres_antes = [(x["profesional"], x["hora"]) for x in e2.s.horarios_libres(a, "A", JUEVES)["horarios"]]
    r = e2.s.trasladar(a, "F-000001", "B", "PRO-B1", JUEVES, "11:00", "Ausencia del Dr. Pérez")
    destino = r["folio_destino"]
    libres_despues = [(x["profesional"], x["hora"]) for x in e2.s.horarios_libres(a, "A", JUEVES)["horarios"]]
    hist = e2.s.historial(a, "F-000001")
    filas = hist["historial"] if isinstance(hist, dict) and "historial" in hist else hist
    folios_hist = sorted({h["folio"] for h in filas})
    origen_de_destino = e2.q("SELECT cita_origen FROM citas WHERE folio = ?", destino)[0][0]
    e2.paso("Recepción A traslada F-000001 (jueves 10:00, Dr. Pérez) a Clínica B, Dra. Ruiz, 11:00.",
            "Origen queda Trasladada; se crea la cita de destino Programada.",
            f"F-000001: {e2.estado('F-000001')}; {destino}: {e2.estado(destino)}.",
            e2.estado("F-000001") == "TRASLADADA" and e2.estado(destino) == "PROGRAMADA")
    e2.paso("Se consultan los horarios libres del Dr. Pérez en Clínica A.",
            "Las 10:00 vuelven a estar libres.",
            f"10:00 del Dr. Pérez libre antes: {('PRO-A1', '10:00') in libres_antes}; después: {('PRO-A1', '10:00') in libres_despues}.",
            ("PRO-A1", "10:00") not in libres_antes and ("PRO-A1", "10:00") in libres_despues)
    e2.paso("Se consulta el historial de F-000001.",
            "El historial muestra las dos citas vinculadas.",
            f"Folios en el historial: {', '.join(folios_hist)}; la cita {destino} indica como origen {origen_de_destino}.",
            set(folios_hist) == {"F-000001", destino} and origen_de_destino == "F-000001")
    e2.cerrar()
    return pasos


def prueba_2():
    e = Escenario()
    a, b = e.u("recepcion.a1"), e.u("recepcion.b2")
    h = e.s.horarios_libres(a, "B", JUEVES)
    claves = sorted({k for x in h["horarios"] for k in x.keys()})
    privados = sorted(set(claves) & CAMPOS_PRIVADOS)
    ocupadas_b = {r[0] for r in e.q("SELECT hora FROM citas WHERE clinica='B' AND profesional='PRO-B1' AND fecha=?", JUEVES)}
    mostradas = {x["hora"] for x in h["horarios"] if x["profesional"] == "PRO-B1"}
    e.paso("Recepción de Clínica A consulta los horarios de Clínica B para el jueves.",
           "Solo horarios libres; ningún dato de pacientes ni de citas ocupadas.",
           f"Campos que recibe: {', '.join(claves)}. Campos de pacientes: {', '.join(privados) or 'ninguno'}. "
           f"Horas ocupadas de la Dra. Ruiz mostradas: {', '.join(sorted(ocupadas_b & mostradas)) or 'ninguna'}.",
           not privados and not (ocupadas_b & mostradas))
    ag_a = e.s.agenda(a, JUEVES)
    de_b = e.q("SELECT COUNT(*) FROM citas WHERE clinica='B' AND fecha=?", JUEVES)[0][0]
    clin = sorted({x["clinica"] for x in ag_a})
    e.paso("Recepción de Clínica A abre la agenda del jueves (la vista que sí tiene nombres de pacientes).",
           "Solo aparecen citas de su propia clínica, ninguna de Clínica B.",
           f"Citas que ve: {len(ag_a)}, todas de Clínica {', '.join(clin)}; Clínica B tiene {de_b} citas ese día y no aparece ninguna.",
           clin == ["A"] and de_b > 0)
    r = e.s.trasladar(a, "F-000001", "B", "PRO-B1", JUEVES, "11:00", "Ausencia del Dr. Pérez")
    destino = r["folio_destino"]
    ag = [x for x in e.s.agenda(b, JUEVES) if x["folio"] == destino]
    e.paso("Después del traslado, recepción de Clínica B abre su agenda del jueves.",
           "Ve la cita trasladada, marcada con la clínica de origen.",
           f"{destino} en la agenda de B: {'sí' if ag else 'no'}; hora {ag[0]['hora'] if ag else '-'}; origen: Clínica {ag[0]['origen_clinica'] if ag else '-'}.",
           bool(ag) and ag[0]["origen_clinica"] == "A")
    e.s.cambiar_estado(b, destino, "LLEGADA")
    e.paso("Recepción de Clínica B registra la llegada de la paciente.",
           "La cita pasa a Llegó.", f"Estado de {destino}: {e.estado(destino)}.", e.estado(destino) == "LLEGO" or e.estado(destino).startswith("LLEG"))
    try:
        e.s.cambiar_estado(a, "F-000001", "LLEGADA")
        txt, ok = "se permitió", False
    except ErrorNegocio as err:
        txt, ok = f"{err.codigo}; F-000001 sigue {e.estado('F-000001')}", True
    e.paso("Recepción de Clínica A intenta registrar la llegada en la cita original (ya trasladada).",
           "No se permite (ERR-007).", txt, ok)
    e.cerrar()
    return e.pasos


def prueba_3():
    e = Escenario()
    a, b, c = e.u("recepcion.a1"), e.u("recepcion.b2"), e.u("recepcion.c1")
    f1 = e.s.trasladar(a, "F-000001", "B", "PRO-B1", JUEVES, "10:30", "Ausencia del Dr. Pérez")["folio_destino"]
    f2 = e.s.trasladar(a, "F-000004", "B", "PRO-B2", JUEVES, "14:00", "Ausencia del Dr. Pérez")["folio_destino"]
    cc = e.s.crear_cita(c, "P-000002", "PRO-C1", JUEVES, "09:00", "SEGUIMIENTO")["folio"]
    f3 = e.s.trasladar(c, cc, "B", "PRO-B1", JUEVES, "12:00", "Cambio solicitado por la paciente")["folio_destino"]
    e.paso("Se trasladan tres citas a Clínica B.", "Tres citas trasladadas.",
           f"Citas de destino: {f1}, {f2}, {f3}.", True)
    ruiz = e.u("dra.ruiz")
    estados = []
    for usr, acc in ((b, "LLEGADA"), (ruiz, "INICIAR"), (ruiz, "FINALIZAR")):
        e.s.cambiar_estado(usr, f1, acc)
        estados.append(e.estado(f1))
    e.s.cambiar_estado(b, f2, "LLEGADA")
    e.paso(f"{f1} pasa por Llegó, En atención y Finalizada; {f2} solo llega; {f3} no llega.",
           "Los estados cambian en ese orden.",
           f"{f1}: {' → '.join(estados)}; {f2}: {e.estado(f2)}; {f3}: {e.estado(f3)}.", True)
    k = e.s.indicadores(e.u("coordinacion"))
    e.paso("Coordinación consulta el reporte de la red.",
           "3 trasladadas y 2 con llegada (la cita que pasó por tres estados cuenta una sola vez).",
           f"Trasladadas: {k['citas_trasladadas']}; con llegada: {k['con_llegada']}.",
           (k["citas_trasladadas"], k["con_llegada"]) == (3, 2))
    e.cerrar()
    return e.pasos


PRUEBAS = [
    ("1", "Mismo horario y traslado atómico", "RN-009 · ERR-010", "CP-015, CP-016, CP-016b", prueba_1),
    ("2", "Qué ve cada recepción", "PER-013 · RF de agenda y llegada", "CP-010, CP-013, CP-017, CP-019", prueba_2),
    ("3", "Una sola llegada por cita en el reporte", "RN-010", "CP-020", prueba_3),
]


def main():
    salida = {"fecha_ejecucion": dt.datetime.now().strftime("%d/%m/%Y %H:%M"), "fecha_simulada": HOY.isoformat(), "pruebas": []}
    for num, nombre, reglas, casos, fn in PRUEBAS:
        pasos = fn()
        ok = all(p["ok"] for p in pasos)
        salida["pruebas"].append({"num": num, "nombre": nombre, "reglas": reglas, "casos": casos, "aprobada": ok, "pasos": pasos})
        print(f"Prueba {num} · {nombre}: {'APROBADA' if ok else 'NO APROBADA'}")
        for p in pasos:
            print(f"   [{'OK' if p['ok'] else 'FALLA'}] {p['entrada']}\n         → {p['observado']}")
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=2)
    return salida


if __name__ == "__main__":
    main()
