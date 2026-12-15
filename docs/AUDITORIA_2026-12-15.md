# Auditoría operativa de `metron-csk-v2` (2026-12-15)

> Alcance: estado real del código, la BD, los datos destilados y la integración con `camera-calibrations`, contrastado con `00_ROADMAP.md`, el diseño y `PROYECTO_METRON_MOTOR_DELIBERATIVO.md`.
> Verificado: `pytest` → **136 passed, 0 skipped** (incluye PostgreSQL 17 efímero). No se ha comprobado el servidor desplegado en Coolify ni su BD real.

## Estado de correcciones (actualizado)

- **C3 (fail-open):** corregido en `engine/service.py` + tests de regresión. Efecto: `RUL-000001` tenía el predicado invertido; corregido en `knowledge_m5.py` y bundles regenerados.
- **C2 (PostgresBackend sin tests):** `tests/test_engine_backend_parity.py` (memoria vs PG). Arreglado: pool de conexiones y búsqueda con traducciones. Divergencia InMemory↔RLS de `product_modules` vacío corregida (las `CAP` eran invisibles y `tool_names` devolvía ids).
- **C1 (contrato app↔servidor):** `camera-calibrations` expone ahora las 16 herramientas `csk_*` (`mcp/csk_tools.py`, federadas, fuera del manifiesto/digest, identidad de app inyectada localmente). Verificado de punta a punta contra un servidor v2 HTTP local. Pendiente: retirar las `knowledge_*` v1 y los endpoints compat cuando se decida.
- **C4 (destilación → BD):** `distill/ingest.py` + `scripts/build_release_from_staging.py`. Ids globales de `CLM` mediante registro append-only (`knowledge/registries/claim_ids.json`, desde `CLM-010001`; <10001 reservado a curadas), idempotente. 67 documentos, 804 chunks y 688 claims generan un bundle `staging` sin incidencias de validación y publican en PG (FTS incluido); producción se rechaza. Todo entra como `draft`/`pending_visual_check`. **Hallazgo:** los 72 resúmenes tienen `gate1_passed=false` (4 354 incidencias; 2 426 `quote_not_verbatim`, 1 223 `symbol_undefined`): ninguna destilación supera hoy la Puerta 1. Queda pendiente: embeddings/búsqueda sobre chunks en el motor, flujo `pending → verified`. **Actualización (F0–F3, F2):** la puerta pasó a ser por ítem (`distill/items.py`, `repair.py`, `audit_items.py`; diseño en `docs/design/DISENO_PUERTA_POR_ITEM.md`, ADR 0005). Tras reparar símbolos y auditar 5 675 ítems por 0,93 USD, 5 154 de 8 132 ítems (63 %) son aceptables en modo estricto; 19 fuentes `usable` y 55 `partial`. Pendiente: conjunto dorado para medir la indulgencia del auditor, arbitraje de 633 discrepancias y ADR 0006 con la ingesta desde `items.json`.
- **Diagnóstico de la Puerta 1 (muestra de 20 fuentes, 3 092 citas, contra el texto real de los PDF):**
  - 74,5 % pasan. **~10 % son falsos negativos de la puerta/prompt, no del modelo:** 3,2 % por normalización (el PDF une `rg-chromaticity` → `rgchromaticity` y la cita conserva el guion); 6,7 % existen literalmente pero en la página adyacente (desfase ±1 entre página impresa y `page_pdf`: el prompt pide «printed page» y la puerta compara con la página PDF).
  - **~15 % son fallos reales del modelo:** 8,8 % citas parafraseadas o compuestas desde tablas (p. ej. «comprising 96 reflectances»), 4,9 % fragmentos matemáticos/cortos que no son texto extraíble, 1,8 % con más de 30 palabras.
  - La puerta es binaria: una sola incidencia bloqueante (mediana 58 por fuente) la suspende, y los 2 reintentos por módulo no bastan. En el documento final el 85 % de las citas sí aparece literalmente en algún punto del PDF.
  - **Puerta 2:** el auditor revisa una muestra (SRC-000001: 49 ítems; 4 de 42 afirmaciones del Módulo E). De 700 claims, 600 no fueron auditados, 67 quedaron «kept» y 13 «discarded»/20 «disputed» se ingieren igualmente.
  - Correcciones propuestas: (1) comparar citas con la normalización «sin espacios ni guiones» y buscar en ±1 página; (2) indicar al modelo la página PDF, no la impresa; (3) excluir del bundle los claims descartados o sin auditar (o marcarlos `unaudited`); (4) tratar las citas de tablas/ecuaciones con otro `quote_kind` y comprobación numérica en lugar de literal; (5) puerta por ítem (descartar el ítem fallido) en vez de binaria por documento. Requiere ADR por cambiar la semántica de la puerta.
- **Correcciones de la Puerta 1 aplicadas (ADR 0005):** normalización sin espacios/guiones (≥20 caracteres), tolerancia ±1 página con incidencia no bloqueante `page_adjusted`, aclaración de `page_pdf`/`page_printed` en el prompt y `--claim-policy audited` en la ingesta (solo 78 claims elegibles). Re-evaluación de la muestra: citas verificadas 74,5 % → 81,8 %, pero **0 registros pasan todavía** (la puerta sigue siendo binaria). Pendiente: puerta por ítem, comprobación numérica de tablas/ecuaciones y auditar todos los claims en P2.
- **Nuevo hallazgo:** las reglas de otras apps se evaluaban en cualquier sesión (el bundle M9 hacía `invalid` todo plan de cámara); ahora se filtran por `app_ids`.
- **Pendiente conocido:** el servidor carga un único vocabulario (`camera_calibration`); sesiones de `imageqa`/`scientific_raw` en `PostgresBackend` necesitan vocabulario fusionado. Las sesiones viven en memoria del proceso (no sobreviven a reinicio ni multi-worker).

## 0. Veredicto

La **arquitectura y el núcleo son sólidos** (lógica de 4 valores, versiones inmutables, publicador atómico, RLS, esquemas, tests de propiedades). Pero hoy el sistema es un **andamiaje bien probado con casi nada dentro** y con tres cortes de cableado que impiden que un agente real obtenga valor:

1. El servicio que consume `camera-calibrations` no habla con el motor v2.
2. La fábrica de destilación no tiene camino hacia la BD.
3. El camino de producción (`PostgresBackend`) no tiene ningún test.

El roadmap declara M0–M9 casi completos; es optimista. Lo que existe es "M0–M3 sólido, M4 en curso, M5–M9 implementados contra un bundle en memoria con contenido de demostración".

---

## 1. Hallazgos críticos (bloquean que sea "realmente funcional")

### C1. La app sigue hablando con la API v1, no con las herramientas `csk_*`
- `camera-calibrations/src/camera_calibration/mcp/knowledge_tools.py` registra `knowledge_search_scientific`, `knowledge_recommend_protocol`, `knowledge_validate_plan`, `knowledge_audit_compliance`, `knowledge_infer_diagnostics`… y `auth/knowledge_client.py` llama a `/v1/search`, `/v1/protocols/recommend`, etc. con ids tipo `ALG/MET/OPR/DOC`.
- `http_app.py:286+` mantiene endpoints "compat" que traducen esas llamadas, pero el agente **no tiene** `csk_open_session / csk_plan / csk_next_actions / csk_check_step / csk_evaluate…`. Todo el valor de v2 (sesión con hechos, plan verificado, guardas, evaluación fail-closed) queda fuera de su alcance.
- Además el hito M6 ("integración con `camera_calibration`, instrucciones del MCP actualizadas") está marcado `[x]` sin evidencia de una ejecución real con agente. `benchmarks/agent_suite.py` es una suite **scriptada** sobre `InMemoryBundleBackend`.

**Acción:** decidir el contrato definitivo: (a) la app expone al agente `csk_*` directamente (MCP federado) y se retira el compat v1, o (b) el compat se reescribe sobre `MetronEngine` con sesión implícita. Hacer una corrida real agente↔app↔servidor y registrarla como prueba de salida de M6.

### C2. `PostgresBackend` (la ruta de producción) no tiene ningún test
- `grep PostgresBackend tests/` → 0 resultados. Los tests de M6/M8/M9 usan `InMemoryBundleBackend`; `test_store_postgres.py` prueba migraciones y publicador, no el motor.
- Riesgos concretos ya visibles leyendo el código:
  - Cada operación abre una conexión nueva (`psycopg.connect` por llamada); no hay pool aunque `psycopg[pool]` está en dependencias.
  - `search_entities` carga **todas** las entidades y **todas** las relaciones en Python en cada búsqueda, y `get_translation`/`relations` se consultan **sin** `apply_db_security_context` (fuera de RLS).
  - `PostgresBackend.search_entities` **ignora `lang`** y no pasa traducciones al buscador; el InMemory sí. La "paridad ES/EN" del roadmap solo está demostrada en memoria.

**Acción:** correr toda la suite de M6/M8/M9 parametrizada con ambos backends sobre PG efímero. Es el test de mayor retorno de todo el repo.

### C3. Fail-open en el motor: reglas de seguridad con datos desconocidos dejan pasar
En `engine/service.py`, `validate_plan` (≈l. 466) y `check_step` (≈l. 520):
```python
blocking = [r for r in safety_results if r["blocking"] and not r["missing_vars"]]
```
Se **descartan** del bloqueo las reglas `safety` cuyo resultado es `unknown` con variables faltantes (justo las que declaran `on_unknown: block`). Resultado: `check_step.allowed = True` y `validate_plan.verdict = "valid"` aunque una regla de seguridad no pudo evaluarse (solo aparece en `pending_runtime_checks`). Contradice ADR-0003 y AGENTS §5 (fail-closed) y el indicador "0 falsos PASS". El núcleo `logic/` es correcto; el fallo está en la capa de servicio.

**Acción:** tratar `blocking` o `needs_input` de reglas safety/compliance como `allowed=False` / `verdict=inconclusive`; añadir regresión (regla safety con variable ausente ⇒ no permitido).

### C4. La destilación no tiene camino hacia la BD (K4 inalcanzable)
- `staging/distill_v2/`: 109 carpetas `SRC-*`, **63 destiladas** (dr/audit/claims), 46 pendientes. 653 `CLM`, todas `pending_visual_check`.
- **No existe** ningún script o módulo que convierta `staging/distill_v2/*` en un bundle de release (documents/chunks/claims/relations). El publicador sabe insertar `documents/chunks/claims`, pero nadie los produce. `grep` en `src/` y `scripts/`: solo `knowledge_m5/m9.py` referencian "staging".
- **Colisión de ids:** cada fuente numera sus claims desde `CLM-000001` (45 ids únicos para 653 claims; `CLM-000001` aparece en 62 fuentes). Además `CLM-000001` ya lo usan las reglas del bundle M5 (`grounds`). Publicar tal cual falla o, peor, cruza afirmaciones entre papers.
- El motor **no consulta K4**: `search_entities` solo busca `goal`/`entity`; no hay recuperación sobre `chunks`/`claims`, y los `embedding vector(1024)` y los índices HNSW/FTS del DDL **nunca se rellenan ni se usan** (la búsqueda es solape de tokens + trigramas en Python).
- Las reglas de producción exigen `CLM` **verificadas**; con todo en `pending_visual_check` ninguna destilación nueva puede fundamentar una regla. No hay herramienta de revisión (D5: "CLI y ficheros") ni flujo `pending → verified`.

**Acción (en orden):** (1) asignar ids globales de `CLM` en una fase de "alta" (secuencia o hash estable por `source_id+local_claim_key`); (2) `scripts/build_release_from_staging.py` (DR → documents/chunks/claims en bundle `staging` channel); (3) job de embeddings (D3 sigue sin decidir) + búsqueda SQL (FTS + trgm + vector + RRF) y endpoint `csk_lookup` sobre K4; (4) cola de revisión para pasar claims a `verified`.

---

## 2. Hallazgos altos

### A1. Contenido: es una demo, no un corpus
Release M9: **4 goals, 4 methods, 17 reglas, 12 diagnósticos, 3 estándares, 13 claims** y 121 CAP (generadas del manifiesto). Los conocimientos operativos viven en **Python** (`knowledge_m5.py` 957 líneas, `knowledge_m9.py` 685) que genera los JSON, contradiciendo "no hand-copying": la fuente de verdad debería ser datos versionados (YAML/JSON) + scripts de import, no código.
El 63 destilados no alimentan reglas ni métodos. La distancia entre "papers destilados" y "RUL/MTH que un agente usa" no tiene herramienta: hace falta un paso **claims → candidatos de regla/diagnóstico** (con revisión) que hoy es manual.

### A2. Calidad de destilación sin medir, con cambio de modelos no decidido
- M4 sigue abierto: conjunto de oro sin anotar (D7) y sin ADR de modelos, pero se destila en lote con `gemini-3.1-flash-lite` + `haiku-5.5` (fallback `gpt-5-mini`), distintos de los propuestos en el diseño §18.9.
- Veredictos de auditoría agregados (63 fuentes, 2 210 ítems): 1 278 `supported` (**≈58 %**); `wrong_value` 201, `wrong_locator` 199, `partially_supported` 253, `overgeneralized` 131, `quote_not_verbatim` 51, `unsupported` 41, `wrong_origin` 34. No consta qué fracción se corrige tras P2b/Puerta 2; los 653 claims finales se han emitido sin cifra de precisión.
- Sin conjunto de oro no hay métrica de recall/precisión; "≥0,99 de citas literales" (criterio de salida) no está demostrado.

**Acción:** anotar al menos 3–4 documentos del conjunto de oro, medir ambos configuraciones y cerrar el ADR antes de destilar los 46 restantes. Mientras tanto marcar el lote actual como "provisional".

### A3. Documentación de estado contradictoria
`README.md`/`02_HISTORY.md` dicen "M4"; la tabla del roadmap dice M5–M9 "Pendiente" mientras todas sus casillas están `[x]`; el criterio de salida de M6/M8 (agente real, 0 falsos PASS, ≥85 % tareas) no se ha medido en un entorno real. El propio documento deliberativo (§0.1) lo señala como discrepancia. Conviene una tabla honesta: *implementado / probado en memoria / probado en PG / probado con agente real / con contenido*.

### A4. Duplicación `server/app_src/` ya divergente
`scripts/sync_server_context.py` copia el árbol, pero `gates.py`, `openrouter.py` y `schemas.py` difieren entre `src/` y `server/app_src/src/` ahora mismo. Riesgo: desplegar código distinto al probado. Preferible que el Dockerfile instale el paquete (`pip install .`) desde la raíz y eliminar la copia versionada (o generarla en CI y no commitearla).

### A5. Capacidades mezcladas con texto en castellano
Las `CAP` generadas incluyen `summary` y `description` de esquemas en español (ej. `CAP-000006`: "Detecta automáticamente la carta…"), contra la política de inglés canónico (AGENTS §3). Debe corregirse en el **exportador** de la app (docstrings de herramientas en inglés) y validarse en el validador de release (detección de idioma / lista de bloqueo en campos canónicos).

### A6. Cambios sin commit y trabajo en curso
`git status`: 5 ficheros de código/config modificados (`distill_batch.py`, `openrouter.py`, YAML de modelos…), `import_v1_corpus_manifest.py` y ~100 carpetas de staging sin versionar. Cerrar con un commit (o `.gitignore` consciente de `staging/`, que sí contiene resultados de pago costosos de regenerar).

---

## 3. Hallazgos medios

| # | Hallazgo | Detalle / acción |
|---|---|---|
| M1 | `plan` elige el primer método | `plan(GOL-…)` hace `matching[0]`, ignorando `applicability`, exclusiones y `autonomy`. Con >1 método por objetivo devuelve uno arbitrario. Seleccionar por aplicabilidad (true > unknown) y devolver alternativas. |
| M2 | `next_actions` devuelve un solo paso | y deduce "ya hecho" por igualdad de efectos con hechos; no hay orden de dependencias ni paralelismo. OK para el MVP, insuficiente para multicaptura. |
| M3 | `csk_evaluate`/`_evaluate_scope_rules` registran `inputs=facts` completos en cada evaluación | Tabla append-only crece rápido y copia datos de usuario en cada regla; guardar hash/subconjunto de variables leídas. |
| M4 | `format_map` de plantillas con hechos | Los hechos del agente se interpolan en mensajes; con `eval_only` se filtran valores de umbral (`saturated={saturated}` es benigno, pero revisar que ninguna plantilla incluya el umbral). |
| M5 | Un único `vocab_path` (camera_calibration) en el servidor | Sesiones de `imageqa`/`scientific_raw` necesitan su vocabulario; comprobar que `PostgresBackend` lo selecciona por `app_id`. |
| M6 | Embedding (D3) sigue "abierta" | Bloquea semántica real y K4. Decidir: bge-m3 / multilingual-e5 local, 1024 dim., y job reproducible. |
| M7 | Minería (M7) validada solo con la sesión de ejemplo v1 | Sin trazas reales de agentes v2 no hay K5; los indicadores "método minado ≥ curado" no están demostrados. |
| M8 | Rate limiter en memoria | Se pierde al reiniciar y no se comparte entre réplicas. Aceptable en 1 instancia; documentarlo. |
| M9 | Sin pooling ni caché por release | Cada petición re-lee entidades inmutables de la release; cachear por `(release_id, channel)` (son inmutables por diseño). |

## 4. Fortalezas confirmadas
- Núcleo `logic/` (Kleene, `error` no degrada a `unknown`, `RuleSpec` impide `ignore/warn` en safety/compliance) con tablas de verdad y `hypothesis`.
- Esquema PG con inmutabilidad por trigger, `v_live` `security_invoker`, RLS forzada, runtime append-only, particionado y retención de `access_log`.
- Cobertura manifiesto↔CAP con digest y bloqueo de publicación; vocabulario cerrado.
- Pipeline de destilación disciplinado: puertas deterministas, citas verbatim, registro de ejecuciones (1 233 líneas en `distillation_runs.jsonl`), separación de familias de modelos.
- Cobertura de tests razonable (≈ 4 000 líneas) y comando único `check.ps1`.

---

## 5. Viabilidad del motor deliberativo (`PROYECTO_METRON_MOTOR_DELIBERATIVO.md`)

### 5.1 Lectura crítica del documento
- Es riguroso en lo conceptual (HTN + búsqueda acotada + CBR, observado vs simulado vs predicho, estados escalonados L0–L7) y **honesto**: declara que no revisó el código. Esa honestidad es también su límite: la parte "qué existe" no se contrastó, y esta auditoría muestra que lo existente es más pequeño y desigual de lo que asume.
- Tamaño: ~1 450 líneas, 12 hitos `DE0–DE11`, 16 tickets MVP, 8 ADR, 6 benchmarks, 10 requisitos no funcionales. Para un proyecto de un único autor con el contenido aún sin cargar, es **sobredimensionado como plan** (aunque útil como mapa).

### 5.2 Qué tiene que ser cierto antes (prerrequisitos)
| Prerrequisito del motor | Estado real |
|---|---|
| Operadores `CAP` con precondiciones/efectos reutilizables | Parcial: `reads_writes` (`requires`/`writes`) existen y dan un STRIPS rudimentario; **faltan** `outcomes`, `invalidates`, `cost`, `simulation_status`. |
| Metas formales (`GOL`) con AST | Hoy solo `required_context` + palabras clave. |
| Biblioteca de métodos para descomponer | 4 métodos, 1 por objetivo: **no hay alternativas entre las que deliberar**. |
| Reglas/diagnósticos que podan | 17 reglas, 12 diagnósticos. |
| Experiencia (K5) para CBR | Inexistente (sin trazas de agente reales). |
| Backend de producción probado | No (C2). |
| Un agente real usando `csk_*` | No (C1). |

### 5.3 Veredicto por componente
| Componente | Viabilidad | Comentario |
|---|---|---|
| Verificador independiente de planes (L1/L2: reglas + instanciación `MTH` + simulación) | **Alta, y ya existe en gran parte** | Es lo que más valor aporta; arreglar C3 y probar sobre PG. |
| Compositor HTN/hacia atrás sobre `reads_writes` (DE1–DE4 "lite") | **Media-alta** | Búsqueda hacia atrás por productores de variables sobre ~120 CAP es trivial computacionalmente; el cuello de botella es la calidad semántica de efectos, no el algoritmo. |
| Replanificación online con revisión de estado | **Media** | Útil y barato si `csk_observe` ya versiona hechos; requiere que la app aplique idempotencia. |
| Beam search multiobjetivo, Pareto, utilidad | **Baja ahora** | Sin métricas comparables ni datos de coste, optimiza en el vacío. |
| CBR / diagnóstico activo / valor de información | **Baja ahora** | Depende de K5 que no existe. |
| SAT/SMT/APE, MCTS, predictores | **No justificado** | Con ~120 operadores y planes de 6–11 pasos, un compositor simple basta; el doc mismo lo marca P2/P3. |

### 5.4 Riesgos específicos
1. **Plan sintetizado ≠ plan científicamente válido.** Un compositor sobre `reads_writes` puede producir secuencias ejecutables pero metodológicamente absurdas; solo `RUL`/`STD` y claims verificados lo impiden y hoy son pocos. Mantener el principio del doc: *síntesis = candidato, verificación = autoridad, publicación = humana*.
2. **Efecto ilusión de sofisticación:** deliberar sobre un conocimiento de 4 métodos aporta menos que añadir 20 métodos y 100 reglas curadas/destiladas.
3. **Competencia con la fábrica de conocimiento por atención** (el propio doc lo lista como riesgo "sobreingeniería antes de completar M0–M9").

### 5.5 Recomendación
**Viable como evolución, no como siguiente paso.** Orden propuesto:

1. **Fase 0 (ya):** cerrar C1–C4 (incluye pruebas sobre PG y primera ingesta K4).
2. **Fase 1:** subir el contenido: ≥ 10 `MTH` y ≥ 60 reglas procedentes de destilados/trazas, con revisión. Medir qué falta realmente (preguntas que el agente no puede resolver) — esos fallos son los requisitos reales del planificador.
3. **Fase 2 (DE-lite, ~1 hito):** `csk_plan` con selección de método por aplicabilidad + composición hacia atrás sobre `reads_writes` + verificación con el evaluador existente + replanificación tras `csk_observe`. Un ADR (ADR-DE-02/03 fusionados), un benchmark sintético y uno real de `camera_calibration`.
4. **Fase 3 (condicional):** CBR y evaluación multiobjetivo solo si K5 tiene ≥ N episodios comparables.
5. Posponer sine die L6/L7 (SMT, MCTS) hasta que haya evidencia de que L0–L5 no bastan.

Ajustes al documento: mover a `docs/design/` (ruta sugerida), reconciliar §0.1 con esta auditoría, reducir DE0–DE11 a DE0–DE4 como compromiso y marcar el resto "opciones", y añadir a cada DE un criterio de *no continuar*.

---

## 6. Plan de ajustes priorizado

| Prio | Tarea | Esfuerzo orientativo |
|---|---|---|
| P0 | Corregir fail-open en `check_step`/`validate_plan` + test de regresión | horas |
| P0 | Parametrizar tests de motor por backend (Memory + Postgres); arreglar `lang`, RLS en relaciones/traducciones, pool | 1–2 días |
| P0 | Decidir y alinear contrato app↔servidor (`csk_*` vs compat v1); corrida real de agente | 2–4 días |
| P0 | Commit del trabajo pendiente; eliminar/generar `server/app_src` en build | horas |
| P1 | ids globales de `CLM`; `build_release_from_staging.py`; embeddings (D3); búsqueda SQL híbrida + K4 en `csk_lookup` | 1 semana |
| P1 | Gold set parcial + benchmark de modelos + ADR antes de destilar los 46 restantes | 1–2 días tuyos + ejecución |
| P1 | Flujo de revisión de claims (`pending_visual_check → verified`) y claims→candidatos de regla | 3–5 días |
| P1 | Mover conocimiento curado de `knowledge_m5/m9.py` a ficheros de datos + import | 1–2 días |
| P2 | Exportador de la app: descripciones en inglés; validador de idioma de campos canónicos | 1 día |
| P2 | Selección de método por aplicabilidad; `next_actions` con dependencias | 2–3 días |
| P2 | Actualizar README/HISTORY/Roadmap con estado verificable por nivel de prueba | horas |
| P3 | DE-lite (Fase 2 del §5.5) | tras contenido |
