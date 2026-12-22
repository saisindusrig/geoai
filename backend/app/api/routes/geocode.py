from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from app.core.security import get_current_user_id
from app.services.geospatial.geocoding import geocode
from app.services.geospatial.tiles import get_map_runtime_config, get_tile_providers
from app.services.rate_limit import enforce_rate_limit

router = APIRouter(prefix="/api/geocode", tags=["geospatial"])


@router.get("")
async def search(
    request: Request,
    q: str = Query(min_length=2, max_length=200),
    map_context: Literal["osm", "mapbox", "google"] = Query(default="osm"),
):
    enforce_rate_limit("geocode.search", request=request)
    return await geocode(q, map_context=map_context)


@router.get("/tile-providers")
def tile_providers():
    return get_tile_providers()


@router.get("/map-runtime-config")
def map_runtime_config(_user_id: int = Depends(get_current_user_id)):
    """Map/3D client bootstrap config. JWT required when AUTH_REQUIRE_JWT is enabled."""
    return get_map_runtime_config()
