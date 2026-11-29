"""Ejecuta las pruebas y guarda los resultados (entrada, salida, resultado, tiempo) en JSON.

Uso: python -m tests.reporte_pruebas docs/pruebas/resultados.json
"""
import datetime as dt
import json
import os
import sys
import time
import unittest

from tests import test_proceso


class Resultado(unittest.TextTestResult):
    def startTest(self, test):
        self._t = time.perf_counter()
        super().startTest(test)

    def _guardar(self, test, estado, detalle=""):
        doc = (test._testMethodDoc or "").strip()
        entrada, _, salida = doc.partition("Salida:")
        self.filas.append({"id": test._testMethodName.split("_")[1], "prueba": test._testMethodName,
                           "entrada": entrada.replace("Entrada:", "").strip(), "salida_esperada": salida.strip(),
                           "resultado": estado, "detalle": detalle,
                           "segundos": round(time.perf_counter() - self._t, 3)})

    def addSuccess(self, test):
        super().addSuccess(test); self._guardar(test, "Aprobada")

    def addFailure(self, test, err):
        super().addFailure(test, err); self._guardar(test, "Fallida", self._exc_info_to_string(err, test)[-400:])

    def addError(self, test, err):
        super().addError(test, err); self._guardar(test, "Error", self._exc_info_to_string(err, test)[-400:])


def main():
    salida = sys.argv[1] if len(sys.argv) > 1 else "resultados.json"
    Resultado.filas = []
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_proceso)
    r = unittest.TextTestRunner(resultclass=Resultado, verbosity=1).run(suite)
    datos = {"fecha": dt.datetime.now().isoformat(timespec="seconds"), "python": sys.version.split()[0],
             "total": r.testsRun, "aprobadas": r.testsRun - len(r.failures) - len(r.errors),
             "p95_busqueda_s": round(getattr(test_proceso.Rendimiento, "p95", 0), 4),
             "pruebas": Resultado.filas}
    os.makedirs(os.path.dirname(os.path.abspath(salida)), exist_ok=True)
    json.dump(datos, open(salida, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("Guardado en", salida, "·", datos["aprobadas"], "de", datos["total"], "aprobadas")


if __name__ == "__main__":
    main()
