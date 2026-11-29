"""Recorre el proceso principal en el navegador y guarda una captura por paso.

Uso: con el servidor corriendo en http://localhost:8765 (base recién creada):
     python tests/recorrido_capturas.py docs/capturas-app
Requiere Playwright y Google Chrome. Es una prueba de extremo a extremo con datos ficticios.
"""
import json
import os
import sys
import urllib.request
from http.cookiejar import CookieJar

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8765"
SALIDA = sys.argv[1] if len(sys.argv) > 1 else "capturas"
os.makedirs(SALIDA, exist_ok=True)


def api_como(usuario):
    jar = CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def llamar(ruta, datos=None):
        req = urllib.request.Request(BASE + ruta, data=None if datos is None else json.dumps(datos).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            return json.loads(op.open(req).read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())
    llamar("/api/sesion", {"usuario": usuario, "password": "demo1234"})
    return llamar


def entrar(pag, usuario):
    pag.goto(BASE)
    pag.fill("input[name=usuario]", usuario)
    pag.fill("input[name=password]", "demo1234")
    pag.click("text=Entrar")
    pag.wait_for_selector("#salir")


def foto(pag, nombre):
    pag.screenshot(path=os.path.join(SALIDA, nombre + ".png"), full_page=True)
    print("captura", nombre)


with sync_playwright() as p:
    nav = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    a = nav.new_context(viewport={"width": 1280, "height": 860}).new_page()
    entrar(a, "recepcion.a1")
    # Tarea 1: encontrar al paciente con dos coincidencias
    a.fill("#q", "María Hernández")
    a.click("form#fb >> text=Buscar")
    a.wait_for_selector(".pac")
    foto(a, "01_busqueda_dos_coincidencias")
    a.click(".pac:has-text('P-000001') >> button")
    a.wait_for_selector("text=Trasladar a otra clínica")
    foto(a, "02_paciente_y_su_cita")
    # Tarea 1b: registro con aviso de duplicado
    a.click("#nuevo")
    a.fill("input[name=nombres]", "Maria")
    a.fill("input[name=primer_apellido]", "Hernandez")
    a.fill("input[name=segundo_apellido]", "Ruiz")
    a.fill("input[name=fecha_nacimiento]", "1990-03-15")
    a.fill("input[name=telefono]", "9515550199")
    a.click("form#fr >> text=Guardar")
    a.wait_for_selector("text=Posible duplicado")
    foto(a, "03_aviso_posible_duplicado")
    a.click("text=Es la misma persona")
    a.wait_for_selector("text=Se usará el registro existente")
    # Tarea 3: horarios libres en Clínica B
    a.click("text=Trasladar a otra clínica")
    a.wait_for_selector(".slot")
    a.select_option("#cd", "B")
    a.wait_for_selector(".alerta:has-text('Cancún')")
    foto(a, "04_horarios_libres_destino")
    a.click(".slot:has-text('10:30')")
    a.wait_for_selector("text=Confirmar traslado")
    a.fill("#mo", "Ausencia del Dr. Pérez; la paciente acepta Cancún")
    foto(a, "05_confirmar_traslado")
    # Otra recepción toma ese horario justo antes de confirmar
    b_api = api_como("recepcion.b2")
    fecha = a.evaluate("proximoJueves()")
    r = b_api("/api/citas", {"paciente": "P-000005", "profesional": "PRO-B1", "fecha": fecha, "hora": "10:30", "tipo": "SEGUIMIENTO"})
    print("otra recepción tomó el horario:", r)
    a.click("#ok")
    a.wait_for_selector("text=acaba de ocuparse")
    foto(a, "06_horario_ocupado_cita_original_vigente")
    a.click(".slot:has-text('11:00')")
    a.wait_for_selector("text=Confirmar traslado")
    a.fill("#mo", "Ausencia del Dr. Pérez; la paciente acepta Cancún")
    a.click("#ok")
    a.wait_for_selector("text=Traslado confirmado")
    foto(a, "07_traslado_confirmado_historial")
    # Tarea 4: recepción de destino registra la llegada
    b = nav.new_context(viewport={"width": 1280, "height": 760}).new_page()
    entrar(b, "recepcion.b2")
    b.click("#menu >> text=Agenda")
    b.wait_for_selector("text=Trasladada desde")
    foto(b, "08_agenda_destino_cita_trasladada")
    b.click("tr:has-text('Trasladada desde') >> text=Registrar llegada")
    b.wait_for_selector("text=Estado actualizado")
    foto(b, "09_llegada_registrada")
    # Médico de destino atiende: la llegada debe contar una sola vez
    m = nav.new_context(viewport={"width": 1280, "height": 700}).new_page()
    entrar(m, "dra.ruiz")
    m.click("text=Iniciar atención")
    m.wait_for_selector("text=Finalizar")
    m.click("text=Finalizar")
    m.wait_for_selector("text=Estado actualizado")
    foto(m, "10_agenda_medico_finalizada")
    # Tarea 5: indicadores
    c = nav.new_context(viewport={"width": 1280, "height": 600}).new_page()
    entrar(c, "coordinacion")
    c.wait_for_selector(".kpi")
    foto(c, "11_indicadores_traslado")
    nav.close()
print("recorrido completo")
