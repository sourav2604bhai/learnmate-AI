import re
import sqlite3
from typing import Any

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "for", "from",
    "how", "i", "in", "is", "it", "me", "of", "on", "or", "please", "tell",
    "that", "the", "this", "to", "what", "when", "where", "which", "who", "why", "with",
}


def _tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z0-9\u0900-\u097F]{2,}", text.lower())
    return [w for w in words if w not in _STOP_WORDS]


def retrieve_relevant_chunks(
    conn: sqlite3.Connection,
    student_id: int,
    query: str,
    *,
    material_id: int | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    sql = """
        SELECT
            dc.id,
            dc.material_id,
            dc.chunk_index,
            dc.page_number,
            dc.section_title,
            dc.content,
            sm.title AS material_title,
            sm.subject,
            sm.topic
        FROM document_chunks dc
        JOIN study_materials sm ON sm.id = dc.material_id
        WHERE dc.student_id = ? AND sm.processing_status = 'ready'
    """
    params: list[Any] = [student_id]
    if material_id is not None:
        sql += " AND dc.material_id = ?"
        params.append(material_id)
    sql += " ORDER BY dc.material_id DESC, dc.chunk_index ASC"

    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    if not rows:
        return []

    tokens = _tokenize(query)
    query_lower = query.strip().lower()
    if not tokens:
        return rows[:limit]

    scored: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        content_lower = row["content"].lower()
        title_lower = f"{row['material_title']} {row['section_title']} {row['topic']}".lower()
        score = 0.0
        for tok in tokens:
            tf = content_lower.count(tok)
            if tf > 0:
                score += 1.0 + min(tf, 5) * 0.35
            if tok in title_lower:
                score += 0.8
        if len(query_lower) >= 6 and query_lower in content_lower:
            score += 3.0
        scored.append((score, row))

    scored.sort(key=lambda item: (-item[0], item[1]["chunk_index"]))
    top = [row for score, row in scored if score > 0][:limit]
    if not top and material_id is not None:
        # Fallback to first chunks of the explicitly selected document so general overview queries still see context
        return rows[: min(3, limit)]
    return top
