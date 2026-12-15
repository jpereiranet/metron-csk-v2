# Estado y pendientes — 2026-12-15 (cierre parcial de F2)

Documento de trabajo (español). Resume lo procesado hasta ahora en la cadena C4 → F0–F3 → F2 y lista lo que queda,
para poder retomar sin depender del historial de la conversación. Diseño de referencia:
`docs/design/DISENO_PUERTA_POR_ITEM.md`; auditoría general: `docs/AUDITORIA_2026-12-15.md`.

**Nada está commiteado en ninguno de los dos repositorios.**

## 1. Lo procesado

| Fase | Qué hace | Resultado | Coste |
|---|---|---|---|
| C4 | Ingesta staging → bundle K4 (registro de ids de claim, política `audited`) | 77 docs, 924 chunks, 78 claims auditadas | — |
| ADR 0005 | Gate 1 tolerante (espacios/guiones, ±1 página) + ingesta solo de claims auditadas | 81,8 % de citas verificadas | — |
| F0 | Reevaluación offline por ítem (7.653 ítems, 74 fuentes) | aceptados solo por Gate 1: 4.916 | 0 |
| F1 | `item_key` determinista + verificadores por `quote_kind` | aceptados 5.236 (68,4 %); usable/parcial 23/51 | 0 |
| F3 | Reparación de símbolos de ecuaciones (57 fuentes) | 1.031 pedidos → 479 reparados, 233 sin resolver, 320 rechazados por Gate 1 | 1,65 USD |
| F2 | Auditoría por ítem con `item_key` explícito (ejecución completa) | ver abajo | ≈ 0,95 USD hasta ahora |

### F2 — estado de la ejecución completa (medido a las 19:49)

- **72 de 78 fuentes** con `audit_items.json` (las 78 con `dr.json`; 31 directorios más no tienen `dr.json`, es decir, no se han extraído).
- **6.029 ítems auditados**, 0 errores de modelo, 4 claves sin veredicto (`B.symbols:Ω` en SRC-000032 y SRC-000053, `A.setup.targets:target domain Ω (polytope)` en SRC-000053, `B.symbols:ā*, b̄*` en SRC-000074). Todas son claves con caracteres Unicode que el modelo no devolvió idénticas; quedan `unaudited`.
- **Tiempo:** de 18:44 a 19:49, unos **65 min** para 72 fuentes (≈ 0,9 min por fuente, dominado por la extracción de texto del PDF más las llamadas secuenciales). Faltan 6 fuentes (SRC-000029, 037, 051, 078, 095, 104): ≈ 6–10 min. Después corre `regate_staging.py` (re-lee los PDFs; no medido, estimar unos 10–20 min).
- **Veredictos:** supported 5.082 (84,3 %), partially_supported 472, wrong_locator 237, overgeneralized 87, wrong_value 77, missing_condition 20, unsupported 19, wrong_origin 16, wrong_unit 11, quote_not_verbatim 8.
- **Coste:** 0,954 USD en 72 fuentes (≈ 1,05 USD extrapolado a las 78), muy por debajo de los 6 USD estimados en el diseño (precios de haiku + caché de prefijo).
- Con 84 % `supported` y solo 0,3 % `unsupported`, el auditor podría ser indulgente. **Esto no está validado** hasta tener el conjunto dorado.

La tarea en segundo plano (`b7y185xhj`) sigue en marcha: termina la auditoría de las 6 fuentes restantes y luego ejecuta
`scripts/regate_staging.py --dr-name dr.repaired.json --write-items`, que sobrescribe `staging/distill_v2/_regate_report.json` y los `items.json`.

## 2. Cierre de F2 (HECHO el 2026-12-15 20:xx)

La ejecución terminó: 75 fuentes, 5.675 ítems, 0,93 USD. Resultados estrictos: 5.154 de 8.132 ítems aceptados, 19 usable / 55 partial, 633 `discrepancy` y 368 `rejected`. Detalle en §15 del documento de diseño. Lo que sigue de esta lista ya está hecho salvo la comprobación final (server/app_src, ruff, pytest).

### Lista original

1. Esperar a que termine la tarea en segundo plano y leer `audit_all.log` (línea final `sources=… total cost`) y `regate_f2.log`.
2. Tomar de `_regate_report.json` los resultados estrictos: `accepted_strict`, `grade_strict`, medianas de cobertura A–E, número de fuentes usable/parcial/inutilizable.
3. Añadir «§15 Resultados de F2» a `docs/design/DISENO_PUERTA_POR_ITEM.md`.
4. Actualizar `docs/AUDITORIA_2026-12-15.md` con el estado F0–F3 + F2.
5. Reenganchar `server/app_src` (`python scripts/sync_server_context.py`), `ruff` sobre los ficheros tocados y suite completa de `pytest` (la última ejecución completa fue antes de F2: 184 passed).
6. Reintentar a mano las 4 claves Unicode sin veredicto (o dejarlas `unaudited`, que es el comportamiento seguro).

## 3. Pendientes de diseño (siguientes pasos, no solicitados aún)

| Id | Tarea | Notas |
|---|---|---|
| F4 | Ingesta/render a partir de `items.json` (sustituir `_claim_audit_status` en `ingest.py`) | ADR 0006; tareas en `benchmarks/` para el comportamiento visible a agentes |
| Gold | Conjunto dorado pequeño, precisión ≥ 0,95 | Medir indulgencia del auditor (84 % supported); ADR sobre elección de modelo auditor |
| P2b | Arbitraje de ítems `discrepancy` | Hoy solo hay arbitraje en el flujo legado |
| Re-extracción | 31 fuentes sin `dr.json` y las que fallaron (3 `schema_invalid`, 1 `pdf_not_found`) | Con el prompt corregido (`page_pdf` vs `page_printed`) |
| Símbolos | Auditar los 479 símbolos reparados; reintentar los 233 sin resolver | Algunos significados son inferencias suaves |
| Pipeline vivo | Puerta por ítem en `openrouter.py`; sustituir `P1_retry` | `P1_retry`: 495 llamadas, ≈ 8 USD, 0 recuperaciones |
| Modelos | Extractor y auditor de familias distintas (hoy gemini vs. anthropic: correcto) | Mantener ids en `config/distill_models.yaml`, sin alias |

## 4. Pendientes generales de la auditoría (no relacionados con F2)

- Embeddings/búsqueda sobre chunks y `csk_lookup` sobre K4.
- Flujo de revisión de claims `pending_visual_check → verified`.
- Retirar las herramientas `knowledge_*` de v1.
- Vocabulario multi-app fusionado para `PostgresBackend`; inserciones por lotes en la evaluación por regla.
- Descripciones CAP en español en el exportador de la app.
- Divergencia de `server/app_src`; conocimiento duplicado en `knowledge_m5.py`/`knowledge_m9.py`.
- 60 errores de `ruff` previos en ficheros no tocados.
- Actualizar README / HISTORY / roadmap (`docs/00_ROADMAP.md`).
- **Commitear el trabajo** (Conventional Commits, en inglés): hay muchos ficheros nuevos y modificados sin commit en ambos repos.

## 5. Cómo retomar si se interrumpe

```powershell
# Reanuda la auditoría (omite fuentes que ya tienen audit_items.json)
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONPATH='src'
F:\anaconda3\envs\metron-csk-v2\python.exe scripts\audit_items.py
# Reevaluación por ítem con los veredictos con clave
F:\anaconda3\envs\metron-csk-v2\python.exe scripts\regate_staging.py --dr-name dr.repaired.json --write-items
```

Los scripts de reparación y auditoría son reanudables (`--redo` fuerza repetir); no sobrescriben `dr.json`.
