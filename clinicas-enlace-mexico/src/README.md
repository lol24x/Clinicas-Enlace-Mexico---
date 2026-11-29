# Código fuente · prototipo funcional del Incremento 1

Proceso principal implementado: **del paciente en la red a su llegada en otra clínica**, en cinco tareas:

| Tarea | Qué hace | Requisitos del SRS 0.2 |
| --- | --- | --- |
| T1 · Encontrar o registrar al paciente | Búsqueda en toda la red, distinguir coincidencias, aviso de posible duplicado | RF-002 a RF-005, RN-001 a RN-003 |
| T2 · Crear la cita | Solo dentro de la disponibilidad y sin traslapes | RF-007, RF-008, RN-004, RN-005 |
| T3 · Trasladar a otra clínica | Horarios libres con hora local, confirmación en una sola operación, aviso si el horario se ocupó | RF-020, RF-021, RN-009, ERR-010 |
| T4 · Recibir al paciente | Agenda de destino con la cita trasladada, llegada y atención | RF-011 a RF-014 |
| T5 · Indicadores | Citas trasladadas y cuántas llegaron (una sola vez por cita) | RF-022, RN-010 |

## Cómo ejecutarlo

Requisito: Python 3.10 o posterior. No usa paquetes externos.

```
python -m src.clinicas.servidor
```

Abre http://localhost:8000. Usuarios ficticios (contraseña `demo1234`): `recepcion.a1` (Puebla), `recepcion.b2` (Cancún), `recepcion.c1` (Oaxaca), `dr.perez`, `dra.ruiz`, `coordinacion`. La base se crea de nuevo con datos ficticios en cada arranque; para conservarla usa `--conservar`.

Para ver el caso del horario ocupado: abre dos ventanas, entra como `recepcion.a1` en una y como `recepcion.b2` en la otra; mientras A confirma el traslado a las 10:30 de Clínica B, crea en B una cita a esa hora.

## Estructura

- `clinicas/db.py` · esquema SQLite y datos ficticios
- `clinicas/logica.py` · reglas de negocio y permisos (aquí se validan, no en la pantalla)
- `clinicas/servidor.py` · API HTTP y archivos estáticos
- `clinicas/static/` · interfaz web
- `clinicas/config.json` · duraciones y límites configurables (CAL-004)

## Decisiones técnicas (Anexo E del SRS)

| Decisión | Elegido | Motivo |
| --- | --- | --- |
| DEC-E1 · Entorno | Python 3 + SQLite + HTML/JS sin frameworks | Corre en cualquier computadora del equipo sin instalar nada |
| DEC-E2 · Arquitectura | Lógica separada del servidor; permisos en el servidor | Se prueba sin navegador; cumple CAL-001 |
| DEC-E3 · Persistencia | SQLite con transacciones `BEGIN IMMEDIATE` | El traslado es atómico y dos reservas simultáneas no se enciman |
| DEC-E4 · Contratos | API JSON `/api/...` con códigos de error del SRS | Los mensajes de error son los acordados |
