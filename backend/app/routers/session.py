from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from sqlanon.prompt import AI_INSTRUCTIONS

from ..config import Config
from ..deps import csrf_token, get_config
from ..schemas import AppConfig, SessionInfo

router = APIRouter(tags=["session"])


@router.get("/session", response_model=SessionInfo)
def get_session(request: Request) -> SessionInfo:
    # Authentication arrives in a later phase; for now every visitor is anonymous.
    return SessionInfo(authenticated=False, user=None, csrf_token=csrf_token(request))


@router.get("/config", response_model=AppConfig)
def get_app_config(cfg: Annotated[Config, Depends(get_config)]) -> AppConfig:
    return AppConfig(
        allowlist=list(cfg.ALLOWLIST),
        anonymize_numbers=cfg.ANONYMIZE_NUMBERS,
        anonymize_aliases=cfg.ANONYMIZE_ALIASES,
        max_upload_bytes=cfg.MAX_CONTENT_LENGTH,
        ai_instructions=AI_INSTRUCTIONS,
        store_mappings=False,
        retention_days=None,
    )
