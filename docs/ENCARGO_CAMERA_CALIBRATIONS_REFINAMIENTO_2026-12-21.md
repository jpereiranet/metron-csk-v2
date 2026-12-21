# Encargo a `camera-calibrations`: hechos del refinamiento para Metron

**Fecha:** 2026-12-21. **Origen:** [GRAFO_REFINAMIENTO_E1_E4.md](GRAFO_REFINAMIENTO_E1_E4.md), decisiones 1 a 7 aceptadas.
**Para qué:** que `refine_calibration_model` devuelva lo que Metron necesita para juzgar un refinamiento. Sin estos campos, las reglas
y los DIA del grafo (ya en `knowledge/`) no pueden evaluarse con datos reales.

Ninguno de los cambios modifica el cálculo del refinamiento ni el panel; solo amplían `data` del resultado.

## 1. Cambios, por orden de prioridad

### C1. Cobertura de la paleta en `data` (obligatorio)

Cuando se pasa `palette_path`, añadir a `data`:

```json
"palette_coverage": {
  "served": 0.62,
  "n_eff": 9.4,
  "chart_patch_count": 24,
  "max_weight": 2.8,
  "max_weight_patch": "P12",
  "orphan_count": 3,
  "color_count": 20,
  "orphan_fraction": 0.15
}
```

- Los valores salen del mismo `palette_coverage_on_dataset(dataset, palette)` que ya usa el panel (`refinement/optimizer.py`):
  `served` = `experimental_coverage_index`, `n_eff` = `effective_sample_size`, `orphan_count` = `len(orphan_color_ids)`,
  `color_count` = número de colores de la paleta, `orphan_fraction` = `orphan_count / color_count`.
- Sin paleta, la clave se omite (no un objeto vacío): para Metron, ausente es «desconocido» y se trata como tal.
- Si el cálculo falla, omitirla y dejar el motivo en `palette_warnings`.
- Lo usa **DIA-900034** (preguntar si `served < 0.5` o `orphan_fraction > 0.25`).

### C2. Mejora explícita (obligatorio)

En `data.delta_e00.<stat>` añadir `gain = before - after` para `mean`, `p95` y `max`:

```json
"delta_e00": {"mean": {"before": 2.10, "after": 1.95, "gain": 0.15}, "max": {...}, "p95": {...}}
```

Los predicados de Metron no restan; el signo positivo significa mejora. Lo usa **RUL-900202** (mejora mínima de 0,1 ΔE00 en la
media o en el máximo).

### C3. `priority` explícita en cada llamada (obligatorio en el agente)

- Opción A (preferida): el agente de camera-calibrations pasa siempre `priority` en la llamada; el procedimiento de Metron ya lo fija
  (`mean` con paleta o errores, `worst` para contener picos).
- Opción B: cambiar el valor por defecto de la herramienta de `balanced` a `mean`, que es el criterio de G0.
- Devolver en `data` la `priority` usada (ya existe) y el nombre del modelo base resuelto (`parent_model`) y si es lineal
  (`parent_is_linear`), para que la ficha de resultado sea completa.

### C4. Tope absoluto de media en MCP (no bloquea, aplicable después)

El presupuesto de 0,35 sobre el modelo base se mantiene. El tope absoluto de 2,5 lo evalúa Metron (RUL-900201) con
`delta_e00.mean.after`, así que no hace falta cambio de la app para la primera versión. Queda abierto, para el rediseño del
refinamiento (R4.2c), que la propia herramienta lo reconozca como restricción.

### C5. Estado de validación en `data` (recomendado)

`measured_on` ya distingue `test_dataset` de `fit_dataset` y `test_dataset_note` da el motivo. Mantener ambos nombres y valores
estables: **DIA-900036** y **RUL-900203** dependen de ellos. Cualquier cambio de nombre requiere avisar a Metron.

## 2. No cambia

- `refine_calibration_model`: argumentos, valores por defecto (salvo C3-B), efectos, presupuesto 0,35 y orden de intentos del blanco.
- `run_refinement_pareto_sweep` ya no se exporta; Metron lo retira de su registro de ids.

## 3. Para comprobar que el encargo está hecho

1. Una simulación con paleta (`apply=false`) devuelve `palette_coverage` con los ocho campos y valores que coinciden con el resumen del panel.
2. Una simulación sin paleta no trae `palette_coverage`.
3. `delta_e00.mean.gain` y `delta_e00.max.gain` son `before - after` con el signo correcto, también cuando el refinado empeora (negativo).
4. El manifiesto sigue exportándose sin cambiar la firma de entrada (solo `output_schema` o la versión de la herramienta).
5. Aviso a Metron: reexportar el manifiesto y ejecutar `scripts/sync_app_contract.py` (ver `docs/DELIBERACION.md`, «Cuando cambia la aplicación»).

## 4. Qué hará Metron después

1. Sincronizar el contrato y generar el vocabulario de hallazgos (`scripts/generate_findings_vocabulary.py`) desde una ejecución real.
2. Mover el borrador a `knowledge/`, quitar `executable: false` de los métodos y publicar con `--dry-run`.
3. Prueba con capturas reales: una sin problemas, una con caída de luz y una con paleta de interés (R1, R4.1).
