from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CatalogueUpdate
from app.services import catalogue_service

router = APIRouter(prefix="/catalogue", tags=["Catalogue"])


@router.get("", status_code=200)
def get_catalogue(db: Session = Depends(get_db)) -> dict:
    return catalogue_service.list_catalogue(db)


@router.put("/{code}", status_code=200)
def update_catalogue_event(
    code: str,
    payload: CatalogueUpdate,
    db: Session = Depends(get_db),
) -> dict:
    return catalogue_service.update_catalogue_item(db, code, payload)
