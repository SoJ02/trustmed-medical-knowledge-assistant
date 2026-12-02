"""
Settings for TrustMed, read from environment variables or the .env file in
the repo root. Real environment variables win over .env values.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Tiny .env reader (KEY=value lines) so we don't need an extra package."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_database: str
    llm_base_url: str
    llm_api_key: str | None
    llm_model: str


def settings() -> Settings:
    load_dotenv()
    return Settings(
        neo4j_uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
        neo4j_password=os.getenv("NEO4J_PASSWORD", ""),
        neo4j_database=os.getenv("NEO4J_DATABASE", "neo4j"),
        llm_base_url=os.getenv("TRUSTMED_LLM_BASE_URL", "https://openai.rc.asu.edu/v1"),
        llm_api_key=os.getenv("TRUSTMED_LLM_API_KEY") or os.getenv("VOYAGER_API_KEY"),
        llm_model=os.getenv("TRUSTMED_LLM_MODEL", "qwen38-27b"),
    )
