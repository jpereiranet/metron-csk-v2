# Historial de estado y relevo — `metron-csk-v2`

> Documento de relevo para retomar el trabajo desde un nuevo entorno o sesión de agente sin depender del historial del chat anterior.
> Última actualización: 2026-12-13.

## 1. Dónde estamos

El proyecto está en **pre-alfa, Hito M4 implementado en código (Fábrica de destilación)** tras completar M0, M1, M2 y M3.
La tubería completa P0 → Puerta 0 → P1 (A–E) → Puerta 1 (+ reintento dirigido) → P2 → Puerta 2 (+ P2b) → P3 (F) → Render L4/`CLM` y la evaluación comparativa están implementadas y verificadas con pruebas; en M4 queda únicamente la anotación manual del conjunto de oro (Decisión D7) y la corrida piloto en OpenRouter para emitir el ADR de selección de modelo. Siguiente paso técnico independiente: **M5 (Reglas y procedimientos curados)**.

## 2. Qué ya está hecho

### 2.1 Análisis y diseño (copiados a `docs/design/`)
- `docs/design/analisis_metron_para_agentes.md`:
  - Diagnóstico de por qué v1 no servía a un agente vía MCP (trazas humanas sin binding, `CandidateBuilder` descarta estados/parámetros/decisiones, `recommend_protocol` ignora condiciones y no devuelve pasos, `validate_plan` valida `OPR` en orden estricto sin validar herramientas ni argumentos).
  - Auditoría en vivo contra el MCP de `camera-calibrations` y Metron CSK (caso de prueba: perfil desde multicaptura con luz normal y polarizada). Se confirmó que existen esqueletos `CAP-*` parciales y conocimiento disperso (`OPR-000005`, `DOC-000007`, `RUL-000008`, `DIA-000007`), pero sin procedimiento unificado.
  - Auditoría del esquema PostgreSQL 17 (a partir del DDL extraído del dump y las migraciones de v1): motor de reglas *fail-open* (`PASS` cuando todo evalúa a `unknown`), ausencia de FK en relaciones, servicio de entidades `draft` en producción, procedencia mutable, tokenizador ASCII que rompe palabras con tildes en español y embeddings sin índice ni uso en `csk_search`.
- `docs/design/DISENO_METRON_CSK_V2.md`:
  - Arquitectura neuro-simbólica en 3 planos (conocimiento, razonamiento, ejecución *append-only*).
  - Nuevo modelo de conocimiento en 5 capas (`K1..K5`) y entidades tipadas (`GOL`, `MTH`, `CAP`, `VAR`, `RUL`, `CLM`, `RPT`, etc.).
  - Esquema PostgreSQL 17 propuesto (`csk_core`, `csk_logic`, `csk_runtime`, `csk_gov`) con versiones inmutables y releases como conjuntos.
  - Lenguaje de predicados como AST JSON de 4 valores (`true | false | unknown | error`) con política *fail-closed* para `safety` y `compliance`.
  - Superficie de API/MCP orientada al agente (`csk_open_session`, `csk_observe`, `csk_find_procedure`, `csk_plan`, `csk_next_actions`, `csk_validate_plan`, `csk_check_step`, `csk_evaluate`, `csk_interpret`, `csk_diagnose`, `csk_report`, `csk_lookup`, `csk_get`, `csk_describe_vocabulary`, `csk_explain`, `csk_close_session`).
  - Rediseño de minería de trazas v2 (etapas M0–M10) y bucle de retroalimentación desde ejecuciones del agente.
  - **Sección 17 (Política de idioma):** inglés como idioma canónico de todo el conocimiento publicado y castellano como traducción derivada vinculada al hash del original (`csk_core.translations` + glosario + control de obsolescencia `stale`).
  - **Sección 18 (Destilación científica con OpenRouter):** el LLM rellena un *Distillation Record* (DR) modular (módulos A–E + módulo F separado) con citas literales verificables (≤ 30 palabras) y Render determinista a Markdown L4. Selección inicial de modelos: `anthropic/claude-sonnet-5.5` (extractor) + `openai/gpt-6.2-sol` (auditor) + `anthropic/claude-opus-5.5` (árbitro), pendiente de validar con conjunto de oro de 10–12 documentos.

### 2.2 Estructura inicial creada en `metron-csk-v2`
- `AGENTS.md`: reglas del proyecto, higiene epistémica, política de idioma inglés canónico, lógica 4-valuada *fail-closed* y uso obligatorio del entorno conda `metron-csk-v2` por defecto.
- `README.md`, `pyproject.toml`, `.gitignore`, `.env.example`.
- `docs/00_ROADMAP.md`: hoja de ruta en 10 hitos (`M0..M9`) y plan de las 2 primeras semanas. Decisión `D1` (entorno `metron-csk-v2`) marcada como **cerrada**.
- `docs/01_REUSE_FROM_V1.md`: inventario medido de v1 (151 `SRC`, 116 `ALG`, 141 `MET`, 59 `CAP`, 27 `RUL/DIA/STD`, 184 documentos, 18 `ui_controls`) con criterios de importar/regenerar/inspirar/descartar y backlog de scripts `scripts/import_v1_*.py`.
- `docs/install.txt`: comandos PowerShell preparados para crear el entorno conda `metron-csk-v2` e instalar el paquete.
- `docs/adr/0001` a `0004`: ADRs iniciales (idioma inglés canónico, versiones inmutables y releases, lógica 4-valuada *fail-closed*, vocabulario cerrado y capacidades generadas).
- Esqueleto Python en `src/metron_csk/` (`logic`, `store`, `capabilities`, `distill`, `mining`, `i18n`, `engine`, `api`, `mcp`) con `__init__.py` y `tests/test_smoke.py`.
- `scripts/check.ps1` (`ruff`, `mypy`, `pytest`) y `docker/compose.yml` (PostgreSQL 17 + `pgvector`).
- Directorios base con `README.md`: `db/migrations/`, `schemas/`, `knowledge/`, `staging/`, `benchmarks/`.

### 2.3 Núcleo lógico implementado (Hito M1)
- `schemas/predicate.schema.json`: esquema Draft 2020-12 para los 17 operadores cerrados (`and, or, not, implies, eq, ne, lt, le, gt, ge, in, between, exists, exists_distinct, count, all, any`).
- `src/metron_csk/logic/`:
  - `types.py`: enumeraciones y operaciones de Kleene de cuatro valores (`true | false | unknown | error`) con propagación estricta de `error`.
  - `vocabulary.py`: `StateVar`, `StateVocabulary` y resolución de hechos planos y con rutas de puntos (`capture.polarization`, `result.detected_count`).
  - `ast.py`: validación estructural y validación estática contra `state_vars`, además de `extract_predicate_vars`.
  - `evaluator.py`: `evaluate_predicate` con árbol explicable `EvalNode`, detección de variables faltantes y preservación de errores sin degradación a `unknown`.
  - `rules.py`: `RuleSpec` (restricción *fail-closed* para `safety` y `compliance`), `evaluate_rule` y `evaluate_compliance` (`PASS | FAIL | INCONCLUSIVE`).
  - `effects.py`: `SetEffect`, `ClearEffect`, `apply_effects` y simulador `simulate_steps`.
- Pruebas en `tests/test_logic_truth_tables.py`, `tests/test_logic_properties.py` (`hypothesis`), `tests/test_logic_evaluator_and_regressions.py` y `tests/test_logic_effects.py`.

### 2.4 Almacén de conocimiento e i18n implementados (Hito M2)
- `db/migrations/001..005`: extensiones (`vector`, `pg_trgm`, `unaccent`, `btree_gin`, `pgcrypto`), rol no superusuario `csk_service`, esquemas `csk_core` (con inmutabilidad por trigger en `entity_versions`, `v_field_hashes`, `v_translation_state`, `v_live` con `security_invoker=true`), `csk_logic` (restricción *fail-closed* en `rules`), `csk_runtime` y `csk_gov` (partición de `access_log` y permisos *append-only*), más políticas RLS forzadas (`005_rls_policies.sql`). Aplicadas sobre la BD objetivo `metron-csk-v2`.
- `schemas/entity.schema.json` y `schemas/release.schema.json`: contratos Draft 2020-12 para los 18 tipos de entidad y paquetes de release.
- `src/metron_csk/i18n/templates.py`: hash SHA-256 canónico, extracción/paridad de marcadores `{param}` y detección de obsolescencia.
- `src/metron_csk/store/`: `migrate.py` (runner idempotente), `validator.py` (esquema + vocabulario + lógica + integridad referencial + traducciones + reglas de producción), `publisher.py` (publicación atómica e inmutabilidad) y `exposure.py` (contexto RLS `csk_service` y redacción `full | bounded | decision_only | eval_only`).
- Pruebas en `tests/test_store_validation.py` y `tests/test_store_postgres.py` (ejecutadas contra PostgreSQL 17 real en base efímera aislada).

### 2.5 Vocabulario y capacidades MCP implementados (Hito M3, lado Metron)
- `schemas/capability-manifest.schema.json`: contrato de manifiesto de herramientas MCP (`app_id`, `app_version`, `capability_digest`, `input_schema`, `output_schema`, `autonomy`, `idempotent`, `reads_writes`, `outputs`, `errors`).
- `knowledge/vocabularies/camera_calibration.state_vars.yaml`: 41 variables tipadas derivadas de `get_session_overview`, `ManualGateState` (confirmado activo en `camera-calibrations`), `WorkflowMode` (`RAW_TO_DCP | TIFF_TO_ICC`), `SourceKind` (`RAW | TIFF`), `polarization_mode` (`none | parallel | crossed | linear_angle`) y los `facts` de la traza.
- `src/metron_csk/capabilities/`: `versioning.py` (SemVer y rangos `app_version_range`), `vocab_loader.py`, `manifest.py` (`build_manifest_from_descriptors`, `compute_capability_digest`, `validate_manifest`, `ingest_manifest`) y `coverage.py` (`check_manifest_coverage`, `check_app_version_compatibility`), integrado en `store/validator.py` para bloquear cualquier desfase entre manifiesto y entidades `CAP`.
- **Estándar transversal i18n GUI + contratos MCP (`docs/standards/UI_I18N_AND_CONTRACT_STANDARD.md`):** especificación común basada en Qt Linguist (`QCoreApplication.translate(context, en_text, ui_id)`, `.ts` XML + `.qm` compilado con `pyside6-lrelease`, `QTranslator` + `QEvent.LanguageChange`), `ui_id` inmutable `<scope>.<element_key>`, invarianza de `UserRole`/`itemData`, extensión de `schemas/capability-manifest.schema.json` y `capabilities/manifest.py` con `ui_catalog` y `tools[*].ui_element_ids`.
- Aplicado en **`camera-calibrations`**: paquete `camera_calibration.i18n` (`translator.py`, `catalog.py`, `build.py`), migración completa de toda la interfaz PySide6 (1 329 `ui_id` únicos en inglés canónico, 0 errores AST/validación), catálogo español compilado (`resources/i18n/camera_calibration_es.ts` → `src/camera_calibration/resources/i18n/camera_calibration_es.qm`, 100 % cubierto) y Selector `Ver -> Idioma` + `--lang`.
- `staging/manifests/camera_calibration.manifest.json`: manifiesto real reexportado desde `camera-calibrations` (`camera-calibration mcp manifest`, 33 herramientas, 20 vinculadas por `ui_element_ids`, `ui_catalog` con 1 329 elementos EN/ES, `capability_digest` verificado).
- Pruebas en `tests/test_capabilities.py` (incluyendo validación e ingesta del manifiesto real y reglas de `ui_catalog`/`ui_element_ids`).

### 2.6 Fábrica de destilación implementada (Hito M4, lado código y plantillas)
- `schemas/distillation-record.schema.json`, `schemas/distillation-audit.schema.json` y `src/metron_csk/distill/schemas.py`: esquemas estrictos A–F, P2 y P2b compatibles con OpenRouter `strict: true`.
- `src/metron_csk/distill/prepare.py`: P0 determinista con PyMuPDF (orden por columnas, mapa PDF↔página impresa, secciones, tablas, ecuaciones numeradas, recorte de referencias, imágenes de páginas clave y Puerta 0).
- `src/metron_csk/distill/gates.py`: Puerta 1 (citas ≤ 30 palabras con similitud ≥ 0,97, fidelidad numérica, unidades Pint/glosario, localizadores, LaTeX/símbolos, cobertura de tablas/ecuaciones, prohibiciones de primera persona/rutas/plataforma) y Puerta 2 (conciliación P2/P2b, omisiones y `low_confidence`).
- `src/metron_csk/distill/prompts/v1/` + `prompts.py`: plantillas versionadas según §18.5.
- `src/metron_csk/distill/openrouter.py` + `config/distill_models.example.yaml`: cliente OpenRouter con separación de familias, bloqueo de alias, verificación contra `/api/v1/models`, `data_collection: deny`, caché en disco, reintento dirigido y registro JSONL (`distillation_runs.jsonl`).
- `src/metron_csk/distill/render.py`: render determinista a Markdown L4 con las 12 anclas `{#snake_case}`, filas `CLM` (`pending_visual_check`) y candidatos de glosario.
- `src/metron_csk/distill/benchmark.py`, `benchmarks/gold_set/gold_candidates.yaml` y `annotation_template.yaml`: métricas y regla de decisión §18.9.4 + 10 fuentes candidatas y plantilla para D7.
- Pruebas en `tests/test_distill.py`.

## 3. Qué falta por hacer a continuación

1. **Cerrar M4 (con participación del autor):** anotar los 25–40 elementos de los 10–12 documentos en `benchmarks/gold_set/` (Decisión D7) y ejecutar la comparativa de modelos en OpenRouter para documentar la elección en un ADR.
2. **Hito M5 (Reglas y procedimientos curados):** revisar contigo antes la traducción/normalización al inglés de playbooks e interfaces de usuario (para evitar descuadres con menús/opciones de usuario) y construir `RUL/STD/DIA`, `GOL/MTH` y `RPT` mínimos para el caso de referencia (multicaptura normal + polarizada).
3. **M0 residual opcional:** `scripts/report_v1_inventory.py` (solo lectura sobre v1) e indexado GitNexus sobre `src/`.

> **Nota sobre coordinación con playbooks e interfaces (resuelta para `camera-calibrations`):** el estándar transversal `docs/standards/UI_I18N_AND_CONTRACT_STANDARD.md` unifica `ui_id` únicos en inglés canónico y catálogos Qt Linguist (`.ts`/`.qm`) exportados en `ui_catalog` dentro del manifiesto MCP, eliminando descuadres entre la UI de usuario y los playbooks L2/L3 de M5.

## 4. Decisiones pendientes del autor (`docs/00_ROADMAP.md` §6)
   - **D2:** Confirmar si se conservan los IDs `SRC-xxxxxx` de v1 (recomendado por las etiquetas de Zotero).
   - **D3:** Elegir modelo de *embeddings* multilingüe (ej. 1024 dim.) antes de cerrar las migraciones de M2.
   - **D4 (M3):** Acordar el contrato de manifiesto MCP que deberá exportar `camera-calibrations`.
   - **D7 (M4):** Seleccionar y anotar los 10–12 documentos del conjunto de oro en Zotero para la prueba comparativa de modelos en OpenRouter.
   - Aclarar también el punto abierto de la auditoría en vivo: si la versión activa de `camera-calibrations` mantiene o ya eliminó los `manual_gates` en etapas 01–04.
