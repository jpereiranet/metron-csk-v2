# ADR 0008 — Puntos de decisión y deliberación

- **Estado:** aceptado
- **Documentación de uso y operación:** [docs/DELIBERACION.md](../DELIBERACION.md)
- **Fecha:** 2026-12-16

## Contexto

Metron sabía recuperar procedimientos y evaluar reglas, pero no intervenía en una ejecución en curso:
los hallazgos de la aplicación no llegaban como hechos, los diagnósticos eran prosa y `csk_next_actions`
devolvía el paso siguiente del método con independencia de lo observado. La alternativa de resolver cada
situación con código en la aplicación se descartó: no escala a nuevos fenómenos.

## Decisión

1. Un diagnóstico puede llevar un bloque `deliberation`: acciones que condiciona (`before`), condición de
   activación (`when`, AST de predicados existente), quién decide (`decider`: `agent` o `user`), opciones
   (con los argumentos que aplica cada una) y opción recomendada.
2. `logic/deliberation.py` evalúa esos puntos de forma pura. Veredictos, por precedencia: `error`, `stop`,
   `observe`, `ask`, `choose`, `proceed`. Una condición en `error` nunca autoriza la acción.
3. `POST /v1/tools/csk_deliberate` recibe la acción, los hechos observados y las respuestas dadas. Lo llama
   la aplicación antes de ejecutar un paso, no el agente; no se añade a las herramientas MCP de Metron.
4. Los hechos medidos por la aplicación se nombran `finding.<herramienta>.<ruta>` y su vocabulario se
   **genera** (`scripts/generate_findings_vocabulary.py`), en línea con ADR 0004. El nombre identifica la
   herramienta que puede resolver un valor `unknown`.
5. Una condición `unknown` produce `observe`. La aplicación solo ejecuta por su cuenta herramientas que ella
   misma declara como observación; si no puede observar, continúa.
6. Si Metron no está disponible, la aplicación continúa sin deliberar y lo indica en el resultado.
7. Un punto de decisión puede declararse `delegable` (por defecto, no lo es). Cuando el usuario ha pedido
   trabajar en autonomía, la aplicación envía `autonomous: true` y los puntos delegables sin contestar se
   resuelven con su opción recomendada, marcada como `decided_by: delegation` para que se informe al usuario.
   Una respuesta explícita prevalece, y los puntos no delegables se siguen preguntando. La delegación termina
   al cargar otra captura.

## Criterio de aceptación

Añadir un problema nuevo debe requerir únicamente publicar conocimiento. Verificado con
`knowledge/deliberation/DIA-900001.yaml` (adaptación cromática aproximada), incorporado sin modificar código
de Metron ni de camera-calibrations después de implementar `DIA-000003`.

## Confirmación del usuario

La confirmación es conversacional: el agente pregunta en el chat y transmite la respuesta. Que espere es una
instrucción, no un bloqueo; se ha observado a un agente resolver por sí mismo decisiones con `decider: user`
aplicando la opción recomendada. Se valoró una confirmación en la interfaz de la aplicación y se descartó por
ahora: exige modificar cada aplicación conectada, y que el agente resuelva lo que ve claro es en buena parte
deseable.

En consecuencia, este mecanismo es asistencia a la decisión y no autorización. No sustituye a las reglas de
seguridad o conformidad (ADR 0003, ADR 0007).

## Límites

- Una condición `unknown` que no se puede observar no bloquea.
- Los puntos de decisión publicados son contenido de desarrollo (`auto_dev`, ADR 0006) en el canal `staging`
  y todavía no referencian claims. Deben revisarse y fundamentarse antes de promoverse a `production`.
- Las opciones no incluyen una estimación de su efecto, ni se minan las decisiones tomadas.
- `question` y `label` están en inglés canónico; faltan sus traducciones gestionadas.
- No se ha añadido tarea a `benchmarks/agent_suite.py`: el comportamiento está cubierto por
  `tests/test_deliberation.py` y `tests/test_deliberation_release.py`; la tarea de evaluación con agente queda
  pendiente.
