"""Create, update, list, and fetch distributors."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.db.models.distributor import Distributor
from app.schemas.distributor import DistributorCreate, DistributorUpdate


async def list_distributors(session: AsyncSession) -> list[Distributor]:
    result = await session.execute(
        select(Distributor).order_by(Distributor.created_at.desc())
    )
    return list(result.scalars().all())


async def get_distributor(session: AsyncSession, distributor_id: UUID) -> Distributor:
    distributor = await session.get(Distributor, distributor_id)
    if distributor is None:
        raise NotFoundError(f"Distributor {distributor_id} does not exist")
    return distributor


async def create_distributor(
    session: AsyncSession,
    payload: DistributorCreate,
) -> Distributor:
    distributor = Distributor(**payload.model_dump())
    session.add(distributor)
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError("A distributor with this GSTIN already exists") from error
    await session.refresh(distributor)
    return distributor


async def update_distributor(
    session: AsyncSession,
    distributor_id: UUID,
    payload: DistributorUpdate,
) -> Distributor:
    distributor = await get_distributor(session, distributor_id)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(distributor, field, value)
    if distributor.gstin[:2] != distributor.state_code:
        raise ValueError("GSTIN state code must match state_code")
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError("A distributor with this GSTIN already exists") from error
    await session.refresh(distributor)
    return distributor


async def delete_distributor(
    session: AsyncSession,
    distributor_id: UUID,
) -> None:
    distributor = await get_distributor(session, distributor_id)
    distributor.is_active = False
    await session.commit()
