# Análisis: agente, refinamiento, multicaptura y ecosistema

**Fecha:** 2026-12-18. **Estado:** documento de trabajo. No se ha modificado código, reglas ni conocimiento publicado.

Acompaña a [MAPA_OBJETIVOS.md](MAPA_OBJETIVOS.md) y sustenta [ROADMAP_OBJETIVOS.md](ROADMAP_OBJETIVOS.md).

## 0. Conclusiones

1. **La validación con muestras virtuales está rota en el camino del agente y en el refinamiento.** El agente no puede cargar esos ficheros y el panel de refinamiento los descarta.
2. **El refinamiento reduce el error máximo fuera de la carta, a cambio de media.** La aplicación lo presenta y lo acepta sin dejar claro ese coste.
3. **El agente ejecuta pasos, no informa del resultado.** En la ejecución analizada no comunicó ningún error de color ni ofreció alternativas.
4. **La superficie que ve el agente es demasiado grande y duplicada.**
5. **La multicaptura ofrece métodos, no funciones,** y todavía no tiene validación con datos reales.

## 1. Alcance y método

| Fuente | Qué aporta | Límite |
|---|---|---|
| Una ejecución real del agente (Codex, 2026-12-18, Nikon D90) | Llamadas, errores e informes al usuario | Es una sola ejecución, con un prompt muy dirigido |
| Cálculo fuera de la aplicación con sus propias bibliotecas, sobre la carta de esa ejecución y una paleta virtual de 140 muestras de `spectral-lab` | Comportamiento de modelos y refinamiento | Una cámara, una captura y una paleta; sensibilidades inferidas |
| Lectura de código de `camera-calibrations`, `spectral-labs` y revisión superficial de `raw-machine` e ImageQA | Contratos y parámetros expuestos | No se ha ejecutado ninguna interfaz gráfica |

Los cálculos usan los parámetros por defecto de cada biblioteca. La matriz lineal coincide con la ejecución del agente; otros modelos difieren porque la herramienta aplica sus propios parámetros.

## 2. Por qué cuesta que el agente alcance los objetivos

### 2.1 Lo observado

| Síntoma | Evidencia | Causa |
|---|---|---|
| El usuario tuvo que dictar el protocolo paso a paso | El prompt fija apertura, observación, comprobación, cierre y el método por identificador («no pidas por objetivo») | Metron solo tiene dos objetivos de cámara y ninguno describe un propósito |
| El usuario no supo qué error tenía el perfil | El informe final da el nombre del fichero y la diferencia de exportación (ΔE00 0,0049), no el error de calibración | Ninguna herramienta ni método obliga a presentar un resumen del resultado |
| No hubo elección informada | Se comparó sin argumentos: cuatro modelos, criterio `BALANCED`. `rpcc2` tenía menor máximo (2,64 frente a 3,01) y mayor media (1,33 frente a 1,18). No se mostró | El criterio no depende del propósito y no hay paso de decisión |
| La validación fue sobre los datos de entrenamiento | La herramienta lo marcó `TRAINING_ONLY` | No se cargó un conjunto independiente, y por este camino no habría podido (§4) |
| Contexto muy cargado | Catálogo de herramientas de unos 42 600 tokens y vocabulario de unos 30 500, ambos truncados. 49 llamadas y 1,94 M de tokens de entrada (1,89 M en caché) en menos de 5 minutos | 33 herramientas de aplicación, las `csk_*`, las de deliberación y 9 `knowledge_*` heredadas de v1 |
| Pasos redundantes | `csk_observe` y `csk_check_step` antes de cada paso | Lo pedía el prompt. La aplicación ya entrega sus hechos a la comprobación |
| Error HTTP 400 en `csk_observe` | `patch_measurements_available` desconocido | La aplicación emite alias antiguos en su estado y el agente los reenvía |
| Exportación bloqueada | `DECISION_REQUIRED` por el nombre de cámara | Otra sesión de trabajo lo da por corregido en `2026.12.18-dev.5`; no se ha comprobado aquí |

### 2.2 Lectura

El sistema controla bien **que no se salten pasos**, pero no **para qué** se hacen. Falta un resultado que el agente deba entregar: candidatos, errores, base de cada cifra y compromiso. Con eso, buena parte del protocolo dictado sobra.

## 3. Etapa de refinamiento (pestaña 8)

### 3.1 Qué consigue

> **Corrección (2026-12-18).** La primera versión concluía que no había mejora fuera de la carta. La prueba comparaba un modelo de la toma `_DSC3537` con una paleta virtual alineada con la toma `_DSC3683`. Las cifras siguientes usan la toma que corresponde a la paleta.

Partida: matriz lineal de la carta D90 con D75 (misma toma que la paleta virtual). Presupuesto +0,35 ΔE00. Cifras ΔE00 media / máximo.

| Candidato | Carta (24) | Virtual (140) | Estado con la virtual como independiente |
|---|---|---|---|
| Base | 1,35 / 2,62 | 1,09 / 3,85 | — |
| `ABOVE_MEAN_HINGE` | 1,42 / 2,44 | 1,40 / 3,06 | Aceptado |
| `MINIMAX_MEAN_BUDGET` | 1,46 / 2,32 | 1,49 / 2,99 | Rechazado |
| `CVAR_TAIL` | 1,40 / 2,52 | 1,43 / 2,89 | Aceptado |
| `LP_NORM` | 1,40 / 2,49 | 1,42 / 3,08 | Aceptado |
| `ABOVE_MEAN_HINGE`, blanco libre | 1,07 / 1,69 | **0,88 / 2,62** | — |
| `MINIMAX_MEAN_BUDGET`, blanco libre | 1,08 / 1,55 | 1,03 / 2,66 | — |

- Con el blanco preservado, el máximo virtual baja entre 0,77 y 0,96 y la media sube entre 0,31 y 0,40. Es un compromiso real.
- En este caso, liberar el punto blanco mejora media y máximo, en la carta y fuera. La opción activada por defecto es la que más cuesta. Falta comprobar el efecto sobre los neutros y repetirlo en otras tomas.

### 3.2 Por qué resulta difícil e inseguro

| Problema | Detalle |
|---|---|
| El objetivo se optimiza sobre 24 parches | La cifra de la carta no anticipa la de fuera |
| El control principal puede no hacer nada | Presupuestos de 0,08, 0,35 y 0,60 dan el mismo resultado en `ABOVE_MEAN_HINGE` y `LP_NORM`, así que un barrido de presupuestos puede repetir candidatos |
| «Aceptado» no significa mejor | Basta con que el máximo independiente no suba más de 0,05 y la media quede dentro del presupuesto. `ABOVE_MEAN_HINGE` se acepta con la media de 1,09 a 1,40 |
| Las paletas virtuales no entran en el panel | Se exige el mismo `camera_id`; `spectral-lab` escribe `camera_7` y la carta dice `NIKON D90` |
| Sin validación cruzada en interfaz ni MCP | Solo está en la línea de comandos |
| Solo matriz 3×3 | Un modelo base no lineal se aproxima antes por una matriz |
| Tope de neutros no accesible | Existe en el optimizador y no se expone |
| El usuario elige matemáticas, no intención | 7 funciones objetivo, 3 enfoques, 15 familias, pesos y exponentes |

### 3.3 Propuesta de rediseño

1. **Preguntar la intención:** reducir los peores colores, cuidar una paleta o zona de color, o cuidar los neutros.
2. **Un solo control:** cuánto puede empeorar el resto.
3. **Comparar primero con lo que ya existe.** Otro modelo del comparador puede cumplir la intención sin refinar.
4. **Exigir un conjunto de comprobación** distinto del usado para optimizar.
5. **Tres veredictos:** «mejora comprobada», «no mejora» y «no comprobable». Por defecto se conserva el perfil actual.
6. **Mejora significa superar** un margen mínimo en el criterio elegido, no solo no empeorar.
7. Las funciones objetivo y sus parámetros pasan a un modo avanzado.
8. **Estudiar** el uso de la paleta virtual como conjunto de optimización, reservando parte para comprobar. Hoy no puede ajustarse con ella (`REQUIRES_REFERENCE_PREPARATION`).

## 4. Conjuntos virtuales de validación

Es la pieza que responde al apartado E2 del mapa.

| Fallo | Comprobación | Efecto |
|---|---|---|
| El MCP lee un formato distinto que la interfaz | `read_prepared_json` falla (`KeyError: 'dataset_id'`) con los cinco ficheros probados | El agente no puede validar |
| Identidad de cámara distinta | `spectral-lab` escribe `camera_7` y la carta dice `NIKON D90` | El refinamiento los descarta |
| La toma de alineación no se comprueba | La paleta se alinea con la señal de una toma concreta. Con el modelo de esa toma la ganancia óptima es 1,001; con el de otra, 1,078 | La media pasa de 1,09 a 1,88 sin ningún aviso |
| Contrato documentado anticuado | `spectral_validation_dataset_v1.md` describe el formato plano | Quien genere datos seguirá un contrato obsoleto |

Una paleta virtual solo vale para modelos de la toma con la que se alineó (o de otra con la misma exposición). El fichero debe declararla y quien lo consuma debe avisar.

### 4.1 Modelos sobre la toma que corresponde

| Modelo | Carta | Virtual |
|---|---|---|
| `perceptual_ccm` | 1,04 / 1,90 | **0,91** / 2,65 |
| `lut_2d` | **0,73 / 1,68** | 0,95 / 2,78 |
| `adaptive_weighted_ccm` | 1,01 / 2,04 | 1,07 / 3,02 |
| `linear_ccm` | 1,35 / 2,62 | 1,09 / 3,85 |
| `hppcc` | 1,02 / 1,93 | 1,20 / 2,96 |
| `rpcc2` | 1,07 / 2,00 | 1,22 / 3,30 |
| `pcc2` | 0,91 / 2,06 | 1,44 / 3,50 |

El orden en la carta no es el orden fuera de ella. Las diferencias pequeñas necesitan una comparación pareada antes de ordenar candidatos.

## 5. Multicaptura

- 12 métodos y 78 variantes, unas 11 000 líneas contando la interfaz.
- La validación es sintética y por contrato; la campaña con cámara y cartas reales está pendiente.
- Metron no tiene objetivos, métodos ni DIA que digan cuándo usarla.

**Propuesta:** ofrecer cuatro funciones y dejar el resto en modo investigación, sin borrar código.

| Función para el usuario | Métodos | Qué necesita |
|---|---|---|
| Quitar reflejos con polarización cruzada | MC-06 | Dos tomas, paralela y cruzada |
| Quitar reflejos variando vista o luz | MC-01, MC-02 | Varias tomas |
| Reducir velo | MC-08 (MC-09 si hay máscaras) | Toma con apantallamiento |
| Ampliar el rango dinámico | MC-03 (MC-12 si hay polarización) | Varias exposiciones |

Una función se mantiene a la vista si el perfil hecho con su carta fusionada **mejora al de una sola toma** en un conjunto independiente. Falta saber cuáles han resultado prometedoras en el uso real.

## 6. Ecosistema

| Herramienta | Papel | Interfaz para agentes | Conocimiento |
|---|---|---|---|
| `camera-calibrations` | Caracterizar y crear perfiles | MCP, deliberación | Metron v2 (`csk_*`) y `knowledge_*` |
| `spectral-lab` | Generar muestras virtuales | Sin MCP (CLI y GUI) | Ninguno |
| `raw-machine` | Revelar con esos perfiles | MCP | `knowledge_*`; no se ha visto `csk_*` |
| ImageQA (`imageqa_evo`, `imageqa_web`) | Evaluar imágenes reveladas y conformidad | MCP en ambas | No se ha visto `csk_*` |

En la release multiaplicación hay dos objetivos de cámara, uno de `imageqa_evo` y uno de `scientific_raw`.

### 6.1 Diagnóstico entre herramientas

Para que un error alto en revelado lleve a revisar el perfil hacen falta cuatro cosas:

1. **Procedencia del perfil:** que `raw-machine` lea con qué cámara, iluminante, modelo, curva y errores se creó.
2. **Vocabulario común** de error de color, con su base de medida.
3. **Comprobaciones ordenadas en la herramienta que detecta:** balance de blancos, exposición, curva tonal, iluminante de la escena frente al del perfil, uniformidad.
4. **Derivación explícita** a un objetivo de otra aplicación. Hoy la sesión y las reglas se filtran por aplicación.

### 6.2 Corrección sobre las normas

El mapa anterior proponía retirar RUL-000009 a 012 (ISO, FADGI, Metamorfoze). Conviene **reasignarlas a ImageQA**, que sí evalúa conformidad, y retirarlas solo del perfilado de cámara. Sus umbrales siguen sin verificar contra las fuentes.

## 7. Decisiones pendientes

Resuelto en el [mapa](MAPA_OBJETIVOS.md): media conforme por debajo de 2 ΔE00 y máximo por debajo de 3; una media entre 2 y 2,5 solo vale para contener un pico mayor de 3; la media mínima es el objetivo general; la multicaptura sirve para compensar velos y para el doble iluminante.

Pendiente:

1. ¿Qué margen mínimo cuenta como mejora?
2. ¿Qué funciones de multicaptura han dado resultado en la práctica?
3. ¿Cuál es la ImageQA de referencia, escritorio o web?
4. ¿La validación virtual es obligatoria para exportar, o solo para afirmar que un perfil generaliza?
