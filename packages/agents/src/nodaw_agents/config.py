"""Settings from environment variables. Dry run is the default so a fresh checkout is safe to start."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    host: str = field(default_factory=lambda: os.environ.get("NODAW_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("NODAW_AGENTS_PORT", 8720)))
    dry_run: bool = field(default_factory=lambda: _bool("NODAW_DRY_RUN", True))
    llm: str = field(default_factory=lambda: os.environ.get("NODAW_LLM", ""))
    workdir: str = field(default_factory=lambda: os.environ.get("NODAW_WORKDIR", "~/.nodaw/runs"))
    mock_latency: float = field(default_factory=lambda: float(os.environ.get("NODAW_MOCK_LATENCY", 1.6)))
    think_delay: float = field(default_factory=lambda: float(os.environ.get("NODAW_THINK_DELAY", 0.6)))
    concurrency: int = field(default_factory=lambda: int(os.environ.get("NODAW_RENDER_CONCURRENCY", 2)))
    cors: list[str] = field(default_factory=lambda: os.environ.get("NODAW_CORS", "http://localhost:3000,http://127.0.0.1:3000").split(","))
    engines: dict[str, Any] = field(default_factory=lambda: json.loads(os.environ.get("NODAW_ENGINES", '{"muser": {}}')))

    @property
    def llm_kind(self) -> str:
        """Dry run uses the mock LLM unless NODAW_LLM asks for Ollama explicitly."""
        return self.llm or ("mock" if self.dry_run else "ollama")
