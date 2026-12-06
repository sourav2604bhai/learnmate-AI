from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response

from backend import db
from backend.deps import require_current_student
from backend.services import document_service
from backend.services.pdf_service import DocumentValidationError
from backend.services.storage_service import get_storage_adapter

router = APIRouter(prefix="/api/files", tags=["files"])


@router.post("/upload")
async def upload_study_material(
    file: UploadFile = File(...),
    subject: str = Form(default="General"),
    topic: str = Form(default=""),
    title: str = Form(default=""),
    student: dict[str, Any] = Depends(require_current_student),
):
    data = await file.read()
    try:
        with db.get_conn() as conn:
            material = document_service.process_and_store_upload(
                conn,
                student_id=student["id"],
                filename=file.filename or "document.txt",
                content_type=file.content_type or "",
                data=data,
                subject=subject,
                topic=topic,
                title=title,
            )
    except DocumentValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    return {"material": material}


@router.get("")
def list_study_materials(
    subject: str = Query(default="", max_length=120),
    topic: str = Query(default="", max_length=120),
    q: str = Query(default="", max_length=120),
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        materials = document_service.list_materials(
            conn, student["id"], subject=subject, topic=topic, query=q
        )
        subjects = sorted({m["subject"] for m in materials if m.get("subject")})
    return {"materials": materials, "subjects": subjects}


@router.get("/{file_id}")
def get_study_material(
    file_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        material = document_service.get_material_detail(conn, student["id"], file_id)
        if not material:
            raise HTTPException(status_code=404, detail="Study material not found.")
        chunks = document_service.get_material_chunks(conn, student["id"], file_id)
    return {"material": material, "chunks": chunks}


@router.get("/{file_id}/download")
def download_study_material(
    file_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT original_filename, storage_key, mime_type FROM study_materials WHERE id = ? AND student_id = ?",
            (file_id, student["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Study material not found.")

    data = get_storage_adapter().read_bytes(row["storage_key"])
    safe_name = row["original_filename"].replace('"', "")
    return Response(
        content=data,
        media_type=row["mime_type"] or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.delete("/{file_id}")
def delete_study_material(
    file_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        deleted = document_service.delete_material(conn, student["id"], file_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Study material not found.")
    return {"deleted": True, "id": file_id}
