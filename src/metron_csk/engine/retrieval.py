"""Hybrid retrieval (FTS + trigrams + graph expansion with RRF fusion) for Metron CSK v2."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def normalize_text(text: str) -> str:
    """Fold accents and lowercase text deterministically (mirrors PostgreSQL unaccent + lower)."""
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_folded = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return ascii_folded.lower().strip()


def tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(normalize_text(text))


# Words that carry the form of a question and not its subject (English and Spanish, accents folded).
_STOPWORDS = frozenset(
    """
    a about an and are as at be been before but by can could do does did for from had has have how i if
    in instead into is it its me my not of on or should so than that the their then there these this
    those to was we were what when where which who why will with would you your
    al antes como con cual cuando de del donde el ella en es esta este esto hay la las le lo los mas
    me mi o para pero por porque que se ser si sin son su un una uno y ya
    """.split()  # noqa: SIM905
)


def terms(text: str) -> set[str]:
    """Search terms of ``text``: without filler words, cut to a crude common stem."""
    tokens = tokenize(text)
    kept = [t for t in tokens if t not in _STOPWORDS] or tokens
    return {(t[:-1] if len(t) > 3 and t.endswith("s") else t)[:6] for t in kept}


def trigrams(text: str) -> set[str]:
    norm = f"  {normalize_text(text)} "
    if len(norm) < 3:
        return {norm}
    return {norm[i : i + 3] for i in range(len(norm) - 2)}


def trigram_similarity(a: str, b: str) -> float:
    ta = trigrams(a)
    tb = trigrams(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[str]],
    *,
    k: int = 60,
    weights: Sequence[float] | None = None,
) -> list[tuple[str, float]]:
    """Deterministic Reciprocal Rank Fusion (RRF) across multiple ranked entity ID lists."""
    scores: dict[str, float] = defaultdict(float)
    w_list = list(weights) if weights is not None else [1.0] * len(ranked_lists)
    for weight, rlist in zip(w_list, ranked_lists, strict=True):
        for rank, item_id in enumerate(rlist, start=1):
            scores[item_id] += weight / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


@dataclass(frozen=True, slots=True)
class RetrievalHit:
    entity_id: str
    score: float
    channels: tuple[str, ...]


def _entity_searchable_text(
    entity: Mapping[str, Any],
    translations_by_entity: Mapping[str, Mapping[str, str]] | None = None,
) -> str:
    parts = [
        str(entity.get("entity_id", "")),
        str(entity.get("slug", "")),
        str(entity.get("label", "")),
        str(entity.get("summary", "")),
        " ".join(str(d) for d in entity.get("domains", [])),
    ]
    body = entity.get("body", {})
    if isinstance(body, Mapping):
        for key in ("intent_keywords", "example_requests", "symptoms", "causes"):
            vals = body.get(key)
            if isinstance(vals, Sequence) and not isinstance(vals, str):
                parts.extend(str(v) for v in vals)
        for key in ("tool_name", "var_name"):
            if key in body:
                parts.append(str(body[key]))
        decision = body.get("deliberation")
        if isinstance(decision, Mapping):
            parts.extend(str(decision.get(key) or "") for key in ("question", "rationale"))
            parts.extend(
                str(o.get("label") or "") for o in decision.get("options") or [] if isinstance(o, Mapping)
            )
    if translations_by_entity:
        tr_fields = translations_by_entity.get(str(entity.get("entity_id", "")), {})
        parts.extend(tr_fields.values())
    return " ".join(parts)


def hybrid_search_entities(
    query: str,
    entities: Iterable[Mapping[str, Any]],
    relations: Sequence[Mapping[str, Any]] = (),
    *,
    translations_by_entity: Mapping[str, Mapping[str, str]] | None = None,
    kind: str | None = None,
    limit: int = 10,
) -> list[RetrievalHit]:
    """Run FTS + trigram + 1-hop relation graph hybrid search with RRF fusion."""
    q_norm = normalize_text(query)
    q_terms = terms(query)
    candidates = [
        ent for ent in entities if kind is None or str(ent.get("kind")) == kind
    ]
    if not candidates:
        return []

    if not q_norm:
        ordered = sorted(candidates, key=lambda e: str(e["entity_id"]))[:limit]
        return [
            RetrievalHit(entity_id=str(e["entity_id"]), score=1.0, channels=("catalog",))
            for e in ordered
        ]

    fts_scored: list[tuple[str, float]] = []
    trgm_scored: list[tuple[str, float]] = []
    text_by_id: dict[str, str] = {}

    terms_by_id: dict[str, set[str]] = {}
    for ent in candidates:
        eid = str(ent["entity_id"])
        text_by_id[eid] = _entity_searchable_text(ent, translations_by_entity)
        terms_by_id[eid] = terms(text_by_id[eid])

    # A term found in few entities says more about which one is meant.
    weight = {
        t: math.log(1.0 + len(candidates) / (1 + sum(t in found for found in terms_by_id.values())))
        for t in q_terms
    }
    total_weight = sum(weight[t] for t in sorted(q_terms))

    for ent in candidates:
        eid = str(ent["entity_id"])
        searchable = text_by_id[eid]
        matched = sum(weight[t] for t in sorted(q_terms & terms_by_id[eid]))
        overlap = matched / total_weight if total_weight else 0.0
        if q_norm in normalize_text(str(ent.get("label", ""))):
            overlap += 0.5
        if q_norm in normalize_text(str(ent.get("slug", ""))):
            overlap += 0.5
        if overlap > 0.0:
            fts_scored.append((eid, overlap))

        sim = trigram_similarity(q_norm, searchable[:300])
        if sim > 0.02:
            trgm_scored.append((eid, sim))

    fts_ranked = [eid for eid, _ in sorted(fts_scored, key=lambda p: (-p[1], p[0]))]
    trgm_ranked = [eid for eid, _ in sorted(trgm_scored, key=lambda p: (-p[1], p[0]))]

    # 1-hop graph expansion from top FTS seeds
    seed_ids = set(fts_ranked[:3] or trgm_ranked[:3])
    candidate_ids = {str(e["entity_id"]) for e in candidates}
    graph_ranked: list[str] = []
    seen_graph: set[str] = set()
    for rel in relations:
        src = str(rel["src_id"])
        dst = str(rel["dst_id"])
        if src in seed_ids and dst in candidate_ids and dst not in seen_graph:
            graph_ranked.append(dst)
            seen_graph.add(dst)
        elif dst in seed_ids and src in candidate_ids and src not in seen_graph:
            graph_ranked.append(src)
            seen_graph.add(src)

    fused = reciprocal_rank_fusion([fts_ranked, trgm_ranked, graph_ranked], weights=[1.2, 0.8, 0.6])
    fts_set = set(fts_ranked)
    trgm_set = set(trgm_ranked)
    graph_set = set(graph_ranked)

    hits: list[RetrievalHit] = []
    for eid, score in fused[:limit]:
        channels: list[str] = []
        if eid in fts_set:
            channels.append("fts")
        if eid in trgm_set:
            channels.append("trigram")
        if eid in graph_set:
            channels.append("graph")
        hits.append(RetrievalHit(entity_id=eid, score=round(score, 6), channels=tuple(channels)))
    return hits
