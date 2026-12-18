"""Coisas só do Windows: atalhos do Lastro e o ícone certo na barra de tarefas.

Roda num processo separado (python -m lastro.windows), aberto pelo app ao iniciar.
Assim, se algo aqui falhar, o app continua aberto normalmente.

- Atalho "Lastro" no menu Iniciar e na Área de Trabalho (só na primeira vez, ou se a pasta mudou).
- A janela do Lastro ganha um "nome de app" (AppUserModelID) igual ao do atalho e o comando
  para reabrir. Assim, fixar na barra de tarefas funciona e a janela aberta se junta ao ícone fixado.
"""

import ctypes
import logging
import os
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ID_APP = "FelipeTerra.Lastro"
TITULO = "Lastro"
ICONE = RAIZ / "assets" / "lastro.ico"
ENTRADA = RAIZ / "lastro" / "abrir.py"


def pythonw() -> Path:
    exe = Path(sys.executable)
    sem_janela = exe.with_name("pythonw.exe")
    return sem_janela if sem_janela.exists() else exe


def abrir_ajudante() -> None:
    """Chamado pelo app: abre este arquivo num processo à parte, sem janela."""
    if os.name != "nt":
        return
    try:
        subprocess.Popen([str(pythonw()), "-m", "lastro.windows"], cwd=RAIZ,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception:
        logging.exception("não consegui abrir o ajudante do Windows")


# ---------- COM pelo ctypes (sem instalar nada a mais) ----------

class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, texto: str):
        super().__init__()
        ctypes.memmove(self.bytes, uuid.UUID(texto).bytes_le, 16)


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                ("r3", ctypes.c_ushort), ("valor", ctypes.c_void_p), ("extra", ctypes.c_void_p)]


VT_LPWSTR = 31
FMTID_APP = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"
PKEY_RELAUNCH_COMMAND, PKEY_RELAUNCH_ICON, PKEY_RELAUNCH_NOME, PKEY_ID = 2, 3, 4, 5
IID_IPropertyStore = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
CLSID_ShellLink = "00021401-0000-0000-C000-000000000046"
IID_IShellLinkW = "000214F9-0000-0000-C000-000000000046"
IID_IPersistFile = "0000010B-0000-0000-C000-000000000046"


def _metodo(obj: ctypes.c_void_p, indice: int, *tipos):
    """Pega o método número `indice` de uma interface COM."""
    tabela = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototipo = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *tipos)
    funcao = prototipo(tabela[indice])
    return lambda *args: funcao(obj, *args)


def _consultar(obj: ctypes.c_void_p, iid: str) -> ctypes.c_void_p:
    novo = ctypes.c_void_p()
    _metodo(obj, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(GUID(iid)),
                                                                            ctypes.byref(novo))
    return novo


def _gravar_propriedades(loja: ctypes.c_void_p, valores: list[tuple[int, str]]) -> None:
    set_value = _metodo(loja, 6, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))
    guardados = []
    for pid, texto in valores:
        buffer = ctypes.create_unicode_buffer(texto)
        guardados.append(buffer)
        chave = PROPERTYKEY(GUID(FMTID_APP), pid)
        valor = PROPVARIANT(vt=VT_LPWSTR, valor=ctypes.cast(buffer, ctypes.c_void_p))
        set_value(ctypes.byref(chave), ctypes.byref(valor))
    _metodo(loja, 7)()  # Commit


# ---------- atalhos ----------

def _pasta_especial(codigo: int) -> Path:
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, codigo, None, 0, buffer)
    return Path(buffer.value)


def _criar_atalho(arquivo: Path) -> None:
    link = ctypes.c_void_p()
    ctypes.windll.ole32.CoCreateInstance(ctypes.byref(GUID(CLSID_ShellLink)), None, 1,
                                         ctypes.byref(GUID(IID_IShellLinkW)), ctypes.byref(link))
    if not link:
        raise OSError("não consegui criar o atalho")
    texto = ctypes.c_wchar_p
    _metodo(link, 20, texto)(str(pythonw()))                      # SetPath
    _metodo(link, 11, texto)(f'"{ENTRADA}"')                      # SetArguments
    _metodo(link, 9, texto)(str(RAIZ))                            # SetWorkingDirectory
    _metodo(link, 7, texto)("Lastro - controle financeiro")      # SetDescription
    _metodo(link, 17, texto, ctypes.c_int)(str(ICONE), 0)          # SetIconLocation
    _gravar_propriedades(_consultar(link, IID_IPropertyStore), [(PKEY_ID, ID_APP)])
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    _metodo(_consultar(link, IID_IPersistFile), 6, texto, wintypes.BOOL)(str(arquivo), True)  # Save


def criar_atalhos() -> None:
    """Cria os atalhos uma vez; refaz só se a pasta do Lastro mudou de lugar."""
    from lastro.config import pasta_dados

    marca = pasta_dados() / "atalhos.txt"
    if marca.exists() and marca.read_text(encoding="utf-8") == str(RAIZ):
        return
    _criar_atalho(_pasta_especial(0x0002) / "Lastro.lnk")   # menu Iniciar > Programas
    _criar_atalho(_pasta_especial(0x0010) / "Lastro.lnk")   # Área de Trabalho
    marca.write_text(str(RAIZ), encoding="utf-8")
    logging.info("atalhos do Lastro criados")


# ---------- janela na barra de tarefas ----------

def _achar_janela(segundos: float = 90) -> int | None:
    user32 = ctypes.windll.user32
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        achadas: list[tuple[int, str]] = []

        def olhar(hwnd, _):
            titulo = ctypes.create_unicode_buffer(256)
            classe = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, titulo, 256)
            if titulo.value == TITULO and user32.IsWindowVisible(hwnd):
                user32.GetClassNameW(hwnd, classe, 256)
                achadas.append((hwnd, classe.value))
            return True

        user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(olhar), 0)
        for hwnd, classe in achadas:
            if "FLUTTER" in classe.upper():
                return hwnd
        if achadas:
            logging.info("janelas 'Lastro' vistas: %s", [c for _, c in achadas])
        time.sleep(0.5)
    return None


def marcar_janela() -> None:
    hwnd = _achar_janela()
    if not hwnd:
        logging.warning("não achei a janela do Lastro para ajustar a barra de tarefas")
        return
    loja = ctypes.c_void_p()
    ctypes.windll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(GUID(IID_IPropertyStore)),
                                                      ctypes.byref(loja))
    _gravar_propriedades(loja, [
        (PKEY_RELAUNCH_COMMAND, f'"{pythonw()}" "{ENTRADA}"'),
        (PKEY_RELAUNCH_NOME, "Lastro"),
        (PKEY_RELAUNCH_ICON, f"{ICONE},0"),
        (PKEY_ID, ID_APP),  # por último: a barra de tarefas relê tudo quando o ID muda
    ])
    logging.info("janela do Lastro ligada ao atalho da barra de tarefas")


def main() -> None:
    from lastro.config import pasta_dados

    logging.basicConfig(filename=pasta_dados() / "lastro.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s [windows] %(message)s", encoding="utf-8")
    ctypes.windll.ole32.CoInitialize(None)
    for passo in (marcar_janela, criar_atalhos):
        try:
            passo()
        except Exception:
            logging.exception("falhou: %s", passo.__name__)


if __name__ == "__main__":
    main()
