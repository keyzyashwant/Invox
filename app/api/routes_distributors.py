"""Distributor JSON API."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import get_db
from app.schemas.distributor import (
    DistributorCreate,
    DistributorOut,
    DistributorUpdate,
)
from app.services.distributor_service import (
    create_distributor,
    delete_distributor,
    get_distributor,
    list_distributors,
    update_distributor,
)

router = APIRouter(prefix="/api/distributors", tags=["distributors"])


@router.post("", response_model=DistributorOut, status_code=status.HTTP_201_CREATED)
async def create(
    payload: DistributorCreate,
    session: AsyncSession = Depends(get_db),
) -> DistributorOut:
    return DistributorOut.model_validate(
        await create_distributor(session, payload)
    )


@router.get("", response_model=list[DistributorOut])
async def list_all(
    session: AsyncSession = Depends(get_db),
) -> list[DistributorOut]:
    distributors = await list_distributors(session)
    return [DistributorOut.model_validate(distributor) for distributor in distributors]


@router.get("/{distributor_id}", response_model=DistributorOut)
async def get(
    distributor_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> DistributorOut:
    return DistributorOut.model_validate(
        await get_distributor(session, distributor_id)
    )


@router.patch("/{distributor_id}", response_model=DistributorOut)
async def update(
    distributor_id: UUID,
    payload: DistributorUpdate,
    session: AsyncSession = Depends(get_db),
) -> DistributorOut:
    return DistributorOut.model_validate(
        await update_distributor(session, distributor_id, payload)
    )


@router.delete("/{distributor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(
    distributor_id: UUID,
    session: AsyncSession = Depends(get_db),
) -> Response:
    await delete_distributor(session, distributor_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
