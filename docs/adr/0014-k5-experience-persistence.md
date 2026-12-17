# ADR 0014 — Persistencia de la experiencia K5 y revisión de métodos

- **Estado:** aceptado
- **Amplía:** diseño §10.5 (cierre del bucle con el agente) y §14 (tablas de ejecución solo de inserción)
- **Hito:** MP9
- **Fecha:** 2026-12-17

## Contexto

`csk_runtime.step_runs` y `csk_runtime.outcomes` existían desde la migración 004 pero **ningún código las
escribía**: el motor guardaba sesiones, hechos, planes y evaluaciones, y la confianza por método
(`K5ConfidenceTracker`) vivía solo en memoria. Sin esas filas, el paso de un método de `curated` a
`agent_validated` y las propuestas de revisión por divergencia no tenían de dónde partir.

## Decisión

1. **Se reutilizan `step_runs` y `outcomes`.** No se crea una tabla de ejecuciones paralela. La migración
   `008_runtime_experience.sql` solo les añade vocabularios cerrados: `final_status` ∈ {`completed`, `failed`,
   `abandoned`} y `acceptance_result` ∈ {`passed`, `failed`, `not_applicable`}.
2. **Nueva tabla `csk_runtime.revision_proposals`**, solo de inserción, con una clave única por (método, versión,
   tipo, herramienta, nº de ejecuciones): repetir el análisis no duplica la propuesta.
3. **Una ejecución está *verificada* cuando** terminó `completed`, todo paso que informó un veredicto de
   aceptación lo pasó y al menos uno dijo `passed`. Una ejecución cuyos pasos nunca informaron aceptación no está
   verificada: «completado» no es «verificado» (§10.5).
4. **La promoción es una recomendación.** `review_method` devuelve el origen al que debería pasar el método
   (`agent_validated`) o `None`. No modifica nada: las versiones son inmutables y una versión nueva es decisión
   humana.
5. **Las trazas solo generan filas si pertenecen a un plan de Metron.** `mining/outcomes.py` exige un `plan_id`
   UUID; los demás (ids locales de la aplicación, el corpus sintético) se informan como omitidos y nunca se
   convierten. Los pasos necesitan marca de tiempo (`started_at` es obligatorio): sin ella se conserva el
   resultado y se omiten los pasos. `store/experience.py` comprueba además que el plan exista antes de insertar y
   lo informa si no.
6. **Un resultado ya informado no se sobrescribe.** `outcomes` tiene `plan_id` como clave primaria; el primero
   gana (`ON CONFLICT DO NOTHING`) y se cuenta en `already_reported`. Corregirlo exigiría cambiar la clave, y
   queda fuera de este ADR.
7. **SQL crudo con psycopg, sin ORM** (AGENTS §8). El llamador es dueño de la transacción y, donde aplique, del
   contexto de seguridad.

## Consecuencias

- El bucle K5 puede alimentarse de ejecuciones reales y producir propuestas persistentes.
- Cambia la lista exacta de migraciones que comprueba `tests/test_store_postgres.py`.

## Límites

- **Las consultas se han validado solo sintácticamente** (analizador de PostgreSQL) y con un cursor simulado. Las
  pruebas contra PostgreSQL (`pg_*` en `tests/test_store_experience.py`) están escritas pero **no se han
  ejecutado**: no había base disponible. Hasta ejecutarlas con `TEST_DATABASE_URL` no debe darse por probada la
  semántica del SQL ni de la migración 008.
- `step_runs.ended_at` no se rellena desde las trazas, así que la duración de una ejecución queda en 0.
- Nada en el servicio escribe todavía `outcomes` en producción: falta decidir cómo la aplicación informa el
  cierre de una ejecución (nueva herramienta o ruta). Esa decisión cambia la API y requiere su propio ADR.
- `ORDER BY version DESC` al resolver el nombre de la herramienta compara texto, no versiones semánticas.
