"""FastAPI dependencies: how handlers get settings (and, later, services, auth, rate limits)."""

from typing import Annotated

from fastapi import Depends, Request

from kibitz.config import Settings


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
