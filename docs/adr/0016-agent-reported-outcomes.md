# ADR 0016 — El agente informa del resultado de un plan

- **Estado:** aceptado
- **Amplía:** ADR 0014 (persistencia de la experiencia K5), que dejó pendiente cómo llega el resultado
- **Fecha:** 2026-12-18

## Contexto

El servicio guardaba los planes pero nada escribía `csk_runtime.outcomes`: el bucle K5 no podía alimentarse
de ejecuciones reales.

## Decisión

1. Nueva herramienta `csk_report_outcome` (HTTP y MCP). `csk_report` sigue siendo el informe por plantilla.
2. Solo se informa un plan emitido **en la misma sesión**, **una vez**, con pasos y herramientas de ese plan.
   Un informe inválido no escribe nada. `final_status` ∈ {`completed`, `failed`, `abandoned`}.
3. Se escriben `outcomes` y `step_runs` con el rol de servicio (solo inserción).
4. `acceptance_result` y `quality` son **declaración del agente**, no hechos atestiguados (ADR 0007). Solo
   alimentan la recomendación de promoción del ADR 0014, que decide una persona. No intervienen en ninguna
   regla de seguridad ni de conformidad.
5. No se guardan argumentos ni estado por paso: el agente no los envía.

## Límites

- Las sesiones viven en la memoria del proceso: tras reiniciar el servidor, un plan anterior ya no se puede
  informar.
- `started_at` es la hora del informe, no la de cada paso; las duraciones quedan sin medir.
- La escritura en PostgreSQL está probada en una base temporal (`test_engine_backend_parity.py`), igual que las
  consultas de revisión del ADR 0014 (`pg_*` en `test_store_experience.py`). La ruta HTTP y el MCP, no.
