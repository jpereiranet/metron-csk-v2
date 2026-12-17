# ADR 0012 — La deliberación queda registrada en la traza

- **Estado:** aceptado
- **Amplía:** [ADR 0008](0008-decision-points-and-deliberation.md) (puntos de decisión)
- **Hito:** MP1 (minería de trazas, véase `docs/00_ROADMAP.md`)
- **Fecha:** 2026-12-17

## Contexto

El ADR 0008 dejó anotado que «no se minan las decisiones tomadas». La traza que consume el minero (`TraceStepEvent`)
conserva la herramienta ejecutada y el estado antes y después, pero no que un punto de decisión intervino, qué
opciones ofreció, cuál recomendó ni quién eligió. Sin eso, la minería de procesos solo ve el camino tomado: no
distingue una decisión de una coincidencia, no ve las alternativas descartadas y no puede contrastar los `DIA`
curados con lo que ocurre en las ejecuciones.

## Decisión

1. Un evento de traza puede llevar `extensions.csk_m7.deliberations`: una lista de registros, uno por punto de
   decisión que condicionó el paso. Esquema: `schemas/trace-deliberation.schema.json`.
2. Un registro contiene `decision_id`, `decider`, `options_offered`, `recommended`, `chosen_option`, `decided_by`
   (`answer` o `delegation`), `facts` (la evidencia vigente) y, opcionalmente, `release_id`.
3. Una decisión mostrada y nunca resuelta se registra con `chosen_option: null` y `decided_by: null`. Es una
   decisión **abandonada**, no una elección; la minería la trata como tal (§10.4).
4. `logic/deliberation.py` amplía cada entrada de `applied` con `decider`, `options_offered`, `recommended` y
   `evidence`, de modo que la aplicación pueda construir el registro sin conservar la respuesta de una llamada
   anterior. El cambio es aditivo: ningún campo existente cambia de significado ni la decisión que se toma.
5. `mining/deliberation_trace.py` interpreta los registros. Un registro mal formado se **informa**
   (`TraceStepEvent.deliberation_issues`) y no se descarta en silencio ni se repara por conjetura. Un registro
   inválido no invalida el resto del evento.
6. La captura es responsabilidad de la aplicación (`trace_bridge` en `camera-calibrations`); este repositorio fija
   el contrato y la lectura.

## Consecuencias

- Habilita MP6: contrastar las bifurcaciones minadas con los `DIA` curados y medir cuántas veces se siguió la
  recomendación (`DeliberationRecord.followed_recommendation`).
- La determinación de la decisión no cambia, de modo que la misma release y los mismos hechos siguen dando la misma
  decisión.

## Límites

- `trace_bridge` en `camera-calibrations` **todavía no emite** estos registros. Hasta entonces, ninguna traza real
  los contiene y solo las fixtures de prueba los ejercitan.
- No se registra una estimación del efecto de las opciones descartadas: el motor tampoco la calcula (ADR 0008).
- El minero aún no consume los registros más allá de leerlos; el uso estadístico es el hito MP6.
