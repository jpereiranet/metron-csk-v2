# ADR 0013 — Descubrimiento de procesos propio, determinista y sin PM4Py

- **Estado:** aceptado
- **Amplía:** diseño §10.3 (etapa M4); responde a la nota de `PROYECTO_METRON_MOTOR_DELIBERATIVO.md` («PM4Py: contrastar con infraestructura de minería existente»)
- **Hito:** MP0
- **Fecha:** 2026-12-17

## Contexto

El diseño propone «inductive miner / DFG con filtros de frecuencia» para la etapa M4. PM4Py ofrece ambos, pero el
producto de Metron no es un modelo de proceso sino un `MethodCandidate` con guardas en AST, efectos del vocabulario
y aristas `seq`/`branch` (esquema `entity.schema.json`). Se evaluaron dos opciones.

## Decisión

Se implementa un descubrimiento propio en `mining/process.py`, basado en el grafo de seguimiento directo (DFG)
con frecuencias, variantes de traza, actividades opcionales y puntos de elección.

Motivos:

1. **Determinismo (AGENTS §8).** El resultado debe ser idéntico para las mismas trazas. El código propio ordena
   explícitamente cada colección; el comportamiento de PM4Py depende de su versión y de pandas.
2. **Salida utilizable.** Un árbol de procesos (inductive miner) habría que traducirlo a pasos y aristas; el DFG
   con variantes ya es esa estructura.
3. **Dependencias.** PM4Py arrastra pandas, networkx y opcionalmente graphviz. `mining/` no debe necesitarlos.
4. **Alcance real.** El dominio es un flujo casi lineal con pocas ramas y opcionales; no hay concurrencia ni bucles
   anidados que justifiquen un inductive miner.

## Límites

- No descubre paralelismo ni bucles anidados. Una actividad repetida se trata por su primera aparición.
- No hay verificación de ajuste (fitness) en el sentido de PM4Py; la verificación es la puerta de ejecutabilidad.
- Si el dominio crece (concurrencia, procesos de otras aplicaciones), se reevalúa con un contraste offline frente a
  PM4Py, **fuera** de `src/`. No se añade como dependencia del paquete.
