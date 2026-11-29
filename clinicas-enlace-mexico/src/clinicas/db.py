"""Base de datos SQLite: esquema y datos ficticios de demostración.

Todos los pacientes, profesionales, clínicas y usuarios de este archivo son ficticios (RES-001).
"""
import datetime as dt
import hashlib
import os
import sqlite3

ESQUEMA = """
CREATE TABLE IF NOT EXISTS clinicas (
    id TEXT PRIMARY KEY, nombre TEXT NOT NULL, ciudad TEXT NOT NULL, estado TEXT NOT NULL,
    utc_offset INTEGER NOT NULL, zona TEXT NOT NULL, direccion TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usuarios (
    usuario TEXT PRIMARY KEY, nombre TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('RECEPCION','MEDICO','ADMIN','COORDINACION')),
    clinica TEXT REFERENCES clinicas(id), sal TEXT NOT NULL, hash TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS sesiones (token TEXT PRIMARY KEY, usuario TEXT NOT NULL, expira TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS profesionales (
    id TEXT PRIMARY KEY, nombre TEXT NOT NULL, clinica TEXT NOT NULL REFERENCES clinicas(id), usuario TEXT);
CREATE TABLE IF NOT EXISTS disponibilidad (
    profesional TEXT NOT NULL REFERENCES profesionales(id), dia_semana INTEGER NOT NULL,
    inicio TEXT NOT NULL, fin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pacientes (
    id TEXT PRIMARY KEY, nombres TEXT NOT NULL, primer_apellido TEXT NOT NULL, segundo_apellido TEXT,
    fecha_nacimiento TEXT NOT NULL, telefono TEXT NOT NULL, curp TEXT UNIQUE, correo TEXT,
    clinica_origen TEXT NOT NULL REFERENCES clinicas(id), nombre_normalizado TEXT NOT NULL,
    registrado_por TEXT NOT NULL, fecha_alta TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_pac_nombre ON pacientes(nombre_normalizado, fecha_nacimiento);
CREATE TABLE IF NOT EXISTS decisiones_duplicado (
    paciente_nuevo TEXT, candidato TEXT NOT NULL, decision TEXT NOT NULL, usuario TEXT NOT NULL, instante TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS citas (
    folio TEXT PRIMARY KEY, paciente TEXT NOT NULL REFERENCES pacientes(id), clinica TEXT NOT NULL REFERENCES clinicas(id),
    profesional TEXT NOT NULL REFERENCES profesionales(id),
    tipo TEXT NOT NULL CHECK (tipo IN ('PRIMERA_VEZ','SEGUIMIENTO')),
    fecha TEXT NOT NULL, hora TEXT NOT NULL, duracion INTEGER NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('PROGRAMADA','LLEGO','EN_ATENCION','FINALIZADA','CANCELADA','NO_ASISTIO','TRASLADADA')),
    observacion TEXT, hora_llegada TEXT, cita_origen TEXT, cita_destino TEXT);
CREATE INDEX IF NOT EXISTS ix_citas_prof ON citas(profesional, fecha);
CREATE TABLE IF NOT EXISTS historial (
    id INTEGER PRIMARY KEY AUTOINCREMENT, folio TEXT NOT NULL, accion TEXT NOT NULL, anterior TEXT, nuevo TEXT,
    usuario TEXT NOT NULL, instante TEXT NOT NULL, motivo TEXT, clinica_origen TEXT, clinica_destino TEXT);
"""


def hash_password(password, sal=None):
    sal = sal or os.urandom(16).hex()
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(sal), 120_000).hex()
    return sal, h


def conectar(ruta):
    con = sqlite3.connect(ruta, timeout=10, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def proximo_dia(base, dia_semana):
    """Primer día con ese número de semana (0 = lunes) a partir de mañana."""
    d = base + dt.timedelta(days=1)
    while d.weekday() != dia_semana:
        d += dt.timedelta(days=1)
    return d


def crear(ruta, hoy=None, con_demo=True):
    """Crea la base. Si con_demo, carga los datos ficticios de la demostración."""
    if ruta != ":memory:" and os.path.exists(ruta):
        os.remove(ruta)
    con = conectar(ruta)
    con.executescript(ESQUEMA)
    if con_demo:
        cargar_demo(con, hoy or dt.date.today())
    return con


def cargar_demo(con, hoy):
    from . import logica  # normalizar nombres igual que la lógica
    clinicas = [
        ("A", "Clínica A", "Puebla", "Puebla", -6, "UTC−6", "Av. Ficticia 10, Puebla (dirección de prueba)"),
        ("B", "Clínica B", "Cancún", "Quintana Roo", -5, "UTC−5", "Av. Ficticia 120, Cancún (dirección de prueba)"),
        ("C", "Clínica C", "Oaxaca", "Oaxaca", -6, "UTC−6", "Calle Ficticia 45, Oaxaca (dirección de prueba)"),
    ]
    con.executemany("INSERT INTO clinicas VALUES (?,?,?,?,?,?,?)", clinicas)
    usuarios = [
        ("recepcion.a1", "Recepción A (ficticia)", "RECEPCION", "A"),
        ("recepcion.b2", "Recepción B (ficticia)", "RECEPCION", "B"),
        ("recepcion.c1", "Recepción C (ficticia)", "RECEPCION", "C"),
        ("dr.perez", "Dr. Pérez (ficticio)", "MEDICO", "A"),
        ("dra.ruiz", "Dra. Ruiz (ficticia)", "MEDICO", "B"),
        ("coordinacion", "Coordinación nacional (ficticia)", "COORDINACION", None),
    ]
    for u, n, r, c in usuarios:
        sal, h = hash_password("demo1234")
        con.execute("INSERT INTO usuarios VALUES (?,?,?,?,?,?,1)", (u, n, r, c, sal, h))
    profesionales = [("PRO-A1", "Dr. Pérez", "A", "dr.perez"), ("PRO-A2", "Dra. Luna", "A", None),
                     ("PRO-B1", "Dra. Ruiz", "B", "dra.ruiz"), ("PRO-B2", "Dr. Soto", "B", None),
                     ("PRO-C1", "Dra. Vela", "C", None), ("PRO-C2", "Dr. Ortiz", "C", None)]
    con.executemany("INSERT INTO profesionales VALUES (?,?,?,?)", profesionales)
    bloques = {"PRO-A1": [("09:00", "14:00")], "PRO-A2": [("15:00", "19:00")],
               "PRO-B1": [("09:00", "14:00")], "PRO-B2": [("12:00", "18:00")],
               "PRO-C1": [("08:00", "13:00")], "PRO-C2": [("16:00", "19:00")]}
    for pro, bs in bloques.items():
        for dia in range(5):
            for ini, fin in bs:
                con.execute("INSERT INTO disponibilidad VALUES (?,?,?,?)", (pro, dia, ini, fin))
    ahora = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    pacientes = [
        ("P-000001", "María", "Hernández", "Ruiz", "1990-03-15", "9515550199", "HERM900315MPLRZR01", None, "A"),
        ("P-000002", "María", "Hernández", "Ruiz", "1985-11-02", "9515554471", None, None, "C"),
        ("P-000003", "Jorge", "Cruz", "Méndez", "1987-04-12", "9515550142", None, None, "A"),
        ("P-000004", "Rosa", "Díaz", None, "1979-08-30", "9985550110", None, None, "B"),
        ("P-000005", "Luis", "Martínez", None, "1995-01-21", "9985550177", None, None, "B"),
    ]
    for p in pacientes:
        norm = logica.normalizar(" ".join(x for x in p[1:4] if x))
        con.execute("INSERT INTO pacientes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", p + (norm, "demo", ahora))
    jueves = proximo_dia(hoy, 3).isoformat()
    citas = [
        ("F-000001", "P-000001", "A", "PRO-A1", "SEGUIMIENTO", jueves, "10:00", 30),
        ("F-000002", "P-000004", "B", "PRO-B1", "SEGUIMIENTO", jueves, "09:30", 30),
        ("F-000003", "P-000005", "B", "PRO-B2", "SEGUIMIENTO", jueves, "13:00", 30),
        ("F-000004", "P-000003", "A", "PRO-A1", "PRIMERA_VEZ", jueves, "11:00", 60),
    ]
    for c in citas:
        con.execute("INSERT INTO citas (folio,paciente,clinica,profesional,tipo,fecha,hora,duracion,estado) "
                    "VALUES (?,?,?,?,?,?,?,?,'PROGRAMADA')", c)
        con.execute("INSERT INTO historial (folio,accion,nuevo,usuario,instante) VALUES (?,?,?,?,?)",
                    (c[0], "CREADA", "PROGRAMADA", "demo", ahora))
