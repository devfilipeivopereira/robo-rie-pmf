"""Carregador leve de variáveis de ambiente a partir de um arquivo .env local."""

from __future__ import annotations

import os
from pathlib import Path


def carregar_env(pasta_base: str | Path | None = None) -> None:
    """Lê o arquivo .env (se existir) sem sobrescrever variáveis já definidas no sistema."""
    base = Path(pasta_base) if pasta_base else Path(__file__).resolve().parent
    env_path = base / ".env"
    if not env_path.exists():
        return
    try:
        for linha in env_path.read_text(encoding="utf-8").splitlines():
            s = linha.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            chave, valor = s.split("=", 1)
            chave = chave.strip()
            valor = valor.strip().strip('"').strip("'")
            if chave:
                os.environ.setdefault(chave, valor)
    except Exception:
        pass
