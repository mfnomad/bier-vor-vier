from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
CENTER_LAT = 48.7803
CENTER_LON = 9.1728
RADIUS_KM = 10.0
MIN_RADIUS_KM = 0.5
MAX_RADIUS_KM = 30.0
Provider = Literal["ollama", "openai", "demo"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: Provider = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2:3b"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-6-luna"
    model_timeout_seconds: float = Field(default=90, gt=0, le=600)
    run_timeout_seconds: float = Field(default=240, gt=0, le=1800)
    data_path: Path = ROOT / "data" / "venues.csv"
    metadata_path: Path = ROOT / "data" / "venues.metadata.json"

    def model_name(self, provider: Provider) -> str:
        return {"ollama": self.ollama_model, "openai": self.openai_model, "demo": "no LLM"}[
            provider
        ]
