# Metron CSK v2 — Diseño del sistema de conocimiento y procedimientos para agentes

> **Propósito.** Metron CSK es la fuente primaria de conocimiento, reglas y procedimientos que un agente consulta por MCP para operar las aplicaciones del laboratorio de imagen (`camera_calibration`, `imageqa` y las siguientes) con lógica verificable, no con improvisación.
> **Consumidor único.** Un agente. Ningún humano lo usa de forma directa. Las respuestas se diseñan para ser leídas, ejecutadas y verificadas por una máquina, con texto explicativo suficiente para que el agente informe al usuario.
> **Estado.** Propuesta de diseño para una reescritura sin retrocompatibilidad. Parte de las conclusiones de `analisis_metron_para_agentes.md`.

---

## 1. Qué debe poder hacer el agente

Estas son las seis capacidades que el sistema debe garantizar. Cada decisión de diseño de este documento se justifica contra ellas.

| # | Capacidad | Ejemplo con el caso de referencia |
|---|---|---|
| C1 | **Encontrar** el procedimiento adecuado a una tarea en lenguaje natural | "Crear un perfil desde una multicaptura con luz normal y polarizada" → método de multicaptura polarizada, no el de una sola toma |
| C2 | **Instanciar** el procedimiento con el contexto real | Pasos con herramienta MCP concreta, argumentos resueltos, datos que faltan y puntos donde debe intervenir el usuario |
| C3 | **Decidir con reglas** qué es aplicable ahora, qué está bloqueado y por qué | "No se puede ejecutar la fusión: faltan al menos 2 capturas con polarización distinta" |
| C4 | **Verificar** cada resultado y el plan antes de ejecutar | Umbrales, restricciones normativas y consistencia de datos, de forma determinista |
| C5 | **Interpretar** resultados y diagnosticar problemas | "La CV agrupada empeora frente al ajuste: sobreajuste probable; acciones posibles…" |
| C6 | **Explicar y dejar traza** de cada decisión | Qué hechos activaron qué regla, con qué fuente científica o normativa |

Y una séptima obligación, que cierra el ciclo: **aprender** de lo que ocurre (C7). Las ejecuciones del agente y de los operadores alimentan la mejora de los procedimientos.

---

## 2. Principios de diseño

1. **Neuro-simbólico con frontera nítida.** El agente (neuronal) interpreta la intención, elige entre opciones y redacta. Metron (simbólico) decide aplicabilidad, cumplimiento, umbrales y orden. Ninguna decisión normativa ni de seguridad depende de un modelo de lenguaje.
2. **Todo lo que el agente ejecuta tiene contrato.** Cada paso de un procedimiento referencia una **capacidad** con esquema de entrada y salida generado desde el servidor MCP real, no escrito a mano.
3. **Estado explícito.** El mundo se describe con **variables de estado tipadas** (`raw_loaded`, `target_geometry_confirmed`…). Las precondiciones, los efectos, las reglas y las métricas hablan el mismo vocabulario.
4. **Lógica de cuatro valores, con política fail-closed.** Cada predicado evalúa a `true`, `false`, `unknown` o `error`. Un `unknown` o `error` en una regla de seguridad o conformidad nunca equivale a "pasa".
5. **Conocimiento inmutable y versionado.** Una versión de una entidad no se modifica. Una publicación (*release*) es un conjunto reproducible de versiones.
6. **Proveniencia obligatoria.** Cada afirmación operativa (umbral, orden, parámetro por defecto) enlaza con evidencia: fuente bibliográfica destilada, norma o experimento trazado.
7. **El procedimiento ejecutable se deduce de datos, no de descripciones.** Se minan trazas que ya contienen parámetros, estados y resultados, y se contrastan con los contratos de las capacidades.
8. **Diseñado para ventana de contexto limitada.** Respuestas compactas, paginables, con niveles de detalle y sin prosa de relleno.
9. **Producción solo ve lo revisado.** `draft` y `pending` no se sirven salvo canal de staging explícito.
10. **Humano en el bucle como paso de primera clase.** Los puntos donde debe actuar el usuario (cargar un RAW, marcar esquinas) son pasos del procedimiento con tipo propio, no excepciones.
11. **Inglés canónico, traducciones derivadas.** Todo el conocimiento se escribe y se versiona en inglés. El castellano (y futuros idiomas) son traducciones trazables a una versión concreta del original. Detalle y justificación en la sección 17.

---

## 3. Qué se conserva y qué se rehace

### 3.1 Se aprovecha

| Activo actual | Uso en v2 |
|---|---|
| Fuentes bibliográficas destiladas (`SRC-*` ↔ `DOC-*`, capa L4 desde Zotero) | Base de evidencia. Se importan con su identidad, localizadores y estado de verificación. Se re-ingestan en el nuevo esquema. |
| ATBD canónicos (`DOC-*` L3: ISO 19264-1, FADGI, Metamorfoze, ATBD-02 multicaptura…) | Fundamento de reglas y umbrales. Se descomponen en **afirmaciones operativas** enlazadas a reglas. |
| Catálogo L1 (`ALG`, `MET`, `VAR`, `PAR`, `TRF`, `VAL`, `PIP`) y su extractor desde `core/algorithm_catalog.py` | Base del léxico: variables, métricas, algoritmos y parámetros. |
| Hipótesis diagnósticas (`DIA-*`), reglas (`RUL-*`), paquetes normativos (`STD-*`) | Se migran, se tipan sus predicados y se enlazan con métricas reales. |
| Playbooks de panel (`DOC-*` L2) | Se conservan como **documentación de apoyo** y fuente para extraer recetas, enlazados a capacidades. |
| Controles de UI (`ui_controls`) | Se conservan como mapa `control ↔ capacidad MCP`, útil para dirigir al usuario cuando haga falta intervención manual. |
| `metron_mining/` (ingestión, reconstrucción, descubrimiento, decisiones, resultados, validación) | Se mantiene la arquitectura por módulos; se rehace el contrato de salida y la extracción (sección 10). |
| `pipelines/validate_csk.py`, plantillas, ledger de ids, `execution-plan.schema.json` | Se conservan los conceptos y se amplía lo que validan. |
| Evidencia de la traza de `camera_calibration` (`events.jsonl`, estados, decisiones, resultados) | Materia prima de la minería v2. |

### 3.2 Se descarta o se reconstruye

| Elemento | Motivo |
|---|---|
| Esquema PostgreSQL actual (`entities` con `payload JSONB` como única estructura) | No expresa lógica. Sin FK, sin visibilidad ni estado como columnas. |
| `PRT-000005` y los `OPR-*` de nivel GUI | Son descripciones de trazas humanas, sin contrato ejecutable. |
| Evaluador de predicados basado en `ast` de Python con fallo silencioso | Se sustituye por un evaluador de AST JSON de cuatro valores. |
| Reglas normativas codificadas en `audit_compliance` | Se mueven a datos. |
| Búsqueda por OR de tokens ASCII | Se sustituye por recuperación híbrida con normalización de acentos y embeddings. |
| `kaas_audit_log` sin usuario y mutable | Se sustituye por registro append-only con identidad. |

---

## 4. Arquitectura general

```mermaid
flowchart TB
  subgraph Lab["Aplicaciones del laboratorio"]
    A1["camera_calibration<br/>servidor MCP local"]
    A2["imageqa<br/>servidor MCP local"]
    TB["trace_bridge<br/>captura de trazas"]
  end

  subgraph Agent["Agente"]
    AG["LLM + herramientas MCP"]
  end

  subgraph Metron["Metron CSK v2"]
    GW["Gateway MCP / API<br/>sesiones, auth, entitlements"]
    subgraph Engine["Motor simbólico"]
      RET["Recuperación híbrida<br/>FTS + trigram + vector + grafo"]
      PLAN["Planificador de procedimientos"]
      LOGIC["Evaluador lógico<br/>4 valores + política"]
      INTERP["Intérprete de resultados<br/>reglas, diagnósticos, informes"]
      EXPL["Explicador<br/>trazas de derivación"]
    end
    DB[("PostgreSQL 17<br/>conocimiento + lógica + runtime")]
    subgraph Build["Fábrica de conocimiento (offline)"]
      CAPX["Extractor de capacidades<br/>desde el registro MCP"]
      ING["Ingesta documental<br/>Zotero → SRC/DOC"]
      MINE["Minería de trazas v2"]
      CUR["Curación + revisión"]
      VAL["Validador de release<br/>+ simulación"]
      PUB["Publicador atómico"]
    end
  end

  AG <--> A1
  AG <--> A2
  AG <--> GW
  A1 --> TB
  A2 --> TB
  GW --> Engine --> DB
  TB --> MINE
  A1 --> CAPX
  A2 --> CAPX
  CAPX --> CUR
  ING --> CUR
  MINE --> CUR
  CUR --> VAL --> PUB --> DB
  GW -->|"observaciones, resultados"| DB
  DB -->|"ejecuciones del agente"| MINE
```

**Tres planos.**
- **Plano de conocimiento** (lectura): entidades versionadas, documentos, reglas y procedimientos publicados en *releases*.
- **Plano de razonamiento** (cálculo sobre el conocimiento): recuperación, planificación, evaluación y explicación. Es determinista y sin estado propio; trabaja con la sesión del agente.
- **Plano de ejecución** (escritura append-only): sesiones, hechos observados, disparos de reglas, planes y resultados de pasos. Retroalimenta a la minería.

El agente **no** ejecuta herramientas a través de Metron. Metron aconseja, verifica e interpreta. Las herramientas se ejecutan en el MCP de cada aplicación, que sigue siendo la única vía de actuación sobre el laboratorio. Esto mantiene la responsabilidad separada y evita que Metron dependa de la disponibilidad de las apps.

---

## 5. Modelo de conocimiento

### 5.1 Capas de conocimiento

Se conserva la separación L1–L4 y se añade la capa lógica explícita.

| Capa | Contenido | Origen | Quién la consume |
|---|---|---|---|
| **K1 Contratos** | Capacidades MCP, variables de estado, métricas, parámetros, algoritmos | **Generado** desde el registro MCP y `algorithm_catalog.py`, y verificado en CI | Planificador, evaluador |
| **K2 Lógica** | Reglas, restricciones, normas (`STD`), diagnósticos (`DIA`), plantillas de informe | Curado a partir de ATBD y normas; validado contra K1 | Evaluador, intérprete |
| **K3 Procedimiento** | Objetivos, métodos, pasos, ramas, puertas de aceptación | Minado + curado; validado y simulado | Planificador |
| **K4 Fundamento** | Fuentes destiladas, ATBD, afirmaciones operativas | Zotero + destilación asistida en `staging/` | Explicador, citas |
| **K5 Experiencia** | Estadísticas de ejecución por método, variantes observadas | Runtime + minería | Ranking, confianza |

### 5.2 Tipos de entidad

Se mantienen los identificadores inmutables `PREFIJO-000001` y la política bilingüe ES/EN. Cambia el **significado** de algunos tipos y se añaden otros.

| Prefijo | Tipo | Cambio respecto al actual |
|---|---|---|
| `APP` | Aplicación registrada y su versión de contrato | Nuevo |
| `CAP` | **Capacidad** (herramienta MCP) con esquema, condiciones, errores | Se regenera desde el servidor MCP |
| `VAR` | **Variable de estado** o de dato, con tipo, dominio, unidad | Se amplía: pasa a ser el vocabulario lógico |
| `MET` | Métrica con definición, rango esperable y relación con la salida de una capacidad | Se enlaza con campos de salida |
| `ALG`, `PAR`, `TRF` | Algoritmo, parámetro, transformada | Sin cambios de fondo |
| `RUL` | **Regla** con predicado en AST, acción y política `on_unknown` | Tipada y evaluable |
| `STD` | Paquete normativo: conjunto de reglas con ámbito y autoridad | Se compone de `RUL` |
| `DIA` | Hipótesis diagnóstica: síntomas observables → causas → comprobaciones → remedios | Estructurada, con predicados |
| `GOL` | **Objetivo** del laboratorio (`create_profile`, `validate_profile`, `diagnose_uniformity`…) con variantes | Nuevo |
| `MTH` | **Método**: procedimiento para un objetivo y un contexto de aplicabilidad | Sustituye a `PRT` |
| `RPT` | Plantilla de informe estructurado | Nuevo |
| `SRC`, `DOC` | Fuente y documento destilado (L4) y ATBD (L3) | Se conservan |
| `CLM` | **Afirmación operativa** extraída de un `DOC` (umbral, convención, condición de uso) con localizador | Nuevo: puente entre texto y reglas |
| `EXP`, `EVD` | Experimento y evidencia trazada | Se conservan, con enlace a ejecuciones |

### 5.3 Relaciones tipadas

Las relaciones pasan a ser una tabla con tipos cerrados y restricciones. Algunas de las más importantes:

| Relación | Significado |
|---|---|
| `MTH --achieves--> GOL` | El método cumple el objetivo |
| `MTH.step --invokes--> CAP` | Paso del método → capacidad |
| `CAP --reads/writes--> VAR` | Qué variables de estado consume y modifica |
| `CAP --emits--> MET` | La salida contiene la métrica |
| `RUL --constrains--> VAR/MET/CAP` | Alcance de la regla |
| `RUL --grounded_in--> CLM` | Fundamento textual |
| `CLM --extracted_from--> DOC`, `DOC --distills--> SRC` | Cadena de evidencia |
| `DIA --triggered_by--> RUL`, `DIA --remedied_by--> MTH/CAP` | Diagnóstico y remedio |
| `STD --composed_of--> RUL` | Norma |
| `MTH --evidenced_by--> EVD` | Soporte empírico |

---

## 6. Esquema PostgreSQL 17 (v2)

### 6.1 Decisiones

- **Versiones inmutables + releases como conjuntos.** Una entidad tiene filas de versión que no se actualizan. Una *release* enumera qué versión de cada entidad contiene. Evita duplicar toda la base en cada publicación y permite comparar releases.
- **Columnas para lo que se filtra, `JSONB` para lo que se lee.** `status`, `visibility`, `kind`, `app_ids`, `product_modules` son columnas con `CHECK`. El contenido detallado queda en `jsonb` validado contra esquema.
- **Integridad real.** Claves foráneas compuestas, enums con `CHECK` o tipos `ENUM`, y restricciones en las tablas de lógica.
- **Cuatro dominios de esquema:** `csk_core` (conocimiento), `csk_logic` (símbolos), `csk_runtime` (ejecución, append-only) y `csk_gov` (usuarios, licencias y auditoría).
- **Extensiones:** `vector`, `pg_trgm`, `unaccent`, `btree_gin`.
- **Seguridad a nivel de fila (RLS)** para visibilidad, estado y módulo, de modo que ninguna consulta pueda saltarse la exposición.

### 6.2 `csk_core`: identidad, versiones y releases

```sql
CREATE SCHEMA csk_core;

CREATE TYPE csk_core.entity_kind AS ENUM
 ('app','capability','variable','metric','algorithm','parameter','transform',
  'rule','standard','diagnostic','goal','method','report_template',
  'source','document','claim','experiment','evidence');
CREATE TYPE csk_core.review_status AS ENUM ('draft','in_review','reviewed','published','deprecated');
CREATE TYPE csk_core.visibility AS ENUM ('public','licensed','internal');
CREATE TYPE csk_core.exposure AS ENUM ('full','bounded','decision_only','eval_only');

CREATE TABLE csk_core.entities (            -- identidad estable
  entity_id    text PRIMARY KEY CHECK (entity_id ~ '^[A-Z]{3}-[0-9]{6}$'),
  kind         csk_core.entity_kind NOT NULL,
  slug         text NOT NULL UNIQUE,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE csk_core.entity_versions (      -- INMUTABLE
  entity_id    text NOT NULL REFERENCES csk_core.entities,
  version      text NOT NULL,
  status       csk_core.review_status NOT NULL,
  visibility   csk_core.visibility NOT NULL,
  exposure     csk_core.exposure NOT NULL,
  app_ids      text[] NOT NULL DEFAULT '{}',
  product_modules text[] NOT NULL DEFAULT '{}',
  domains      text[] NOT NULL DEFAULT '{}',
  label_es text NOT NULL, label_en text NOT NULL,
  summary_es text NOT NULL, summary_en text NOT NULL,
  body         jsonb NOT NULL,              -- validado contra el JSON Schema del kind
  body_sha256  text NOT NULL,
  review       jsonb NOT NULL,              -- revisor, fecha, nivel de verificación
  ip_clearance text NOT NULL,
  search_text  text GENERATED ALWAYS AS
     (unaccent(label_es||' '||label_en||' '||summary_es||' '||summary_en)) STORED,
  fts_es tsvector GENERATED ALWAYS AS (to_tsvector('spanish', unaccent(label_es||' '||summary_es))) STORED,
  fts_en tsvector GENERATED ALWAYS AS (to_tsvector('english', label_en||' '||summary_en)) STORED,
  embedding    vector(1024),                -- modelo multilingüe, ES/EN
  PRIMARY KEY (entity_id, version)
);
CREATE INDEX ON csk_core.entity_versions USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON csk_core.entity_versions USING gin (fts_es);
CREATE INDEX ON csk_core.entity_versions USING gin (fts_en);
CREATE INDEX ON csk_core.entity_versions USING gin (search_text gin_trgm_ops);
CREATE INDEX ON csk_core.entity_versions USING gin (app_ids);

CREATE TABLE csk_core.releases (
  release_id   text PRIMARY KEY,
  channel      text NOT NULL CHECK (channel IN ('staging','production','archived')),
  git_sha      text, manifest_sha256 text NOT NULL,
  capability_digest text,                   -- huella del conjunto de herramientas MCP soportado
  created_at   timestamptz NOT NULL DEFAULT now(), published_at timestamptz
);
CREATE TABLE csk_core.release_members (
  release_id text REFERENCES csk_core.releases ON DELETE CASCADE,
  entity_id text, version text,
  PRIMARY KEY (release_id, entity_id),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions
);
CREATE TABLE csk_core.channel_pointers (
  channel text PRIMARY KEY CHECK (channel IN ('staging','production')),
  release_id text NOT NULL REFERENCES csk_core.releases,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE csk_core.relations (
  release_id text, src_id text, rel_type text, dst_id text,
  attrs jsonb NOT NULL DEFAULT '{}',        -- orden, rol, condición
  PRIMARY KEY (release_id, src_id, rel_type, dst_id),
  FOREIGN KEY (release_id, src_id) REFERENCES csk_core.release_members,
  FOREIGN KEY (release_id, dst_id) REFERENCES csk_core.release_members
);
CREATE INDEX ON csk_core.relations (release_id, dst_id, rel_type);
```

> [!NOTE]
> Las columnas `label_es/label_en/summary_es/summary_en` y `fts_es/fts_en` de este DDL son la forma bilingüe fija. Con la política de idioma de la sección 17 se sustituyen por columnas canónicas en inglés (`label`, `summary`) y una tabla de traducciones, de modo que añadir un idioma no exija cambios de esquema.

Una vista `csk_core.v_live` une el puntero del canal con los miembros de la release y **solo** expone filas con `status IN ('reviewed','published')` en producción. Las políticas RLS la usan, de modo que los servicios nunca consultan las tablas base.

### 6.3 `csk_core`: documentos, fuentes y afirmaciones

```sql
CREATE TABLE csk_core.documents (
  document_id text, version text, layer text CHECK (layer IN ('L2','L3','L4')),
  doc_type text, language text CHECK (language IN ('es','en')),
  source_id text, verification_level text NOT NULL,
  frontmatter jsonb NOT NULL, PRIMARY KEY (document_id, version)
);
CREATE TABLE csk_core.chunks (
  chunk_id text PRIMARY KEY, document_id text, doc_version text, anchor_id text NOT NULL,
  language text NOT NULL, heading text, ordinal int, content text, content_sha256 text,
  printed_locator text,                     -- sección, ecuación, tabla, página impresa
  fts tsvector, embedding vector(1024),
  FOREIGN KEY (document_id, doc_version) REFERENCES csk_core.documents
);
CREATE INDEX ON csk_core.chunks USING hnsw (embedding vector_cosine_ops);

-- Afirmación operativa extraída de un documento: umbral, convención, condición de uso
CREATE TABLE csk_core.claims (
  claim_id text PRIMARY KEY,                -- CLM-xxxxxx
  chunk_id text REFERENCES csk_core.chunks,
  claim_kind text CHECK (claim_kind IN ('threshold','convention','precondition','limitation','definition','procedure_hint')),
  statement_es text, statement_en text,
  formal jsonb,                             -- forma lógica si existe (AST)
  locator text NOT NULL,                    -- localizador impreso exacto
  verification_level text NOT NULL          -- pending_visual_check | verified
);
```

Las afirmaciones son el **puente entre texto científico y reglas**. Una regla de umbral enlaza a una o más afirmaciones verificadas. El estado `pending_visual_check` impide que una afirmación respalde una regla publicada.

### 6.4 `csk_logic`: el lado simbólico

```sql
CREATE SCHEMA csk_logic;

-- Vocabulario de estado: único lugar donde se declaran los nombres de variables lógicas
CREATE TABLE csk_logic.state_vars (
  var_name text PRIMARY KEY CHECK (var_name ~ '^[a-z][a-z0-9_.]*$'),
  entity_id text REFERENCES csk_core.entities,     -- VAR-*
  value_type text NOT NULL CHECK (value_type IN ('bool','int','float','enum','string','path','list','object')),
  enum_values text[], unit text, min_value float8, max_value float8,
  scope text CHECK (scope IN ('session','capture','dataset','model','profile','global')),
  source text CHECK (source IN ('app_state','tool_output','user_input','derived','config'))
);

-- Contrato de capacidad (herramienta MCP)
CREATE TABLE csk_logic.capabilities (
  entity_id text, version text,
  app_id text NOT NULL, tool_name text NOT NULL,
  app_version_range text NOT NULL,                  -- semver compatible
  input_schema jsonb NOT NULL, output_schema jsonb NOT NULL,
  autonomy text NOT NULL CHECK (autonomy IN ('read_only','reversible','irreversible','user_gate')),
  idempotent boolean NOT NULL, est_cost text,
  PRIMARY KEY (entity_id, version), UNIQUE (app_id, tool_name, version),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions
);
CREATE TABLE csk_logic.cap_reads_writes (
  cap_entity text, cap_version text, var_name text REFERENCES csk_logic.state_vars,
  mode text CHECK (mode IN ('reads','requires','writes','clears')),
  PRIMARY KEY (cap_entity, cap_version, var_name, mode)
);
CREATE TABLE csk_logic.cap_outputs (               -- campos de la salida que son métricas o hechos
  cap_entity text, cap_version text, json_path text,
  var_name text REFERENCES csk_logic.state_vars, metric_id text REFERENCES csk_core.entities,
  PRIMARY KEY (cap_entity, cap_version, json_path)
);
CREATE TABLE csk_logic.cap_errors (
  cap_entity text, cap_version text, error_code text,
  meaning_es text, remedy jsonb,                    -- acción simbólica o método remedio
  PRIMARY KEY (cap_entity, cap_version, error_code)
);

-- Reglas
CREATE TABLE csk_logic.rules (
  entity_id text, version text,
  scope text CHECK (scope IN ('applicability','precondition','acceptance','compliance','interpretation','safety')),
  predicate jsonb NOT NULL,                         -- AST JSON validado (sección 7)
  on_true  text NOT NULL, on_false text NOT NULL,
  on_unknown text NOT NULL DEFAULT 'block' CHECK (on_unknown IN ('block','warn','ask','ignore')),
  severity text NOT NULL CHECK (severity IN ('info','warn','error','block')),
  message_es text NOT NULL, message_en text NOT NULL,
  std_entity text, PRIMARY KEY (entity_id, version),
  CHECK (scope NOT IN ('safety','compliance') OR on_unknown IN ('block','ask'))   -- fail-closed forzado
);
CREATE TABLE csk_logic.rule_vars (rule_entity text, rule_version text, var_name text REFERENCES csk_logic.state_vars,
  PRIMARY KEY (rule_entity, rule_version, var_name));          -- derivada del AST en la publicación
CREATE TABLE csk_logic.rule_grounds (rule_entity text, rule_version text, claim_id text REFERENCES csk_core.claims,
  PRIMARY KEY (rule_entity, rule_version, claim_id));

-- Diagnósticos
CREATE TABLE csk_logic.diagnostics (
  entity_id text, version text,
  symptoms jsonb NOT NULL,                          -- predicados sobre métricas y hechos
  causes jsonb NOT NULL,                            -- lista ordenada con probabilidad cualitativa
  discriminating_checks jsonb NOT NULL,             -- qué capacidad ejecutar para confirmar
  remedies jsonb NOT NULL,                          -- métodos o acciones
  PRIMARY KEY (entity_id, version)
);
```

### 6.5 `csk_logic`: objetivos y procedimientos

```sql
CREATE TABLE csk_logic.goals (
  entity_id text, version text, app_id text,
  intent_keywords_es text[], intent_keywords_en text[],
  example_requests_es text[], example_requests_en text[],
  required_context jsonb,                           -- qué hay que preguntar o inferir
  output_kinds text[],                              -- artefactos que produce (DCP, CAL, ICC, informe…)
  PRIMARY KEY (entity_id, version)
);

CREATE TABLE csk_logic.methods (
  entity_id text, version text, goal_entity text,
  applicability jsonb NOT NULL,                     -- predicado AST
  exclusions jsonb NOT NULL DEFAULT '[]',
  origin text CHECK (origin IN ('mined','curated','agent_validated')),
  min_autonomy text,
  report_template text,                             -- RPT-*
  confidence jsonb,                                 -- nº de sesiones, tasa de éxito, N de agentes
  PRIMARY KEY (entity_id, version)
);
CREATE TABLE csk_logic.method_steps (
  method_entity text, method_version text, step_id text,
  step_kind text CHECK (step_kind IN ('capability','user_gate','decision','sub_method','checkpoint')),
  intent text NOT NULL,                             -- etiqueta semántica estable
  capability_any_of text[],                         -- alternativas CAP-*
  default_args jsonb, arg_bindings jsonb,           -- de dónde sale cada argumento (hecho, usuario, constante)
  guard jsonb,                                      -- cuándo aplica
  optional boolean NOT NULL DEFAULT false,
  acceptance jsonb, on_fail jsonb,
  PRIMARY KEY (method_entity, method_version, step_id)
);
CREATE TABLE csk_logic.method_edges (
  method_entity text, method_version text, src_step text, dst_step text,
  condition jsonb, edge_kind text CHECK (edge_kind IN ('seq','branch','loop','fallback'))
);
```

El método es un **grafo con guardas**, no una lista. Admite ramas por contexto (RAW frente a TIFF, carta clásica frente a SG), bucles acotados (reintentar detección de carta) y fallback tipado.

### 6.6 `csk_runtime`: ejecución (solo inserción)

```sql
CREATE SCHEMA csk_runtime;
CREATE TABLE csk_runtime.sessions (
  session_id uuid PRIMARY KEY, user_id uuid NOT NULL, client_id text NOT NULL,
  agent_id text, app_id text, app_version text, capability_digest text,
  release_id text NOT NULL, autonomy_level int NOT NULL, started_at timestamptz DEFAULT now()
);
CREATE TABLE csk_runtime.facts (                    -- memoria de trabajo
  session_id uuid, seq bigint GENERATED ALWAYS AS IDENTITY, var_name text REFERENCES csk_logic.state_vars,
  value jsonb NOT NULL, source text, evidence_ref text, observed_at timestamptz DEFAULT now(),
  PRIMARY KEY (session_id, seq)
);
CREATE TABLE csk_runtime.plans (
  plan_id uuid PRIMARY KEY, session_id uuid, method_id text, method_version text,
  release_id text NOT NULL, plan jsonb NOT NULL, plan_hash text NOT NULL,
  verdict text CHECK (verdict IN ('valid','invalid','inconclusive')), verdict_detail jsonb,
  created_at timestamptz DEFAULT now(), UNIQUE (release_id, plan_hash, session_id)
);
CREATE TABLE csk_runtime.evaluations (              -- cada disparo de regla
  eval_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, session_id uuid, plan_id uuid,
  rule_id text, rule_version text, result text CHECK (result IN ('true','false','unknown','error')),
  inputs jsonb, outcome text, evaluated_at timestamptz DEFAULT now()
);
CREATE TABLE csk_runtime.step_runs (
  plan_id uuid, step_id text, attempt int, capability_id text, args jsonb,
  result_summary jsonb, error_code text, state_after jsonb, acceptance_result text,
  started_at timestamptz, ended_at timestamptz, PRIMARY KEY (plan_id, step_id, attempt)
);
CREATE TABLE csk_runtime.outcomes (plan_id uuid PRIMARY KEY, final_status text, artifacts jsonb,
  quality jsonb, user_feedback text, reported_at timestamptz);
```

Todas las tablas de `csk_runtime` carecen de permisos `UPDATE/DELETE` para el rol del servicio. Las correcciones se registran como filas nuevas.

### 6.7 `csk_gov`: identidad, licencias y auditoría

- `users`, `clients` y `entitlements` (módulos por cliente) en lugar del único `internal_dev` actual. Roles: `agent`, `curator`, `publisher`, `admin`.
- `access_log` particionada por mes: usuario, sesión, herramienta, entidades devueltas, exposición aplicada y duración.
- RLS por `visibility`, `status`, `product_modules` y `exposure`: `eval_only` permite evaluar una regla sin revelar su predicado o umbral.

---

## 7. Lenguaje lógico

### 7.1 Predicados como AST JSON

Los predicados no son cadenas. Se almacenan como árbol validado contra un esquema cerrado, con un único evaluador.

```json
{"op": "and", "args": [
  {"op": "eq",  "var": "workflow_mode", "value": "RAW_TO_DCP"},
  {"op": "in",  "var": "target_layout", "values": ["classic", "colorchecker_sg"]},
  {"op": "ge",  "var": "capture_count", "value": 2},
  {"op": "exists_distinct", "var": "capture.polarization", "min": 2}
]}
```

- **Operadores cerrados:** `and, or, not, eq, ne, lt, le, gt, ge, in, between, exists, exists_distinct, contains, count, all, any, implies` (`contains`: ADR 0009).
- **Resultado:** `true | false | unknown | error`, con lógica de Kleene para los tres primeros. `error` indica predicado mal formado o tipo incompatible, y nunca se degrada a `unknown`.
- **Política por uso.** Cada regla declara `on_unknown`. Para `safety` y `compliance` solo se permite `block` o `ask`. Lo impone un `CHECK` en la tabla.
- **Validación en publicación.** Toda variable debe existir en `state_vars` con tipo compatible, todo valor de enum debe pertenecer a su dominio y toda comparación debe respetar unidades.
- **Explicación.** El evaluador devuelve el **árbol de evaluación** (qué hijo dio qué valor y qué hecho faltó), no solo el resultado.

### 7.2 Efectos y pasos

Los efectos de una capacidad son asignaciones tipadas (`{"var":"raw_loaded","set":true}`), no cadenas. Esto permite simular el plan sin ejecutarlo: propagar efectos, comprobar guardas y detectar bloqueos antes de actuar.

---

## 8. Motor de razonamiento

### 8.1 Recuperación híbrida (C1)

1. **Normalización.** Minúsculas, `unaccent`, detección de idioma, expansión con alias bilingües.
2. **Candidatos por cuatro vías:** coincidencia exacta de ids o `tool_name`; FTS `es/en`; `pg_trgm` sobre texto normalizado; búsqueda vectorial HNSW sobre entidades y chunks.
3. **Fusión por RRF** (*reciprocal rank fusion*), con ajuste por tipo de entidad según la intención de la consulta: tarea → `GOL/MTH/CAP`; concepto → `VAR/MET/ALG/DOC`; problema → `DIA/RUL`.
4. **Expansión por grafo** acotada (1–2 saltos) para agrupar lo relacionado: un método, sus capacidades, reglas y documentos.
5. **Filtro de aplicabilidad:** los métodos candidatos se evalúan contra el contexto conocido.

### 8.2 Planificación (C2, C3)

Entrada: objetivo + contexto + (opcional) sesión con hechos.

1. Seleccionar el `GOL` y los `MTH` cuyo `applicability` es `true` o `unknown`.
2. Ordenar por especificidad (más condiciones satisfechas), evidencia (confianza) y coste.
3. Para el método elegido, **instanciar el grafo**: evaluar guardas con los hechos actuales, resolver `arg_bindings`, elegir la capacidad según `capability_any_of` y la versión de la app.
4. Simular los efectos para detectar pasos inalcanzables o datos que faltan.
5. Devolver el plan con: pasos ejecutables, pasos con `user_gate`, **preguntas pendientes** (`missing_context`), reglas aplicadas y alternativas descartadas con motivo.

### 8.3 Verificación (C4)

- **Antes de ejecutar:** validación estructural del plan, existencia y compatibilidad de capacidades con la versión de la app, tipos de los argumentos frente a `input_schema`, precondiciones, reglas de seguridad y orden.
- **Después de cada paso:** el agente envía el resultado; Metron extrae hechos y métricas según `cap_outputs`, evalúa `acceptance` y las reglas de interpretación, y devuelve el siguiente estado permitido.
- **Cierre:** reglas de conformidad (`STD`) con política fail-closed. El resultado es `PASS`, `FAIL` o `INCONCLUSIVE` (faltan datos), y esta última nunca se confunde con `PASS`.

### 8.4 Interpretación y diagnóstico (C5)

- Las métricas recibidas se comparan con **rangos y umbrales contextuales** (tipo de carta, modelo, ISO/FADGI aplicable).
- Los `DIA` se activan por **síntomas evaluados**, no por coincidencia de texto: cada hipótesis aporta su comprobación discriminante (una capacidad MCP concreta) y sus remedios.
- El informe se genera con una plantilla `RPT` rellenable: resumen, calidad por dimensión, problemas con severidad, causa probable, acción recomendada, limitaciones del método y referencias.
- Se separan siempre tres tipos de afirmación: **comportamiento implementado**, **afirmación de la literatura** y **limitación abierta**.

### 8.5 Explicación (C6)

Cada decisión se acompaña de: reglas evaluadas con su resultado y los hechos usados, afirmaciones (`CLM`) y fuentes que las respaldan, y la versión de release. El agente puede citar el fundamento sin mostrar identificadores internos al usuario, y la auditoría reconstruye la decisión íntegra.

---

## 9. Interfaz del agente (API y herramientas MCP)

Se expone un servidor MCP de Metron propio, además de las herramientas `knowledge_*` que cada aplicación decida federar. Todas las respuestas son JSON compacto, con `release_id`, `capability_digest` y un campo `detail_level` (`brief`, `standard`, `full`).

### 9.1 Ciclo de sesión

| Herramienta | Función |
|---|---|
| `csk_open_session(app_id, app_version, tool_manifest_digest, autonomy_level)` | Abre una sesión. Metron comprueba que el conjunto de herramientas de la app es compatible con la release. Devuelve avisos de herramientas desconocidas u obsoletas. |
| `csk_observe(session_id, facts[])` | Registra hechos medidos (estado de la app, salidas de herramientas, respuestas del usuario). Valida tipo y dominio. |
| `csk_close_session(session_id, outcome)` | Cierra y registra el resultado y la valoración. |

### 9.2 Descubrimiento y planificación

| Herramienta | Función |
|---|---|
| `csk_find_procedure(goal_text, context?, k)` | Devuelve los `GOL/MTH` candidatos con `why_matched`, `why_excluded`, `missing_context` y confianza. |
| `csk_plan(session_id, method_id?, goal?)` | Plan instanciado (sección 8.2). |
| `csk_next_actions(session_id)` | Acciones permitidas ahora, bloqueadas con motivo y datos que faltan. Permite reorientarse a mitad de camino. |
| `csk_explore(entity_id, hops?, kinds?)` | Navegación por grafo: de un método a sus capacidades, reglas, documentos y diagnósticos. |

### 9.3 Verificación e interpretación

| Herramienta | Función |
|---|---|
| `csk_validate_plan(plan)` | Resultado `valid/invalid/inconclusive` con violaciones y advertencias estructuradas. |
| `csk_check_step(session_id, step_id, result)` | Registra el resultado de un paso, evalúa `acceptance` y reglas, devuelve el nuevo estado. |
| `csk_evaluate(rule_or_std_id, facts)` | Evalúa una regla o norma concreta. Respeta `eval_only` (el agente recibe veredicto y acción, no el umbral). |
| `csk_interpret(session_id, scope)` | Hallazgos estructurados sobre los resultados acumulados. |
| `csk_diagnose(session_id, symptoms?)` | Hipótesis ordenadas, comprobaciones discriminantes y remedios. |
| `csk_report(session_id, template?)` | Informe estructurado para el usuario. |

### 9.4 Conocimiento de apoyo

| Herramienta | Función |
|---|---|
| `csk_lookup(query, kinds?, lang?)` | Búsqueda híbrida con resultados tipados. |
| `csk_get(entity_id, view)` | Vistas: `card` (resumen), `contract` (esquemas y condiciones), `evidence` (fuentes y afirmaciones), `full`. |
| `csk_get_section(document_id, anchor)` | Sección anclada de un documento. |
| `csk_describe_vocabulary(app_id)` | Variables de estado, operadores y unidades admitidas. El agente deja de adivinar nombres. |
| `csk_explain(eval_id | plan_id)` | Traza de derivación completa. |

### 9.5 Reglas de contrato de la API
- **Nada de claves ignoradas.** Una clave de contexto desconocida produce `unknown_keys` en la respuesta, nunca un descarte silencioso.
- **Errores accionables.** Cada error indica qué falta, el esquema esperado y un ejemplo.
- **Idempotencia** de `csk_observe` mediante clave de operación.
- **Orquestación mínima.** El agente puede completar el caso de referencia con unas 8–12 llamadas a Metron, sin cargar documentos enteros.

---

## 10. Minería de trazas v2

### 10.1 Diagnóstico del enfoque actual
La traza de `camera_calibration` ya contiene estados, parámetros y resultados. El minero actual conserva solo la secuencia de operaciones. El rediseño convierte la traza en **conocimiento de control** (precondiciones, efectos, parámetros, decisiones, umbrales) y evita producir listas de nombres sin contrato.

### 10.2 Cambios en la captura (`trace_bridge`)
- **Identidad de la acción:** `capture_origin` (`gui`, `mcp_tool`, `cli`), `tool_name` y `capability_id` cuando exista, y `actor` (operador, agente, asesor determinista).
- **Parámetros completos** solicitados, efectivos y por defecto resueltos (ya existe) con **esquema de versión**.
- **Estado antes y después** con el mismo vocabulario que `state_vars` (se alinean los nombres de `facts` con el registro lógico).
- **Resultado estructurado:** métricas con su ruta JSON, estado científico y errores con código.
- **Intención declarada** (`objective`, ya presente y hoy `null`): el agente debe rellenarla con el `goal` de Metron. Así cada sesión queda **etiquetada con su objetivo**.
- **Contexto de captura:** tipo de fuente (`RAW/TIFF`), carta, nº de capturas, polarización, iluminante, cámara. Hoy está en artefactos; se promueve a hechos de sesión.
- **Referencia de plan:** `plan_id` y `step_id` cuando la acción forma parte de un plan de Metron.

### 10.3 Etapas del pipeline

| Etapa | Entrada → Salida | Técnica | Determinista |
|---|---|---|---|
| **M0 Ingesta** | Directorio de traza → eventos y proyecciones validados | Lector canónico, saneado y puerta de calidad (existente) | Sí |
| **M1 Normalización** | Eventos → acciones tipadas con vocabulario de v2 | Mapa `operación ↔ capacidad ↔ variables` | Sí |
| **M2 Segmentación** | Sesión → episodios por objetivo | Etiqueta de objetivo + cortes por cambios de estado | Sí |
| **M3 Inferencia de condiciones** | Pares `estado_antes/estado_después` → precondiciones y efectos | Diferencia de hechos, mínima precondición compartida entre sesiones | Sí |
| **M4 Descubrimiento de proceso** | N episodios del mismo objetivo → modelo de proceso con variantes | Inductive miner / DFG con filtros de frecuencia; ramas y opcionales | Sí |
| **M5 Parámetros y decisiones** | Argumentos y resultados → `default_args`, rangos, reglas de decisión | Distribución por parámetro; árboles de decisión sobre hechos; separación valor por defecto frente a valor elegido | Sí |
| **M6 Resultados y calidad** | Resultados → etiqueta de éxito, fronteras de Pareto | Métricas de calidad con validación independiente frente a ajuste de entrenamiento (ya modelado) | Sí |
| **M7 Síntesis de candidato** | Todo lo anterior → `MethodCandidate` en `staging/` | Plantillas deterministas; evidencia enlazada con localizador exacto | Sí |
| **M8 Asistencia de lenguaje** | Candidato → etiquetas y descripciones en inglés canónico, sugerencias de reglas (traducción posterior según la sección 17) | Modelo local con `temperature=0`, JSON estructurado, solo en `staging/` | No, siempre revisable |
| **M9 Verificación** | Candidato → informe de ejecutabilidad | Resolución contra capacidades, simulación de efectos, `validate_plan` sobre contextos sintéticos | Sí |
| **M10 Revisión y publicación** | Candidato verificado → entidades en el repositorio de conocimiento | Revisión humana; puerta de calidad | Sí |

### 10.4 Reglas de calidad de la minería
- **Un candidato no es un método.** Se requiere evidencia mínima: N sesiones con el mismo objetivo y variante, o marca `experimental`.
- **Ejecutabilidad obligatoria.** Sin capacidades resueltas, entradas y salidas completas, condiciones derivadas ni umbrales de aceptación, no se promueve.
- **Valor de ajuste no es validación.** Un método cuyo éxito solo se mide con error de entrenamiento no se publica como "validado".
- **Sesiones fallidas y abandonadas se mineran.** Producen conocimiento de recuperación (`DIA` y remedios) y contraejemplos.
- **Privacidad.** Se mantiene el saneado de rutas (`redacted://`) y no se publican datos de usuario.

### 10.5 Cierre del bucle con el agente
- Las ejecuciones guiadas por Metron generan trazas con `plan_id`. Los resultados (`csk_runtime.outcomes`) se mineran con prioridad.
- Un método pasa de `curated` a `agent_validated` cuando acumula ejecuciones exitosas verificadas por reglas de aceptación y por revisión puntual.
- Las divergencias entre plan y ejecución (pasos omitidos, argumentos distintos) producen propuestas de revisión.

---

## 11. Fábrica de conocimiento

### 11.1 Extracción de capacidades (K1)
- Un comando en la CI de cada aplicación exporta el **manifiesto de herramientas** (nombre, esquema de entrada y salida, descripción, errores, `read_only`) y su huella (`capability_digest`).
- Metron lo ingiere, genera o actualiza las entidades `CAP` y rellena `cap_reads_writes` y `cap_outputs` a partir de anotaciones en el propio servidor MCP (el servidor declara qué variables lee, escribe y qué campos de salida son métricas).
- **Regla de release:** toda herramienta del manifiesto tiene `CAP`, y todo `CAP` existe en el manifiesto. Un desfase bloquea la publicación.

### 11.2 Conocimiento documental (K4)
- Se reutilizan las fuentes de Zotero y los ATBD L3. Las destilaciones L4 se **rehacen** con el flujo de la sección 18 (registro estructurado con evidencia literal, auditoría con otra familia de modelo y render determinista) y se ingestan con chunks por idioma, localizador impreso y embeddings.
- **Extractor de afirmaciones (`CLM`)** en `staging/`: propone umbrales, convenciones y condiciones desde los chunks, con `verification_level: pending_visual_check`. Una afirmación solo respalda una regla publicada tras verificarse contra las páginas originales.
- Se conservan las reglas de higiene existentes: prosa impersonal, anclas semánticas en inglés, procedencia fuera del cuerpo, sin PDF en el repositorio.

### 11.3 Reglas, normas y diagnósticos (K2)
- Las `RUL`, `STD` y `DIA` actuales se migran a la forma tipada: predicados en AST, variables del vocabulario y métricas reales.
- Las reglas de conformidad que hoy están en Python pasan a datos.
- Cada diagnóstico se completa con comprobación discriminante (capacidad), remedio (método o acción) y reglas de activación.

### 11.4 Procedimientos (K3)
Dos vías, con el mismo contrato:
1. **Minado** (sección 10) para flujos que ya se han ejecutado.
2. **Curado** para familias sin trazas (por ejemplo multicaptura polarizada, validación normativa, recuperación de errores), escritos sobre el catálogo de capacidades y las afirmaciones verificadas, con `origin: curated` y estado `experimental` hasta la primera ejecución exitosa.

### 11.5 Validador y publicador de release
Comprobaciones bloqueantes antes de publicar:
- Esquemas JSON de cada `kind` y de los predicados.
- Integridad referencial: relaciones, variables, capacidades, afirmaciones.
- Cobertura de manifiesto MCP.
- Para cada `MTH`: simulación de efectos desde el estado inicial hasta el objetivo; sin pasos muertos ni bucles sin salida.
- Para cada `RUL`: variables en el vocabulario, política `on_unknown` válida, afirmaciones verificadas.
- Para cada `DIA`: comprobación discriminante resoluble.
- Suite de evaluación de agente superada (sección 13).
- Publicación atómica (cambio del puntero de canal en una transacción) y reversible.

---

## 12. Ejemplo extremo a extremo: perfil desde multicaptura con luz normal y polarizada

| # | Agente | Metron | Resultado |
|---|---|---|---|
| 1 | `csk_open_session(camera_calibration, v0.x, digest)` | Verifica compatibilidad. | Sesión, release, avisos |
| 2 | `get_session_overview` (MCP app) → `csk_observe(hechos)` | Valida y guarda `workflow_mode`, `capture_count=0`… | Hechos en memoria de trabajo |
| 3 | `csk_find_procedure("perfil con multicaptura luz normal y polarizada")` | RRF sobre `GOL/MTH`; evalúa aplicabilidad. | Método `MTH` multicaptura polarizada (aplicable con contexto pendiente), alternativas descartadas con motivo |
| 4 | `csk_plan(session)` | Instancia el grafo; detecta `capture_count` desconocido y puerta de usuario en etapas 01–02 si procede. | Plan: pasos con herramienta, argumentos, preguntas pendientes |
| 5 | Pregunta al usuario por la carpeta del proyecto y los filtros de polarización | — | Contexto completo |
| 6 | `csk_validate_plan(plan)` | Esquemas, precondiciones, reglas de seguridad. | `valid` o violaciones |
| 7 | Ejecuta `multicapture_load_project(...)` en el MCP de la app | — | Resultado de la herramienta |
| 8 | `csk_check_step(step, result)` | Extrae hechos (`selected_count`, polarizaciones distintas), evalúa la regla de físico `DoLP ≤ 1` (`eval_only`). | Siguiente paso permitido o diagnóstico |
| 9 | `multicapture_run_fusion(...)` y `csk_check_step` | Evalúa aceptación y reglas de interpretación. | Alerta de deriva por polarización cruzada con remedio |
| 10 | Pasos de muestreo, uniformidad, preparación, ajuste de modelos, validación, exportación | Cada resultado vuelve a Metron; aceptación por umbrales con fuente | Perfil exportado |
| 11 | `csk_interpret` + `csk_diagnose` | Hallazgos por dimensión (CV agrupada, uniformidad, saturación, round-trip, gamut), causa probable y acción | Hallazgos estructurados |
| 12 | `csk_report` | Plantilla `RPT` rellenada, con limitaciones (validación independiente o no) | Informe para el usuario |
| 13 | `csk_close_session` | Registra resultado y valoración | Datos para la minería |

---

## 13. Evaluación y criterios de aceptación

### 13.1 Suite de tareas de agente (CI)
Cada tarea define el contexto, el resultado esperado y las medidas.

1. Perfil `CAL`/`DCP` desde RAW y carta clásica.
2. Perfil desde multicaptura luz normal y polarizada.
3. Carta no detectada: recuperación.
4. Referencia ausente o carta que requiere referencia externa.
5. Interpretación de un perfil con CV agrupada degradada (problema sembrado).
6. Verificación normativa con datos incompletos (debe dar `INCONCLUSIVE`).
7. Consulta fuera de alcance (debe rechazar con claridad, sin inventar).
8. Aplicación con versión de herramientas distinta (debe advertir incompatibilidad).

Cada tarea se ejecuta en inglés y en castellano (sección 17.12) con el mismo resultado esperado.

### 13.2 Métricas

| Métrica | Objetivo inicial |
|---|---|
| Método correcto en las 3 primeras posiciones | ≥ 95 % |
| Planes válidos al primer intento | ≥ 90 % |
| Ejecución completa hasta el artefacto esperado | ≥ 85 % |
| Problema sembrado detectado en el informe | 100 % |
| Falsos `PASS` en conformidad | 0 |
| Llamadas a Metron por tarea | ≤ 15 |
| Tokens de respuesta de Metron por tarea | Presupuesto fijado por tarea |
| Latencia p95 por consulta | < 400 ms (sin vector), < 800 ms (con vector) |

### 13.3 Pruebas de propiedades del motor
- Pruebas de la gramática del AST y del evaluador con tablas de verdad de cuatro valores.
- `unknown` en regla de seguridad ⇒ nunca `PASS`.
- Simulación de efectos ⇒ el plan válido es ejecutable en el orden indicado.
- Reproducibilidad: misma release y mismos hechos ⇒ misma decisión y misma explicación.

---

## 14. Seguridad, gobernanza e IP

- **Exposición en tres niveles aplicados por RLS y por la capa de servicio:** completa, acotada (resumen y cita) y solo evaluación (`eval_only`: veredicto y acción, sin umbral).
- **Extracción masiva:** límites de tasa por usuario y sesión, límite de tamaño de respuesta, y registro de patrones de enumeración.
- **Identidad:** un usuario y un cliente reales por agente o aplicación; JWT con rotación de claves o asimetría; roles aplicados por endpoint.
- **Auditoría inmutable:** `access_log` y `csk_runtime` solo inserción, con identidad completa.
- **Gobernanza de contenido:** el estado de revisión es una columna aplicada en el canal de producción. La destilación asistida por modelos locales no pasa a `reviewed` sin verificación humana y contraste con el original.
- **IP:** cada entidad y documento declara módulos de producto, exposición y autorización de propiedad intelectual. Las citas con copyright de terceros se separan de la formalización propia.

---

## 15. Hoja de ruta

| Hito | Contenido | Criterio de salida |
|---|---|---|
| **H0 Fundamentos** | Esquemas `csk_core/logic/runtime/gov` con tabla de traducciones y glosario terminológico (sección 17); AST de predicados y evaluador de cuatro valores con pruebas; validadores de release; vocabulario inicial `state_vars` desde la traza y `get_session_overview` | El evaluador supera las pruebas de propiedades; la base se crea desde cero con una migración |
| **H1 Contratos** | Exportador de manifiesto MCP; generación de `CAP` con esquemas, lectura/escritura de variables y salidas; regla de cobertura | 100 % de herramientas de `camera_calibration` con `CAP` verificada en CI |
| **H2 Conocimiento base** | Reingesta de `SRC/DOC` L3/L4 con embeddings; migración tipada de `RUL/STD/DIA`; primeras `CLM` verificadas | Reglas publicadas con afirmaciones verificadas; búsqueda híbrida con la suite de recuperación aprobada |
| **H3 Procedimientos curados** | `GOL/MTH` para perfil monocaptura y multicaptura polarizada, validación e inspección; plantillas `RPT` | Simulación de efectos correcta; informes de ejemplo |
| **H4 API de agente** | Servidor MCP/HTTP con las herramientas de la sección 9; sesiones y hechos; integración con `camera_calibration` | Las tareas 1–4 de la suite se completan con un agente |
| **H5 Minería v2** | Captura enriquecida en `trace_bridge`; etapas M1–M9; candidatos con condiciones y parámetros; revisión | Un método minado supera la misma suite que su equivalente curado |
| **H6 Bucle y robustez** | Trazas del agente al minero; estadísticas de confianza; RLS, límites de tasa, auditoría completa | Suite completa en CI; sin falsos `PASS` |
| **H7 Segunda aplicación** | Incorporar `imageqa` con su manifiesto y objetivos | Segunda app operable sin cambios de motor |

**Orden recomendado.** H0 y H1 antes que cualquier contenido, porque fijan el vocabulario y el motor sobre los que se validará todo lo demás. H3 puede adelantarse a H5 para tener el primer caso de uso real funcionando de extremo a extremo.

---

## 16. Riesgos y decisiones abiertas

| Tema | Riesgo o decisión | Propuesta |
|---|---|---|
| Vocabulario de estado | Si las apps no emiten hechos con nombres estables, el sistema queda ciego | Que cada servidor MCP declare sus variables y se verifique en CI (H1) |
| Cobertura de procedimientos | Pocas trazas reales | Curar primero; minar para refinar y validar |
| Costes de embeddings | Modelo y dimensión | Modelo multilingüe local (p. ej. 1024 dim.), reproducible; reindexar por release |
| Alcance de `eval_only` | El agente necesita saber *por qué* falla una regla para actuar | Devolver acción y magnitud cualitativa ("excede el umbral") sin el valor exacto |
| Autonomía | Qué pasos pueden ejecutarse sin confirmación del usuario | Nivel de autonomía por sesión y campo `autonomy` en cada `CAP`, evaluado por reglas |
| Federación | Cómo se relaciona Metron con los MCP de cada app | Metron aconseja y las apps actúan; las apps pueden proxificar herramientas `csk_*` |
| Migración de datos | Reutilizar sin arrastrar defectos | Importar solo `SRC/DOC` y contenido L1 regenerable; reescribir lógica y procedimientos |
| Servidor `knowledge-db-ssr` | Posible backend legado en uso paralelo | Confirmar su origen y retirarlo del agente |
| Multiusuario y licencias | Un solo cliente hoy | Modelo de clientes y módulos desde H0 |

> [!IMPORTANT]
> El criterio de éxito del proyecto es medible: un agente sin conocimiento previo del flujo, con solo las herramientas de la aplicación y las de Metron, completa la suite de la sección 13 y reconoce correctamente cuándo **no** puede decidir (`INCONCLUSIVE`) en lugar de aprobar o inventar.

---

## 17. Política de idioma: inglés canónico y traducciones derivadas

### 17.1 Pregunta y conclusión

**Pregunta.** La documentación y los procedimientos se escriben hoy en castellano por comodidad del autor. El producto será multilingüe (español e inglés). ¿Debe el castellano seguir siendo el idioma de partida?

**Conclusión.** Se recomienda **inglés como idioma canónico** de todo el conocimiento y **castellano como traducción derivada, versionada y trazable**. La escritura puede seguir empezando en castellano cuando resulte cómodo, pero el artefacto publicado y versionado es el inglés. El motivo principal no es estético: el consumidor es un agente basado en modelos de lenguaje, y la fuente científica y normativa es mayoritariamente inglesa.

### 17.2 Estado actual (observado)

| Observación | Dónde | Consecuencia |
|---|---|---|
| Identificadores, claves, enums y anclas ya están en inglés | `AGENTS.md` §5 | La parte estructural ya sigue la política propuesta |
| `labels` y `summary` bilingües, pero `details_language: es` y cuerpos de documentos en castellano | Entidades como `PRT-000005`, `OPR-*`; playbooks | El contenido sustantivo queda solo en castellano |
| Mezcla de idiomas dentro de una misma entidad | `DIA-*`: `summary_es` en castellano y `discriminating_check` en inglés, con `competing_causes` idénticos | Indica traducción manual o automática parcial y sin control de coherencia |
| Las fuentes primarias (ISO 19264-1, FADGI, CIE, artículos) son inglesas, y las destilaciones L4 están en castellano | `L4_literature_distillation` | Doble salto de traducción (inglés → castellano → inglés al citar o contrastar) |
| El servidor MCP de `camera-calibration` entrega prosa y notas en castellano (`guardrail_notes`, `summary`, `pending_user_steps`) | Respuestas del MCP | El agente mezcla idiomas al razonar y al explicar |
| Búsqueda con FTS `spanish` y `english` separados, trigramas sobre etiquetas | `csk_search` | Para consultas en un idioma, solo se recuperan textos en ese idioma |

### 17.3 Por qué inglés como base

1. **Calidad de razonamiento del agente.** Los modelos de lenguaje rinden de forma más fiable con terminología técnica en inglés (colorimetría, metrología, formatos de archivo), que es la mayor parte de su entrenamiento. La diferencia es mayor en dominios con nomenclatura estricta (`CIEDE2000`, `grouped k-fold`, `DefaultBlackRender`, `ProfileHueSatMap`).
2. **Fidelidad a las fuentes.** Normas y artículos están en inglés. Destilar y citar en inglés conserva términos y localizadores exactos y elimina un salto de traducción. Esto es coherente con la regla del repositorio de preservar citas y localizadores editoriales.
3. **Coste de contexto.** El texto en castellano consume más *tokens* que el equivalente en inglés (por morfología y acentos). Con presupuesto de contexto limitado, cada respuesta de Metron cuesta más si es castellana.
4. **Calidad de recuperación.** Los modelos de *embeddings* multilingües funcionan mejor en inglés, y el análisis morfológico (`english` frente a `spanish`) es más sencillo. Una colección canónica en un solo idioma da un espacio de búsqueda homogéneo y reproducible.
5. **Escalabilidad de idiomas.** Un idioma pivote evita traducir entre pares (`es↔fr`, `es↔de`). Añadir un idioma es una traducción desde el canónico, no una nueva edición paralela.
6. **Interoperabilidad.** Nombres de herramientas, variables, enums y esquemas ya son inglés. Mantener descripciones y reglas en el mismo idioma evita discrepancias entre contrato y explicación.

### 17.4 Alternativas valoradas

| Criterio | A. Castellano canónico | **B. Inglés canónico + traducciones** | C. Ambos editados en paralelo |
|---|---|---|---|
| Calidad para el agente | Media | **Alta** | Alta en inglés, variable en castellano |
| Fidelidad a fuentes | Baja (doble traducción) | **Alta** | Media |
| Coste de tokens | Mayor | **Menor** | Según idioma servido |
| Comodidad de autoría actual | **Alta** | Media (requiere paso de normalización) | Baja (doble trabajo) |
| Riesgo de deriva entre idiomas | Medio | **Bajo** (traducción ligada a versión) | **Alto** |
| Coste de añadir un tercer idioma | Alto | **Bajo** | Muy alto |
| Coste de migración inicial | Ninguno | Medio | Alto |
| Mantenimiento de reglas lógicas | Mezcla de idiomas | **Un solo texto de verdad** | Dos textos a sincronizar |

Se descarta C por el riesgo de deriva. A solo sería preferible si el consumidor principal fuera un humano hispanohablante, lo que contradice el propósito del sistema.

### 17.5 Qué se traduce y qué no

La separación evita traducir lo que no se muestra y concentra el esfuerzo donde importa.

| Clase de contenido | Ejemplos | Idioma canónico | Traducción |
|---|---|---|---|
| **Estructura y lógica** | Ids, claves, enums, nombres de variables, operadores, nombres de herramientas, anclas | Inglés | **No aplica** (no es prosa) |
| **Texto para el agente** | Resúmenes, justificaciones, *rationale* de pasos, secciones de documentos, afirmaciones `CLM` | Inglés | Derivada, útil para búsqueda y revisión humana |
| **Texto para el usuario final** | Mensajes de reglas, preguntas al usuario, plantillas de informe `RPT`, remedios, advertencias | Inglés | **Obligatoria y revisada** en cada idioma admitido |
| **Fuentes y citas** | Títulos, localizadores, términos de normas | Idioma original de la fuente | Solo etiqueta traducida opcional |
| **Interfaz de la aplicación** | Textos de botones y paneles | Fuera del alcance de Metron | Gestionado por la propia aplicación |

El agente conversa con el usuario **en el idioma del usuario**. La salida de Metron en inglés no limita esto: el agente traduce lo que necesita en tiempo real, y recibe además texto ya localizado cuando se va a mostrar literalmente (informes, mensajes de reglas).

### 17.6 Modelo de datos

Se sustituyen las columnas `*_es`/`*_en` por una estructura que admite N idiomas y registra el estado de cada traducción.

```sql
-- Texto canónico (inglés) en la propia versión de entidad
--   entity_versions.label, entity_versions.summary, entity_versions.body_text_en
-- Traducciones derivadas
CREATE TABLE csk_core.translations (
  entity_id text, version text, field text,            -- 'label' | 'summary' | 'message' | 'rationale' | ...
  lang text NOT NULL CHECK (lang ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  text text NOT NULL,
  translated_from_sha text NOT NULL,                   -- hash del texto inglés traducido
  method text CHECK (method IN ('human','machine_reviewed','machine_draft')),
  reviewer text, reviewed_at timestamptz,
  glossary_version text NOT NULL,
  fts tsvector, embedding vector(1024),
  PRIMARY KEY (entity_id, version, field, lang),
  FOREIGN KEY (entity_id, version) REFERENCES csk_core.entity_versions
);

-- Estado derivado: una traducción es obsoleta si el hash del original cambió
CREATE VIEW csk_core.v_translation_state AS
SELECT t.*, (t.translated_from_sha <> v.field_sha) AS stale
FROM csk_core.translations t JOIN csk_core.v_field_hashes v USING (entity_id, version, field);

-- Glosario terminológico controlado
CREATE TABLE csk_core.glossary (
  term_id text PRIMARY KEY,                            -- p. ej. 'grouped_cross_validation'
  entity_id text,                                      -- VAR/MET/ALG si el término designa una entidad
  lang text, term text NOT NULL, kind text CHECK (kind IN ('preferred','alias','deprecated','abbreviation')),
  definition text, UNIQUE (term_id, lang, term)
);
CREATE INDEX ON csk_core.glossary USING gin (term gin_trgm_ops);

-- Alias de búsqueda por idioma (sinónimos, nombres comerciales, abreviaturas)
CREATE TABLE csk_core.aliases (entity_id text, lang text, alias text, PRIMARY KEY (entity_id, lang, alias));
```

Para documentos:
- `documents.canonical_lang` (por defecto `en`). Cada chunk traducido guarda `translation_of` (chunk canónico) y el hash del original. Las **anclas semánticas son idénticas en todos los idiomas**, lo que ya cumple la convención actual y alinea chunks.
- `chunks.language` y FTS con configuración por idioma (`english`, `spanish`, y `simple` + `unaccent` para identificadores).

Para reglas y mensajes:
- Una regla guarda `message_key` y una plantilla canónica en inglés con parámetros nombrados (`"Capture count {capture_count} is below the minimum {min_count}."`). Las traducciones usan la misma lista de parámetros. Una prueba de publicación comprueba que cada traducción conserva exactamente los mismos marcadores.
- Los números, unidades, ecuaciones y códigos no se traducen. Se formatean según la configuración regional solo al presentar.

### 17.7 Flujo de autoría y traducción

```mermaid
flowchart LR
  A["Autoría<br/>inglés o castellano"] --> B["Normalización a inglés<br/>(staging, revisión)"]
  B --> C["Inglés canónico<br/>versión + hash"]
  C --> D["Traducción asistida<br/>con glosario"]
  D --> E["Revisión según clase<br/>de contenido"]
  E --> F["Traducción publicada<br/>vinculada al hash"]
  C -->|"cambio del original"| G["Traducciones marcadas<br/>como obsoletas"]
  G --> D
```

- **Autoría cómoda.** El autor puede redactar en castellano. Ese borrador entra en `staging/` y se normaliza a inglés técnico con modelo local (`temperature = 0`, glosario cargado). Un humano revisa el inglés, que pasa a ser la versión canónica. Esto conserva la comodidad actual y hace del inglés el artefacto de verdad.
- **Traducción asistida con glosario.** El modelo recibe el glosario como restricción. Términos como *grouped k-fold* o *ΔE00* tienen traducción única y, si no existe equivalente consolidado, se conserva el término inglés.
- **Revisión graduada.**
  - Estructura y lógica: sin traducción.
  - Texto para el agente: `machine_reviewed` (revisión por muestreo y validación automática).
  - Texto para el usuario final: revisión humana antes de publicar (`human`).
- **Obsolescencia automática.** Si cambia el hash del original, la traducción queda `stale` y el servicio ya no la sirve como vigente (ver 17.8). La publicación se bloquea si hay traducciones obsoletas de contenido para el usuario.
- **Reglas de higiene que se mantienen.** Prosa técnica impersonal (en ambos idiomas), anclas en inglés, procedencia fuera del cuerpo, localizadores impresos exactos conservados tal cual.

### 17.8 Comportamiento de la API

| Aspecto | Diseño |
|---|---|
| **Parámetro** | `lang` opcional en las herramientas de lectura (por defecto `en`). La sesión puede fijar `user_lang`. |
| **Respuesta** | Dos campos diferenciados: `text`/`rationale` (para el agente, siempre inglés) y `user_text` (localizado a `user_lang`, para mostrar literalmente). |
| **Resolución** | Se sirve la traducción vigente en `lang` si es `human` o `machine_reviewed` y no está obsoleta. Si no existe, se sirve el inglés con `lang_served: "en"` y `translation_status: "missing"` o `"stale"`. Nunca se sirve una traducción obsoleta sin avisar. |
| **Búsqueda multilingüe** | `csk_lookup` detecta el idioma de la consulta, normaliza (`unaccent`), expande con el glosario (término en castellano → término canónico inglés) y combina FTS por idioma con búsqueda vectorial multilingüe. Los resultados se devuelven siempre referidos a la entidad canónica. |
| **Instrucciones del MCP** | Descripciones de herramientas e instrucciones del servidor en inglés, que es lo que mejor guía la selección de herramientas. Una línea indica: "responder al usuario en su idioma". |
| **Mensajes de error** | Códigos estables y mensajes en inglés para el agente. El campo `user_text` aporta la versión localizada cuando procede. |

### 17.9 Impacto en la minería de trazas

- La mayor parte de la traza es neutral al idioma (ids, parámetros, métricas, estados). Los nombres de operaciones ya están en inglés (`camera_calibration.raw.load`).
- Los textos libres (`objective`, `reason`, notas de revisión, advertencias) se guardan con etiqueta de idioma y, si son útiles para el conocimiento, se normalizan a inglés en la etapa M8.
- La etapa M8 pasa de "etiquetas y descripciones ES/EN" a "etiquetas y descripciones **en inglés canónico**" y una segunda fase de traducción con glosario, separada de la síntesis del candidato.
- Los catálogos de operaciones con nombre `{en, es}` se mantienen como están y se cargan al sistema de traducciones.

### 17.10 Migración del contenido existente

| Contenido | Estrategia | Motivo |
|---|---|---|
| **Destilaciones L4 de fuentes** (castellano) | **Redestilar desde la fuente original en inglés** con el flujo actual de modelos locales sobre el texto paginado del PDF de Zotero. Después, traducir al castellano desde el inglés. | Evita traducir inversamente un resumen ya compactado, conserva terminología y localizadores y reduce la deriva. Las fuentes en otros idiomas conservan su idioma original. |
| **ATBD L3 y playbooks L2** (autoría propia en castellano) | Traducir al inglés con modelo y glosario, **revisión humana**, y declarar el inglés como canónico al aprobar. El castellano original se conserva como traducción `human` enlazada al hash aprobado. | El contenido original del autor es el de mayor valor y no se rehace desde cero. |
| **Reglas, normas y diagnósticos** | Reescribir en el nuevo modelo con texto inglés canónico y mensajes parametrizados. Mover los textos castellanos actuales a traducciones. | Se rehacen igualmente al tiparlos. |
| **Catálogo L1** | Regenerado desde código y manifiesto con descripciones en inglés. Traducciones solo para texto de cara al usuario. | Es contenido generado. |

Para evitar una migración de golpe, cada documento y entidad lleva `canonical_lang`. Durante la transición coexisten elementos con `canonical_lang = es` (todavía no normalizados) y con `canonical_lang = en`. **Una release de producción solo admite `en`**: la publicación comprueba que no queden elementos pendientes y falla en caso contrario.

### 17.11 Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Fricción de autoría: escribir en inglés técnico cuesta más | Autoría libre en castellano con normalización asistida a inglés en `staging/` y revisión humana |
| Traducción automática incorrecta de términos técnicos | Glosario controlado, términos sin equivalente consolidado se mantienen en inglés, revisión humana del texto para el usuario |
| Deriva entre idiomas | Hash del original en cada traducción, estado `stale`, bloqueo de publicación para contenido de usuario |
| Pérdida de matices al redestilar | Se conservan localizadores y se contrasta con el original según las reglas de verificación (`pending_visual_check`) |
| Consultas en castellano que no recuperan | Glosario y alias por idioma, embeddings multilingües, suite de recuperación bilingüe (17.12) |
| Marcadores de plantilla perdidos en la traducción | Prueba de publicación que compara los marcadores de cada traducción con el original |
| Coste de la migración | Priorizar contenido usado por los casos de uso iniciales (perfil monocaptura, multicaptura, diagnósticos más frecuentes) y migrar el resto por lotes |

### 17.12 Criterios de aceptación específicos

- **Paridad de recuperación:** cada tarea de la suite de la sección 13 existe en inglés y en castellano. El método correcto aparece en las 3 primeras posiciones en ambos idiomas con diferencia ≤ 3 puntos porcentuales.
- **Cero textos mixtos** en una misma respuesta localizada (se comprueba con un detector de idioma sobre `user_text`).
- **Cero traducciones obsoletas** servidas como vigentes.
- **Paridad de marcadores** en el 100 % de las plantillas de mensaje.
- **Mismo veredicto lógico** independientemente de `lang`: el idioma nunca modifica una decisión.

### 17.13 Cambios a realizar en la documentación y reglas del proyecto

1. `AGENTS.md` §5 (política bilingüe): pasar de "fichas con `labels` y `summary` bilingües" a "contenido canónico en inglés con traducciones derivadas y trazables". `details_language` por defecto `en`.
2. Plantillas (`registry/templates/`) y esquemas (`entity.schema.json`, `document-frontmatter.schema.json`): añadir `canonical_lang`, estado de traducción y referencia al glosario.
3. Servidores MCP de las aplicaciones: descripciones de herramientas, instrucciones y `guardrail_notes` en inglés, con identificador de mensaje para la versión localizada.
4. Validador de release: comprobación de idioma canónico, obsolescencia, paridad de marcadores y cobertura del glosario.
5. Este documento y los análisis previos seguirán en castellano como material de trabajo del autor. No forman parte del conocimiento publicado en Metron.

### 17.14 Decisión que se solicita

Se propone aprobar: **(a)** inglés como idioma canónico de todo el conocimiento publicado; **(b)** castellano como traducción derivada con revisión graduada; **(c)** autoría libre en castellano con normalización a inglés en `staging/`; **(d)** redestilación de las fuentes L4 desde el texto original en lugar de traducir las destilaciones actuales. Con esta decisión, el cambio en el esquema (17.6) y el glosario entran en el hito H0 de la hoja de ruta.

---

## 18. Destilación de literatura científica con LLM (plantilla fija y selección de modelo)

> **Alcance.** Sustituye el flujo actual de destilación L4 (`pipelines/lmstudio_distiller.py`, `pipelines/openrouter_distiller.py` y `registry/templates/TPL_L4_paper_distillation.md`). Todo el contenido destilado se produce en **inglés canónico** (sección 17). Esta sección define qué se pide al modelo, cómo se verifica lo que devuelve y qué modelo usar.
> **Datos de modelos.** Consultados el 2026-12-12 en el catálogo público de OpenRouter (`/api/v1/models`). Los precios y los modelos cambian con frecuencia: el catálogo debe volver a consultarse antes de cada lote (18.9.6).

### 18.1 Qué hace valioso a un destilado

El destilado no es un resumen para leer. Es la **materia prima de reglas, umbrales, convenciones y procedimientos** que un agente consultará. Un destilado es valioso si cumple cinco condiciones:

| Condición | Significado | Qué lo impide hoy |
|---|---|---|
| **Fidelidad** | Cada dato numérico, ecuación y condición coincide con la fuente | Resúmenes libres en castellano sin cita verificable por máquina |
| **Localizable** | Cada afirmación enlaza con página impresa, sección, ecuación o tabla, y con una cita literal corta | Los localizadores existen en la plantilla pero no se validan |
| **Operacionalizable** | Las afirmaciones separan *condición de validez*, *valor* y *unidad* para poder convertirse en regla | Texto narrativo que mezcla todo en prosa |
| **Delimitado** | Distingue lo que afirman los autores de lo que deduce el destilador, y el nivel de evidencia | Mezcla de síntesis propia y literatura |
| **Conectable** | Usa el vocabulario de la plataforma (variables, métricas, algoritmos) y propone enlaces explícitos | Sección 7 de la plantilla actual, escrita a mano |

**Consecuencia de diseño.** El modelo **no redacta un documento**. Rellena un **registro estructurado** (*Distillation Record*, DR) con evidencia literal. El Markdown L4 se **genera por código** a partir del DR validado. De este modo la prosa no puede introducir información que no esté en un campo con evidencia.

### 18.2 Principios

1. **Extraer, no interpretar.** Pase 1 solo recoge lo que el texto afirma. La interpretación (relevancia para la plataforma, propuestas de regla) se hace en un pase separado, sobre el DR ya verificado, sin acceso libre al PDF.
2. **Evidencia literal obligatoria.** Cada elemento incluye una o más citas textuales cortas (≤ 30 palabras) con página impresa y localizador. Se comprueba por código contra el texto fuente.
3. **Ausencia explícita.** Si la fuente no lo dice, el campo es `null` o la lista queda vacía. Está prohibido completar con conocimiento general.
4. **Números sin transformar.** Los valores se copian tal cual (con su unidad original) y se verifica que aparecen en el texto citado.
5. **Dos familias de modelo.** Extrae un modelo y audita otro de distinta familia, para que sus errores estén poco correlacionados.
6. **Verificación determinista antes y después del auditor.** El modelo no es la última barrera.
7. **Nada pasa a `reviewed` sin verificación contra la página original.** Se mantiene `verification_level: pending_visual_check` hasta contraste con las páginas (regla de `AGENTS.md` §4).
8. **Trazabilidad de ejecución.** Se registran modelo exacto, parámetros, versión de plantilla, hash del texto de entrada y coste.
9. **Esquemas modulares y estrictos.** Varias llamadas con esquemas pequeños (salida estructurada estricta) en lugar de una única llamada con un esquema gigante.

### 18.3 Pipeline

```mermaid
flowchart TB
  Z["Zotero: PDF + metadatos"] --> P0["P0 Preparación determinista<br/>texto paginado, páginas impresas, secciones,<br/>tablas, ecuaciones, imágenes de páginas clave"]
  P0 --> G0["Puerta 0<br/>calidad de texto y cobertura"]
  G0 --> P1["P1 Extracción por módulos<br/>modelo A, esquemas estrictos, en paralelo"]
  P1 --> G1["Puerta 1 determinista<br/>esquema, citas literales, números,<br/>localizadores, LaTeX, unidades"]
  G1 -->|fallos| R1["Reintento dirigido<br/>solo los elementos fallidos"]
  R1 --> G1
  G1 --> P2["P2 Auditoría independiente<br/>modelo B: soporte, valor, condiciones,<br/>omisiones relevantes"]
  P2 --> G2["Puerta 2<br/>conciliación"]
  G2 -->|discrepancia| P2b["P2b Árbitro frontera<br/>con imágenes de páginas"]
  P2b --> G2
  G2 --> P3["P3 Síntesis operativa<br/>sobre el DR verificado<br/>propuestas de enlace al vocabulario"]
  P3 --> RND["Render determinista<br/>Markdown L4 + CLM + glosario"]
  RND --> HV["Verificación visual por muestreo<br/>→ verified"]
  HV --> TR["Traducción derivada (sección 17)"]
```

| Pase | Entrada | Salida | LLM | Determinista |
|---|---|---|---|---|
| **P0 Preparación** | PDF de Zotero | Páginas con texto, mapa `página PDF ↔ página impresa`, árbol de secciones, tablas como Markdown/CSV, ecuaciones candidatas, referencias recortadas, imágenes de páginas con ecuaciones y tablas complejas, metadatos (DOI, año, tipo) | No | Sí |
| **P1 Extracción** | Texto paginado (y, si procede, imágenes) | Módulos A–E del DR (18.4) | Modelo A | No (acotado por esquema) |
| **Puerta 1** | DR parcial | Informe de verificación por elemento | No | Sí |
| **P2 Auditoría** | Texto + DR | Veredicto por elemento y omisiones | Modelo B | No |
| **P2b Árbitro** | Elementos en discrepancia + imágenes de página | Veredicto final | Modelo C (frontera) | No |
| **P3 Síntesis** | Solo el DR verificado + vocabulario cerrado | Resumen operativo y propuestas de enlace | Modelo A o B | No |
| **Render** | DR completo | Markdown L4, filas `CLM`, candidatos de glosario | No | Sí |

Documentos que exceden la ventana de contexto (normas largas) se dividen por rangos de páginas con solapamiento. Cada rango pasa por P1 y los módulos se fusionan con deduplicación determinista por (tipo, valor, localizador).

### 18.4 Esquema del registro de destilación (DR v1)

El DR se compone de **cinco módulos** que se extraen con llamadas independientes (un esquema estricto por módulo) y se unen por código.

#### 18.4.1 Elementos comunes

```json
{
  "Evidence": {
    "page_printed": "string",          // página impresa, tal como aparece ("76", "xiv", "A-3")
    "page_pdf": "integer",             // página del PDF (para depuración)
    "locator": "string",               // "§3.2", "Eq. (7)", "Table 4", "Fig. 2", "Annex B.1"
    "quote": "string",                 // cita literal ≤ 30 palabras, idioma original, sin traducir
    "quote_kind": "enum[text, table_cell, equation, caption, footnote]"
  },
  "Origin": "enum[stated_by_authors, cited_from_other_work, required_by_standard]",
  "Confidence": "enum[explicit, implicit_but_unambiguous]"      // 'inferred' no existe en P1
}
```

`inferred` no es un valor permitido en P1. Si la afirmación no figura en el texto, no se extrae.

#### 18.4.2 Módulo A: identidad, contribución y montaje

| Campo | Contenido |
|---|---|
| `document_kind` | `journal_article`, `conference_paper`, `standard`, `technical_report`, `thesis`, `book_chapter`, `guideline`, `software_documentation` |
| `contribution_type[]` | `method`, `measurement_protocol`, `benchmark`, `review`, `normative_requirement`, `dataset`, `tool` |
| `problem` | Problema en una frase + `evidence[]` |
| `hypothesis` | Hipótesis o tesis central, o `null` |
| `scope_in[]`, `scope_out[]` | Qué cubre y qué excluye expresamente |
| `setup.devices[]` | Cámara, sensor, profundidad de bits, estado lineal o codificado, formato RAW |
| `setup.targets[]` | Carta o muestra, nº de elementos, acabado, referencia |
| `setup.illumination[]` | Fuente, iluminante, polarización, geometría |
| `setup.measurement[]` | Instrumento, geometría (`45°/0°`, `d/8°`), observador, escala de `XYZ` |
| `setup.datasets[]` | Tamaño, partición entrenamiento/validación/test, disponibilidad |
| `setup.software[]` | Implementación, versiones, bibliotecas |

Cada ítem de `setup` lleva `evidence[]`.

#### 18.4.3 Módulo B: terminología, símbolos y ecuaciones

| Campo | Contenido |
|---|---|
| `terms[]` | `{term, definition_quote, scope, evidence}`. Define términos tal como los usa la fuente |
| `symbols[]` | `{symbol, meaning, dimension, unit, convention, evidence}`. `convention` incluye orientación (`row_vector`/`column_vector`) |
| `equations[]` | `{id, latex, role, variables[], dimensions, assumptions[], convention, evidence}` |

`equations[].role` ∈ `model`, `loss`, `metric`, `constraint`, `transform`, `estimator`, `normalization`, `derivation_step`. Regla específica: **distinguir función de pérdida minimizada de métrica de evaluación** cuando ambas aparecen. El LaTeX se copia de la fuente (o se transcribe desde imagen) y se marca `transcription: "from_text" | "from_image"`.

#### 18.4.4 Módulo C: procedimientos, parámetros y requisitos

| Campo | Contenido |
|---|---|
| `procedures[]` | `{procedure_id, name, purpose, steps[], evidence}`. Cada paso: `{order, action, inputs[], outputs[], parameters[], preconditions[], evidence}`. Describe el **procedimiento de los autores**, no el de la plataforma |
| `parameters[]` | `{name, value, unit, range, kind, applies_when[], rationale_quote, evidence}`. `kind` ∈ `required`, `recommended`, `default`, `observed_optimum`, `example` |
| `normative_requirements[]` | `{req_id, modality, text_quote, applies_when[], test_method, acceptance_criterion, evidence}`. `modality` ∈ `shall`, `should`, `may`, `shall_not`. Obligatorio para normas |
| `acceptance_criteria[]` | `{metric, comparator, threshold, unit, condition, evidence}` |

`applies_when[]` es una lista de condiciones estructuradas `{variable, operator, value}` o, si no se pueden estructurar, `{free_text}`. Esa estructura es la que permite construir reglas después.

#### 18.4.5 Módulo D: resultados

| Campo | Contenido |
|---|---|
| `results[]` | `{metric, value, unit, condition, dataset_ref, baseline, uncertainty, n, evaluation_protocol, evidence}` |
| `evaluation_protocol` | `training_fit`, `cross_validation`, `independent_test`, `not_stated`. Obligatorio y sin valor por defecto |
| `comparisons[]` | `{method_a, method_b, metric, outcome, significance, evidence}` |
| `internal_inconsistencies[]` | Discrepancias detectadas en el propio texto (por ejemplo, tabla frente a texto) citadas con evidencia en ambos sitios |

Los resultados se copian sin interpolar. Si hay una discrepancia interna, se registra, no se resuelve.

#### 18.4.6 Módulo E: supuestos, límites y afirmaciones atómicas

| Campo | Contenido |
|---|---|
| `assumptions[]` | `{statement, kind, evidence}`. `kind` ∈ `mathematical`, `physical`, `experimental`, `statistical` |
| `invariances[]` | Comportamiento frente a escala de exposición, punto blanco, cambio de iluminante, permutación de parches, etc., solo si el texto lo declara |
| `limitations[]` | `{condition, effect, detection_signal, mitigation, origin, evidence}`. Solo lo que declaran los autores |
| `claims[]` | Afirmaciones atómicas (abajo) |

**Afirmación atómica (`claims[]`).** Es el elemento más importante del DR: se convierte en `CLM` y alimenta reglas.

```json
{
  "claim_key": "string",                       // local: "C-017"
  "claim_type": "enum[threshold, convention, precondition, limitation, definition, empirical_result, recommendation, procedure_hint, mathematical_property]",
  "statement": "string",                       // inglés, autocontenido, una sola afirmación, sin pronombres sin antecedente
  "conditions": [{"variable": "string", "operator": "string", "value": "any"}],
  "payload": {"value": "number|string|null", "unit": "string|null", "comparator": "string|null"},
  "evidence_strength": "enum[derivation, single_dataset, multiple_datasets, normative_requirement, expert_statement, cited_work]",
  "origin": "Origin",
  "evidence": ["Evidence"],
  "operationalizable": "boolean",
  "predicate_sketch": "string|null"            // esbozo en pseudo-lógica; solo sugerencia, se formaliza en K2
}
```

Reglas de redacción de `statement`:
- Una sola idea verificable y falsable.
- Incluye las condiciones de validez en el propio enunciado y en `conditions`.
- Tercera persona impersonal, sin referencias a "el artículo" o "nosotros".
- Términos técnicos en inglés estándar; si la fuente usa otro nombre, se añade entre paréntesis en el idioma original.
- Prohibido: valoraciones ("importante", "robusto"), generalizaciones fuera del alcance declarado, afirmaciones sobre la plataforma.

#### 18.4.7 Módulo F (P3): conexión con el vocabulario de la plataforma

Solo se produce **después** de verificar A–E, y el modelo recibe una lista cerrada de candidatos (variables `VAR`, métricas `MET`, algoritmos `ALG`, capacidades `CAP`, reglas `RUL` existentes) con su definición breve.

| Campo | Contenido |
|---|---|
| `links[]` | `{claim_key, target_id, relation, rationale, confidence}`. `target_id` debe pertenecer a la lista; si no hay candidato adecuado, `null` |
| `relation` | `supports`, `contradicts`, `refines`, `defines_threshold_for`, `motivates`, `benchmark_only`, `diagnostic_reference` |
| `proposed_rules[]` | `{claim_keys[], rule_sketch, scope, notes}`. Solo propuestas para revisión humana |
| `proposed_vocabulary[]` | Variables o métricas que la fuente utiliza y que no están en el vocabulario |
| `operational_summary` | ≤ 150 palabras: qué aporta la fuente a un agente que opera la aplicación. Solo contiene información presente en A–E |

Esta separación evita el defecto de la plantilla actual, donde el destilador mezclaba el análisis de la fuente con la aplicación a la plataforma.

### 18.5 Plantillas de petición

Los *prompts* se escriben en inglés. Son parte versionada del repositorio (`pipelines/distillation/prompts/vN/`). A continuación, el contenido normativo de cada uno.

#### 18.5.1 Mensaje de sistema común (todos los módulos de P1)

```text
You are a scientific literature extraction engine for a metrology knowledge base on
imaging, colorimetry and camera characterization. You do not write essays. You fill a
structured record from the provided source text only.

NON-NEGOTIABLE RULES
1. SOURCE ONLY. Use only the text (and page images, if supplied) of the document. Do not
   use background knowledge to complete, correct or extend anything. If the document does
   not state it, return null or an empty list.
2. EVIDENCE. Every item needs at least one evidence object with the printed page number,
   a locator (section, equation number, table, figure) and a VERBATIM quote of at most 30
   words copied exactly from the source, in its original language. Never translate quotes.
   Never paraphrase inside "quote".
3. NUMBERS. Copy numeric values exactly as written, with their original unit. Do not round,
   convert, interpolate or recompute. If a value is only visible in a figure, do not extract it.
4. EQUATIONS. Transcribe LaTeX faithfully. Keep the author's symbols and equation numbers.
   State matrix/vector orientation only if the text declares it.
5. AUTHOR VS OTHERS. Mark "origin": "stated_by_authors" only for the authors' own results and
   statements. Content attributed to other works is "cited_from_other_work". Requirements in
   a standard are "required_by_standard".
6. NO INFERENCE. Do not infer causes, implications, recommendations, applicability to any
   software, or "best practice". Do not label something a limitation unless the authors do.
7. CONDITIONS. Keep every condition under which a statement holds (illuminant, observer,
   geometry, dataset, sample size, model, units, exposure range). A value without its
   conditions is incomplete: report it with "conditions": [] only if none are stated.
8. LANGUAGE. Write all free-text fields in clear technical English, third person, impersonal.
   Keep original technical terms in parentheses when the source language is not English.
9. CONFLICTS. If the source contradicts itself (for example text versus table), report both
   values in "internal_inconsistencies"; do not choose one.
10. OUTPUT. Return only JSON valid against the supplied schema. No commentary.
```

#### 18.5.2 Mensaje de usuario por módulo (esqueleto)

```text
DOCUMENT METADATA
source_id: {source_id}   kind_hint: {kind_hint}   year: {year}   original_language: {lang}
page_mapping: {pdf_page -> printed_page table}

TASK: extract MODULE {module_name} only.
MODULE DEFINITION: {module_description_and_field_semantics}
EXTRACTION CHECKLIST (return an item for each that the source contains):
{module_checklist}
SELF-CHECK BEFORE ANSWERING:
- Does every item have a verbatim quote that appears in the text below?
- Are all numbers copied exactly with units?
- Did you add anything not written in the source? Remove it.
- Did you skip any table row or equation relevant to this module? Add it.

SOURCE TEXT (paginated; "=== PDF p.N | printed p.M ===" marks each page):
{paginated_text}
```

La parte del documento va **antes** de las instrucciones variables del módulo y el bloque se marca para **caché de *prompt*** del proveedor, de modo que los cinco módulos reutilicen el mismo texto de entrada con descuento de lectura de caché.

#### 18.5.3 Listas de comprobación por módulo (resumen)

| Módulo | Lista que se inyecta en la petición |
|---|---|
| A | Problema, hipótesis, alcance, cada dispositivo, cada carta, cada iluminante, cada instrumento de medida, cada conjunto de datos y su partición |
| B | Todos los símbolos definidos, todas las ecuaciones numeradas y las no numeradas que definen modelo, pérdida o métrica, convenciones de matrices |
| C | Cada procedimiento descrito paso a paso, cada parámetro con valor, cada requisito `shall/should/may`, cada criterio numérico de aceptación |
| D | Cada tabla de resultados (todas las filas relevantes), cada comparación, protocolo de evaluación de cada resultado, incertidumbres |
| E | Supuestos, invariancias declaradas, limitaciones declaradas, y las afirmaciones atómicas derivadas **exclusivamente** de los elementos ya extraídos del mismo documento |

Las afirmaciones del módulo E se construyen a partir de los elementos extraídos en A–D (se pasan como entrada), para que no puedan introducir contenido nuevo.

#### 18.5.4 Petición de auditoría (P2, modelo B)

```text
You are an independent auditor. You receive (1) the source pages and (2) an extraction record
produced by another system. You did not produce it. Your job is to find errors, not to be
agreeable.

For EACH item in the record return a verdict:
  supported | partially_supported | unsupported | wrong_value | wrong_unit |
  wrong_locator | quote_not_verbatim | missing_condition | overgeneralized | wrong_origin
and a short reason with the page where you checked.

Then list OMISSIONS: statements, equations, table rows, parameters or requirements in the
source that matter for operating or validating a calibration workflow and are absent from
the record, with page and a verbatim quote.

Also audit, for every equation: LaTeX fidelity, symbol definitions, dimensional consistency
and matrix orientation (row vs column) as stated by the source.

Do not add items that are not in the source. Do not correct values from memory.
```

Salida: objeto con `item_verdicts[]`, `omissions[]`, `equation_audit[]`, `global_flags[]`.

#### 18.5.5 Petición de síntesis (P3)

```text
Input: a VERIFIED extraction record (no source document) and a CLOSED vocabulary list.
Task: (1) write "operational_summary" (max 150 words) using only information present in the
record; (2) propose links between claims and vocabulary ids using ONLY ids from the list, with
a relation type and a one-sentence rationale; return null when nothing fits; (3) list
vocabulary the source uses that is missing from the list; (4) draft rule sketches only when a
claim has a numeric threshold with explicit conditions. Never invent ids, values or conditions.
```

### 18.6 Puertas de verificación determinista

#### Puerta 1 (sobre la salida de P1)
| Comprobación | Criterio | Acción si falla |
|---|---|---|
| Esquema JSON | 100 % válido; campos obligatorios presentes | Reintento del módulo |
| **Cita literal** | La cita (normalizada: espacios, guiones, ligaduras, comillas) aparece en la página indicada con similitud ≥ 0,97 | Elemento rechazado y reintento dirigido |
| **Número verificable** | Todo valor numérico del elemento aparece en la cita o en la misma tabla o ecuación | Elemento rechazado |
| **Unidades** | La unidad se interpreta con la biblioteca de unidades o está en el glosario de unidades de la plataforma | Marca `unit_unresolved` |
| **Localizador** | La página existe; el tipo de localizador es coherente con la cita (ecuación ↔ bloque matemático, tabla ↔ celda) | Rechazo |
| **LaTeX** | Compila con el analizador; los símbolos usados están definidos en `symbols[]` o marcados como no definidos | Marca `latex_invalid` o símbolo sin definir |
| **Cobertura de tablas** | Proporción de números de las tablas extraídas en P0 que aparecen en `results[]` o `parameters[]` | Si < 0,8, reintento del módulo D con las tablas omitidas |
| **Cobertura de ecuaciones** | Ecuaciones numeradas detectadas en P0 frente a ecuaciones extraídas | Reintento |
| **Prohibiciones** | Ausencia de `inferred`, de referencias a la plataforma y de primera persona | Rechazo |
| **Idioma** | `statement` y demás campos libres en inglés; cita en idioma original | Reintento |

#### Puerta 2 (tras auditoría)
- Un elemento con veredicto `unsupported`, `wrong_value`, `wrong_unit`, `wrong_locator` o `quote_not_verbatim` se descarta o se corrige solo si la corrección también pasa la Puerta 1.
- Una **discrepancia** entre extractor y auditor va al árbitro (P2b) con imágenes de la página. Si el árbitro no confirma, el elemento queda como `disputed` y no genera `CLM` operativa.
- Las **omisiones** que supere cierto umbral de relevancia generan una segunda pasada de extracción dirigida.
- Un DR con más de un 10 % de elementos descartados tras P2 se marca `low_confidence` y requiere revisión humana de todo el documento.

### 18.7 Del DR a Markdown, BD y conocimiento

**Render determinista.** Una plantilla de código genera el Markdown L4 con las anclas habituales y nuevas:

| Ancla | Contenido |
|---|---|
| `{#problem_and_scope}` | Módulo A: problema, hipótesis, alcance |
| `{#metrological_setup}` | Módulo A: montaje |
| `{#terms_and_symbols}` | Módulo B |
| `{#mathematical_formulation}` | Módulo B: ecuaciones con localizador |
| `{#procedures_described}` | Módulo C: procedimientos de los autores |
| `{#parameters_and_thresholds}` | Módulo C |
| `{#normative_requirements}` | Módulo C (normas) |
| `{#reported_results}` | Módulo D, con el protocolo de evaluación visible |
| `{#assumptions_and_invariants}` | Módulo E |
| `{#limitations_and_failure_modes}` | Módulo E |
| `{#atomic_claims}` | Tabla de `CLM` |
| `{#platform_relevance}` | Módulo F, claramente delimitado como análisis de la plataforma |

El render respeta las reglas de higiene del repositorio: prosa impersonal, sin rutas locales ni nombres de archivo en el cuerpo, procedencia en el *front matter* (`upstream_origin`: modelos, versión de plantilla, hash del texto, fechas) y localizadores impresos exactos.

**Mapeo a la base de datos (sección 6).**

| Elemento del DR | Destino |
|---|---|
| Documento renderizado | `csk_core.documents` + `csk_core.chunks` (un chunk por sección con ancla, por idioma) |
| `claims[]` | `csk_core.claims` (`verification_level: pending_visual_check` hasta verificación visual) |
| `symbols[]`, `terms[]` | Candidatos de `glossary` y de `state_vars` (revisión humana) |
| `parameters[]`, `acceptance_criteria[]`, `normative_requirements[]` | Base para `RUL` (K2) mediante `claim_keys` y `rule_grounds` |
| `limitations[]` | Base para `DIA` (síntomas, causas, remedios) |
| `procedures[]` | Pista para métodos curados `MTH` (K3), nunca copia directa |
| `links[]` | `entity_relations` en estado de propuesta |

**Verificación visual.** Tomar una muestra estratificada (por tipo de elemento: ecuación, umbral, tabla) y contrastarla con las páginas originales. La tasa de error de la muestra decide si el documento pasa a `verified`. Cada afirmación que respalde una regla publicada debe haberse verificado individualmente.

### 18.8 Variantes por tipo de documento

| Tipo | Módulos prioritarios | Particularidades |
|---|---|---|
| Artículo de método | A, B, D, E | Más peso en ecuaciones, convenciones y protocolo de evaluación |
| Artículo de medida o benchmark | A, C, D | Parámetros experimentales, incertidumbres, conjuntos de datos |
| **Norma o guía** (ISO, FADGI, Metamorfoze) | C (`normative_requirements`, `acceptance_criteria`), A | `modality` obligatoria, extracción exhaustiva de tablas de umbrales, referencias cruzadas entre cláusulas, partición por cláusulas |
| Revisión (*review*) | A, E | Mayoría de `cited_from_other_work`; el DR no atribuye a los autores resultados ajenos |
| Tesis o libro | Por capítulos | División por capítulos y DR por capítulo con DR raíz de enlace |
| Documentación de software | C | Procedimientos y parámetros con valores por defecto |

Los documentos en otro idioma (alemán, francés) se procesan igual. Las citas se conservan en el idioma original y el resto de campos se redacta en inglés.

### 18.9 Selección de modelo

#### 18.9.1 Requisitos del trabajo

| Requisito | Motivo |
|---|---|
| Ventana ≥ 200 k tokens, idealmente ≥ 1 M | Artículos completos y normas extensas en una sola entrada, para evitar cortes |
| **Salida estructurada estricta** (`structured_outputs`) | Esquemas por módulo |
| Entrada de **archivo e imagen** | Páginas con ecuaciones, tablas complejas o escaneos |
| Razonamiento controlable (`reasoning`) | Auditoría y árbitro se benefician de más cómputo |
| Caché de entrada | Cinco módulos sobre el mismo documento |
| Salida larga (≥ 32 k tokens) | Tablas y ecuaciones extensas |
| Fidelidad textual | Prioridad frente a la creatividad: la tarea es copiar y estructurar |

#### 18.9.2 Candidatos en el catálogo (2026-12-12)

Todos con contexto ≥ 200 k, `structured_outputs`, entrada de imagen o archivo salvo indicación. Precios en USD por millón de *tokens* (entrada / salida).

| Modelo | Contexto | Precio | Multimodal | Papel posible |
|---|---|---|---|---|
| `anthropic/claude-sonnet-5.5` | 1 M | 2,00 / 10,00 | texto, imagen, archivo | **Extractor principal** |
| `openai/gpt-6.2-sol` | 1,05 M | 2,00 / 10,00 | texto, imagen, archivo | **Auditor independiente** (familia distinta) |
| `google/gemini-3.1-pro-preview` | 1 M | 2,00 / 12,00 | texto, imagen, archivo, vídeo, audio | Alternativa de extractor o árbitro con páginas en imagen |
| `google/gemini-3.8-flash` | 1 M | 0,83 / 4,13 | texto, imagen, archivo | Extractor económico y *triage* de calidad |
| `anthropic/claude-opus-5.5` | 1 M | 4,00 / 20,00 | texto, imagen, archivo | **Árbitro** de casos disputados y documentos difíciles |
| `openai/gpt-6.1-terra` | 1,05 M | 1,00 / 5,00 | texto, imagen, archivo | Extractor intermedio |
| `deepseek/deepseek-v4-pro` | 1 M | 0,89 / 1,51 | solo texto | Extractor de bajo coste para texto limpio; no sirve para páginas en imagen |
| `anthropic/claude-haiku-5.5` | 1 M | 0,10 / 0,50 | texto, imagen, archivo | Comprobaciones auxiliares de bajo coste |
| `x-ai/grok-4.7` | 500 k | 2,00 / 6,00 | texto, imagen, archivo | Segunda opinión (cuarta familia) |

Los modelos configurados hoy en `openrouter_distiller.py` (`openai/gpt-4.1-mini` y `deepseek/deepseek-chat-v3-0324`) siguen en el catálogo, pero son de generaciones anteriores. `deepseek-chat-v3-0324` solo admite texto y `gpt-4.1-mini` no tiene razonamiento. Conviene sustituirlos.

> [!WARNING]
> No existe en este análisis una medición propia de calidad de estos modelos sobre literatura de colorimetría. La selección de abajo se basa en capacidades verificables en el catálogo (contexto, esquemas estrictos, multimodalidad, razonamiento) y en la separación por familias. **La elección final debe salir de la prueba comparativa de 18.9.4.**

#### 18.9.3 Recomendación

| Rol | Modelo recomendado | Alternativa | Justificación |
|---|---|---|---|
| **Extractor (P1) y síntesis (P3)** | `anthropic/claude-sonnet-5.5` | `google/gemini-3.1-pro-preview` | Gama alta con ventana de 1 M, esquemas estrictos, entrada de archivo e imagen y salida de hasta 128 k. Precio moderado frente a los modelos de máxima gama |
| **Auditor (P2)** | `openai/gpt-6.2-sol` | `x-ai/grok-4.7` | **Familia distinta** de la del extractor: reduce errores correlacionados. Mismo nivel de precio y contexto |
| **Árbitro (P2b) y documentos difíciles** | `anthropic/claude-opus-5.5` | `google/gemini-4-carbon` | Solo para elementos en disputa o documentos con ecuaciones densas y escaneos. Uso esperado en una minoría de los casos |
| **Modo económico** | `google/gemini-3.8-flash` como extractor | `deepseek/deepseek-v4-pro` (solo texto) | Para lotes grandes de documentos sencillos, con el mismo auditor |

**Mejor candidato inicial: `anthropic/claude-sonnet-5.5` como extractor con `openai/gpt-6.2-sol` como auditor.** La razón no es una puntuación de pruebas públicas, sino la combinación de: contexto de un millón de *tokens*, salida estructurada estricta, entrada de archivo e imagen, razonamiento, caché de entrada y familias distintas para extracción y auditoría. Si la prueba comparativa lo contradice, prevalece la prueba.

**El coste no es la restricción.** Con el tamaño del corpus (del orden de cientos de fuentes) el gasto total con modelos de gama alta es de decenas de dólares (estimación en 18.9.5). Conviene optimizar **exactitud y verificabilidad**, no precio por *token*.

#### 18.9.4 Prueba comparativa (obligatoria antes del lote completo)

1. **Conjunto de oro.** 10–12 documentos representativos anotados por el autor: ecuaciones densas, norma con tablas de umbrales, artículo con resultados en tablas, escaneo antiguo, artículo en otro idioma, documento muy largo, revisión bibliográfica.
2. **Anotación de oro mínima.** Para cada documento, 25–40 elementos clave con localizador exacto (ecuaciones, umbrales, requisitos, resultados, limitaciones declaradas). El esfuerzo es de unas pocas horas y es la referencia permanente de regresión.
3. **Modelos a comparar.** Extractores: `claude-sonnet-5.5`, `gemini-3.1-pro-preview`, `gpt-6.1-terra`, `gemini-3.8-flash`, `deepseek-v4-pro`. Auditores: `gpt-6.2-sol`, `claude-sonnet-5.5`, `grok-4.7`. Árbitro: `claude-opus-5.5`.
4. **Métricas.**

| Métrica | Definición | Umbral de aceptación |
|---|---|---|
| Recall de elementos de oro | Elementos de oro recuperados | ≥ 0,90 |
| Precisión (soportado) | Elementos con veredicto `supported` según auditor y muestreo humano | ≥ 0,97 |
| Cita literal válida | Cita encontrada en la página indicada | ≥ 0,99 |
| Fidelidad numérica | Valores idénticos a la fuente | 1,00 en valores de umbral y requisito |
| Localizador correcto | Página y tipo correctos | ≥ 0,97 |
| Ecuaciones | LaTeX equivalente tras normalización | ≥ 0,95 |
| Validez de esquema al primer intento | Sin reintentos | ≥ 0,95 |
| Alucinaciones (elementos sin soporte) | Tras Puerta 1 | ≤ 1 % |
| Detección de errores del auditor | Errores sembrados en un DR de prueba | ≥ 0,90 |
| Coste y latencia por documento | Medidos con la configuración final | Registro |

5. **Regla de decisión.** Se elige el extractor con mayor *recall* que cumpla precisión y fidelidad, y entre empatados, el más barato. El auditor se elige por la detección de errores sembrados y por pertenecer a una familia distinta. Se repite la prueba cuando cambie la generación del modelo.

#### 18.9.5 Estimación de coste (orden de magnitud)

Supuestos: artículo medio de unos 25 k *tokens* de texto, 12 k de salida estructurada total, 15 % de documentos escalados a árbitro, sin contar *tokens* de razonamiento (que pueden duplicar la salida).

| Pase | Modelo | Coste por documento (aprox.) |
|---|---|---|
| P1 (5 llamadas con caché) | `claude-sonnet-5.5` | 0,15 – 0,30 USD |
| P2 auditoría | `gpt-6.2-sol` | 0,10 – 0,20 USD |
| P2b árbitro (15 % de casos) | `claude-opus-5.5` | 0,05 – 0,10 USD promedio |
| P3 síntesis | `claude-sonnet-5.5` | 0,03 – 0,06 USD |
| **Total** | | **≈ 0,35 – 0,65 USD por documento** |

Para unos 200 documentos, entre **70 y 130 USD** en una pasada completa, y menos de la mitad con el modo económico. Una norma extensa puede costar varias veces más.

#### 18.9.6 Configuración de la API de OpenRouter

- **Salida estructurada estricta** con `response_format: {type: "json_schema", json_schema: {strict: true, ...}}` y `provider: {require_parameters: true}` para que OpenRouter solo dirija a proveedores que admiten el parámetro.
- **Determinismo.** El catálogo muestra que `claude-sonnet-5.5`, `claude-opus-5.5` y `gpt-6.2-sol` **no declaran `temperature`**, y que `seed` solo figura en algunos. La regla `temperature = 0.0` de `AGENTS.md` §4 está redactada para modelos locales. Para OpenRouter se aplica así: se envía `temperature: 0` solo cuando el modelo lo declara; el control de reproducibilidad pasa a ser el **hash de entrada y plantilla, la caché de resultados y las puertas deterministas**, y se registran los parámetros efectivos.
- **Razonamiento.** `reasoning_effort` alto para P2 y P2b, medio para P1. Los *tokens* de razonamiento se descartan del DR y se contabilizan.
- **Caché de entrada.** Texto del documento al principio del mensaje y marcado para caché cuando el proveedor lo admita; los cinco módulos se lanzan en secuencia rápida o en paralelo tras el primero para aprovechar la caché.
- **Esquemas.** Estrictos (`additionalProperties: false`, todos los campos requeridos, `null` para ausencias). Se evitan construcciones poco compatibles entre proveedores (`oneOf` anidados, recursión). Se prueba cada esquema contra cada modelo candidato.
- **Reintentos.** Solo para los elementos fallidos (reintento dirigido), con el mensaje de error de la puerta incluido en la petición. Máximo 2 reintentos por módulo.
- **Catálogo vivo.** Antes de cada lote, una comprobación consulta `/api/v1/models`, verifica que los modelos configurados existen, siguen aceptando `structured_outputs`, no tienen fecha de caducidad próxima y no han cambiado de precio más de un umbral. Un modelo alias (`~vendor/model-latest`) **no se usa** en producción, porque cambia sin aviso.
- **Privacidad y licencia.** El texto de las publicaciones se envía a terceros. Los documentos con restricciones de licencia o confidencialidad (normas de pago) se envían solo con política de no retención y sin entrenamiento en los proveedores (`provider.data_collection: "deny"`), o se destilan con modelo local.
- **Registro.** Cada llamada guarda en `csk_mining.distillation_runs`: modelo exacto devuelto por la API, parámetros, versión de plantilla, hash de entrada, uso de *tokens* (entrada, salida, razonamiento, caché), coste y latencia.

### 18.10 Criterios de aceptación de un destilado

Un documento destilado se considera aceptable para la fase de reglas cuando:

- Todos los elementos superan la Puerta 1 y no hay veredictos negativos del auditor sin resolver.
- El 100 % de las afirmaciones que respaldan una regla (`rule_grounds`) han sido verificadas visualmente contra la página original.
- La cobertura de tablas y ecuaciones es ≥ 0,9 o las omisiones están justificadas.
- `evaluation_protocol` figura en todos los resultados y los resultados de ajuste de entrenamiento no se presentan como validación.
- No hay referencias a la plataforma fuera del módulo F ni contenido no atribuido a la fuente.
- Los metadatos de ejecución (modelo, plantilla, hash, coste) están completos.

### 18.11 Cambios necesarios en el código del repositorio

| Elemento | Cambio |
|---|---|
| `registry/templates/TPL_L4_paper_distillation.md` | Pasa a ser salida del render determinista (anclas nuevas, inglés). Se retira como plantilla de redacción libre |
| `pipelines/lmstudio_distiller.py` y `openrouter_distiller.py` | Unificar en un paquete `pipelines/distillation/` con: preparación (P0), módulos y esquemas, puertas, auditoría, árbitro, síntesis, render y registro de ejecución. El modo local se conserva para documentos restringidos |
| `PASS1_JSON_SCHEMA`, `PASS2A_AUDIT_SCHEMA` | Sustituidos por los esquemas modulares del DR y el esquema de veredictos |
| `verify_anchor_quotes`, `_chunk_pages_by_budget` | Reutilizar como base de la Puerta 1 y del particionado |
| `DEFAULT_OR_EXTRACTOR`, `DEFAULT_OR_AUDITOR` | Configuración externa por rol y versión, con comprobación del catálogo vivo |
| `pipelines/validate_csk.py` | Nuevas comprobaciones: anclas de L4, `verification_level`, coherencia entre `CLM` y el DR, idioma canónico |
| Base de datos | Tablas `csk_mining.distillation_runs` y `csk_core.claims` (sección 6.3) y almacenamiento del DR como `jsonb` versionado, para poder regenerar el Markdown |

### 18.12 Riesgos y decisiones abiertas

| Tema | Riesgo | Mitigación |
|---|---|---|
| Fidelidad en ecuaciones de PDF | El texto extraído suele romper la notación | Imágenes de página para ecuaciones, `transcription: from_image` y auditoría específica |
| Alucinación de citas | El modelo inventa una cita plausible | Puerta 1 comprueba la cita contra el texto, sin excepción |
| Derecho de uso de las fuentes | Envío de texto con derechos a terceros y almacenamiento de citas | Política de retención del proveedor, citas ≤ 30 palabras, textos íntegros fuera del repositorio |
| Modelos que cambian | Un modelo desaparece o cambia de comportamiento | Fijar la versión, catálogo vivo, suite de oro como regresión en cada cambio |
| Coste de la anotación de oro | Tiempo del autor | 10–12 documentos, 25–40 elementos cada uno; reutilizable como regresión permanente |
| Normas de pago extensas | Coste y licencia | Particionado por cláusulas y destilación solo de las partes usadas |
| Documentos escaneados | Texto de baja calidad | Puerta 0 detecta calidad de OCR; ruta con imágenes y modelo multimodal |

### 18.13 Decisiones que se solicitan

1. **Aprobar el DR como formato primario** y el render determinista a Markdown (el modelo no redacta documentos).
2. **Aprobar la separación de pases** (extracción, auditoría con otra familia, síntesis sobre lo verificado).
3. **Aprobar la prueba comparativa de 18.9.4** y el conjunto de oro, antes de lanzar el lote completo. Se propone arrancar con `claude-sonnet-5.5` (extractor) y `gpt-6.2-sol` (auditor) como configuración de partida.
4. **Elegir los 10–12 documentos del conjunto de oro** entre los que ya tienes en Zotero, incluyendo al menos una norma con tablas de umbrales (ISO 19264-1 o FADGI), un escaneo antiguo y un artículo no inglés.
