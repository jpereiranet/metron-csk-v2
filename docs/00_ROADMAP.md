# Hoja de ruta de desarrollo — Metron CSK v2

> Documento de trabajo del autor (castellano). Base: `docs/design/DISENO_METRON_CSK_V2.md`. Las referencias `§n` son secciones de ese diseño.
> Estado de cada hito se actualiza aquí (columna *Estado* y casillas).

## 1. Cómo leer este plan

- **Hitos generalistas (M0–M9).** Cada uno entrega algo verificable por sí mismo y acota el siguiente.
- **Pistas paralelas.** Algunos hitos no dependen entre sí y pueden avanzar a la vez (diagrama 2).
- **Regla de avance.** Un hito se cierra solo si cumple su *criterio de salida*. Lo que se descubra y quede fuera pasa a *deuda* del hito o a un ADR.
- **Primer caso real de punta a punta (“rebanada vertical”).** *Perfil desde multicaptura con luz normal y polarizada*. Todos los hitos se orientan a que ese caso funcione al final de M6, aunque sea con contenido mínimo.

## 2. Mapa de dependencias

```mermaid
flowchart LR
  M0["M0 Fundamentos<br/>del repositorio"] --> M1["M1 Núcleo lógico"]
  M0 --> M2["M2 Almacén y esquema"]
  M0 --> M4["M4 Fábrica de destilación"]
  M0 --> M3["M3 Vocabulario y capacidades"]
  M1 --> M2
  M1 --> M5["M5 Reglas y procedimientos curados"]
  M2 --> M5
  M3 --> M5
  M4 --> M5
  M2 --> M6["M6 API y MCP de agente"]
  M5 --> M6
  M6 --> M7["M7 Minería de trazas v2"]
  M3 --> M7
  M6 --> M8["M8 Evaluación y endurecimiento"]
  M7 --> M8
  M8 --> M9["M9 Segunda aplicación<br/>e idiomas adicionales"]
```

**Pistas paralelas recomendadas tras M0:**
- Pista A (lógica y datos): M1 → M2.
- Pista B (contratos): M3 (incluye cambios en `camera-calibrations`).
- Pista C (conocimiento): M4 (incluye el conjunto de oro y la prueba de modelos).
Convergen en M5.

## 3. Resumen de hitos

| Hito | Nombre | Resultado | Diseño | Depende de | Estado |
|---|---|---|---|---|---|
| **M0** | Fundamentos del repositorio | Repo ejecutable: entorno, CI local, convenciones, ADR iniciales, esqueleto de paquetes | §2, §8 AGENTS | — | Completado |
| **M1** | Núcleo lógico | Evaluador de predicados de cuatro valores y simulador de efectos, probados | §7 | M0 | Completado |
| **M2** | Almacén de conocimiento | PostgreSQL 17 con `csk_core`, `csk_logic`, `csk_runtime`, `csk_gov`; publicador y validador de releases; i18n base | §6, §17 | M0, M1 | Completado |
| **M3** | Vocabulario y capacidades | Manifiesto MCP exportado por `camera_calibration`; `state_vars` y `CAP` generados | §11.1 | M0 | Completado |
| **M4** | Fábrica de destilación | Esquema DR, puertas, prompts, conjunto de oro y selección de modelo | §18 | M0 | En curso |
| **M5** | Reglas y procedimientos curados | `RUL/STD/DIA`, `GOL/MTH`, `RPT` mínimos para el caso de referencia | §5, §11.3-4 | M1–M4 | Pendiente |
| **M6** | API y MCP de agente | Herramientas `csk_*` funcionando; caso de referencia con un agente real | §8, §9 | M2, M5 | Pendiente |
| **M7** | Minería de trazas v2 | `trace_bridge` enriquecido y pipeline M0–M10 de minería | §10 | M3, M6 | En curso (prototipo de una traza; véanse MP0–MP10) |
| **M8** | Evaluación y endurecimiento | Suite bilingüe en CI, RLS, límites de tasa, auditoría | §13, §14 | M6, M7 | Pendiente |
| **M9** | Segunda aplicación e idiomas | `imageqa` incorporada; canal de traducción completo | §15 H7, §17 | M8 | Pendiente |

> Equivalencia con la hoja de ruta del diseño (§15): H0 → M0+M1+M2; H1 → M3; H2 → M4+parte de M5; H3 → M5; H4 → M6; H5 → M7; H6 → M8; H7 → M9.

---

## 4. Detalle de hitos

### M0 — Fundamentos del repositorio

**Objetivo.** Dejar un proyecto que se pueda instalar, probar y extender sin fricción, con las decisiones iniciales registradas.

**Entregables**
- [x] `AGENTS.md`, `README.md`, `pyproject.toml`, `.gitignore`, `.env.example`.
- [x] Este plan y el inventario de reutilización (`docs/01_REUSE_FROM_V1.md`).
- [x] Entorno conda `metron-csk-v2` creado (`python>=3.11`) y `pip install -e ".[dev]"` funcionando.
- [x] Repositorio git inicializado (`main`), primer commit realizado.
- [x] Esqueleto de paquetes `src/metron_csk/*` con `__init__.py` y un test de humo.
- [x] `ruff`, `mypy` y `pytest` ejecutables con un único comando (`scripts/check.ps1`).
- [x] ADR 0001–0004 aceptados (idioma, inmutabilidad, lógica de cuatro valores, vocabulario cerrado).
- [ ] `docker/compose.yml` con PostgreSQL 17 + `pgvector` para desarrollo local (archivo validado con `docker compose config`; pendiente levantar el daemon Docker y probar el servicio).
- [x] Copia de los documentos de diseño y análisis bajo `docs/design/`.
- [ ] Índice GitNexus del repositorio (cuando tenga código funcional en `src/`).

**Criterio de salida.** `scripts/check.ps1` pasa en limpio desde un clon nuevo; los ADR están aceptados.

**Primeras tareas (orden sugerido).** Crear entorno → `git init` → esqueleto + humo → `check.ps1` → compose de PostgreSQL → ADR.

---

### M1 — Núcleo lógico

**Objetivo.** Un motor simbólico puro (sin base de datos ni red) en el que confiar antes de construir nada encima (§7).

**Entregables**
- [x] Esquema JSON del AST de predicados (`schemas/predicate.schema.json`) con operadores cerrados: `and, or, not, eq, ne, lt, le, gt, ge, in, between, exists, exists_distinct, count, all, any, implies`.
- [x] Modelo de hechos y vocabulario: tipos (`bool, int, float, enum, string, path, list, object`), unidades, dominios.
- [x] Evaluador de cuatro valores (`true/false/unknown/error`) con lógica de Kleene, devolviendo **árbol de evaluación** (qué hijo dio qué valor y qué dato faltó).
- [x] Política de uso (`on_unknown`: `block|warn|ask|ignore`) y restricción fail-closed para `safety` y `compliance`.
- [x] Efectos como asignaciones tipadas y **simulador** que propaga efectos sobre un estado y detecta bloqueos.
- [x] Validador estático de predicados contra un vocabulario (variables existentes, tipos y dominios compatibles).
- [x] Batería de pruebas: tablas de verdad, propiedades con `hypothesis` (De Morgan en Kleene, idempotencia, determinismo), regresiones de los defectos conocidos de v1 (predicados con `not`, `in`, rutas, excepciones silenciosas, `PASS` con todo `unknown`).
- [x] `mypy --strict` limpio en `logic/`.

**Criterio de salida.** Pruebas de propiedades y regresiones verdes; ningún camino devuelve `PASS` con entradas `unknown` en reglas de seguridad o conformidad.

**Riesgos.** Sobrediseñar el lenguaje. Mitigación: empezar solo con los operadores listados y ampliar por ADR.

---

### M2 — Almacén de conocimiento

**Objetivo.** La base de datos nueva y el camino completo *fichero versionado → validación → release → consulta* (§6, §17.6).

**Entregables**
- [x] Migraciones `001…`: extensiones, `csk_core` (entidades, versiones inmutables, releases, miembros, punteros de canal, relaciones con FK, documentos, chunks, afirmaciones), `csk_logic`, `csk_runtime`, `csk_gov`.
- [x] Tablas i18n: `translations`, `glossary`, `aliases`; estado de obsolescencia por hash (`v_field_hashes`, `v_translation_state`).
- [x] Runner de migraciones idempotente y prueba de recreación desde cero (`store/migrate.py`).
- [x] Esquemas JSON por tipo de entidad (`schemas/entity.schema.json`, `schemas/release.schema.json`) y validador de releases (`store/validator.py`).
- [x] **Publicador atómico** (`store/publisher.py`): carga una release en transacción, valida referencias, estado y traducciones, y mueve el puntero de canal.
- [x] Vista `v_live` (`security_invoker`) y políticas RLS iniciales (`005_rls_policies.sql` + `store/exposure.py`).
- [x] Permisos append-only en `csk_runtime` y `csk_gov.access_log` bajo el rol `csk_service`.
- [x] Pruebas de integración contra PostgreSQL 17 real (`tests/test_store_postgres.py`).

**Criterio de salida.** Se publica una release sintética con entidades de todos los tipos; una referencia colgante, un predicado inválido o una traducción obsoleta de texto de usuario **bloquean** la publicación; producción no sirve `draft`.

**Notas.** Las consultas de búsqueda híbrida con `unaccent`, vectores y RRF entran aquí a nivel de SQL y se completan en M6.

---

### M3 — Vocabulario y capacidades

**Objetivo.** Que los contratos de las herramientas MCP salgan de la aplicación, no de la mano (§11.1).

**Entregables**
- [x] **Contrato de manifiesto** (`schemas/capability-manifest.schema.json`): herramientas, esquemas de entrada y salida, errores, `read_only`, variables que lee y escribe, campos de salida que son métricas o hechos, nivel de autonomía.
- [x] **Exportador en `camera-calibrations`** (cambio en el otro repositorio) que genera el manifiesto y su huella (`capability_digest`) desde `McpCapabilityRegistry`.
- [x] Vocabulario inicial `state_vars` derivado de `get_session_overview` y de los `facts` de la traza real (`knowledge/vocabularies/camera_calibration.state_vars.yaml`).
- [x] Ingestor en `src/metron_csk/capabilities/` que genera `CAP-*`, `cap_reads_writes`, `cap_outputs`, `cap_errors`.
- [x] Regla de cobertura: toda herramienta del manifiesto tiene `CAP` y viceversa (`check_manifest_coverage` + bloqueo en `validate_release_bundle`).
- [x] Prueba de compatibilidad de versión (`app_version_range`, `capabilities/versioning.py`).

**Criterio de salida.** El 100 % de las herramientas de `camera_calibration` tiene `CAP` con esquemas; un cambio de firma en la aplicación hace fallar la verificación.

**Dependencia externa.** Requiere cambios en `camera-calibrations`; se trata como subproyecto con su propio seguimiento.

---

### M4 — Fábrica de destilación

**Objetivo.** Un proceso que convierta fuentes de Zotero en conocimiento verificable, y la decisión de modelos basada en datos (§18).

**Entregables**
- [x] Esquemas del registro de destilación (módulos A–F) y del veredicto de auditoría (`schemas/distillation-record.schema.json`, `schemas/distillation-audit.schema.json`, `distill/schemas.py`).
- [x] **P0** de preparación: texto paginado con mapa PDF↔página impresa, secciones, tablas, ecuaciones candidatas, recorte de referencias, imágenes de páginas clave (`distill/prepare.py`).
- [x] **Puertas 1 y 2** deterministas (cita literal, números, unidades, localizador, LaTeX, cobertura; `distill/gates.py`).
- [x] Cliente OpenRouter con salida estructurada estricta, reintento dirigido, caché, registro de ejecución (`distillation_runs.jsonl`) y comprobación del catálogo vivo (`distill/openrouter.py`, `config/distill_models.example.yaml`).
- [x] Prompts versionados (`src/metron_csk/distill/prompts/v1/`).
- [x] Render determinista a Markdown L4 y a filas `CLM` (`distill/render.py`).
- [ ] **Conjunto de oro** de 10–12 documentos con anotación de 25–40 elementos cada uno (candidatos y plantilla en `benchmarks/gold_set/`; pendiente anotación del autor según D7).
- [ ] **Prueba comparativa de modelos** y decisión documentada en un ADR (`distill/benchmark.py` implementado; pendiente ejecución del lote piloto tras D7).

**Criterio de salida.** Un lote piloto de 10 documentos pasa Puerta 1 con ≥ 0,99 de citas literales y el modelo de extracción y el de auditoría quedan elegidos por métricas.

**Pista independiente.** No depende de la base de datos; entrega ficheros en `staging/`.

---

### M5 — Reglas y procedimientos curados

**Objetivo.** El contenido mínimo para el caso de referencia, con el contrato completo (§5, §11.3, §11.4, §12).

**Entregables**
- [x] `RUL/STD/DIA` iniciales migrados desde v1 a forma tipada (predicados AST, variables del vocabulario, métricas reales, afirmaciones verificadas).
- [x] Reglas de conformidad ex-Python (`audit_compliance` de v1) como datos.
- [x] `GOL` y `MTH` para los flujos ya documentados: perfil monocaptura RAW + carta clásica y recuperación de carta no detectada (el flujo de multicaptura luz normal/polarizada queda diferido a M7 hasta capturar y destilar trazas reales).
- [x] Plantillas de informe `RPT` (hallazgos por dimensión, limitaciones).
- [x] Mensajes de reglas como plantillas con parámetros (inglés canónico + traducción).
- [x] Simulación de efectos de cada método desde el estado inicial hasta el objetivo.
- [x] Primeras `CLM` verificadas que fundamentan las reglas del caso de referencia.

**Criterio de salida.** Los tres métodos pasan el validador de release y la simulación; cada regla publicada enlaza con afirmaciones verificadas.

---

### M6 — API y MCP de agente

**Objetivo.** Que un agente real complete el caso de referencia usando solo las herramientas de la aplicación y las de Metron (§8, §9).

**Entregables**
- [x] Motor: recuperación híbrida (FTS + trigramas + vectores + grafo, fusión RRF), planificador, verificador, intérprete, explicador.
- [x] Servicio HTTP y servidor MCP con: `csk_open_session`, `csk_observe`, `csk_find_procedure`, `csk_plan`, `csk_next_actions`, `csk_validate_plan`, `csk_check_step`, `csk_evaluate`, `csk_interpret`, `csk_diagnose`, `csk_report`, `csk_lookup`, `csk_get`, `csk_describe_vocabulary`, `csk_explain`, `csk_close_session`.
- [x] Autenticación real (usuario, cliente, roles) y registro de acceso con identidad.
- [x] Respuestas con `release_id`, `capability_digest`, niveles de detalle y campos `text`/`user_text`.
- [x] Integración con `camera_calibration` (instrucciones del MCP actualizadas, en inglés).

**Criterio de salida.** Un agente sin conocimiento previo completa las tareas 1–4 de la suite del diseño (§13.1) con ≤ 15 llamadas a Metron; ninguna decisión depende del idioma.

---

### M7 — Minería de trazas v2

**Objetivo.** Convertir trazas en conocimiento de control, no en listas de nombres (§10).

**Estado real (2026-12-17).** El pipeline existe de extremo a extremo en `src/metron_csk/mining/` (episodios,
contratos de herramienta, proceso con variantes, parámetros y decisiones, calidad, candidato, bucle K5) y está
probado sobre un **corpus sintético**. Lo que sigue sin existir es lo que depende de datos reales o de
infraestructura: trazas reales de agente, persistencia en `csk_runtime`, asistencia de lenguaje (M8) y la
captura de deliberaciones en `trace_bridge`. `[x]` solo cuando el hito está completo; lo parcial queda `[ ]`
con su nota.

**Entregables** (hitos de trabajo MP0–MP10)
- [x] **MP0** Roadmap reconciliado con el código y decisión sobre PM4Py ([ADR 0013](adr/0013-own-deterministic-process-discovery.md)).
- [x] **MP1** Registro de deliberación en la traza: esquema, lectura y `applied` ampliado ([ADR 0012](adr/0012-deliberation-records-in-traces.md)). Fuera de este repositorio queda que `trace_bridge` lo emita.
- [ ] **MP2** Trazas reales. *Parcial:* `mining/gui_trace.py` lee el directorio de sesión del registrador (estado por módulo reconstruido en estado de sesión, parámetros, actor, `decision.recorded` asociado a la operación siguiente) y `studio trace-report` informa qué aporta una sesión. Probado con una sesión real (12 operaciones, 3 decisiones). Hallazgos: el registrador **no declara si se alcanzó el objetivo** (`outcome: unknown`); solo el 21 % de los hechos tiene variable Metron; 9 variables de los métodos curados no se observan (`target_detected`, `reference_loaded`, `measurements_sampled`, `uniformity_checked`, `profile_exported`, `illuminant_declared`, `observer_declared`, `xyz_scale_declared`, `tone_curve_preset`). Hay 3 alias propuestos en `camera_calibration.trace_aliases.yaml`, sin aplicar hasta que una persona los confirme. Con una sola sesión no se puede minar nada: faltan decenas. **Aplicación:** B1–B3, B5 y A1–A4 hechos en `camera-calibrations` (hechos con nombres de Metron, detección distinta de confirmación, declaraciones del CGATS, `.cal` cuenta como guardado, `goal_outcome` al guardar, objetivo declarado); ver `docs/ANALISIS_TRAZA_CAMERA_CALIBRATION_2026-12-17.md`.
- [ ] **MP2b** Paquetes de evidencia. *Parcial:* `mining/evidence.py` lee el paquete que exportan las aplicaciones (`console.jsonl` en OpenTelemetry dentro de un RO-Crate), comprueba las sumas y devuelve los pasos por `operation_id`, los resultados, los ficheros por SHA-256 y el ΔE00 de cada validación; `ingest_trace_events` lo detecta solo. Límites: el paquete no registra hechos de estado (`state_before`/`state_after` vacíos, se aplican los efectos por defecto), ni el resultado del objetivo (`outcome: unknown`), ni las decisiones en la forma de `app_decisions`; `refinement.optimize` no tiene herramienta asociada.
- [ ] **MP2c** Proceso entre herramientas. *Parcial:* `mining/lineage.py` une las ejecuciones de varias aplicaciones por el SHA-256 de los ficheros que una escribe y otra lee después; `studio lineage <carpetas>` muestra cada flujo. Límites: supone un mismo reloj; solo los pasos de `camera_calibration` tienen herramienta para el minero, porque `raw_machine` y `fusion` no declaran capacidades.
- [ ] **MP3** Normalización y segmentación por objetivo (`mining/episodes.py`). *Parcial:* el manifiesto ya admite `operation_ids` por herramienta y la minería los usa con prioridad, con informe de cobertura ([ADR 0015](adr/0015-operation-ids-and-mining-review-gate.md)). `camera-calibrations` ya los exporta (B5); falta reexportar el manifiesto de `staging/` (hoy no valida por dos traducciones ausentes) y retirar la tabla heredada. Con diez sesiones reales (2026-12-28): volver a guardar tras el éxito ya no abre episodio y repetir una operación ya no borra su efecto ([análisis](ANALISIS_MINADO_TRAZAS_2026-12-28.md)). Con veinticinco sesiones: candidato `MTH-900005` (`validated`), aceptado pero retenido sin publicar: el modelo por defecto y el doble diagnóstico de uniformidad ya están corregidos en `camera_calibration`, faltan trazas nuevas que lo confirmen.
- [x] **MP4** Contratos de herramienta: precondiciones mínimas compartidas entre sesiones (con reducción transitiva) y efectos, solo con soporte de ≥ N sesiones.
- [x] **MP5** Descubrimiento de proceso (`mining/process.py`): DFG con frecuencias, variantes, opcionales, elecciones excluyentes y bifurcaciones de orden.
- [x] **MP6** Parámetros elegidos frente a por defecto, reglas de bifurcación, estadísticas de deliberación y contraste con los `DIA` curados (`mining/decisions.py`).
- [x] **MP7** Calidad (`mining/quality.py`): división por sesión, estado de evidencia (`insufficient`/`experimental`/`mined`/`validated`) y frontera de Pareto.
- [ ] **MP8** Síntesis del candidato (`mining/candidate.py`) y puerta de revisión (`studio mine-corpus` / `studio review`, [ADR 0015](adr/0015-operation-ids-and-mining-review-gate.md)). *Parcial:* falta solo la asistencia de lenguaje M8 (etiquetas generadas por un modelo local); hoy son plantillas en inglés. 2026-12-30: corregidas las guardas sobre listas y recuentos, los hechos heredados y los argumentos por defecto; `MTH-900006` aceptado y publicado en `staging` (`2026.12.30-dev.1`).
- [ ] **MP9** Bucle K5 ([ADR 0014](adr/0014-k5-experience-persistence.md)). *Parcial:* migración 008, `store/experience.py` (escritura de resultados y pasos, lectura de ejecuciones, propuestas persistentes), `mining/outcomes.py` y `review_method`. **Las pruebas contra PostgreSQL no se han ejecutado** (no había base). Falta decidir cómo la aplicación informa el cierre de una ejecución para que algo escriba `outcomes` en producción.
- [ ] **MP10** Benchmark (`benchmarks/mining_suite.py`). *Parcial:* mide **equivalencia** del método minado con el curado sobre datos sintéticos (ejecutable, mismos efectos, orden, guardas y bifurcación recuperada). No demuestra que un método minado de trazas reales supere al curado.

**Criterio de salida.** Un método minado supera la misma suite que su equivalente curado en M5.

---

### M8 — Evaluación y endurecimiento

**Entregables**
- [x] Suite de tareas de agente en CI, ejecutada en inglés y castellano (§13, §17.12).
- [x] RLS completa, límites de tasa, particionado y retención del registro de acceso, rotación de claves.
- [x] Pruebas de propiedades del motor extendidas; reproducibilidad de decisiones por release.
- [x] Documentación operativa (despliegue, copias de seguridad, restauración).

**Criterio de salida.** Cero falsos `PASS`; paridad de recuperación ES/EN dentro del margen definido; despliegue reproducible.

---

### M9 — Segunda aplicación e idiomas adicionales

**Entregables**
- [x] `imageqa` (`imageqa_evo` y `scientific_raw`) incorporadas mediante su manifiesto y objetivos, **sin cambios en el motor**.
- [x] Canal completo de traducción asistida con glosario y revisión graduada.
- [x] Migración de contenido L2/L3 pendiente y retirada de `canonical_lang = es`.

---

## 5. Primeras dos semanas (propuesta concreta)

| Día | Pista | Tarea |
|---|---|---|
| 1 | M0 | Entorno conda, `git init`, instalación editable, esqueleto y test de humo |
| 1–2 | M0 | `scripts/check.ps1`, `docker/compose.yml`, ADR 0001–0004 |
| 2–4 | M1 | Esquema del AST, modelo de hechos/vocabulario, evaluador de cuatro valores con tablas de verdad |
| 3–5 | M4 | Selección de los 10–12 documentos del conjunto de oro en Zotero; plantilla de anotación |
| 4–6 | M1 | Árbol de evaluación, política `on_unknown`, simulador de efectos, pruebas de propiedades |
| 5–8 | M3 | Diseño del contrato de manifiesto; conversación con `camera-calibrations` sobre el exportador |
| 6–9 | M2 | Migraciones `csk_core` y `csk_logic`, runner, validador de entidades |
| 8–10 | M4 | Esquemas del DR y P0 (texto paginado con mapa de páginas) |

**Resultado esperado al cierre de la semana 2:** M0 cerrado, M1 casi cerrado, M2 y M3 con diseño de contrato y primeras migraciones, M4 con esquemas y conjunto de oro definido.

## 6. Decisiones abiertas que condicionan el arranque

| # | Decisión | Propuesta | Hito afectado |
|---|---|---|---|
| D1 | Nombre del entorno conda | **Cerrada:** `metron-csk-v2` (configurado por defecto en `AGENTS.md`) | M0 |
| D2 | Conservar los ids `SRC-xxxxxx` de v1 | **Sí**: las etiquetas de Zotero `csk:SRC-xxxxxx` ya los usan; los demás ids se reinician | M2, M4 |
| D3 | Modelo de embeddings y dimensión | Multilingüe, 1024 dim., ejecutable localmente; decidir antes de migraciones definitivas | M2 |
| D4 | Contrato del manifiesto en `camera-calibrations` | Metron lo define y la aplicación lo implementa | M3 |
| D5 | Herramienta de curación (UI de v1 `studio/` o CLI + ficheros) | CLI y ficheros primero; UI más adelante si la revisión lo exige | M4–M5 |
| D6 | Dónde vive el servidor en desarrollo y producción | Contenedor local en desarrollo; despliegue en el dominio actual al llegar a M6 | M6 |
| D7 | Anotación del conjunto de oro | La realiza el autor; el agente prepara las plantillas | M4 |

## 7. Indicadores de progreso

| Indicador | Meta |
|---|---|
| Cobertura de manifiesto MCP con `CAP` | 100 % |
| Reglas publicadas con afirmaciones verificadas | 100 % |
| Falsos `PASS` en conformidad | 0 |
| Paridad ES/EN en recuperación | ≤ 3 puntos |
| Tareas de la suite resueltas por un agente | ≥ 85 % |
| Llamadas a Metron por tarea | ≤ 15 |

## Deliberación (ADR 0008)

Documentación: [DELIBERACION.md](DELIBERACION.md)

- [x] Puntos de decisión evaluables y `csk_deliberate`
- [x] Contexto en las preguntas, decisiones sobre la llamada a ejecutar y explicaciones consultables (ADR 0010)
- [x] Desplegar ADR 0010 y publicar la release con `DIA-900002` y las versiones nuevas de `DIA-000003` y `DIA-900001` (en `staging` desde `2026.12.19-dev.2`)
- [x] Publicar la release con los diez puntos de decisión nuevos de `camera_calibration` (`DIA-900003` a `DIA-900012`) y `DIA-900002` 1.1.0 (en `staging` desde `2026.12.19-dev.2`)
- [x] Publicar la release con `DIA-900013` a `DIA-900032` y `DIA-000003` 1.3.0 (con la aplicación actualizada antes) (en `staging` desde `2026.12.19-dev.2`)
- [x] Validar los puntos de decisión contra el contrato de la aplicación al publicar (ADR 0011, fase 1)
- [ ] Detección de deriva: huellas por elemento, `depends_on` en cada punto e informe de cambios (ADR 0011, fase 2)
- [x] Punto de control genérico en camera-calibrations
- [x] Delegación en modo autónomo (`delegable`)
- [x] Publicación en PostgreSQL con el vocabulario de hallazgos en la release
- [ ] Comparación automática de alternativas
- [ ] Minado de decisiones tomadas
- [ ] Claims de fundamento y revisión humana antes de `production`
- [ ] Tarea de evaluación con agente en `benchmarks/` Diseño del benchmark de calibración (pendiente del conjunto de RAW): `docs/BENCHMARK_CALIBRACION_DISENO.md`.

## Actor por refinamiento (ADR 0018)

- [x] Decisión pura, conductor `metron-actor` y dominio G0 con pruebas
- [x] `csk_advance` y herramientas de objetivo en camera-calibrations (prototipo local)
- [x] Probar por HTTP y desde un agente contra el servidor desplegado (2026-12-20)
- [x] ADR 0019, fase 1: compilador de `GOL`/`MTH`/`RUL`/`CAP` a dominio y campos nuevos del esquema
- [x] ADR 0019, fase 2: G0 publicado en la release local y servido desde ella
- [x] ADR 0019, fase 3: recorridos en K5, escritos en PostgreSQL y leídos por la consulta de la minería
- [x] ADR 0019, fase 4: publicado en el servidor; evaluación en `benchmarks/goal_suite.py`; camera-calibrations ya no ofrece el ciclo de plan antiguo (el servidor lo conserva para las otras aplicaciones)
- [ ] Comprobación con conjunto independiente (opcional e informativa desde 2026-12-19) y diagnóstico cuando no se alcanza el criterio

## Refinamiento E1/E4 ([GRAFO_REFINAMIENTO_E1_E4.md](GRAFO_REFINAMIENTO_E1_E4.md))

- [x] Contrato resincronizado con la etapa 8 reescrita (`refine_calibration_model` CAP-000025 1.4.0)
- [x] Resultado de la app con cobertura de paleta, `gain`, modelo base e ids de hipótesis (2026-12-21)
- [x] Publicar `DIA-900039` a `DIA-900042` (lente) con la aplicación actualizada antes (`lens_export_facts`) (en `staging` desde `2026.12.28-dev.1`; falta probar con un agente)
- [x] 27 fichas de análisis de la inspección de perfiles (`knowledge/documents/`), revisadas por jose y publicadas en `staging` como `2026.12.28-dev.2` (2026-12-28); falta probar con un agente
- [x] Reglas RUL-900201 y 900202, GOL-900200, MTH-900201 a 900203 y DIA-900034 a 900037 en `knowledge/` (ensayo de publicación correcto; sin publicar)
- [x] Excepción del tope de 2,5 por un pico mayor de 3 (RUL-900201) y método de picos MTH-900201 ejecutable, probado con app simulada (`tests/test_domain_refinement.py`)
- [x] `csk_run_refinement` en camera-calibrations (`GoalRunner.run_refinement`): arranca el objetivo con `refine.weighting` y los tres métodos son ejecutables (2026-12-21)
- [x] Probado con una captura real (`_DSC3537`, D90) los tres métodos y G0, con motor local; corregido el cruce de identificadores de parche (docs/GRAFO_REFINAMIENTO_E1_E4.md, apartado 7)
- [x] Publicado en `staging` como `2026.12.21-dev.2` (2026-12-21); falta reiniciar el servidor en Coolify y probar con un agente
- [ ] Probar con una captura con caída de luz, una paleta real y un conjunto independiente
- [ ] Comparación contra los demás modelos antes de refinar (R4.5)
- [ ] Validación cruzada del refinado en la app (R4.3)
