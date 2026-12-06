import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from backend import db
from backend.services.pdf_service import (
    ALLOWED_EXTENSIONS,
    MAX_UPLOAD_BYTES,
    DocumentValidationError,
    extract_pdf,
    extract_txt,
)
from backend.services.storage_service import get_storage_adapter


def _safe_filename(filename: str) -> str:
    name = Path(filename or "document.txt").name.strip()
    return name[:180] or "document.txt"


def process_and_store_upload(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    filename: str,
    content_type: str,
    data: bytes,
    subject: str = "General",
    topic: str = "",
    title: str = "",
) -> dict[str, Any]:
    safe_name = _safe_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            "Unsupported file type. Only PDF (.pdf) and plain text (.txt) files are allowed.",
            status_code=400,
        )

    if not data or len(data) == 0:
        raise DocumentValidationError("Uploaded file is empty.", status_code=400)

    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentValidationError(
            f"File exceeds the maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            status_code=413,
        )

    extracted = extract_pdf(data) if ext == ".pdf" else extract_txt(data)
    sha256 = hashlib.sha256(data).hexdigest()

    storage = get_storage_adapter()
    storage_key = storage.save_bytes(student_id, ext.lstrip("."), data)

    resolved_title = title.strip() or extracted.metadata.get("pdf_title") or Path(safe_name).stem
    resolved_subject = subject.strip() or "General"
    resolved_topic = topic.strip() or resolved_title

    try:
        cur = conn.execute(
            """
            INSERT INTO study_materials (
                student_id, original_filename, storage_key, file_type, mime_type,
                file_size_bytes, sha256_hash, subject, topic, title,
                page_count, word_count, char_count, processing_status,
                processing_error, extracted_text, metadata_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_id,
                safe_name,
                storage_key,
                extracted.file_type,
                content_type or ("application/pdf" if ext == ".pdf" else "text/plain"),
                len(data),
                sha256,
                resolved_subject,
                resolved_topic,
                resolved_title[:200],
                extracted.page_count,
                extracted.word_count,
                extracted.char_count,
                extracted.processing_status,
                extracted.processing_error,
                extracted.extracted_text,
                json.dumps(extracted.metadata),
            ),
        )
        material_id = cur.lastrowid

        for ch in extracted.chunks:
            conn.execute(
                """
                INSERT INTO document_chunks (
                    material_id, student_id, chunk_index, page_number, section_title, content, token_estimate
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    material_id,
                    student_id,
                    ch["chunk_index"],
                    ch["page_number"],
                    ch["section_title"],
                    ch["content"],
                    ch["token_estimate"],
                ),
            )

        db.record_learning_activity(
            conn,
            student_id,
            "upload",
            subject=resolved_subject,
            topic=resolved_topic,
        )
    except Exception:
        storage.delete(storage_key)
        raise

    return get_material_detail(conn, student_id, material_id)


def serialize_material_summary(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    item.pop("storage_key", None)
    item.pop("extracted_text", None)
    try:
        item["metadata"] = json.loads(item.pop("metadata_json", "{}") or "{}")
    except json.JSONDecodeError:
        item["metadata"] = {}
    return item


def list_materials(
    conn: sqlite3.Connection,
    student_id: int,
    *,
    subject: str = "",
    topic: str = "",
    query: str = "",
) -> list[dict[str, Any]]:
    sql = """
        SELECT
            sm.*,
            (SELECT COUNT(*) FROM document_chunks dc WHERE dc.material_id = sm.id) AS chunk_count
        FROM study_materials sm
        WHERE sm.student_id = ?
    """
    params: list[Any] = [student_id]
    if subject.strip():
        sql += " AND lower(sm.subject) = lower(?)"
        params.append(subject.strip())
    if topic.strip():
        sql += " AND lower(sm.topic) LIKE ?"
        params.append(f"%{topic.strip().lower()}%")
    if query.strip():
        q = f"%{query.strip().lower()}%"
        sql += " AND (lower(sm.title) LIKE ? OR lower(sm.original_filename) LIKE ? OR lower(sm.subject) LIKE ? OR lower(sm.topic) LIKE ? OR lower(sm.extracted_text) LIKE ?)"
        params.extend([q, q, q, q, q])
    sql += " ORDER BY sm.id DESC"
    rows = conn.execute(sql, params).fetchall()
    return [serialize_material_summary(r) for r in rows]


def get_material_detail(
    conn: sqlite3.Connection,
    student_id: int,
    material_id: int,
) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT
            sm.*,
            (SELECT COUNT(*) FROM document_chunks dc WHERE dc.material_id = sm.id) AS chunk_count
        FROM study_materials sm
        WHERE sm.id = ? AND sm.student_id = ?
        """,
        (material_id, student_id),
    ).fetchone()
    if not row:
        return None
    item = dict(row)
    item.pop("storage_key", None)
    try:
        item["metadata"] = json.loads(item.pop("metadata_json", "{}") or "{}")
    except json.JSONDecodeError:
        item["metadata"] = {}
    return item


def get_material_chunks(
    conn: sqlite3.Connection,
    student_id: int,
    material_id: int,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT dc.id, dc.material_id, dc.chunk_index, dc.page_number, dc.section_title, dc.content, dc.token_estimate,
               sm.title AS material_title
        FROM document_chunks dc
        JOIN study_materials sm ON sm.id = dc.material_id
        WHERE dc.material_id = ? AND dc.student_id = ?
        ORDER BY dc.chunk_index ASC
        """,
        (material_id, student_id),
    ).fetchall()
    return [dict(r) for r in rows]


def delete_material(
    conn: sqlite3.Connection,
    student_id: int,
    material_id: int,
) -> bool:
    row = conn.execute(
        "SELECT storage_key FROM study_materials WHERE id = ? AND student_id = ?",
        (material_id, student_id),
    ).fetchone()
    if not row:
        return False
    storage_key = row["storage_key"]
    conn.execute(
        "DELETE FROM study_materials WHERE id = ? AND student_id = ?",
        (material_id, student_id),
    )
    get_storage_adapter().delete(storage_key)
    return True
