"""Stage 1 of duplicate detection: cheap similarity search, no LLM.

Bag-of-words cosine so the demo runs with no extra services. To use pgvector, replace
`rank()` with an embedding query (ORDER BY embedding <=> :query LIMIT k); the rest of the
pipeline (stage 2 = detect-overlaps playbook) does not change.
"""
import math
import re
from collections import Counter

_STOP = set("a an and the to of in for if on by is are so be it its that this with as at or from before "
            "we should use our can will".split())


def _vec(text: str) -> Counter:
    return Counter(w for w in re.findall(r"[a-z]+", text.lower()) if w not in _STOP and len(w) > 2)


def _cos(a: Counter, b: Counter) -> float:
    dot = sum(a[k] * b[k] for k in a)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / den if den else 0.0


def idea_text(i: dict) -> str:
    return f"{i.get('title', '')} {i.get('description', '')} {i.get('expected_impact', '')}"


def rank(query_text: str, corpus: list[dict], k: int = 3, exclude_id: str | None = None,
         min_score: float = 0.0) -> list[dict]:
    q = _vec(query_text)
    scored = [(round(_cos(q, _vec(idea_text(i))), 3), i) for i in corpus if i["id"] != exclude_id]
    scored = [s for s in scored if s[0] > min_score]
    scored.sort(key=lambda s: s[0], reverse=True)
    return [{**i, "similarity": s} for s, i in scored[:k]]
