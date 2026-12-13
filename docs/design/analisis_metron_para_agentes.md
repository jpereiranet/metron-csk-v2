# Análisis: qué debe cambiar en Metron CSK para servir procedimientos a un agente vía MCP

**Alcance.** Se cruzan cuatro fuentes:
- el informe `informe_enriquecimiento_metron_csk_mcp.md`;
- la traza `20261212_004323_camera_calibration_8ccf5b`;
- el código de `metron_mining/`, `server/kaas_service.py` y `server/app.py`;
- las entidades `registry/entities/PRT-000005` y `OPR-*`.

**Premisa.** Metron CSK solo lo consume un agente, nunca un humano. El criterio de calidad es esta pregunta: dada una tarea en lenguaje natural, ¿puede el agente encontrar un procedimiento, ejecutarlo con las herramientas MCP reales, interpretar los resultados e informar de la calidad y los problemas del perfil?

---

## 1. Diagnóstico resumido

El informe identifica bien el síntoma: falta un *binding* hacia las herramientas MCP. La causa es más profunda y tiene tres niveles.

| Nivel | Problema | Evidencia |
|---|---|---|
| **Captura** | La traza describe lo que hizo un **humano en la GUI** (`actor: human`, `camera_calibration.cgats.load`). No describe lo que un agente puede invocar. | `effective_workflow.json`: todos los `actor_type` son `human`. `operations_catalog.json` tiene `parameter_schema: {}`, `catalog_id: null` y `ocel_event_type: null` en las operaciones. |
| **Minería** | El minero descarta casi toda la información rica de la traza. | `CandidateBuilder.build_procedure_candidate` solo conserva `trace_operation_id`, `implementation_id` y `evidence_ref_ids` por paso. |
| **Servicio** | La API no permite *explorar*. Devuelve todos los PRT de la app sin ranking, y **ni siquiera devuelve los pasos**. | `recommend_protocol()` filtra solo por `app_id` y devuelve `preconditions`, `decision_parameters` y `acceptance_gates`, pero no `ordered_steps`. |

Consecuencia: `PRT-000005` es una lista de 8 identificadores con `inputs/outputs/preconditions/effects` vacíos. Además `recommend_protocol` no la devuelve completa. Un agente no puede deducir nada útil de ella, y aun con los pasos tampoco sabría qué hacer con ellos.

---

## 2. Qué contiene la traza y se está desperdiciando

La traza ya contiene casi todo lo que haría ejecutable un procedimiento. El minero no lo aprovecha.

| Dato disponible en la traza | Dónde | Uso potencial para el agente | Estado actual |
|---|---|---|---|
| `requested_parameters` / `effective_parameters` / `resolved_defaults` por ejecución | `executions`, `events.jsonl` | `default_args` y rangos de cada paso | Descartado |
| Estados `state_before` / `state_after` con `facts` (`raw_loaded`, `target_geometry_confirmed`, `reference_available`, `prepared_dataset_available`, `fitted_model_count`, `stage_status`…) | `states.json`, `configuration.committed` | **Precondiciones y efectos inferibles por diferencia de estados** (`raw_loaded==false → true`). Es exactamente el modelo de `_apply_effect_assignment`. | Descartado: `preconditions: []`, `effects: []` |
| `decisions.json` (`uniformity_compensation`, `cv_model_recommendation`, criterio `MIN_MEAN_DELTA_E00`, alternativas) | `decisions` | Puntos de bifurcación y criterios de selección | `decisions_summary` solo va a `payload`, sin llegar al PRT |
| `outcome.scientific_status`, `structured_warnings` (`NUMERICAL_INSTABILITY`, "RAW no DNG asumido lineal") | `events`, `outcomes` | Reglas de interpretación (RUL/DIA) y avisos al usuario | Descartado |
| `scientific_results` (ΔE, CV, bootstrap) | `modules/*.json`, `executions` | Nombres de métricas y umbrales para `acceptance_gates` | Descartado |
| `artifact.metadata` (`source_kind: RAW`, `channel_layout: CFA`, cámara, ISO) | `artifacts.json` | Contexto aplicable al protocolo (`applicability`) | Solo `target_artifact` |
| `input_types` / `output_types` en el catálogo de operaciones | `operations_catalog.json` | Dataflow `VAR` entre pasos | No se enlaza a `inputs/outputs` del PRT |

**Conclusión sobre la traza.** Sirve como evidencia y como fuente de estado y parámetros, pero no como vocabulario de acción. Para el agente hace falta una segunda capa, el contrato de capacidades MCP (sección 4.1).

---

## 3. Fallos estructurales

### 3.1 Modelo de dato: se mezclan tres vocabularios
Hay tres vocabularios sin relación formal entre sí:
1. `OPR-*`: operación de trazabilidad de la GUI (`camera_calibration.target.confirm`).
2. Herramienta MCP (`detect_stage_02_target`, `load_stage_03_cgats`…).
3. Control de UI (`registry/ui_controls/`).

Los `OPR-*` actuales son esqueletos: `OPR-000008` no declara parámetros, solo `stage: '07'`, una relación `consumes` y otra `produces`. `status: draft` y `review: pending` coexisten con un PRT `reviewed` que los referencia.

El informe propone meter `mcp_binding` dentro de `OPR`/`PRT`. Se recomienda **no hacerlo**:
- **Mezcla capas.** La herramienta MCP es un contrato L1 que cambia con cada versión del servidor. El PRT es conocimiento procedimental estable. Si se incrusta el binding en el PRT, cada cambio del MCP obliga a reeditar protocolos revisados.
- **Rompe el 1:N.** Un mismo paso lógico ("obtener geometría de carta") puede resolverse con `detect_stage_02_target` o con `confirm_stage_02_target` según el contexto.
- **Alternativa.** Usar la entidad `CAP` (ya existe el tipo) como **contrato de herramienta MCP**, generada automáticamente desde `McpCapabilityRegistry`. Un paso de PRT apunta a una **capacidad abstracta** (`CAP`) y el binding concreto se resuelve en tiempo de consulta por la versión del servidor MCP del cliente.

### 3.2 Los protocolos son una única secuencia lineal de una sesión
- **Candidato por sesión.** `CandidateBuilder` crea un `CAND` por sesión con `distinct_sessions: 1`. No hay agregación entre sesiones ni descubrimiento de variantes.
- **Lista plana.** `ordered_steps` no admite ramas, pasos opcionales, bucles ni alternativas.
- **Orden estricto.** `validate_plan_against_protocol` marca como violación cualquier paso fuera del orden de la lista (`chosen_idx < last_idx`). Un plan válido pero reordenado o con repeticiones se rechaza.
- **Aislamiento.** `PRT-000005` no distingue RAW/TIFF, ni carta, ni fuente de luz, ni objetivo (`DCP`, `CAL`, `ICC`).
- **Sin cobertura para el caso del usuario.** Una **multicaptura con luz normal y polarizada** (`multicapture.combine` existe en el catálogo) no tiene ningún procedimiento, ni siquiera descriptivo.

### 3.3 Aprobación sin criterio de ejecutabilidad
`promote_staged_candidate` solo exige `contract_validation == "passed"` y que cada paso tenga `csk_opr_id`. Un PRT con `inputs: []`, `effects: []` y `acceptance_gates: []` se promueve a `status: reviewed`, `review: approved`. **Hace falta una puerta de calidad "agent_executable"** (sección 4.6).

### 3.4 La API no está diseñada para exploración por un agente
`server/app.py` expone 7 endpoints funcionales (`search`, `entities`, `documents/.../sections`, `ui-help`, `protocols/recommend`, `plans/validate`, `compliance/audit`, `diagnostics/infer`). Faltan:

1. **Búsqueda por objetivo.** `recommend_protocol(app_id, conditions)` no recibe `goal`, `output_format`, `source_kind` ni `capture_setup`. No hay ranking ni explicación de por qué se recomienda o descarta cada PRT.
2. **Instanciación.** No hay un endpoint que devuelva un **plan listo para ejecutar**: pasos con herramienta, argumentos resueltos por contexto y puertas de aceptación.
3. **Siguiente paso.** No existe "dado el estado actual, ¿qué paso es aplicable?". Un agente que cambia de plan a mitad no puede reorientarse.
4. **Recuperación de errores.** `infer_diagnostics` es la única vía y es genérica. Falta mapear **errores/códigos de las herramientas MCP** (`CalibrationMcpError`, `ManualStageGateError`) a remedios.
5. **Catálogo de capacidades.** No se sabe qué versión de herramientas MCP conoce el servidor, ni existe un `GET /v1/capabilities?app_id=…&app_version=…`.
6. **Presupuesto de contexto.** No hay modo compacto ni paginación de respuestas. Los agentes tienen ventana limitada.

### 3.5 Motor de reglas parcialmente "hardcodeado"
`audit_compliance` mezcla reglas de datos (`RUL-*` en BD) con reglas embebidas en Python:
- `has_white_patch_saturated → RUL-000001` (con id fijo en el código).
- `authority_body == "ISO" and de2000_sl1`.
- `validation_scope == "training_only"`.
- Una lista fija de acciones (`require_for_dcp_and_heritage`, `block_silent_inference`).

Esto contradice la regla "100 % simbólico y trazable" de `AGENTS.md`. Hay lógica normativa que no pasa por validación del registry ni versionado de release. Además, el lenguaje de predicados (`evaluate_three_state_predicate`) no está documentado ni expuesto al agente. Este no sabe qué sintaxis puede escribir en `observed_context`.

### 3.6 `validate_plan` valida lo que el agente no ejecuta
Valida `operation_id` de `OPR`, orden, `VAR` disponibles y `algorithm_code`. **No valida:**
- que la herramienta exista en el MCP;
- que los argumentos cumplan el esquema de la herramienta;
- que los valores estén dentro de los rangos del protocolo.

Un plan puede ser "válido" y no ejecutable.

### 3.7 Falta interpretación de resultados
El propósito incluye "informar al usuario de las cualidades o problemas del perfil". Hoy no hay:
- relación entre los **campos de salida** de las herramientas MCP (p. ej. `mean_de2000`, `p95`, `cv_score`, `roundtrip_verified`) y las reglas `RUL/DIA`;
- umbrales por contexto (cámara, iluminante, objetivo);
- plantillas de informe estructurado (hallazgo → severidad → causa probable → acción).

---

## 4. Cambios propuestos (priorizados)

### 4.1 [P0] Capa de capacidades MCP como entidades L1 generadas
- **Extractor.** *Corrección tras la auditoría en vivo (sección 8):* ya existen entidades `CAP-*` para parte de las herramientas, pero son esqueletos sin esquemas y están desfasadas. Hay que ampliar el extractor para que lea el esquema de `McpCapabilityRegistry` (herramientas, Pydantic `args`, descripciones, tipos de salida) y regenere/complete los `CAP-*` en cada release. Esto respeta la regla de que L1 se extrae automáticamente y no se escribe a mano.
- **Contenido de cada `CAP`:**
  - `tool_name` y `server_version`;
  - `input_schema` y `output_schema` en JSON Schema;
  - `preconditions` y `effects` sobre el **mismo vocabulario de `facts` que emite la traza** (`raw_loaded`, `target_geometry_confirmed`…). Mapear con el estado de sesión del MCP (`get_session_overview`, `get_all_stage_parameters`);
  - `error_codes` y remedios;
  - `side_effects` (escribe fichero, destructivo), `idempotent`, `requires_user_input`, coste estimado.
- **Relaciones.** `OPR --implemented_by--> CAP` (traza humana ↔ herramienta), y `CAP --produces/consumes--> VAR`.
- **Regla de frescura.** Una validación en `validate_csk.py` hará fallar el release si un PRT referencia un `CAP` inexistente o de versión incompatible.

### 4.2 [P0] Contrato de PRT orientado a agente
Sustituir la lista plana por un **grafo de pasos con semántica** (sin romper el esquema actual, como `details_version: 2`):

```yaml
details:
  goal: {id: create_profile, output_formats: [CAL, DCP], variants: [single_illuminant, dual_illuminant]}
  applicability:                  # predicados evaluables sobre observed_context
    all: ["source_kind in ['RAW','TIFF']", "target_layout == 'classic'"]
    exclusions: []
  inputs_required:  [{var: capture_path, kind: file}, {var: target_layout, default: classic}]
  steps:
    - id: S02
      intent: obtain_target_geometry
      capability_any_of: [CAP-detect_target, CAP-confirm_target]   # se resuelve a tool concreta
      when: "target_geometry_confirmed == false"
      args:
        CAP-detect_target: {auto_confirm: true}
      on_result:
        - when: "result.detected_count != 1"
          action: fallback
          goto: S02b
      effects: ["target_geometry_confirmed == true"]
      acceptance: ["result.patch_count == expected_patch_count"]
      optional: false
  gates: [...]        # umbrales metrológicos con fuente (STD/SRC)
  report_template: RPT-...
```

Elementos imprescindibles:
- **`goal` y `applicability`** estructurados, que sean lo que el agente busque.
- **`when`, `optional`, `on_result`, `goto`**, para ramas, opcionales y fallbacks.
- **`acceptance` y `gates`** con umbrales reales y referencia a la fuente (`STD`, `SRC`, `MET`).
- **`report_template`** para informar al usuario.
- Los pasos referencian **`CAP` o intención abstracta**, no el nombre de herramienta literal.

### 4.3 [P0] Rehacer el minero para generar protocolos ejecutables
Cambios concretos en `metron_mining/`:

1. **`CandidateBuilder`**
   - Derivar `preconditions` y `effects` por **diferencia de `facts` entre `state_before` y `state_after`** de cada ejecución.
   - Derivar `inputs/outputs` desde los `input_types/output_types` del catálogo de operaciones y desde `inputs/outputs` de las ejecuciones.
   - Volcar `effective_parameters` a `default_args` y registrar cuáles se tocaron frente a los `resolved_defaults`. Eso permite separar "parámetro decidido" de "valor por defecto".
   - Incorporar `decisions_summary` como `branch_conditions` y `decision_parameters`.
   - Poner `scientific_results` en `acceptance` candidatos (nombre de métrica y valor observado).
   - Convertir `structured_warnings` en reglas candidatas (`RUL` y `DIA` en estado `draft`).
2. **Agregación multi-sesión.** Usar `discovery/process_discovery.py` y `corpus/` para consolidar N sesiones del mismo objetivo en un solo PRT con variantes y ramas (frecuencia observada por rama). Una sesión no justifica un PRT `reviewed`.
3. **Resolución OPR → CAP automática.** Hoy `mapping_status="unresolved"` y la resolución pendiente del `CSKAdapter` es el cuello de botella manual. Con `CAP` generado (4.1), el mapa `operation_id ↔ tool` pasa a ser determinista.
4. **Etiquetado de objetivo.** Clasificar cada sesión por objetivo y variante (`output_format`, `source_kind`, `n_captures`, `polarization`, `illuminants`) leyéndolos de `configuration` y de los artefactos.
5. **Trazas negativas.** Registrar sesiones fallidas o abandonadas como fuente de `DIA`/remedios. Hoy solo se reconstruyen los pasos "productivos".

### 4.4 [P0] Cerrar el bucle: capturar trazas del propio agente
La traza de entrada está hecha por un humano. Un agente que ejecuta un PRT genera una traza mejor: llamadas a herramientas con argumentos exactos y resultados estructurados.
- En `trace_bridge`, registrar `capture_origin: mcp_tool`, `tool_name`, `actor_type: agent` y `agent_plan_id`/`validated_plan_hash`.
- Alimentar el minero con esas trazas y marcar su origen. Las sesiones que terminan con verificación exitosa se promueven a variante validada.
- Medir por PRT tasa de éxito, pasos que requirieron fallback y tiempo, y exponerlo en la recomendación como evidencia.

### 4.5 [P1] Nueva superficie de API para el agente
Se propone esta superficie (también como herramientas MCP en el servidor de `camera-calibration`):

| Endpoint / herramienta | Función |
|---|---|
| `POST /v1/procedures/search` | Entrada: `goal` (texto + estructurado), `context` (`source_kind`, `n_captures`, `polarization`, `target_layout`, formato). Salida: top-k **rankeado**, con `why_matched`, `why_excluded`, `missing_context`, `confidence` y `evidence_count`. |
| `POST /v1/procedures/{prt}/instantiate` | Devuelve plan resuelto: `steps[]` con `tool`, `args`, `expects`, `on_fail`, y lista de datos que faltan por pedir al usuario. |
| `POST /v1/procedures/next-step` | `state facts` actuales + PRT → pasos aplicables y bloqueados con motivo. |
| `GET /v1/capabilities?app_id&app_version` | Contratos CAP vigentes y deprecados. |
| `POST /v1/results/interpret` | Entrada: métricas devueltas por herramientas. Salida: hallazgos estructurados (severidad, causa probable, acción recomendada, referencia normativa). |
| `POST /v1/errors/resolve` | `tool_name` + `error_code` + contexto → remedio. |
| `GET /v1/predicate-language` | Gramática y funciones admitidas en `observed_context`/predicados. |

Requisitos transversales:
- Respuestas **JSON estructurado y compacto**, con `detail_level=brief|full` y límites de tamaño.
- Cada respuesta incluye `release_id` y `capability_set_version`.
- Resolver siempre IDs a etiquetas legibles por el modelo.

### 4.6 [P1] Puerta de calidad "agent-executable" antes de promover
Añadir a `pipelines/validate_csk.py` y a `promote_staged_candidate` una validación obligatoria para `kind: protocol`:
- Todos los pasos tienen una capacidad (`CAP`) existente.
- `inputs`, `outputs` y `effects` no vacíos donde corresponda.
- `args` validan contra `CAP.input_schema`.
- Todo `acceptance_gate` referencia una métrica del `CAP.output_schema`.
- Existe una variante `fallback` por paso no opcional.
- Hay al menos una **simulación** (dry-run) superada: el plan instanciado pasa `validate_plan` sobre un contexto sintético.
- Rechazar PRT con `distinct_sessions < N` o sin evidencia independiente, salvo marca `experimental`.

### 4.7 [P1] Conocimiento de interpretación y diagnóstico
Para "informar de cualidades o problemas del perfil":
- **Catálogo de métricas** (`MET`) con campos de salida de las herramientas MCP y rangos esperables por contexto.
- **`RUL`/`DIA` ligados a métricas** (CV agrupada vs ajuste, outliers por parche, uniformidad, saturación, validez de bootstrap, `roundtrip_verified`, forma del gamut) con severidad, causa probable y acción.
- **Plantillas de informe** que el agente rellene (resumen, limitaciones, advertencias normativas, siguiente acción).
- Mover las reglas hardcodeadas de `audit_compliance` a `RUL-*` en BD (ver 3.5).

### 4.8 [P1] Cobertura de procedimientos por familia de objetivos
Definir un **catálogo de objetivos** y cubrirlo de forma deliberada, no solo con lo que alguien haya hecho en la GUI:

| Familia | Ejemplos | Estado |
|---|---|---|
| Perfil monocaptura | RAW+carta → DCP/CAL/ICC | Un único PRT sin ejecutabilidad |
| Multicaptura | Luz normal + polarizada, multi-exposición, doble iluminante | **Sin cobertura** |
| Diagnóstico | Uniformidad, saturación, validez de la carta | Parcial en OPR |
| Validación | Independiente, bootstrap, normativa (ISO 19264, FADGI) | Sin PRT |
| Inspección de perfil | Estructura, gamut, render | Sin PRT |
| Recuperación | Carta no detectada, RAW sin metadatos, referencia ausente | Sin cobertura |

Para las familias sin trazas reales, se pueden **escribir protocolos de forma curada** (no mineros) con el mismo contrato 4.2, citando `STD`, `ALG` y `SRC`. Etiquetarlos como `origin: curated` y mantener `experimental` hasta contrastarlos con una ejecución real.

### 4.9 [P2] Descubrimiento semántico
- `kaas_service` usa búsqueda exacta, FTS y trigramas. Para tareas en lenguaje natural ("quiero un perfil con luz polarizada y no polarizada") hace falta que `goal`, sinónimos ES/EN y alias estén en `search` con `kind=protocol` y se vectoricen (`pgvector` ya está en el diseño).
- Cada PRT debe tener `goal.keywords`, `example_requests` (ES/EN) y `when_not_to_use`.
- Indexar también `CAP` y `RUL/DIA` por intención.

### 4.10 [P2] Evaluación continua con agentes
Hay una carpeta `benchmarks/`. Crear en ella una suite de **tareas de agente** con resultado esperado:
1. Pedir perfil CAL desde RAW y carta clásica.
2. Pedir perfil desde multicaptura luz normal y polarizada.
3. Detección de carta fallida y recuperación.
4. Interpretación de un perfil con CV mala.

Métricas: el PRT correcto está en el top-3, el plan es válido, la ejecución llega al artefacto, el informe detecta el problema sembrado y el número de llamadas a Metron. Debe correr en CI al publicar cada release.

---

## 5. Valoración del informe de `camera-calibrations`

| Punto del informe | Valoración |
|---|---|
| Falta de binding MCP en PRT | **Correcto y es la causa principal.** Pero el binding debería vivir en `CAP`, no en `OPR`/`PRT` (3.1). |
| `goal`, `source_kind`, `layout_id` en `knowledge_recommend_protocol` | Correcto. Falta además `output_format`, `capture_setup` y devolver **plan instanciado**. |
| Poblar `acceptance_gates` con umbrales reales | Correcto. Deben referenciar métricas de `CAP.output_schema` y una fuente normativa/científica. |
| Mapa `OPR ↔ MCP` mantenido a mano | Mejor **generarlo** desde `McpCapabilityRegistry` (4.1) y validarlo en CI. Una tabla en un documento se desfasa. |
| Enriquecer `trace_bridge` con `mcp_tool` | Correcto y prioritario, pero también hace falta que el minero **use** los datos que ya existen (sección 2). |
| `mcp_automation` en Playbooks | Útil como complemento de **UI help**, pero secundario. El agente necesita el contrato estructurado, no prosa. |
| Fase 4 de validación E2E | Correcto. Se amplía con la suite del punto 4.10 y debe incluir el caso de multicaptura. |
| **No contemplado en el informe** | Ramas y variantes, agregación multi-sesión, interpretación de resultados, recuperación de errores, trazas de agentes, puerta de ejecutabilidad, motor de reglas hardcodeado, validación de argumentos. |

---

## 6. Hoja de ruta sugerida

1. **Fase A (base).** Extractor `CAP` desde el registry MCP, relación `OPR→CAP`, validación de referencias en `validate_csk.py`. Sin esto nada más es verificable.
2. **Fase B (minero).** `CandidateBuilder` con estados, parámetros, decisiones, warnings y resultados. Regenerar `PRT-000005` con ese pipeline como prueba de concepto.
3. **Fase C (contrato).** Esquema `details_version: 2` del PRT (grafo, `when`, `on_result`, `gates`) y `validate_plan` con validación de esquema de herramienta y orden flexible. Adoptar la puerta `agent-executable`.
4. **Fase D (API).** `procedures/search`, `instantiate`, `next-step`, `capabilities` y `predicate-language`. Actualizar las herramientas `knowledge_*` del MCP de `camera-calibrations`.
5. **Fase E (interpretación).** `MET`/`RUL`/`DIA` ligados a salidas de herramientas, plantillas de informe, migración de reglas hardcodeadas.
6. **Fase F (cobertura y bucle).** Protocolos curados para multicaptura (luz normal/polarizada) y recuperación. Captura de trazas de agente y promoción por evidencia.
7. **Fase G (evaluación).** Suite de benchmarks de agente en CI.

> [!IMPORTANT]
> El primer hito verificable debería ser el caso del usuario: "crear un perfil a partir de una multicaptura con luz normal y polarizada e informar de sus cualidades". Una prueba E2E sobre ese caso fuerza a resolver casi todos los puntos de este documento.

## 7. Límites de este análisis

- No se ha inspeccionado el contenido de `registry/ui_controls/`, `docs/Playbooks/` ni el esquema SQL de `server/migrations`.
- Las secciones 1 a 6 se basan en código y ficheros. La sección 8 se basa en llamadas reales al MCP y a Metron CSK.
- El código de `camera-calibrations/src/camera_calibration/mcp/` solo se ha leído en `knowledge_tools.py`. Las propuestas sobre esquemas de herramientas (`CAP`) asumen que `McpCapabilityRegistry` expone esquemas Pydantic, como indica el informe.
- La traza analizada es una sola sesión, lo que ya es una limitación para extrapolar.

---

## 8. Auditoría en vivo: lo que ve realmente un agente (MCP activo + Metron conectado)

**Método.** Con la aplicación arrancada (MCP en `127.0.0.1:8765`, sesión Metron `jose`/`admin`, canal `production`), se ejecutó como agente el caso objetivo: *crear un perfil desde una multicaptura con luz normal y polarizada e informar de sus problemas*. Se usaron las herramientas `knowledge_*` del MCP y el servidor `knowledge-db-ssr`. Las pruebas fueron solo de lectura.

### 8.1 Resultados por herramienta

| Llamada | Resultado observado | Veredicto |
|---|---|---|
| `knowledge_recommend_protocol(conditions={goal: create_profile, capture_setup: multicapture_polarized, source_kind: RAW})` | Devuelve `PRT-000005` con `applicable: true`, `preconditions: []`, `decision_parameters: {}`, `acceptance_gates: []`. **Ignora las condiciones** y **no devuelve los pasos**. | Crítico. Confirma 3.4: da una recomendación "aplicable" a cualquier contexto. |
| `knowledge_get_entity_context(PRT-000005)` | Sí devuelve `ordered_steps` S01..S08, pero con `inputs/outputs/preconditions/effects` vacíos y `linked_documents: []`. | El agente solo ve los pasos si ya conoce el id. Los pasos no sirven (3.3). |
| `knowledge_search_scientific("perfil multicaptura luz polarizada y no polarizada")` | Primer resultado: `SRC-000105`, una fuente sobre *demosaicing* sin relación (score 0.47). Después aparecen `RUL-000008` (DoLP), `OPR-000005` (fusión MCCTN), `DOC-000043` (deriva por polarización cruzada) y `DOC-000007`. | La información relevante **existe**, pero el ranking no la prioriza y no hay un objeto que la conecte en un procedimiento. |
| `knowledge_get_entity_context(OPR-000005)` (fusión multicaptura) | Enlaza 4 documentos (`DOC-000003`, `-006`, `-007`, `-099`). Su relación `consumes` y `produces` apuntan **ambas a `VAR-000004`**. Es referenciada por `PIP-000001`. | Hay conocimiento real de multicaptura, pero el contrato de datos es incorrecto (entrada = salida) y es `status: draft`. |
| `knowledge_get_document_section(DOC-000007, 6_herramientas_mcp_de_multicaptura)` | Tabla con `multicapture_get_state`, `multicapture_load_project(project_dir, polarization_filter?, ...)` y `multicapture_run_fusion(method_id, ..., inject_into_stage_04)`, con "cuándo usarla". | **Es la información que el agente necesitaba**, pero está en prosa de un playbook de UI, solo se encuentra por búsqueda textual y ningún PRT la referencia. |
| `knowledge_search_scientific("multicapture_run_fusion")` | Devuelve `CAP-000032` (herramienta MCP) con summary correcto. | Existen entidades `CAP` por herramienta. |
| `knowledge_get_entity_context(CAP-000032)` | `details` solo contiene `mcp_stage`, `read_only: false`, `tool_name`. `relations: []`, sin `linked_documents`, `status: draft`. | `CAP` sin esquema de entrada/salida, sin relación con `OPR`/`PRT`/`DOC`/`RUL`. |
| `knowledge_search_scientific("detect_stage_02_target")` | No hay `CAP`. Solo `OPR-000002` y `VAR-000002`. | Desfase: herramienta existente en el MCP sin `CAP`. |
| `knowledge_search_scientific("auto_calibrate_and_generate_profile")` / `export_stage_09_profile` | Sí existen (`CAP-000022`, `CAP-000019`), también `CAP-000020` (manifiesto). | Cobertura parcial. |
| `knowledge_infer_diagnostics(observed_context={})` | Devuelve **las 12 hipótesis `DIA`** sin filtrar. En `DIA-000001..000008`, `competing_causes` es idéntico (`capture_non_uniformity`, `cgats_mismatch`) y `discriminating_check` está en inglés. | Sin contexto no discrimina. Los datos de las 8 primeras parecen copiados, no curados. |
| `knowledge_validate_plan` con un plan mínimo | Falla con HTTP 422: el esquema exige `schema_version`, `plan_id`, `knowledge_release_id`, `protocol_version`, `user_objective`, `compliance_targets`, `deterministic_seed` y, por paso, `operation_version`, **`capability_id` (`CAP-*`)**, `parameters` y `rationale_evidence_ids`. `app_id` está prohibido. | El agente no puede conocer ese esquema desde el MCP. El mensaje de error lo revela, pero la herramienta no lo documenta. Además exige `capability_id` mientras ningún paso de `PRT-000005` lo tiene. |
| `knowledge_get_ui_help(panel_id="multicapture")` | `KNOWLEDGE_NOT_FOUND`: `UI control camera_calibration/multicapture/multicapture`. | Los ids de panel (`01_roi`, `05_models`…) no se pueden descubrir y la herramienta pide `control_id` igual al `panel_id` si se omite `widget_name`. |
| `RUL-000008` (DoLP > 1) vía `knowledge_get_entity_context` | `exposure_note: server_side_eval_only`; predicado y umbral ocultos. Solo se enlaza desde `DIA-000007`. | El agente no puede evaluar esa regla: ninguna herramienta evalúa una `RUL` suelta, solo `audit_compliance` con un `STD`. |
| `knowledge_auth_status` | `allowed_visibilities: ["public"]`, `default_channel: production`. Las entidades devueltas son `visibility: licensed`. | Hay que confirmar que `licensed` es accesible con ese permiso (lo está siendo) o corregir la semántica del campo. |
| `search_scientific_knowledge` (servidor `knowledge-db-ssr`, vía otro cliente) | `release_id: 73a49f1_staging`, `channel: staging`, `mode: trigram_fallback`, 1,9 s de latencia, y devuelve `DOC-000074` con `document_status: draft`. | Dos accesos a la misma base dan canales/releases distintos. El modo `trigram_fallback` indica que la búsqueda FTS no resolvió la consulta. |

### 8.2 Lado MCP de `camera-calibration`

| Hallazgo | Detalle | Impacto |
|---|---|---|
| **Las instrucciones del servidor no mencionan todo** | `instructions.md` lista cinco herramientas `knowledge_*` y omite `knowledge_recommend_protocol`, `knowledge_validate_plan`, `knowledge_infer_diagnostics` y `knowledge_audit_compliance`. | El agente no sabe que existen o cuándo usarlas. |
| **Las instrucciones contradicen el informe** | Dicen que las Etapas 01–04 las inicia el usuario manualmente. `get_session_overview` devuelve `manual_gates` con `autonomous_pipeline_unlocked: false` y `pending_user_steps` (cargar RAW, 4 esquinas, CGATS, muestreo). | El informe afirma que se eliminaron esos bloqueos. La aplicación en ejecución los mantiene. Un protocolo de Metron que asuma autonomía total fallaría. **Es necesario saber si el MCP en uso es la versión nueva.** |
| **Estado de sesión útil pero no enlazado con Metron** | `get_session_overview` ya expone `workflow_mode`, `reference_loaded`, `measurements_sampled`, `prepared_dataset_id`, `fitted_models`, `validated_models`, `exported_profiles`, `statuses` por etapa y `guardrail_notes`. | Es la base natural para el `observed_context` y para predicados de precondición. Hoy el agente tiene que traducirlo manualmente. |
| **Metron no se usa para decidir** | `knowledge_recommend_protocol` acepta `conditions` libres. Ninguna descripción indica qué claves entiende. | Un agente inventa claves (`goal`, `capture_setup`) que el servidor ignora silenciosamente. |
| **Regla de privacidad vs. trazabilidad** | `instructions.md` prohíbe mostrar ids `DOC/OPR/CAP…` al usuario. | Correcto para UX. Implica que las respuestas de Metron deben contener **texto explicativo legible** además de ids, porque el agente necesita citar la fuente sin nombrarla. |

### 8.3 Lo que sí funciona (a conservar)

- La conexión y la autenticación (`knowledge_auth_status`) son estables, con caducidad informada.
- La búsqueda por nombre exacto de herramienta (`multicapture_run_fusion`) encuentra el `CAP` y la sección de playbook en un solo paso.
- Existe conocimiento sustantivo de dominio: `DIA-000007` (deriva por polarización cruzada), `RUL-000008` (límites de DoLP), `DOC-000043` (fuente), `DOC-000006` (catálogo MCCTN MC01..MC12), `DOC-000099` (ATBD-02). Falta conectarlo con un procedimiento.
- `PIP-000001` ya modela el pipeline completo con 13 etapas (incluye `04b`, `08b`, `08c`, `12`) y enlaza `OPR-000001..000013`. Es un esqueleto mucho más útil que `PRT-000005` como base de un PRT curado.
- El MCP añade `guardrail_notes` (convenio fila/columna, nivel de evidencia) en cada respuesta, y esto es lo que debe aprovecharse para las reglas de interpretación.

### 8.4 Cambios sobre el análisis previo

1. **Corregido:** la capa `CAP` no está vacía. Existen `CAP-*` para parte de las herramientas, con `tool_name`, `mcp_stage` y `read_only`. Lo que falta es el **esquema**, las **relaciones** y la **sincronización**, no la creación desde cero (sección 4.1 ya actualizada).
2. **Más grave de lo previsto:** `recommend_protocol` no solo carece de `goal`. Ignora por completo las condiciones y devuelve `applicable: true` para un protocolo sin precondiciones. Con un solo PRT, esto parece correcto y no lo es.
3. **Confirmado:** el conocimiento necesario para el caso multicaptura polarizada **existe disperso** (`OPR-000005`, `CAP-000030..32`, `DOC-000006/007/043/099`, `RUL-000008`, `DIA-000007`), sin un procedimiento que lo una. La tarea inmediata es **curar un PRT** que lo agrupe, antes que minar más trazas.
4. **Nuevo:** el contrato `ExecutionPlan` exige `capability_id`. Es decir, el diseño de Metron **ya preveía** el vínculo PRT → CAP → herramienta. El hueco está en el contenido (PRT sin `capability_id`), no en el diseño. Esto refuerza la propuesta 4.1/4.2.

### 8.5 Acciones adicionales derivadas de la auditoría

| Prioridad | Acción |
|---|---|
| P0 | `recommend_protocol` debe **filtrar y puntuar** por `goal`/contexto y devolver `ordered_steps` y `why_matched`/`missing_context`. Debe rechazar claves de `conditions` desconocidas (devolver `unknown_condition_keys`), en lugar de ignorarlas. |
| P0 | Publicar en la descripción de cada herramienta `knowledge_*` el **esquema de entrada** (para `validate_plan`, el `ExecutionPlan` completo con un ejemplo) y un **vocabulario cerrado** de claves de contexto. |
| P0 | Completar `CAP-*` desde el registro MCP (esquemas, `consumes/produces`, `implements → OPR`, `documented_by → DOC`) y añadir las faltantes (`detect_stage_02_target`, `confirm_stage_02_target`, `update_stage_01_metadata`, `run_stage_05_uniformity`, etc.). Validar en CI que todo tool del MCP tiene `CAP` y viceversa. |
| P0 | Curar un PRT inicial para "perfil con multicaptura luz normal + polarizada" sobre `PIP-000001` + `OPR-000005` + `CAP-000030..32` + `RUL-000008` + `DIA-000007`, con pasos, parámetros de `multicapture_load_project(polarization_filter=…)` y puertas de aceptación. |
| P1 | Actualizar `instructions.md` del MCP para listar **todas** las herramientas `knowledge_*`, con el flujo recomendado: `get_session_overview` → `recommend_protocol` → `validate_plan` → ejecutar → `audit_compliance`/`infer_diagnostics`. |
| P1 | Aclarar o unificar la política de gates manuales (Etapas 01–04). Que Metron exprese la precondición `manual_gates.stages_01_02_initiated == true` como predicado de paso, de modo que el agente sepa cuándo pedir al usuario que actúe. |
| P1 | `infer_diagnostics`: filtrar por `observed_context` y devolver `matched_terms`/`score`. Corregir `competing_causes` duplicados de `DIA-000001..008` y traducir `discriminating_check`. |
| P1 | Corregir `OPR-000005` (consumes/produces con el mismo `VAR`) y revisar todas las `OPR` con la misma incoherencia (por ejemplo `consumes` y `produces` idénticos). |
| P1 | Herramienta para **evaluar una `RUL`/`STD` concreta** con métricas medidas (hoy solo existe la vía `audit_compliance`), manteniendo el predicado oculto si es `server_side_eval_only`: el agente envía métricas y recibe estado + acción. |
| P2 | `knowledge_get_ui_help`: permitir listar paneles/controles (`list_panels`) y aceptar solo `panel_id`. |
| P2 | Unificar canal/release entre clientes (`production` vs `73a49f1_staging`). Devolver `release_id` y `channel` siempre. Investigar por qué la búsqueda cae a `trigram_fallback` y bajar la latencia. |
| P2 | Priorizar en el ranking `kind` según la intención: consultas de tarea → `PRT`/`CAP`/`DOC` operativo; evitar que una `SRC` sin destilar encabece resultados (`SRC-000105`, marcada "destilación pendiente"). |

> [!IMPORTANT]
> Con el estado actual, un agente que pregunte por el caso de multicaptura polarizada recibe una recomendación incorrecta (`PRT-000005`, `applicable: true`) y tendría que reconstruir el procedimiento uniendo a mano seis entidades que Metron ya contiene. El primer entregable de mayor valor es el PRT curado de 8.5 junto con el filtrado real en `recommend_protocol`.

---

## 9. Auditoría de arquitectura y esquema PostgreSQL (visión neuro-simbólica)

**Fuentes.**
- El dump `dump-metron_csk-202612120217.sql` es en realidad un volcado binario `pg_dump` en formato *custom* (cabecera `PGDMP`, 8 MB). `pg_restore` no está instalado en esta máquina. Se extrajo el DDL de la tabla de contenidos del propio fichero.
- El DDL del dump **coincide exactamente** con `server/migrations/001_init_metron_csk.sql` y `002_api_users.sql`: no hay deriva entre el repo y la base desplegada.
- No se han inspeccionado los **datos** del dump, porque van comprimidos y requieren `pg_restore`. Por tanto, los contenidos (por ejemplo si `embedding` está poblado) siguen sin verificar.
- Además se ha leído `server/kaas_service.py`, `server/auth.py` y `server/migrate.py`.

### 9.1 Mapa del esquema actual

| Esquema | Tablas | Contenido |
|---|---|---|
| `csk_registry` | `releases`, `release_pointers`, `entities`, `entity_relations`, `ui_controls` | Versionado por *release*, entidades con `payload JSONB`, grafo de relaciones |
| `csk_docs` | `documents`, `document_chunks` (con `vector(384)`), `document_entity_link` | Texto, chunks anclados, enlace documento ↔ entidad |
| `csk_provenance` | `validated_plans`, `run_records` | Planes validados y veredictos de cumplimiento |
| `csk_commercial` | `product_entitlements`, `kaas_audit_log`, `api_users` | Módulos licenciados, auditoría, usuarios |

El modelo es el de un **repositorio documental versionado con un grafo ligero**. Para un KaaS neuro-simbólico, falta la parte simbólica. La lógica (predicados, pasos, reglas, umbrales) vive dentro de `payload JSONB` y de funciones Python, no en el esquema.

### 9.2 Fallos graves

#### G1. La evaluación de reglas falla "abierta" (fail-open)
- `evaluate_three_state_predicate` captura **cualquier excepción** y devuelve `"unknown"`. Un predicado mal escrito, con un operador no soportado o con una variable con otro nombre es indistinguible de "falta contexto".
- El evaluador solo admite `Constant`, `Name`, `BinOp` aritmético, `Compare` y `BoolOp`. **No soporta** `not`, `in`, acceso a atributos (`result.detected_count`), subíndices, llamadas ni listas. Predicados naturales como `source_kind in ['RAW','TIFF']` o `not saturated` devuelven `unknown` silenciosamente.
- En `validate_plan` y `recommend_protocol`, `unknown` produce solo un `warning` o ni siquiera eso: `recommend_protocol` solo bloquea con `false` (`blocked = True` solo si `state == "false"`).
- En `audit_compliance` el veredicto es `PASS` si `failures` está vacío. Si **todas** las reglas evalúan a `unknown` por falta de métricas, el resultado es **`PASS`**. Un informe de conformidad normativa puede salir aprobado sin haber evaluado nada.
- `_apply_effect_assignment` solo entiende `variable == literal`.

Consecuencia: es lo contrario de lo que se espera de un motor simbólico. Un sistema de reglas para operar aplicaciones debe distinguir `true`, `false`, `unknown` y **`error`**, y un `unknown` en una regla de seguridad debe ser **bloqueante por defecto** (fail-closed).

#### G2. El esquema no impide servir conocimiento no validado
- `entities` tiene `status` pero ninguna consulta de servicio lo filtra. `recommend_protocol`, `csk_search` y `infer_diagnostics` sirven entidades `draft` en `production` (se observó `OPR-000005` y `CAP-000032` en `draft`).
- **`visibility` y `review` no son columnas.** Viven solo en `payload`. El servidor devuelve `allowed_visibilities: ["public"]` en el estado de autenticación, pero la visibilidad de las entidades (`licensed`) no se filtra por SQL en ningún sitio. Es un control de acceso declarado y no aplicado.
- Nada en la base garantiza que un `PRT` referencie `OPR/CAP` existentes: `entity_relations` no tiene claves foráneas hacia `entities`.

#### G3. Integridad referencial casi inexistente
- `entity_relations.src_entity_id` y `dst_entity_id` **sin FK** a `entities`. Se pueden almacenar enlaces colgantes.
- `document_entity_link.entity_id` y `.document_id` sin FK.
- `ui_controls.target_entity_ids TEXT[]` es un array sin integridad.
- `entities.entity_version` existe, pero la PK es `(release_id, entity_id)`: **solo una versión por entidad y release**. Las relaciones llevan `target_version` en el YAML, pero la tabla `entity_relations` lo descarta.
- No hay `CHECK` sobre `entity_kind`, `status`, `kaas_exposure`, `ip_clearance`, `link_role`, `relation_type`. Valores libres.
- No hay validación del `payload` contra `entity.schema.json` en la base (solo antes de publicar, fuera del control de la base).

#### G4. Procedencia y auditoría mutables y sin identidad de usuario
- `validated_plans` usa `plan_hash` como PK y hace `ON CONFLICT (plan_hash) DO UPDATE SET valid, verdict_json`. **No actualiza `release_id`**. Si el mismo plan se valida contra otra release, el veredicto cambia y la columna `release_id` queda con la versión antigua: veredicto y release inconsistentes. Además el historial se pierde.
- El hash del plan no incluye `release_id` ni el estado del `PRT` en ese momento.
- `run_records.validated_plan_hash` es **nullable** y `audit_compliance` acepta `validated_plan_hash=None`: puede registrarse cumplimiento sin plan validado previo. No existe una cadena obligatoria plan → ejecución → auditoría.
- `kaas_audit_log` y `run_records` guardan `client_id` (`internal_dev` compartido por todos), **no el usuario**. `AuthContext.subject` existe y no se persiste. `kaas_audit_log` no tiene índices, ni partición ni retención, y crece con cada lectura (`_log_access` hace un `INSERT` en cada consulta, incluidas las de lectura).
- Nada impide `UPDATE`/`DELETE` sobre `run_records` o `kaas_audit_log` (sin triggers ni permisos de solo-inserción).

#### G5. Seguridad aplicada solo en la capa de aplicación
- No hay *Row Level Security*. La exposición (`server_side_eval_only`, `bounded_snippet_and_citations`) se aplica en funciones Python (`_apply_entity_exposure`, `_apply_doc_exposure`). Cualquier consulta nueva que olvide llamar a esas funciones filtra contenido propietario.
- Hay un **único cliente** `internal_dev` con todos los módulos, y todos los usuarios apuntan a él. La prueba comercial (`product_modules`) no se puede probar con otros perfiles.
- `_apply_entity_exposure` para `server_side_eval_only` descarta `details` por completo, incluidos `ordered_steps`, `acceptance_gates` y `predicate` de reglas, pero **el agente no tiene ninguna herramienta que evalúe esas reglas** salvo `audit_compliance` con un `STD`. En la práctica, las `RUL` ocultas son inertes para el agente fuera de ese flujo.
- Token JWT HS256 con secreto simétrico compartido; `role` (`reader/editor/admin`) está en el token, pero en el código revisado no se ve ningún control por rol en los endpoints de conocimiento. No se revisó `app.py` en profundidad.

#### G6. La búsqueda tiene un defecto que degrada el español
- `csk_search` tokeniza con `re.findall(r"[a-zA-Z0-9_]+")`. Las letras acentuadas y la `ñ` **parten** las palabras: "calibración" produce `calibraci`, y "polarización" produce `polarizaci`. Esos tokens se usan en `to_tsquery('simple', 'a | b | ...')`, con **OR** entre todos los términos: recall muy alto y precisión baja.
- Es coherente con lo observado: una consulta sobre multicaptura polarizada devolvió en primer lugar una fuente sobre *demosaicing*.
- No hay extensión `unaccent`, ni diccionario sinónimo, ni normalización de acentos en los índices `simple` y `trgm`.
- Existe `embedding vector(384)` en `document_chunks`, pero: **no hay índice vectorial** (ni HNSW ni IVFFlat), **`csk_search` no lo usa**, y las entidades (`entities`) **no tienen embedding**. La parte "semántica" del diseño (`AGENTS.md` §5) no está implementada en el servidor.
- `document_chunks` no tiene `language` ni FTS en inglés, aunque `documents.language` existe y el servidor `knowledge-db-ssr` devuelve chunks por idioma.
- La puntuación suma magnitudes no comparables (`ts_rank` × 3, `similarity`, bonus por tipo), sin normalizar.

#### G7. El `PRT` se recupera filtrando en Python
`recommend_protocol` descarga **todos** los protocolos de la release y filtra por `application_bindings` en memoria. No hay columna `app_id` ni índice sobre `payload`. Hoy son pocos; no escala ni permite consultar por objetivo, formato, tipo de captura o capacidad.

#### G8. Dos backends de conocimiento distintos en uso
Las respuestas de `search_scientific_knowledge` (servidor MCP `knowledge-db-ssr`) devuelven campos que **no existen en este esquema** (`revision`, `ordinal`, `regconfig_hint`, `document_status`, `mode: trigram_fallback`) y `release_id: 73a49f1_staging`. Los `chunk_id` también difieren de los de Metron (`DOC-000074:es:1:005` frente a `DOC-000007:es:7#ancla`).
- Parece el **repositorio legado `knowledge-db`**, cuya reutilización `AGENTS.md` §1 prohíbe.
- Si es así, un agente con ambos MCP activos mezclará fuentes con distinto nivel de verificación. Hay que confirmar qué servidor es y desactivarlo o aislarlo.

### 9.3 Lo que le falta al esquema para ser neuro-simbólico

La parte neuronal (búsqueda semántica, redacción) y la simbólica (reglas, planes, verificación) necesitan estructuras explícitas. Hoy faltan estas:

| Componente neuro-simbólico | Estado | Necesidad |
|---|---|---|
| **Ontología de variables de estado** (`facts`: `raw_loaded`, `target_geometry_confirmed`, `reference_loaded`…) | No existe. Los predicados usan nombres libres. | Catálogo tipado de variables con tipo, unidades, dominio y relación con la salida de cada herramienta. Sin esto, `unknown` por nombre equivocado es indetectable (G1). |
| **Reglas como datos** (condición, acción, severidad, fuente) | En `payload` JSON y parte en Python (`audit_compliance`). | Tablas de reglas con predicado en AST JSON (no cadena), versión, estado de revisión y referencia normativa. |
| **Capacidades con contrato** (herramientas MCP) | `CAP` sin esquema. | Tabla de capacidades con esquema de entrada/salida, precondiciones, efectos, errores. |
| **Protocolos normalizados** (pasos, ramas, condiciones) | `ordered_steps` dentro de `payload`. | Tablas `protocol_steps`, `step_edges`, con FK a capacidades y variables. |
| **Memoria de trabajo de sesión** (hechos observados por el agente) | No existe. `observed_context` viaja en cada petición. | Sesión de razonamiento con hechos acumulados, para evaluar reglas sobre el estado real. |
| **Registro de disparo de reglas y explicación** | Solo `rule_evaluations` en un JSON. | Trazas de derivación: qué hechos activaron qué regla y qué conclusión. |
| **Ejecución del plan** (paso a paso, resultado, error) | Solo plan validado y veredicto final. | `plan_runs` y `step_runs` con resultados de herramienta y verificación posterior. |
| **Retroalimentación / aprendizaje** | Ninguna. | Resultados enlazados a PRT para medir éxito y alimentar el minero. |
| **Búsqueda híbrida real** | FTS + trigram (con defecto). | FTS con `unaccent`, embeddings en entidades y chunks, índice HNSW, fusión de rankings (RRF). |

### 9.4 Propuesta de modelo de datos (borrador)

El objetivo es mantener `entities`/`documents` como capa de conocimiento descriptivo y añadir una **capa simbólica tipada**, publicada en cada release junto con el resto.

```sql
-- Ontología de estado (vocabulario cerrado que usan predicados, efectos y métricas)
CREATE TABLE csk_logic.state_variables (
  release_id text, var_name text, value_type text CHECK (value_type IN ('bool','int','float','enum','string','path')),
  enum_values text[], unit text, domain jsonb, produced_by text[],   -- CAP ids
  description_es text, description_en text,
  PRIMARY KEY (release_id, var_name));

-- Contrato de capacidad (herramienta MCP) generado desde el registro MCP
CREATE TABLE csk_logic.capabilities (
  release_id text, capability_id text, app_id text, tool_name text, app_version_range text,
  input_schema jsonb NOT NULL, output_schema jsonb NOT NULL,
  side_effects text[], idempotent boolean, requires_user_gate text,
  PRIMARY KEY (release_id, capability_id),
  FOREIGN KEY (release_id, capability_id) REFERENCES csk_registry.entities(release_id, entity_id));

CREATE TABLE csk_logic.capability_conditions (   -- precondiciones/efectos
  release_id text, capability_id text, kind text CHECK (kind IN ('pre','post','effect','error')),
  predicate jsonb NOT NULL,        -- AST JSON validado, no texto libre
  message_es text, remedy text);

-- Reglas tipadas
CREATE TABLE csk_logic.rules (
  release_id text, rule_id text, scope text, predicate jsonb NOT NULL,
  on_true text, on_false text, on_unknown text NOT NULL DEFAULT 'block',   -- fail-closed explícito
  severity text CHECK (severity IN ('info','warn','error','block')),
  standard_id text, source_ref text, status text,
  PRIMARY KEY (release_id, rule_id));

-- Protocolos normalizados
CREATE TABLE csk_logic.protocols (
  release_id text, protocol_id text, app_id text, goal text, goal_keywords text[],
  applicability jsonb, status text, origin text CHECK (origin IN ('mined','curated','agent_validated')),
  PRIMARY KEY (release_id, protocol_id));
CREATE TABLE csk_logic.protocol_steps (
  release_id text, protocol_id text, step_id text, intent text,
  capability_id text, default_args jsonb, guard jsonb, optional boolean,
  acceptance jsonb, on_fail jsonb,
  PRIMARY KEY (release_id, protocol_id, step_id));
CREATE TABLE csk_logic.protocol_edges (release_id text, protocol_id text, src_step text, dst_step text, condition jsonb);

-- Runtime del agente (append-only)
CREATE TABLE csk_runtime.sessions (session_id uuid PRIMARY KEY, user_id uuid, client_id text, release_id text, app_id text, started_at timestamptz);
CREATE TABLE csk_runtime.facts (session_id uuid, seq bigserial, var_name text, value jsonb, source text, observed_at timestamptz);
CREATE TABLE csk_runtime.rule_firings (session_id uuid, seq bigserial, rule_id text, state text CHECK (state IN ('true','false','unknown','error')), inputs jsonb, conclusion text);
CREATE TABLE csk_runtime.plan_runs (run_id uuid PRIMARY KEY, session_id uuid, plan_hash text, protocol_id text, status text, outcome jsonb);
CREATE TABLE csk_runtime.step_runs (run_id uuid, step_id text, capability_id text, args jsonb, result jsonb, state_after jsonb, verdict text);
```

Requisitos asociados a este modelo:
- **Predicados en AST JSON** (operadores de un conjunto cerrado: `and, or, not, eq, ne, lt, le, gt, ge, in, exists, between, path`). Un único evaluador versionado y probado, con resultado de cuatro valores (`true/false/unknown/error`).
- **Validación en tiempo de publicación**: cada variable del predicado debe existir en `state_variables`, cada capacidad en `capabilities`, y cada paso en un protocolo debe ser alcanzable. Se pueden validar con `CHECK`, FK y un chequeo posterior en `validate_csk.py`.
- **Tablas de runtime con `INSERT` únicamente** (permisos o trigger de bloqueo de `UPDATE/DELETE`), con `user_id` obligatorio.
- **RLS** por `client_id`/`product_modules`/`visibility`, de forma que las exposiciones no dependan de recordar llamar a una función.
- `status` y `review` como columnas: el servicio de producción solo ve `status IN ('reviewed','published')`.

### 9.5 Cambios inmediatos y baratos (sin rediseño)

| Prioridad | Cambio | Esfuerzo |
|---|---|---|
| P0 | **Fail-closed**: `evaluate_three_state_predicate` devuelve `error` ante excepción; `audit_compliance` devuelve `INCONCLUSIVE` (no `PASS`) si alguna regla requerida es `unknown`/`error`; `recommend_protocol` marca `applicable: "unknown"` cuando hay precondiciones sin evaluar. | Bajo |
| P0 | Ampliar el evaluador: `not`, `in`, `is None`, atributos/rutas, listas. Añadir pruebas con la gramática. Exponerla en un endpoint. | Bajo |
| P0 | Filtrar por `status` y publicar columnas `visibility`, `review_status`, `app_ids` en `entities`. | Bajo |
| P0 | Corregir el tokenizador de `csk_search` (Unicode, `unaccent`) y usar AND/frases con respaldo OR. | Bajo |
| P0 | `validated_plans`: incluir `release_id` en la clave, no sobrescribir, guardar `user_id`. `run_records.validated_plan_hash` `NOT NULL`. | Bajo |
| P1 | Añadir FK `(release_id, src_entity_id)` → `entities` en `entity_relations` y `document_entity_link`; `CHECK` en los enums. Mantener múltiples versiones o eliminar la columna `entity_version`. | Medio |
| P1 | Persistir `user_id` en `kaas_audit_log`/`run_records`; índices y partición mensual; revocar `UPDATE/DELETE`. | Medio |
| P1 | Crear un cliente por producto/usuario en `product_entitlements` y pruebas de acceso por módulo. | Bajo |
| P1 | Poblar `embedding` también para `entities`, crear índice HNSW y fusión por RRF con el FTS. Medir con la suite de benchmarks. | Medio |
| P1 | Verificar si `knowledge-db-ssr` es el repositorio legado y apartarlo del agente. | Bajo |
| P2 | Tablas `csk_logic.*` y `csk_runtime.*` (9.4) con el publicador generando las filas desde YAML. | Alto |
| P2 | RLS en `entities`, `documents`, `document_chunks`. | Medio |

### 9.6 Cómo se opera una aplicación con lógica (flujo objetivo)

```mermaid
flowchart LR
  A[Agente: objetivo en lenguaje natural] --> B[search + goal: protocolo candidato]
  B --> C[instantiate: plan con capacidades y args]
  C --> D[validate: reglas tipadas, estado y contratos]
  D -->|true| E[ejecutar herramienta MCP]
  D -->|false o unknown| F[pedir dato al usuario o replantear]
  E --> G[hechos observados al fact store]
  G --> H[evaluar reglas y aceptación]
  H -->|cumple| I[siguiente paso]
  H -->|falla| J[diagnóstico DIA y remedio]
  I --> K[informe estructurado y traza de derivación]
```

- **Lo neuronal** (el agente) interpreta la intención, elige y redacta. No decide umbrales ni cumplimiento.
- **Lo simbólico** (Metron) decide qué es aplicable, qué falta, qué se cumple y por qué, con una explicación reproducible.
- **El bucle de hechos** es lo que hoy no existe: cada resultado de herramienta vuelve a Metron como `facts` y las reglas se evalúan sobre ellos.

> [!IMPORTANT]
> Antes de ampliar el conocimiento hay que arreglar el motor: con el comportamiento actual (G1), un `PASS` o una recomendación `applicable: true` no demuestra que se haya evaluado ninguna regla. Esto debe corregirse primero, porque invalida la premisa de un sistema basado en reglas.

### 9.7 Verificaciones pendientes (requieren acceso a datos o al servidor)

1. Restaurar el dump en un PostgreSQL 17 local (`pg_restore -l` y `pg_restore --data-only`) para comprobar: número de entidades por `kind` y `status`, filas con `embedding` no nulo, relaciones colgantes, duplicados de `release_id`, tamaño de `kaas_audit_log`.
2. Ejecutar `EXPLAIN ANALYZE` de `csk_search` para explicar la latencia de ~1,9 s medida por el otro servidor.
3. Confirmar el control de acceso por `role` en `server/app.py`.
