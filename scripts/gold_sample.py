"""Draw the auditor gold set and render a blind review page.

Writes ``benchmarks/gold_set/auditor_items/sample.json`` (versioned: ids, strata, population sizes) and
``data/gold_review/review.html`` (git-ignored: it links to local PDFs). The page hides the auditor
verdict; labels are exported from the page as JSON and scored with ``scripts/gold_score.py``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from metron_csk.distill.gates import _iter_evidence_items
from metron_csk.distill.goldset import DEFAULT_QUOTAS, draw_sample

REPO_ROOT = Path(__file__).resolve().parents[1]

_PAGE = """<!doctype html>
<html lang="es"><meta charset="utf-8"><title>Conjunto dorado del auditor</title>
<style>
body{font:15px/1.5 system-ui;max-width:920px;margin:24px auto;padding:0 16px;color:#1d1d1f}
pre{background:#f4f4f5;padding:12px;border-radius:8px;white-space:pre-wrap;overflow-wrap:anywhere}
button,a.pdf{font:inherit;padding:7px 14px;border-radius:8px;border:1px solid #bbb;background:#fff;
cursor:pointer;margin:4px 4px 4px 0;text-decoration:none;color:inherit;display:inline-block}
button.on{background:#1d1d1f;color:#fff} textarea{width:100%;box-sizing:border-box;font:inherit}
.muted{color:#666} progress{width:100%}
</style>
<h1>Conjunto dorado del auditor</h1>
<p>Un ítem es <b>correcto</b> si su enunciado, números, unidades, condiciones, origen y localizador
coinciden con el PDF. Si algo de eso falla, es <b>incorrecto</b>. Usa <b>dudoso</b> si no puedes decidir.
<span class="muted">Teclas: 1 correcto, 2 incorrecto, 3 dudoso, flechas para moverte.
El progreso se guarda en este navegador.</span></p>
<p id="warn" style="color:#b00"></p><progress id="bar"></progress><p id="pos" class="muted"></p>
<h3 id="title"></h3><div id="links"></div><pre id="item"></pre>
<div id="btns"></div>
<p><textarea id="note" rows="2" placeholder="Nota (opcional): qué está mal"></textarea></p>
<p><button id="prev">Anterior</button><button id="next">Siguiente</button>
<button id="todo">Primero sin etiquetar</button><button id="save">Exportar etiquetas</button></p>
<script>
const D = __DATA__, KEY = 'csk-gold-' + D.id;
const NAMES = {correct:'1 Correcto', incorrect:'2 Incorrecto', unsure:'3 Dudoso'};
let S = {labels:{}, notes:{}}, i = 0;
try { S = JSON.parse(localStorage.getItem(KEY)) || S; } catch (e) {}
const $ = id => document.getElementById(id);
const store = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); }
  catch (e) { $('warn').textContent = 'Este navegador no guarda el progreso: exporta antes de cerrar.'; } };
function show(){
  const r = D.items[i], done = Object.keys(S.labels).length;
  $('bar').max = D.items.length; $('bar').value = done;
  $('pos').textContent = `${i+1} / ${D.items.length} · etiquetados ${done}`;
  $('title').textContent = `${r.gold_id} · ${r.source_id} · ${r.item_key}`;
  $('item').textContent = JSON.stringify(r.content, null, 2);
  $('links').replaceChildren(...r.links.map(l => {
    const a = document.createElement('a'); a.className = 'pdf'; a.target = '_blank';
    a.href = l.href; a.textContent = l.text; return a; }));
  $('btns').replaceChildren(...Object.entries(NAMES).map(([k, t]) => {
    const b = document.createElement('button'); b.textContent = t;
    if (S.labels[r.gold_id] === k) b.className = 'on';
    b.onclick = () => mark(k); return b; }));
  $('note').value = S.notes[r.gold_id] || '';
}
function go(d){ i = Math.min(D.items.length-1, Math.max(0, i+d)); show(); }
function mark(k){ S.labels[D.items[i].gold_id] = k; store(); go(1); }
$('note').oninput = e => { S.notes[D.items[i].gold_id] = e.target.value; store(); };
$('prev').onclick = () => go(-1); $('next').onclick = () => go(1);
$('todo').onclick = () => { const j = D.items.findIndex(r => !S.labels[r.gold_id]);
  if (j >= 0) { i = j; show(); } };
$('save').onclick = () => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify({sample_id:D.id, ...S}, null, 1)],
                                        {type:'application/json'}));
  a.download = 'labels.json'; a.click(); };
document.onkeydown = e => {
  if (e.target.tagName === 'TEXTAREA') return;
  const k = {'1':'correct','2':'incorrect','3':'unsure'}[e.key];
  if (k) mark(k); else if (e.key === 'ArrowLeft') go(-1); else if (e.key === 'ArrowRight') go(1); };
show();
</script></html>
"""


def _pages(node: Any) -> set[int]:
    out: set[int] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "page_pdf" and isinstance(v, int):
                out.add(v)
            else:
                out |= _pages(v)
    elif isinstance(node, list):
        for v in node:
            out |= _pages(v)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--staging", type=Path, default=REPO_ROOT / "staging/distill_v2")
    ap.add_argument("--corpus", type=Path, default=REPO_ROOT / "staging/distill_corpus.yaml")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "benchmarks/gold_set/auditor_items/sample.json")
    ap.add_argument("--html", type=Path, default=REPO_ROOT / "data/gold_review/review.html")
    ap.add_argument("--seed", type=int, default=20261216)
    args = ap.parse_args(argv)

    corpus = yaml.safe_load(args.corpus.read_text(encoding="utf-8"))
    pdfs = {s["src_id"]: Path(s["pdf"]) for s in corpus["sources"] if s.get("pdf")}

    population: list[dict[str, Any]] = []
    for items_path in sorted(args.staging.glob("SRC-*/items.json")):
        for rec in json.loads(items_path.read_text(encoding="utf-8")):
            population.append({**rec, "source_id": items_path.parent.name})
    sample, sizes = draw_sample(population, DEFAULT_QUOTAS, args.seed)

    rows: list[dict[str, Any]] = []
    view: list[dict[str, Any]] = []
    for n, rec in enumerate(sample, 1):
        sdir = args.staging / rec["source_id"]
        dr_path = sdir / "dr.repaired.json"
        if not dr_path.exists():
            dr_path = sdir / "dr.json"
        dr = json.loads(dr_path.read_text(encoding="utf-8"))
        content = {ref: item for _, ref, item in _iter_evidence_items(dr)}[rec["item_ref"]]
        canon = json.dumps(content, sort_keys=True, ensure_ascii=False)
        gold_id = f"G-{n:03d}"
        rows.append(
            {
                "gold_id": gold_id,
                "source_id": rec["source_id"],
                "item_key": rec["item_key"],
                "stratum": rec["stratum"],
                "content_sha256": hashlib.sha256(canon.encode()).hexdigest(),
            }
        )
        pdf = pdfs[rec["source_id"]]
        pages = sorted(_pages(content)) or [1]
        view.append(
            {
                "gold_id": gold_id,
                "source_id": rec["source_id"],
                "item_key": rec["item_key"],
                "content": content,
                "links": [
                    {"text": f"Abrir PDF p. {p}", "href": f"{pdf.resolve().as_uri()}#page={p}"} for p in pages
                ],
            }
        )

    body = {"seed": args.seed, "population": sizes, "items": rows}
    sample_id = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"sample_id": sample_id, **body}, indent=1) + "\n", encoding="utf-8")
    data = json.dumps({"id": sample_id, "items": view}, ensure_ascii=False).replace("</", "<\\/")
    args.html.parent.mkdir(parents=True, exist_ok=True)
    args.html.write_text(_PAGE.replace("__DATA__", data), encoding="utf-8")
    print(f"sample {sample_id}: {len(rows)} items, population {sizes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
