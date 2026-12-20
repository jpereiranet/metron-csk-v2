# ADR 0020 — El conocimiento escrito a mano vive en `knowledge/catalog`

- **Estado:** aceptado (2026-12-20)
- **Fecha:** 2026-12-20

## Contexto

Las afirmaciones, normas, reglas, diagnósticos, objetivos y métodos de las publicaciones base estaban escritos
como código Python (`knowledge_m5.py`, `knowledge_m9.py`).

## Decisión

La fuente son ficheros YAML en git, en `knowledge/catalog/<app_id>/`. PostgreSQL guarda la copia publicada y la
aplicación solo declara su manifiesto. `catalog_knowledge.py` genera `knowledge/releases/*.json`; una prueba
exige que coincidan.

La migración no cambia contenido: las dos publicaciones generadas son idénticas byte a byte a las anteriores.

## Consecuencias y límites

- Las publicaciones base se siguen generando con los manifiestos de `staging/manifests`, más antiguos que el de
  `knowledge/contracts`. La publicación sustituye las capacidades por las actuales. Unificarlos cambia las
  publicaciones base y queda pendiente.
- `GOL-000001` se solapa con G0 y alguna afirmación marcada como verificada cita un criterio propio. Se revisan
  aparte.
