from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.limiter import rate_limit_dependency
from src.models.newsletter import NewsletterSubscriber
from src.schemas.metrics import NewsletterSubscribeRequest, NewsletterSubscribeResponse

router = APIRouter(prefix="/newsletter", tags=["Newsletter"])


@router.post(
    "/subscribe",
    response_model=NewsletterSubscribeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_dependency)],
)
async def subscribe_newsletter(
    payload: NewsletterSubscribeRequest,
    db: AsyncSession = Depends(get_db),
) -> NewsletterSubscribeResponse:
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Name cannot be blank")

    clean_email = str(payload.email).strip().lower()
    result = await db.execute(select(NewsletterSubscriber).where(NewsletterSubscriber.email == clean_email))
    existing = result.scalar_one_or_none()

    if existing is not None:
        existing.name = clean_name
        existing.is_active = True
    else:
        db.add(NewsletterSubscriber(name=clean_name, email=clean_email, is_active=True))

    await db.commit()
    return NewsletterSubscribeResponse(
        message="Successfully subscribed to the newsletter.",
        email=clean_email,
        subscribed=True,
    )
