# ADR 0017 — Cada regla de seguridad declara qué pasos bloquea

- **Estado:** aceptado
- **Amplía:** ADR 0003 (lógica de cuatro valores, fallo cerrado)
- **Fecha:** 2026-12-18

## Contexto

`csk_check_step` evaluaba todas las reglas de seguridad en cada paso. La primera ejecución real quedó bloqueada
al cargar el RAW por datos (saturación, tamaño efectivo, jacobiano, DoLP) que aún no podían existir.

## Decisión

1. Una regla puede declarar `applies_before` (herramientas ante cuyos pasos se comprueba) y `applies_when`
   (predicado; la regla solo se omite si es **falso** con certeza). Sin `applies_before` sigue valiendo para
   todo paso. Si no se sabe qué paso se va a ejecutar, se aplican todas.
2. Se declara en `knowledge/rules/*.gating.yaml` y `publish` crea la versión nueva de la regla.
3. Camera calibration (aprobado por el autor):

| Regla | Antes de | Solo si |
|---|---|---|
| RUL-000001 saturación | preparar los datos | siempre |
| RUL-000005 tamaño efectivo de Kish | preparar los datos | siempre |
| RUL-000006 jacobiano de la LUT 3D | exportar / generar `.cal` | `workflow_mode = TIFF_TO_ICC` |
| RUL-000008 DoLP | preparar los datos | hay capturas en la cola multicaptura |

## Consecuencias y límites

- En `RAW_TO_DCP` no se comprueba el jacobiano. Se toma el flujo ICC como el que construye una LUT 3D; la
  aplicación no emite ni calcula `jacobian_min_det`, así que en `TIFF_TO_ICC` la exportación queda bloqueada.
- La aplicación calcula el tamaño de Kish con pesos uniformes (número de parches).

## Enmienda 2026-12-28

Se retira `RUL-000006`: queda fuera del catálogo y del fichero de ámbitos. Su predicado usaba
`jacobian_min_det`, que la aplicación no produce, y la alternativa dependía de un estado válido o inválido
que las herramientas de inspección ya no devuelven. Ninguna regla comprueba el plegamiento antes de
exportar. Sustituye lo que dicen sobre `RUL-000006` la tabla y los límites.

También se retiran `RUL-000013..017` y `DIA-000009`, y no se añaden reglas ni diagnósticos para la
inspección de perfiles: el agente interpreta las cifras de la aplicación con las fichas de análisis.
