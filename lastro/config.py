"""Onde o Lastro guarda os dados no computador."""

import os
from pathlib import Path


def pasta_dados() -> Path:
    """Pasta dos dados. No Windows fica em %LOCALAPPDATA%\\Lastro.

    A variável LASTRO_DADOS muda o local (usada nos testes).
    """
    if os.environ.get("LASTRO_DADOS"):
        pasta = Path(os.environ["LASTRO_DADOS"])
    elif os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        pasta = Path(os.environ["LOCALAPPDATA"]) / "Lastro"
    else:
        pasta = Path.home() / ".lastro"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def caminho_banco() -> Path:
    return pasta_dados() / "lastro.db"
