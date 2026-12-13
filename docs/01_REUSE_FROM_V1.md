# Inventario de reutilización desde `metron-csk` (v1)

> Documento de trabajo (castellano). v1 es referencia **congelada y de solo lectura**. Toda reutilización pasa por scripts `scripts/import_v1_*.py` que escriben en `staging/` con `provenance.legacy`, y por los validadores de v2. No se copian ficheros a mano.

## 1. Política

| Decisión | Significado |
|---|---|
| **Importar** | Los datos se leen de v1 mediante script y entran en `staging/` en formato v2. Se conserva el identificador de origen |
| **Regenerar** | v1 es solo referencia; el contenido se produce de nuevo desde la fuente de verdad (código, manifiesto o fuente original) |
| **Inspirar** | Se estudia el diseño o el código y se reescribe |
| **Descartar** | No pasa a v2 |

Prohibido siempre: reutilizar contenido del repositorio legado `knowledge-db` y de `camera-calibrations/research/src_examples/`. No se almacenan PDF.

## 2. Inventario (cifras medidas en v1 el 2026-12-12)

### 2.1 Datos de conocimiento

| Activo en v1 | Cantidad | Decisión | Cómo y cuándo |
|---|---|---|---|
| `apps_and_sources.yaml`: colecciones de Zotero (16 claves y dominios), marcadores de gobernanza (`csk:corpus`, `csk:SRC-`), mapa de repositorios *upstream* | 1 fichero | **Importar** (adaptado) | M4. Se conservan colecciones y dominios; se elimina la sección `distillation_runtime` (modelos antiguos) |
| Entidades `SRC` | 151 | **Importar** identidad y metadatos bibliográficos | M2/M4. Se **conservan los ids `SRC-xxxxxx`** porque están en las etiquetas de Zotero. Se descarta todo el contenido destilado asociado |
| `bibliography_corpus/` (manifiesto del corpus, auditoría de faltantes, cola de curación de Zotero, hallazgos de revisión) | 5 ficheros | **Importar** como datos | M4: base para elegir el conjunto de oro y priorizar la redestilación |
| Documentos L4 (destilaciones en castellano) | parte de 184 documentos | **Descartar y redestilar** | M4 con el pipeline del diseño §18 |
| Documentos L3 (ATBD canónicos: ISO 19264-1, FADGI, Metamorfoze, ATBD-02 multicaptura…) | por contar | **Inspirar → traducir y revisar** | M5. Traducción asistida al inglés con revisión humana; el original en castellano queda como traducción `human` |
| Documentos L2 (playbooks de panel, árboles de decisión) | por contar | **Inspirar** | M5. Fuente de recetas y de descripciones de herramientas; no se publican tal cual |
| `ALG`, `IMP` | 116 y 116 | **Regenerar** | M3. Desde `core/algorithm_catalog.py` y el manifiesto. Se usan los ids y descripciones de v1 como referencia de cobertura |
| `MET` | 141 | **Regenerar / inspirar** | M3/M5. Métricas con relación a campos de salida de herramientas |
| `VAR` (15), `TRF` (6), `VAL` (28), `PIP` (1) | 50 | **Regenerar / inspirar** | M3. `VAR` pasa a ser vocabulario lógico; `PIP-000001` sirve de esqueleto del método de perfil completo |
| `CAP` | 59 | **Regenerar** | M3. Desde el manifiesto; sin copiar (mezcla herramientas de `camera_calibration` e `imageqa` y están desfasadas) |
| `RUL` (12), `DIA` (12), `STD` (3) | 27 | **Inspirar → reescribir tipado** | M5. Contenido útil (p. ej. límites de DoLP, plegamiento Jacobiano, deriva por polarización). **Defecto conocido:** `competing_causes` copiados en `DIA-000001..008` |
| `OPR` | 25 | **Inspirar** | M7. Su correspondencia operación ↔ etapa sirve de semilla para mapear trazas a capacidades. No se publican |
| `PRT` (1), `EXP` (1), `EVD` (1) | 3 | **Descartar** | Sustituidos por `MTH`, `EXP`, `EVD` nuevos |
| `ui_controls` | 18 | **Inspirar** | M6+. Mapa `control ↔ capacidad` para dirigir al usuario en pasos con intervención manual |

### 2.2 Esquemas y contratos

| Activo | Decisión | Nota |
|---|---|---|
| `registry/schemas/entity.schema.json`, `document-frontmatter.schema.json`, `ui-control.schema.json`, `run-provenance.schema.json` | **Inspirar** | Se rediseñan con idioma canónico, estado de traducción, `exposure`, `canonical_lang` |
| `server/schemas/execution-plan.schema.json` | **Inspirar** | Valioso: ya exige `capability_id`, `operation_version`, evidencias y semilla determinista. Base del esquema de plan de v2 |
| `registry/templates/TPL_L4_paper_distillation.md` | **Inspirar** | Lista de secciones y anclas aprovechada en el render del DR (diseño §18.7). Ya no es plantilla de redacción |
| `server/migrations/001…002` | **Inspirar** | Referencia de qué se publicaba. El esquema v2 es nuevo |

### 2.3 Código

| Activo | Decisión | Dónde se aprovecha |
|---|---|---|
| `metron_mining/` (ingestión canónica, saneado, puerta de calidad, reconstrucción, descubrimiento de proceso, decisiones, resultados, persistencia DuckDB, validación) y sus pruebas `test_mining_*` | **Inspirar y portar con rediseño** | M7. Mantener la separación por módulos; sustituir el contrato de salida (PKIR) por el de candidato ejecutable |
| `pipelines/extract_l1_catalog.py`, `extract_l1_contracts.py` | **Inspirar** | M3 (extractores de catálogo) |
| `pipelines/openrouter_distiller.py`: `verify_anchor_quotes`, `_chunk_pages_by_budget`, `trim_trailing_reference_pages`, `call_openrouter_chat` | **Portar piezas** | M4: base de la Puerta 1, el particionado y el cliente (con salida estricta y registro de ejecución) |
| `pipelines/lmstudio_distiller.py` | **Inspirar** | M4: ruta local para documentos restringidos |
| `pipelines/build_pdf_page_cache.py` y resolución de PDF desde Zotero | **Portar** | M4 (P0) |
| `pipelines/validate_csk.py` | **Inspirar** | M2: validador de release; ampliar con las comprobaciones del diseño §11.5 |
| `server/kaas_service.py` (evaluador de predicados, búsqueda, validación de planes, auditoría) | **Descartar** (solo estudiar los defectos) | Los defectos documentados (fail-open, tokenizador ASCII, `PASS` con todo `unknown`) son los casos de regresión de M1 y M6 |
| `server/auth.py` (hash `scrypt`, JWT) | **Inspirar** | M6: se mejora con identidad de usuario, rotación de claves y roles aplicados |
| `server/migrate.py` | **Inspirar** | M2: runner de migraciones |
| `studio/` (aplicación PySide6 de curación) y pruebas `test_studio_*` | **Aparcar** | Decisión D5: CLI y ficheros primero |
| `benchmarks/csk_benchmark_suite.yaml` | **Inspirar** | M8: semilla de la suite de agente |

### 2.4 Trazas y datos externos

| Activo | Decisión | Uso |
|---|---|---|
| Traza de ejemplo de `camera_calibration` (sesión de 76 eventos, 8 operaciones, estados, decisiones, resultados) | **Importar como fixture saneado** | M1 (hechos y estados reales), M3 (vocabulario), M7 (regresión del minero) |
| `operations_catalog.json` de la traza | **Inspirar** | M3/M7: correspondencia operación ↔ capacidad |
| Instrucciones y herramientas del MCP de `camera-calibrations` | **Fuente de verdad** | M3: el manifiesto se extrae de aquí |

### 2.5 Documentación de v1

`MASTER_PLAN.md`, `ideas.md`, `metron_studio.md`, `docs/` y los análisis de esta sesión se conservan como **material de lectura**. Las decisiones vigentes están en `AGENTS.md`, `docs/design/` y los ADR de este repositorio.

## 3. Scripts de importación a crear (backlog)

| Script | Hito | Salida en `staging/` |
|---|---|---|
| `import_v1_sources.py` | M4 | Entidades `SRC` (identidad, metadatos, claves de Zotero, colecciones) |
| `import_v1_corpus_manifest.py` | M4 | Lista priorizada de redestilación y candidatos del conjunto de oro |
| `import_v1_seed_rules.py` | M5 | Borradores de `RUL/DIA/STD` con `provenance.legacy` y estado `draft` |
| `import_v1_playbooks.py` | M5 | Borradores en inglés (traducción asistida) de L2/L3 con `canonical_lang` explícito |
| `import_v1_trace_fixture.py` | M1/M7 | Fixture saneado de la traza de ejemplo |
| `report_v1_inventory.py` | M0 | Recuento por tipo, capa y estado (completa los “por contar” de arriba) |

Cada script: solo lectura sobre v1, idempotente, con informe de lo importado y lo descartado, y pruebas con una muestra pequeña.

## 4. Riesgos de la reutilización

| Riesgo | Mitigación |
|---|---|
| Arrastrar defectos de v1 (deriva de texto, relaciones incoherentes como `consumes = produces`) | Todo entra en `staging/` y pasa por los validadores nuevos; los defectos conocidos tienen pruebas de regresión |
| Contaminación por contenido prohibido | Los scripts leen solo rutas permitidas y se registran en el informe de importación |
| Pérdida de identidad de las fuentes | Se conservan los ids `SRC` y las claves de Zotero; los demás ids se reinician con ledger nuevo |
| Coste de traducir L2/L3 | Priorizar lo que usa el caso de referencia (multicaptura, perfil, diagnósticos más frecuentes) |
