# ADR 0015 — Ids de operación en el manifiesto y puerta de revisión de candidatos minados

- **Estado:** aceptado
- **Amplía:** [ADR 0004](0004-closed-vocabulary-and-generated-capabilities.md) (capacidades generadas) y diseño §10.3 (M1 y M10)
- **Hitos:** MP3 (contrato del manifiesto), MP8 (puerta de revisión)
- **Fecha:** 2026-12-17

## Contexto

1. Las trazas de la GUI nombran sus acciones con ids de operación (`camera_calibration.raw.load`), no con el
   nombre de la herramienta MCP. El minero los traducía con una tabla escrita a mano en `mining/pipeline.py`,
   en contra de la regla de que K1 se **genera** (AGENTS §4). El manifiesto no traía esos ids.
2. `studio publish` toma todos los `staging/mining/MTH-*.json` y los publica en el canal de desarrollo. Un
   candidato minado de un corpus no debe llegar ahí sin que alguien lo haya mirado.

## Decisión

1. **Cada herramienta del manifiesto puede declarar `operation_ids`** (opcional, ids únicos con formato
   `a.b.c`). Se propagan a `body.operation_ids` de la capacidad. **No forman parte del `capability_digest`**: son
   metadatos de captura, no contrato, y cambiarlos no debe obligar a una nueva release.
2. Una operación pertenece a **una sola** herramienta; si dos la reclaman, el manifiesto no valida.
3. `segment_episodes(..., operation_map=...)` da prioridad al mapa del manifiesto sobre la tabla heredada, que
   queda como respaldo. `operation_coverage` informa qué operaciones vistas en trazas solo resuelve la tabla
   heredada (`legacy_only`) o ninguna (`unresolved`): es la lista que la aplicación debe declarar.
4. **`studio mine-corpus`** mina un único candidato desde varias sesiones y lo escribe en
   `staging/mining/candidates/` con un informe (`MTH-*.report.json`): evidencia, resultado de la puerta,
   reglas de bifurcación contrastadas con los `DIA`, decisiones sin explicar.
5. **`studio review`** lista los candidatos. **`studio review --accept MTH-… --reviewer NOMBRE`** los mueve a
   `staging/mining/` solo si hay un revisor con nombre, el informe dice `promotable` y la puerta de
   ejecutabilidad **se vuelve a ejecutar** en ese momento. El candidato sigue en `draft` con
   `pending_visual_check`; se registra quién y cuándo.

## Límites

- `camera-calibrations` **todavía no exporta `operation_ids`**: el manifiesto actual no los lleva y un test lo
  fija. Mientras tanto, las trazas de la GUI se resuelven con la tabla heredada. MP3 sigue abierto hasta que la
  aplicación los declare y `operation_coverage` salga completa.
- Aceptar un candidato no lo promueve a `reviewed`: eso lo decide el flujo de publicación (ADR 0006).
- `studio mine` (un candidato por traza) sigue existiendo y no pasa por esta puerta.
