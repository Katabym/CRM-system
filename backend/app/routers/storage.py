"""Хранилище документов: папки, файлы, поиск, привязка к задачам."""
from __future__ import annotations

import shutil
from datetime import date, datetime
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import can_delete_reference, get_current_user
from ..models import Document, Folder, Task, TaskDocument, User
from ..schemas import (
    DocumentOut,
    DocumentPage,
    DocumentUpdate,
    FolderCreate,
    FolderOut,
    FolderUpdate,
)
from ..services.storage_files import resolve_stored, save_upload

router = APIRouter(prefix="/api", tags=["storage"])


# ---------------------------------------------------------------------------
# Папки
# ---------------------------------------------------------------------------

def _folder_out(db: Session, folder: Folder) -> FolderOut:
    docs = db.scalar(select(func.count(Document.id)).where(Document.folder_id == folder.id)) or 0
    kids = db.scalar(select(func.count(Folder.id)).where(Folder.parent_id == folder.id)) or 0
    return FolderOut(
        id=folder.id,
        name=folder.name,
        parent_id=folder.parent_id,
        project_id=folder.project_id,
        documents_count=docs,
        children_count=kids,
    )


@router.get("/folders", response_model=list[FolderOut])
def list_folders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    folders = db.scalars(select(Folder).order_by(Folder.name)).all()
    return [_folder_out(db, f) for f in folders]


@router.post("/folders", response_model=FolderOut, status_code=201)
def create_folder(
    data: FolderCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if data.parent_id is not None and not db.get(Folder, data.parent_id):
        raise HTTPException(status_code=404, detail="Родительская папка не найдена")
    folder = Folder(name=data.name.strip(), parent_id=data.parent_id, created_by=user.id)
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return _folder_out(db, folder)


@router.patch("/folders/{folder_id}", response_model=FolderOut)
def update_folder(
    folder_id: int,
    data: FolderUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    folder = db.get(Folder, folder_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Папка не найдена")
    fields = data.model_dump(exclude_unset=True)
    if "parent_id" in fields and fields["parent_id"] == folder_id:
        raise HTTPException(status_code=400, detail="Папка не может быть вложена сама в себя")
    for key, value in fields.items():
        if key == "name" and value is not None:
            value = value.strip()
        setattr(folder, key, value)
    db.commit()
    db.refresh(folder)
    return _folder_out(db, folder)


@router.delete("/folders/{folder_id}", status_code=204)
def delete_folder(
    folder_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    folder = db.get(Folder, folder_id)
    if not folder:
        raise HTTPException(status_code=404, detail="Папка не найдена")
    if not can_delete_reference(user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для удаления папки")
    docs = db.scalar(select(func.count(Document.id)).where(Document.folder_id == folder_id)) or 0
    kids = db.scalar(select(func.count(Folder.id)).where(Folder.parent_id == folder_id)) or 0
    if docs or kids:
        raise HTTPException(status_code=400, detail="Папка не пустая")
    db.delete(folder)
    db.commit()


# ---------------------------------------------------------------------------
# Документы
# ---------------------------------------------------------------------------

@router.get("/documents", response_model=DocumentPage)
def list_documents(
    q: str | None = Query(None, description="поиск по названию и описанию"),
    folder_id: int | None = Query(None),
    project_id: int | None = Query(None),
    contractor_id: int | None = Query(None),
    uploaded_by: list[int] | None = Query(None),
    kind: str | None = Query(None, description="расширение файла"),
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Document)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Document.filename.ilike(like), Document.description.ilike(like)))
    if folder_id is not None:
        stmt = stmt.where(Document.folder_id == folder_id)
    if project_id is not None:
        stmt = stmt.where(Document.project_id == project_id)
    if contractor_id is not None:
        stmt = stmt.where(Document.contractor_id == contractor_id)
    if uploaded_by:
        stmt = stmt.where(Document.uploaded_by.in_(uploaded_by))
    if kind:
        stmt = stmt.where(Document.filename.ilike(f"%.{kind.lstrip('.')}"))
    if date_from:
        stmt = stmt.where(Document.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Document.created_at <= datetime.combine(date_to, datetime.max.time()))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.order_by(Document.created_at.desc()).offset((page - 1) * size).limit(size)
    ).unique().all()
    return DocumentPage(items=items, total=total, page=page, size=size)


@router.post("/documents", response_model=list[DocumentOut], status_code=201)
def upload_documents(
    files: list[UploadFile] = File(...),
    folder_id: int | None = Form(None),
    project_id: int | None = Form(None),
    contractor_id: int | None = Form(None),
    description: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if folder_id is not None and not db.get(Folder, folder_id):
        raise HTTPException(status_code=404, detail="Папка не найдена")
    created: list[Document] = []
    for file in files:
        stored_name, original, size, mime = save_upload(file)
        doc = Document(
            folder_id=folder_id,
            filename=original,
            stored_name=stored_name,
            size=size,
            mime=mime,
            description=description or "",
            project_id=project_id,
            contractor_id=contractor_id,
            uploaded_by=user.id,
        )
        db.add(doc)
        created.append(doc)
    db.commit()
    for doc in created:
        db.refresh(doc)
    return created


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Документ не найден")
    return doc


@router.patch("/documents/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: int,
    data: DocumentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Документ не найден")
    fields = data.model_dump(exclude_unset=True)
    if "filename" in fields and fields["filename"]:
        fields["filename"] = fields["filename"].strip()
    if "folder_id" in fields and fields["folder_id"] is not None:
        if not db.get(Folder, fields["folder_id"]):
            raise HTTPException(status_code=404, detail="Папка не найдена")
    for key, value in fields.items():
        setattr(doc, key, value)
    db.commit()
    db.refresh(doc)
    return doc


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Документ не найден")
    if not can_delete_reference(user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для удаления документа")

    links = db.scalar(
        select(func.count()).select_from(
            select(TaskDocument).where(TaskDocument.document_id == document_id).subquery()
        )
    ) or 0
    if links:
        raise HTTPException(
            status_code=400,
            detail=f"Документ прикреплён к задачам: {links}. Сначала открепите его.",
        )

    path = resolve_stored(doc)
    if path:
        try:
            path.unlink()
        except OSError:
            pass
    db.delete(doc)
    db.commit()


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Документ не найден")
    path = resolve_stored(doc)
    if not path:
        raise HTTPException(status_code=404, detail="Файл не найден на диске")
    return FileResponse(
        path,
        filename=doc.filename,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc.filename)}"},
    )


# ---------------------------------------------------------------------------
# Привязка документов к задаче
# ---------------------------------------------------------------------------

def _task_or_404(db: Session, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return task


@router.get("/tasks/{task_id}/documents", response_model=list[DocumentOut])
def task_documents(task_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    task = _task_or_404(db, task_id)
    return task.documents


@router.post("/tasks/{task_id}/documents/{document_id}", response_model=list[DocumentOut], status_code=201)
def attach_document(
    task_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from ..services.task_utils import can_edit

    task = _task_or_404(db, task_id)
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для изменения задачи")
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Документ не найден")

    exists = db.get(TaskDocument, {"task_id": task_id, "document_id": document_id})
    if not exists:
        db.add(TaskDocument(task_id=task_id, document_id=document_id))
        db.commit()
    db.refresh(task)
    return task.documents


@router.delete("/tasks/{task_id}/documents/{document_id}", response_model=list[DocumentOut])
def detach_document(
    task_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from ..services.task_utils import can_edit

    task = _task_or_404(db, task_id)
    if not can_edit(task, user):
        raise HTTPException(status_code=403, detail="Недостаточно прав для изменения задачи")
    link = db.get(TaskDocument, {"task_id": task_id, "document_id": document_id})
    if link:
        db.delete(link)
        db.commit()
    db.refresh(task)
    return task.documents
