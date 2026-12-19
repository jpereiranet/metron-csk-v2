# Mapa de objetivos de `camera_calibration`

**Estado:** borrador para discusión (2026-12-18), con las respuestas del responsable del laboratorio incorporadas (apartado 8). No es conocimiento publicado ni modifica reglas, objetivos ni código.

Describe qué puede querer un usuario al perfilar una cámara, con qué criterio se elige el resultado y a qué herramientas y conocimiento acude el agente. Los apartados marcados como **propuesta** contienen decisiones que todavía no se han tomado.

## 1. Principios

1. **No se certifica.** El resultado es la conformidad con un criterio elegido para un propósito, con sus contrapartidas a la vista.
2. **El agente delibera.** Entiende el propósito, pregunta lo que falte y consulta herramientas, puntos de decisión (DIA), playbooks y literatura.
3. **Heurísticas antes que umbrales.** Un número de error sirve para sospechar y diagnosticar, no para aprobar o suspender un perfil.
4. **Pocas guardas duras**, solo para datos que invalidan el cálculo: saturación, muestra insuficiente, LUT plegada, referencia que no corresponde a la carta.
5. **El error de ajuste no se compara con el de validación.** Los candidatos se comparan sobre la misma base (validación cruzada o captura independiente).

## 2. Lectura del error (criterio del laboratorio)

| ΔE00 | Lectura |
|---|---|
| Menor de 1 | Igual o próximo al umbral de discriminación: las muestras se ven iguales |
| Entre 1 y 1,8 | Intervalo habitual |
| Por encima de 1,8 | Diferencia apreciable |

| Cifra | Referencia | Excepción |
|---|---|---|
| Media | Conforme por debajo de 2 | Hasta 2,5 como máximo, solo si es el precio de contener un pico mayor de 3 |
| Máximo | Por debajo de 3; por encima es crítico | Con un objetivo de paleta, un pico lejano de la paleta puede admitirse si los colores próximos quedan contenidos |

Estas cifras son el criterio de trabajo. Antes de publicarlas en Metron deben apoyarse en una fuente verificada.

Ante un error alto, las causas se revisan por la frecuencia observada en el laboratorio (apartado «Diagnósticos»): uniformidad de la luz, tamaño de los parches en la imagen y calidad del archivo de referencia. Después, las demás: parche no homogéneo o sucio (DIA-900018), ruido por ISO alto (DIA-900008), subexposición o recorte (DIA-900017, DIA-900009, DIA-900016), orden de parches (DIA-900003) e iluminante (DIA-900013, DIA-900027). Un parche muy por encima del resto se revisa en imagen y referencia (DIA-900019).

## 3. Comparación de candidatos (común a todos los objetivos)

1. Descartar los que no superen las guardas duras.
2. Apartar los sobreajustados cuando exista una alternativa más simple (DIA-900010: validación cruzada más de 1,5 veces el ajuste y más de 0,25 ΔE00 por encima).
3. Aplicar el criterio del objetivo.
4. Si dos candidatos no se distinguen (comparación pareada, p > 0,05), preferir el más simple o el que el formato representa exactamente (DIA-900011).
5. Juzgar el perfil tal como se escribe, porque el formato puede aproximar el modelo (DIA-900002, DIA-900032).
6. Contrastar el ganador con las referencias del apartado 2; si no las cumple, decir cuál falla.
7. Presentar el ganador y, al menos, una alternativa con lo que se gana y lo que se pierde.

## 4. Objetivo general

### G0. Hacer un perfil con el menor error

| Campo | Contenido |
|---|---|
| Cómo lo pide el usuario | «Hazme un perfil de esta cámara», «el mejor perfil posible» |
| Qué preguntar | Formato de destino si no se deduce (DCP o ICC); iluminante si no está declarado |
| Criterio principal | Menor ΔE00 **medio** en validación cruzada (objetivo multipropósito confirmado) |
| Vigilar | Error máximo y peor parche; sobreajuste |
| Desempate | Menor máximo; después, modelo más simple |
| Herramientas | `load_stage_01_image` → `detect_stage_02_target` → `load_stage_03_cgats` → `run_stage_04_sampling` → `run_stage_05_uniformity` → `prepare_stage_05_06_dataset` → `fit_and_compare_stage_07_models` (`selection_criterion="MIN_MEAN_DELTA_E00"`) → `run_stage_08_validation` → `export_stage_09_profile` |
| Conocimiento | Playbooks 01, 04, 05, 06 y 09 |
| Cómo presentar | Modelo elegido, media, máximo, peor parche, base de la cifra (ajuste, cruzada o independiente) |

## 5. Objetivos específicos

Parten del resultado de G0, que se conserva como referencia para mostrar el coste de la especialización.

### E1. Contener los errores grandes

| Campo | Contenido |
|---|---|
| Cómo lo pide el usuario | «Que ningún color se dispare», «prefiero un perfil parejo» |
| Qué preguntar | Cuánto puede empeorar la media |
| Criterio principal | Criterio equilibrado, o menor máximo y percentil 95, cuando un pico es significativo en la escena. Con pocos parches, ambos dependen de uno o dos |
| No debe empeorar | La media por encima de 2; hasta 2,5 solo para contener un pico mayor de 3 |
| Si no se puede | Pasar a E4: preguntar qué colores se pueden sacrificar y cuáles deben mejorar |
| Antes de optimizar | Comprobar que el peor parche no sea un defecto de medida |
| Herramientas | `fit_and_compare_stage_07_models` (`MIN_MAX_DELTA_E00` o `MIN_P95_DELTA_E00`); si no basta, `run_refinement_pareto_sweep` y `refine_calibration_model` |
| Conocimiento | Playbooks 07 y 07_1; DIA-900019 |
| Cómo presentar | Tabla de compromisos: media frente a máximo para cada candidato |

### E2. Un perfil que generalice

| Campo | Contenido |
|---|---|
| Cómo lo pide el usuario | «Lo usaré en muchas escenas», «que no esté hecho solo para esta carta» |
| Qué preguntar | Si hay una segunda captura, otra carta u otras condiciones de luz |
| Criterio principal | Menor error en un conjunto independiente: captura real o conjunto virtual de `spectral-lab` alineado con la toma del perfil |
| Exigencia | Sin conjunto independiente el resultado se declara «generalización no comprobada»; la carta de entrenamiento no la demuestra |
| No debe empeorar | La distancia entre ajuste y validación |
| Desempate | El modelo más simple |
| Herramientas | `prepare_stage_05_06_dataset` (`independent_test_dataset_path`), `fit_and_compare_stage_07_models`, `run_stage_08_validation` |
| Conocimiento | Playbooks 05_1 y 06; DIA-900010, DIA-900028 |
| Cómo presentar | Qué se ha podido comprobar y qué no |
| Límite | Otra captura de la misma carta no es una validación sobre otra carta |

Sobre la generalización camera-calibration incorpora en el la pestaña 7 de analisis, la función de cargar un Validation Dataset. 
Este Validation Dataset se puede crear desde otra herramienta que tengo ya hecha que se llama "spectral-lab" y que usa una simulación de las curvas de sensibilidad de la camara usada para dicho iluminante para crear un documento de muestras que equivale a como si la propia camara fotografiase decenas o cientos de muestras de pigmentos historicos. Esta posibilidad de crear estos datasets virtuales para la validación se debe considerar y exigir para controlar la generalización ya que analizar la propia carta de entrenamiento nunca siempre puede caer en sobreajuste sin disponer de mecanismos para evaluarlo correctamente.

### E3. Buena neutralidad

Escenas cuya paleta está en los neutros: papeles, fotografía antigua en blanco y negro.

| Campo | Contenido |
|---|---|
| Cómo lo pide el usuario | «Que los grises salgan neutros», «reproducción de documentos o patrimonio» |
| Qué preguntar | Si importan más los neutros que la media de color |
| Criterio principal | Menor ΔE00 medio en los parches neutros |
| No debe empeorar | La media global más de lo acordado |
| Antes de optimizar | Comprobar uniformidad de la luz y balance de blancos |
| Herramientas | `fit_and_compare_stage_07_models` (`MIN_NEUTRAL_ERROR`), `run_stage_05_uniformity` |
| Conocimiento | Playbooks 04 y 05; DIA-900031 |
| Cómo presentar | Error en neutros y en el resto por separado |

### E4. Refinar para una escena, obra o paleta

Los propósitos se agrupan por tipo de escena, es decir, por la paleta que contiene. Por ejemplo, un gran cielo azul cobalto exige precisión en los azules. Un perfil universal solo se ofrece si los picos son bajos, la media es conforme y generaliza.

| Campo | Contenido |
|---|---|
| Cómo lo pide el usuario | «Voy a fotografiar piel», «este cuadro tiene muchos azules», «cuida estos colores» |
| Qué preguntar | Qué colores importan (familia, imagen de la obra o valores Lab) y cuánto puede empeorar el resto |
| Criterio principal | Menor error en los parches cercanos a la paleta o familia |
| No debe empeorar | Media global y máximo más de lo acordado |
| Primer paso | `evaluate_palette_and_priorities`: comprobar si la carta tiene parches cerca de esos colores |
| Herramientas | `run_refinement_pareto_sweep`, `refine_calibration_model` (`family_ids`, `max_mean_increment`, `max_patch_error`); `analyze_rendered_target` si se revela fuera |
| Conocimiento | Playbooks 07 y 07_1; DIA-900030 |
| Cómo presentar | Mejora en los colores de interés, coste en los demás y base de la cifra |
| Límites | Un color sin parches cercanos no se puede comprobar. El refinamiento solo produce una matriz 3×3 |

### E5. Multicaptura

| Campo | Contenido |
|---|---|
| Cómo lo pide el usuario | «Tengo velos en las muestras densas», «necesito un perfil de doble iluminante» |
| Propósito | Compensar velos o reflejos en muestras densas combinando tomas polarizadas, difusas o de distinto ángulo; y crear perfiles de doble iluminante |
| Criterio principal | El del objetivo de color, comparando con la toma única sobre un conjunto independiente |

### Perfiles según el destino

| Destino | Curva tonal |
|---|---|
| ICC (escáneres) | Habitual, para normalizar la imagen |
| DCP y CAL | No necesaria; el sistema es muy lineal salvo fallos de exposición |

La curva se usa sobre todo para corregir subexposición o levantar niveles. No forma parte del criterio de color.

## 6. Cómo elige el agente el objetivo

- El agente pregunta qué tipo de escena se va a fotografiar. Si el usuario no la conoce o no importa, se aplica **G0** y se ofrecen las especializaciones al presentar el resultado.
- Si el propósito es ambiguo («que quede bien»), el agente pregunta por el tipo de escena antes de optimizar.
- Si pide dos cosas incompatibles, el agente muestra el compromiso y decide el usuario.

## 7. Brechas detectadas en el código actual

| Brecha | Efecto | Dónde se resuelve |
|---|---|---|
| El comparador usa `BALANCED` por defecto (0,5 media + 0,3 P95 + 0,2 neutros) | G0 no se aplica si el agente no pide `MIN_MEAN_DELTA_E00` | Metron o `camera-calibrations` |
| El refinamiento desde MCP y la interfaz no hace validación cruzada (solo la CLI) | Sin captura independiente, la cifra de un modelo refinado es de ajuste y no es comparable con la validación cruzada de los demás modelos. **Afecta a E1 y E4** | `camera-calibrations` |
| El tope de error en neutros existe en el optimizador, pero no se expone en MCP, interfaz ni CLI, aunque el playbook 07 lo da por disponible en API/MCP | No se puede proteger la neutralidad al refinar | `camera-calibrations` |
| «Neutro» se define como C* < 10 al comparar modelos y C* ≤ 5,5 al refinar | E3 puede medir parches distintos según la etapa | `camera-calibrations` |
| El refinamiento aproxima por una matriz 3×3 un modelo base no lineal | Refinar puede empeorar el modelo de G0 | Advertencia del agente; revisión de la etapa |
| DIA-900015 solo avisa por encima de 3 ΔE00 de media | La referencia del laboratorio es 2 | Metron |
| No se registra si la referencia CGATS es genérica o medida sobre la propia carta; la validación la anota como medida si nada lo declara | No se puede diagnosticar el error debido a la referencia | `camera-calibrations` |
| Ningún DIA trata la referencia genérica o la carta envejecida | El agente busca la causa en el modelo | Metron |
| El refinamiento limita el incremento de la media, no su valor final | No puede aplicar el tope de 2,5 | `camera-calibrations` |
| Metron no tiene objetivos para E1 a E4 | El agente no puede deducir el criterio a partir del conocimiento publicado | Metron |
| Las reglas RUL-000009 a 012 expresan conformidad con normas | Contradicen el principio 1 | Metron, mediante ADR |

## 8. Preguntas y respuestas

Las respuestas 1 a 5 están incorporadas en los apartados 2 a 7. Confirmado el 2026-12-18: una media entre 2 y 2,5 solo se admite como precio de contener un pico mayor de 3.

1. ¿El intervalo de 1 a 2 ΔE00 es de media, de peor parche o de ambos?
RESPUESTA: SEgun la literatura, los errores en ΔE00 proximos al JND estan en un umbral de 1–2 ΔE00. 
Es decir, un promedio por <2 unidades ΔE00 es un buen umbral de conformidad. 
En ΔE00 una diferencia perceptible comienza sobre 0.8 unidades, por lo que un error <1 se puede redondear como por debajo o proximo al umbral de discrimiación, es decir, dos muestras serian iguales en apariencia
A partir de un ΔE00 >1.8 hablariamos de diferencias ya apreciables, por lo que 2 puede ser el umbral de conformidad límite
A nivel de errores máximos cualquier error >3 unidades para ΔE00 ya se puede considerar un error crítico, por tanto no aceptable. Por tanto el error máximo admisible deberia estar <3

Pero por ejemplo si se pide un refinamiento en base a una paleta de colores y el error máximo esta muy lejos de la paleta de colores, podría ser admisible un >3 mientras los colores proximos a la paleta esten contenidos 

2. ¿Cuánto puede empeorar la media para contener el máximo o mejorar una paleta?

RESPUESTA: La media nunca deberia superar los 2.5 para contener un pico máximo que este >3 sino estariamos penalizando en exceso la mayoría para contener uno. 
Como indicaba antes, cuando se solicite un refinamiento sobre un pico maximo y sea inviable una mejora se debe plantear trabajar sobre paletas para saber que colores se pueden sacrificar y cuales mejorar



3. ¿El objetivo general es la media mínima, como recoge G0, o el criterio equilibrado actual?

La media mínima es el objetivo general multipropósito, pues desconocemos si un pico máximo es o no representativo de una escena. 
El criterio equilibrado es un objetivo específico cuando un pico máximo puede ser significativo en una escenas

4. ¿Qué otros propósitos faltan (reproducción de obra, piel, producto, multicaptura)?

Los propositos se deberian agrupar esencialmente por tipo de escena, es decir, al final por que tipo de paleta de colores tenemos en la escena. 
Por ejemplo si digitalizamos papeles o fotografía antigua en BN dado que la paleta se situa en los neutros, debemos exigir neutralidad
Si vamos a digitalizar una obra con un gran cielo azul cobalto, debemos exigir precisión en las paletas azules
En la práctica, plantear perfiles de color universales, salvo que se consigan picos máximos mínimos, y promedios aceptables y con capacidad de generalización, no parece razonable

La multicaptura en nuestro sistema tiene el proposito de compensar velos, o flares sobre muestras más densas mediante funsiones de imágenes polarizadas, difusas, diferente angulo etc. Tambien tiene por objeto los perfiles con iluminante doble

5. ¿Los perfiles ICC y DCP necesitan criterios distintos?

Lo perfiles ICC siempre van orientados a escáneres, y por la arquitectura del pipeline suelen llevar una curva tonal que normaliza la imagen. Los perfiles DCP y los CAL no tienen porque llevar curva, normalmente el sistema es muy lineal salvo fallos de exposición

La arquitectura de las curvas de tono casi siempre esta referida a problemas de exposición, donde la imagen queda subexpuesta  y es necesario normalizarla o levantar un poco los niveles 

## 9. Validación del mapa

Antes de trasladarlo a Metron se prueba con dos o tres capturas reales: una sin problemas, una con caída de luz y una con una paleta de interés. En cada una se anota qué modelo elige el criterio y cuál elegiría el responsable del laboratorio. Las discrepancias corrigen el criterio, y los casos acordados pasan a `benchmarks/`.


## Diagnósticos

| Problema observado | Señal en la aplicación | Acción |
|---|---|---|
| Iluminación no uniforme (el más frecuente; se relaciona con ΔE muy altos) | Diagnóstico de uniformidad | DIA-000003, DIA-900021, DIA-900022 |
| Carta de parches pequeños y lejana | `HIGH_VARIANCE`, `SPATIAL_GRADIENT`, pocos píxeles | DIA-900006, DIA-900018; repetir la toma más cerca |
| Referencia genérica o carta envejecida (error algo más alto que no baja con el modelo) | Ninguna hoy | Preguntar el origen del CGATS; recomendar medir la propia carta |

Observaciones originales:

Por el momento los problemas que he encontrado con camera-calibrations a base de hacer pruebas parece ser que se centran en:

Primeramente en problemas de uniformidad de la iluminación sobre la carta la cual provoca desviaciones sobre las mediciones parche por parche contaminando el proceso completo. 
Por lo visto con el control que tiene Camera-calibration para uniformidad, estos problemas parecen bastante frecuentes y se correlacionan bien con diagnosticos de errores deltas muy altos

Un segundo poblema observado son cartas de color de parches pequeños, que se han emplazado muy lejos  de la camara por tanto el muestreo implica regiones muy pequeñas, dando errores tipo "HIGH_VARIANCE" o  "SPATIAL_GRADIENT"

Otro tipo de errores son más operativos y se suelen situar en archivos de REFERENCIA generalistas que no representan con precisión la carta analizada por eso impiden alcanzar errores deltas bajos, no por metodología sino por falta de precisión en la referencia, este quizas sea uno de los grandes problemas al que se pueden enfrentar muchos usuarios. 
Por ejemplo yo uso archivos CGATS medidos sobre mis propias cartas, pero un usuario podria usar archivos genéricos sobre cartas envejecidas acumulando errores levemente más altos, esto sería un diagnóstico muy importante a considerar. 
