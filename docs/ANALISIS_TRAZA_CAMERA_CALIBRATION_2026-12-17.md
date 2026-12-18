# Ajustes de `camera-calibrations` para que sus trazas sean minables por Metron

Fecha: 2026-12-17. Hito: MP2 / MP3 (`docs/00_ROADMAP.md`).
Base: una sesión real de la GUI (`tests/fixtures/traces/gui_session`, 76 eventos, 12 operaciones) y lectura del código de `camera-calibrations` (`src/metron_trace`, `src/camera_calibration/trace_adapter`, `.../mcp`, `.../interface/panels/stage09_profiles.py`). Documento de trabajo del autor: no es conocimiento publicado.

Criterio de éxito acordado: **el objetivo se alcanza cuando se guarda un perfil con éxito.** La calidad del perfil se comprueba con otra herramienta; guardarlo expresa la intención de dar el procedimiento por bueno. Por tanto el resultado a registrar es «perfil guardado», no «perfil bueno», y Metron lo tratará así (ADR 0014: *verified* no es *completed*; tampoco *saved* es *validated*).

## 0. Estado (2026-12-17)

| Ajuste | Estado |
|---|---|
| **B1** una sola función de hechos | **Hecho** en `camera-calibrations`: `camera_calibration/session_facts.py`, usada por `get_session_overview` y por el proveedor de estado de la traza. Los 18 hechos que emite son variables del vocabulario de Metron. Los nombres antiguos de la traza (`reference_available`, `patch_measurements_available`, `uniformity_evaluated`) se conservan como alias del mismo valor, para no romper lectores existentes. |
| **A2** el `.cal` cuenta como perfil guardado | **Hecho**: `session.register_cal_manifest` guarda el manifiesto en `exported_cal_manifests`; `profile_exported` y `exported_profile_count` lo incluyen. |
| **A1** resultado del objetivo al guardar | **Hecho**: la operación que guarda un perfil declara `goal_outcome` en `extensions.csk_m7` **solo en el evento de finalización**. `success` = guardado y estructuralmente válido; `failure` = guardado pero inválido; sin declaración si no se guardó nada o el estado es dudoso. GUI: `stage09_profiles._done`. MCP: `export_stage_09_profile` y `auto_calibrate_and_generate_profile`; `generate_calibration_manifest` **no** declara, porque anota un perfil ya guardado y partiría el episodio en dos. Un guardado que lanza error no declara resultado (queda como operación fallida). |
| **A3** objetivo declarado | **Hecho**: toda operación lleva `csk_m7.goal_id = camera_calibration.create_profile` salvo que el agente aporte el suyo; la sesión de Record Trace declara `objective`, `session_type: calibration` y el mismo `goal_id` cuando el operador deja el diálogo en blanco. El id es local a la aplicación: Metron lo asocia a su `GOL-…`, sin identificadores del conocimiento en el código de la aplicación. |
| **B2** detectar ≠ confirmar | **Hecho**: la sesión recuerda cuántas cartas halló el detector (`target_candidate_count`, se borra al cargar otra captura). `target_detected` es verdadero si halló **exactamente una**; `target_geometry_confirmed` solo cuando se fija la geometría. Así `target.detect` cambia un hecho, y confirmar a mano sin detectar no afirma una detección. GUI: se registra dentro de la operación trazada; MCP: en `detect_stage_02_target`. | Decisión del autor: `target_candidate_count` es un detalle interno (la detección encuentra una carta o ninguna) y **no** pasa al vocabulario; basta `target_detected`. Si no se detecta, la aplicación indica al usuario que marque las 4 esquinas manualmente y pulse «Ubicar carta» (y que la detección automática solo sirve para ColorChecker Classic 24); textos y traducciones actualizados.
| **B3** declaraciones del CGATS | **Hecho**: `illuminant_declared`, `observer_declared` y `xyz_scale_declared` son verdaderos si la referencia no los deja en `UNKNOWN`. Una escala XYZ que el cargador **estimó** a partir de la coherencia XYZ/Lab no cuenta como declarada, en coherencia con la regla del proyecto de no inferir estos datos de un CGATS incompleto. |
| **A4** guardado ≠ validado | **Hecho, con decisiones del autor**: `profile_validation_status` (`none`, `structurally_valid`, `structurally_invalid`, `inconclusive`: lo que comprobó el exportador, no la calidad colorimétrica) **entra en el vocabulario de Metron** (`VAR-000060`). Es una primera validación del perfil guardado que ayuda a cerrar el proceso; un perfil guardado que no sea estructuralmente válido es un defecto de la aplicación. Se retiró `profile_audited`: inspeccionar un perfil es independiente de crearlo y no se puede vincular al proceso. No interviene en `goal_outcome` (ya es `failure` si el guardado es inválido). |
| **B5** `operation_ids` en el manifiesto | **Hecho**: cada herramienta del manifiesto declara `operation_ids`: los ids de la GUI (`TOOL_GUI_OPERATION_IDS`, 12 herramientas, cada id en una sola) y el de su llamada MCP (`camera_calibration.mcp.<tool>`, para las que no son de solo lectura). Fuera del digest: el `capability_digest` es idéntico antes y después (comprobado). Con el manifiesto nuevo, las 10 operaciones de la sesión real se resuelven por el manifiesto, 0 por la tabla heredada. |
| B4 | No hace falta: el adaptador de Metron ya reconstruye el estado de sesión. |

**Pendiente para consumirlo en Metron:** `staging/manifests/camera_calibration.manifest.json` es una exportación anterior (sin `operation_ids` y con otro digest porque la aplicación ha cambiado). El manifiesto que exporta ahora la aplicación **ya valida e ingiere en Metron** (se añadieron las dos traducciones al español que faltaban, `profiles.huesat_required` y `profiles.log_dual_nonlinear`, en `resources/i18n/camera_calibration_es.ts`, y se recompiló el `.qm`; `python -m camera_calibration.i18n.build --check` da OK). Falta reexportarlo a `staging/` y actualizar el test de Metron que fija «el manifiesto aún no declara operation_ids».

Comprobación con una sesión generada por el código nuevo (`studio trace-report`): un episodio, resultado `success`, 18 hechos alineados por nombre (antes 9) y **ninguna variable de los métodos curados sin observar** (antes 9). Cada operación cambia el hecho que le corresponde (`target.detect` → `target_detected`, `cgats.load` → las tres declaraciones, la exportación → `profile_exported`). Esa sesión es sintética (operaciones simuladas con el puente real), no una grabación de la GUI: falta grabar una de verdad.

Defecto encontrado y corregido durante la prueba: el `goal_outcome` también aparecía en `operation.started` porque el diccionario anidado se compartía entre eventos, y Metron cerraba el episodio antes de contar el paso que guarda. Se corrigió en la aplicación (el resultado va solo en el evento de finalización) y Metron ya no cierra episodios por un resultado en un evento de inicio (test de regresión).

Verificación: 6 tests nuevos pasan; la suite de `camera-calibrations` da los mismos 13 fallos antes y después del cambio (ya existían). Los tests nuevos no se versionan porque `tests/` está en el `.gitignore` de ese repositorio. Una limitación de B1: `target_detected` y `target_geometry_confirmed` siguen valiendo lo mismo hasta hacer B2. Nota técnica: los paquetes `workflow` y `mcp` se importan entre sí y solo cargan si `mcp` entra primero; por eso el módulo vive fuera de `workflow`.

## 1. Qué hace hoy el código (hechos comprobados)

| Hecho | Dónde |
|---|---|
| Cada operación lleva `state_before_ref` / `state_after_ref`, pero el `outcome` científico es siempre `not_evaluated`. | `metron_trace/recorder.py:374-415` |
| La sesión no registra objetivo: `objective: null`, `session_type: unspecified`. | `session.json`; `recorder.start_session` |
| El estado de la traza lo calcula `CalibrationStateProvider` con nombres propios (`reference_available`, `patch_measurements_available`, `uniformity_evaluated`, `exported_profile_count`…). | `trace_adapter/state_provider.py` |
| El overview del MCP calcula **otros** hechos con los nombres de Metron (`target_detected`, `reference_loaded`, `measurements_sampled`, `tone_curve_preset`, `exported_profiles`). | `mcp/controller.py:441-466` |
| El manifiesto MCP declara qué variable escribe cada herramienta (`profile_exported`, `uniformity_checked`, …). | `mcp/manifest_exporter.py` |
| Las operaciones de la GUI usan ids tipo `camera_calibration.raw.load`; las del agente MCP, `camera_calibration.mcp.<tool>` con `extensions.csk_m7` (`goal_id`, `plan_id`, `tool_name`). | `mcp/server.py:238-251` |
| Exportar con `CAL` registra la operación `cal_manifest.export` y el artefacto `cal_manifest`, **pero no añade nada a `exported_artifacts`**. | `stage09_profiles.py:600-607`, `session.py:587-601` y `683-690` |

## 2. Punto 2 — el objetivo alcanzado no consta en ninguna parte

**Evidencia en la sesión real.** La última operación (`cal_manifest.export`, completada, con artefacto `cal_manifest` generado) deja `exported_profile_count: 0` antes y después. El perfil se guardó y el estado dice que no hay ninguno. Metron lo ve como episodio de resultado `unknown`.

**Causa.** El estado cuenta solo `session.exported_artifacts`; la ruta CAL llama a `register_cal_manifest`, que no lo toca. Además nada declara el objetivo ni cierra el episodio.

**Ajustes necesarios**

| # | Ajuste | Dónde | Resultado para Metron |
|---|---|---|---|
| A1 | Al completar una operación de guardado (`profile.export`, `cal_manifest.export`, y `mcp.export_stage_09_profile`, `mcp.generate_calibration_manifest`, `mcp.auto_calibrate_and_generate_profile`) emitir `extensions.csk_m7.goal_outcome = "success"` **solo si el fichero se escribió** (y, para CAL, `cal_res.is_valid`). Si falla: `"failure"`. | `stage09_profiles.py` (operación GUI) y `mcp/server.py` (hook de herramienta) | Episodio cerrado con resultado real |
| A2 | Contar el manifiesto CAL como perfil guardado: fact `profile_exported` verdadero tras `register_cal_manifest`, y que `exported_profile_count` o un nuevo `saved_profile_count` lo incluya. | `state_provider.py` (`profiles`) y `session.register_cal_manifest` | Estado coherente con la realidad |
| A3 | Declarar el objetivo al abrir la sesión: `session_type` y `objective` (p. ej. `GOL-000001`, «perfil DCP desde RAW») y propagarlo como `goal_id` en `csk_m7` también en la GUI, no solo en MCP. | `recorder.start_session`, `trace_adapter` | Episodios por objetivo, no por sesión |
| A4 | Distinguir **guardado** de **validado**: añadir `profile_validation_status` (`not_evaluated` hasta que otra herramienta lo diga). No usarlo para `goal_outcome`. | `ProfileArtifact.validation_status` ya existe | Metron no confunde «guardado» con «bueno» |

Regla de Metron al leerlo: `goal_outcome = success` significa «perfil guardado»; la evidencia de calidad llega aparte (K5/`acceptance_result`). Una sesión sin A1 sigue siendo `unknown`: no se infiere éxito de la última operación.

## 3. Punto 5 — los hechos de la traza no son los hechos de Metron

**Evidencia.** Solo el 21 % de los hechos de la traza tiene variable en Metron; 9 variables que usan los métodos curados no aparecen nunca. El agente MCP **sí** conoce esos nombres (los emite `get_session_overview` y los declara el manifiesto), pero la traza usa otro cálculo.

| Variable de Metron | Estado en la traza | Causa | Ajuste |
|---|---|---|---|
| `reference_loaded` | existe `reference_available` | mismo dato (`reference_dataset is not None`), otro nombre | B1: emitir con el nombre de Metron |
| `measurements_sampled` | existe `patch_measurements_available` | ídem (`measurement_dataset`) | B1 |
| `uniformity_checked` | existe `uniformity_evaluated` | ídem (`uniformity_result`) | B1 |
| `profile_exported` | no existe; solo `exported_profile_count` | además ignora CAL (A2) | B1 + A2 |
| `tone_curve_preset` | existe `tone_curve.preset`, anidado | nombre distinto; el overview sí lo emite | B1 |
| `target_detected` | **no existe** | la GUI solo guarda `target_detection` al **confirmar**; tras `target.detect` no cambia ningún hecho. En el controlador MCP la misma variable alimenta `target_detected` y `target_geometry_confirmed`, así que no se distinguen | B2: hecho propio «hay candidatos detectados» |
| `illuminant_declared`, `observer_declared`, `xyz_scale_declared` | no existen | los valores van como parámetros de `cgats.load` (`AUTO` por defecto) | B3: hecho derivado de que el CGATS los declare (no `AUTO`) |

**Ajustes**

| # | Ajuste | Detalle |
|---|---|---|
| B1 | **Una sola función de hechos.** `CalibrationStateProvider.get_scientific_state` y `get_session_overview` deben compartir el mismo cálculo y los nombres de Metron (`knowledge/vocabularies/camera_calibration.state_vars.yaml`). Es mejor que mantener alias: elimina la divergencia en origen. | Un módulo `session_facts(session)` usado por ambos |
| B2 | Distinguir `target_detected` (candidatos propuestos) de `target_geometry_confirmed` (ROI confirmada). | Requiere guardar el resultado de `target.detect` en la sesión |
| B3 | Emitir `illuminant_declared`, `observer_declared`, `xyz_scale_declared` como booleanos tras `cgats.load`. | Coherente con la regla del proyecto de no inferir iluminante/observador de un CGATS incompleto |
| B4 | Estado **plano**: aplanar `modules.<módulo>.<hecho>` o dejar que el consumidor lo haga explícito en el contrato. Hoy los snapshots por módulo solo cubren su módulo. | Metron ya reconstruye el estado de sesión (`gui_trace.py`); ahorra trabajo a ambos lados |
| B5 | Declarar `operation_ids` por herramienta en el manifiesto (ADR 0015) en lugar de la tabla heredada de Metron. | `manifest_exporter.py`; 10 operaciones de la sesión real hoy solo se resuelven por la tabla |

Con B1, los tres alias propuestos en `knowledge/vocabularies/camera_calibration.trace_aliases.yaml` dejan de hacer falta.

## 4. Otros huecos que afectan al minado (menores)

- **Actor.** En la sesión real el 87 % de eventos tiene `actor_type: human` y no hay agente; las trazas del agente MCP sí marcan `ai_agent`. Metron necesita las dos para comparar «lo que hace el humano» con «lo que hace el agente», pero conviene no mezclarlas en un mismo corpus de aprendizaje sin separar por origen.
- **Decisiones.** La aplicación ya registra `decision.recorded` con alternativas como ids de artefacto. Falta un campo legible por tipo (nombre del modelo, no solo `ART-…`) para que Metron pueda contrastar la regla aprendida con los DIA. Las ramas de decisión de Metron (umbrales de uniformidad, tipo de modelo) hoy solo se verían como «elegido uno entre N artefactos».
- **Reintentos.** Si un guardado falla y se repite, deben ser dos operaciones con `failed` y `completed`, no una sola; Metron ya las separa.

## 5. Orden de trabajo propuesto

1. **B1 + A2** (una función de hechos con nombres de Metron; el CAL cuenta como guardado). Es el cambio con más efecto y el más barato.
2. **A1 + A3** (resultado del objetivo y objetivo declarado).
3. **B2 + B3** (hechos que hoy no existen).
4. **B5** (`operation_ids`).
5. Recoger **decenas de sesiones** y repetir `studio trace-report`. Con una sola sesión no hay nada que minar: ni preconditions con soporte, ni ramas de decisión.

## 6. Cómo comprobar que quedó bien (lado Metron)

`studio trace-report <sesión>` debe pasar de

- resultado `unknown` → `success` en las sesiones que guardan perfil;
- cobertura de hechos 21 % → ≥ 90 %, sin variables «nunca observadas» entre las que usan los métodos curados;
- operaciones «solo por tabla heredada» → «declaradas por el manifiesto».

Estos criterios se pueden fijar en un test sobre una sesión grabada nueva sin cambiar el código de Metron.

## Primera traza real con los cambios (sesión `…e4c0ac`)

- 128 eventos, 23 operaciones completadas, 1 episodio, `goal_outcome = success` solo en el evento de guardado; 19 hechos alineados; 4 decisiones registradas; ninguna operación fallida.
- Con el manifiesto actual, 12 operaciones se resuelven por `operation_ids`; queda sin declarar `camera_calibration.advisor.plan`.
- Minado: candidato de 10 pasos, sin guardas ni efectos (hacen falta al menos 3 sesiones para inferir contratos y 5 éxitos para promover).
- Corregido en Metron: `mine-corpus` leía el `events.jsonl` sin estado, y el objetivo de la aplicación no se correspondía con `GOL-000001` (tabla `goals` en `trace_aliases.yaml`, condicionada al modo de trabajo; `mining/goals.py`).
- **Decidido por el autor:** guardar un `.cal` basta para alcanzar el objetivo, aunque `GOL-000001` se llame «Generate single-capture RAW-to-DCP profile». En MCP, `generate_calibration_manifest` declara ahora el resultado si la sesión no había guardado ya un perfil.

## Cuatro sesiones con éxito (2026-12-18)

- Las formas alternativas de alcanzar el objetivo (exportar el perfil o generar el `.cal`) se minan como un único paso final `reach_goal` con `capability_any_of`; antes eran dos pasos opcionales y el método podía terminar sin guardar nada.
- La tabla heredada no reconocía `generate_calibration_manifest` llamado por un agente; corregido.
- El minero solo aprende la estructura de las sesiones no reservadas para validación: con las cuatro actuales son dos, ambas con `.cal`, así que el candidato todavía exige solo el `.cal`.

