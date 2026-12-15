# Diseño — Puerta por ítem y auditoría completa de la destilación

- Estado: **propuesta** (sin implementar). Origen: `docs/AUDITORIA_2026-12-15.md`, hallazgo C4; sigue a `docs/adr/0005`.
- Alcance: §18 del diseño (pipeline P0→P3, Puertas 1 y 2). Requiere un ADR (0006) al aprobarse porque cambia la semántica de las puertas.
- Documento de trabajo del autor: no es conocimiento publicado.

## 1. Problema, medido

Datos sobre las 77 fuentes de `staging/distill_v2` (registro de incidencias de `summary.json`, puerta antigua):

| Medida | Valor |
|---|---|
| Ítems con evidencia (módulos A–E) | 8 370 |
| Ítems con ≥1 incidencia bloqueante | 2 659 (31,8 %) |
| Fuentes con ≤10 % de ítems fallidos | 11 de 77 |
| Fuentes con ≤25 % / ≤50 % | 25 / 53 |
| Fallo por grupo | ecuaciones 49 %, símbolos 39 %, claims 34 %, parámetros 30 %, resultados 27 %, términos 25 % |
| Causa dominante | `quote_not_verbatim` 2 787 de 3 062 incidencias bloqueantes (91 %) |

Consecuencias del diseño actual:

1. **Todo o nada.** Un ítem fallido suspende el documento entero; el 68 % de ítems correctos no puede aprovecharse.
2. **Los reintentos no convergen.** `P1_retry`: 495 llamadas, 7,98 USD, 0 documentos recuperados (el reintento rehace el módulo completo y reintroduce fallos).
3. **La Puerta 2 audita una muestra.** P2 emite ~50 veredictos por fuente aunque hay ~110 ítems. De 700 claims, 600 no se auditaron.
4. **Referencias incompatibles.** Gate 1 usa `module_e.claims[3]` (índice); el auditor usa `module_e.claims[C-001] …` (clave + texto). La ingesta tuvo que casar por prefijo.
5. **La prosa derivada no tiene estado propio.** El Markdown y el Módulo F se renderizan sobre todo el DR, incluidos ítems no verificados.

Coste de referencia (registro de ejecuciones): P1 ≈ 0,014 USD/llamada, P2 ≈ 0,0145, P2b ≈ 0,022, P3 ≈ 0,006.

## 2. Principios

- **Fail-closed por ítem.** Un ítem solo entra si pasó la verificación determinista **y** la auditoría independiente. Falta de evidencia ⇒ excluido, nunca «aceptado por defecto».
- **El documento es un agregado, no un veredicto.** Se publica lo verificado y se informa de la cobertura; no se rechaza ni se acepta por completo.
- **Ningún modelo promueve.** Todo sigue siendo `draft` / `pending_visual_check` (AGENTS §7). La puerta decide *qué se ingiere en staging*, no qué es `verified`.
- **Determinismo y trazabilidad.** Mismo DR + mismas páginas ⇒ mismo estado por ítem. Cada exclusión lleva código y motivo.

## 3. Modelo de datos

### 3.1 Identificador estable de ítem

`item_key = <group>:<local_key>`; `local_key` proviene del DR cuando existe (`claim_key`, `symbol`, `eq_number`) y, si no, de `sha8(texto normalizado + página)`. Se añade `item_key` a los esquemas del DR para los ítems que hoy solo tienen índice. Gate 1, auditor, árbitro, render e ingesta usan **solo** `item_key`; el índice deja de aparecer en refs.

### 3.2 Estado por ítem

```
ItemRecord:
  item_key, group, module
  g1: pass | fail | adjusted           # determinista, con lista de códigos
  g2: supported | discrepancy | rejected | unaudited
  arb: keep | corrected | drop | null  # solo si hubo discrepancia
  status: accepted | excluded
  reasons: [codigo, ...]
```

Regla de decisión (pura, sin red):

```
accepted  ⇔ g1 ∈ {pass, adjusted}
          ∧ g2 = supported  ∨  (g2 = discrepancy ∧ arb ∈ {keep, corrected})
          ∧ todas sus dependencias están accepted           # ver §3.3
excluded  en cualquier otro caso (incluye g2 = unaudited)
```

### 3.3 Dependencias entre ítems (cascada)

| Ítem | Depende de | Si la dependencia se excluye |
|---|---|---|
| ecuación | símbolos de `variables` | la ecuación se excluye (variable sin definir ⇒ ya es incidencia `symbol_undefined`) |
| resultado (D) | parámetros/condiciones citadas | se mantiene, con `conditions_incomplete: true` |
| claim (E) | resultados o parámetros de los que deriva (`derived_from`, a añadir al esquema) | se excluye |
| Módulo F | cualquier ítem A–E | F se **regenera** solo sobre ítems `accepted` (P3 ya opera solo sobre el DR) |

La cascada se calcula en un único recorrido topológico determinista; los ciclos se tratan como error de esquema.

### 3.4 Veredicto de documento

Cobertura y calidad, no pass/fail:

```
coverage_by_module = accepted / extracted        (A..E)
document_grade:
  usable      ⇔ cobertura ≥ 0.60 en C y D y ≥ 0.50 en B, y sin omisión crítica abierta
  partial     ⇔ al menos un módulo ≥ 0.30
  unusable    ⇔ resto
```

Umbrales iniciales provisionales; se calibran con el gold set (§7). Solo `usable` y `partial` generan documento ingerible; `unusable` queda para re-extracción.

## 4. Puerta 1 por ítem

1. Cada ítem se evalúa de forma independiente (hoy ya se hace; solo cambia la agregación): `item.g1 = fail` si tiene alguna incidencia bloqueante dentro de su ref.
2. Incidencias de documento (esquema global, prosa en primera persona) pasan a **incidencia de ítem** cuando la ref lo permite; las que no, quedan como `document_issue` (bloquean solo el render de esa sección).
3. **Verificación por tipo de evidencia** (`quote_kind`), sustituyendo la comprobación literal única:

| `quote_kind` | Verificación | Motivo |
|---|---|---|
| `text` | literal normalizado (+ADR 0005) | prosa extraíble |
| `table` | los números del ítem deben aparecer en las celdas extraídas por P0 de la página (comparación numérica con tolerancia de formato); no se exige literalidad | el modelo compone la cita desde celdas |
| `equation` | símbolo + número de ecuación presentes en P0; LaTeX validado sintácticamente; contraste visual queda `pending_visual_check` | los fragmentos matemáticos no son texto extraíble (4,9 % de las citas) |
| `figure` | no verificable de forma determinista ⇒ `g1 = pass` solo si el locator existe en P0; el ítem nace `pending_visual_check` y nunca es elegible para reglas | no se extraen valores de figuras (regla 3 del prompt) |

4. Límite de 30 palabras: el recorte determinista al límite se registra como `quote_truncated` (no bloqueante) si el prefijo sigue siendo literal.

## 5. Reparación dirigida (sustituye a `P1_retry`)

- Solo se reintentan **los ítems fallidos**, con su cita fallida y el texto de la página declarada ±1; salida: ítem corregido o `drop`.
- Máximo 1 pasada; el ítem corregido vuelve a pasar Gate 1 completo.
- Coste esperado: ≈2 659 ítems fallidos en total; en lotes de 20 ítems por llamada ≈133 llamadas × ~0,015 ≈ 2 USD para todo el corpus actual, frente a 7,98 USD sin resultado.
- Si el modelo no puede citar literalmente, el ítem se excluye; nunca se relaja la verificación.

## 6. Puerta 2: auditoría de cobertura total

1. **Lotes por módulo** (A, B, C, D, E por separado, ≤ 40 ítems por lote) con `item_key` explícito. El prompt de auditoría devuelve exactamente un veredicto por `item_key` entregado.
2. **Cobertura obligatoria:** un lote cuyo conjunto de `item_key` devueltos no coincide con el enviado se reintenta una vez; lo que siga faltando queda `unaudited ⇒ excluded`.
3. Solo se auditan ítems con `g1 ∈ {pass, adjusted}` (no se paga auditoría de lo ya excluido).
4. Árbitro (P2b) sin cambios, con refs por `item_key`.
5. Coste estimado: ≈5 llamadas P2 por fuente ≈ 0,07 USD/fuente ⇒ ≈5,6 USD para 77 fuentes, más P2b (~1,7 USD ya gastados como referencia).
6. Omisiones: se mantienen como lista; una omisión `critical` mantiene `document_grade ≠ usable` hasta una pasada de extracción dirigida (reutiliza el mecanismo de §5).

## 7. Calibración y evaluación (AGENTS §10)

- Gold set mínimo: 5 fuentes ya destiladas, anotadas a mano por ítem (accept/reject). Medidas: precisión y recall de `accepted` frente a la anotación; el objetivo es **precisión ≥ 0,95** (preferible perder ítems a admitir erróneos).
- `benchmarks/`: tarea «ingesta no contiene claims con cita inexistente» (consulta determinista contra los PDF) y «el mismo DR produce el mismo `ItemRecord`».
- Medición previa sin coste: re-evaluar offline los 77 DR existentes con la nueva agregación (no hay llamadas a modelos) para fijar umbrales de §3.4.

## 8. Cambios en componentes

| Componente | Cambio |
|---|---|
| `schemas/distillation-record.schema.json` | `item_key` en ítems; `derived_from` en claims; `quote_kind` obligatorio con enum cerrado |
| `distill/gates.py` | `run_gate1` devuelve `ItemRecord[]` + `document_issues`; verificadores por `quote_kind`; `passed` sustituido por `document_grade` |
| `distill/openrouter.py` | `P1_retry` → `repair_items`; auditoría en lotes; nuevo paso `resolve_items` (cascada, determinista) |
| `distill/render.py` | renderiza solo `accepted`; sección «Coverage» con cifras por módulo y exclusiones; F regenerado sobre aceptados |
| `distill/ingest.py` | sustituye `_claim_audit_status` por lectura de `items.json` (nuevo artefacto por fuente) |
| `scripts/distill_source.py` | escribe `items.json` y `summary.json` con cobertura/grade |
| `scripts/regate_staging.py` (nuevo) | re-evalúa DR existentes offline y rellena `items.json` sin LLM |

Compatibilidad: `summary.json` conserva `gate1_passed`/`gate2_passed` como derivados (`grade = usable`) durante una versión.

## 9. Plan por fases

1. **F0 (sin coste de modelo):** `regate_staging.py` + agregación por ítem sobre los 77 DR + informe de cobertura. Decide umbrales.
2. **F1:** verificadores por `quote_kind` + `item_key` en esquema (migra DR existentes por derivación de claves).
3. **F2:** auditoría por lotes con cobertura total (≈ 6 USD sobre el corpus actual).
4. **F3:** reparación dirigida; retirada de `P1_retry`.
5. **F4:** ingesta y render sobre `items.json`; ADR 0006; actualizar `benchmarks/`.

Cada fase deja la suite verde y es reversible sin tocar lo publicado.

## 10. Riesgos y preguntas abiertas

| Riesgo / decisión | Nota |
|---|---|
| Auditor y extractor deben seguir siendo familias distintas | ya exigido por AGENTS §7; la auditoría completa aumenta el uso del auditor (haiku-5.5) |
| Un auditor «complaciente» acepta ítems erróneos | de ahí el gold set con precisión ≥ 0,95 y la verificación determinista previa obligatoria |
| La cascada puede vaciar ecuaciones (49 % fallan hoy) | esperado; se prioriza reparación dirigida de símbolos antes de excluir ecuaciones |
| Umbrales de `document_grade` | provisionales hasta F0 |
| ¿Se re-destilan las 46 fuentes restantes antes o después? | recomendación: después de F2, para beneficiarse del prompt corregido y de la auditoría total |
| Citas de figuras | no verificables de forma determinista; fuera de reglas hasta contraste visual |
| `derived_from` requiere cambio de prompt P1 y re-extracción de módulo E | alternativa temporal: derivar dependencias por coincidencia de números/símbolos |

## 11. Decisiones que se piden

1. ¿Aprobar el modelo `ItemRecord` + `document_grade` en lugar de `passed` binario?
2. ¿Aprobar auditoría total en lotes (≈ 6 USD sobre el corpus actual)?
3. ¿Empezar por F0 (offline, gratuita) para fijar umbrales con datos?

## 12. Resultados de F0 (2026-12-15, offline, sin llamadas a modelos)

Implementación: `distill/items.py` (agregación pura), `scripts/regate_staging.py` (re-evalúa los DR con la Puerta 1 actual, ADR 0005, y las veredictos de auditoría guardados; escribe `_regate_report.json` y `items.json` por fuente). Tests: `tests/test_distill_items.py`.

| Medida (74 fuentes evaluadas; 3 con esquema inválido, 1 sin PDF) | Valor |
|---|---|
| Ítems | 7 653 |
| Ítems con fallo bloqueante (Puerta 1 actual) | 2 311 (30,2 %); 544 aceptados con página ajustada |
| Aceptados solo por Puerta 1 | 4 916 (64,2 %) |
| Aceptados exigiendo auditoría (estricto) | 719 (9,4 %) |
| Estado de auditoría de los ítems | supported 1 148 · discrepancy 257 · rejected 479 · **unaudited 5 769 (75 %)** |
| Refs del auditor que no se pueden asignar a un ítem | 533 de 2 498 (21 %) |
| Fuentes con omisión crítica | 24 |

Grado de documento con los umbrales provisionales de §3.4:

| | usable | partial | unusable |
|---|---|---|---|
| Solo Puerta 1 | 18 | 56 | 0 |
| Estricto (con auditoría) | 0 | 34 | 40 |

Cobertura mediana por módulo (solo Puerta 1): A 0,71 · B 0,50 · C 0,69 · D 0,71 · E 0,69. El módulo B (símbolos y ecuaciones) es el cuello de botella.

Conclusiones:

1. Con la agregación por ítem, **18 fuentes serían `usable` y 56 `partial`** frente a 0 aprobadas hoy: el diseño recupera ~64 % de los ítems.
2. La auditoría parcial es el límite del modo estricto: el 75 % de los ítems nunca fue auditado, de modo que F2 (auditoría total) es imprescindible antes de ingerir nada más que claims ya `supported`.
3. El 21 % de los veredictos del auditor usa etiquetas descriptivas («Table1 Sony rows») que no identifican un ítem: confirma la necesidad de `item_key` obligatorio en el prompt del auditor (F1/F2).
4. Los umbrales del grado se mantienen provisionales; la distribución (B en 0,50) sugiere revisar el umbral de B tras reparar símbolos (F3).

## 13. Resultados de F1 (2026-12-15)

Cambios respecto al diseño original:

- **`item_key` se deriva, no lo genera el modelo** (`derive_item_keys` en `distill/items.py`): `<módulo>.<grupo>:<clave natural>` (`claim_key`, `symbol`, `id` de ecuación…) o `…:#<sha8>` del contenido; los duplicados añaden el hash. No hace falta tocar el esquema de salida del LLM (evita pedirle un campo más y que lo invente). Las claves son estables ante inserciones o reordenaciones y únicas por fuente (7 653 claves en 74 fuentes, 0 colisiones). El prompt del auditor (F2) recibirá estas claves para que devuelva un veredicto por clave.
- **El enum real de `quote_kind` es** `text | table_cell | equation | caption | footnote` (no hay `figure`; las figuras no se extraen por regla 3 del prompt).
- Verificadores nuevos en Gate 1, ambos no bloqueantes y visibles en el registro (`table_numeric_match`, `equation_locator_match`):
  - `table_cell`: todos los números de la cita aparecen en la página y al menos la mitad de sus palabras (3+ letras).
  - `equation`: el número de ecuación del `locator` figura en las ecuaciones de P0 o como `(n)` en la página; el contenido sigue `pending_visual_check`.

Efecto sobre el corpus (74 fuentes evaluadas):

| | F0 | F1 |
|---|---|---|
| Ítems con fallo bloqueante | 2 311 | 1 954 |
| Aceptados solo por Puerta 1 | 4 916 | 5 236 (68,4 %) |
| Fuentes `usable` / `partial` (solo Puerta 1) | 18 / 56 | 23 / 51 |
| Cobertura mediana A / B / C / D / E | 0,71 / 0,50 / 0,69 / 0,71 / 0,69 | 0,72 / 0,52 / 0,75 / 0,82 / 0,70 |

Códigos más frecuentes en los ítems tras F1: `symbol_undefined` 1 488 (incidencias, no ítems; muchas ecuaciones repiten símbolos), `quote_not_verbatim` 1 483, `page_adjusted` 606, `equation_locator_match` 246, `table_numeric_match` 225, `first_person_prohibited` 137, `locator_mismatch` 94, `invalid_page` 92.

Lectura: el cuello de botella pasa a ser **`symbol_undefined`** (ecuaciones cuyas variables no están en la tabla de símbolos), que ya no es un problema de citas sino de completitud de la extracción del Módulo B. F3 (reparación dirigida) debe empezar por ahí, antes que por las citas literales. El modo estricto sigue limitado por la auditoría parcial (F2).

## 14. Resultados de F3 — reparación de símbolos (2026-12-15)

Implementación: `distill/repair.py` (+ `prompts/v1/repair_symbols.txt`), `scripts/repair_symbols.py`, tests `tests/test_distill_repair.py` (transporte simulado, sin red). `scripts/regate_staging.py --dr-name dr.repaired.json` evalúa los registros reparados. `dr.json` nunca se sobrescribe; la salida es `dr.repaired.json` + `repair_symbols.json` por fuente.

Diseño efectivo:

- Solo se piden las variables de ecuación sin entrada en `module_b.symbols`, en lotes de 20 por llamada; el modelo extractor responde con símbolos con evidencia literal o los declara `unresolved` (el texto no los define; no se completa con conocimiento externo).
- Se aceptan únicamente símbolos pedidos, y solo si pasan la Puerta 1 (cita literal en la página declarada, esquema). Un lote que falla deja sus símbolos como no resueltos; ya no aborta la fuente.

Resultado sobre 57 fuentes con variables sin definir (coste real: **1,65 USD**, dentro de los 2 USD estimados):

| | Símbolos |
|---|---|
| Pedidos | 1 031 |
| Reparados (definición con evidencia literal) | 479 (46 %) |
| El texto no los define (`unresolved`) | 233 (23 %) |
| Rechazados por la Puerta 1 (cita no literal, normalmente notación matemática) | 320 (31 %) |
| Errores de modelo (respuesta truncada, 4 lotes) | 4 |

Efecto en el corpus (74 fuentes evaluadas, solo Puerta 1):

| | F1 | F3 |
|---|---|---|
| Ítems con fallo bloqueante | 1 954 | 1 872 |
| Aceptados | 5 236 | 5 760 (70,8 % de 8 132) |
| Fuentes `usable` / `partial` | 23 / 51 | **27 / 47** |
| Cobertura mediana B (símbolos y ecuaciones) | 0,52 | 0,62 |
| Cobertura mediana A / C / D / E | 0,72 / 0,75 / 0,82 / 0,70 | igual |

Lectura: casi la mitad de los símbolos faltantes se pueden recuperar con evidencia literal; el 23 % no está definido en el texto (la ecuación queda incompleta de forma legítima) y el 31 % falla porque la cita de la definición es notación matemática que el PDF no extrae como texto: ahí ayudaría un verificador de símbolos por coincidencia del identificador y su contexto, o contraste visual. Los símbolos reparados nacen `pending_visual_check` como todo lo demás y las definiciones son de un único modelo sin auditar: F2 debe auditarlos.


## 15. Resultados de F2 — auditoría por ítem con clave explícita (2026-12-15)

Ejecución completa (`scripts/audit_items.py`, auditor `anthropic/claude-haiku-5.5`, lotes de ≤40 ítems con el texto fuente como prefijo cacheable) seguida de `regate_staging.py --dr-name dr.repaired.json --write-items`.

| Medida | Valor |
|---|---|
| Fuentes auditadas | 75 (≈ 65–70 min en total; ≈ 0,9 min por fuente) |
| Ítems auditados | 5 675 en la pasada completa (+ 355 y 176 del piloto) |
| Coste | 0,93 USD (+ 0,055 del piloto); estimado de diseño: 6 USD |
| Cobertura de claves | ≈ 100 %: 4 claves Unicode sin veredicto (SRC-000032/053/074) y 6 en SRC-000095, que quedan `unaudited` |
| Referencias de auditoría sin resolver | 0 (antes 533 de 2 498) |

Veredictos (6 029 en la primera lectura): `supported` 84 %, `partially_supported` 472, `wrong_locator` 237, `overgeneralized` 87, `wrong_value` 77, resto < 20 cada uno.

Reevaluación por ítem (74 fuentes evaluadas; 3 `schema_invalid`, 1 `pdf_not_found`; 8 132 ítems):

| | F3 (auditoría legada) | F2 |
|---|---|---|
| Ítems g2 `supported` | — | 5 195 |
| `discrepancy` / `rejected` | — | 633 / 368 |
| `unaudited` (casi todos con g1 fallido: 1 872) | 5 769 (75 %) | 1 936 (24 %) |
| Aceptados solo por Gate 1 + auditor | 5 760 (70,8 %) | 5 164 (63,5 %) |
| Aceptados estrictos (exige `supported`) | 719 | **5 154 (63,4 %)** |
| Fuentes `usable` / `partial` | 27 / 47 | **19 / 55** |
| Cobertura mediana A / B / C / D / E | 0,72 / 0,62 / 0,75 / 0,82 / 0,70 | 0,70 / 0,55 / 0,64 / 0,67 / 0,65 |
| Fuentes con omisiones críticas | 24 | 24 |

Lectura:
- El modo estricto deja de ser prohibitivo: de 719 a 5 154 ítems aceptados, porque ahora casi todo ítem que pasa Gate 1 tiene veredicto.
- El auditor rechaza o marca discrepancia en 1 001 ítems (12 %) que Gate 1 aceptaba; por eso bajan los aceptados y la cobertura respecto a F3. Es la información que Gate 1 no podía dar (valores, unidades, condiciones).
- 84 % de `supported` es alto: sin conjunto dorado no se sabe si el auditor es indulgente. Es el siguiente punto a medir antes de tratar estos ítems como fiables.
- Los 633 `discrepancy` esperan arbitraje (P2b) y quedan fuera de la aceptación hasta entonces.
