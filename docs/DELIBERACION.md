# Deliberación: cómo Metron ayuda a un agente a tomar decisiones

Documento de referencia del mecanismo de **puntos de decisión**. Explica qué problema resuelve, cómo funciona, cómo se añade conocimiento nuevo y cómo se opera.

- Decisiones de arquitectura: [ADR 0008](adr/0008-decision-points-and-deliberation.md), [ADR 0009](adr/0009-alerts-as-facts-and-contains-operator.md) y [ADR 0010](adr/0010-decision-context-request-facts-and-explanations.md)
- Vista desde la aplicación: `camera-calibrations/docs/Playbooks/11_deliberacion.md`
- Última revisión: 2026-12-16

Índice:

1. [El problema](#1-el-problema)
2. [La idea en un minuto](#2-la-idea-en-un-minuto)
3. [Conceptos](#3-conceptos)
4. [Arquitectura](#4-arquitectura)
5. [Un caso real, de principio a fin](#5-un-caso-real-de-principio-a-fin)
6. [El protocolo `csk_deliberate`](#6-el-protocolo-csk_deliberate)
7. [El lado de la aplicación](#7-el-lado-de-la-aplicación)
8. [Quién decide: usuario, agente y autonomía](#8-quién-decide-usuario-agente-y-autonomía)
9. [Guía: añadir un punto de decisión nuevo](#9-guía-añadir-un-punto-de-decisión-nuevo)
10. [Guía: publicar, verificar y volver atrás](#10-guía-publicar-verificar-y-volver-atrás)
11. [Guía: conectar otra aplicación](#11-guía-conectar-otra-aplicación)
12. [Diagnóstico de problemas](#12-diagnóstico-de-problemas)
13. [Invariantes: lo que no debe romperse](#13-invariantes-lo-que-no-debe-romperse)
14. [Límites conocidos y siguientes pasos](#14-límites-conocidos-y-siguientes-pasos)
15. [Mapa de archivos](#15-mapa-de-archivos)

---

## 1. El problema

Un agente con acceso por MCP a una aplicación de laboratorio puede ejecutarla entera. Lo que no sabe es **cuándo debería pararse a pensar**.

El caso que originó este trabajo: el agente generó un perfil de color y, al terminar, comentó de pasada que *"se detectó una posible falta de uniformidad"*. La aplicación había medido una caída de luz del 21 % sobre la carta, sabía corregirla, y corregirla bajaba el error de ΔE00 3,57 a 1,47. Toda la información existía. Nadie la convirtió en una decisión.

Había dos formas de arreglarlo:

- **Programar el caso** en la aplicación (`if uniformidad: preguntar`). Se probó y se descartó: cada fenómeno nuevo exigiría otro `if`. No escala.
- **Hacer que la decisión sea conocimiento.** La aplicación mide, Metron sabe qué significa lo medido, el agente conversa. Es lo que se describe aquí.

## 2. La idea en un minuto

Antes de ejecutar un paso que modifica algo, la aplicación le hace a Metron una pregunta:

> Voy a ejecutar **esta acción**. Esto es **lo que he medido** hasta ahora. ¿Puedo?

Metron mira qué **puntos de decisión** publicados se activan con esos hechos y contesta una de estas cosas: *sigue*, *mide antes esto otro*, *hay que decidir esto, con estas opciones*, o *para*.

Ni la aplicación ni el motor de Metron saben qué es la uniformidad. Lo sabe un archivo YAML.

## 3. Conceptos

| Concepto | Qué es | Ejemplo |
|---|---|---|
| **Hecho** (*finding*) | Un valor escalar o una lista de mensajes que la aplicación ha obtenido al ejecutar una herramienta. Se llama `finding.<herramienta>.<ruta>`. Los avisos y los estados de etapa de la sesión se llaman `finding.session.*`, y lo que la aplicación dice de la llamada que está a punto de hacer, `finding.request.<herramienta>.<ruta>` | `finding.run_stage_05_uniformity.uniformity.virtual_flatfield.diagnosis.status = "LIKELY_NONUNIFORMITY"` |
| **Vocabulario de hallazgos** | La lista cerrada de nombres de hecho que Metron acepta. Se **genera** a partir de resultados reales, no se escribe a mano | `knowledge/vocabularies/camera_calibration.findings.yaml` |
| **Acción** | El nombre de la herramienta que la aplicación está a punto de ejecutar | `prepare_stage_05_06_dataset` |
| **Punto de decisión** | Conocimiento: *antes de tal acción, si se cumple tal condición, existen tales opciones*. Es un bloque `deliberation` dentro de una entidad `diagnostic` | `DIA-000003` |
| **Opción** | Una salida posible. Si la ejecuta el agente, puede llevar **argumentos** que se inyectan en la acción. Si solo puede hacerla el usuario, detiene la ejecución | `compensate` → `{virtual_flatfield_action: compensate_patch_samples}` |
| **Resolución** | La opción elegida para un punto de decisión, durante la captura en curso | `{"DIA-000003": "compensate"}` |
| **Delegable** | Si el punto puede resolverse con su opción recomendada cuando el usuario ha pedido autonomía | `delegable: true` |

## 4. Arquitectura

```mermaid
flowchart LR
    U([Usuario]) <-->|conversación| A[Agente<br/>Codex, Claude...]

    subgraph APP["camera-calibrations"]
        direction TB
        T[Herramientas MCP<br/>de etapa]
        G[Punto de control<br/>mcp/deliberation.py]
        C[Calibración<br/>mide y ejecuta]
        T --> G --> C
        C -.->|resultados → hechos| G
    end

    subgraph M["Metron CSK"]
        direction TB
        H[POST /v1/tools/csk_deliberate]
        E[Motor puro<br/>logic/deliberation.py]
        DB[(PostgreSQL<br/>release publicada:<br/>puntos de decisión<br/>+ vocabulario)]
        H --> E
        DB --> E
    end

    A <-->|MCP| T
    G <-->|acción + hechos + resoluciones| H
```

Reparto de responsabilidades:

| | Hace | No hace |
|---|---|---|
| **Aplicación** | Mide, publica hechos, pregunta antes de actuar, aplica los argumentos de la opción elegida | No sabe qué es un problema |
| **Metron** | Decide qué se activa, qué opciones hay y quién debe decidir | No calcula color, no habla con el usuario |
| **Agente** | Explica, conversa, transmite la respuesta, informa de lo decidido | No inventa umbrales ni opciones |
| **Autor del conocimiento** | Escribe los puntos de decisión | No toca código |

## 5. Un caso real, de principio a fin

Petición: *"Créame un perfil .cal de `_DSC4090.NEF` con el CGATS por defecto"*. ColorChecker de 24 parches.

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario
    participant A as Agente
    participant P as App (punto de control)
    participant C as App (calibración)
    participant M as Metron

    U->>A: créame el .cal
    A->>P: auto_calibrate_and_generate_profile
    Note over P: la macro llama por dentro a preparar,<br/>ajustar, validar y exportar.<br/>Cada paso pasa por el punto de control.

    P->>M: deliberate(prepare_stage_05_06_dataset, hechos)
    M-->>P: observe: run_stage_05_uniformity
    Note over M: DIA-000003 depende de un hecho<br/>que todavía no existe

    P->>C: run_stage_05_uniformity
    C-->>P: status = LIKELY_NONUNIFORMITY (caída 21 %)
    P->>M: deliberate(prepare..., + hechos nuevos)
    M-->>P: ask: DIA-000003 [compensate*, keep, retake]
    P-->>A: DECISION_REQUIRED (no se ha ejecutado nada)

    A->>U: hay un gradiente de luz. ¿Corrijo?
    U->>A: sí
    A->>P: csk_resolve_decision(DIA-000003, compensate)
    A->>P: auto_calibrate_and_generate_profile

    P->>M: deliberate(prepare..., resoluciones)
    M-->>P: proceed + {virtual_flatfield_action: compensate_patch_samples}
    P->>C: prepare_stage_05_06_dataset(... con compensación)
    C-->>P: compatibility_status = READY_APPROXIMATE

    P->>M: deliberate(fit_and_compare_stage_07_models, hechos)
    M-->>P: ask: DIA-900001 [accept*, new_reference]
    P-->>A: DECISION_REQUIRED
    A->>U: la referencia requiere adaptación aproximada. ¿Sigo?
    U->>A: sí
    A->>P: csk_resolve_decision(DIA-900001, accept)
    A->>P: auto_calibrate_and_generate_profile
    P->>C: preparar, ajustar, validar, exportar
    C-->>A: .cal generado, ΔE00 medio 1,43
    A->>U: aquí tienes el perfil
```

Cosas que merece la pena observar:

- **Nadie le dijo a la app que mirase la uniformidad.** Metron necesitaba ese hecho para evaluar una condición y contestó `observe`. La app ejecutó la herramienta porque la tiene declarada como observación.
- **La pausa ocurre antes de modificar nada.** En el paso 7 no hay datos preparados, ni modelos, ni archivo.
- **La respuesta se convierte en un argumento.** "Sí" acaba siendo `virtual_flatfield_action=compensate_patch_samples`, y la asociación está en el YAML.
- **Las decisiones se encadenan.** El segundo punto depende de un hecho que solo existe después de resolver el primero.

## 6. El protocolo `csk_deliberate`

`POST /v1/tools/csk_deliberate`, con el mismo token Bearer que el resto de la API. Lo llama la **aplicación**; no se ofrece como herramienta MCP de Metron. Requiere una sesión abierta con `csk_open_session`.

Petición:

```json
{
  "session_id": "…",
  "action": "prepare_stage_05_06_dataset",
  "observations": {
    "finding.run_stage_05_uniformity.uniformity.virtual_flatfield.diagnosis.status": "LIKELY_NONUNIFORMITY"
  },
  "resolutions": {},
  "autonomous": false
}
```

- `observations`: solo hace falta enviar lo nuevo; los hechos se acumulan en la sesión. Los nombres que no están en el vocabulario, o con un tipo que no corresponde, se descartan sin error.
- `resolutions`: todas las respuestas dadas hasta ahora en la captura en curso.
- `autonomous`: el usuario ha pedido que no se le interrumpa.

Respuesta (campos relevantes):

```json
{
  "verdict": "ask",
  "decisions": [{
    "decision_id": "DIA-000003",
    "label": "Spatial irradiance gradient coupling",
    "decider": "user",
    "delegable": true,
    "question": "The capture shows a spatial illumination gradient…",
    "rationale": "A flat-field correction before fitting removes…",
    "recommended": "compensate",
    "evidence": {"finding.…diagnosis.status": "LIKELY_NONUNIFORMITY"},
    "context": [
      {"var": "finding.…metrics.spatial_falloff_pct", "label": "Brightness falloff across the chart (%)", "value": 21.2},
      {"var": "finding.…diagnosis.severity", "label": "Severity", "value": "SEVERE"}
    ],
    "options": [
      {"id": "compensate", "label": "Apply the flat-field correction…", "actor": "agent"},
      {"id": "keep", "label": "Continue without correcting", "actor": "agent"},
      {"id": "retake", "label": "Stop and photograph the chart again…", "actor": "user"}
    ]
  }],
  "applied": [],
  "arguments": {},
  "observe": [],
  "errors": [],
  "recorded": 1
}
```

Veredictos. Si concurren varios, gana el que aparece más arriba:

| `verdict` | Significado | Qué hace la aplicación |
|---|---|---|
| `error` | Una condición no se pudo evaluar, o dos opciones elegidas piden valores distintos para el mismo argumento | No ejecuta. Devuelve `DELIBERATION_ERROR` |
| `stop` | Se eligió una opción que solo puede llevar a cabo el usuario | No ejecuta. Devuelve `DECISION_STOP` |
| `observe` | Falta un hecho para evaluar algún punto; `observe` lista las herramientas que lo producen | Ejecuta las que tenga declaradas como observación y vuelve a preguntar. Si no puede: plantea las `decisions` que vengan en la misma respuesta y, si no hay ninguna, continúa avisando de lo que no se ha podido comprobar |
| `ask` | Hay al menos un punto sin resolver con `decider: user` | No ejecuta. Devuelve `DECISION_REQUIRED` |
| `choose` | Hay puntos sin resolver, todos con `decider: agent` | No ejecuta. Devuelve `DECISION_REQUIRED` indicando que elija el agente e informe |
| `proceed` | Nada se opone | Ejecuta, con `arguments` añadidos a la llamada |

`applied` lista lo resuelto en esta evaluación, con `decided_by` igual a `answer` (hubo una resolución) o `delegation` (se aplicó la recomendada por autonomía).

`evidence` son los hechos de la condición. `context` son los hechos que el autor pidió enseñar junto a la pregunta (`show`), los que se hayan observado. Si el punto de decisión tiene exposición `eval_only`, ambos van vacíos.

## 7. El lado de la aplicación

Todo está en `camera-calibrations/src/camera_calibration/mcp/deliberation.py`.

1. **Envuelve** cada método del controlador que corresponde a una herramienta MCP de escritura. Como la calibración automática llama internamente a esos mismos métodos, queda cubierta sin tratarla aparte.
2. **Aplana** el `data` de cada resultado en hechos: `{"a": {"b": 3}}` devuelto por la herramienta `t` se convierte en `finding.t.a.b = 3`. Escalares y listas de cadenas; las demás listas se ignoran.
3. **Pregunta** a Metron antes de ejecutar, enviando los hechos pendientes y, leídos en ese momento, los avisos de la sesión (`finding.session.warnings`) y el estado de cada etapa (`finding.session.statuses.<etapa>`).
4. **Ejecuta, pausa o para** según el veredicto. Si el agente pide expresamente un valor distinto del que fija una decisión ya tomada, no lo sustituye: devuelve `DECISION_CONFLICT` para que se confirme si el usuario ha cambiado de opinión. Repetir tal cual la llamada que quedó en pausa no es un conflicto.
5. **Olvida** hechos, resoluciones y delegación cuando cambia la captura, la cargue el agente o el usuario desde la interfaz. La identifica por `CalibrationSession.case_id`.
6. **Descarta lo que deja de ser cierto** dentro de la misma captura. Si se recoloca la carta, se cambia la referencia o se remuestrea, desde el agente o desde la interfaz, los hechos derivados de eso se olvidan junto con las respuestas que se apoyaban en ellos, y Metron vuelve a pedir la medición. De qué depende el resultado de cada herramienta lo declara la sesión de la app (`CalibrationSession.inputs_token`).

7. **Describe la llamada** que está a punto de hacer, si el controlador implementa `describe_request(acción, argumentos)`. Lo que devuelve son hechos `finding.request.<herramienta>.*`. Sirve para decidir sobre cosas que no ha medido nadie todavía, como *"este modelo no cabe en este formato de exportación"*.

Añade tres herramientas MCP:

- `csk_resolve_decision(decision_id, option_id)`: registra la respuesta a una decisión pendiente.
- `csk_delegate_decisions()`: activa la autonomía para la captura en curso.
- `csk_continue_without_decisions()`: permite seguir sin Metron cuando se ha perdido. Solo por petición expresa del usuario.

La aplicación declara dos cosas propias: la etiqueta `observation` en el registro de una herramienta (*es seguro ejecutarla sin preguntar a nadie para obtener un dato que falta*) y, opcionalmente, `describe_request`.

### Cuando Metron no está

| Situación | Qué hace la aplicación |
|---|---|
| Nunca ha contestado (sin login, o caído desde el principio) | Funciona igual que sin este mecanismo y lo avisa en `guardrail_notes` |
| Estaba en uso y deja de contestar | No ejecuta. Devuelve `DELIBERATION_UNAVAILABLE` hasta que vuelva |
| El token ha caducado | No ejecuta. Devuelve `DELIBERATION_UNAVAILABLE`, pidiendo volver a iniciar sesión |
| El usuario dice que se siga sin Metron | `csk_continue_without_decisions`: se ejecuta, con aviso. Termina al cargar otra captura o cuando Metron vuelve |

Las respuestas ya dadas se conservan durante el corte. Si el servidor no responde se reintenta pasados 15 segundos, y si ha perdido la sesión (por ejemplo, al reiniciarse) se abre otra y se le reenvía todo lo medido.

### Explicar en vez de decidir

Cuando el usuario pregunta *¿por qué?*, el agente usa `csk_lookup` (en inglés, que es el idioma del conocimiento). Un resultado que es un punto de decisión trae `decision`: la pregunta, el `rationale`, la opción recomendada y las opciones. Nunca trae la condición ni los argumentos.

## 8. Quién decide: usuario, agente y autonomía

| Situación | Resultado esperado |
|---|---|
| Punto con `decider: user`, petición normal | El agente explica y pregunta en el chat |
| Punto con `decider: agent` | El agente elige e informa |
| `delegable: true` y el usuario pidió autonomía | Metron aplica la opción `recommended`; el agente informa al final |
| `delegable: false` y el usuario pidió autonomía | Se pregunta igualmente |
| La opción elegida tiene `actor: user` (repetir la foto) | La ejecución se detiene, haya autonomía o no |

### La confirmación es conversacional, y eso es una decisión tomada

La pregunta llega al usuario **a través del agente, en el chat**. No hay ventanas de confirmación en la aplicación. Esto tiene una consecuencia que conviene conocer:

> Con `decider: user`, que el agente espere la respuesta es una **instrucción**, no un bloqueo técnico. Un agente puede llamar a `csk_resolve_decision` sin consultar.

No es hipotético. En las pruebas del 2026-12-16 con Codex, ante la misma petición y el mismo código, el agente preguntó en una conversación y en otra resolvió él las dos decisiones con la opción recomendada, informando al final.

Se valoró mover la confirmación a la interfaz de la aplicación y **se descartó por ahora**, por dos motivos: obligaría a modificar cada aplicación que se conecte a Metron, y que el agente resuelva por sí mismo lo que ve claro es en buena parte deseable, porque el usuario quiere problemas resueltos y no un interrogatorio.

Por tanto:

- Los puntos de decisión son hoy un mecanismo de **asistencia a la decisión**: garantizan que el problema se detecta, que se para a considerarlo y que se consideran las opciones correctas.
- **No son un mecanismo de autorización.** No deben usarse como única barrera ante acciones irreversibles, de seguridad o de conformidad con una norma. Para eso están las reglas *fail-closed* (ADR 0003) y los hechos atestiguados (ADR 0007).
- Si en el futuro hace falta una garantía dura para un tipo de decisión, el sitio para añadirla es una confirmación fuera del alcance del agente.

## 9. Guía: añadir un punto de decisión nuevo

No requiere programar. Los pasos, con el ejemplo real de la adaptación cromática (`DIA-900001`), que se añadió así.
Desde el 2026-12-18 `DIA-900001` ya no detiene al agente: se quitó su bloque `deliberation` y queda solo como
diagnóstico; el perfil se informa como aproximado (`READY_APPROXIMATE`).

### Paso 1. Formular el problema en una frase

> Antes de **ajustar modelos**, si **la preparación dice que la referencia solo es compatible de forma aproximada**, hay que decidir **si se continúa o se consiguen otras referencias**.

Si la frase no sale con esa forma (acción, condición, opciones), probablemente no es un punto de decisión.

### Paso 2. Encontrar el hecho

Buscar en `knowledge/vocabularies/camera_calibration.findings.yaml` la variable que expresa la condición. Aquí:

```
finding.prepare_stage_05_06_dataset.compatibility_status
```

El nombre ya dice qué herramienta lo produce. Comprobar que esa herramienta se ejecuta **antes** de la acción que se quiere condicionar.

### Paso 3. Encontrar la acción y los argumentos

La acción es el nombre de la herramienta MCP (`fit_and_compare_stage_07_models`). Si una opción debe cambiar cómo se ejecuta, mirar qué parámetros acepta esa herramienta: esos son los `arguments` posibles.

### Paso 4. Escribir el YAML

Un archivo nuevo en `knowledge/deliberation/`:

```yaml
id: DIA-900001
version: "1.0.0"
label: Approximate chromatic adaptation of the reference values
entity:                       # solo si el diagnóstico es nuevo
  slug: approximate_chromatic_adaptation_of_reference
  summary: >-
    The colorimetric reference is defined for an illuminant other than the capture illuminant.
  visibility: licensed
  exposure: decision_only
  app_ids: [camera_calibration]
  product_modules: [pro_calibration]
  domains: [color_calibration]
  symptoms: [Dataset preparation reports compatibility status READY_APPROXIMATE]
  causes: [reference_illuminant_differs_from_capture_illuminant]
  discriminating_checks: [Compare the CGATS illuminant with the capture illuminant]
  remedies: [Provide reference values for the capture illuminant]
deliberation:
  before: [fit_and_compare_stage_07_models]
  when:
    op: eq
    var: finding.prepare_stage_05_06_dataset.compatibility_status
    value: READY_APPROXIMATE
  decider: user
  question: >-
    The reference values do not match the capture illuminant and would be converted with an
    approximate chromatic adaptation. How should the calibration continue?
  rationale: >-
    A chromatic adaptation transform predicts corresponding colours; it does not measure them.
  recommended: accept
  delegable: true
  options:
    - id: accept
      label: Continue and report the profile as approximate
      actor: agent
    - id: new_reference
      label: Stop and provide reference values for the capture illuminant
      actor: user
```

Si el diagnóstico **ya existe** en la base de conocimiento (como `DIA-000003`), se omite `entity` y se pone en `version` un número mayor que el publicado: las versiones son inmutables.

### Referencia de campos

| Campo | Obligatorio | Descripción |
|---|---|---|
| `id` | sí | `DIA-` y seis dígitos |
| `version` | sí | Versión de la entidad. Subirla en **cualquier** cambio posterior a haberla publicado |
| `label` | sí | Nombre corto del fenómeno, en inglés |
| `entity` | solo si es nuevo | Metadatos y cuerpo descriptivo del diagnóstico |
| `deliberation.before` | sí | Lista de herramientas ante las que se evalúa |
| `deliberation.when` | sí | Condición. AST de predicados de `schemas/predicate.schema.json` |
| `deliberation.decider` | sí | `user` o `agent` |
| `deliberation.question` | sí | Qué hay que decidir y por qué importa |
| `deliberation.rationale` | no | Fundamento, para que el agente pueda explicarlo. Se indexa y se devuelve en `csk_lookup` |
| `deliberation.show` | no | Lista de `{var, label}`: hechos que acompañan a la pregunta en `context`. Poner lo que una persona miraría para decidir |
| `deliberation.recommended` | no* | `id` de la opción recomendada. *Obligatorio si `delegable: true` |
| `deliberation.delegable` | no | Por defecto `false`. Si es `true`, la recomendada debe tener `actor: agent` |
| `deliberation.options[].id` | sí | Identificador único dentro del punto |
| `deliberation.options[].label` | sí | Texto de la opción |
| `deliberation.options[].actor` | sí | `agent`: se puede ejecutar. `user`: detiene la ejecución |
| `deliberation.options[].arguments` | no | Argumentos que se inyectan en la acción de `before`. Un valor puede ser `{fact: <variable>}`: se toma del hecho en el momento de aplicar la opción |

Operadores habituales en `when`:

```yaml
{op: eq, var: x, value: HIGH}
{op: gt, var: x, value: 5.0}            # también ge, lt, le
{op: in, var: x, values: [A, B]}
{op: between, var: x, min: 1, max: 3}
{op: and, args: [ {...}, {...} ]}       # también or
{op: not, arg: {...}}
{op: contains, var: finding.session.warnings, value: "clipped"}   # algún aviso contiene el texto
```

Para reaccionar a un **aviso** de la aplicación se usa `contains` sobre una variable de tipo lista. No distingue mayúsculas y basta con un fragmento del mensaje. Si el aviso tiene un código estable, condicionar sobre el código: la redacción puede cambiar.

Para decidir sobre **la llamada en sí** se condiciona sobre `finding.request.<herramienta>.*`. Ejemplo completo en `knowledge/deliberation/DIA-900002.yaml`: antes de exportar, si el modelo pedido solo cabe aproximado y hay otro que cabe exacto, la opción recomendada fija `model_name: {fact: finding.request.export_stage_09_profile.exact_model}`. Si la aplicación no describe esa llamada, el punto no se activa.

### Los puntos de `camera_calibration`

| Id | Antes de | Se activa cuando | Recomienda | Puede decidirlo el agente solo |
|---|---|---|---|---|
| `DIA-000003` | preparar datos | gradiente probable y la aplicación recomienda corregirlo | compensar (también: pesos, no corregir, repetir) | sí |
| `DIA-900001` | ajustar modelos | referencia adaptada cromáticamente | ver YAML | ver YAML |
| `DIA-900002` | exportar | el modelo no cabe exacto y es claramente mejor que uno que sí | ver YAML | ver YAML |
| `DIA-900003` | preparar datos | los parches encajan en otro orden de lectura | corregir el orden | sí |
| `DIA-900004` | preparar datos | la referencia no encaja en ningún orden | cargar otra referencia | no |
| `DIA-900005` | preparar datos | G1 y G2 difieren más de un 2 % | parar y revisar | no |
| `DIA-900006` | preparar datos | algún parche con menos de 64 píxeles | ampliar el muestreo y volver a medir | sí |
| `DIA-900007` | ajustar modelos | número de condición > 10⁴ | incluir un modelo regularizado | sí |
| `DIA-900008` | muestrear | ISO > 400 | repetir a ISO base | no |
| `DIA-900009` | preparar datos | parche blanco saturado | repetir con menos exposición | no |
| `DIA-900010` | exportar | validación cruzada > 1,5 × entrenamiento, y > 0,25 dE00 por encima | exportar el mejor modelo que no sobreajusta | sí |
| `DIA-900011` | exportar | no sobreajusta, pero no se distingue de la matriz (p > 0,05) | exportar la matriz | sí |
| `DIA-900012` | exportar | DCP con el nombre de cámara construido desde el EXIF | confirmar el nombre | no |
| `DIA-900013` | preparar datos | la llamada no dice con qué iluminante se hizo la foto | preguntarlo | no |
| `DIA-900014` | exportar | ya existe un archivo con ese nombre | guardar con otro nombre | sí |
| `DIA-900015` | exportar | el mejor modelo tiene un dE00 medio > 3 en validación cruzada | parar y revisar la toma | no |
| `DIA-900016` | preparar datos | un parche de color está saturado y el blanco no | repetir con menos exposición | no |
| `DIA-900017` | preparar datos | el parche más claro no llega al 40 % del rango | repetir con más exposición | no |
| `DIA-900018` | preparar datos | un parche no muy oscuro varía más de un 8 % por dentro | limpiar y repetir | no |
| `DIA-900019` | exportar | un parche supera 6 dE00 y el triple de la mediana | revisar ese parche | no |
| `DIA-900020` | exportar | DCP con una curva tonal configurada | exportar en lineal | sí |
| `DIA-900021` | preparar datos | gradiente probable, pero la aplicación no recomienda corregirlo | pesos (también: no corregir, repetir, forzar) | no |
| `DIA-900022` | preparar datos | gradiente no concluyente, con datos lineales | repetir la foto (también: no corregir, forzar) | no |
| `DIA-900048` | preparar datos | gradiente posible, con datos lineales | no corregir: criterio del laboratorio, declarado el 2026-12-30 (también: repetir, forzar) | sí |
| `DIA-900023` | preparar datos | TIFF sin codificación declarada, con perfil Adobe RGB | declarar gamma 563/256 (también: sRGB, lineal, parar) | no |
| `DIA-900024` | preparar datos | TIFF sin codificación declarada, con perfil sRGB | declarar sRGB (también: lineal, parar) | no |
| `DIA-900025` | preparar datos | TIFF sin codificación declarada, con perfil ProPhoto RGB | declarar gamma 1,8 (también: sRGB, lineal, parar) | no |
| `DIA-900026` | preparar datos | TIFF sin codificación declarada y sin perfil | parar para que el usuario la indique (también: sRGB, gamma 2,2, lineal) | no |
| `DIA-900027` | preparar datos | iluminante declarado a más de 80 mired de la luz que midió la cámara | parar para confirmarlo (también: mantenerlo) | no |
| `DIA-900028` | exportar | modelo cuyo color cambia más de 1,0 ΔE00 por una parada de exposición, habiendo uno proporcional | exportar el mejor modelo proporcional (también: exportar el elegido) | no |
| `DIA-900029` | exportar | modelo no proporcional a la exposición y ningún sustituto ajustado | parar para ajustar un modelo proporcional (también: exportar el elegido) | no |
| `DIA-900032` | exportar | modelo no lineal que solo cabe aproximado, sin modelo matricial exacto, y el perfil se aleja del modelo más de 0,5 ΔE00 | escribir el perfil aproximado y dejar la diferencia en el `.cal` (también: parar para ajustar un modelo matricial) | no |
| `DIA-900031` | curva tonal | estimar el EV o ajustar la curva desde los neutros, si el error de color global sube más de 1,0 ΔE00 | dejar fuera la corrección (también: aplicarla) | no |
| `DIA-900038` | exportar en `DUAL` | las dos tomas no concuerdan con sus iluminantes, o una ajusta con ΔE00 medio > 3 | parar y revisar el par (también: exportar) | no |
| `DIA-900039` | exportar con `.cal` | la lente elegida es de otra cámara, otro tamaño de imagen u otra focal (más de un 2 %) | parar para cambiarla o quitarla (también: exportar) | no |
| `DIA-900040` | exportar con `.cal` | la lente se ajustó con JPEG o TIFF y no se puede aplicar a un RAW | parar para calibrar desde RAW (también: exportar) | no |
| `DIA-900041` | exportar con `.cal` | la lente se ajustó con menos de diez fotografías | parar para hacer más (también: exportar) | no |
| `DIA-900042` | exportar solo DCP | hay una lente válida elegida y el DCP no puede llevarla | escribir también el `.cal` (también: solo DCP) | sí |

`DIA-900032` usa un hecho nuevo que la aplicación mide antes de exportar: la diferencia entre el DCP con tabla HueSatMap y el modelo (`profile_approximation_error_delta_e00`). Con la foto de prueba, `rpcc2` quedaba a 0,91 ΔE00 de media (1,77 en el peor parche) y `lut_2d` a 0,35; el error contra la carta de `rpcc2` subía de 1,08 a 1,38. El `.cal` registra esa diferencia (`profile.representation`), el error del perfil (`color_characterization.profile_metrics`) y los parámetros exactos del modelo (`color_characterization.model_parameters`). `DIA-900002` pasa a 1.3.0 y muestra la misma medida.

`DIA-900031` se pregunta antes de configurar la curva tonal con una corrección ajustada a los neutros: la aplicación calcula el error antes y después, separando neutros y cromáticos. Con la foto de prueba, un EV de +0,20 bajó los neutros de 2,61 a 0,78 ΔE00 y subió los cromáticos de 2,94 a 5,46 (media de 2,85 a 4,29); la curva empírica dio 4,16.

`DIA-900030` (blanco exacto antes de refinar) se retiró el 2026-12-20: la aplicación ya libera el blanco por sí sola cuando mantenerlo exacto no cumple el presupuesto, y `refine_calibration_model` no tiene argumentos sobre el blanco ni sobre el presupuesto. El identificador no se reutiliza.

`DIA-900028` entra en la red de exclusión de las preguntas sobre qué modelo exportar: cede ante el sobreajuste (`DIA-900010`) y sustituye a `DIA-900002` y `DIA-900011` cuando el modelo no es proporcional a la exposición y hay uno que sí lo es. Un polinomio de grado 2 movió el color 2,73 ΔE00 por una parada y 7,24 por dos, frente a un error de validación de 2,96; los modelos proporcionales, 0,00. `DIA-900029` cubre el caso de un modelo no proporcional sin ningún sustituto ajustado, y cede ante las otras cuatro preguntas sobre el modelo; un test recorre todas las combinaciones de hechos y comprueba que nunca hay dos preguntas a la vez.

`DIA-900027` compara el iluminante declarado con la temperatura de color que la cámara estimó a partir de su balance de blancos y la matriz de color del RAW. Se mide en mired, no en kelvin; D50 y D65 están a 46 mired, así que 80 solo salta ante discrepancias gruesas (tungsteno declarado para luz diurna: 172 mired). El error de validación no cambia con el iluminante declarado; lo que cambia es la etiqueta y la matriz del perfil exportado. Si el balance de blancos se fijó a mano, la discrepancia es un aviso y no una prueba.

Los cuatro `DIA-90002[3-6]` se excluyen entre sí según el perfil que traiga el TIFF. Una codificación sin declarar se lee como lineal: en un TIFF de 8 bits con perfil Adobe RGB, el error medio fue de 9,06 ΔE00 sin declararla y de 2,15 declarándola.

`DIA-000003`, `DIA-900021`, `DIA-900022` y `DIA-900048` se excluyen entre sí. Los pesos espaciales solo los lee `weighted_ccm`, y la aplicación lo añade al ajuste cuando se han aplicado.

`DIA-900010`, `DIA-900011` y `DIA-900002` hablan de qué modelo exportar y sus condiciones se excluyen entre sí: sale como mucho una de las tres. `DIA-900002` 1.1.0 depende de hechos que publica la versión de la aplicación que incluye `mcp/request_facts.py`, así que la aplicación se actualiza antes de publicar la release.

Cubiertos por `tests/test_camera_calibration_decision_points.py`. No se ha añadido tarea en `benchmarks/`: esos tests evalúan cada punto en sus umbrales contra el motor real.

#### Lente (pestaña `10`)

`DIA-900039` a `DIA-900042` actúan antes de `export_stage_09_profile` sobre los hechos `finding.request.export_stage_09_profile.lens_*` (`lens_export_facts` en `mcp/request_facts.py`). Describen la lente elegida en la sesión, se haya calibrado por MCP o en la interfaz, y sobreviven a la carga de otra captura. Los resultados de `calibrate_lens` no sirven para esto: se olvidan al cargar la captura. La tolerancia de focal es la de `raw-machine` y el mínimo de diez fotografías es el de la aplicación (`lens/detect.py`); si cambian allí, hay que revisar `DIA-900041` (el 2 % está en la aplicación, no en el punto). Como mucho sale una pregunta de lente: otra configuración, después no aplicable a RAW, después pocas fotografías. No cubren la cobertura del encuadre ni las vistas inclinadas, que el bloque de la lente no guarda.

#### Doble iluminante (pestaña `2`), revisado el 2026-12-22

La fusión multicaptura y la polarización se retiraron de la aplicación, y con ellas `RUL-000008`, `CLM-000008` y `DIA-000007`. Los identificadores no se reutilizan.

El par de doble iluminante se carga y se calcula en la interfaz; no hay herramienta MCP para hacerlo. Como un punto de decisión actúa antes de una llamada a una herramienta, el único sitio posible es `export_stage_09_profile` con `illuminant_mode="DUAL"`.

En esa exportación la aplicación (`dual_export_facts` en `mcp/request_facts.py`) publica en `finding.request.export_stage_09_profile.*` los hechos del par: iluminantes, neutro R/B y ΔE00 medio de cada toma, `dual_neutral_order_doubtful` y `dual_high_fit_error`; además de `output_exists`, `tone_curve_active` y los del nombre interno, con lo que `DIA-900014`, `DIA-900020` y `DIA-900033` también actúan en `DUAL`. Los umbrales de los dos avisos son los de la aplicación (`profiles/dual_illuminant.py`: relación R/B al menos un 5 % mayor en la luz cálida y ΔE00 medio de ajuste no mayor que 3); si cambian allí, no hay que tocar el punto.

`DIA-900038` pregunta antes de exportar cuando alguno de los dos avisos está presente. Recomienda parar y revisar las tomas; la otra opción exporta el par tal como está. No es delegable. No cubre los demás avisos del par (ISO, diafragma, objetivo, compensación de caída, parches saturados, dominio RAW), que solo se ven en la pestaña.

### Paso 5. Criterios para escribirlo bien

- **Condicionar sobre el diagnóstico de la aplicación antes que sobre un número.** `status == LIKELY_NONUNIFORMITY` es mejor que `caída > 7,3`: el umbral ya lo decidió quien implementó el análisis. Si se introduce un umbral, debe poder justificarse con una fuente.
- **Poner la pausa lo antes posible** después de que el hecho exista, para no desperdiciar trabajo.
- **Ofrecer siempre una opción conservadora**, y cuando exista, la de arreglar la causa (`actor: user`).
- **`delegable: true` solo si te parecería bien encontrártelo ya hecho.** Ante la duda, `false`.
- **Escribir en inglés.** Es el idioma canónico; el agente se lo cuenta al usuario en el suyo.
- **Si varios puntos pueden actuar sobre la misma acción**, que no fijen el mismo argumento con valores distintos.

### Paso 6. Probarlo en local, sin tocar la base de datos

```powershell
$env:PYTHONPATH = "src"; conda run --no-capture-output -n metron-csk-v2 python scripts/run_deliberation_prototype.py
```

Levanta un Metron en memoria en `http://127.0.0.1:8899` con la release base más todo lo que haya en `knowledge/deliberation/`. Imprime usuario y contraseña. Si un YAML está mal, lo dice y no arranca. En la aplicación: *Agente IA (MCP) → Autenticación Knowledge DB*, con ese servidor. Después se le pide la tarea al agente.

El ciclo es: editar el YAML, reiniciar este servidor, iniciar sesión otra vez (la contraseña cambia en cada arranque), probar.

### Paso 7. Publicar

Sección siguiente.

### ¿Y si el hecho que necesito no está en el vocabulario?

El vocabulario se generó con los resultados reales de una calibración. Si una herramienta devuelve campos que no aparecieron en esa ejecución, hay que añadirlos: reunir los hechos nuevos en un JSON plano `{"finding.<herramienta>.<ruta>": valor}` (la función `flatten_findings` de la aplicación produce ese formato a partir del `data` de un resultado) y ejecutar

```powershell
$env:PYTHONPATH = "src"; conda run -n metron-csk-v2 python scripts/generate_findings_vocabulary.py hechos.json --app-id camera_calibration --out knowledge/vocabularies/camera_calibration.findings.yaml
```

Los identificadores existentes se conservan; solo se añaden variables.

## 10. Guía: publicar, verificar y volver atrás

Los puntos de decisión y el vocabulario de hallazgos forman parte de la release. `metron-studio publish` los incluye siempre, junto con literatura, playbooks y métodos.

### Publicar

1. Ensayar. No escribe nada, y valida esquemas, predicados y vocabulario:

```powershell
$env:PYTHONPATH = "src"; conda run -n metron-csk-v2 python -m metron_csk.studio publish --release-id 2026.12.16-dev.5 --dry-run
```

2. Comprobar en el resumen la línea `decisions:` con el número de puntos esperado.
3. Publicar: el mismo comando sin `--dry-run`. La publicación es atómica: o entra entera o no entra.
4. **Reiniciar el servidor en Coolify.** El servidor lee el puntero de release y el vocabulario al arrancar; hasta que no se reinicia sigue sirviendo la anterior.

`metron-studio publish` publica en el canal `staging`, que es el que sirve hoy `csk.labs.jpereira.net`. El canal `production` no se modifica. El contenido con `reviewer: auto_dev` es de desarrollo (ADR 0006) y debe revisarse antes de promoverlo.

### Verificar

```powershell
curl.exe https://csk.labs.jpereira.net/health
```

`release_id` debe ser el recién publicado. La prueba funcional es pedirle a un agente una calibración que active algún punto de decisión.

### Volver atrás

Las releases anteriores siguen en la base de datos. Volver a una es mover el puntero del canal y reiniciar el servidor:

```sql
UPDATE csk_core.channel_pointers
SET release_id = '2026.12.16-dev.3', updated_at = now()
WHERE channel = 'staging';
```

`2026.12.16-dev.3` es la última release anterior a la deliberación.

### Cuando cambia la aplicación

Los puntos de decisión dependen de las herramientas de la aplicación. Si se renombra o retira una herramienta, un argumento o un valor aceptado, la publicación lo detecta, pero hay que regenerar antes el contrato:

1. En la aplicación, exportar el manifiesto de capacidades y guardarlo en una ruta temporal (`export_default_capability_manifest()`).
2. En Metron, regenerar el contrato:

```powershell
$env:PYTHONPATH = "src"; conda run -n metron-csk-v2 python scripts/sync_app_contract.py C:\ruta\al\manifest.json
```

3. Ensayar la publicación (`--dry-run`). Si algún punto nombra algo que ya no existe, el ensayo lo lista (`unknown_tool`, `unknown_argument`, `invalid_argument_type`, `invalid_argument_value`) y no se publica. Se corrige el punto y se vuelve a ensayar.
4. Si el cambio **añade** un argumento o un valor que merece una decisión, se escribe el punto nuevo.

Qué no detecta: que un argumento siga llamándose igual pero haga otra cosa, o que un umbral copiado de la aplicación deje de coincidir con el de la aplicación. Esos cambios se revisan a mano.

Mientras no se actualice la aplicación o el punto, la aplicación no se detiene: ignora el argumento que ya no acepta y lo comunica en `guardrail_notes` (ver ADR 0011).

### Desplegar código

Solo hace falta cuando cambia el **código** de Metron, no cuando cambia el conocimiento. Si el conocimiento nuevo usa algo que el código desplegado no conoce (un operador, `{fact: …}`, `finding.request.*`), **primero se despliega y después se publica**. La imagen de Coolify se construye desde `server/`, que contiene una copia del código:

```powershell
conda run -n metron-csk-v2 python scripts/sync_server_context.py
```

Después, commit, push a `main` y *Redeploy* en Coolify.

## 11. Guía: conectar otra aplicación

Lo que necesita una aplicación nueva (ImageQA, por ejemplo):

1. Exponer sus operaciones como herramientas MCP que devuelvan un objeto con `data`.
2. Tener un cliente autenticado contra Metron.
3. Un punto de control equivalente a `mcp/deliberation.py`. El de camera-calibrations no contiene nada específico de calibración salvo el nombre de la herramienta que inicia un caso nuevo (`NEW_CASE_TOOL`).
4. Generar su vocabulario de hallazgos con `generate_findings_vocabulary.py --app-id <app>`.
5. Escribir sus puntos de decisión con `app_ids: [<app>]`.

## 12. Diagnóstico de problemas

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| Ejecuta todo sin parar y el resultado dice *"sin los puntos de decisión de Metron (no hay sesión…)"* | No hay login en la app | Iniciar sesión en Autenticación Knowledge DB |
| `DELIBERATION_UNAVAILABLE`, con *"la sesión de Metron ha caducado"* | Token caducado (dura una hora) | Volver a iniciar sesión y repetir la llamada |
| `DELIBERATION_UNAVAILABLE`, con *"el servidor no ha podido deliberar"* | Servidor caído, o sin desplegar la versión con `csk_deliberate` | Comprobar `/health`. Se reintenta solo en cuanto responde (con una espera de 15 segundos tras un fallo de conexión) |
| Ejecuta sin parar y sin ningún aviso | Ningún punto se activó, **o el agente resolvió la decisión él mismo** | Mirar en el registro del agente si hubo `DECISION_REQUIRED` seguido de `csk_resolve_decision`. Ver sección 8 |
| El agente recibe `DECISION_CONFLICT` | Ha pedido un valor distinto del que se decidió antes para esta captura | Si el usuario ha cambiado de opinión, resolver de nuevo con la otra opción; si no, repetir sin ese argumento |
| Un punto nuevo nunca se activa | El hecho no está en el vocabulario, el valor no coincide, o la acción de `before` no se ejecuta en ese flujo | Comprobar el nombre exacto de la variable y que la release publicada lo incluye |
| Publiqué y no se nota | El servidor no se ha reiniciado | Reiniciar en Coolify y mirar `release_id` en `/health` |
| `ImmutabilityError` al publicar | Se editó un YAML ya publicado sin subir su `version` | Subir `version` |
| `invalid_delegable` al validar | `delegable: true` sin `recommended`, o la recomendada es de `actor: user` | Corregir la recomendada o poner `delegable: false` |

## 13. Invariantes: lo que no debe romperse

1. **Ningún fenómeno en el código.** Ni en `logic/deliberation.py` ni en el punto de control de la app puede aparecer el nombre de un problema, de una variable concreta ni un umbral. Si para resolver un caso nuevo hay que programar, el caso está mal planteado o falta una capacidad genérica. Los tests de ambos módulos usan a propósito un dominio inventado (pan quemado).
2. **El motor es puro y determinista.** Mismos hechos, misma release y mismas resoluciones dan la misma respuesta. No llama a ningún modelo de lenguaje.
3. **Una condición en error nunca autoriza la acción**, tampoco en autonomía.
4. **Lo que se decide por delegación se informa** al usuario.
5. **Sin Metron, la aplicación sigue funcionando; perderlo no pasa inadvertido.** Quien no lo usa no nota nada. Quien lo estaba usando decide si sigue sin él.
7. **Un punto de decisión solo nombra lo que la aplicación ofrece.** La publicación lo comprueba contra el contrato guardado en `knowledge/contracts/`.
6. **Lo que se prueba en local es lo que se publica**: el servidor de pruebas y `metron-studio publish` construyen el conocimiento con la misma función (`add_deliberation_knowledge`).

## 14. Límites conocidos y siguientes pasos

| Límite | Posible siguiente paso |
|---|---|
| Solo se decide sobre situaciones que alguien ha escrito | **Comparación de alternativas**: la app declara qué parámetros tienen alternativas y qué métrica define "mejor"; el agente las prueba y compara. Es la pieza con más valor pendiente |
| Las opciones no muestran su efecto estimado | Ejecutar en seco cada opción y adjuntar la métrica (*"corregir: ΔE00 1,47; no corregir: 3,57"*) |
| Las decisiones tomadas no alimentan el conocimiento | Minar de las trazas la terna situación–decisión–resultado y proponer puntos de decisión para revisión humana |
| Los puntos publicados no están ligados a claims de la literatura | Añadir `grounds` con referencias `CLM`, como en las reglas, antes de promover a `production` |
| `question` y `label` solo existen en inglés | Incorporarlos al sistema de traducciones |
| Una condición `unknown` que no se puede observar no bloquea (se avisa en `guardrail_notes`) | Añadir una política `on_unknown` por punto, como en las reglas |
| La confirmación del usuario no está garantizada | Decisión consciente, ver sección 8 |

## 15. Mapa de archivos

**metron-csk-v2**

| Archivo | Contenido |
|---|---|
| `knowledge/deliberation/*.yaml` | Los puntos de decisión. **Aquí se trabaja el día a día** |
| `knowledge/vocabularies/camera_calibration.findings.yaml` | Vocabulario de hallazgos (generado) |
| `src/metron_csk/logic/deliberation.py` | Motor puro: evaluación y validación |
| `src/metron_csk/engine/service.py` → `MetronEngine.deliberate` | Sesión, hechos, carga de puntos publicados |
| `src/metron_csk/engine/store_backend.py` → `_with_release_variables` | Vocabulario a partir de la release |
| `src/metron_csk/api/http_app.py` | Endpoint `csk_deliberate` |
| `src/metron_csk/deliberation_knowledge.py` | Convierte los YAML en entidades de release |
| `scripts/run_deliberation_prototype.py` | Metron local en memoria para probar |
| `scripts/generate_findings_vocabulary.py` | Generador del vocabulario |
| `tests/test_deliberation.py` | Motor y operación |
| `tests/test_lookup_explanations.py` | Búsqueda de explicaciones y qué se puede ver de un punto |
| `tests/test_deliberation_release.py` | Release y servicio sobre PostgreSQL |

**camera-calibrations**

| Archivo | Contenido |
|---|---|
| `src/camera_calibration/mcp/deliberation.py` | Punto de control, `csk_resolve_decision`, `csk_delegate_decisions` |
| `src/camera_calibration/mcp/server.py` | Lo registra al construir el servidor MCP |
| `src/camera_calibration/mcp/tools.py` | Etiqueta `observation` en `run_stage_05_uniformity` |
| `docs/Playbooks/11_deliberacion.md` | Playbook, publicado también en Metron |
