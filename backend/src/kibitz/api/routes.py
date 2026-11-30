"""Route handlers, mounted under /api/v1."""

from fastapi import APIRouter

from kibitz import __version__
from kibitz.api.deps import SettingsDep
from kibitz.api.schemas import Health

router = APIRouter()


@router.get("/health", tags=["ops"])
async def health(settings: SettingsDep) -> Health:
    """Liveness plus build info, so you can tell which release is running."""
    return Health(status="ok", version=__version__, git_sha=settings.git_sha, env=settings.env)
