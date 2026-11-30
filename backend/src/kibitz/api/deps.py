"""FastAPI dependencies: how handlers get settings and services (later: auth, rate limits)."""

from typing import Annotated

from fastapi import Depends, Request

from kibitz.config import Settings
from kibitz.ports import TitleIndex
from kibitz.services.lookup import LookupService


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_title_index(request: Request) -> TitleIndex:
    index: TitleIndex = request.app.state.title_index
    return index


def get_lookup_service(request: Request) -> LookupService:
    service: LookupService = request.app.state.lookup_service
    return service


SettingsDep = Annotated[Settings, Depends(get_settings)]
TitleIndexDep = Annotated[TitleIndex, Depends(get_title_index)]
LookupServiceDep = Annotated[LookupService, Depends(get_lookup_service)]
