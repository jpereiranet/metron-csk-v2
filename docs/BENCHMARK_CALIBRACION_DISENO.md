# Diseño del benchmark de calibración (camera_calibration)

> Documento de trabajo del autor (puede estar en español; no es conocimiento publicado).
> Estado: **diseño, pendiente de ejecución** cuando exista el conjunto de RAW.
> Origen: las mediciones sueltas hechas al redactar `DIA-900013` a `DIA-900032`, todas sobre una sola cámara,
> una carta y pocas fotos (sobre todo `_DSC4090.NEF`). Este benchmark sustituye esas cifras por datos repetibles.

## 1. Para qué sirve

1. Calibrar los **umbrales** de los puntos de decisión con datos de varias cámaras, no con una foto.
2. Decidir qué **proceso** recomendar por defecto (orden de etapas, modelo, formato de salida).
3. Dar la **tarea de evaluación** que AGENTS.md §10 exige para el comportamiento visible a un agente.
4. Detectar regresiones: cada cambio de la aplicación o de un DIA se compara con la última ejecución.

## 2. Hipótesis que se ponen a prueba

| Id | Hipótesis (resultado de las mediciones preliminares) | Dato preliminar |
|----|------------------------------------------------------|-----------------|
| H1 | Compensar la uniformidad mejora más que cambiar de modelo | Caída 21 % (SEVERA): ΔE00 de `linear_ccm` 2,85 a 1,30; neutros 13 % oscuros a razón 0,99 |
| H2 | Un modelo no lineal exportado a DCP pierde parte de su ventaja | ΔE00 medio de aproximación: `lut_2d` 0,35, `rpcc2` 0,91, `pcc2` 0,92; `linear_ccm` y `als_dct` ≈ 0 |
| H3 | El error del perfil es mayor que el del modelo para los no lineales | `rpcc2` 1,08 a 1,38; `lut_2d` 0,83 a 1,01 (contra la carta) |
| H4 | Los modelos no lineales no conservan los colores al cambiar la exposición | `rpcc2`: 2,73 ΔE00 de desvío; `als_dct` proporcional |
| H5 | Corregir neutros o conservar el blanco exacto cuesta error en los demás parches | umbral de `DIA-900031` (1,0 ΔE00) y coste de `DIA-900030` |
| H6 | La rugosidad del HueSatMap distingue modelos aproximados | picos añadidos: `rpcc2` 75, `lut_2d` 5; salto de matiz 10° frente a 1,6° |

Cada hipótesis se confirma, se refuta o se matiza con el conjunto completo; el resultado se anota en el informe (§8).

## 3. Conjunto de datos necesario

Mínimo para que las conclusiones se sostengan:

| Eje | Cobertura mínima | Motivo |
|-----|------------------|--------|
| Cámaras | 4 modelos, al menos 2 fabricantes y 2 tamaños de sensor | los umbrales no deben salir de una cámara |
| Iluminación | D50 (o D65) y una fuente LED o tungsteno | el modelo de iluminante cambia el resultado |
| Uniformidad | por cámara: una captura uniforme, una MODERADA y una SEVERA (ver §3.1) | H1 |
| ISO | 100, 400 y 1600 | el sobreajuste y el ruido dependen del ISO |
| Exposición | serie de 5 pasos de exposición (±2 EV) de la misma escena | H4 |
| Carta | ColorChecker Classic 24 con medición CGATS propia; opcional SG | la referencia debe ser la medida, no la genérica |
| Repetición | 3 capturas por condición | separar la variación de captura de la del método |
| Revelado | por captura, un TIFF 16 bit revelado con ACR o Lightroom con perfil Adobe Standard | puente R/P/I y comparación con el revelador |

Anotar por captura, en un `manifest.json` del conjunto: cámara, ISO, exposición, iluminante, fuente de luz, carta,
ruta del CGATS y del TIFF revelado, y la etiqueta de uniformidad esperada.

### 3.1 Cómo obtener capturas con uniformidad controlada

Hasta que se repita sobre datos propios, la etiqueta de uniformidad la fija la herramienta de diagnóstico de la
aplicación (`NO_EVIDENCE`, `MODERATE`, `SEVERE`), no la intención del fotógrafo. El benchmark registra la etiqueta
medida y comprueba que cada celda del diseño tiene al menos 3 capturas.

## 4. Tratamientos (factores que se comparan)

1. **Uniformidad:** sin compensar, `compensate_patch_samples`, `inject_spatial_weights`.
2. **Modelo:** `linear_ccm`, `als_dct`, `rpcc2`, `pcc2`, `lut_2d` (y los que añada el catálogo).
3. **Formato de salida:** DCP sin HueSatMap (matriz), DCP con HueSatMap, CAL; ICC solo en el flujo de TIFF.
4. **Curva tonal:** sin curva, curva desde neutros, EV estimado.
5. **Refinamiento:** sin refinar, con y sin conservar el blanco.

El diseño es factorial parcial: todos los modelos con y sin compensación (H1, H2, H3), y los factores 3 a 5 solo
sobre el modelo recomendado y sobre `linear_ccm`, para no multiplicar las ejecuciones sin necesidad.

## 5. Métricas

Todas en ΔE00 salvo que se indique, medidas contra la referencia CGATS de la carta, en validación sin fuga de datos.

| Métrica | Qué mide | Fuente en la app |
|---------|----------|------------------|
| `train`, `cv` (media, p95, máximo) | ajuste y generalización del modelo | `fit_and_compare_stage_07_models` |
| `cv_minus_train`, `overfitting_ratio` | sobreajuste (umbral actual 1,5) | validación del modelo |
| `profile_delta_e00` | error del archivo exportado, no del modelo | `profile.representation` y `profile_metrics` del `.cal` |
| `representation_error` | distancia perfil a modelo (media, p95, máximo) | `profile.representation` |
| `neutral_ratio`, `neutral_chroma` | deriva de neutros | hechos de curva tonal |
| `exposure_shift` | cambio de color al variar la exposición | hechos de exposición |
| `white_anchor_error` | error del blanco tras refinar | hechos de refinamiento |
| `hsm_peaks`, `hue_wrap_jump` | rugosidad del HueSatMap | inspección (`inspect_profile_structure`) |
| `rendered_total`, `rendered_profile` | puente R/P/I contra el revelado | `inspect_profile_with_rendered_image` |
| coste | tiempo de ajuste y de exportación, tamaño del archivo | cronometraje del propio guion |

## 6. Procedimiento de ejecución

1. Para cada captura del `manifest.json`, ejecutar el flujo por MCP en este orden: carga, detección, CGATS,
   muestreo, preparación (con cada tratamiento de uniformidad), ajuste de todos los modelos, validación,
   exportación y inspección del perfil exportado.
2. Cada paso que abre un DIA se contesta de dos maneras y se compara: **siempre la opción recomendada** y
   **siempre la alternativa**. Así se mide si la recomendación de cada DIA es realmente la mejor en datos reales.
3. Guardar por ejecución un JSON con los hechos, las decisiones tomadas, las métricas de §5 y los tiempos.
4. Repetir 3 veces y reportar la mediana y el rango; no promediar entre cámaras sin mostrar el desglose.
5. Dejar fuera la captura entera (no solo los parches) si falla la detección; contarla como fallo, no ignorarla.

Guion previsto: `benchmarks/calibration/run_benchmark.py` (a escribir), con un `--dry-run` que solo valida el
`manifest.json` y la cobertura del diseño (§3). Las capturas viven fuera del repositorio (AGENTS.md §2: sin binarios
de terceros); el `manifest.json` referencia rutas locales y se mantiene fuera de control de versiones, y el
repositorio solo guarda un `manifest.example.json`.

## 7. Qué se decide con los resultados

| Decisión | Criterio |
|----------|----------|
| Umbral de sobreajuste (hoy 1,5) | el valor de `overfitting_ratio` a partir del cual la mediana de `cv` empeora respecto al modelo más simple |
| Umbral de aproximación DCP (hoy 0,5 ΔE00) | el error de representación a partir del cual `profile_delta_e00` del no lineal supera al de `linear_ccm` |
| Umbral de neutros (hoy 1,0 ΔE00) | el empeoramiento de color en los demás parches que no compensa la mejora de neutros |
| Umbral de foldover (hoy 20 %) | calibrar con varios perfiles de referencia, no con uno |
| Recomendación por defecto de modelo | menor `profile_delta_e00` mediano entre cámaras, con el empate resuelto por coste y proporcionalidad |
| Orden del flujo | si H1 se confirma, convertir la uniformidad en pregunta previa obligatoria de los DIA de modelo |
| Valor de `mired` (80) | contrastar con la dispersión de `profile_delta_e00` frente a la diferencia de CCT |
| Cada opción recomendada de un DIA | que no sea peor que la alternativa en la mediana; si lo es, revisar el DIA |

Toda modificación de un umbral publicado crea una versión nueva del DIA (las versiones son inmutables) y se anota en
`docs/DELIBERACION.md`. Un cambio de semántica requiere ADR (AGENTS.md §8).

## 8. Informe esperado

Un documento por ejecución, `docs/benchmarks/AAAA-MM-DD_calibracion.md`, con: versión de la app y de la release de
Metron, resumen del conjunto, una tabla por hipótesis (H1 a H6) con veredicto y cifras con rango, los umbrales
propuestos con su evidencia, y los casos donde la recomendación de un DIA resultó peor que su alternativa.

## 9. Limitaciones conocidas desde ya

- Las cifras de §2 no son generalizables: una cámara, una carta, pocas fotos.
- Las mediciones de refinamiento y de curva tonal se hicieron **sin** compensar la uniformidad; se repiten aquí.
- El ruido no se pudo verificar: falta el extra opcional `sensor_noise_core` (extra `noise`). Instalarlo antes de
  incluir métricas de ruido.
- La rejilla del inspector sobrerrepresenta colores saturados; los porcentajes de foldover no son proporciones de
  colores reales.
- El puente R/P/I depende de la variante de revelado; el TIFF debe ser de 16 bit con ICC incrustado.
- La referencia CGATS genérica de la carta no sirve para esta medición.

## 10. Tareas pendientes

- [ ] Reunir el conjunto de RAW y escribir `manifest.json` (rellenar la tabla de cobertura de §3).
- [ ] Escribir `benchmarks/calibration/run_benchmark.py` y `manifest.example.json`.
- [ ] Instalar `sensor_noise_core` si se quieren métricas de ruido.
- [ ] Ejecutar, redactar el informe de §8 y proponer los cambios de umbral con su evidencia.
- [ ] Marcar la tarea de evaluación con agente de `docs/00_ROADMAP.md` (línea de `benchmarks/`).
