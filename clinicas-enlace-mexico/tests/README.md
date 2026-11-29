# Pruebas

Cada caso lleva el número de su criterio de aceptación del SRS (CP-015 corresponde a CA-015). Solo datos ficticios.

```
python -m unittest tests.test_proceso -v        # pruebas automáticas
python -m tests.reporte_pruebas docs/pruebas/resultados.json   # resultados en JSON
python tests/recorrido_capturas.py docs/capturas-app           # recorrido en Chrome (requiere Playwright)
```

Los defectos encontrados y su corrección están en `docs/pruebas/defectos.txt`.
