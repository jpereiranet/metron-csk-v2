# Grafo de decisión del objetivo G0: perfil con la menor media

**Estado:** borrador para discusión (2026-12-18). No está implementado.
**Criterio:** menor ΔE00 medio en validación cruzada; referencias de trabajo media ≤ 2 y máximo ≤ 3 (sin fuente verificada).

## 1. Grafo

```mermaid
flowchart TD
    N0["N0 · Encargo<br/>formato e iluminante"] --> N1
    N1["N1 · Captura<br/>carta y muestreo"] -->|parches fiables| N2
    N1 -->|recorte, ruido, pocos píxeles| R["Repetir captura"]
    R --> N1
    N2["N2 · Iluminación"] -->|uniforme o compensada| N3
    N2 -->|gradiente no compensable| R
    N3["N3 · Referencia y conjunto"] -->|coherente| N4
    N3 -->|orden o fichero erróneo| N3
    N4["N4 · Modelos<br/>mínima media, sin sobreajuste"] --> N5
    N5{"N5 · Juicio<br/>media y máximo"}
    N5 -->|"media ≤ 2 y máx ≤ 3"| N6
    N5 -->|un parche muy por encima del resto| P["Revisar parche y referencia"]
    N5 -->|"media > 2"| C["Revisar la siguiente causa"]
    N5 -->|"máx > 3, medida correcta"| U{"Preguntar al usuario"}
    P --> N1
    C -->|uniformidad| N2
    C -->|tamaño de parche| N1
    C -->|referencia| N3
    C -->|no quedan causas| N6
    U -->|mantener mínima media| N6
    U -->|contener el pico| E1["Grafo E1"]
    N6["N6 · Generalización<br/>conjunto independiente"] --> N7["N7 · Presentar y exportar"]
```

## 2. Nodos

El agente recibe solo el nodo actual: qué observar, qué regla se aplica y qué salidas existen.

| Nodo | Herramientas | Qué se observa | Salidas | Apoyo |
|---|---|---|---|---|
| N0 | ninguna | Formato de destino; iluminante declarado | Preguntar lo que falte | DIA-900013 |
| N1 | `load_stage_01_image`, `detect_stage_02_target`, `confirm_stage_02_target`, `run_stage_04_sampling` | ISO, recorte, nivel del blanco, píxeles por parche, variación, verdes | Seguir · repetir | DIA-900005, 900006, 900008, 900009, 900016, 900017, 900018 |
| N2 | `run_stage_05_uniformity` | Estado del diagnóstico de uniformidad | Seguir · compensar · ponderar · repetir | DIA-000003, 900021, 900022 |
| N3 | `load_stage_03_cgats`, `prepare_stage_05_06_dataset` | Coherencia de la secuencia, iluminante, codificación TIFF | Seguir · reordenar · cambiar referencia | DIA-900003, 900004, 900023 a 900027 |
| N4 | `fit_and_compare_stage_07_models` (`MIN_MEAN_DELTA_E00`) | Media cruzada, sobreajuste, condicionamiento | Mejor modelo no sobreajustado | DIA-900007, 900010, 900011 |
| N5 | ninguna | Media, máximo, peor parche | Cuatro salidas del grafo | DIA-900015, 900019 |
| N6 | `run_stage_08_validation` | Conjunto independiente y sus avisos | Cifra independiente · «generalización no comprobada» | — |
| N7 | `export_stage_09_profile` | Ajuste del modelo al formato, nombre, curva, sobrescritura | Exportar · otra variante | DIA-900002, 900014, 900020, 900028, 900029, 900032, 900033 |

## 3. Reglas de recorrido

1. Las salidas las decide el motor con los datos de la aplicación; el modelo ejecuta, pregunta y explica.
2. Cada causa de N5 se revisa una sola vez, en este orden: uniformidad, tamaño de parche, referencia. Es el orden de frecuencia observado en el laboratorio.
3. Si no quedan causas y la media sigue por encima de 2, se presenta el mejor resultado y se declara no conforme.
4. Un dato ausente tiene salida propia: se pide o se declara desconocido. Nunca cuenta como conforme.
5. Se propone un máximo de dos repeticiones de captura antes de consultar al usuario (cifra por decidir).

## 4. Qué falta para que funcione

| Hueco | Detalle | Dónde |
|---|---|---|
| Los errores de los modelos llegan tarde | Las DIA sobre sobreajuste, peor parche o error alto se evalúan al pedir la exportación; N5 los necesita al terminar N4 | `camera-calibrations`, Metron |
| No hay aristas | Las DIA se activan antes de una herramienta y no declaran a qué nodo llevan. El cambio de esquema requiere un ADR | Metron |
| Origen de la referencia | No se registra si el CGATS es genérico o medido sobre la carta | `camera-calibrations` |
| Recorrido | No se guardan las causas ya revisadas ni las repeticiones | Metron |
| Umbrales | 2 y 3 no tienen fuente verificada | Metron |

## 5. Herramientas que este grafo no usa

`configure_stage_08b_tone_curve`, `refine_calibration_model`, `run_refinement_pareto_sweep`, `run_stage_10_design_analysis`, `multicapture_load_project`, `analyze_rendered_target`, `diagnose_calibration_session`, `get_scientific_analysis`, `get_all_stage_parameters`.

No son por ello eliminables: el refinamiento corresponde a E1 y la curva tonal a los perfiles ICC. La poda se decide cuando estén dibujados los grafos de todos los objetivos.

El refinamiento queda fuera de G0 porque no hace validación cruzada y, en la única prueba con conjunto virtual, redujo el máximo a costa de subir la media.
