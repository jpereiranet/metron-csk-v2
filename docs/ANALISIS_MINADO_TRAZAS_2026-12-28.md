# Minado de diez sesiones de `camera_calibration` (grabadas el 2026-12-24)

Fecha: 2026-12-28. Hito: MP2 / MP4 / MP8 (`docs/00_ROADMAP.md`). Documento de trabajo del autor: no es conocimiento publicado.

Método: `studio trace-report` por sesión y `studio mine-corpus` sobre las diez. Las sesiones se citan por el sufijo de su carpeta.

## 1. Veredicto

Sí sirven. La captura es buena (todas las operaciones de flujo se resuelven por el manifiesto, el resultado del objetivo consta en 9 de 10 sesiones) y ya permiten ver un proceso principal, dos variantes que el conocimiento curado no cubre bien y dos defectos del minero, ya corregidos (ver 6). **No** permiten todavía promover un método: son un solo operador en una hora, ninguna sesión quedó reservada para validación y «éxito» significa *perfil guardado*, no perfil bueno.

## 2. Procesos observados

### 2.1 Perfil monocaptura (7 sesiones con éxito: 99b970, 78ff45, 2a16f3, a06f0e, 4eb33a, ed82f1, 7812eb)

```mermaid
flowchart TD
  A[Cargar RAW] --> B{¿Detección automática?}
  B -- "3 de 7" --> C[Detectar carta] --> D[Confirmar geometría]
  B -- "4 de 7: esquinas a mano" --> D
  D --> E[Cargar referencia CGATS] --> F[Muestrear parches] --> G[Diagnosticar uniformidad]
  G --> H[Preparar dataset: iluminante y compensación] --> I[Ajustar y comparar modelos]
  I -- "6 de 7" --> J[Validar] --> K[Guardar]
  I -- "1 de 7" --> K
```

- Guardado: las 7 generan `.cal`; una lo hace junto al DCP (ed82f1) y otra exporta después el DCP (7812eb).
- No aparece ninguna configuración de curva tonal.
- Iluminante de captura elegido en cada sesión (D55, D65, D75), nunca tomado del CGATS.
- ed82f1 y 7812eb usan la misma captura: no son evidencia independiente.

### 2.2 Perfil dual-illuminant (1 caso: 0d8cab, continuado en 2cee71)

Dos vueltas de *cargar RAW → carta → CGATS → muestreo → uniformidad → preparar dataset* (A y D50) y un guardado dual, **sin** ajuste ni validación como operaciones separadas. 2cee71 solo reexporta en DCP el mismo par de imágenes. El minero actual pierde la repetición (ADR 0013: una actividad repetida cuenta por su primera aparición). Con n = 1 es un boceto, pero es el flujo que el roadmap dejó diferido a la espera de trazas reales.

### 2.3 Exploración sin guardar (40bddd, carta SG)

Tres rondas de *asesor → comparar → ajustar* con conjuntos de modelos distintos, seis validaciones finales y ningún guardado. Resultado `unknown`; no debe contarse como éxito ni como fallo.

## 3. Decisiones que se repiten

### 3.1 Compensación de uniformidad (10 preparaciones de dataset)

| Diagnóstico | Acción pedida | Casos |
|---|---|---|
| `NO_EVIDENCE` | `diagnostic_only` | 3 |
| `INCONCLUSIVE` | `diagnostic_only` | 2 |
| `LIKELY_NONUNIFORMITY` | `compensate_patch_samples` | 4 |
| `POSSIBLE_NONUNIFORMITY` | `inject_spatial_weights` | 1 |

Coherente en todos los casos. No demuestra un criterio del operador: puede ser el valor que propone la aplicación, que además rechaza la compensación automática con evidencia limitada (ver 4).

### 3.2 Modelo guardado

El primer guardado de las 7 sesiones es `linear_ccm`. En 4 de ellas la validación cruzada recomendaba otro (`rpcc2` o `robust_ccm`). El motivo no queda registrado (`reason_status: not_provided`). **Pregunta abierta para el autor:** ¿es criterio del laboratorio o valor por defecto de la interfaz? Si es criterio, debe declararse (ADR 0019).

## 4. Fallos registrados

| Operación | Error | Qué enseña |
|---|---|---|
| Validación (78ff45) | Punto blanco del modelo (D65) distinto del dataset (D75) sin adaptación | Candidato a diagnóstico |
| Uniformidad (2a16f3) | Sin `patch_id` comunes: referencia SG sobre disposición Classic | El muestreo lo había aceptado |
| Preparar dataset (a06f0e) | Compensación automática no recomendada (`POSSIBLE_NONUNIFORMITY`) | Puerta que ya aplica la aplicación |

En 2a16f3, al cargar la segunda referencia `measurements_sampled` seguía en verdadero antes de volver a muestrear. Conviene comprobar en la aplicación que cambiar de referencia invalida las mediciones.

## 5. Contraste con el método curado `MTH-000001`

| El método curado exige | Las trazas muestran |
|---|---|
| Confirmar la geometría solo si `target_detected` | 4 de 7 confirman a mano sin detectar (`target_detected = false`). La guarda bloquearía un camino legítimo. |
| Configurar la curva tonal | Ninguna sesión lo hace. |
| Terminar en `export_stage_09_profile` | 5 de 7 terminan solo con `.cal`. |
| Ajustar y validar siempre | El flujo dual no tiene esos pasos; a06f0e no valida. |

El primer punto es el más accionable.

## 6. Correcciones del minero y nuevo candidato

El primer minado de las diez sesiones (12 episodios) superaba la puerta de ejecutabilidad pero salía mal formado: todos los pasos salvo el final opcionales, guardar antes de validar y varios efectos perdidos. Corregido en `mining/episodes.py`, con test de regresión:

1. **Volver a guardar ya no abre un episodio.** Un guardado que sigue a otro con éxito, sin nada entre ambos, no es una ejecución nueva del proceso.
2. **Repetir una operación ya no borra su efecto.** Un efecto es el valor que queda tras todas las ejecuciones y que la herramienta cambió en más de la mitad de sus sesiones.

Candidato de entonces: `MTH-900004` (eliminado después, ver 9) (10 episodios, 8 con éxito usados para descubrir, 10 pasos). Obligatorios: cargar, confirmar, CGATS, muestrear, uniformidad, preparar y guardar; opcionales: detectar, ajustar (el flujo dual no lo hace) y validar. Validar queda antes de guardar.

**No conviene aceptarlo todavía**, aunque el informe diga `promotable` (basta el estado `mined`):

- Ninguna sesión quedó reservada para validación.
- «Cargar CGATS requiere geometría confirmada» es solo orden observado: ninguna sesión lo hizo al revés. Las guardas minadas son contexto suficiente, no prueba de necesidad.
- El muestreo exige además `illuminant_declared`, `observer_declared` y `reference_available` (alias heredado de `reference_loaded`): coinciden en todas las referencias usadas, no son necesarios.
- Propone como argumento por defecto una ruta de fichero redactada y valores nulos.
- La regla de compensación sigue sin poder aprenderse: `diagnosis_status` no tiene variable en el vocabulario (0 reglas de bifurcación).

`server/app_src/` no se ha sincronizado con este cambio.

## 7. Siguientes pasos propuestos

1. Decidir si `diagnosis_status` entra en el vocabulario (o como alias confirmado).
2. Hecho: `MTH-000001` pasa a 1.2.0 y confirmar la carta solo exige `raw_loaded`. Sin ejecutar los tests que usan el método (solo se vio fallar el test nuevo antes del cambio). `MTH-000002` conserva la guarda `target_detected` y su compuerta manual declara una detección que la aplicación no afirma: pendiente.
3. Grabar más sesiones en varios días y, si es posible, con otro operador; incluir 3 o 4 duales completas, alguna que cargue la referencia antes de la carta y algún abandono. Para alcanzar `validated` hacen falta sesiones reservadas suficientes (con 3 de 3 el límite inferior queda en 0,44, por debajo de 0,5).

## 8. Ampliación con quince sesiones más (grabadas el 2026-12-28)

Método: `studio trace-report` sobre las quince nuevas y `studio mine-corpus` sobre las veinticinco. Candidato: `MTH-900005` en `staging/mining/candidates/`; sustituye a `MTH-900004`.

### 8.1 Resultado

Las veinticinco sesiones dan un único método de 11 pasos: evidencia `validated` (18 episodios para descubrir, 4 reservados con éxito), puerta de ejecutabilidad superada y `promotable`.

| Paso | Carácter |
|---|---|
| Cargar RAW | obligatorio |
| Detectar carta | opcional (61 %) |
| Confirmar geometría, cargar CGATS, muestrear, uniformidad, preparar dataset | obligatorios |
| Ajustar y comparar modelos | opcional (el flujo dual no lo hace) |
| Validar | opcional (89 %) |
| Configurar curva tonal | opcional (33 %) |
| Guardar perfil (`.cal` o exportación) | obligatorio |

El estado `validated` solo comprueba que las sesiones reservadas terminen con éxito (`mining/quality.py`), no que sigan el método. Comprobación adicional, hecha a mano: los 4 episodios reservados con éxito cumplen orden, pasos obligatorios y guardas del candidato.

### 8.2 Limitaciones

- «Éxito» sigue siendo *perfil guardado*. Un solo operador, dos días; algunas capturas se repiten entre sesiones.
- No es un método «RAW a DCP»: las 14 sesiones nuevas con resultado terminan en `.cal` y ninguna exporta DCP. `MTH-000001` termina en la exportación del perfil y exige la curva tonal.
- La curva tonal, ausente en las diez primeras sesiones, aparece en 6 de los 10 episodios nuevos usados para descubrir. Corrige 2.1 para el corpus ampliado.
- Los argumentos por defecto no son publicables: incluyen una ruta redactada de una carta Classic (hay sesiones con SG y Passport) y valores nulos.
- No se aprende ninguna regla de bifurcación. La aplicación rechazó la compensación en varias sesiones; el operador repitió con `diagnostic_only` o abandonó (6c50e5, resultado `unknown`).

### 8.3 Puntos abiertos

- **`diagnosis_status` es ambiguo.** No siempre coincide con el diagnóstico que cita el error de compensación (82ae06: estado `POSSIBLE_NONUNIFORMITY`, error `NO_EVIDENCE`). Hipótesis no verificada: se mezclan el diagnóstico espacial y el de velo. La coherencia afirmada en 3.1 no debe darse por buena hasta aclararlo en `camera_calibration`, antes de añadir la variable al vocabulario.
- **Modelo guardado.** Casi siempre `linear_ccm`, a menudo en contra de la recomendación de validación cruzada y sin motivo registrado. Si es criterio del laboratorio, debe declararse (ADR 0019).

## 9. Decisión del autor y causas en `camera_calibration` (2026-12-28)

### 9.1 Estado de los candidatos

`MTH-900005` queda aceptado por Jose pero **retenido** en `staging/mining/on_hold/`: `studio publish` publica como `reviewed` todo `MTH-*.json` de `staging/mining/`, y no debe publicarse ni validarse hasta corregir 9.2 y 9.3 y grabar trazas nuevas. `MTH-900004` se elimina. `MTH-900003` sigue en `staging/mining/` y se publicaría en la siguiente ejecución: pendiente de decidir.

### 9.2 Modelo guardado por defecto (leído en el código)

Los selectores de validación (`stage08_analysis.py`) y de exportación (`stage09_profiles.py`) listan los modelos en orden alfabético y conservan la selección previa; si no la hay, queda el primero, `linear_ccm`. Ninguno selecciona el recomendado. Al exportar, la aplicación registra además `final_model_selection` con `decision_maker_type = human`, aunque nadie haya elegido: **esos registros no valen como evidencia de que el operador rechazara la recomendación** (corrige 3.2). Hay dos recomendaciones, validación cruzada (etapa 07) y validación (etapa 08), que difieren en 9 de 21 sesiones con ambas.

### 9.3 Dos diagnósticos de uniformidad (leído en el código, causa reproducida en 9.4)

No es la carga del CGATS. El mismo analizador (`RADM01_VIRTUAL_FLATFIELD`) se ejecuta dos veces:

| Momento | XYZ de referencia | Uso |
|---|---|---|
| Etapa 05, uniformidad | los del CGATS, sin iluminante de captura ni adaptación | `diagnosis_status` del estado y acción preseleccionada |
| Preparar dataset (`single_illuminant.py`) | adaptados al iluminante de captura | puerta que acepta o rechaza la compensación |

Por eso la pantalla puede recomendar compensar y la preparación rechazarlo (6c50e5: `LIKELY` frente a `POSSIBLE`, sesión abandonada). La causa de la diferencia son los XYZ: confirmado en 9.4.

### 9.4 Corrección y reproducción

- **Modelo por defecto, corregido** en `camera_calibration` (sin commit): validación, exportación y refinamiento (si el recomendado es lineal) abren en el recomendado por validación cruzada; la exportación registra `human` solo si el operador eligió. Los cinco tests nuevos fallan sin el cambio y pasan con él. Las trazas anteriores siguen sin servir como evidencia de esa decisión.
- **Doble diagnóstico, causa confirmada**: recalculando con los XYZ del fichero CGATS se obtienen las cifras de la etapa 05 (82ae06: 5,12 %; c8e5ef: 15,72 %) y con los XYZ preparados, las de la preparación (0 %). Decidido: manda el iluminante de captura.
- **Doble diagnóstico, corregido** en `camera_calibration` (sin commit): la etapa 05 (pantalla y agente) calcula los XYZ como la preparación, el selector de iluminante está en ambas pantallas y un cambio descarta el diagnóstico. Un test comprueba que ambos momentos dan el mismo estado y las mismas métricas. No comprobado visualmente ni con una captura real. El manifiesto de la aplicación gana el argumento `capture_illuminant` en `run_stage_05_uniformity`.
- **Siguiente:** grabar sesiones nuevas con ambas correcciones antes de publicar o validar `MTH-900005`.

## 10. Paquete de diecisiete sesiones (grabadas el 2026-12-30)

Flujo básico grabado con las correcciones de 9.4. Candidato: `MTH-900006` en `staging/mining/candidates/` (borrador; no se publica desde esa carpeta).

### 10.1 Resultado

Las 17 sesiones terminan con perfil guardado (`.cal`) y siguen el mismo orden: 10 pasos, evidencia `validated` (12 episodios para descubrir, 5 reservados), puerta de ejecutabilidad superada. Opcionales: detectar la carta (10 de 17) y diagnosticar uniformidad (16 de 17). Capturas distintas en CR2, CR3, NEF, FFF e IIQ; cartas Classic, Passport, SG y MINI. La detección automática solo se usó con `layout_id = classic`.

### 10.2 Corregido en el minero (con tests de regresión)

1. Una precondición sobre una lista o un recuento pide que haya algo (`exists`, `ge 1`), no el valor observado. Antes generaba `eq` con una lista y el candidato no pasaba la puerta.
2. Un hecho que una ejecución encontró sin haberlo producido su episodio, habiendo producido otros requisitos, no es precondición. La aplicación conserva estado de la captura anterior (en 3458b2, `uniformity_checked` y `profile_exported` seguían en verdadero tras cargar otro RAW).
3. Solo se propone por defecto un argumento que nunca varió, sin nulos ni rutas redactadas.

### 10.3 Abierto

- **Aplicación:** cargar un RAW debería invalidar los hechos derivados. `refinement.optimize` (13 sesiones) no está en el manifiesto; ningún perfil guardado usa el modelo refinado.
- **Compensación espacial:** `LIKELY` 2 de 2 compensan; `NO_EVIDENCE` e `INCONCLUSIVE` ninguna; `POSSIBLE` 3 sí (forzada) y 3 no. **Criterio del laboratorio declarado el 2026-12-30:** con `POSSIBLE` solo se diagnostica (`DIA-900048`, sin publicar).
- **Modelo guardado:** siempre el recomendado por validación cruzada, aunque la validación recomienda otro en al menos 5. Solo 2 de 17 constan como elección humana: no es evidencia de criterio. **Declarado como criterio del laboratorio el 2026-12-30** (`DIA-900049`, solo conocimiento: nada lo comprueba en la exportación).
- **Paso de guardado, corregido:** la aplicación asociaba el guardado `.cal` de la pantalla a `generate_calibration_manifest`, que exige un DCP previo y no elige modelo. Ahora es `export_stage_09_profile` (manifiesto sincronizado, tabla antigua del minero y tests actualizados). Las mismas trazas dan `MTH-900006` con ese último paso; modelo y ruta no se fijan.
- **Alcance de «éxito»:** perfil guardado y estructuralmente válido; validación sobre los datos de ajuste (`TRAINING_FIT`); un operador, un día.
- `test_the_mined_method_is_equivalent_to_the_curated_one_on_the_suite` falla (acuerdo de guardas 0,67 < 0,70) antes y después de este cambio.
- `server/app_src/` sigue sin sincronizar. `MTH-900003` sigue en `staging/mining/` y se publicaría.

### 10.4 Aceptación (2026-12-30)

Jose acepta `MTH-900006` (`staging/mining/`, `pending_visual_check`); `MTH-900003` pasa a `staging/mining/retired/`. Publicado en el canal `staging` como `2026.12.30-dev.1`; producción no cambia.
