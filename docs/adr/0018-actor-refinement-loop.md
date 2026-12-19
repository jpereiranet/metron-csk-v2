# ADR 0018 — Un actor determinista lleva el bucle de cada tarea

- **Estado:** propuesto
- **Amplía:** ADR 0003 (cuatro valores, fallo cerrado), ADR 0008 (puntos de decisión)
- **Fecha:** 2026-12-18

## Contexto

Metron aconseja y filtra, pero nadie mantiene el objetivo, comprueba el resultado de cada paso ni prueba otra vía
cuando algo falla. Análisis en [ARQUITECTURA_DELIBERATIVA.md](../ARQUITECTURA_DELIBERATIVA.md).

## Decisión

1. **Dos piezas.** La decisión (`metron_csk/logic/actor.py`) es una función pura en Metron. El conductor
   (`packages/metron-actor`) se ejecuta en el proceso MCP de cada aplicación, sin dependencias, y no decide.
2. **Dominio como datos.** Una tarea declara su condición de cumplimiento (`done`) y uno o varios métodos. Un
   método declara aplicabilidad (`when`), pasos (`do`, `task`, `ask`) e intentos máximos.
3. **Estado serializable.** El conductor guarda el estado (pila, hechos, intentos) y lo envía en cada petición.
   Contiene identificadores de tareas y métodos, no sus condiciones.
4. **Reglas de recorrido:**
   - Una tarea solo se cierra si `done` es cierto con hechos observados.
   - `done` o `when` desconocidos hacen observar el dato si hay comando para ello; nunca cuentan como ciertos.
   - Una condición en `error` detiene el recorrido.
   - Cada método tiene intentos limitados, así que el recorrido termina.
   - Un comando puede declarar qué hechos invalida.
   - Un cambio externo (el usuario actúa en la interfaz) reinicia la pila y los intentos; las tareas ya
     cumplidas se cierran sin repetirse.
5. El conductor vive en `packages/`, fuera de `src/metron_csk`, para instalarse en una aplicación sin las
   dependencias del servidor.

## Consecuencias y límites

- Todavía **no hay** construcción «comparar y elegir» ni conservación del mejor candidato.
- `csk_plan` y `csk_next_actions` siguen como están; se retirarán cuando el actor cubra su función.
- El estado llega del cliente. Sirve para guiar, no como prueba de conformidad: esta sigue exigiendo hechos
  atestiguados (ADR 0007).

## Primer dominio: G0

`knowledge/domains/camera_calibration.g0.yaml`, recorrido con una aplicación simulada (`tests/test_domain_g0.py`).

- Las guardas de captura no se copian: siguen siendo puntos de decisión. La aplicación las plantea como
  excepción al ejecutar el comando, y el conductor reanuda una vez resueltas.
- Elegir modelo no necesita «comparar»: el ajuste de la aplicación ya compara y entrega el mejor.
- `describe_export` no es una herramienta: el adaptador debe servirla con
  `describe_request("export_stage_09_profile")`, que ya existe en la aplicación.
- Fuera de esta versión: comprobación con conjunto independiente, diagnóstico de causas cuando la media supera
  2 (solo se pregunta) y un motivo de fallo más explícito que «sin método aplicable».
- El peor parche es el del modelo seleccionado y la media la del mejor por validación cruzada. Coinciden
  cuando se exporta el mejor, cosa que el adaptador debe garantizar.

## Conexión (prototipo local)

Desde la fase 2 del ADR 0019 el dominio ya no es un fichero: se compila desde la release.

- `csk_advance` (HTTP) y `MetronEngine.advance`, con el dominio de la aplicación de la sesión.
- Los dominios **no forman parte de las releases**: los carga `scripts/run_deliberation_prototype.py`. El
  servidor de producción no los tiene.
- En camera-calibrations, `mcp/acting.py` registra `csk_run_goal` y `csk_continue_goal`.
- Probado el 2026-12-19 con una captura real (D610) sustituyendo el transporte HTTP por una llamada directa:
  llegó a exportar el perfil tras tres decisiones del usuario, simuladas en la prueba.
- Sin caso en `benchmarks/`: el comportamiento ante un agente aún no se ha evaluado.
- Si el usuario debe decidir, la pregunta lleva sus cifras (`show`) y los avisos de captura del recorrido.
  Entre los modelos ajustados se prefiere el de menor media que cumpla las dos referencias (criterio en el
  dominio, argumentos de `describe_export`).
