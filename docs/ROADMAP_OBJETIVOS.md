# Roadmap de objetivos

**Fecha:** 2026-12-18. **Estado:** propuesta. Complementa a [00_ROADMAP.md](00_ROADMAP.md), no lo sustituye.

**A 2026-12-20:** G0 está publicado en `staging` y se ha ejecutado desde un agente.

Evidencias en [ANALISIS_AGENTE_Y_ECOSISTEMA_2026-12-18.md](ANALISIS_AGENTE_Y_ECOSISTEMA_2026-12-18.md); propósitos en [MAPA_OBJETIVOS.md](MAPA_OBJETIVOS.md).

**Meta:** «hazme un perfil» o «cuida estos colores», sin dictar un protocolo, termina en un perfil con sus errores, la base de cada cifra y el compromiso elegido.

**Reglas de avance:** primero `camera-calibrations`; cada hito se cierra con una prueba sobre capturas reales; no se abre la siguiente aplicación antes de cerrar R2.

```mermaid
flowchart LR
  G1[G1 Grafo de G0] --> R1[R1 Resultado y evidencia]
  R0[R0 Desbloquear] --> G1
  R1 --> R2[R2 Grafos de los demás objetivos]
  R2 --> R3[R3 Agente más ligero]
  R1 --> R4[R4 Refinamiento]
  R1 --> R5[R5 Multicaptura]
  R2 --> R6[R6 Ecosistema]
```

**Primer paso:** G1. De R0 solo quedan sus comprobaciones, que se hacen en la primera ejecución de G1.

**Enfoque:** el conocimiento que guía al agente es un grafo de decisión; los playbooks quedan como consulta. Cada nodo declara qué observar, qué regla decide y qué salidas tiene, incluida la de dato desconocido.

## G1. Primer recorrido: el grafo de G0

Diseño en [GRAFO_OBJETIVO_G0.md](GRAFO_OBJETIVO_G0.md). Se completa un solo objetivo, «menor media», de extremo a extremo.

| Paso | Contenido | Dónde |
|---|---|---|
| G1.1 | Revisar el borrador: causas y su orden, salidas y límite de repeticiones | Responsable del laboratorio |
| G1.2 | ADR: representación de nodos y aristas, y cómo se recorre | Metron |
| G1.3 | Entregar media cruzada, máximo, peor parche y sobreajuste al terminar el ajuste, no al pedir la exportación | `camera-calibrations` |
| G1.4 | `MIN_MEAN` por defecto; señalar media por encima de 2 y máximo por encima de 3 | `camera-calibrations` |
| G1.5 | Registrar el origen de la referencia (genérica o medida) y declarar «generalización no comprobada» sin conjunto independiente | `camera-calibrations` |
| G1.6 | El motor devuelve solo el nodo actual y sus salidas, y recuerda las causas revisadas | Metron |
| G1.7 | Prueba con capturas reales: una sin problemas, una con caída de luz y una con parches pequeños | `benchmarks/` |

**Salida:** ante «hazme un perfil», el agente recorre el grafo sin leer los playbooks de antemano, cada bifurcación queda explicada y el resultado coincide con la elección del responsable o la diferencia se anota.

## R0. Desbloquear la validación

> **Estado (2026-12-18):** implementado en `camera-calibrations` y `spectral-labs`, sin commit. Comprobado con la carta y la paleta virtual de la D90, con la regeneración de la paleta simulada a mano. Pendiente: regenerar las paletas desde `spectral-lab` y una ejecución completa del agente.

| Tarea | Dónde |
|---|---|
| El MCP carga los mismos conjuntos que la interfaz | `camera-calibrations` |
| Identidad de cámara compartida entre la carta y la muestra virtual, sin relajar la comprobación | `spectral-labs`, `camera-calibrations` |
| Declarar en la paleta virtual la toma de alineación y avisar si el modelo es de otra | `spectral-labs`, `camera-calibrations` |
| Avisar cuando cámara, escala o blanco no coinciden | `camera-calibrations` |
| Actualizar el contrato del conjunto virtual | `camera-calibrations` |
| Dejar de emitir alias que Metron rechaza | `camera-calibrations` |

**Salida:** el agente y el panel de refinamiento cargan la misma paleta virtual; validar con la toma que no corresponde produce un aviso; una ejecución completa sin errores 400.

## R1. Un resultado que se pueda decidir

| Tarea | Dónde |
|---|---|
| Ficha de comparación: por candidato, media, P95, máximo, neutros y paleta en carta, validación cruzada y conjunto independiente | `camera-calibrations` |
| El agente entrega la ficha y la recomendación antes de exportar | `camera-calibrations`, Metron |
| El criterio se elige según el objetivo; comparación pareada para los empates | `camera-calibrations` |
| Convertir los cálculos del análisis en una prueba repetible | `benchmarks/` |

**Salida:** en tres capturas (sin problemas, con caída de luz, con paleta de interés), la elección propuesta coincide con la del responsable o la diferencia queda anotada como corrección del criterio.

## R2. Grafos de los demás objetivos

Un grafo por objetivo, reutilizando los nodos de G1.

| Tarea | Dónde |
|---|---|
| Objetivos E1 a E5 con su criterio, sus preguntas y su grafo; el tipo de escena es la primera pregunta | Metron |
| Método general sin parámetros heredados de unas pocas sesiones | Metron |
| DIA para los compromisos: media frente a máximo, carta frente a conjunto independiente | Metron |
| Bajar a 2 ΔE00 de media el aviso de DIA-900015 y añadir el de máximo por encima de 3 | Metron |
| DIA para referencia genérica o carta envejecida; priorizar uniformidad, tamaño de parche y referencia | Metron |
| Localizar y verificar la fuente de los umbrales 1, 2 y 3 ΔE00 antes de publicarlos | Metron |
| ADR: conformidad con un criterio en lugar de certificación; normas reasignadas a ImageQA | Metron |

**Salida:** una petición en lenguaje normal, sin identificadores ni protocolo, llega al objetivo correcto en los casos de R1.

## R3. Un agente más ligero

| Tarea | Dónde | Referencia actual |
|---|---|---|
| Retirar las 9 `knowledge_*` cuando `csk_*` cubra su función | `camera-calibrations` | Dos superficies de conocimiento |
| Ofrecer solo las herramientas del nodo en curso | `camera-calibrations` | Catálogo de unos 42 600 tokens |
| Consultar el vocabulario por parte, no entero | Metron | Unos 30 500 tokens |
| La aplicación comprueba las guardas al ejecutar; el agente no repite observar y comprobar | `camera-calibrations`, Metron | Dos llamadas previas por paso |

**Salida (propuesta):** catálogo por debajo de 10 000 tokens y un G0 con menos de 20 llamadas, sin perder ninguna guarda.

Las herramientas que ningún grafo use son las candidatas a retirar; por eso este hito va después de R2.

## R4. Rediseño del refinamiento (vía propia)

Depende de R0 y de la ficha de R1. No necesita esperar a R2.

| Paso | Contenido |
|---|---|
| R4.1 | Repetir la prueba del análisis con al menos otra cámara y otra paleta |
| R4.2 | Regla de aceptación: mejora por encima de un margen en el criterio elegido |
| R4.2b | Revisar el punto blanco preservado por defecto, midiendo neutros |
| R4.2c | Tope absoluto de media (2,5) y máximo objetivo (3); si no se alcanza, pasar a preguntar qué colores se sacrifican |
| R4.3 | Validación cruzada del refinado y tope de neutros en MCP e interfaz; una sola definición de neutro |
| R4.4 | Interfaz por intención, un control y tres veredictos; lo matemático, en modo avanzado |
| R4.5 | Comparar contra los demás modelos antes de refinar |
| R4.6 | Estudiar la optimización sobre paleta virtual con muestras reservadas |

**Salida:** toda mejora que se muestra está comprobada fuera del conjunto optimizado; si no la hay, se conserva el perfil. Un usuario completa «cuida estos azules» sin elegir una función objetivo.

## R5. Multicaptura funcional

| Paso | Contenido |
|---|---|
| R5.1 | Indicar qué métodos han dado resultado en la práctica |
| R5.2 | Campaña real: una toma frente a carta fusionada, sobre conjunto independiente |
| R5.3 | Cuatro funciones visibles, más la preparación del perfil de doble iluminante; el resto en modo investigación |
| R5.4 | Objetivos y DIA para cuándo proponer cada una (tras R2) |

**Salida:** cada función visible tiene un caso real que muestra su beneficio.

## R6. Ecosistema

| Orden | Tarea |
|---|---|
| 1 | Procedencia del perfil legible por `raw-machine` |
| 2 | Vocabulario común de error de color entre aplicaciones |
| 3 | `raw-machine` conectado a `csk_*` con un primer diagnóstico que derive a `camera-calibrations` |
| 4 | `spectral-lab` accesible por MCP para generar la paleta que pida el agente |
| 5 | ImageQA con las normas y sus umbrales verificados contra las fuentes |

**Salida:** un error alto en revelado produce comprobaciones ordenadas y, si procede, una derivación al perfilado con el motivo.
