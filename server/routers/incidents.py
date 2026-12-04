from fastapi import APIRouter

from db import list_persisted_incidents
from seed_data import incidents, oil_spill_incident

router = APIRouter(prefix="/api/incidents", tags=["incidents"])


@router.get("")
async def list_incidents():
    persisted = await list_persisted_incidents()
    return persisted if persisted else incidents


@router.get("/oil-spill")
def get_oil_spill_incident():
    return oil_spill_incident
