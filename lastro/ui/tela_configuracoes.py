import flet as ft

from lastro import VERSAO
from lastro.config import caminho_banco
from lastro.ui import tema as t


class TelaConfiguracoes:
    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p = self.app, self.app.p
        nome = t.campo(p, "Seu nome (aparece na saudação)", app.nome, width=360)

        def opcao(modo, rotulo, nome_icone, explicacao):
            ativo = app.modo_tema == modo
            return ft.Container(
                ft.Column([t.selo_icone(nome_icone, t.AZUL, 40, 14, solido=ativo),
                           ft.Text(rotulo, weight=ft.FontWeight.W_700, color=p.texto),
                           ft.Text(explicacao, size=12, color=p.texto_2)], spacing=6),
                width=200, height=150, padding=16, border_radius=22, bgcolor=p.suave,
                border=ft.Border.all(2, t.AZUL if ativo else ft.Colors.TRANSPARENT),
                on_click=lambda e: app.mudar_tema(modo), ink=True)

        return ft.Column([
            ft.Text("Configurações", size=22, weight=ft.FontWeight.W_800, color=p.texto),
            t.card(p, ft.Column([
                t.titulo_card(p, "PALETTE_ROUNDED", "#ec4899", "Aparência"),
                ft.Row([opcao("claro", "Claro", "LIGHT_MODE_ROUNDED", "Fundo claro, sempre."),
                        opcao("escuro", "Escuro", "DARK_MODE_ROUNDED", "Fundo escuro, sempre."),
                        opcao("sistema", "Igual ao Windows", "COMPUTER_ROUNDED",
                              "Segue o tema do Windows, claro ou escuro.")], spacing=14, wrap=True),
            ], spacing=16)),
            t.card(p, ft.Column([
                t.titulo_card(p, "PERSON_ROUNDED", "#f59e0b", "Você"),
                ft.Row([nome, t.botao_primario("Salvar", lambda e: (app.mudar_nome(nome.value or ""),
                                                                      t.aviso(app.page, "Nome salvo.")),
                                               "CHECK_ROUNDED")], spacing=12),
            ], spacing=16)),
            t.card(p, ft.Column([
                t.titulo_card(p, "INFO_ROUNDED", "#0ea5e9", "Sobre"),
                ft.Text(f"Lastro versão {VERSAO}", color=p.texto, weight=ft.FontWeight.W_600),
                ft.Text(f"Seus dados ficam só neste computador, no arquivo:\n{caminho_banco()}",
                        color=p.texto_2, size=13, selectable=True),
            ], spacing=10)),
        ], spacing=20)
