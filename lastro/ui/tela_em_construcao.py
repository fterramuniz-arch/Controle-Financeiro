import flet as ft

from lastro.ui import tema as t


class TelaEmConstrucao:
    def __init__(self, app, nome: str, nome_icone: str, passo: int, texto: str):
        self.app, self.nome, self.nome_icone, self.passo, self.texto = app, nome, nome_icone, passo, texto

    def montar(self) -> ft.Control:
        p = self.app.p
        return t.vazio(p, self.nome_icone, f"{self.nome} chega no passo {self.passo}", self.texto,
                       t.pilula("Em construção", t.AZUL))
