# Arquitectura neuro-simbólica: del conocimiento que guía al conocimiento que actúa

**Fecha:** 2026-12-18. **Estado:** propuesta para revisión. No es un ADR ni modifica el código.

**Documentos relacionados:** [motor deliberativo](PROYECTO_METRON_MOTOR_DELIBERATIVO.md) (13 de diciembre, no implementado), [auditoría](AUDITORIA_2026-12-15.md) §5, [deliberación](DELIBERACION.md) (ADR 0008), [grafo de G0](GRAFO_OBJETIVO_G0.md) y [roadmap de objetivos](ROADMAP_OBJETIVOS.md).

## 0. Tesis

Metron contiene conocimiento y filtros, pero ningún componente **lleva el bucle**: mantiene el objetivo, sabe qué tarea está en curso, compara lo esperado con lo observado, elige otro método cuando uno fracasa y decide cuándo se ha terminado. Hoy ese papel recae en el modelo de lenguaje.

La propuesta es un **actor** determinista entre el modelo de lenguaje y el conocimiento, y un modelo de dominio expresado como **tareas y métodos de refinamiento**, no como secuencias ni como grafo plano.

## 1. Diagnóstico

### 1.1. Quién conduce hoy

| Conductor | Qué hace | Qué no hace |
|---|---|---|
| Modelo de lenguaje, guiado por el texto de instrucciones del MCP | Elige la siguiente herramienta | No garantiza orden, alternativas ni fin |
| Macro `auto_calibrate_and_generate_profile` de la aplicación | Secuencia fija de las etapas 05 a 09 | No admite otra secuencia ni otro objetivo |
| `csk_plan` y `csk_next_actions` | Aconsejan el primer paso pendiente de un método lineal | No ejecutan, no comprueban el resultado, no cambian de método |
| `csk_deliberate` (puntos de decisión) | Antes de una herramienta de escritura: pregunta, observa o detiene | No indica qué hacer después |

El bucle está **cerrado como filtro y abierto como control**. Tampoco es un planificador PDDL: no hay búsqueda, sino secuencias escritas a mano con guardas.

### 1.2. Comprobado en el código

| Hallazgo | Cómo se ha comprobado |
|---|---|
| Con `MTH-000001`, `csk_next_actions` no pasa de `s09_validate`: el paso no declara efectos, así que nunca se considera hecho y la exportación no se ofrece | Ejecutado con el motor en memoria |
| El método minado `MTH-900003` tiene cuatro pasos sin efectos, los dos primeros incluidos | Fichero; el bloqueo se deduce del código |
| `csk_plan` toma el primer método del objetivo sin mirar su aplicabilidad (`engine/service.py`, ya señalado como M1 en la auditoría) | Lectura de código |
| El esquema admite aristas `branch`, `loop`, `fallback` y pasos `decision`, `sub_method`, `checkpoint`; el motor no usa las aristas y ningún método emplea esos tipos | Lectura de código y de los métodos |
| Cuatro objetivos y cuatro métodos curados, uno por objetivo. La publicación añade el minado a `GOL-000001`, pero `csk_plan` toma el primero sin compararlos | Release base y script de publicación |
| Los objetivos no declaran una condición observable de cumplimiento | Definición de `GOL` |
| El estado tiene dos representaciones: `state_vars` (métodos y reglas) y `finding.*` (puntos de decisión), que llegan por canales distintos | Código de ambos repositorios |

La primera fila es un defecto que afecta hoy a cualquier agente que siga el procedimiento, con independencia de esta propuesta.

## 2. Marco conceptual

Ghallab, Nau y Traverso distinguen **planificar** (anticipar) de **actuar** (refinar tareas en comandos, vigilar su efecto y reaccionar), y describen un motor de actuación basado en métodos de refinamiento, heredero de los sistemas PRS ([capítulo 3](https://resolve.cambridge.org/core/books/automated-planning-and-acting/deliberation-with-refinement-methods/8DD3354486B3B595CDD58EEA42B6F410)).

**En este dominio pesa más actuar que planificar.** El resultado de medir o ajustar no se conoce hasta ejecutarlo, de modo que anticipar varios pasos aporta poco; las cadenas de precondiciones ya van escritas en los métodos. La propuesta del 13 de diciembre ponía el peso en la búsqueda (HTN, beam, casos); aquí se adelanta la actuación y se aplaza la búsqueda.

| Concepto | Papel en Metron |
|---|---|
| Ontología | Tipos de objetos (captura, carta, referencia, dataset, modelo, perfil) y de qué depende cada uno |
| Operadores al estilo PDDL | Comandos: precondiciones, resultados posibles y qué invalidan |
| Métodos de refinamiento (HTN) | Conocimiento procedimental: cómo se logra una tarea y qué probar si falla |
| Grafo de transición de dominio | Valores de **una** variable y las acciones que la cambian ([Helmert, 2006](https://arxiv.org/pdf/1109.6051)). Sirve como análisis (¿es alcanzable?, ¿qué se invalida?), no como representación del procedimiento |
| Modelo de lenguaje | Traduce la petición, conversa y explica; sus propuestas las verifica el componente simbólico, en la línea de [LLM-Modulo](https://arxiv.org/abs/2402.01817) |

## 3. Estructura propuesta

```mermaid
flowchart TB
    U([Usuario]) <--> L["Lenguaje (LLM)<br/>intención → tarea y parámetros<br/>preguntas y explicaciones"]
    L <-->|iniciar, responder, estado, explicar| A["Actor<br/>agenda, refinamiento, vigilancia, reintento"]
    A <-->|"¿qué toca ahora?"| M["Modelo de dominio (Metron)<br/>tareas, métodos, comandos, criterios, reglas"]
    A <-->|comandos y observaciones| P["Aplicación<br/>efectores y sensores"]
```

### 3.1. Modelo de dominio

| Elemento | Contenido | Hoy | Falta |
|---|---|---|---|
| Objetos | Artefactos y dependencias | La aplicación descarta hechos caducados | Declararlo en el conocimiento |
| Estado | Variables con alcance y vigencia | Dos vocabularios | Unificarlos |
| Comandos | `CAP` con precondiciones | `reads_writes` | Resultados posibles e invalidaciones |
| Tareas | Qué se quiere, con **condición observable de cumplimiento** | `GOL` con palabras clave | La condición |
| Métodos | Tarea, aplicabilidad, cuerpo, comprobación | `MTH` lineal | Varios por tarea, subtareas, salida en fallo |
| Elección | Orden entre métodos, criterio entre candidatos, diagnóstico | Puntos de decisión | Que un diagnóstico señale qué método probar |

El cuerpo de un método necesita seis construcciones y no más: **secuencia**, **subtarea**, **observar**, **preguntar**, **comparar** (ejecutar las alternativas aplicables y elegir por criterio, necesario para escoger modelo) y **repetir con límite**.

### 3.2. El bucle

```text
mientras queden tareas en la agenda:
    si la condición de la tarea se observa cumplida:  cerrarla
    si falta un dato:                                 observarlo o preguntarlo
    elegir un método aplicable no agotado, según orden y diagnóstico
        si no queda ninguno:                          la tarea falla y sube al nivel superior
    ejecutar su siguiente comando
    observar el resultado, invalidar lo que dependa y comparar con lo esperado
```

Invariantes, coherentes con AGENTS §5:

- La decisión es una función pura del conocimiento, la agenda y los hechos.
- Un dato desconocido nunca selecciona un método ni cumple una tarea.
- Una tarea solo se cierra con hechos observados, nunca con efectos previstos.
- Cada remedio tiene un máximo de intentos, así que el bucle termina.
- Se conserva el **mejor** candidato obtenido, no el último.
- Cada elección queda registrada con sus hechos, para poder explicarla.
- El código del actor no nombra ningún fenómeno (invariante 1 de la deliberación).

### 3.3. G0 como tareas y métodos

```text
Obtener perfil de menor media            cumple: exportado, con media y máximo observados
├─ Asegurar una captura válida           métodos: muestrear · ampliar muestreo · repetir foto
├─ Asegurar iluminación utilizable       métodos: ya uniforme · compensar · ponderar · repetir foto
├─ Asegurar referencia coherente         métodos: tal cual · reordenar · cambiar fichero
├─ Elegir modelo                         comparar candidatos; si media > 2, diagnosticar causa
├─ Comprobar generalización              métodos: conjunto independiente · declarar no comprobada
└─ Entregar                              presentar, preguntar si hay compromiso, exportar
```

Las tareas «asegurar» se reutilizan en E1 a E5, y «repetir foto» se escribe una vez. En un grafo plano por objetivo habría que repetirlas en cada grafo.

## 4. Dónde vive el bucle

| Opción | Funcionamiento | A favor | En contra |
|---|---|---|---|
| A. Metron decide y el agente bombea | El agente pide el siguiente comando, lo ejecuta y devuelve el resultado | Poco código en las aplicaciones | El agente puede desviarse; una ida y vuelta del modelo por paso |
| **B. Ejecutor en la aplicación (recomendada)** | Un ejecutor genérico lleva el bucle, pregunta a Metron y llama a las herramientas; el modelo de lenguaje solo interviene en preguntas y explicaciones | Bucle garantizado, pocos tokens, catálogo reducido | Cada aplicación necesita el ejecutor (biblioteca común) |
| C. Situación actual con mejores instrucciones | El modelo de lenguaje conduce | Sin desarrollo | No resuelve el problema |

En B la lógica de decisión reside en Metron, pura y comprobable; el ejecutor no sabe de color. Para el modelo de lenguaje es una herramienta que avanza hasta necesitar una respuesta o terminar, y entonces le devuelve el control; las ejecuciones largas exigen además poder consultar su estado. La aplicación ya tiene un embrión: ante el veredicto `observe`, el punto de control ejecuta las herramientas de observación por sí mismo. El ejecutor sustituiría a la macro fija. Las herramientas por etapa se conservan para el modo experto.

## 5. Comprobación del bucle

Un guion desechable de unas 70 líneas, sobre el evaluador de cuatro valores existente y con datos inventados, recorrió cuatro casos: luz uniforme, gradiente corregible, ajuste insuficiente que exige repetir la foto y objetivo inalcanzable. En los cuatro terminó y eligió la rama esperada.

Dejó dos requisitos a la vista: repetir la foto debe **invalidar** lo derivado, y en el caso sin solución el guion informó del último resultado, cuando debe informar del mejor.

No demuestra nada sobre calibración real ni sobre el rendimiento del diseño completo.

## 6. Qué se conserva y qué cambia

| Activo | Destino |
|---|---|
| Evaluador, efectos y vocabulario (`logic/`) | Base del actor |
| Puntos de decisión | Siguen como guardas; además eligen método |
| `csk_plan`, `csk_next_actions` | Sustituidos por el actor |
| Macro de la aplicación | Sustituida por el ejecutor |
| Grafo de G0 | Pasa a ser una vista derivada de tareas y métodos |
| Minería (K5) | Propone métodos candidatos; no se publican solos |
| Propuesta del 13 de diciembre | Se adoptan estado y linaje, metas formales y replanificación; búsqueda, casos, APE y MCTS quedan aplazados, como recomendó la auditoría |

## 7. Plan con criterios de continuidad

| Fase | Entregable | Continuar solo si |
|---|---|---|
| F0 | Corregir el bloqueo en `s09_validate` y la elección de método | Hay prueba de regresión |
| F1 | ADR: tarea, método, comando, estado unificado; G0 escrito como datos | Tres casos reales se recorren a mano sin añadir construcciones |
| F2 | Actor puro en `logic/` con pruebas de propiedades (termina, es determinista, no cierra sin evidencia) | Los casos simulados pasan |
| F3 | Ejecutor en `camera-calibrations` para G0 | Con tres capturas iguala o mejora el resultado actual, con menos llamadas y tokens |
| F4 | E1 y diagnóstico como elección de método | E1 reutiliza las tareas de G0 sin copiarlas |
| F5 | Condicional: composición por dependencias y casos | Hay situaciones que ningún método resuelve |

Respecto al roadmap: la ficha de R1 es la entrada de F3; R2 equivale a F4; R3 se obtiene en buena parte con F3; R4 pasa a ser el conjunto de métodos de E1. El paso G1 se sustituiría por F1 a F3.

## 8. Decisiones abiertas

1. Dónde vive el bucle (apartado 4).
2. Si el orden entre métodos lo fija quien los escribe o se calcula con un criterio.
3. Qué ocurre cuando el usuario cambia algo a mano en la interfaz durante una ejecución. Se propone invalidar y volver a evaluar.
4. Cuántos intentos admite cada remedio.

## 9. Límites de este análisis

No se ha consultado el servidor desplegado ni probado la interfaz. La prueba del motor usó en memoria la release de referencia `m5_reference_case.json`; `MTH-000001` figura igual en la release base de publicación. De la bibliografía se han consultado resúmenes y registros, no los textos completos.
