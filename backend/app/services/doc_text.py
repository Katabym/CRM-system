"""Извлечение текста из документов для ИИ (PDF, DOCX, XLSX, TXT)."""
from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger("crm.doc_text")

SUPPORTED_EXT = {".pdf", ".docx", ".xlsx", ".xlsm", ".txt", ".csv", ".md"}


def extract_text(path: Path) -> str:
    """Текст документа. Сканы без текстового слоя вернут пустую строку."""
    if not path or not path.exists():
        return ""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return _pdf(path)
        if ext == ".docx":
            return _docx(path)
        if ext in (".xlsx", ".xlsm"):
            return _xlsx(path)
        if ext in (".txt", ".csv", ".md"):
            return path.read_text(encoding="utf-8", errors="ignore")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Не удалось прочитать %s: %s", path.name, exc)
    return ""


def _pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover
        logger.warning("pypdf не установлен — PDF не читается")
        return ""
    reader = PdfReader(str(path))
    parts = []
    for page in reader.pages[:80]:
        try:
            parts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001
            continue
    return "\n".join(parts)


def _docx(path: Path) -> str:
    try:
        import docx
    except ImportError:  # pragma: no cover
        logger.warning("python-docx не установлен — DOCX не читается")
        return ""
    document = docx.Document(str(path))
    parts = [p.text for p in document.paragraphs if p.text]
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _xlsx(path: Path) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(str(path), data_only=True, read_only=True)
    parts = []
    for ws in wb.worksheets[:5]:
        parts.append(f"Лист: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
            if cells:
                parts.append(" | ".join(cells))
    wb.close()
    return "\n".join(parts)
