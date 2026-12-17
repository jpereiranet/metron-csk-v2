# ADR 0011 — Los puntos de decisión se validan contra el contrato de la aplicación

- **Estado:** aceptado
- **Amplía:** [ADR 0008](0008-decision-points-and-deliberation.md) (puntos de decisión) y
  [ADR 0010](0010-decision-context-request-facts-and-explanations.md) (hechos sobre la llamada)
- **Fecha:** 2026-12-17

## Contexto

Un punto de decisión nombra herramientas de la aplicación (`before`) y fija argumentos de la llamada
(`options[].arguments`). La publicación comprobaba que las **variables** existían en el vocabulario, pero no que
existieran la herramienta, el argumento ni el valor. Un cambio en la aplicación (renombrar un argumento, retirar un
valor) dejaba un punto de decisión publicado que la aplicación no podía cumplir, y lo descubría un agente en
mitad de una calibración: la puerta de decisión **bloqueaba la herramienta** con `DELIBERATION_ERROR` hasta que
alguien editaba el YAML.

## Decisión

1. **Contrato guardado.** `knowledge/contracts/<app_id>.tools.json` guarda, por herramienta, sus parámetros con
   los tipos JSON y, si la aplicación los declara, los valores aceptados. Lo genera
   `scripts/sync_app_contract.py` a partir del manifiesto que exporta la propia aplicación; no se escribe a mano.
2. **Valores aceptados, publicados desde el código.** La aplicación declara `enum` en los argumentos que un
   punto de decisión puede fijar, tomándolos de los enums que ya los validan (`ScanOrder`, `EstimatorKind`,
   `VirtualFlatFieldAction`), de modo que no puedan diverger de lo que acepta.
3. **Validación al publicar.** `validate_deliberation(..., contract=...)` y `validate_release_bundle(...,
   contracts=...)` rechazan: `unknown_tool` (herramienta de `before` inexistente), `unknown_argument` (parámetro
   inexistente en alguna de las herramientas que la decisión protege), `invalid_argument_type` e
   `invalid_argument_value`. Los argumentos tomados de un hecho (`{fact: …}`) solo se comprueban por nombre.
   Una aplicación sin contrato no se comprueba y `studio publish` lo avisa.
4. **La aplicación no se detiene ante un argumento que ya no existe.** La puerta lo descarta, ejecuta la
   herramienta con el resto de la decisión y lo comunica en `guardrail_notes`: parar a todos los agentes sobre una
   herramienta hasta editar un YAML es peor que ejecutarla sin el remedio y decirlo.

## Consecuencias

- Una release con un punto de decisión que la aplicación no puede cumplir **no se publica**.
- Cambiar un argumento de una herramienta con puntos de decisión obliga a regenerar el contrato y revisar los
  puntos afectados antes de publicar.
- No detecta cambios de **significado** con el mismo nombre (unidad, rango, efecto de una opción) ni umbrales
  duplicados entre la aplicación y un punto de decisión. Eso queda para una fase posterior: huellas por elemento
  con `depends_on` en cada punto y un informe de deriva.
