"""Servidor web del prototipo funcional. Solo usa la biblioteca estándar de Python 3.10+.

Uso:  python -m src.clinicas.servidor          (desde la raíz del repositorio)
Abre  http://localhost:8000  · usuarios ficticios con contraseña demo1234.
"""
import json
import mimetypes
import os
import sys
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import db
from .logica import ErrorNegocio, Sistema

AQUI = os.path.dirname(os.path.abspath(__file__))
ESTATICOS = os.path.join(AQUI, "static")


def crear_manejador(sistema):
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            sys.stderr.write("%s %s\n" % (self.command, self.path))

        # ---------------- utilidades
        def _json(self, codigo, cuerpo, cookie=None):
            datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            if cookie is not None:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(datos)

        def _token(self):
            c = SimpleCookie(self.headers.get("Cookie", ""))
            return c["sesion"].value if "sesion" in c else None

        def _usuario(self):
            return sistema.usuario_de_token(self._token())

        def _cuerpo(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def _ejecutar(self, fn):
            try:
                self._json(200, fn())
            except ErrorNegocio as e:
                self._json(e.http, {"error": e.codigo, "mensaje": e.mensaje, **e.datos})
            except Exception as e:  # ERR-009: sin detalles técnicos para el usuario
                sys.stderr.write("ERROR %r\n" % e)
                self._json(500, {"error": "ERR-009", "mensaje": "No se pudo completar la operación"})

        # ---------------- rutas
        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            ruta = url.path
            if not ruta.startswith("/api/"):
                return self._estatico(ruta)
            rutas = {
                "/api/sesion": lambda: sistema.perfil(self._usuario()),
                "/api/clinicas": lambda: (self._usuario(), sistema.clinicas())[1],
                "/api/profesionales": lambda: sistema.profesionales(self._usuario()),
                "/api/pacientes": lambda: sistema.buscar_pacientes(self._usuario(), q.get("q")),
                "/api/horarios": lambda: sistema.horarios_libres(self._usuario(), q.get("clinica"), q.get("fecha"), q.get("tipo", "SEGUIMIENTO")),
                "/api/agenda": lambda: sistema.agenda(self._usuario(), q.get("fecha")),
                "/api/indicadores": lambda: sistema.indicadores(self._usuario(), q.get("desde"), q.get("hasta")),
            }
            if ruta in rutas:
                return self._ejecutar(rutas[ruta])
            partes = ruta.strip("/").split("/")
            if len(partes) == 4 and partes[1] == "pacientes" and partes[3] == "citas":
                return self._ejecutar(lambda: sistema.citas_de_paciente(self._usuario(), partes[2]))
            if len(partes) == 4 and partes[1] == "citas" and partes[3] == "historial":
                return self._ejecutar(lambda: sistema.historial(self._usuario(), partes[2]))
            self._json(404, {"error": "ERR-001", "mensaje": "No encontrado"})

        def do_POST(self):
            ruta = urlparse(self.path).path
            b = self._cuerpo()
            if ruta == "/api/sesion":
                try:
                    token, perfil = sistema.iniciar_sesion(b.get("usuario", ""), b.get("password", ""))
                    return self._json(200, perfil, "sesion=%s; HttpOnly; SameSite=Strict; Path=/" % token)
                except ErrorNegocio as e:
                    return self._json(e.http, {"error": e.codigo, "mensaje": e.mensaje})
            if ruta == "/api/sesion/salir":
                sistema.cerrar_sesion(self._token())
                return self._json(200, {"ok": True}, "sesion=; Max-Age=0; Path=/")
            if ruta == "/api/pacientes":
                return self._ejecutar(lambda: sistema.registrar_paciente(self._usuario(), b, b.get("decision"), b.get("candidato")))
            if ruta == "/api/citas":
                return self._ejecutar(lambda: sistema.crear_cita(self._usuario(), b.get("paciente"), b.get("profesional"),
                                                                 b.get("fecha"), b.get("hora"), b.get("tipo"), b.get("observacion")))
            partes = ruta.strip("/").split("/")
            if len(partes) == 4 and partes[1] == "citas":
                folio, accion = partes[2], partes[3]
                if accion == "trasladar":
                    return self._ejecutar(lambda: sistema.trasladar(self._usuario(), folio, b.get("clinica"), b.get("profesional"),
                                                                    b.get("fecha"), b.get("hora"), b.get("motivo")))
                if accion in ("llegada", "iniciar", "finalizar"):
                    return self._ejecutar(lambda: sistema.cambiar_estado(self._usuario(), folio, accion.upper()))
            self._json(404, {"error": "ERR-001", "mensaje": "No encontrado"})

        def _estatico(self, ruta):
            nombre = "index.html" if ruta in ("/", "") else ruta.lstrip("/")
            archivo = os.path.normpath(os.path.join(ESTATICOS, nombre))
            if not archivo.startswith(ESTATICOS) or not os.path.isfile(archivo):
                return self._json(404, {"error": "ERR-001", "mensaje": "No encontrado"})
            datos = open(archivo, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(archivo)[0] or "text/plain") + "; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

    return Manejador


def main():
    ruta_db = os.environ.get("CLINICAS_DB", os.path.join(AQUI, "clinicas_demo.sqlite3"))
    puerto = int(os.environ.get("PORT", "8000"))
    if "--conservar" not in sys.argv or not os.path.exists(ruta_db):
        db.crear(ruta_db)                     # datos ficticios nuevos en cada arranque
    servidor = ThreadingHTTPServer(("127.0.0.1", puerto), crear_manejador(Sistema(ruta_db)))
    print("Clínicas Enlace México · prototipo funcional en http://localhost:%d (datos ficticios)" % puerto)
    servidor.serve_forever()


if __name__ == "__main__":
    main()
