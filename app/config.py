from __future__ import annotations
import json
import os
import tempfile
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo
from pydantic import BaseModel, Field, field_validator, model_validator
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("NOVIS_DATA_DIR", str(ROOT / "data")))

class Settings(BaseModel):
    name: str = Field(default="Lecteur", max_length=60)
    timezone: str = "Europe/Paris"
    morning: str = "07:30"
    noon: str = "12:30"
    evening: str = "19:00"
    auto_sync: bool = True
    auto_brief: bool = True
    sync_minutes: int = Field(default=20, ge=5, le=240)
    interests: str = Field(default="", max_length=2000)
    initial_days: int = Field(default=3, ge=1, le=30)
    fetch_full_text: bool = False
    jev_enabled: bool = True
    jev_model: str = Field(default="jev-latest", max_length=100)
    jev_budget: int = Field(default=500, ge=0, le=5000)
    llm_enabled: bool = True
    llm_provider: Literal["openai", "openrouter", "ollama", "custom"] = "openai"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = Field(default="", max_length=160)
    llm_event_budget: int = Field(default=100, ge=1, le=500)
    brief_event_limit: int = Field(default=60, ge=10, le=200)

    @field_validator("timezone")
    @classmethod
    def timezone_exists(cls, value: str) -> str:
        try: ZoneInfo(value)
        except Exception as exc: raise ValueError("Fuseau horaire inconnu") from exc
        return value

    @field_validator("morning", "noon", "evening")
    @classmethod
    def valid_time(cls, value: str) -> str:
        import re
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Utilise le format HH:MM")
        return value

    @model_validator(mode="after")
    def time_order(self):
        if not self.morning < self.noon < self.evening:
            raise ValueError("Les horaires doivent suivre l’ordre matin, midi, soir")
        return self

    @field_validator("llm_base_url")
    @classmethod
    def valid_base_url(cls, value: str) -> str:
        from urllib.parse import urlsplit
        p = urlsplit(value)
        local = p.hostname in {"localhost", "127.0.0.1", "::1"}
        if p.username or p.password or p.query or p.fragment or not p.hostname:
            raise ValueError("URL du fournisseur invalide")
        if p.scheme != "https" and not (local and p.scheme == "http"):
            raise ValueError("HTTPS requis, sauf pour un modèle local")
        return value.rstrip("/")


def read_settings(db) -> Settings:
    row = db.one("SELECT value FROM settings WHERE key='preferences'")
    settings = Settings.model_validate_json(row["value"]) if row else Settings()
    # Environment settings take precedence, are shown in the UI, and stay server-side.
    if os.getenv("LLM_MODEL"): settings.llm_model = os.environ["LLM_MODEL"]
    if os.getenv("LLM_BASE_URL"): settings.llm_base_url = Settings.valid_base_url(os.environ["LLM_BASE_URL"])
    if os.getenv("JEV_MODEL"): settings.jev_model = os.environ["JEV_MODEL"]
    return settings


def secret(name: str, data_dir: Path = DATA) -> str:
    env = {"jev_key": "TYPESAFE_API_KEY", "llm_key": "LLM_API_KEY"}[name]
    value = os.getenv(env) or (os.getenv("OPENAI_API_KEY") if name == "llm_key" else None)
    if value: return value
    try: return str(json.loads((data_dir / "secrets.json").read_text()).get(name, ""))
    except (OSError, ValueError): return ""


def save_secrets(updates: dict, data_dir: Path = DATA) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / "secrets.json"
    try: old = json.loads(path.read_text())
    except (OSError, ValueError): old = {}
    for key, val in updates.items():
        if key in {"jev_key", "llm_key"} and val is not None:
            old[key] = str(val).strip()
    fd, temporary = tempfile.mkstemp(dir=data_dir)
    try:
        with os.fdopen(fd, "w") as f: json.dump(old, f)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)
