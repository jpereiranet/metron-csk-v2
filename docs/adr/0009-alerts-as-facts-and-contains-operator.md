# ADR 0009 — Alertas como hechos y operador `contains`

- **Estado:** aceptado
- **Amplía:** [ADR 0003](0003-four-valued-fail-closed-logic.md) (operadores cerrados) y
  [ADR 0008](0008-decision-points-and-deliberation.md) (puntos de decisión)
- **Fecha:** 2026-12-16

## Contexto

El punto de control de la aplicación solo convertía en hechos los valores escalares de `data`. Los avisos,
que la aplicación emite como listas de mensajes, y los estados de etapa no llegaban a Metron, de modo que no
se podía publicar un punto de decisión del tipo «si aparece tal aviso, pregunta». Aunque hubieran llegado, el
conjunto cerrado de operadores no permitía condicionar sobre el contenido de una lista de cadenas: `count`
solo cuenta, y `any`/`all` operan sobre colecciones con campos declarados.

Además, con más de un punto de decisión sobre la misma acción, un punto que no se puede evaluar produce
`observe` mientras otro está pendiente de respuesta, y ADR 0008 §5 («si no puede observar, continúa») podía
leerse como autorización para ejecutar la acción sin contestar al segundo.

## Decisión

1. Se añade el operador `{"op": "contains", "var": <lista>, "value": <cadena>}` al conjunto cerrado. Es `true`
   si algún elemento de la lista contiene `value`, sin distinguir mayúsculas, y `false` si ninguno lo contiene
   (incluida la lista vacía). Variable ausente o nula: `unknown`. Un valor que no es una lista de cadenas:
   `error`. `value` no puede estar en blanco y la variable debe declararse con tipo `list`.
2. La coincidencia es por subcadena porque los avisos de las aplicaciones mezclan códigos y frases con cifras
   (`WHITE_BALANCE_INVALID_GAINS`, `Clipped/saturated pixels (6.2%) exceed 5%.`). No se admiten expresiones
   regulares.
3. Las listas de cadenas del `data` de un resultado son hechos `finding.<herramienta>.<ruta>` de tipo `list`.
4. Los avisos acumulados de la sesión de la aplicación y el estado de cada etapa se envían en cada consulta,
   leídos en ese momento, como `finding.session.warnings` (`list`) y `finding.session.statuses.<etapa>`
   (`string`).
5. `observe` no anula las decisiones pendientes. La respuesta del motor incluye `decisions` también cuando el
   veredicto es `observe`; una aplicación que no puede obtener los hechos que faltan debe plantear esas
   decisiones antes de ejecutar. Solo si no hay ninguna puede continuar, y en ese caso lo indica en el
   resultado. La precedencia de veredictos no cambia.

## Consecuencias

- El operador requiere desplegar el código de Metron **antes** de publicar una release que lo use.
- Las variables `finding.session.*` se descartan hasta que se publique una release con el vocabulario nuevo.
- Un punto que condiciona sobre el texto de un aviso deja de activarse si la aplicación cambia la redacción.
  Cuando exista un código estable, se debe condicionar sobre el código.
- `finding.session.warnings` es acumulativo dentro de una captura: un aviso sigue presente hasta que se carga
  otra.
- No se ha añadido tarea a `benchmarks/agent_suite.py`: el comportamiento está cubierto por
  `tests/test_deliberation.py` y por los tests del punto de control en camera-calibrations; la evaluación con
  un agente real sigue pendiente, como en ADR 0008.
