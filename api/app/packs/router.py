from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI

from app.auth.deps import Principal, get_principal
from app.packs.loader import get_tenant_pack, load_packs
from app.packs.models import Pack


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    load_packs()
    yield


router = APIRouter(prefix="/api/v1/pack", tags=["packs"], lifespan=lifespan)


@router.get("", response_model=Pack)
def read_pack(principal: Annotated[Principal, Depends(get_principal)]) -> Pack:
    return get_tenant_pack(principal.tenant_id)
