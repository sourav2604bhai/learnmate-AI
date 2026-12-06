import re
from dataclasses import dataclass
from typing import Any

import pymupdf as fitz

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
ALLOWED_EXTENSIONS = {".pdf", ".txt"}


class DocumentValidationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class ExtractedDocument:
    file_type: str
    page_count: int
    word_count: int
    char_count: int
    processing_status: str  # 'ready', 'scanned_no_ocr', 'empty'
    processing_error: str
    extracted_text: str
    metadata: dict[str, Any]
    chunks: list[dict[str, Any]]


def clean_text(raw: str) -> str:
    text = raw.replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _detect_heading(paragraph: str) -> str:
    first_line = paragraph.split("\n", 1)[0].strip()
    if 3 <= len(first_line) <= 90 and not first_line.endswith("."):
        if first_line.isupper() or re.match(r"^(chapter|unit|section|topic|\d+[\.\)])\s+", first_line, re.I):
            return first_line
    return ""


def chunk_pages(
    pages: list[tuple[int, str]],
    target_chars: int = 1100,
    overlap_chars: int = 120,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    chunk_idx = 0
    active_section = ""

    for page_num, page_text in pages:
        cleaned = clean_text(page_text)
        if not cleaned:
            continue
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
        buffer = ""

        for para in paragraphs:
            heading = _detect_heading(para)
            if heading:
                active_section = heading

            if len(para) > target_chars:
                if buffer:
                    chunks.append(
                        {
                            "chunk_index": chunk_idx,
                            "page_number": page_num,
                            "section_title": active_section,
                            "content": buffer.strip(),
                            "token_estimate": max(1, len(buffer) // 4),
                        }
                    )
                    chunk_idx += 1
                    buffer = ""
                start = 0
                while start < len(para):
                    end = min(len(para), start + target_chars)
                    piece = para[start:end].strip()
                    if piece:
                        chunks.append(
                            {
                                "chunk_index": chunk_idx,
                                "page_number": page_num,
                                "section_title": active_section,
                                "content": piece,
                                "token_estimate": max(1, len(piece) // 4),
                            }
                        )
                        chunk_idx += 1
                    if end >= len(para):
                        break
                    start = max(start + 1, end - overlap_chars)
                continue

            candidate = f"{buffer}\n\n{para}".strip() if buffer else para
            if len(candidate) <= target_chars:
                buffer = candidate
            else:
                chunks.append(
                    {
                        "chunk_index": chunk_idx,
                        "page_number": page_num,
                        "section_title": active_section,
                        "content": buffer.strip(),
                        "token_estimate": max(1, len(buffer) // 4),
                    }
                )
                chunk_idx += 1
                tail = buffer[-overlap_chars:].strip() if overlap_chars and len(buffer) > overlap_chars else ""
                buffer = f"{tail}\n\n{para}".strip() if tail else para

        if buffer.strip():
            chunks.append(
                {
                    "chunk_index": chunk_idx,
                    "page_number": page_num,
                    "section_title": active_section,
                    "content": buffer.strip(),
                    "token_estimate": max(1, len(buffer) // 4),
                }
            )
            chunk_idx += 1

    return chunks


def extract_pdf(data: bytes) -> ExtractedDocument:
    if not data.startswith(b"%PDF-"):
        raise DocumentValidationError(
            "Invalid PDF file: file signature does not match PDF format.",
            status_code=400,
        )
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentValidationError(
            "Corrupted or unreadable PDF file. Please upload a valid PDF.",
            status_code=400,
        ) from exc

    try:
        if doc.needs_pass:
            raise DocumentValidationError(
                "Password-protected PDFs are not supported. Please upload an unlocked PDF.",
                status_code=400,
            )
        page_count = len(doc)
        if page_count == 0:
            raise DocumentValidationError("PDF contains zero pages.", status_code=400)

        pages: list[tuple[int, str]] = []
        has_images = False
        for i in range(page_count):
            page = doc[i]
            txt = clean_text(page.get_text("text") or "")
            if page.get_images():
                has_images = True
            pages.append((i + 1, txt))

        meta_raw = doc.metadata or {}
        metadata = {
            "pdf_title": (meta_raw.get("title") or "").strip(),
            "author": (meta_raw.get("author") or "").strip(),
            "subject": (meta_raw.get("subject") or "").strip(),
            "page_count": page_count,
            "has_images": has_images,
        }
    finally:
        doc.close()

    non_empty_pages = [(p, t) for p, t in pages if t]
    combined = "\n\n".join(f"[Page {p}]\n{t}" for p, t in non_empty_pages)
    total_chars = len(re.sub(r"\s+", "", "".join(t for _, t in non_empty_pages)))

    if total_chars < 20:
        status = "scanned_no_ocr" if has_images else "empty"
        error_msg = (
            "This PDF appears to contain scanned images with no embedded selectable text. "
            "Text extraction is unavailable because OCR is not enabled."
            if has_images
            else "No extractable text was found in this PDF document."
        )
        return ExtractedDocument(
            file_type="pdf",
            page_count=page_count,
            word_count=0,
            char_count=0,
            processing_status=status,
            processing_error=error_msg,
            extracted_text="",
            metadata=metadata,
            chunks=[],
        )

    chunks = chunk_pages(non_empty_pages)
    words = len(combined.split())
    return ExtractedDocument(
        file_type="pdf",
        page_count=page_count,
        word_count=words,
        char_count=len(combined),
        processing_status="ready",
        processing_error="",
        extracted_text=combined,
        metadata=metadata,
        chunks=chunks,
    )


def extract_txt(data: bytes) -> ExtractedDocument:
    # Reject likely binary payloads masquerading as .txt
    if b"\x00" in data:
        raise DocumentValidationError(
            "Invalid TXT file: binary content detected.",
            status_code=400,
        )

    decoded: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "utf-16", "latin-1"):
        try:
            decoded = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise DocumentValidationError(
            "Unable to decode TXT file as readable text.",
            status_code=400,
        )

    cleaned = clean_text(decoded)
    if not cleaned:
        raise DocumentValidationError(
            "Uploaded TXT file is empty.",
            status_code=400,
        )

    # Check control-character ratio (excluding \n and \t)
    ctrl_chars = sum(1 for ch in cleaned if ord(ch) < 32 and ch not in ("\n", "\t"))
    if ctrl_chars > max(5, len(cleaned) * 0.05):
        raise DocumentValidationError(
            "Invalid TXT file: file appears to contain non-text binary bytes.",
            status_code=400,
        )

    # Split very long plain text into logical ~3000-char virtual pages so page references stay meaningful
    virtual_pages: list[tuple[int, str]] = []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    buf = ""
    page_num = 1
    for p in paragraphs:
        if buf and len(buf) + len(p) > 3000:
            virtual_pages.append((page_num, buf))
            page_num += 1
            buf = p
        else:
            buf = f"{buf}\n\n{p}".strip() if buf else p
    if buf:
        virtual_pages.append((page_num, buf))

    chunks = chunk_pages(virtual_pages)
    return ExtractedDocument(
        file_type="txt",
        page_count=len(virtual_pages),
        word_count=len(cleaned.split()),
        char_count=len(cleaned),
        processing_status="ready",
        processing_error="",
        extracted_text=cleaned,
        metadata={"encoding": "text/plain", "virtual_pages": len(virtual_pages)},
        chunks=chunks,
    )
