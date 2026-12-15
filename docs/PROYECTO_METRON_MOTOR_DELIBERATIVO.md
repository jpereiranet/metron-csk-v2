---
title: "Metron CSK v2 — Motor deliberativo de planificación científica y exploración de procedimientos"
version: "0.1.0"
status: "proposal_for_review"
date: "2026-12-13"
language: "es"
target: "metron-csk-v2"
suggested_repository_path: "docs/design/PROYECTO_METRON_MOTOR_DELIBERATIVO.md"
---

# Metron CSK v2: motor deliberativo de planificación científica y exploración de procedimientos

**Documento de diseño técnico y propuesta de desarrollo para deliberación con los agentes de ingeniería.** No constituye un ADR aprobado ni una orden de implementación inmediata. Los identificadores, contratos, nombres de módulos y presupuestos que introduce son propuestas que deberán contrastarse con el repositorio y con pruebas de rendimiento.

## Resumen ejecutivo

Metron CSK v2 está concebido como un servicio de conocimiento científico y razonamiento neuro-simbólico para agentes que operan aplicaciones de análisis y procesamiento de imagen. Su diseño combina contratos de herramientas MCP, variables de estado tipadas, reglas evaluables, objetivos, procedimientos, evidencia bibliográfica y experiencia extraída de trazas.

El propósito de esta ampliación es pasar de la recuperación e instanciación de procedimientos previamente conocidos a la **síntesis, evaluación y adaptación de procedimientos nuevos a partir del estado real de las aplicaciones, sus capacidades y el conocimiento científico disponible**. El nuevo componente deberá poder explorar varias secuencias posibles de operaciones, descartar las incompatibles, estimar costes, identificar observaciones necesarias, reutilizar experiencias y revisar su plan conforme se obtengan resultados experimentales.

Se propone un *Decision Engine* centralizado dentro de Metron, no un motor independiente en cada aplicación. Combinará planificación jerárquica de tareas (HTN), búsqueda heurística acotada, planificación inversa por dependencias, razonamiento basado en casos (CBR), diagnóstico activo, evaluación multiobjetivo y replanificación online. Se reservarán los métodos de síntesis SAT/SMT, APE, planificación contingente completa, Monte Carlo Tree Search (MCTS) y aprendizaje de políticas para fases posteriores, condicionadas por la evidencia de utilidad y los costes de explotación.

El conocimiento actúa como mecanismo de reducción del espacio de búsqueda. El motor no debe explorar indiscriminadamente todas las combinaciones de herramientas disponibles ni asumir que los resultados científicos de una transformación son predecibles a priori. Las aplicaciones conservan la ejecución determinista, la experimentación numérica y los archivos originales. Metron conserva la autoridad sobre la admisibilidad, la selección metodológica, las reglas científicas y la trazabilidad; el agente interpreta objetivos, obtiene observaciones, ejecuta las acciones autorizadas y comunica resultados.

La primera entrega deberá demostrar, con `camera_calibration`, que es posible componer un plan no almacenado explícitamente como `MTH`, ejecutarlo a través de MCP, reaccionar ante una validación desfavorable y conservar una auditoría reproducible, sin relajar las garantías de conformidad ni introducir un consumo de servidor desproporcionado.

## 0. Cómo interpretar esta propuesta y sus fuentes

### 0.1. Base documental y límites de la revisión

| Ref. | Documento interno | Uso en este proyecto |
|---|---|---|
| D1 | `DISENO_METRON_CSK_V2.md`, §§2, 4–14, 17–18 | Arquitectura, entidades, tablas, lógica, planificador, MCP, minería, publicación y pruebas |
| D2 | `00_ROADMAP.md`, §§3–4, 6–7 | Hitos M0–M9, entregables, dependencias y criterios de salida |
| D3 | `analisis_metron_para_agentes.md`, §§2–4, 8–9 | Diagnóstico de v1 y motivación del rediseño; no se interpreta como auditoría de v2 |
| D4 | `0001-english-canonical-language.md` | Idioma canónico inglés |
| D5 | `0002-immutable-versions-and-releases.md` | Identidad, versiones inmutables y releases |
| D6 | `0003-four-valued-fail-closed-logic.md` | Lógica de cuatro valores y seguridad |
| D7 | `0004-closed-vocabulary-and-generated-capabilities.md` | Vocabulario cerrado y contratos generados |
| D8 | `README.md` | Estado declarado y estructura de paquetes |

Se ha revisado la documentación interna disponible, no el código ejecutable, la base de datos desplegada ni los manifiestos reales de las aplicaciones. Hay una discrepancia documental: D2 §3 y D8 sitúan el proyecto en M4, mientras que las listas de D2 §4 marcan numerosas tareas de M5–M9 como realizadas. Por ello, las referencias a elementos existentes significan que están especificados o declarados como implementados, no que se haya comprobado su funcionamiento. La primera fase de desarrollo debe resolver esta discrepancia.

La bibliografía adicional que se menciona como incorporada al proyecto no aparece en el inventario de archivos accesible durante la preparación de este documento. Se han contrastado externamente los registros y resúmenes de referencias fundamentales (sección 25), pero no se presenta una revisión exhaustiva de los textos completos ni se atribuyen a esos artículos las decisiones arquitectónicas específicas propuestas aquí.

Este documento de trabajo se redacta en castellano, como D1 y D2. Los contratos, identificadores, esquemas, mensajes canónicos y conocimiento publicado deberán respetar D4 y permanecer en inglés.

### 0.2. Convenciones

- **Existente/documentado**: elemento identificado en D1–D8, pendiente de verificar contra el código cuando corresponda.
- **Propuesto**: requisito o diseño introducido en este documento.
- **MUST / SHOULD / MAY**: obligación, recomendación y extensión opcional dentro de la propuesta, no del contrato vigente.
- **P0 / P1 / P2 / P3**: imprescindible para la primera entrega, ampliación temprana, experimentación avanzada y línea de investigación, respectivamente.
- Los ejemplos YAML/JSON, nombres semánticos de variables y nombres de herramientas que no procedan del manifiesto real son ilustrativos. No deben introducirse como identificadores publicados sin pasar por los validadores existentes.
- Se utiliza `release_id` para la versión del conocimiento; `capability_digest` para la huella de capacidades; `engine_version` para la implementación del motor y `policy_version` para las preferencias y configuración de búsqueda. No deben confundirse.

## 1. Objetivos, alcance y criterios de éxito

### 1.1. Objetivo general

Desarrollar una infraestructura de planificación científica capaz de sintetizar y adaptar secuencias ejecutables sobre las aplicaciones del laboratorio, con decisiones fundamentadas, verificables y reproducibles, a partir de un objetivo formal, el estado observado, las reglas publicadas y el conocimiento experimental disponible.

### 1.2. Objetivos específicos

| ID | Objetivo | Resultado esperado |
|---|---|---|
| OBJ-01 | Representar estados y objetivos formalmente | Determinar qué falta para alcanzar un objetivo y qué evidencias son necesarias |
| OBJ-02 | Generar movimientos admisibles | Obtener acciones concretas, argumentos resueltos, condiciones y restricciones |
| OBJ-03 | Simular efectos e invalidaciones | Explorar estados hipotéticos sin ejecutar ni falsear observaciones |
| OBJ-04 | Sintetizar procedimientos | Componer capacidades y submétodos incluso si no existe un método idéntico registrado |
| OBJ-05 | Comparar alternativas | Ranking explicable por coste, evidencia, riesgo, utilidad y calidad observada o estimada |
| OBJ-06 | Replanificar y diagnosticar | Elegir mediciones y remedios en función de resultados intermedios |
| OBJ-07 | Aprovechar experiencia histórica | Recuperar casos compatibles y mejorar prioridades mediante evidencia contextual |
| OBJ-08 | Aprender de nuevas ejecuciones | Generar candidatos metodológicos revisables, no nuevas reglas de producción automáticas |
| OBJ-09 | Controlar recursos | Limitar el esfuerzo computacional, el uso de memoria y las llamadas MCP |
| OBJ-10 | Coordinar aplicaciones | Planificar sobre capacidades de varias aplicaciones con artefactos y dependencias coherentes |

### 1.3. Fuera de alcance de la primera entrega

- Sustituir el evaluador AST, los contratos `CAP`, la base PostgreSQL, el registro de versiones o el planificador de procedimientos existente.
- Ejecutar herramientas de escritorio directamente desde el servidor Metron o transferir RAW/TIFF por defecto.
- Permitir que un LLM genere reglas normativas, código ejecutable, identificadores o efectos sin validación.
- Garantizar óptimos globales en espacios con costes continuos, resultados inciertos o búsquedas limitadas.
- Entrenar modelos profundos, utilizar aprendizaje por refuerzo o implantar un MCTS de producción antes de disponer de modelos de transición contrastados.
- Convertir todo plan generado en metodología científica validada. Ejecutabilidad, validez estructural, resultados experimentales y conformidad son propiedades distintas.

## 2. Fundamentos conceptuales y posición dentro de Metron

### 2.1. Analogía con motores de ajedrez y sus límites

| Ajedrez | Metron |
|---|---|
| Posición del tablero | Estado de hechos, artefactos, métricas y contexto de laboratorio |
| Movimiento legal | Acción MCP con argumentos compatibles y precondiciones verificadas |
| Reglas del juego | `RUL`, `STD`, restricciones físicas, contratos y autorización |
| Generador de movimientos | `ActionGenerator` |
| Simulador de movimientos | Modelo de transición simbólico |
| Biblioteca de aperturas | Métodos `MTH` curados y minados |
| Partidas previas | Trazas, episodios y resultados de K5 |
| Evaluación de posición | Distancia al objetivo, coste, calidad y riesgo |
| Tabla de transposiciones | Detección de estados equivalentes y caché de búsqueda |
| Búsqueda en árbol/grafo | Exploración de secuencias de acciones y resultados |
| Victoria | Objetivo formal satisfecho con evidencias requeridas |

No existe un adversario; Minimax y la poda alfa-beta no son las estrategias adecuadas por defecto. El mundo tampoco es completamente observable ni conocemos el resultado exacto de cada operación antes de ejecutarla. La transformación de una imagen puede ser determinista dado el archivo y la configuración, pero su calidad científica sigue siendo desconocida hasta medirla. Por tanto, la analogía es útil para la generación de movimientos, la búsqueda, la caché y la evaluación, no para trasladar sin cambios las técnicas de juego adversarial.

### 2.2. Reutilización de las capas de conocimiento de D1 §5

| Capa | Activos de Metron | Uso por el motor deliberativo | Ampliación |
|---|---|---|---|
| K1 Contratos | `CAP`, `VAR`, `MET`, `ALG`, `PAR`, `TRF` | Define acciones, hechos, datos y resultados permitidos | Semántica de efectos, invalidación, dominio de exploración, coste |
| K2 Lógica | `RUL`, `STD`, `DIA`, `RPT`, AST | Determina restricciones, aceptación, diagnóstico y explicación | Contexto de evaluación, selección de pruebas, distinción temporal de reglas |
| K3 Procedimientos | `GOL`, `MTH`, pasos, guardas y aristas | Define metas y estrategias de refinamiento | Metas formales, subobjetivos, composición, terminación y criterios de selección |
| K4 Fundamento | `SRC`, `DOC`, `CLM`, evidencia `EXP/EVD` | Justifica restricciones y elecciones científicas | Afirmaciones sobre orden, compatibilidad, límites y resultados comparables |
| K5 Experiencia | `facts`, `step_runs`, `outcomes`, minería | Prioriza acciones y recupera estrategias | Casos estructurados, alternativas, costes, incertidumbre y políticas empíricas |

No se propone una K6 documental. La deliberación es una función transversal del plano de razonamiento. Las decisiones se registran en el plano de ejecución y, cuando se generalizan tras revisión, pueden convertirse en conocimiento de K2–K5.

### 2.3. Relación con la literatura

La base científica combina la búsqueda heurística en espacios de estados [B2], la integración de planificación y actuación jerárquica [B1, B3], el razonamiento basado en casos [B4], la composición semántica de workflows [B5, B6] y, como extensión, la búsqueda estocástica [B7]. La biblioteca Unified Planning [B8] permite experimentar con motores externos mediante una representación común. Estas referencias motivan los enfoques, pero no especifican la arquitectura concreta de Metron ni demuestran su rendimiento en nuestras aplicaciones.

## 3. Auditoría inicial: qué debemos conservar, ampliar o construir

| Activo documentado | Fuente | Reutilización | Trabajo adicional | Prioridad |
|---|---|---|---|---|
| `logic/`, `predicate.schema.json` | D2 M1, D1 §7 | Evaluar predicados sin duplicar la lógica | Adaptador al estado observado/hipotético y pruebas de no regresión | P0 |
| Simulador de efectos tipados | D2 M1 | Propagación estructural | Efectos condicionales, invalidación, resultados posibles | P0 |
| `state_vars` | D1 §6.4, D7 | Vocabulario único | Ámbito por objeto, frescura, dependencias y proyección para planificación | P0 |
| `capabilities`, `cap_reads_writes`, `cap_outputs`, `cap_errors` | D1 §6.4, D2 M3 | Generación de acciones a partir de CAP | Precondiciones/efectos reutilizables por capacidad, clasificación y coste | P0 |
| `GOL` y `MTH` | D1 §§5.2, 6.5 | Objetivos y métodos conocidos | AST de meta, contratos de subobjetivos y descomposición jerárquica | P0 |
| `method_steps`, `method_edges` | D1 §6.5 | Grafos con guardas, ramas y fallback | Refinamiento, unificación de artefactos, bucles acotados | P0 |
| `engine/planner` (conceptual según README) | D1 §8.2, D8 | Baseline y primera vía de resolución | Backend deliberativo enchufable y estrategia escalonada | P0 |
| `engine/verifier`, `interpreter`, `explainer` | D1 §§8.3–8.5 | Validación independiente y diagnóstico | Explicar búsqueda, observar desviaciones, verificar cada plan generado | P0 |
| `csk_runtime.facts`, `plans`, `evaluations`, `step_runs`, `outcomes` | D1 §6.6 | Memoria de trabajo y auditoría | Snapshots, transiciones, alternativas y relación de replanificación | P0 |
| API REST y herramientas `csk_*` | D1 §9, D2 M6 | Mantener interfaz principal | Versionar nuevos campos, presupuestos, cancelación y replanificación | P0/P1 |
| `trace_bridge`, `mining/` M0–M10 | D1 §10, D2 M7 | Inferencia y minería de experiencias | Episodios de decisión, alternativas no ejecutadas, comparabilidad | P1 |
| Validador y publicador | D1 §11.5, D2 M2 | Releases inmutables | Validar operadores, metas, jerarquías y políticas de utilidad | P0 |
| Fábrica de destilación | D1 §18, D2 M4 | Evidencia verificable | Extraer precondiciones, orden, límites y comparaciones útiles para planificar | P1 |
| RLS, autenticación, licencias, exposición | D1 §14, D2 M8 | Autorizar consultas y acciones recomendadas | Aislamiento de caché, sesiones multiapp y cuotas de cálculo | P0 |
| Suite CI y benchmarks | D1 §13, D2 M8 | Baseline existente | Simulador de laboratorio, escenarios inéditos, medición de coste y seguridad | P0 |

La auditoría inicial MUST localizar las implementaciones reales de estos elementos, sus tests y contratos. En especial, D1 describe efectos tipados y el manifiesto declara lectura/escritura, pero no puede deducirse que toda capacidad disponga ya de una semántica de transición completa y reutilizable fuera de un `MTH`. Ese hueco es crítico: un esquema MCP de entrada/salida no es por sí mismo un operador de planificación.

## 4. Arquitectura de despliegue y frontera de responsabilidades

```mermaid
flowchart LR
    subgraph Client[Estación del usuario]
        LLM[Agente LLM]
        SDK[metron-client / SDK]
        Apps[Apps MCP: calibración, RAW, ImageQA, fusión]
        Exec[Algoritmos y experimentos locales]
        Files[Artefactos locales]
        LLM --> Apps
        Apps --> Exec --> Files
        Apps --> SDK
    end
    subgraph Online[Servidor Metron]
        API[FastAPI / MCP]
        Auth[Autorización y sesiones]
        Engine[Motor de conocimiento y verificador]
        Decision[Decision Engine]
        Worker[Workers de búsqueda acotada opcionales]
        DB[(PostgreSQL + pgvector)]
        API --> Auth --> Engine
        Engine <--> Decision
        Decision -. tareas intensivas .-> Worker
        Engine <--> DB
        Worker -. resultados .-> Engine
    end
    subgraph Offline[Fábrica de conocimiento]
        Mine[Minería de trazas y experimentos]
        Stage[Staging / candidatos]
        Validate[Revisión y validación de releases]
        Mine --> Stage --> Validate
    end
    LLM <-->|MCP directo| API
    SDK <-->|HTTPS / API federada| API
    DB -->|trazas autorizadas| Mine
    Validate -->|publicación atómica| DB
```

### 4.1. Decisión propuesta de despliegue

El motor se integra inicialmente como paquete interno `src/metron_csk/engine/decision/`. La API REST y el servidor MCP delegan en el mismo servicio de aplicación. No se crean microservicios ni se distribuye el conocimiento de producción a los clientes salvo que pruebas de carga o requisitos offline lo justifiquen.

El SDK local se comparte entre aplicaciones. Debe limitarse a identidad, contratos, observación, referencias de artefactos, comprobaciones técnicas, comunicación, ejecución experimental y trazas. No replica el motor normativo. Si la red falla, puede continuar la operación manual que admita la aplicación, pero no emitir una certificación de Metron ni reutilizar una autorización caducada. Los cálculos intensivos sobre imágenes e hiperparámetros permanecen locales; los modelos predictivos se entrenan offline; el servidor recibe hechos, métricas y resultados autorizados.

### 4.2. Modalidades de acceso

| Modalidad | Flujo | Finalidad |
|---|---|---|
| MCP directo | Agente → Metron MCP y MCP de cada aplicación | Coordinación multiaplicación y agentes externos |
| MCP federado | Agente → MCP de aplicación → SDK → API Metron | Simplificación de configuración y producto individual |
| API REST | Agente integrado, administración o ejecutor autorizado → API | Integración programática y pruebas |

Una recomendación de Metron no equivale por sí misma a una ejecución. La aplicación local conserva el control de su estado, verifica la revisión sobre la que se emitió la decisión, los argumentos y las puertas de usuario. Para proteger operaciones irreversibles o restringidas, puede exigirse un permiso de ejecución de corta duración ligado a sesión, acción, argumentos y estado, verificable localmente. Su diseño es objeto de un ADR y no presupone que ya exista.

## 5. Formalización del problema de planificación

Un problema queda definido por:

$$\mathcal{P} = (S, A, T, s_0, G, C, J, B)$$

- $S$: estados tipados del laboratorio, incluida la información desconocida.
- $A$: instancias de capacidades disponibles, con argumentos y ámbito.
- $T$: modelo de transición simbólico y, opcionalmente, empírico.
- $s_0$: estado inicial observado y versionado.
- $G$: condición de meta y requisitos de evidencia.
- $C$: restricciones de admisibilidad, invariantes, autorización y aceptación.
- $J$: objetivos de optimización contextualizados.
- $B$: presupuesto de búsqueda y ejecución.

Una trayectoria de planificación es $s_0 \xrightarrow{a_1} s_1 \dots \xrightarrow{a_n} s_n$. Cada $a_i$ es una instancia de `CAP` con argumentos válidos, no un nombre de herramienta libre. La relación $T(s,a)$ produce uno o varios estados hipotéticos. Para acciones puramente estructurales puede conocerse la transición nominal; para acciones científicas habrá resultados pendientes de observación.

Deben distinguirse tres garantías: (1) admisibilidad de la próxima acción sobre hechos actuales, (2) alcanzabilidad estructural de una meta bajo efectos y supuestos declarados y (3) satisfacción observada de la meta. Un plan que satisface (2) no demuestra (3). Si se alcanzan límites de búsqueda, no se puede afirmar que no exista solución.

## 6. Modelo de estados, observaciones y artefactos

### 6.1. Tipos de estado

| Tipo | Definición | Uso permitido |
|---|---|---|
| `observed` | Hechos observados por herramientas autorizadas, usuario o derivaciones verificadas | Ejecución, conformidad, diagnóstico |
| `simulated` | Efectos estructurales hipotéticos | Búsqueda y planificación |
| `predicted` | Estimaciones empíricas con incertidumbre | Ranking y diseño de experimentos |
| `historical` | Observaciones de sesiones anteriores conservadas como casos | Reutilización y aprendizaje |

Los estados históricos no prueban el estado actual. Una predicción no modifica `csk_runtime.facts` como si se tratara de una medición. La lógica de cuatro valores distingue `unknown` y `error`; estas categorías tampoco equivalen a probabilidad.

### 6.2. Proyección del estado observado

Se propone construir `ObservedState` a partir del registro append-only `facts` y los artefactos vigentes. Debe conservarse un punto de corte reproducible (`event_seq`/`state_revision`) y distinguir valores por alcance. Un booleano `model_available` no basta si hay varios modelos ajustados sobre datasets distintos.

Campos mínimos de una observación:

| Campo | Función |
|---|---|
| `var_name` | Nombre declarado en `state_vars` |
| `scope_id` | Captura, dataset, modelo, perfil, sesión u otro objeto registrado |
| `value`, `unit` | Valor tipado y unidad canónica cuando proceda |
| `status` | `known`, `unknown`, `invalidated` o `error` según contrato de observación; se proyecta explícitamente al evaluador existente |
| `source`, `evidence_ref` | Procedencia de la medición o derivación |
| `source_revision`, `observed_at` | Frescura y orden de la observación |
| `depends_on` | Artefactos/configuraciones de origen |

Para un mismo hecho se aplica una política de resolución explícita y versionada; no se elige simplemente el último valor si procede de una fuente no autorizada o de una revisión obsoleta. Los conflictos entre observaciones válidas se registran y bloquean la acción que dependa de ellos hasta aclararlos. Una variable desconocida no se rellena con `false`, cero o valor por defecto.

### 6.3. Identidad y linaje de artefactos

Cada artefacto se identifica mediante un ID opaco, tipo semántico, aplicación propietaria, versión de formato, huella de contenido cuando sea viable, huella de configuración y dependencias. Los archivos permanecen en la estación local. El servidor no requiere rutas absolutas, nombres de clientes ni contenido de píxeles para planificar.

```mermaid
flowchart LR
    RAW[RAW + configuración] --> ROI[Geometría de carta]
    ROI --> Samples[Muestreo]
    REF[Referencia CGATS] --> Dataset[Dataset preparado]
    Samples --> Dataset
    Dataset --> Model[Modelo ajustado]
    Model --> Validation[Validación]
    Model --> Profile[Perfil DCP]
    Validation --> Report[Informe]
    Profile --> Report
```

Un cambio en la geometría invalida el muestreo dependiente, los datasets, los modelos y los resultados de validación asociados a esa rama. No implica borrar el artefacto físico ni invalidar otras ramas independientes. La reactivación de un resultado previo requiere demostrar que su contexto de dependencia es equivalente.

### 6.4. Canonicalización y equivalencia de estados

Separar dos hashes:

- `snapshot_hash`: huella completa de estado y procedencia para auditoría.
- `planning_state_key`: proyección mínima relevante para el objetivo, con hechos, valores, estado de frescura, identidades de artefactos, tareas pendientes y restricciones de trayectoria.

Dos nodos son intercambiables a efectos de búsqueda solo si tienen iguales acciones futuras admisibles, meta y costes futuros bajo el modelo adoptado. Por ejemplo, si existe un límite de reintentos, debe formar parte de la clave; si un orden previo condiciona validez, también. No utilizar hashes de métricas aisladas ni aproximaciones numéricas que puedan agrupar estados a ambos lados de un umbral científico. La igualdad semántica debe validarse antes de activar la poda por transposición.

## 7. Operadores de planificación: ampliación de `CAP`

### 7.1. Contrato semántico

Se conserva `CAP` como identidad única de capacidad, generada desde el registro MCP. Se propone añadir una proyección de planificación vinculada a la misma versión. Las declaraciones de comportamiento técnico (lecturas, escrituras, invalidaciones, efectos y esquema de argumentos) deben exportarse desde la aplicación; las restricciones científicas y recomendaciones se vinculan mediante `RUL`, `CLM`, `MTH` y políticas publicadas. El manifiesto debe declarar qué capacidades no admiten simulación o exploración; no asumir que todas son operadores composables.

| Campo propuesto | Semántica |
|---|---|
| `planning_role` | `observe`, `transform`, `fit`, `validate`, `export`, `user_gate` u otro enum aprobado |
| `preconditions` | AST sobre hechos y objetos vinculados |
| `bindings` | Reglas de selección de artefactos y argumentos |
| `requires` / `produces` | Tipos semánticos de datos y artefactos |
| `effects` | Asignaciones tipadas y creación de referencias simbólicas |
| `invalidates` | Hechos o descendientes que dejan de ser válidos |
| `outcomes` | Transiciones nominales, fallo, resultado parcial y códigos de error |
| `observations` | Hechos que solo se conocen tras ejecutar |
| `exploration_domains` | Dominio finito o muestreo autorizado de argumentos |
| `cost_model` | Tiempo/CPU/RAM/intervención/llamadas estimados; fuente y contexto |
| `autonomy`, `idempotent`, `side_effects` | Conservar semántica contractual existente |
| `simulation_status` | `supported`, `partial`, `unsupported` |
| `evidence_refs` | Reglas, afirmaciones y evidencias pertinentes |

No toda capacidad que devuelve una métrica garantiza que esta sea válida. La acción de medición produce una observación o un fallo; la regla de aceptación se evalúa sobre el resultado real. Debe distinguirse la aplicabilidad técnica, la admisibilidad científica y la autorización del usuario.

### 7.2. Ejemplo de proyección declarativa

El siguiente YAML es un diseño de contrato, no un manifiesto extraído del repositorio. Los nombres de variables deben sustituirse por IDs o nombres registrados.

```yaml
planning_contract_version: "0.1"
capability_ref: "<CAP-id-and-version>"
planning_role: fit
simulation_status: partial
preconditions:
  op: and
  args:
    - {op: eq, var: prepared_dataset_available, value: true}
    - {op: eq, var: reference_available, value: true}
requires:
  - {binding: dataset, artifact_kind: prepared_color_dataset}
produces:
  - {binding: fitted_model, artifact_kind: color_model}
exploration_domains:
  model_family:
    kind: finite_enum
    values: [matrix, root_polynomial]
  degree:
    kind: conditional_enum
    when: {argument: model_family, equals: root_polynomial}
    values: [2, 3]
outcomes:
  - code: success
    effects:
      - {var: model_artifact_available, set: true}
    observes: [fit_metrics, numerical_stability]
  - code: numerical_instability
    effects: []
    recovery: "<DIA-id>"
  - code: insufficient_samples
    effects: []
    recovery: "<DIA-id>"
invalidates:
  - {kind: dependent_validation, scope: fitted_model}
cost_model:
  source: measured_when_available
  compute_class: low
```

`effects` asociados a `success` solo se simulan bajo la hipótesis nominal de éxito. Si la herramienta falla, el motor debe observar el estado real y no suponer que la acción no produjo ningún cambio. Los dominios de argumentos se intersectan con el JSON Schema, los límites físicos y las reglas de aplicabilidad. Si se amplía la gramática declarativa más allá del AST actual, deberá aprobarse mediante ADR (D6).

### 7.3. Generación de argumentos y control combinatorio

El motor no enumera valores de todos los parámetros numéricos. Los parámetros se clasifican en constantes resueltas, valores tomados del estado, opciones discretas, parámetros continuos optimizables localmente y entradas que requieren usuario. Solo se exploran opciones declaradas compatibles con el objetivo. Para parámetros continuos se pueden emitir tareas de experimentación por lotes en lugar de crear una rama por cada valor.

Los `read_only` que no producen una nueva observación pertinente se excluyen de la expansión, así como los pasos de UI sin capacidad MCP, acciones no licenciadas, herramientas obsoletas, argumentos desconocidos y acciones irreversibles no autorizadas. El conjunto de acciones candidatas debe calcularse por sesión a partir de las capacidades realmente disponibles, no del catálogo global.

## 8. Formalización de objetivos y procedimientos jerárquicos

### 8.1. Ampliación de `GOL`

Actualmente D1 §6.5 especifica objetivos con intención, contexto y tipos de salida. Para buscar automáticamente hace falta una condición formal de satisfacción que pueda evaluarse en estados simulados y observados. Se propone añadir `goal_predicate`, `required_evidence`, `required_artifacts`, `hard_constraint_refs`, `utility_policy_ref` y `completion_policy`.

Ejemplo conceptual:

```yaml
goal_slug: create_independently_validated_dcp
goal_predicate:
  op: and
  args:
    - {op: eq, var: profile_exported, value: true}
    - {op: eq, var: independent_validation_completed, value: true}
required_artifacts:
  - {kind: dcp_profile, binding: selected_profile}
required_evidence:
  - independent_validation_result
  - profile_artifact_lineage
  - applicable_acceptance_verdict
completion_policy: observed_only
utility_policy_ref: "<policy-id-and-version>"
```

La condición `independent_validation_completed` no prueba aceptación: el evaluador de meta debe comprobar además el veredicto pertinente, su alcance y que la validación corresponde al mismo modelo/perfil. Las normas aplicables y sus umbrales permanecen en `STD`/`RUL` y no se duplican en el objetivo.

### 8.2. HTN: reutilización y refinamiento de `MTH`

D1 §6.5 admite `sub_method`, `decision`, `checkpoint`, guardas, alternativas y bucles. Esto aproxima el modelo a las redes jerárquicas de tareas, pero no demuestra que exista un algoritmo HTN. Se propone utilizar `GOL` y tareas abstractas refinables en `MTH`, con tareas primitivas ejecutables como CAP y descomposiciones alternativas con condiciones. En el MVP, `sub_method` podrá expresar un subobjetivo resoluble contra métodos aplicables; los métodos pueden exigir resultados de pasos anteriores.

```text
create_validated_profile (abstract task)
  prepare_measurements
    load_capture / confirm_target / load_reference / sample_patches
  assess_capture_quality
    inspect_saturation / evaluate_uniformity
  fit_and_select_model
    matrix_method | root_polynomial_method | other_eligible_method
  validate_selected_model
    grouped_cv / independent_test (when available)
  export_and_verify_profile
  create_report
```

Los nombres son ilustrativos. Una descomposición define las condiciones de aplicación y la contribución al objetivo padre, el orden parcial de tareas, sus argumentos y los estados de salida. Las tareas independientes pueden admitir varios órdenes, pero se empieza con ejecución secuencial para reducir errores de concurrencia. No se permiten ciclos jerárquicos no acotados. La terminación se verifica por profundidad, límites de reintentos y detección de dependencias circulares.

La función del experto humano cambia: en lugar de escribir todas las trayectorias completas, cura operadores y restricciones, tareas abstractas y métodos de descomposición, junto con criterios de validez. El número de trayectorias combinables puede crecer sin necesidad de crear un documento por cada variante.

## 9. Arquitectura interna del motor

```text
src/metron_csk/
  logic/                         # evaluador AST y simulador existente
  capabilities/                  # manifiestos y registro CAP
  store/                         # releases y repositorios
  engine/
    planner/                     # baseline / instanciación de MTH
    verifier/                    # verificación independiente
    interpreter/                 # interpretación y diagnóstico
    explainer/                   # explicación
    decision/                    # NUEVO, nombres propuestos
      models.py                  # Problem, State, Action, PlanCandidate, Budget
      state_projection.py        # estado observado y corte del event log
      artifact_lineage.py        # dependencias e invalidación
      action_generator.py        # grounding y acciones elegibles
      transition_model.py        # estados sucesores hipotéticos
      goal_evaluator.py          # distancia y satisfacción de meta
      constraints.py             # adaptador de RUL/STD, no segundo evaluador
      relevance.py               # índice de productores y dependencias
      hierarchy.py               # refinamiento de tareas
      utility.py                 # objetivos, costes, Pareto
      experience.py              # interfaz CBR y estimadores
      diagnosis.py               # selección de comprobaciones
      replanner.py               # reparación y replanificación
      decision_service.py        # política de escalado y orquestación
      explanation.py             # justificaciones de exploración
      budget.py                  # límites, cancelación y contadores
      search/
        greedy.py
        beam.py
        astar.py                 # posterior, si se justifica
        adapters/                # UP / APE / SMT, opcional
```

La estructura exacta debe adaptarse al código real. Se evitan clases duplicadas de `State`, `RuleEvaluator` o `Plan` si ya existen. El núcleo de búsqueda MUST ser Python puro, sin I/O, sin consultas SQL internas ni dependencia de un modelo LLM. Los repositorios entregan un problema compilado para una release, con reglas, métodos, estadísticas y contratos autorizados. El motor devuelve un resultado estructurado; el servicio se encarga de persistencia, autenticación, exposición y transporte.

### 9.1. Interfaces mínimas propuestas

```python
class StateProjector(Protocol):
    def project(self, session_id: UUID, revision: int) -> ObservedState: ...

class ActionGenerator(Protocol):
    def eligible(self, problem: PlanningProblem, node: SearchNode) -> Iterable[ActionCandidate]: ...

class TransitionModel(Protocol):
    def successors(self, node: SearchNode, action: ActionCandidate) -> Iterable[Transition]: ...

class SearchStrategy(Protocol):
    def solve(self, problem: PlanningProblem, budget: SearchBudget) -> SearchResult: ...

class PlanVerifier(Protocol):
    def validate(self, candidate: PlanCandidate, context: ValidationContext) -> ValidationResult: ...
```

Es pseudocódigo de diseño. `ActionCandidate` incluye capacidad, argumentos, guardas y resultados pendientes. `SearchNode` combina estado, tareas pendientes, coste acumulado, profundidad y restricciones de trayectoria. `Transition` conserva el tipo de resultado y el origen de cada efecto. `SearchResult` incluye candidatos, condiciones no resueltas, estado de terminación, estrategia, presupuesto consumido y explicación. La interfaz del verificador será un adaptador del existente, no una implementación paralela.

## 10. Política escalonada de deliberación

La búsqueda combinatoria se utiliza como recurso cuando las reglas, los procedimientos conocidos y las experiencias no resuelven adecuadamente un problema. El motor deberá seleccionar la estrategia menos costosa que pueda satisfacer los requisitos del objetivo. No se debe escalar solo porque se solicita una respuesta más extensa en lenguaje natural.

| Nivel | Estrategia | Condición de entrada | Condición de salida |
|---|---|---|---|
| L0 | Caché exacta de decisión | Contexto equivalente, permisos, release y políticas compatibles | Candidato revalidado contra estado actual |
| L1 | Reglas directas | Una acción concluyente o bloqueo inequívoco | Próxima acción, observación requerida o razón de bloqueo |
| L2 | Instanciación de `MTH` | Existe método aplicable y adecuado al objetivo | Plan verificado o necesidad de adaptación |
| L3 | CBR | Hay casos compatibles y suficiente evidencia | Plan adaptado y verificado; si no, solo priorización |
| L4 | Descomposición jerárquica + dependencias inversas | Objetivo composable a partir de subobjetivos y métodos | Red de tareas refinada y plan candidato |
| L5 | Búsqueda heurística acotada | Persisten alternativas no resueltas o no existe método adecuado | Plan nominal, parcial o contingente; presupuesto explícito |
| L6 | Síntesis declarativa externa SAT/SMT/APE | Problema de composición que no resuelve el motor interno | Candidatos importados y revalidados |
| L7 | Búsqueda probabilística/experimentación intensiva | Modo de investigación autorizado, modelos evaluados y presupuesto dedicado | Protocolo experimental, evidencia y alternativas |

Los niveles no representan jerarquía de autoridad científica. Las restricciones obligatorias se aplican en todos. Un resultado recuperado de caché no tiene menos obligaciones de verificación que uno sintetizado; una búsqueda intensiva tampoco puede convertir `unknown` en autorización. El CBR puede actuar además como heurística transversal en L4–L5.

### 10.1. Ciclo de una deliberación

```mermaid
flowchart TD
    A[Agente: intención y contexto] --> B[Resolver GOL y requisitos]
    B --> C[Proyectar estado observado]
    C --> D{Meta ya satisfecha con evidencia?}
    D -->|Sí| Z[Resultado e informe]
    D -->|No| E[Compilar restricciones y capacidades relevantes]
    E --> F[Caché, reglas, métodos, casos]
    F --> G{Candidato adecuado?}
    G -->|No| H[HTN, búsqueda inversa y búsqueda heurística]
    G -->|Sí| I[Verificación independiente]
    H --> I
    I --> J{Próxima acción permitida?}
    J -->|No, falta dato| K[Observación permitida o user gate]
    J -->|No, imposible o límite| Y[Bloqueo / resultado parcial explicado]
    J -->|Sí| L[Agente invoca MCP local]
    K --> L
    L --> M[Registrar resultado observado]
    M --> N[Evaluar aceptación y discrepancias]
    N --> C
```

La acción siguiente se verifica sobre la revisión actual del estado. Tras cualquier operación que cambie hechos relevantes, el motor proyecta de nuevo el estado, comprueba el sufijo del plan y replanifica si es necesario. El agente no debe sustituir la lógica por una descripción libre del resultado.

## 11. Algoritmos de planificación y exploración

### 11.1. Búsqueda inversa por dependencias

Prioridad P0. Se construye un índice invertido `variable_or_artifact → producer_CAPs / MTHs` a partir de efectos, salidas y métodos publicados. Partiendo de los requisitos de `GOL` se identifican las capacidades que pueden producir cada resultado y se expanden sus precondiciones hasta encontrar hechos disponibles o necesidades de observación. En cada nivel se aplican disponibilidad, licencias, compatibilidad de formatos, restricciones de objetivo y límites de profundidad.

Una implementación inicial puede emplear un grafo de dependencias y alcanzar un punto fijo sobre un conjunto finito de capacidades. No debe confundir este análisis de relevancia con una prueba de alcanzabilidad: las dependencias positivas por sí solas no representan exclusiones, invalidaciones ni combinaciones de guardas. El candidato resultante siempre se contrasta mediante búsqueda hacia delante y el verificador.

Ejemplo: si la meta exige un perfil DCP con validación independiente, el índice identifica productores de perfil, validación, modelo ajustado y dataset; la ausencia de dataset independiente puede producir una puerta de usuario antes de explorar familias de ajuste. Deben mantenerse los productores de observaciones que permiten resolver condiciones desconocidas, incluso si no generan directamente el artefacto final.

### 11.2. Planificación jerárquica HTN

Prioridad P0. Las tareas abstractas se refinan mediante `MTH` aplicables o subobjetivos. Cada refinamiento reemplaza una tarea por una red de subtareas y relaciones de orden; las tareas primitivas se instancian como `CAP`. En el MVP se propone una implementación acotada de descomposición recursiva y alternativas ordenadas, no un motor HTN general con todas las variantes temporales y de concurrencia.

Proceso de refinamiento:

1. Seleccionar una tarea pendiente cuyos precedentes estén satisfechos.
2. Si es abstracta, recuperar métodos compatibles y enlazar entradas, salidas y parámetros. Si una guarda es desconocida, generar una observación o marcar una condición pendiente.
3. Si es primitiva, verificar contrato y admisibilidad. Simular efectos nominales si se conocen; registrar observaciones requeridas.
4. Continuar hasta satisfacer las tareas estructurales o agotar el presupuesto. En caso de fallo, probar otra descomposición dentro del límite.
5. Materializar el plan en el esquema de ejecución vigente, conservando el árbol de refinamiento y las versiones de cada método.

El motor utilizará los métodos conocidos como conocimiento de control y no estará obligado a descartarlos para explorar. La síntesis se concentra en los subproblemas no resueltos, reduciendo el factor de ramificación.

### 11.3. Generación de estados hacia delante

Prioridad P0. Una vez delimitado el subproblema, se generan acciones aplicables y estados sucesores utilizando el simulador de efectos.

```python
# Pseudocódigo; sin I/O ni llamada al LLM.
def expand(node, problem, budget):
    for action in generate_relevant_actions(node, problem):
        budget.checkpoint()
        verdict = check_applicability(action, node.state, problem)
        if verdict.is_error:
            record_rejection(action, "contract_error")
            continue
        if verdict.is_blocked:
            record_rejection(action, verdict.reason)
            continue
        if verdict.requires_observation:
            emit_observation_requirement(action, verdict.missing_facts)
            continue
        for outcome in nominal_or_declared_outcomes(action, node):
            successor = apply_effects_and_invalidation(node, action, outcome)
            if violates_invariant(successor, problem):
                record_rejection(action, "invariant_violation")
                continue
            yield successor
```

El código no fuerza que todas las reglas de conformidad final se satisfagan en cada estado intermedio: muchas se evalúan después de una medición y deben permanecer pendientes. Las invariantes y precondiciones obligatorias de ejecución sí se aplican en el momento correspondiente. Una acción futura condicionada puede aparecer en un plan, pero no se presenta como autorizada ahora.

### 11.4. Greedy Best-First Search

Prioridad P0/P1. Se define una heurística `h(s)` que estima distancia a la meta, número de requisitos pendientes, coste de observaciones y tareas restantes. La cola de prioridad expande primero los nodos con menor valor heurístico. Se propone una implementación con `heapq`, ordenación estable y límite de frontera. Los costes acumulados y el riesgo pueden introducirse mediante desempates o una política explícita.

La búsqueda voraz no garantiza optimalidad ni completitud cuando existen límites. Debe reportar estrategia, estados expandidos, estados podados y razón de terminación.

### 11.5. Beam Search

Prioridad P1. En cada nivel de profundidad se generan sucesores y se conservan los `k` mejores según un ranking estable. Es la estrategia principal propuesta para explorar variantes metodológicas online cuando el espacio ya está filtrado por HTN y dependencias.

Para un factor medio de ramificación acotado `b`, anchura `k` y profundidad `d`, se evaluarán aproximadamente `O(d k b)` sucesores en un recorrido por capas idealizado. El coste real incluye la evaluación de reglas, estados, deduplicación, ordenación y reconstrucción del plan. La memoria de la frontera depende de cómo se materialicen los candidatos; almacenar todos los padres, logs o sucesores puede exceder ampliamente `O(k)`.

```python
def beam_search(problem, budget):
    frontier = [initial_node(problem)]
    best_partial = frontier[0]
    visited = DominanceTable()
    for depth in range(budget.max_depth + 1):
        budget.checkpoint()
        candidates = BoundedCandidatePool(budget.beam_width)
        for node in stable_order(frontier):
            budget.checkpoint()
            if goal_structurally_reachable(node, problem):
                yield_candidate_for_independent_validation(node)
                if stopping_policy_met(node, problem):
                    return result_from(node)
            if depth == budget.max_depth:
                continue
            budget.count_expansion()
            for nxt in expand(node, problem, budget):
                budget.count_generated()
                if visited.dominated(nxt):
                    continue
                if candidates.offer(nxt, score(nxt, problem)):
                    update_best_partial(nxt)
        if not candidates:
            break
        frontier = candidates.stable_values()
        visited.record_retained(frontier)
    return partial_or_exhausted_result(best_partial, budget)
```

Este pseudocódigo expresa el comportamiento, no una API final. La tabla de dominancia debe tratar correctamente nodos retenidos, descartados o reabiertos. Un nodo descartado por el ancho del haz no puede marcarse como completamente explorado; evitar que la caché elimine una nueva trayectoria válida por haber descartado previamente otra. Se recomienda conservar diversidad por familia de métodos cuando múltiples variantes casi idénticas ocupen toda la frontera. El ancho se podrá adaptar a complejidad y presupuesto, nunca de forma opaca.

### 11.6. A* y búsqueda de coste óptimo

Prioridad P2. A* ordena los nodos por `f(n) = g(n) + h(n)`, donde `g` es coste acumulado y `h` una estimación del coste restante. Puede ser útil en problemas discretos de coste escalar y transiciones suficientemente conocidas. Solo se declara optimalidad si se satisfacen las condiciones del algoritmo, incluida una heurística admisible, manejo correcto de reaperturas, costes apropiados y ausencia de truncamiento que invalide la prueba. No se debe afirmar que una puntuación empírica de calidad es una heurística admisible.

Su implementación se condiciona a que el benchmark demuestre una ventaja frente a HTN + Beam Search. La frontera de A* puede consumir memoria excesiva y no resuelve directamente la optimización multiobjetivo o la incertidumbre de resultados científicos.

### 11.7. Planificación contingente y grafos AND/OR

Prioridad P1/P2. Una acción puede conducir a varios resultados observables. Una elección de método es un nodo OR; un plan que debe cubrir todas las salidas relevantes de una observación contiene una obligación AND sobre las ramas. Un ejemplo es la evaluación de uniformidad: resultado aceptable, resultado que exige compensación y medición inconclusa.

En P0 basta planificación nominal con puntos de observación, recuperación conocida y replanificación online. En P1 pueden generarse ramas explícitas para resultados finitos de alto valor. En P2 se evalúa si compensa un solucionador AND/OR o de planificación no determinista más general. No se requieren distribuciones de probabilidad para planificar condicionalmente.

### 11.8. Síntesis mediante SAT/SMT y APE

Prioridad P2. APE permite explorar composiciones de herramientas anotadas semánticamente mediante restricciones sobre entradas, salidas y relaciones entre operaciones [B5–B6]. En Metron actuaría como backend externo para generar workflows candidatos; los contratos `CAP`, tipos de artefactos, metas `GOL` y restricciones científicas se proyectarían a un dominio finito.

Trabajo necesario:

- Diseñar una taxonomía de tipos de datos y operaciones derivada de K1, con transformaciones explícitas y compatibilidad semántica, sin duplicar la ontología.
- Compilar herramientas anotadas, objetivos de entrada/salida y restricciones de orden/exclusión al formato requerido por el backend.
- Definir límites de longitud, número de soluciones, tiempo y memoria.
- Convertir las soluciones a planes Metron con referencias de versiones, bindings y reglas; validar cada candidato con el núcleo existente.
- Identificar las reglas que no son representables (cuatro valores, métricas pendientes, invalidaciones, licencias, restricciones dependientes de artefactos), conservarlas como obligaciones externas y no confundir la satisfacibilidad del problema proyectado con la validez integral.

Z3 o un backend SAT/SMT podrían aportar verificación de consistencia, selección discreta de parámetros o síntesis limitada por horizonte. Si una restricción no se traduce fielmente, se bloquea la afirmación de equivalencia; un resultado `unsat` del modelo aproximado no prueba imposibilidad en el dominio real. Unified Planning [B8] es una alternativa de interoperabilidad Python para problemas clásicos, numéricos o jerárquicos compatibles con los motores seleccionados.

### 11.9. Monte Carlo Tree Search (MCTS)

Prioridad P3. MCTS combina selección, expansión, simulación y retropropagación. La formulación UCT para acciones de un nodo combina utilidad media y exploración:

$$UCT_i = \bar Q_i + c\sqrt{\frac{\ln N}{n_i}}.$$

Es apropiado estudiar este enfoque cuando existe un simulador barato de resultados o un modelo empírico con incertidumbre calibrada. No debe ejecutar centenares de procesamientos de imagen desde el servidor para simular una trayectoria ni asignar recompensas basadas en resultados inventados. Las operaciones de alto coste podrían ejecutarse experimentalmente en local con presupuesto independiente, y los datos observados alimentar modelos offline.

Antes de implementar MCTS se deberá demostrar que existe un problema secuencial para el cual: (a) HTN + búsqueda heurística + CBR no bastan, (b) hay suficientes datos y un modelo de transición utilizable, (c) los resultados del modelo están calibrados sobre datos independientes, y (d) el beneficio supera el coste de exploración. Reinforcement Learning, bandits contextuales y políticas aprendidas pertenecen también a la fase de investigación; no son requisitos del motor inicial.

### 11.10. Poda, deduplicación y terminación

Se distinguen podas seguras bajo el modelo (violación de invariantes, incompatibilidad demostrada, ciclo redundante con coste no inferior) de descartes heurísticos (baja prioridad, ancho de haz, presupuesto). Los descartes heurísticos no justifican imposibilidad. El registro de decisión conserva esta distinción, la regla o política responsable, el número de alternativas y una muestra acotada de explicaciones.

El motor debe identificar acciones sin progreso, repetir una acción solo cuando cambie el contexto o exista una política de reintento válida, mantener límites de intervención de usuario y evitar estados terminales que aparenten completar el objetivo con información simulada.

## 12. Evaluación de estados y selección multiobjetivo

### 12.1. Restricciones frente a preferencias

| Dimensión | Tipo | Ejemplos |
|---|---|---|
| Autorización, seguridad, compatibilidad | Restricción dura | Licencia, versión CAP, permisos, integridad de artefactos |
| Requisitos científicos obligatorios | Restricción dura en el momento aplicable | Referencia válida, límites físicos, evidencia de aceptación |
| Calidad | Preferencia o requisito explícito de GOL | ΔE00 validación, SNR, MTF, error residual |
| Coste | Preferencia con presupuesto duro | CPU, RAM, duración, llamadas, intervención humana |
| Robustez | Preferencia | Estabilidad numérica, sensibilidad, generalización |
| Incertidumbre | Preferencia o necesidad de observar | Cobertura de casos, intervalos, metadatos ausentes |

La evaluación devuelve primero admisibilidad y obligaciones pendientes, después una puntuación de prioridad. Ninguna mejora de utilidad permite compensar una restricción dura incumplida. Las restricciones de conformidad final se evalúan en sus checkpoints; si son desconocidas, se puede planificar cómo obtener evidencia, pero no declarar `PASS`.

### 12.2. Políticas de utilidad versionadas

Una política puede definir un vector de pérdidas normalizadas `J = (error, coste, complejidad, incertidumbre, riesgo)`. Para un objetivo específico se adopta una de estas opciones: orden lexicográfico, suma ponderada con normalizaciones justificadas o conservación de la frontera de Pareto. Se recomienda una política lexicográfica simple para P0 y Pareto para P1, con separación entre calidad observada y estimada.

$$J_w = \sum_{i=1}^{m} w_i\,\ell_i(s,a),\qquad w_i\ge0,$$

con pérdidas de dirección consistente y normalización explícita. Los pesos, escala y fuente de cada componente forman parte de una política versionada. Una métrica ausente no se imputa como favorable. Una estimación incorpora su tipo, intervalo o rango y modelo de origen; si no hay estimador fiable, se prioriza obtener la observación o se mantiene la dimensión no evaluable. Las políticas no deben convertir preferencias de usuario en requisitos normativos.

En la calibración, comparar modelos mediante el mismo dataset y protocolo de evaluación; no minimizar exclusivamente el error de ajuste. La frontera de Pareto puede preservar modelos con compromisos distintos entre precisión, coste y complejidad. No deben combinarse resultados de protocolos de validación diferentes como si fueran intercambiables.

### 12.3. Heurísticas iniciales sin modelo predictivo

- Número de requisitos de meta no satisfechos y coste aproximado de sus productores.
- Número de tareas jerárquicas pendientes y observaciones necesarias.
- Coste acumulado estimado, penalización por invalidación de trabajo válido y repetición.
- Evidencia disponible y similitud contextual de experiencias compatibles.
- Preferencia por acciones reversibles y de bajo coste que produzcan información relevante.

Estas heurísticas permiten empezar a planificar sin datos suficientes para predecir valores de ΔE00 o ruido. Son estrategias de ranking, no medidas de distancia científica universal.

## 13. Diagnóstico activo y valor de la información

D1 §6.4 define `DIA` con síntomas, causas, comprobaciones discriminantes y remedios; D1 §8.4 establece activación por predicados. El motor amplía este mecanismo pasando de enumerar diagnósticos a seleccionar qué comprobación ejecutar a continuación.

### 13.1. Algoritmo inicial

1. Activar hipótesis cuyos síntomas sean compatibles con las observaciones válidas; conservar hipótesis pendientes si faltan datos.
2. Extraer de cada `DIA` las comprobaciones discriminantes y sus CAP.
3. Filtrar por precondiciones, coste, disponibilidad y capacidad real de aportar información nueva.
4. Priorizar pruebas que discriminen varias hipótesis y eviten trabajo irreversible o costoso; no repetir una medición vigente salvo motivo justificado.
5. Ejecutar mediante MCP, registrar resultado y reevaluar hipótesis. Distinguir causa confirmada, compatible, descartada e inconclusa.
6. Aplicar remedio permitido o replanificar; si no hay prueba concluyente, emitir limitaciones.

La ganancia de información esperada puede incorporarse posteriormente cuando existan probabilidades y modelos de observación suficientemente validados:

$$EIG(a)=H(Hyp\mid s)-\mathbb{E}_{o\mid s,a}[H(Hyp\mid s,a,o)].$$

Se podría optimizar `EIG(a)/cost(a)` para costes positivos comparables. No debe asignarse probabilidad numérica a partir de una etiqueta cualitativa de `DIA` sin calibración. En P0, un ranking determinista por poder discriminante declarado, severidad y coste es suficiente.

### 13.2. Ejemplo: error elevado tras ajuste de cámara

| Hipótesis | Prueba discriminante | Acción condicionada al resultado |
|---|---|---|
| Referencia incorrecta | Verificación de carta, referencia y correspondencia | Sustituir referencia o detener si no puede verificarse |
| Saturación RAW | Inspección de canales y parches | Excluir o solicitar nueva captura según reglas |
| Uniformidad deficiente | Medición espacial conforme al protocolo | Compensar si es aplicable y validar; si no, nueva captura |
| Sobreajuste | Contrastar error de ajuste y validación comparable | Probar modelo de menor complejidad |
| Reflexión especular | Comparar capturas si existen y son compatibles | Explorar método de fusión o cambiar adquisición |

El resultado no tiene por qué ser una única causa. Puede haber varias causas coexistentes, ninguna confirmada o evidencia insuficiente. No se publica un diagnóstico causal a partir de una correlación sin las comprobaciones pertinentes.

## 14. Memoria episódica y razonamiento basado en casos (CBR)

### 14.1. Representación de una experiencia

Se aprovechan los eventos y episodios de D1 §10. En vez de registrar solo la acción ejecutada y su resultado, una experiencia debe conservar el contexto en el momento de decidir, las opciones disponibles y qué se observó después.

$$e_i=(s_t,a_t,s_{t+1},g,p,q,c,v)$$

con objetivo `g`, protocolo de evaluación `p`, métricas de calidad `q`, coste `c` y versiones/procedencia `v`.

| Campo | Finalidad |
|---|---|
| `case_id`, `episode_id`, `source_run_id` | Trazabilidad hasta ejecución real |
| `initial_state_projection`, `context_features` | Recuperar situaciones comparables |
| `goal_ref`, `method_ref`, `action_ref`, `arguments` | Qué se pretendía y qué se ejecutó |
| `available_alternatives` | Qué alternativas se conocían en el momento de decidir |
| `selection_reason`, `decision_id` | Reconstruir la decisión |
| `outcome`, `quality`, `evaluation_protocol` | Resultado, métricas y forma de validación |
| `cost`, `failure_code`, `human_intervention` | Eficiencia y problemas |
| `release_id`, `capability_digest`, `app_version`, `policy_version` | Comparabilidad y reproducción |
| `evidence_ref`, `consent_scope`, `quality_status` | Evidencia y autorización de reutilización |

En el MVP, los casos se derivan de `step_runs`, `facts`, `plans`, `outcomes` y trazas existentes; evitar almacenar dos veces todos los eventos. Las proyecciones sirven como índices reproducibles. Conservar ejecuciones fallidas, incompletas y abandonadas, distinguiendo cada tipo de resultado. Las alternativas no ejecutadas no reciben métricas observadas.

### 14.2. Recuperación híbrida de casos

Primero filtrar por compatibilidad obligatoria: objetivo, tipo de datos, protocolo de evaluación, versiones compatibles, reglas aplicables, permisos y contexto físico relevante. Después calcular distancia estructurada:

$$d(s_i,s_j)=\frac{\sum_{k\in K_{ij}}w_k\,d_k(x_{ik},x_{jk})}{\sum_{k\in K_{ij}}w_k}.$$

`K_ij` contiene características comparables; se exige cobertura mínima de características y se penaliza o rechaza ausencia de campos críticos. La política de similitud define normalizaciones, pesos, tratamiento de incertidumbre y valores ausentes. Para datos categóricos se utiliza coincidencia o jerarquía controlada; para numéricos, distancia normalizada por escala relevante; para espectros, una métrica científicamente adecuada si los datos y condiciones son comparables. pgvector puede recuperar candidatos de contexto textual o vectores de características definidos, pero el ranking final se apoya en campos tipados y no exclusivamente en embeddings de prosa.

### 14.3. Ciclo CBR

| Etapa | Implementación propuesta |
|---|---|
| Retrieve | Recuperar casos compatibles; devolver distancias, cobertura y evidencia |
| Reuse | Adaptar argumentos y tareas al estado actual, sin copiar rutas o identificadores de otro usuario |
| Revise | Validar contra contratos y reglas vigentes; contrastar resultado real |
| Retain | Registrar nueva experiencia y generar proyección aprobada para reutilización |

La frecuencia de uso de un algoritmo por operadores no demuestra que sea óptimo. Registrar sesgos de selección, ausencia de contrafactuales, tamaños de muestra y dependencia entre casos del mismo dataset. Para aprender comparaciones, favorecer experimentos controlados con alternativas ejecutadas sobre las mismas condiciones.

### 14.4. Estadísticas y predictores ligeros

P1: contadores de éxito, fallos, duración y distribución de calidad por contexto y método. P2: modelos simples (regresión regularizada, árboles, gradient boosting) sobre características del estado y acción. Los predictores se entrenan offline, se versionan y evalúan por grupos independientes de captura/dataset/cámara cuando corresponda. Registrar error, calibración e intervalos, dominio de aplicabilidad, tamaño de muestra y cambios de distribución. Debe existir fallback a heurística sin predictor cuando el contexto está fuera de distribución o hay poca evidencia. Nunca se utilizan para emitir conformidad normativa sin observaciones.

## 15. Planificación dinámica, ejecución y replanificación

### 15.1. Ciclo de control online

La ejecución se organiza como un proceso de horizonte limitado: planificar hasta una meta o checkpoint informativo, ejecutar la próxima acción, observar, evaluar y reparar. El plan puede contener pasos futuros condicionados, pero el agente solo debe recibir autorización operativa para acciones cuyas condiciones actuales estén verificadas. Este enfoque se apoya en la distinción entre planificación y actuación desarrollada en [B1, B3].

| Evento | Comportamiento |
|---|---|
| Resultado nominal | Actualizar hechos, comprobar el siguiente paso y mantener el plan si sigue siendo adecuado |
| Métrica fuera del criterio | Activar `DIA`, considerar alternativas y replanificar |
| Resultado parcial o error MCP | Registrar código, observar cambios efectivos, elegir remedio permitido |
| Nueva entrada del usuario | Actualizar contexto; revisar metas, preferencias y restricciones si corresponde |
| Estado modificado en GUI u otro agente | Invalidar autorizaciones dependientes de la revisión anterior y replanificar |
| Cambio de manifiesto o versión de aplicación | Detener ejecución afectada; verificar compatibilidad y abrir contexto nuevo si procede |
| Presupuesto agotado | Devolver plan parcial, limitación y acciones permitidas, sin inventar resultados |
| Meta observada y verificada | Cerrar plan, generar informe y registrar evidencia |

Se propone reparar primero el sufijo del plan si es posible, preservando los artefactos válidos y el trabajo realizado. Solo se vuelve al estado inicial cuando resulte necesario. El nuevo plan referencia el plan padre, el motivo de replanificación, la revisión de estado y los pasos reutilizados. La traza anterior no se sobreescribe.

### 15.2. Protocolo de consistencia entre servidor y aplicación

1. La aplicación expone `state_revision` y, cuando corresponda, huellas de artefactos o configuraciones relevantes.
2. Metron planifica a partir de una revisión observada y un manifiesto compatible.
3. Antes de ejecutar, el SDK verifica que la revisión de estado y los argumentos siguen siendo válidos. Para acciones con efectos, la comprobación y el inicio de la operación deben coordinarse localmente, evitando carreras entre comprobación y uso (TOCTOU).
4. Cada ejecución usa un `operation_id` estable, ligado a `session_id`, `plan_id` y paso. Repetir una llamada por pérdida de red no debe duplicar efectos; la app devolverá el resultado anterior o exigirá reconciliación según su contrato de idempotencia.
5. El resultado se incorpora mediante `csk_check_step`/`csk_observe`, con revisión anterior y posterior, hechos efectivamente observados, métricas y evidencia. Si no se sabe si una acción llegó a ejecutarse, se inspecciona el estado antes de reintentar.
6. Metron comprueba la respuesta contra el esquema CAP, las dependencias y reglas. Las diferencias entre efectos nominales y observados quedan registradas y pueden obligar a replanificar.

P0: un agente y una aplicación por sesión de laboratorio, ejecución secuencial. P1/P2: sesión multiaplicación con revisiones independientes, inventario de capacidades conectadas y coordinación de artefactos. No se debe resolver la coherencia distribuida suponiendo que el servidor conoce el sistema de archivos local.

## 16. Integración con API REST, MCP y SDK

### 16.1. Evolución de herramientas existentes

El diseño D1 §9 ya proporciona la interfaz principal. Se propone preservar nombres y semánticas existentes y añadir campos compatibles o una versión explícita del contrato. No se crearán herramientas duplicadas para cada algoritmo de búsqueda.

| Herramienta documentada | Evolución propuesta | Prioridad |
|---|---|---|
| `csk_open_session` | Fijar release, versión de motor/política, autonomía, manifiesto y capacidades disponibles | P0 |
| `csk_observe` | Hechos por ámbito, procedencia, revisión y dependencias; detectar conflictos | P0 |
| `csk_find_procedure` | Separar método conocido, adaptación posible y ausencia de cobertura | P0 |
| `csk_plan` | Modo `known_method`, `compose`, `explore` o `auto`; objetivo formal y presupuesto | P0 |
| `csk_next_actions` | Acciones admisibles ahora, alternativas, ranking, observaciones pendientes | P0 |
| `csk_validate_plan` | Validar candidatos generados con el mismo verificador existente, incluidas guardas futuras | P0 |
| `csk_check_step` | Aceptación observada, divergencia, invalidación y necesidad de replanificar | P0 |
| `csk_evaluate`, `csk_interpret` | Mantener lógica existente; indicar tipo de evidencia y ámbito | P0 |
| `csk_diagnose` | Priorizar comprobaciones discriminantes según coste y contexto | P1 |
| `csk_explain` | Añadir explicación de decisiones, refinamientos, alternativas y podas | P0 |
| `csk_report`, `csk_close_session` | Informe, limitaciones, resultado y evidencia para minería | P0 |
| `csk_lookup`, `csk_get`, `csk_describe_vocabulary` | Mantener descubrimiento y contratos; exponer extensiones autorizadas | P0 |

### 16.2. Herramientas adicionales, solo si justificadas

| Herramienta candidata | Contrato conceptual |
|---|---|
| `csk_simulate` | Simular efectos de una acción o secuencia; no ejecutar ni registrar observaciones reales |
| `csk_replan` | Solicitar reparación desde revisión actual; enlazar plan padre |
| `csk_compare_methods` | Comparación de métodos/candidatos con métricas y contexto explícitos |
| `csk_find_similar_cases` | Recuperar casos o resúmenes autorizados con distancia y limitaciones |
| `csk_get_planning_job` / `csk_cancel_planning_job` | Consultar/cancelar trabajos intensivos si se habilitan colas |

La decisión de exponer estas funciones como nuevas herramientas o integrarlas en las existentes se tomará tras estudiar el código y los agentes consumidores. El API y MCP deben compartir tipos de entrada/salida y servicio de dominio; el transporte no debe implementar lógica de decisión propia.

### 16.3. Ejemplo de petición y respuesta

Ejemplo propuesto para un contrato v2 de `csk_plan`, con IDs ilustrativos:

```json
{
  "session_id": "<uuid>",
  "goal_id": "<GOL-id>",
  "expected_state_revision": 12,
  "mode": "auto",
  "utility_policy_ref": "<policy-ref>",
  "budget": {
    "max_depth": 8,
    "beam_width": 5,
    "max_expanded_states": 500,
    "max_generated_states": 2500,
    "max_wall_time_ms": 1000
  },
  "allow_experimental_methods": false,
  "detail_level": "standard"
}
```

```json
{
  "decision_id": "<uuid>",
  "plan_id": "<uuid>",
  "release_id": "<release>",
  "capability_digest": "<digest>",
  "engine_version": "<version>",
  "policy_version": "<version>",
  "based_on_state_revision": 12,
  "strategy": "htn_beam",
  "plan_status": "nominal_candidate",
  "validation_verdict": "inconclusive",
  "goal_status": "pending_observation",
  "next_action": {
    "capability_id": "<CAP-id>",
    "capability_version": "<version>",
    "tool_name": "<tool-from-manifest>",
    "arguments": {},
    "admissibility": "allowed_now",
    "required_observations": ["<declared-variable>"],
    "reason_code": "missing_discriminating_evidence"
  },
  "alternatives": [],
  "blocked_actions": [],
  "search": {
    "expanded_states": 37,
    "generated_states": 121,
    "termination_reason": "satisfactory_nominal_candidate",
    "optimality": "not_guaranteed"
  },
  "explanation_ref": "<decision-explanation-id>"
}
```

Aquí un plan completo puede tener veredicto `inconclusive` por resultados futuros aún desconocidos y, no obstante, contener una observación inicial permitida. `validation_verdict` conserva el significado del verificador vigente; `admissibility` es una evaluación independiente de la acción siguiente. Una aplicación no debe interpretar el resultado global como autorización general.

### 16.4. Estados de terminación y errores

Propuesta de enumeraciones para la deliberación, separadas de `PASS/FAIL/INCONCLUSIVE` y de los cuatro valores de la lógica:

| Código | Significado |
|---|---|
| `goal_satisfied` | Meta y evidencias requeridas satisfechas mediante observaciones |
| `nominal_candidate` | Plan estructuralmente prometedor, sujeto a resultados y guardas |
| `contingent_candidate` | Plan con ramas condicionadas explícitas |
| `needs_observation` | No puede decidir sin nuevas observaciones |
| `needs_user_input` | Se requiere intervención del operador |
| `partial_plan` | Se conocen pasos útiles, pero no una trayectoria completa |
| `budget_exhausted` | Búsqueda limitada por recursos; no demuestra inexistencia de plan |
| `no_plan_in_model` | No hay plan bajo el modelo y horizonte exhaustivamente resueltos; informar alcance de la prueba |
| `blocked_by_constraint` | Restricción conocida impide la acción o meta en el contexto |
| `stale_state` | Revisión de estado obsoleta; obtener nueva observación |
| `incompatible_manifest` | Contratos no compatibles |
| `contract_error` / `cancelled` | Error de modelo/contrato o cancelación |

No se deben confundir los códigos de búsqueda con los veredictos de cumplimiento. Las respuestas mantienen `detail_level`, `text`, `user_text`, referencias de release y política de exposición de D1 §§9 y 17.

### 16.5. SDK local y experimentación

```text
metron_client/                  # biblioteca compartida, propuesta
  auth.py
  api_client.py
  manifest.py
  state_provider.py
  artifact_registry.py
  execution_guard.py
  observation.py
  experiment_runner.py
  trace_bridge.py
  session.py
```

La incorporación a cada aplicación exige un proveedor de estado, registro de artefactos, exportador de manifiesto, adaptador de resultados y control de efectos. Cuando la API devuelva una tarea de experimentación por lotes, la aplicación selecciona variantes únicamente dentro del espacio autorizado, respeta límites de CPU/GPU/memoria local y registra cada ensayo, incluidos los fallos.

Contrato conceptual de una capacidad por lotes:

```yaml
experiment_request:
  algorithm_ref: "<ALG-id-and-version>"
  input_artifact_refs: ["<local-opaque-id>"]
  parameter_space_ref: "<reviewed-domain>"
  evaluation_protocol_ref: "<protocol-ref>"
  metrics: ["<MET-id>"]
  max_trials: 20
  local_budget:
    max_wall_time_s: 120
    max_parallel_trials: 1
  preserve_originals: true
  deterministic_seed: 42
```

Los números son ilustrativos. Se reportan resultados por ensayo o un resumen paginado con referencia a evidencia local, protocolo de evaluación, configuración, valores medidos, excepciones y coste. No se transmite por defecto el contenido de imágenes. El resultado agregado no debe ocultar ensayos fallidos ni excluir alternativas de forma que impida valorar sesgos. La selección final científica sigue pasando por Metron.

## 17. Evolución del modelo PostgreSQL y gobernanza de datos

### 17.1. Principios de integración

Se conserva la arquitectura de D1 §6: `csk_core`, `csk_logic`, `csk_runtime`, `csk_gov`. Para el MVP se propone alojar K5 en proyecciones de los esquemas existentes; no es necesario crear `csk_experience` como quinto esquema de inmediato. Las tablas siguientes son un diseño lógico y sus nombres deberán contrastarse con las migraciones efectivas. Evitar duplicar entidades de `csk_core` en nuevas tablas de dominio sin claves foráneas.

| Cambio propuesto | Esquema | Contenido / claves |
|---|---|---|
| Extender `goals` | `csk_logic` | Meta AST, evidencia requerida, política y artefactos; clave `(entity_id, version)` |
| `capability_planning_contracts` | `csk_logic` | Proyección de CAP por versión, transición, efectos, invalidación, dominios y costes |
| `utility_policies` | `csk_logic` | Identidad/versionado, dirección, escala, preferencias y evidencia; membresía en release |
| Ampliar `method_steps`/`method_edges` | `csk_logic` | Binding de subtareas y límites explícitos; solo si el modelo actual no basta |
| `state_snapshots` | `csk_runtime` | `(session_id, state_revision)`, punto de corte, hash, proyección y procedencia |
| `artifact_events` / dependencias | `csk_runtime` | Identidad, creación, invalidación y linaje; derivable de trazas cuando sea suficiente |
| `decision_runs` | `csk_runtime` | Objetivo, estado base, versiones, estrategia, presupuesto y terminación |
| `decision_candidates` | `csk_runtime` | Alternativas seleccionadas/descartadas, ranking, motivo y referencias a reglas |
| `search_run_events` | `csk_runtime` | Métricas, cancelación, estado y resultado de trabajos; append-only |
| Extender `plans`/`step_runs` | `csk_runtime` | Relación plan padre/hijo, decisión, revisiones y operación idempotente |
| `observed_transitions` | `csk_runtime` | Vista o proyección de paso y estados anterior/posterior |
| `experience_cases` | `csk_runtime` o esquema futuro | Proyección derivada, caso, alcance de reutilización y evidencia |
| Estadísticas/versiones de predictores | `csk_logic` o K5 futuro | Instantáneas empíricas publicadas, fecha de corte y modelo de origen |
| Cuotas y permisos de exploración | `csk_gov` | Autorizaciones y presupuestos efectivos por cliente/módulo |

Las nuevas políticas de utilidad y modelos publicados deben seguir la misma disciplina de versiones inmutables y pertenencia a releases de D5. Si se introduce un nuevo `entity_kind` para ellos, requiere revisar esquemas, ledger de IDs, validador, exposición y publicador; alternativamente pueden ser proyecciones versionadas de entidades existentes. Debe decidirse en un ADR, no incorporarse un segundo sistema de versionado informal.

### 17.2. Persistencia mínima de decisiones

Ejemplo orientativo de migración, deliberadamente incompleto hasta conocer las PK, roles, tipos y restricciones vigentes. No debe ejecutarse directamente en producción.

```sql
CREATE TABLE csk_runtime.decision_runs (
    decision_id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES csk_runtime.sessions(session_id),
    release_id text NOT NULL REFERENCES csk_core.releases(release_id),
    base_state_revision bigint NOT NULL,
    state_hash text NOT NULL,
    goal_id text NOT NULL,
    goal_version text NOT NULL,
    engine_version text NOT NULL,
    policy_version text NOT NULL,
    capability_digest text NOT NULL,
    strategy text NOT NULL,
    budget jsonb NOT NULL,
    consumed jsonb NOT NULL,
    result_summary jsonb NOT NULL,
    termination_reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (goal_id, goal_version)
        REFERENCES csk_core.entity_versions(entity_id, version)
);
CREATE INDEX ON csk_runtime.decision_runs (session_id, created_at);
```

En la migración real faltaría imponer que la versión del objetivo pertenece a la release, la consistencia con sesión y revisión, claves foráneas compuestas y políticas RLS equivalentes a las del runtime. El registro terminal es append-only. Si se necesita conocer el progreso de un trabajo, se agregan eventos de inicio/progreso/fin o una proyección efímera; no se modifican decisiones auditadas. Las reglas de exposición y licencia también se aplican a explicaciones y candidatos, no solo a las entidades originales.

### 17.3. Qué persistir y qué no

Persistir el estado base observado, plan elegido, alternativas relevantes, razones de poda resumidas, parámetros de búsqueda, estadísticas usadas, versiones y eventos de ejecución. No persistir cada nodo simulado como hecho real ni almacenar por defecto árboles completos con miles de estados por sesión. Para auditorías de investigación puede habilitarse una traza ampliada con límites, retención y acceso específico. La reproducción completa exige preservar el problema compilado o sus insumos inmutables, incluida la instantánea estadística K5 y la política de ordenación; registrar solo la release puede no bastar.

### 17.4. Consultas e índices

- Cargar una sola vez por deliberación el subconjunto de capacidades, objetivos, reglas y métodos relevantes de la release; no consultar SQL dentro de cada expansión.
- Índices B-tree sobre release, sesión, objetivo, capacidad y versión; GIN en campos JSONB solo cuando consultas reales lo requieran. pgvector para recuperación de candidatos de experiencia, no como almacenamiento de nodos de búsqueda.
- Proyecciones derivadas de casos y estadísticas con fecha de corte reproducible. Materialización y actualización offline o en tareas separadas.
- Aplicar RLS a todo dato observado, artefactos, explicaciones y caché compartida. Evaluar retención, agregación y saneado de identificadores antes de permitir reutilización entre usuarios.

## 18. Minería de trazas, evidencia y creación de conocimiento

### 18.1. Extensión del pipeline M0–M10 de D1 §10.3

| Etapa existente | Ampliación deliberativa |
|---|---|
| M0 Ingesta | Validar nuevos eventos de decisión, estado y experimentación |
| M1 Normalización | Mapear capacidades, argumentos, efectos y versiones |
| M2 Segmentación | Episodios por objetivo, decisión y plan padre/hijo |
| M3 Inferencia de condiciones | Inferir transiciones candidatas, efectos observados e invalidaciones; distinguir correlación de causalidad |
| M4 Descubrimiento de proceso | Variantes, redes de subtareas y rutas de recuperación |
| M5 Parámetros y decisiones | Distribuciones, opciones disponibles, criterios y árboles de decisión candidatos |
| M6 Resultados y calidad | Métricas comparables, coste, robustez, Pareto, intervalos y resultados fallidos |
| M7 Síntesis | Generar `MethodCandidate`, casos y políticas candidatas, enlazados a evidencia |
| M8 Asistencia lingüística | Descripción en inglés canónico y traducción derivada; sin alterar la lógica |
| M9 Verificación | Simulación, validación de contratos, pruebas positivas/negativas y comparación con baseline |
| M10 Revisión y publicación | Revisión humana y release inmutable |

### 18.2. Nueva información de la traza

Cada punto de decisión deberá registrar objetivo y subobjetivo, estado base, acciones relevantes consideradas, filtros aplicados, método elegido, puntuaciones con origen (observado, estimado, heurístico), presupuesto, resultado y eventual cambio de plan. `trace_bridge` conserva `requested_parameters`, `effective_parameters`, `resolved_defaults`, estados anterior/posterior, resultado estructurado, errores, versiones y referencias al plan. Esta extensión se comparte entre GUI y MCP cuando ambas modalidades generan experiencias comparables.

### 18.3. Ciclo de descubrimiento de procedimientos

```mermaid
flowchart LR
    Plan[Plan candidato sintetizado] --> V[Validación de ejecutabilidad]
    V --> Exp[Experimentos controlados]
    Exp --> E[Evidencia observada]
    E --> Mine[Minería y comparación]
    Mine --> Candidate[Candidato MTH / DIA / RUL / política]
    Candidate --> Review[Revisión científica y técnica]
    Review --> Release[Release publicada]
    Release --> Plan
```

Deben existir tres niveles de uso: plan de una sesión compuesto con operadores publicados; candidato experimental de metodología; método revisado y publicado. El primero puede ser nuevo sin que cada composición requiera una publicación previa, siempre que respete sus reglas, restricciones y política de autonomía. El segundo se limita a staging o modo experimental autorizado. El tercero requiere el proceso de publicación existente. No promover automáticamente una metodología porque una ejecución terminó sin errores; la evidencia debe cubrir el objetivo y el protocolo de evaluación pertinente.

### 18.4. Extensión de la destilación de literatura

D1 §18 ya contempla procedimientos, parámetros, requisitos, resultados, supuestos, límites y afirmaciones. No se propone rehacer la fábrica. Se ampliaría la extracción operativa de K4 en un pase separado sobre registros verificados para identificar: precondiciones físicas y matemáticas, orden necesario de operaciones, incompatibilidades, condiciones de validez, variables a observar, efectos documentados y comparaciones bajo protocolos explícitos.

La extracción científica conserva localizadores y citas. Las propuestas de operadores y restricciones se enlazan a `VAR/MET/ALG/CAP` mediante el vocabulario cerrado y se revisan. Un artículo que describe un método en otro dominio o con otra configuración no autoriza automáticamente su uso en nuestras aplicaciones. Si falta evidencia, se registra la limitación o se propone un experimento, no se completa con conocimiento inventado.

## 19. Rendimiento, presupuesto computacional y despliegue

### 19.1. Principio de eficiencia

El servidor realiza razonamiento sobre estados compactos y conocimiento previamente compilado. Los procesos pesados de píxeles y ajuste de parámetros se ejecutan en el cliente; el entrenamiento, minería, destilación y generación masiva de embeddings se realizan preferentemente offline. No es necesario un modelo LLM por cada expansión del árbol.

Si hay `b` alternativas en cada uno de `d` niveles, la búsqueda exhaustiva puede producir `b^d` trayectorias de longitud `d`. Por ejemplo, con 20 alternativas y 4 decisiones, hay 160 000 trayectorias nominales; con 5 alternativas y 4 decisiones, 625. El filtrado de relevancia, los métodos HTN y la poda por restricciones reducen esta carga antes de activar la búsqueda. La experiencia puede ordenar o limitar heurísticamente las alternativas, pero no convertir alternativas poco frecuentes en ilegales.

### 19.2. Presupuestos independientes

| Presupuesto | Ejemplos iniciales, no medidos |
|---|---|
| Búsqueda online rápida | Profundidad 6–8, beam 3–5, 200–500 expansiones, 1000–2500 sucesores |
| Tiempo online | 0,5–1 s de tiempo de pared para búsqueda rápida, adicional a la carga y persistencia de contexto |
| Memoria | Límite lógico de nodos/frontera y límite del proceso/contenedor medido; 64 MB de datos de búsqueda como hipótesis inicial a contrastar, no de todo el servicio Python |
| Búsqueda de investigación | Trabajo en cola, cuotas y cancelación, límites definidos por configuración |
| Experimentación local | Número de ensayos, memoria, GPU/CPU, tiempo y operaciones irreversibles |

Los límites efectivos son el mínimo entre lo solicitado por el agente, la licencia, el modo de investigación y la política del servidor. Se miden tanto CPU como tiempo de pared, estados generados y expandidos, frontera, volumen de logs y consultas a base de datos. El presupuesto debe comprobarse también dentro de las expansiones y generación de argumentos, no solo al final de cada nivel.

Un resultado limitado por tiempo puede depender de la carga del servidor; reproducibilidad exacta no equivale a repetir una búsqueda con límite de reloj. Para benchmarks reproducibles se utiliza un presupuesto fijo de expansiones, orden estable, configuración e instantáneas de entrada; el límite temporal sigue siendo una protección operativa.

### 19.3. Caché y tablas de transposiciones

La caché de problemas compilados se indexa por release y manifiesto. La caché de decisiones añade estado relevante, meta, política, versión de motor, instantánea de experiencia, contexto de autorización y presupuesto/estrategia cuando afecten a la selección. Los resultados privados no se comparten entre usuarios; la reutilización colectiva se realiza mediante conocimiento autorizado y saneado. Cualquier decisión recuperada debe revalidarse contra la revisión vigente y los permisos.

La tabla de transposiciones por búsqueda evita volver a expandir estados equivalentes dominados, conforme a §6.4 y §11.10. Para estados con varios objetivos se aplica dominancia solo si conservan igual contexto y posibilidades futuras. No usar una caché global de valores de evaluación sin versionado de la política.

### 19.4. Despliegue inicial

```text
Coolify / Docker
  metron-service (FastAPI + MCP + engine)
  PostgreSQL 17 + pgvector
  redis / planning-worker           # opcional a partir de P1

Estación de desarrollo (offline)
  distillation / embeddings / mining / benchmarks / training

Aplicaciones locales
  MCP + metron-client + image-processing / experiment runners
```

Un proceso CPU-bound de búsqueda intensiva no debe bloquear el event loop de FastAPI. P0: búsquedas rápidas acotadas en un ejecutor de procesos o worker dedicado con concurrencia limitada si las mediciones lo requieren. P1: cola Redis/Celery o alternativa ya utilizada por el proyecto para trabajos largos; límites de cola, tiempo, cancelación cooperativa y terminación forzada del worker si no responde. Limitar memoria y CPU con recursos del contenedor/cgroups y aplicar control de admisión por cliente. Una excepción del buscador no debe interrumpir las consultas de conocimiento ordinarias.

No introducir Redis ni microservicios por anticipado. Como hipótesis de dimensionamiento, 2 vCPU/4 GB RAM para producción inicial de baja concurrencia y 4 vCPU/8 GB para una configuración con workers; 1 vCPU/2 GB puede servir para desarrollo limitado, pero tiene poco margen si comparte PostgreSQL, Coolify y otros servicios. No son requisitos medidos: la configuración se decidirá mediante §20.4, considerando carga de base de datos, índices y concurrencia.

### 19.5. Métricas de explotación

| Métrica | Finalidad |
|---|---|
| `planning_latency_ms` p50/p95/p99 | Tiempo de respuesta por estrategia |
| `planning_cpu_ms`, `worker_peak_rss_bytes` | Cómputo y memoria atribuibles |
| `expanded_states`, `generated_states`, `frontier_peak` | Complejidad de búsqueda |
| `pruned_by_reason`, `heuristic_discarded` | Eficacia y limitaciones de la poda |
| `cache_hit_rate`, `compiled_problem_load_ms` | Reutilización y carga inicial |
| `budget_exhausted_rate`, `queue_wait_ms` | Saturación y límites |
| `db_queries_per_decision`, `db_time_ms` | Carga de PostgreSQL |
| `successful_goal_rate`, `replan_count`, `mcp_calls` | Eficacia operativa |
| `false_pass_count`, `invalid_action_count` | Garantías de seguridad y conformidad |
| `cost_per_successful_goal` | Coste de explotación por tarea científicamente resuelta |

Las mediciones deben evitar incluir datos de usuario o argumentos sensibles en etiquetas de alta cardinalidad. Separar métricas agregadas y trazas auditadas. Mantener los objetivos originales de D1 §13.2 para consultas básicas y definir SLO específicos para deliberación.

## 20. Verificación, evaluación científica y benchmarks

### 20.1. Invariantes de seguridad y reproducibilidad

| ID | Invariante | Prueba mínima |
|---|---|---|
| INV-01 | Una acción no se autoriza si falla una precondición obligatoria | Predicados `false`, `unknown` y `error`, incluidos tipos y ámbitos erróneos |
| INV-02 | Ninguna predicción produce un `PASS` | Inyectar métrica simulada favorable y comprobar resultado inconcluso |
| INV-03 | Un hecho invalidado no satisface una condición que exige frescura | Cambiar geometría tras ajustar y validar un modelo |
| INV-04 | Las capacidades coinciden con el manifiesto y permisos | Cambiar digest, retirar una herramienta o licencia |
| INV-05 | El planificador no sustituye al verificador | Inyectar candidato externo estructuralmente inválido |
| INV-06 | La caché no mezcla sesiones o versiones incompatibles | Dos usuarios, dos releases y distintas políticas |
| INV-07 | La búsqueda termina dentro de límites | Ciclos, expansión masiva de argumentos, cancelación y timeout |
| INV-08 | La ejecución no reutiliza una revisión obsoleta | Modificar estado local después de autorizar un paso |
| INV-09 | Un reintento no duplica efectos sin control | Pérdida de respuesta tras una ejecución y reconciliación |
| INV-10 | La publicación de conocimiento requiere revisión | Intentar promover un plan experimental o una regla inferida sin evidencia |
| INV-11 | Una decisión reproducible mantiene las entradas y configuración | Replay con mismo corte de eventos, release, estadísticas y presupuesto de nodos |
| INV-12 | Una búsqueda incompleta no declara imposibilidad | Beam estrecho con solución en rama descartada |

### 20.2. Pirámide de pruebas

1. Unitarias del AST existente y sus adaptadores: operadores, tipos, unidades, desconocidos, errores, guardas temporales.
2. Pruebas de propiedades con Hypothesis: determinismo, coherencia de transiciones, invalidaciones transitivas, canonicalización, límites, deduplicación y ordenación estable.
3. Pruebas de búsqueda en dominios sintéticos pequeños con solución conocida; comparar con enumeración exhaustiva para detectar podas incorrectas. Incluir problemas sin solución, ciclos, acciones con resultados desconocidos y múltiples objetivos.
4. Pruebas de integración PostgreSQL: migraciones, FK, pertenencia a releases, RLS, append-only, idempotencia, consultas y recuperación de casos.
5. Pruebas de contrato MCP y API: manifiesto, esquemas, cambios de versión, exposición, estado obsoleto, permisos, fallos y paginación.
6. Pruebas de extremo a extremo con servidor MCP simulado y después aplicaciones reales; ejecución nominal y recuperación, equivalencia ES/EN, explicación e informe.
7. Evaluación científica con datasets controlados: comparación independiente de métodos, incertidumbre, validación de estimaciones y regresión de calidad.

### 20.3. Benchmark comparativo de estrategias

| Variante | Descripción | Pregunta experimental |
|---|---|---|
| B0 | Planificador `MTH` existente | Referencia de coste, cobertura y calidad |
| B1 | B0 + dependencias inversas + HTN | ¿Mejora cobertura y reutilización modular? |
| B2 | B1 + Greedy/Beam Search | ¿Resuelve composiciones inéditas bajo presupuesto? |
| B3 | B2 + CBR | ¿Reduce exploración y mejora selección de alternativas? |
| B4 | B3 + diagnóstico/replanificación | ¿Se recupera mejor frente a resultados inesperados? |
| B5 | Backend externo UP/APE/SMT, si procede | ¿Aporta cobertura o eficiencia que justifique integración? |
| B6 | MCTS/predictores, si procede | ¿Aporta beneficio con incertidumbre y presupuesto comparables? |

Mantener idénticos objetivos, capacidades, reglas, datos y criterios científicos para cada variante. Separar (a) validez y cobertura del plan, (b) calidad observada final, (c) coste de planificación, (d) coste de ejecución y (e) necesidad de intervención humana. Los escenarios inéditos deben excluir el método exacto de la base procedimental sin retirar sus operadores, fundamentos o submétodos necesarios. Para CBR y predictores utilizar particiones por episodio/dataset/cámara cuando corresponda, evitando contaminación entre entrenamiento y prueba.

### 20.4. Prueba de carga y criterios iniciales

D1 §13.2 establece metas para tareas resueltas, planes válidos, llamadas y latencia. Se conservan como baseline y se proponen criterios adicionales, todavía sujetos a medición y aprobación.

| Indicador | Criterio de aceptación propuesto |
|---|---|
| Falsos `PASS` de conformidad | 0 en toda la suite, incluidas entradas desconocidas y fallos inyectados |
| Acciones no autorizadas o con datos invalidados | 0 en la suite |
| Reproducibilidad | Mismo resultado y explicación con entradas inmutables y presupuesto determinista |
| Composición inédita | Al menos un escenario nuevo completado sin añadir manualmente su `MTH` completo |
| Recuperación | Al menos una desviación inyectada resuelta sin repetir trabajo válido innecesariamente |
| Presupuesto | 100 % de trabajos respetan límites lógicos; los workers se cancelan/terminan bajo límites operativos |
| Planes estructuralmente válidos | Medir frente al objetivo original ≥90 % en tareas compatibles con el alcance |
| Tareas completas | Medir frente al objetivo original ≥85 % y publicar cobertura de casos inéditos aparte |
| Llamadas a Metron | Mantener objetivo original ≤15 para flujos de referencia; medir aparte casos con replanificación |
| Latencia de consultas básicas | No degradar significativamente las metas de D1 (p95 <400 ms sin vector, <800 ms con vector) bajo perfil de carga documentado |
| Deliberación rápida | Hipótesis inicial de p95 ≤1,5 s en el perfil objetivo; separar cola, DB, cálculo y persistencia |
| Consumo | Medir CPU y RSS por proceso, coste por tarea y margen de memoria; fijar cuotas tras observar resultados |

Realizar pruebas en hardware equivalente al despliegue (por ejemplo 2 vCPU/4 GB) con 1, 5 y 10 sesiones concurrentes como escenarios iniciales, variando número de CAP, estados generados y tamaño de K5. Ejecutar una carga mixta que incluya consultas simples mientras se realizan planificaciones complejas. Registrar versión de PostgreSQL, tamaño de dataset, configuración de índices, warm/cold cache y límites del contenedor. No extrapolar un benchmark local sin estas condiciones.

## 21. Caso de referencia completo: calibración de cámara

### 21.1. Definición del experimento

Seleccionar una variante manejable del objetivo `create_profile` documentado en D1 §§5 y 12: generar un perfil a partir de RAW y carta de color, validar sus resultados con un protocolo explícito y decidir si debe explorarse un modelo alternativo. Para el MVP se reutiliza el caso monocaptura y sus métodos curados, si están disponibles. El caso multicaptura normal/polarizada se reserva como segundo escenario de síntesis por su mayor complejidad y por la anotación de D2 M5 que lo difiere a la captura y destilación de trazas reales.

Entrada: RAW, carta y referencia identificada; cuando corresponda, conjunto independiente de validación. Estado inicial: se conoce el objetivo y algunas observaciones, pero no la mejor familia de modelo. Salida: perfil y resultado de validación observada; si falta evidencia o no se alcanza el criterio, resultado explícitamente inconcluso o fallido.

### 21.2. Espacio de decisiones

```text
create_validated_profile
├── ensure_valid_input
│   ├── geometry available? -> observe/detect/ask
│   ├── reference compatible? -> check/ask
│   └── samples valid? -> sample/check
├── assess_capture_quality
│   ├── saturation check
│   └── uniformity check
│       ├── acceptable -> preserve existing measurements
│       ├── correction admissible -> compensate and verify
│       └── inadequate evidence -> user gate / recapture
├── fit_and_compare
│   ├── matrix (if compatible)
│   └── root-polynomial / alternatives (if compatible)
├── validate_selected_model
│   ├── acceptable -> continue
│   ├── suspected overfit -> lower complexity / review data
│   └── independent data missing -> request or mark inconclusive
└── export, verify and report
```

La elección de algoritmo no se deduce únicamente del número de muestras ni se asignan umbrales científicos en este documento. Deben derivarse de las reglas verificadas y contratos reales. Las siguientes mediciones constituyen un ejemplo sintético para diseñar pruebas, no datos experimentales ni una recomendación universal:

| Candidato | Error de ajuste ΔE00 | Error CV agrupada ΔE00 | Tiempo local | Interpretación inicial |
|---|---:|---:|---:|---|
| Matriz | 1,42 | 1,87 | 0,5 s | Baseline candidato |
| Root-polynomial de orden 2 | 0,92 | 1,54 | 1,2 s | Mejor CV en este ejemplo; comprobar estabilidad y requisitos |
| Modelo de mayor complejidad | 0,45 | 2,80 | 2,1 s | Degradación de CV; evaluar hipótesis de sobreajuste |

No se debe calificar de `PASS` normativo ninguna fila sin reglas, evidencia independiente cuando se exija y evaluación real. La CV usada para seleccionar modelos no constituye un test independiente final; reservar datos o protocolo apropiado para la evaluación final y evitar fuga de información.

### 21.3. Secuencia operacional del agente

| # | Acción del agente | Función de Metron | Evidencia |
|---:|---|---|---|
| 1 | Abrir sesión con manifiesto real | Resolver release, capacidades, política y autonomía | Identidad, versiones |
| 2 | Obtener estado de la aplicación | Proyectar hechos y linaje | Snapshot observado |
| 3 | Solicitar `csk_plan` con objetivo | Seleccionar MTH, adaptar o componer | Decisión, presupuesto, motivos |
| 4 | Ejecutar próxima prueba admisible | Resolver incertidumbre sobre captura | Métricas observadas |
| 5 | Comunicar resultado | Evaluar reglas y determinar si hay que compensar | Evaluación y reglas |
| 6 | Ejecutar ajuste/experimento local | Ordenar alternativas y protocolo de validación | Ensayos, costes, resultados |
| 7 | Comunicar resultados | Comparar, diagnosticar, seleccionar nueva prueba o modelo | Alternativas comparables |
| 8 | Validar candidato con evidencia exigida | Replanificar si es necesario | Veredicto observado |
| 9 | Exportar si la acción es admisible | Verificar artefacto y objetivo | Linaje, salida y conformidad cuando proceda |
| 10 | Solicitar informe y cerrar | Registrar experiencia y limitaciones | `outcomes` y traza |

La tabla describe etapas lógicas, no número exacto de llamadas. El caso debe demostrarse tanto con un agente externo real como con un ejecutor automatizado de pruebas que utilice las mismas API, de modo que el rendimiento del motor pueda medirse separadamente de las decisiones del LLM.

### 21.4. Segundo escenario: multicaptura y coordinación multiaplicación

Tras superar el MVP, incorporar un objetivo de multicaptura con luz normal y polarizada. D1 §12 proporciona el flujo nominal y D3 §8.3 identifica conocimiento sobre fusión, DoLP y deriva cromática procedente de v1, cuya vigencia y disponibilidad en v2 deberá comprobarse. El motor deberá explorar ramas según número y tipo de capturas, compatibilidad geométrica y radiométrica, fusión aplicable, necesidad de validación y evidencia. Si no existen capturas suficientes o no puede verificarse una regla física, debe emitir una puerta de usuario o un bloqueo, no simular su presencia.

La coordinación posterior con `scientific_raw`, `imageqa`/`imageqa_evo` y futuras herramientas de fusión requiere una ontología mínima de tipos de artefacto interoperables: RAW y CFA, RGB lineal, espacios de color y codificaciones, perfiles, metadatos de adquisición, máscaras, métricas e informes. La compatibilidad de archivo no equivale a compatibilidad científica (por ejemplo, RGB lineal frente a imagen con curva tonal). La transferencia entre aplicaciones se produce localmente a través de referencias resueltas y autorizadas; Metron solo conserva el linaje y los contratos.

## 22. Plan de desarrollo propuesto

La siguiente hoja de ruta utiliza prefijos `DE` para evitar colisión con los M0–M9 existentes y las etapas M0–M10 de minería. Se puede incorporar después a `00_ROADMAP.md` una vez aprobada. No presupone el cierre real de los hitos actuales. El orden permite realizar un prototipo sobre el núcleo M1/M3, pero no habilitar producción hasta que el almacén, verificador, contenido curado y API estén contrastados.

| Hito | Prioridad | Dependencias | Entregables y criterio de salida |
|---|---|---|---|
| DE0 Auditoría y ADR | P0 | D1–D8, código de v2 | Inventario real de módulos, migraciones, tests, manifiestos, diferencias documentales; ADR de arquitectura y alcance aprobado |
| DE1 Estado y linaje | P0 | DE0, M1–M3 | Proyección de hechos por ámbito, revisiones, artefactos, invalidación, separación de estados hipotéticos; INV-01–03 superados |
| DE2 Operadores y metas | P0 | DE1, M3, M5 parcial | Esquemas de transición y GOL formal, manifiesto extendido en `camera_calibration`, validador de release; cobertura del subconjunto MVP |
| DE3 Planificación básica | P0 | DE2 | Índice inverso, composición HTN, expansión hacia delante, greedy y verificador; plan nuevo en dominio sintético |
| DE4 API y ejecución online | P0 | DE3, M6 real | Integración `csk_plan`, `next_actions`, `check_step`, revisiones, explicación y SDK mínimo; caso de cámara real y replanificación básica |
| DE5 Seguridad y rendimiento MVP | P0 | DE4, infraestructura de M8 pertinente | Cuotas, límites, pruebas de carga, RLS, caché aislada, replay, suite de fallos; aprobación para uso piloto |
| DE6 Beam y evaluación multiobjetivo | P1 | DE5 | Beam Search acotado, diversidad, Pareto, métricas de comparación; benchmark B2 |
| DE7 Experiencia y CBR | P1 | DE4–5, M7 real | Episodios, similitud estructurada, casos compatibles, adaptación y revalidación; benchmark B3 |
| DE8 Diagnóstico activo y experimentación | P1 | DE6–7 | Ranking de comprobaciones, ramas condicionadas, experimentos locales por lotes, minería de candidatos; benchmark B4 |
| DE9 Composición multiaplicación | P1/P2 | DE5–8, M9 real | Tipos de artefactos comunes, inventario de sesión multiapp, SDK compartido y caso integrado |
| DE10 Backends externos | P2 | DE6, DE9 según caso | Prueba UP/APE/SMT, traducción validada, aislamiento y comparación B5; decisión de adoptar o descartar |
| DE11 Modelos predictivos y MCTS | P3 | DE7–10, datos suficientes | Predictores con validación independiente, benchmark B6 y análisis coste-beneficio; no se activa por defecto |

### 22.1. Primer incremento vertical (DE0–DE5)

El primer incremento debe ser pequeño y completo: un subconjunto de capacidades de calibración con dos métodos de ajuste alternativos, una observación que cambie el plan, un objetivo con aceptación verificable y una ruta de error. Se propone comenzar por la composición HTN y por una búsqueda voraz o de anchura muy reducida; no se requieren APE, Redis, MCTS ni predictores para demostrar la viabilidad.

Criterios de salida: se preserva el baseline conocido, se sintetiza al menos una composición inédita, se rechazan todos los estados inválidos de la suite y se demuestra una ejecución con revisión de estado y replanificación. El resultado debe incluir un plan materializado en el contrato de ejecución real y un informe de benchmark.

### 22.2. Backlog técnico del MVP

| Ticket | Entregable | Verificación |
|---|---|---|
| DE-001 | Inventario de repositorios, símbolos, tests y manifiestos | Documento de reutilización con paths y estado comprobado |
| DE-002 | ADR de motor central y núcleo puro | Revisión de arquitectura y amenazas |
| DE-003 | `ObservedState` y `HypotheticalState` o adaptadores | Tests de separación, revisión y proyección |
| DE-004 | Registro de artefactos y dependencias | Invalidación transitiva y aislamiento por objeto |
| DE-005 | Esquema de operador CAP y exportador | Comparación de digest y cobertura de capacidades |
| DE-006 | GOL formal y contratos HTN | Validación estática y ciclos rechazados |
| DE-007 | Índice de productores y relevancia | Casos sintéticos con dependencias y observaciones |
| DE-008 | Generador de acciones y transición | Guardas, argumentos, efectos y fallos tipados |
| DE-009 | Refinamiento HTN y búsqueda básica | Plan sintético con alternativa no almacenada |
| DE-010 | Verificación y materialización de plan | Candidato generado y candidato incorrecto rechazado |
| DE-011 | Servicio deliberativo, API y MCP | Contratos versionados y respuestas compactas |
| DE-012 | SDK mínimo en `camera_calibration` | Estado, revisión, ejecución idempotente y reporte |
| DE-013 | Replanificación y explicación | Cambio de estado y recuperación sin pérdida de linaje |
| DE-014 | Migración y auditoría append-only | Integridad, RLS, replay y caché segregada |
| DE-015 | Límites, instrumentación y carga | Informe de recursos por estrategia |
| DE-016 | Benchmark real y revisión de piloto | Resultados B0/B1 y decisión go/no-go |

No se estiman jornadas ni fechas sin examinar el código. Los agentes de desarrollo deberán descomponer cada ticket en cambios concretos y evaluar esfuerzo, dependencias cruzadas y riesgo técnico.

## 23. Requisitos no funcionales, riesgos y decisiones pendientes

### 23.1. Requisitos no funcionales

| ID | Requisito |
|---|---|
| RNF-01 | Conservar D4–D7; cualquier cambio semántico requiere ADR y pruebas de regresión |
| RNF-02 | Aislamiento de usuarios y sesiones; ninguna fuga por casos, caché o explicaciones |
| RNF-03 | Reproducibilidad de decisiones y trazabilidad hasta reglas, artefactos, versiones y evidencias |
| RNF-04 | Ninguna decisión de seguridad o conformidad delegada al LLM ni a un predictor |
| RNF-05 | Límites de cómputo, memoria, I/O, cola, llamadas y tamaño de respuesta |
| RNF-06 | Fallos de planificación aislados de consultas ordinarias y de la aplicación local |
| RNF-07 | Compatibilidad contractual y migraciones reversibles donde sea viable, sin editar versiones publicadas |
| RNF-08 | Código de búsqueda testeable sin red ni DB, con interfaces reemplazables |
| RNF-09 | Transferencia mínima de datos; imágenes locales, referencias opacas, retención y reutilización consentidas |
| RNF-10 | Exposición de explicaciones conforme a licencias: evitar extracción de reglas `eval_only` a través de ranking, repetición de consultas o detalles de búsqueda |

### 23.2. Registro de riesgos

| Riesgo | Impacto | Mitigación / señal de alarma |
|---|---|---|
| Contratos MCP insuficientes para simular | Alto | DE0/DE2; no activar expansión de CAP sin semántica y test de transición |
| Explosión combinatoria | Alto | Filtrado por relevancia, HTN, dominios acotados, beam, presupuestos y benchmark |
| Confundir simulación con observación | Crítico | Tipos separados, verificador independiente y pruebas INV-02 |
| Invalidaciones omitidas o demasiado amplias | Alto | Linaje por objeto y regresiones con ramas múltiples |
| Casos históricos sesgados | Alto | Compatibilidad, validación independiente, experimentos controlados y cobertura explícita |
| Optimizar una métrica a costa de validez científica | Crítico | Restricciones duras, políticas de utilidad versionadas y protocolos comparables |
| Bucle de replanificación | Alto | Reintentos acotados, detección de no progreso y estado terminal claro |
| Sobrecarga de servidor | Alto | Presupuestos, workers, límites de recursos, cuotas, carga mixta y degradación controlada |
| Fuga de información comercial o de usuario | Alto | RLS, exposición, minimización, límites de consultas, separación de caché y opt-in de casos |
| Divergencia entre estado local y remoto | Alto | Revisiones, control local de ejecución, idempotencia y reconciliación |
| Incompatibilidad de un backend externo | Alto | Adaptador con semántica explícita, validación de cada salida y fallback interno |
| Sobreingeniería antes de completar M0–M9 | Alto | MVP vertical y adopción progresiva; no bloquear la fábrica de conocimiento ni el servicio base |
| Dependencia excesiva del LLM | Medio-alto | Entradas tipadas, ejecutor de test independiente y razonamiento central verificable |

### 23.3. ADR candidatos (numeración provisional)

| Tema | Decisión recomendada para deliberación |
|---|---|
| ADR-DE-01 Localización del motor | Paquete interno centralizado, SDK local, procesamiento de imagen local |
| ADR-DE-02 Semántica de estado | Observado vs simulado vs predicho; ámbitos, revisiones y linaje |
| ADR-DE-03 Operadores y metas | Extender CAP/GOL/MTH existentes; no catálogo paralelo |
| ADR-DE-04 Estrategia de búsqueda | HTN + dependencias + búsqueda acotada; escalado explícito |
| ADR-DE-05 Utilidad y experiencia | Restricciones independientes, políticas inmutables, CBR con comparabilidad |
| ADR-DE-06 Ejecución y permisos | Verificación local de estado y efectos; política de autorización e idempotencia |
| ADR-DE-07 Auditoría y recursos | Persistencia mínima reproducible, límites, workers y métricas |
| ADR-DE-08 Aprendizaje y publicación | Candidatos revisables, evidencias, privacidad y no auto-publicación |

## 24. Pliego de deliberación para los agentes de desarrollo

Este apartado establece el trabajo de revisión que deberá realizarse antes de aprobar el proyecto. El objetivo es que los agentes contrasten la propuesta con el código y detecten reutilización, incompatibilidades, deuda y decisiones no resueltas, en lugar de implementar a ciegas una arquitectura paralela.

### 24.1. Instrucciones de revisión

1. Leer `AGENTS.md` del repositorio, los ADR aceptados, `00_ROADMAP.md`, el diseño y las migraciones efectivas. Reconciliar M0–M9 mediante pruebas y no solo casillas.
2. Localizar las implementaciones reales de evaluador, efectos, planificador, verificador, manifiesto, `trace_bridge`, minería, persistencia, API y MCP. Identificar APIs internas reutilizables con ruta de archivo y símbolo.
3. Inspeccionar uno o varios manifiestos reales de `camera_calibration`. Determinar qué capacidades del caso MVP tienen efectos, precondiciones, tipos de artefacto, códigos de error y bindings suficientes; registrar huecos sin inventar variables.
4. Evaluar si el simulador actual permite generar estados sucesores fuera de `MTH`; analizar alcance, invalidación, desconocidos y comportamiento frente a cambios de estado.
5. Comprobar la compatibilidad del esquema de planes vigente con composiciones nuevas y replanificación. Determinar si requiere cambios de versión o basta una adaptación.
6. Proponer la mínima ampliación de `GOL`, `CAP` y `MTH`, con migraciones, JSON Schemas y cobertura del validador de release. Evaluar las alternativas antes de crear nuevos tipos de entidad.
7. Diseñar un pequeño dominio sintético y un caso real de calibración con plan baseline, composición inédita, resultado desfavorable y recuperación. Definir los datos y la evidencia científica necesarios.
8. Estudiar el coste esperado y medir un prototipo de búsqueda; proponer presupuestos reales para el servidor objetivo. Identificar cualquier consulta SQL por expansión y eliminarla del bucle de búsqueda.
9. Analizar seguridad, privacidad, multiusuario, exposición comercial, revisiones locales y compatibilidad MCP. Proponer tests de amenazas y no solo tests nominales.
10. Entregar un dictamen de viabilidad, arquitectura revisada, tickets y ADR candidatos. No aprobar automáticamente todas las decisiones de este documento ni modificar producción durante la revisión.

### 24.2. Entregables solicitados a los agentes

```text
docs/decision-engine-review/
  01_repository_audit.md
  02_reuse_and_gap_matrix.md
  03_contract_and_schema_proposal.md
  04_planning_algorithm_evaluation.md
  05_security_and_resource_review.md
  06_mvp_and_test_plan.md
  07_implementation_backlog.md
  08_go_no_go_recommendation.md
```

Rutas orientativas. Cada hallazgo deberá incluir referencia al código, prueba o documento y nivel de certeza. Cada recomendación deberá identificar componentes afectados, esfuerzo relativo, dependencias y alternativa descartada. Los conflictos entre agentes se resolverán mediante ADR y evidencia reproducible.

### 24.3. Preguntas de viabilidad a resolver

| Pregunta | Evidencia requerida |
|---|---|
| ¿Podemos reutilizar el evaluador y simulador M1 sin bifurcar lógica? | Código, interfaces y tests de transición |
| ¿Están disponibles los contratos y efectos de todas las capacidades del MVP? | Manifiesto real y cobertura medida |
| ¿Representa el plan actual metas y submétodos con suficiente semántica? | JSON Schema real, ejemplos y casos de prueba |
| ¿Cómo se invalidan resultados anteriores en cada aplicación? | Registro de dependencias, pruebas con cambios de configuración |
| ¿Qué cambios requiere el runtime para representar múltiples objetos y revisiones? | Migraciones, impacto y compatibilidad |
| ¿Es suficiente HTN + búsqueda simple? | Benchmark de cobertura, latencia y recursos frente a baseline |
| ¿Qué datos de K5 son aptos para comparar métodos? | Corpus, protocolo, fallos, sesgos y autorización |
| ¿Qué coste de infraestructura tiene el MVP? | Perfil de carga, CPU, RSS, DB, colas y concurrencia |
| ¿Debe integrarse un backend externo? | Ventaja demostrada sobre el motor interno y traducción semántica comprobada |
| ¿Qué condiciones impiden la explotación comercial? | Revisión de seguridad, licencias, exposición y estabilidad |

### 24.4. Decisión go/no-go

Se propone aprobar el prototipo si la auditoría confirma que el vocabulario, los contratos y el núcleo lógico son reutilizables, o que sus ampliaciones son acotadas. Se autorizará el piloto solo tras demostrar composición inédita, replanificación y garantías de la sección 20 en una aplicación real. Si se detectan déficits estructurales en el núcleo actual, la prioridad será cerrar esos déficits dentro de M0–M9 antes de introducir búsqueda avanzada. Si el motor no supera al baseline en cobertura, eficiencia o recuperación, deberá revisarse la complejidad añadida; no se considera un éxito la mera incorporación de más algoritmos.

## 25. Bibliografía y tecnologías de referencia

### 25.1. Referencias científicas contrastadas mediante registros y resúmenes externos

[B1] Ghallab, M., Nau, D., & Traverso, P. (2016). *Automated Planning and Acting*. Cambridge University Press. [Introducción](https://www.cambridge.org/core/books/automated-planning-and-acting/introduction/300E2FA41FC61295DFBB7A0E8E7EAFA6). Referencia general de planificación determinista, jerárquica, no determinista y actuación. Aplicación propuesta: DE3–DE4.

[B2] Helmert, M. (2006). The Fast Downward Planning System. *Journal of Artificial Intelligence Research*, 26, 191–246. [DOI: 10.1613/jair.1705](https://doi.org/10.1613/jair.1705). Referencia de búsqueda heurística hacia delante en planificación clásica. Aplicación propuesta: DE3 y benchmark externo.

[B3] Ghallab, M., Nau, D., & Traverso, P. (2014). The actor's view of automated planning and acting: A position paper. *Artificial Intelligence*, 208, 1–17. [DOI: 10.1016/j.artint.2013.11.002](https://doi.org/10.1016/j.artint.2013.11.002). Fundamenta la integración de razonamiento jerárquico y deliberación online durante la actuación. Aplicación propuesta: DE4 y DE8.

[B4] Aamodt, A., & Plaza, E. (1994). Case-Based Reasoning: Foundational Issues, Methodological Variations, and System Approaches. *AI Communications*, 7(1), 39–59. [DOI: 10.3233/AIC-1994-7104](https://doi.org/10.3233/AIC-1994-7104). Base para la representación y reutilización de experiencias. Aplicación propuesta: DE7.

[B5] Kasalica, V., & Lamprecht, A.-L. (2020). APE: A Command-Line Tool and API for Automated Workflow Composition. En *Computational Science — ICCS 2020*. [DOI: 10.1007/978-3-030-50436-6_34](https://doi.org/10.1007/978-3-030-50436-6_34). Síntesis semántica de workflows científicos. Aplicación propuesta: DE10.

[B6] Kasalica, V., & Lamprecht, A.-L. (2020). Workflow Discovery with Semantic Constraints: The SAT-Based Implementation of APE. *Electronic Communications of the EASST*. [DOI: 10.14279/tuj.eceasst.78.1092](https://doi.org/10.14279/tuj.eceasst.78.1092). Referencia sobre restricciones semánticas y síntesis SAT. Aplicación propuesta: DE10.

[B7] Browne, C. B., et al. (2012). A Survey of Monte Carlo Tree Search Methods. *IEEE Transactions on Computational Intelligence and AI in Games*, 4(1), 1–43. [Registro IEEE](https://ieeexplore.ieee.org/document/6145622/). Referencia sobre MCTS y sus variantes. Aplicación propuesta: DE11, condicionada por datos y modelo de transición.

[B8] *Unified Planning: Modeling, manipulating and solving AI planning problems in Python* (2025). *SoftwareX*, 29, 102012. [DOI: 10.1016/j.softx.2024.102012](https://doi.org/10.1016/j.softx.2024.102012). Referencia de interoperabilidad Python con motores de planificación. Aplicación propuesta: DE10 y comparación con el motor interno.

No se han extraído citas textuales, umbrales científicos ni afirmaciones de validación de los textos completos. La siguiente revisión podrá incorporar estos trabajos al pipeline de destilación de Metron y documentar las condiciones exactas de cada algoritmo. Las referencias sirven como fundamento de investigación, no como autorización de métodos de procesamiento de imagen.

### 25.2. Tecnologías a evaluar

| Tecnología | Función prevista | Decisión inicial |
|---|---|---|
| Python estándar (`heapq`, `dataclasses`, `hashlib`, `time`) | Colas, modelos, huellas y presupuesto | Preferente para núcleo MVP |
| pytest / Hypothesis | Unit tests y propiedades | Reutilizar infraestructura de M1 |
| NetworkX | Análisis de dependencias y visualización | Opcional; no usar grafo pesado por defecto en cada estado |
| PostgreSQL / pgvector | Releases, casos, índices y recuperación | Reutilizar infraestructura de M2 |
| Unified Planning / Fast Downward | Modelado y comparación de planificadores | Spike de integración posterior |
| APE | Síntesis semántica de workflows | Spike separado; no dependencia obligatoria de producción |
| Z3 / SAT solvers | Restricciones, síntesis y verificación | Evaluar problemas acotados con semántica traducible |
| OR-Tools | Optimización combinatoria y planificación de recursos | Opcional si aparece problema específico |
| PM4Py | Minería de procesos | Contrastar con infraestructura de minería existente |
| scikit-learn | CBR auxiliar y modelos empíricos ligeros | Offline, tras disponer de datos |
| Celery / Redis o ejecutor equivalente | Trabajos intensivos y colas | Introducir solo cuando carga medida lo justifique |

El listado es una propuesta de evaluación, no una selección de versiones ni auditoría de licencias. Antes de incorporar una dependencia externa, comprobar compatibilidad con Python y plataforma de despliegue, mantenimiento, licencia para distribución/servicio comercial, consumo de recursos y superficie de seguridad.

## 26. Conclusión y decisión solicitada

El motor deliberativo se plantea como una extensión del paradigma ya adoptado por Metron, no como un sistema de inteligencia paralelo. Los estados, contratos, objetivos, reglas, procedimientos y experiencia de K1–K5 constituyen la base sobre la que construirlo. La contribución nueva es formalizar las transiciones y metas, generar acciones relevantes, explorar secuencias alternativas, evaluar su coste y evidencia, y revisar las decisiones tras la ejecución.

La combinación prioritaria es planificación jerárquica, búsqueda inversa por dependencias, búsqueda heurística acotada y razonamiento basado en casos, integrada con el verificador y diagnóstico existentes. No se recomienda comenzar por MCTS, aprendizaje por refuerzo o grandes solucionadores externos. La utilidad de estos enfoques avanzados debe demostrarse sobre problemas que no queden resueltos mediante el núcleo propuesto.

La arquitectura centralizada con ejecución local permite mantener el conocimiento científico, las reglas y el razonamiento en el servicio KaaS, mientras que las aplicaciones aportan el estado observado, las mediciones y la capacidad de procesamiento. El control de presupuestos y la reutilización de métodos y experiencias deberán convertir la exploración en una capacidad económicamente explotable, no en una búsqueda exhaustiva permanente.

Se solicita aprobar inicialmente la fase DE0 de auditoría y deliberación técnica, y condicionar el desarrollo DE1–DE5 a su resultado. El resultado buscado no consiste en automatizar la redacción de todos los protocolos posibles, sino en dotar a Metron de los elementos formales, científicos y computacionales necesarios para componerlos, ejecutarlos bajo control, evaluar sus resultados y convertir las experiencias verificadas en conocimiento reutilizable.
