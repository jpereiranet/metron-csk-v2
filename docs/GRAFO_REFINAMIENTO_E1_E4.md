# Grafo de decisión del refinamiento (E1 y E4)

**Estado:** borrador (2026-12-21). Decisiones 1 a 7 aceptadas por el responsable el 2026-12-21. No está publicado ni implementado.
Movido a `knowledge/` el 2026-12-21: `knowledge/procedures/camera_calibration.refinement.yaml` y `knowledge/deliberation/DIA-900034` a `DIA-900037`. Los métodos no son ejecutables por el actor todavía.

Parte de [MAPA_OBJETIVOS.md](MAPA_OBJETIVOS.md) (E1: contener errores grandes; E4: refinar para una escena o paleta) y del panel
`8. Refinamiento` tal como queda en `camera-calibrations` el 2026-12-21 (playbooks 07, 07_1 y 07_2). Contrato sincronizado:
`refine_calibration_model` CAP-000025 1.4.0.

## 1. Hallazgo previo: Metron no ve lo que decide el refinamiento

| Hecho | Consecuencia |
|---|---|
| La app no emite hechos de petición (`finding.request.refine_calibration_model.*`) | Un DIA con `before: [refine_calibration_model]` no puede evaluar nada |
| El resultado de la herramienta sí trae `data` (`applicable`, `white_point_released`, `measured_on`, `delta_e00.{mean,p95,max}.{before,after}`, `weighting`, `palette_warnings`) | Tras una **simulación** (`apply=false`) esos campos se convierten en `finding.refine_calibration_model.*` |
| Los hechos de petición de la app no cubren el refinamiento; la cobertura de la paleta solo la calcula el panel (`palette_coverage_on_dataset`) | El agente no sabe si la paleta cambia algo |

Por eso el juicio se coloca **en el grafo, después de simular**, con reglas (`RUL`) sobre los hechos del resultado, y no como DIA previos
a la llamada. Los DIA siguen siendo el mecanismo para avisos independientes del recorrido, y los de este documento (apartado 4) se
formulan igual sobre el resultado de la simulación.

## 2. Grafo

```mermaid
flowchart TD
    G0["G0 · perfil con la menor media"] --> R0
    R0{"R0 · ¿Qué se quiere cuidar?"}
    R0 -->|"un pico, ningún color se dispare"| R1P["prioridad: worst o balanced"]
    R0 -->|"una escena, obra o paleta"| R1W["peso: paleta (.pal)"]
    R0 -->|"parches que fallan al revelar"| R1E["peso: errores de imageQA (.json)"]
    R0 -->|"nada concreto"| X["Conservar G0"]
    R1P --> R2
    R1W --> RC["R1 · Cobertura de la paleta"]
    RC -->|"servida"| R2
    RC -->|"baja o huérfanos"| RQ{"Preguntar"}
    RQ -->|"continuar"| R2
    RQ -->|"ampliar datos"| X
    R1E --> R2
    R2["R2 · Simular (apply=false)"] --> R3
    R3{"R3 · Juicio"}
    R3 -->|"no aplicable"| X
    R3 -->|"media final > tope"| RT{"Preguntar: ¿qué colores se sacrifican?"}
    R3 -->|"mejora y dentro del tope"| R4
    RT -->|"sacrificar"| R4
    RT -->|"conservar"| X
    R4{"R4 · ¿Medido fuera del ajuste?"}
    R4 -->|"test_dataset"| R5
    R4 -->|"fit_dataset"| RV{"Preguntar: aplicar sin validación"}
    RV -->|"sí"| R5
    RV -->|"no"| X
    R5["R5 · Aplicar y presentar"] --> E["Exportar como cualquier modelo"]
```

## 3. Nodos

| Nodo | Herramienta | Qué se observa | Salidas |
|---|---|---|---|
| R0 | ninguna | Qué quiere cuidar el usuario; qué ficheros tiene | Prioridad y ponderación, o conservar G0 |
| R1 | ninguna (cálculo de cobertura que la app no expone) | Cobertura servida, `N_eff`, peso máximo, colores huérfanos | Seguir · preguntar · ampliar datos |
| R2 | `refine_calibration_model` (`apply=false`) | `applicable`, `white_point_released`, `delta_e00` antes y después, `measured_on` | Resultado de simulación |
| R3 | ninguna | Media final frente al tope, máximo, mejora frente al margen | Seguir · preguntar · conservar |
| R4 | ninguna | `measured_on` | Seguir · preguntar · conservar |
| R5 | `refine_calibration_model` (`apply=true`, mismos argumentos) | `registered` | Modelo `refined_*` en sesión |

Reglas de recorrido: las del grafo de G0 (apartado 3 de [GRAFO_OBJETIVO_G0.md](GRAFO_OBJETIVO_G0.md)). Además:

1. **El refinamiento parte siempre de G0.** El perfil de G0 es la referencia con la que se compara; si el refinado no la mejora en el
   criterio pedido, se conserva G0.
2. **Se simula siempre antes de aplicar**, con los mismos argumentos. Nada se aplica sin los números de la simulación.
3. **Peso y prioridad compatibles:** paleta y errores por parche son excluyentes y con `worst` ninguno se admite. El grafo no ofrece
   combinaciones que la app rechaza.
4. **Una simulación con datos de ajuste no es una validación.** Se declara al presentarla.
5. Un dato desconocido (`measured_on`, cobertura) se pide o se declara; nunca cuenta como favorable.

## 4. Conocimiento nuevo propuesto

Publicados en `knowledge/` (ensayo de publicación correcto, 2026-12-21): RUL-900201 y 900202, GOL-900200, MTH-900201 a 900203 y DIA-900034 a 900037.
Los umbrales son criterio declarado del laboratorio, no normas. Los tres métodos (picos, paleta y errores de imageQA) son ejecutables: la app declara al arrancar `refine.weighting` (`none`, `palette` o `errors`) y eso elige el método. Se lanzan con `csk_run_refinement` (camera-calibrations, `mcp/acting.py`); el fichero viaja como entrada de la ejecución y nunca pasa por el servicio.

| Id propuesto | Tipo | Contenido | Estado |
|---|---|---|---|
| RUL-900201 | regla | Media tras refinar ≤ 2, o ≤ 2,5 solo si el máximo previo supera 3 y el refinado lo baja | Publicada en `knowledge/` |
| RUL-900202 | regla | Mejora mínima en el criterio elegido (propuesta: 0,1 ΔE00 en la media o 0,3 en el máximo; coincide con la tolerancia de G0) | Decidido; necesita `gain` en el resultado (apartado 5) |
| GOL-900200 | objetivo | Refinar para un propósito (E1/E4) | Borrador |
| MTH-900201 | método | Contener picos: simular con `worst`, juzgar con las reglas, preguntar si no cumplen, aplicar | Ejecutable (app simulada); `MTH-900202` y `900203` igual, elegidos por `refine.weighting` |
| MTH-900202 | método | Paleta: simular con `palette_path`, juzgar cobertura, aplicar | Borrador |
| MTH-900203 | método | Errores de revelado: simular con `patch_errors_path`, juzgar, aplicar | Borrador |
| DIA-900034 | punto de decisión | Cobertura de la paleta baja o colores huérfanos | Decidido; necesita app (apartado 5) |
| DIA-900035 | punto de decisión | Blanco liberado para que el ajuste sea viable | Posible hoy |
| DIA-900036 | punto de decisión | Resultado medido solo sobre datos de ajuste | Posible hoy |
| DIA-900037 | punto de decisión | Los errores externos no corresponden al perfil base (aviso `EXTERNAL_RENDERER_DIVERGENCE` u orden no verificado) | Posible hoy con `report_hypotheses` |

## 5. Lo que hay que cambiar en `camera-calibrations`

| Cambio | Para qué |
|---|---|
| Devolver en `data` la cobertura: `palette_coverage.{served,n_eff,max_weight,orphans}` | R1 y DIA-900034 |
| Devolver `delta_e00.mean.gain` y `delta_e00.max.gain` (antes menos después; los predicados no restan) | RUL-900202 |
| Devolver `mean_budget` (0,35), `parent_model` y si el padre es lineal | R3 y trazabilidad |
| Exponer en MCP el tope absoluto de media (hoy el presupuesto es relativo, `max_mean_increment`) | R3 (R4.2c del roadmap) |
| Validación cruzada del refinado, o declarar que no existe | R4 |
| Pasar `priority` desde el agente siempre explícito, o cambiar el valor por defecto de `balanced` a `mean` | Coherencia con G0 |
| ~~Generalizar `GoalRunner`~~ Hecho: `csk_run_refinement` con `palette_path` o `patch_errors_path` | Ejecutar el refinamiento desde el agente |
| Retirar del registro de ids de Metron `run_refinement_pareto_sweep` (CAP-000026), que la app ya no exporta | Contrato |

## 6. Decisiones (aceptadas 2026-12-21)

| # | Decisión | Resolución |
|---|---|---|
| 1 | Presupuesto: relativo (0,35 sobre el base, de la app) o absoluto (2,5), o ambos | Ambos: el relativo impide la regresión; el absoluto, el excedido |
| 2 | Qué cuenta como mejora | 0,1 ΔE00 en el criterio pedido (media o máximo), como la tolerancia de G0 |
| 3 | Aplicar sin conjunto independiente | Preguntar, sin bloquear; declarar «cifra de ajuste» |
| 4 | Cobertura mínima de la paleta | Preguntar por debajo del 50 % servido o con huérfanos > 25 % |
| 5 | Colores huérfanos | Informar y sugerir ampliar datos; no editar la paleta |
| 6 | Origen de la paleta | Declararlo siempre si es `APPROXIMATE_COLOR_DISTRIBUTION` |
| 7 | Prioridad por defecto | Explícita en cada llamada |

Las reglas siguen en `staging/` hasta que la app devuelva la cobertura y el tope absoluto (apartado 5): sin ellas, R1 y R3 no pueden evaluarse.

## 7. Prueba con una captura real (2026-12-21)

Captura `_DSC3537.NEF` (Nikon D90, ColorChecker Passport) con la referencia `Passport_M0_flipRC` (CGATS medido sobre la propia carta).
La aplicación real se conectó a un motor de Metron en memoria con la release local: nada se publicó en el servidor.

| Recorrido | Resultado |
|---|---|
| G0 | `linear_ccm`, media 1,30, máximo 2,21; exportado. Se detuvo en DIA-900014 (sobrescritura) y DIA-900033 (nombre del perfil) |
| Picos (`worst`) | Media 1,126 a 1,225 y máximo 2,155 a 1,720. Cumple las reglas por el máximo; al aplicar, DIA-900036 avisó de que se mide sobre los datos de ajuste |
| Paleta de azules (`.pal` de prueba) | Media 1,126 a 1,125 y máximo 2,155 a 2,376. Sin mejora (máximo peor): el objetivo preguntó antes de aplicar |
| Errores de imageQA | Media 1,126 a 1,007 y máximo 2,155 a 1,996. DIA-900035 avisó del blanco liberado; las reglas se cumplen sin preguntar |

Defectos hallados y corregidos:

1. **Identificadores de parche** (`camera-calibrations`, `refinement/adaptive.py`): el fichero de imageQA usa los de la referencia (`A1`..`D6`) y el
   dataset los del muestreo (`001`..`024`); con solape 0 el refinamiento por errores fallaba con «Insufficient reliable overlapping patches (0)».
   Ahora se cruzan por posición cuando no coincide ningún identificador y los recuentos son iguales.
2. **Pregunta duplicada:** el objetivo preguntaba si aplicar una simulación medida sobre los datos de ajuste y DIA-900036 lo volvía a preguntar al aplicar.
   Se retiró `RUL-900203`; esa comprobación la hace solo DIA-900036.

No cubierto: caída de luz y paleta real (la paleta es un `.pal` de prueba con cinco azules); DIA-900034 (cobertura) no llegó a dispararse;
las decisiones se tomaron con la opción del agente, no con una persona; el conjunto independiente no se cargó.
