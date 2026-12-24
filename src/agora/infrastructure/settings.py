import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "hf.co/igorls/gemma-4-12B-it-heretic-GGUF:Q4_K_M"
    context_tokens: int = 16384
    search_url: str = "http://localhost:8080"
    wikipedia_contact: str = ""  # sent to Wikipedia; without it, that tool is not offered
    database_path: Path = Path("data/forum.db")

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        return cls(
            ollama_url=env.get("OLLAMA_URL", cls.ollama_url).rstrip("/"),
            ollama_model=env.get("OLLAMA_MODEL", cls.ollama_model),
            search_url=env.get("SEARCH_URL", cls.search_url).rstrip("/"),
            wikipedia_contact=env.get("WIKIPEDIA_CONTACT", cls.wikipedia_contact).strip(),
            context_tokens=int(env.get("CONTEXT_TOKENS", cls.context_tokens)),
            database_path=Path(env.get("DATABASE_PATH", cls.database_path)),
        )
