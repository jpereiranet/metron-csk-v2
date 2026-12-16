# ADR 0010 — Contexto de la pregunta, hechos sobre la llamada y explicaciones consultables

- **Estado:** aceptado
- **Amplía:** [ADR 0008](0008-decision-points-and-deliberation.md) (puntos de decisión) y
  [ADR 0009](0009-alerts-as-facts-and-contains-operator.md) (alertas como hechos)
- **Fecha:** 2026-12-16

## Contexto

Una calibración real conducida por un agente a través del MCP de camera-calibrations mostró cuatro carencias:

1. La pregunta sobre el gradiente de luz llegaba con `status = LIKELY_NONUNIFORMITY` como única evidencia. Los
   datos con los que una persona decide (21 % de caída, severidad alta) existían como hechos, pero no
   formaban parte de la condición y por tanto no se entregaban.
2. No se podía publicar «antes de exportar, si el modelo elegido no cabe en el formato»: depende de los
   argumentos de la llamada que está a punto de hacerse, que no son el resultado de ninguna herramienta, y la
   opción recomendada necesita un valor que solo se conoce en ese momento (cuál es el mejor modelo que sí cabe).
3. Preguntar a `csk_lookup` por qué se recomienda algo no devolvía el punto de decisión: su razonamiento no se
   indexaba, se redactaba entero en `decision_only` y las palabras de relleno pesaban como las demás.
4. Si el token caducaba a mitad de una sesión de trabajo, la aplicación seguía ejecutando sin puntos de
   decisión y lo indicaba en una nota, después de haber actuado.

## Decisión

1. **Contexto.** Un punto de decisión puede declarar `show`: una lista de `{var, label}`. Una decisión
   pendiente incluye en `context` esos hechos con su valor, omitiendo los que no se han observado. `show` no
   interviene en la activación, no provoca `observe` y va vacío en `eval_only`. Las variables deben existir en
   el vocabulario.
2. **Argumentos tomados de un hecho.** El valor de un argumento de una opción puede ser
   `{"fact": <var_name>}`. Se resuelve al aplicar la opción. Si el hecho no se ha observado, el veredicto es
   `error`: la acción no se ejecuta con un argumento ausente.
3. **Hechos sobre la llamada.** `finding.request.<herramienta>.<ruta>` describe la llamada que está a punto de
   ejecutarse. Los aporta la aplicación junto con la consulta; ninguna herramienta los produce. Un punto cuya
   condición queda `unknown` por faltar uno de ellos no es aplicable y no produce `observe`: es el caso de una
   versión de la aplicación que no describe esa llamada.
4. **Explicaciones.** La proyección pública de un punto de decisión es `question`, `rationale`, `recommended` y
   `options` con `id`, `label` y `actor`. Forma parte del cuerpo servido en `bounded` y `decision_only`, se
   indexa en la búsqueda y acompaña a los resultados de `csk_lookup` como `decision`. Nunca incluye `when`,
   `show` ni `arguments`. En `eval_only` no existe.
5. **Búsqueda.** `csk_lookup` devuelve solo entidades aplicables a la aplicación de la sesión, descarta
   palabras de relleno, compara por una raíz aproximada y pondera cada término por su rareza.
6. **Pérdida de Metron.** ADR 0008 establecía que sin Metron la aplicación funciona igual. Se restringe: eso
   vale mientras Metron no haya contestado nunca en el proceso. Si ya estaba en uso, o si la sesión ha
   caducado, el punto de control no ejecuta la acción y devuelve `DELIBERATION_UNAVAILABLE`. Se continúa sin
   Metron solo tras `csk_continue_without_decisions`, que termina al cambiar de captura o cuando Metron vuelve
   a contestar.

## Consecuencias

- El código de Metron se despliega **antes** de publicar la release que usa `{"fact": …}` o
  `finding.request.*`. Un servidor anterior inyectaría el objeto `{"fact": …}` como argumento y pediría
  observar una herramienta llamada `request`.
- El orden entre actualizar la aplicación y publicar no importa: una aplicación que no describe la llamada
  no recibe esos puntos, y una release sin ellos descarta esos hechos.
- `question` y `rationale` pasan a ser visibles para quien puede buscar la entidad, no solo para quien
  provoca la pregunta. No deben contener umbrales que se quieran reservar; para eso está `eval_only`.
- La búsqueda sigue siendo léxica y en inglés. Las descripciones de `csk_lookup` piden al agente que formule
  la consulta en inglés.
- El permiso para continuar sin Metron se concede por conversación, con la misma limitación descrita en
  ADR 0008: es una instrucción al agente y no un control de autorización.
- No se ha añadido tarea a `benchmarks/agent_suite.py`: el comportamiento está cubierto por
  `tests/test_deliberation.py`, `tests/test_lookup_explanations.py` y los tests del punto de control en
  camera-calibrations; la evaluación con un agente real sigue pendiente, como en ADR 0008 y 0009.
