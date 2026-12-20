# ADR 0019 — El actor ejecuta los objetivos y métodos publicados

- **Estado:** aceptado (2026-12-19)
- **Amplía:** ADR 0018 (actor), ADR 0002 (versiones y releases), ADR 0004 (vocabulario y capacidades)
- **Fecha:** 2026-12-19

## Contexto

El actor funciona con un dominio propio (`knowledge/domains/*.yaml`) que no tiene identificadores, versiones,
evidencia ni release. Duplica a `GOL` y `MTH`.

El diseño (§6, `csk_logic`) y `entity.schema.json` ya definen el método como un grafo con guardas: pasos
`capability`, `user_gate`, `decision`, `sub_method` y `checkpoint`, con `default_args`, `arg_bindings`, `guard`,
`acceptance`, `on_fail` y aristas `branch`, `loop` y `fallback`. El contenido publicado solo usa pasos
`capability` y `user_gate` encadenados, y el motor no recorre el resto. **El actor es el intérprete que falta
para ese modelo**, así que no se necesita un tipo de entidad nuevo.

## Decisión

El dominio deja de escribirse a mano: se **compila** desde las entidades de la release. La función de decisión
del ADR 0018 no cambia de interfaz.

| Dominio actual | Entidad publicada |
|---|---|
| Tarea | `GOL` |
| `done` de la tarea | `GOL.achieved_when` (campo nuevo, predicado) |
| Método, `when` | `MTH` con `goal_entity`, `applicability` |
| Intentos máximos | `MTH.max_attempts` (campo nuevo; 1 por defecto) |
| Paso `do` | paso `capability` con `capability_any_of` y `default_args` |
| Entradas del caso (rutas) | `arg_bindings` con origen `user`; la aplicación las resuelve y Metron no las ve |
| Paso `task` | paso `sub_method`, que apunta a un `GOL` para que compitan sus métodos |
| Paso `ask` y `show` | paso `user_gate`, con `show` (campo nuevo) |
| `invalidates`, `observers` | Propiedades de `CAP`, declaradas en el manifiesto de la aplicación (K1 generado) |
| Límites 2 y 3 | Reglas `RUL` citadas desde `achieved_when` y desde `default_args` |

Condiciones:

1. **Los efectos declarados no cuentan como hechos.** `effects` sigue sirviendo para simular y validar un
   método; el actor solo cierra una tarea con datos observados.
2. **Fallo al publicar, no al ejecutar.** El compilador rechaza lo que el actor aún no recorre (`branch`,
   `loop`, `fallback`, `decision`, `checkpoint`, `acceptance`, `on_fail`) en un método marcado como ejecutable.
3. **Versiones inmutables.** `MTH-000001` recibe una versión nueva; las publicadas no se tocan. La sesión ya
   fija la release, así que un recorrido no cambia de métodos a mitad.
4. **Los puntos de decisión (`DIA`) siguen en la compuerta de la aplicación**, sin copiarse en los métodos.
5. **Cada recorrido se registra** al terminar como resultado declarado por el agente (ADR 0016): objetivo,
   métodos intentados, final y cifras. Sin rutas ni nombres de fichero.
6. **`csk_find_procedure` pasa a ser la entrada:** devuelve el `GOL` que la aplicación puede pedir a
   `csk_run_goal`.

## Evidencia de un criterio de laboratorio (aceptada el 2026-12-19)

Un umbral puede apoyarse en un **criterio declarado por el laboratorio**, además de en un claim verificado, una
norma o un experimento trazado. Condiciones:

- Consta quién lo declara y cuándo.
- Se presenta siempre como criterio del laboratorio, nunca como norma.
- No sirve para reglas `safety` ni `compliance` ni para un veredicto de conformidad.

Los límites de G0 (ΔE00 medio 2, peor parche 3) se apoyan en este tipo de evidencia.

## Plan y criterio para continuar

| Fase | Trabajo | Se continúa si |
|---|---|---|
| 1 | Campos nuevos en el esquema y compilador release → dominio | El dominio compilado pasa las pruebas actuales de G0 |
| 2 | G0 como `GOL`, `MTH` y `RUL` en la release local; capacidades en el manifiesto | El recorrido por HTTP sobre `_DSC3537.NEF` da el mismo modelo |
| 3 | Registro de recorridos en K5 | Un recorrido aparece en la base y la minería lo lee |
| 4 | Publicar en el servidor real y retirar `csk_plan` y `csk_next_actions` para los objetivos cubiertos | Un agente completa el objetivo contra ese servidor |

El dominio YAML se borra al cumplirse la fase 2.

## Decisiones abiertas

1. **`describe_export` no es una capacidad.** Como K1 se genera del manifiesto, la aplicación tendría que
   exponerlo como herramienta de solo lectura. **Recomendación:** exponerlo.
2. **Los otros métodos publicados** (`MTH-000001` y siguientes) tienen pasos sin efectos ni condición de
   cumplimiento. **Recomendación:** migrar solo los que se usen.

## Estado de las fases

**Fase 1 hecha.** `logic/method_compiler.py` compila la release a un dominio y `entity.schema.json` admite los
campos nuevos, incluida `declared_criterion` en las reglas (prohibida en `safety` y `compliance`). G0 escrito
como entidades (`tests/fixtures/g0_entities.yaml`, sin publicar) pasa las mismas pruebas que el fichero.
Ajustes respecto a la tabla:

- El orden de los métodos de un objetivo lo da `rank`, y a igualdad el identificador.
- Solo son ejecutables los métodos con `executable: true`.
- `invalidates` y `observers` no necesitan campos nuevos: salen de `reads_writes` de la capacidad (`clears`, y
  `writes` en capacidades de solo lectura).

**Fase 2 hecha** (2026-12-19), en el servidor prototipo:

- G0 está en `knowledge/procedures/camera_calibration.g0.yaml`; `knowledge/domains/` se ha borrado.
- `MetronEngine.advance` compila el dominio desde la release de la sesión.
- La aplicación expone `describe_export` (solo lectura) y declara en su manifiesto qué invalida cada paso. El
  manifiesto exportado está en `knowledge/contracts/camera_calibration.manifest.json`.
- Las capacidades conservan su identificador; las que cambian reciben versión nueva.
- El compilador rechaza pasar como argumento el umbral de una regla con exposición protegida.
- Recorrido por HTTP sobre `_DSC3537.NEF`: mismo modelo que antes (matriz que conserva el blanco).

Pendiente para la fase 4: `metron-studio publish` no usa todavía `add_procedure_knowledge`, y sus otros
mandatos numeran las capacidades por orden alfabético, así que añadir una herramienta desplazaría
identificadores. Los contenidos van con aprobación automática de desarrollo (ADR 0006) y sin revisar.

**Fase 3 hecha en parte** (2026-12-19). Al terminar un recorrido, cada método intentado se guarda como una
ejecución en K5: plan, pasos de capacidad y resultado (`completed`, `failed` o `abandoned`), con las cifras que
usan las condiciones de cumplimiento y sin argumentos ni rutas.

- El veredicto de aceptación del último paso es la condición observada del objetivo.
- La hora de cada paso es la de su recepción en Metron, no la de su ejecución; las duraciones no sirven.
- Un recorrido que queda esperando una respuesta y no se retoma no se registra.
- La escritura en PostgreSQL y la lectura por la minería se comprobaron en la fase 4. El servidor prototipo
  guarda en memoria y pierde los registros al reiniciar.

**Fase 4 en curso** (2026-12-19). Preparada en local; nada publicado en el servidor.

- Los identificadores y versiones de las capacidades quedan fijados en `knowledge/contracts/capability_ids.yaml`,
  por aplicación y herramienta. `scripts/sync_app_contract.py` guarda el manifiesto exportado y registra las
  herramientas nuevas; una herramienta nueva ya no desplaza las demás.
- `metron-studio publish` incluye los procedimientos y no publica si el actor no puede recorrer el objetivo.
- El validador admite una regla con criterio declarado sin afirmación verificada (nunca de seguridad ni de
  conformidad) y lee una aplicabilidad vacía como «siempre», igual que el motor.
- La publicación de prueba (`--dry-run`) no señala problemas.
- **Comprobado en la base de pruebas** (`DATABASE_URL_TESTING`): publicación en el canal `staging` y recorrido
  completo de G0 con la aplicación real contra el servidor HTTP. Quedaron 8 ejecuciones, una por método, y la
  consulta de la minería (`fetch_method_runs`) las lee. No se guardaron rutas ni argumentos.
- Las variables de los procedimientos se publican como públicas y sin módulo de producto: de otro modo el
  servidor con base de datos no las incluye en su vocabulario.
- **Pendiente:** publicar en el servidor, el caso en `benchmarks/`, retirar `csk_plan` y `next_actions`, y medir
  la latencia del recorrido con la base remota.

**2026-12-20.** Publicado en el servidor (`2026.12.19-dev.2`, canal `staging`) y recorrido desde un agente, con la
ejecución registrada. La evaluación está en `benchmarks/goal_suite.py`. Sigue pendiente retirar `csk_plan` y
`next_actions` y medir la latencia.

El dominio compilado se guarda en el proceso por publicación, contexto de exposición, aplicación y objetivo. Una
publicación nueva se ve al reiniciar el servidor, como ya ocurría con el vocabulario.

**Retirada (2026-12-20).** `camera-calibrations` deja de ofrecer `csk_plan`, `csk_next_actions`, `csk_validate_plan`,
`csk_check_step` y `csk_report_outcome`: sus perfiles se obtienen por el objetivo, que registra las ejecuciones. El
servidor conserva esas herramientas porque los objetivos de `imageqa_evo` y `scientific_raw` aún no son
ejecutables.

## Consecuencias y límites

- Una sola definición de cada procedimiento, con versión, evidencia y traducción.
- Publicar un cambio exige una release; hoy basta con reiniciar el servidor prototipo.
- Siguen fuera: «comparar y elegir» como construcción general (la elección de modelo está en el adaptador de
  la aplicación, con los límites que le pasa el método), ramas y bucles, y la comprobación independiente.
