import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from backend import db
from backend.deps import rate_limit_ai, require_current_student
from backend.schemas.models import SummaryGenerateRequest
from backend.services import document_service, gemini_service
from backend.services.gemini_service import AIServiceError

router = APIRouter(prefix="/api/summaries", tags=["summaries"])


def _serialize_summary(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    for col, out_key in [
        ("chapter_summaries_json", "chapter_summaries"),
        ("definitions_json", "definitions"),
        ("key_points_json", "key_points"),
        ("formulas_json", "formulas"),
        ("exam_notes_json", "exam_notes"),
    ]:
        try:
            item[out_key] = json.loads(item.pop(col, "[]") or "[]")
        except json.JSONDecodeError:
            item[out_key] = []
    return item


@router.get("")
def list_summaries(
    material_id: int | None = Query(default=None),
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        sql = """
            SELECT s.*, sm.title AS material_title, sm.subject AS material_subject
            FROM summaries s
            LEFT JOIN study_materials sm ON sm.id = s.material_id
            WHERE s.student_id = ?
        """
        params: list[Any] = [student["id"]]
        if material_id is not None:
            sql += " AND s.material_id = ?"
            params.append(material_id)
        sql += " ORDER BY s.id DESC"
        rows = conn.execute(sql, params).fetchall()
    return {"summaries": [_serialize_summary(dict(r)) for r in rows]}


@router.post("/generate")
async def generate_summary(
    payload: SummaryGenerateRequest,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    with db.get_conn() as conn:
        mat = document_service.get_material_detail(conn, student["id"], payload.material_id)
        if not mat:
            raise HTTPException(status_code=404, detail="Study material not found.")
        if mat["processing_status"] != "ready":
            raise HTTPException(
                status_code=400,
                detail=mat["processing_error"] or "No extractable text available to summarize.",
            )
        chunks = document_service.get_material_chunks(conn, student["id"], payload.material_id)

    try:
        result = await gemini_service.summarize_document_map_reduce(
            title=mat["title"],
            chunks=chunks,
            summary_type=payload.summary_type,
            language=payload.language,
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    s_data = result["summary"]
    with db.get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO summaries (
                student_id, material_id, title, summary_type, language,
                short_summary, detailed_summary, chapter_summaries_json,
                definitions_json, key_points_json, formulas_json, exam_notes_json,
                ai_source, generation_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student["id"],
                payload.material_id,
                s_data.get("title", mat["title"]),
                payload.summary_type,
                payload.language,
                s_data.get("short_summary", ""),
                s_data.get("detailed_summary", ""),
                json.dumps(s_data.get("chapter_summaries", [])),
                json.dumps(s_data.get("definitions", [])),
                json.dumps(s_data.get("key_points", [])),
                json.dumps(s_data.get("formulas", [])),
                json.dumps(s_data.get("exam_notes", [])),
                result["source"],
                result["generation_status"],
            ),
        )
        summary_id = cur.lastrowid
        db.record_learning_activity(
            conn,
            student["id"],
            "summary",
            subject=mat["subject"],
            topic=mat["topic"],
            duration_minutes=2,
        )
        row = conn.execute(
            """
            SELECT s.*, sm.title AS material_title, sm.subject AS material_subject
            FROM summaries s
            LEFT JOIN study_materials sm ON sm.id = s.material_id
            WHERE s.id = ?
            """,
            (summary_id,),
        ).fetchone()
    return {
        "summary": _serialize_summary(dict(row)),
        "ai_source": result["source"],
        "is_ai_generated": result["is_ai_generated"],
    }


@router.get("/{summary_id}")
def get_summary(
    summary_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        row = conn.execute(
            """
            SELECT s.*, sm.title AS material_title, sm.subject AS material_subject
            FROM summaries s
            LEFT JOIN study_materials sm ON sm.id = s.material_id
            WHERE s.id = ? AND s.student_id = ?
            """,
            (summary_id, student["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Summary not found.")
    return {"summary": _serialize_summary(dict(row))}


@router.post("/{summary_id}/regenerate")
async def regenerate_summary(
    summary_id: int,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    with db.get_conn() as conn:
        existing = conn.execute(
            "SELECT * FROM summaries WHERE id = ? AND student_id = ?",
            (summary_id, student["id"]),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Summary not found.")
        if not existing["material_id"]:
            raise HTTPException(status_code=400, detail="Source document no longer exists.")
        mat = document_service.get_material_detail(conn, student["id"], existing["material_id"])
        if not mat or mat["processing_status"] != "ready":
            raise HTTPException(status_code=400, detail="Source document cannot be summarized.")
        chunks = document_service.get_material_chunks(conn, student["id"], existing["material_id"])

    try:
        result = await gemini_service.summarize_document_map_reduce(
            title=mat["title"],
            chunks=chunks,
            summary_type=existing["summary_type"],
            language=existing["language"],
            allow_offline_fallback=False,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    s_data = result["summary"]
    with db.get_conn() as conn:
        conn.execute(
            """
            UPDATE summaries
            SET title = ?, short_summary = ?, detailed_summary = ?,
                chapter_summaries_json = ?, definitions_json = ?,
                key_points_json = ?, formulas_json = ?, exam_notes_json = ?,
                ai_source = ?, generation_status = ?, updated_at = datetime('now')
            WHERE id = ? AND student_id = ?
            """,
            (
                s_data.get("title", mat["title"]),
                s_data.get("short_summary", ""),
                s_data.get("detailed_summary", ""),
                json.dumps(s_data.get("chapter_summaries", [])),
                json.dumps(s_data.get("definitions", [])),
                json.dumps(s_data.get("key_points", [])),
                json.dumps(s_data.get("formulas", [])),
                json.dumps(s_data.get("exam_notes", [])),
                result["source"],
                result["generation_status"],
                summary_id,
                student["id"],
            ),
        )
        row = conn.execute(
            """
            SELECT s.*, sm.title AS material_title, sm.subject AS material_subject
            FROM summaries s
            LEFT JOIN study_materials sm ON sm.id = s.material_id
            WHERE s.id = ?
            """,
            (summary_id,),
        ).fetchone()
    return {
        "summary": _serialize_summary(dict(row)),
        "ai_source": result["source"],
        "is_ai_generated": result["is_ai_generated"],
    }


@router.get("/{summary_id}/download")
def download_summary_markdown(
    summary_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM summaries WHERE id = ? AND student_id = ?",
            (summary_id, student["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Summary not found.")

    s = _serialize_summary(dict(row))
    lines = [
        f"# {s['title']}",
        f"_Type: {s['summary_type']} | Language: {s['language']} | Source: {s['ai_source']}_",
        "",
        "## Short Summary",
        s["short_summary"],
        "",
        "## Detailed Summary",
        s["detailed_summary"],
    ]
    if s["chapter_summaries"]:
        lines.extend(["", "## Chapter-wise Breakdown"])
        for ch in s["chapter_summaries"]:
            lines.append(f"### {ch.get('chapter', 'Section')}")
            lines.append(ch.get("summary", ""))
    if s["definitions"]:
        lines.extend(["", "## Key Definitions"] + [f"- {d}" for d in s["definitions"]])
    if s["key_points"]:
        lines.extend(["", "## Key Points"] + [f"- {k}" for k in s["key_points"]])
    if s["formulas"]:
        lines.extend(["", "## Important Formulas"] + [f"- {f}" for f in s["formulas"]])
    if s["exam_notes"]:
        lines.extend(["", "## Exam Revision Notes"] + [f"- {n}" for n in s["exam_notes"]])

    content = "\n".join(lines).encode("utf-8")
    return Response(
        content=content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="summary_{summary_id}.md"'},
    )


@router.delete("/{summary_id}")
def delete_summary(
    summary_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM summaries WHERE id = ? AND student_id = ?",
            (summary_id, student["id"]),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Summary not found.")
    return {"deleted": True}
