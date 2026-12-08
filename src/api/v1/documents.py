import logging
import os
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_auth_user
from src.core.config import settings
from src.core.database import get_db
from src.core.files import safe_delete_uploaded_file
from src.models.document import Document
from src.models.user import User
from src.schemas.document import DocumentListResponse, DocumentResponse, PurgeVectorsResponse
from src.services.qdrant_service import qdrant_service
from src.tasks.document_tasks import process_document_task

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["Documents"])

ALLOWED_TYPES = {"text/plain": ".txt", "text/markdown": ".md", "application/pdf": ".pdf"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

# TODO(security): Integrate malware scanning and CDR (content disarm & reconstruction) on uploaded PDFs.


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> Document:
    if not file.content_type or file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {file.content_type}")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds maximum allowed size of 10MB")

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    file_id = uuid.uuid4()
    safe_ext = ALLOWED_TYPES[file.content_type]
    safe_display_name = os.path.basename(file.filename or f"document{safe_ext}")[:255] or f"document{safe_ext}"
    file_path = os.path.join(settings.UPLOAD_DIR, f"{file_id}{safe_ext}")
    with open(file_path, "wb") as f:
        f.write(content)

    document = Document(
        filename=safe_display_name,
        content_type=file.content_type,
        file_path=file_path,
        user_id=current_user.id,
    )

    db.add(document)
    await db.commit()
    await db.refresh(document)

    process_document_task.delay(str(document.id))
    return document


@router.get("/", response_model=DocumentListResponse)
async def list_documents(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> dict[str, Any]:
    result = await db.execute(select(Document).where(Document.user_id == current_user.id))
    documents = result.scalars().all()

    count_result = await db.execute(
        select(func.count()).select_from(Document).where(Document.user_id == current_user.id)
    )
    total = count_result.scalar() or 0
    return {"documents": list(documents), "total": total}


@router.delete("/vectors", response_model=PurgeVectorsResponse)
async def purge_user_vectors(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> PurgeVectorsResponse:
    result = await db.execute(select(Document).where(Document.user_id == current_user.id))
    user_docs = list(result.scalars().all())

    for doc in user_docs:
        safe_delete_uploaded_file(doc.file_path)

    try:
        qdrant_service.delete_by_user_id(current_user.id)
    except Exception:
        logger.warning("Qdrant vector purge failed or collection missing for user %s", current_user.id)

    await db.execute(delete(Document).where(Document.user_id == current_user.id))
    await db.commit()

    return PurgeVectorsResponse(
        message="All vector data and documents have been purged.",
        deleted_documents=len(user_docs),
    )


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> Document:
    result = await db.execute(select(Document).where(Document.id == document_id, Document.user_id == current_user.id))
    document = result.scalar_one_or_none()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_auth_user),
) -> None:
    result = await db.execute(select(Document).where(Document.id == document_id, Document.user_id == current_user.id))
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    safe_delete_uploaded_file(doc.file_path)
    try:
        qdrant_service.delete_by_document_id(doc.id)
    except Exception:
        logger.warning("Failed to delete Qdrant vectors for document %s", doc.id)

    await db.delete(doc)
    await db.commit()
