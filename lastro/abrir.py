"""Porta de entrada usada pelo atalho do Lastro (menu Iniciar, Área de Trabalho e barra de tarefas).

Faz o mesmo que o "Abrir Lastro.bat", sem janela preta: se as peças do app mudaram
depois de um Pull, chama o .bat para instalar; senão abre o app direto.
"""

import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[0] = str(RAIZ)  # rodando como arquivo solto, o Python olharia dentro de lastro/
os.chdir(RAIZ)

requisitos = RAIZ / "requirements.txt"
instalados = RAIZ / ".venv" / "requisitos-instalados.txt"
if not instalados.exists() or requisitos.read_bytes() != instalados.read_bytes():
    os.startfile(str(RAIZ / "Abrir Lastro.bat"))
    sys.exit(0)

from lastro.app import iniciar  # noqa: E402

iniciar()
