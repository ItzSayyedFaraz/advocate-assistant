"""Extract plain text from uploaded PDF and Word files (for search and quick preview).

Scanned PDFs have no text layer; OCR for those comes in Phase 5. Extraction never fails an
upload: on any problem the text is simply left empty.
"""

import logging

from apps.core.files import DOCX

log = logging.getLogger(__name__)
MAX_CHARS = 200_000


def extract(mime: str, fileobj) -> str:
    try:
        if mime == "application/pdf":
            from pypdf import PdfReader

            reader = PdfReader(fileobj)
            parts = []
            for page in reader.pages[:300]:
                parts.append(page.extract_text() or "")
                if sum(len(p) for p in parts) > MAX_CHARS:
                    break
            return "\n".join(parts)[:MAX_CHARS]
        if mime == DOCX:
            import docx

            document = docx.Document(fileobj)
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            return "\n".join(parts)[:MAX_CHARS]
    except Exception as exc:  # malformed files must not block the upload
        log.info("text extraction skipped: %s", type(exc).__name__)
    return ""
