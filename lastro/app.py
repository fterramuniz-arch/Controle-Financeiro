"""Janela principal: menu lateral, cabeçalho e troca de telas."""

import logging
import os
import sys
import traceback
from pathlib import Path

import flet as ft

from lastro import VERSAO
from lastro.banco import conectar, gravar_config, ler_config
from lastro.config import pasta_dados
from lastro.datas import hoje_extenso, saudacao
from lastro.ui import tema as t
from lastro.ui.tela_cartoes import TelaCartoes
from lastro.ui.tela_categorias import TelaCategorias
from lastro.ui.tela_configuracoes import TelaConfiguracoes
from lastro.ui.tela_contas import TelaContas
from lastro.ui.tela_importar import TelaImportar
from lastro.ui.tela_investimentos import TelaInvestimentos
from lastro.ui.tela_dividas import TelaDividas
from lastro.ui.tela_analise import TelaAnalise
from lastro.ui.tela_patrimonio import TelaPatrimonio
from lastro.ui import formularios
from lastro.ui.tela_em_construcao import TelaEmConstrucao
from lastro.ui.tela_lancamentos import TelaLancamentos
from lastro.ui.tela_fluxo import TelaBalanco, TelaDespesas, TelaReceitas
from lastro.ui.tela_orcamento import TelaOrcamento
from lastro.ui.tela_painel import TelaPainel

PASTA_ASSETS = Path(__file__).resolve().parent.parent / "assets"

# (chave, nome, ícone, cor do ícone, grupo)
MENU = [
    ("painel", "Painel", "SPACE_DASHBOARD_ROUNDED", "#60a5fa", 0),
    ("analise", "Análise", "AUTO_AWESOME_ROUNDED", "#f472b6", 0),
    ("lancamentos", "Lançamentos", "RECEIPT_LONG_ROUNDED", "#38bdf8", 0),
    ("despesas", "Despesas", "ARROW_CIRCLE_DOWN_ROUNDED", "#fb7185", 0),
    ("receitas", "Receitas", "ARROW_CIRCLE_UP_ROUNDED", "#34d399", 0),
    ("balanco", "Balanço", "SHOW_CHART_ROUNDED", "#93c5fd", 0),
    ("contas", "Contas", "ACCOUNT_BALANCE_ROUNDED", "#34d399", 0),
    ("cartoes", "Cartões e Pessoas", "CREDIT_CARD_ROUNDED", "#2dd4bf", 0),
    ("orcamento", "Orçamento", "TRACK_CHANGES_ROUNDED", "#fbbf24", 0),
    ("investimentos", "Investimentos", "TRENDING_UP_ROUNDED", "#c084fc", 1),
    ("dividas", "Dívidas", "TRENDING_DOWN_ROUNDED", "#fb923c", 1),
    ("patrimonio", "Patrimônio", "DIAMOND_ROUNDED", "#7dd3fc", 1),
    ("categorias", "Categorias", "SELL_ROUNDED", "#f87171", 2),
    ("importar", "Importar fatura", "UPLOAD_FILE_ROUNDED", "#cbd5e1", 2),
]

EM_CONSTRUCAO = {
}


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        self.con = conectar()
        self.tela = os.environ.get("LASTRO_TELA", "painel")
        self.modo_tema = ler_config(self.con, "tema", "claro")
        self.nome = ler_config(self.con, "nome", "")
        page.title = "Lastro"
        page.window.icon = str(PASTA_ASSETS / "lastro.ico")
        page.padding = 0
        page.spacing = 0
        page.fonts = {"Inter": "fonts/InterVariable.ttf"}
        page.theme = ft.Theme(font_family="Inter", color_scheme_seed=t.AZUL)
        page.dark_theme = ft.Theme(font_family="Inter", color_scheme_seed=t.AZUL)
        page.window.min_width = 1100
        page.window.min_height = 700
        page.window.maximized = True
        page.on_platform_brightness_change = lambda e: self.montar()
        page.on_resize = None
        self._foto_patrimonio()
        from lastro import importar_inicial
        aviso_importacao = importar_inicial.verificar(self.con)
        self.montar()
        if aviso_importacao:
            t.aviso(page, aviso_importacao, erro=aviso_importacao.startswith("Não"))

    def _foto_patrimonio(self) -> None:
        """Foto do patrimônio do mês (início e fim), tirada sempre que o app abre."""
        try:
            from lastro import patrimonio
            patrimonio.registrar_foto(self.con)
        except Exception:
            logging.exception("foto do patrimônio")

    # ----- tema -----
    @property
    def p(self) -> t.Paleta:
        if self.modo_tema == "escuro":
            return t.ESCURA
        if self.modo_tema == "sistema":
            return t.ESCURA if self.page.platform_brightness == ft.Brightness.DARK else t.CLARA
        return t.CLARA

    def mudar_tema(self, modo: str) -> None:
        self.modo_tema = modo
        gravar_config(self.con, "tema", modo)
        self.montar()

    def mudar_nome(self, nome: str) -> None:
        self.nome = nome.strip()
        gravar_config(self.con, "nome", self.nome)
        self.montar()

    # ----- navegação -----
    def ir(self, chave: str) -> None:
        self.tela = chave
        self._rolagem = 0.0
        self.montar()

    def _guardar_rolagem(self, e) -> None:
        self._rolagem = e.pixels or 0.0

    def montar(self) -> None:
        p = self.p
        self.page.theme_mode = ft.ThemeMode.DARK if p.escuro else ft.ThemeMode.LIGHT
        self.page.bgcolor = p.fundo
        self.page.controls.clear()
        self.page.add(ft.Container(
            expand=True, padding=18,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=[p.fundo_2, p.fundo, p.fundo]),
            content=ft.Row([self.menu_lateral(), self.area_principal()], spacing=22,
                           vertical_alignment=ft.CrossAxisAlignment.STRETCH, expand=True),
        ))
        self.page.update()
        # ao redesenhar a mesma tela (ex.: depois de salvar), volta para onde a pessoa estava
        if getattr(self, "_rolagem", 0) > 0 and getattr(self, "_coluna", None) is not None:
            self.page.run_task(self._coluna.scroll_to, offset=self._rolagem, duration=0)

    def menu_lateral(self) -> ft.Container:
        p = self.p
        itens: list[ft.Control] = [
            ft.Container(
                ft.Row([ft.Container(width=42, height=42, border_radius=14, alignment=ft.Alignment.CENTER,
                                     gradient=ft.LinearGradient(colors=["#34d399", "#22d3ee", "#60a5fa"]),
                                     content=ft.Icon(ft.Icons.ANCHOR_ROUNDED, color="#ffffff", size=24)),
                        ft.Text("Lastro", size=23, weight=ft.FontWeight.W_800, color="#ffffff")], spacing=12),
                padding=ft.Padding.only(left=8, bottom=18)),
            ft.Container(
                ft.Row([ft.Icon(ft.Icons.ADD_ROUNDED, color="#ffffff", size=22),
                        ft.Text("Novo lançamento", color="#ffffff", weight=ft.FontWeight.W_700)],
                       alignment=ft.MainAxisAlignment.CENTER, spacing=8),
                height=50, border_radius=999, bgcolor=t.AZUL, ink=True,
                on_click=lambda e: formularios.abrir_menu_novo(self),
                shadow=ft.BoxShadow(blur_radius=22, spread_radius=-4, color=t.alfa(t.AZUL, 0.6),
                                    offset=ft.Offset(0, 8)),
                margin=ft.Margin.only(bottom=18)),
        ]
        grupo = 0
        for chave, nome, nome_icone, cor, g in MENU:
            if g != grupo:
                itens.append(ft.Container(height=1, bgcolor=t.alfa("#ffffff", 0.08),
                                          margin=ft.Margin.symmetric(vertical=8, horizontal=10)))
                grupo = g
            itens.append(self.item_menu(chave, nome, nome_icone, cor))
        itens.append(ft.Container(expand=True))
        itens.append(self.item_menu("configuracoes", "Configurações", "SETTINGS_ROUNDED", "#cbd5e1"))
        return ft.Container(
            width=240, border_radius=32, padding=ft.Padding.symmetric(horizontal=14, vertical=24),
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_CENTER, end=ft.Alignment.BOTTOM_CENTER,
                                       colors=list(p.menu)),
            shadow=None if p.escuro else ft.BoxShadow(blur_radius=40, spread_radius=-8,
                                                      color=t.alfa(t.AZUL_MARINHO, 0.35), offset=ft.Offset(0, 14)),
            content=ft.Column(itens, spacing=4, scroll=ft.ScrollMode.HIDDEN),
        )

    def item_menu(self, chave: str, nome: str, nome_icone: str, cor: str) -> ft.Container:
        ativo = self.tela == chave
        return ft.Container(
            content=ft.Row([t.selo_icone(nome_icone, cor, 32, 11),
                            ft.Text(nome, size=14.5, color="#ffffff" if ativo else "#cdd8ee",
                                    weight=ft.FontWeight.W_700 if ativo else ft.FontWeight.W_500)], spacing=12),
            padding=ft.Padding.symmetric(horizontal=10, vertical=6), border_radius=999,
            bgcolor=t.alfa("#ffffff", 0.12) if ativo else None, ink=True,
            on_click=lambda e: self.ir(chave),
        )

    def cabecalho(self) -> ft.Row:
        p = self.p
        nome = f", {self.nome}" if self.nome else ""

        def opcao(modo, rotulo, nome_icone):
            ativo = self.modo_tema == modo
            return ft.Container(
                ft.Row([ft.Icon(t.icone(nome_icone), size=16, color="#ffffff" if ativo else p.texto_2),
                        ft.Text(rotulo, size=13, weight=ft.FontWeight.W_600,
                                color="#ffffff" if ativo else p.texto_2)], spacing=6, tight=True),
                padding=ft.Padding.symmetric(horizontal=14, vertical=8), border_radius=999,
                bgcolor=t.AZUL_MARINHO_2 if ativo else None, on_click=lambda e: self.mudar_tema(modo), ink=True)

        alternador = ft.Container(
            ft.Row([opcao("claro", "Claro", "LIGHT_MODE_ROUNDED"), opcao("escuro", "Escuro", "DARK_MODE_ROUNDED")],
                   spacing=2, tight=True),
            bgcolor=p.card, border_radius=999, padding=5)
        avatar = ft.Container(
            ft.Text((self.nome[:1] or "L").upper(), color="#ffffff", weight=ft.FontWeight.W_800, size=18),
            width=46, height=46, border_radius=999, alignment=ft.Alignment.CENTER,
            gradient=ft.LinearGradient(colors=["#fbbf24", "#f472b6"]),
            on_click=lambda e: self.ir("configuracoes"), tooltip="Configurações")
        return ft.Row([
            ft.Column([ft.Text(f"{saudacao()}{nome}", size=28, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text(hoje_extenso(), size=14, color=p.texto_2)], spacing=0),
            ft.Row([alternador, avatar], spacing=12),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    def area_principal(self) -> ft.Container:
        p = self.p
        try:
            conteudo = self.criar_tela().montar()
        except Exception:  # mostra o erro na tela em vez de fechar o app
            logging.exception("erro ao montar a tela %s", self.tela)
            conteudo = t.vazio(p, "ERROR_OUTLINE_ROUNDED", "Algo deu errado nesta tela",
                               "Tire um print desta mensagem e mande para o Claude.\n\n"
                               + traceback.format_exc(limit=3))
        # o espaço no fim deixa o último card respirar quando a lista é longa
        self._coluna = ft.Column([self.cabecalho(), conteudo, ft.Container(height=12)], spacing=22,
                                 scroll=ft.ScrollMode.AUTO, expand=True,
                                 on_scroll=self._guardar_rolagem, scroll_interval=50)
        return ft.Container(expand=True, content=self._coluna, padding=ft.Padding.only(top=6, right=6))

    def criar_tela(self):
        if self.tela == "painel":
            return TelaPainel(self)
        if self.tela == "contas":
            return TelaContas(self)
        if self.tela == "cartoes":
            return TelaCartoes(self)
        if self.tela == "categorias":
            return TelaCategorias(self)
        if self.tela == "lancamentos":
            return TelaLancamentos(self)
        if self.tela == "despesas":
            return TelaDespesas(self)
        if self.tela == "receitas":
            return TelaReceitas(self)
        if self.tela == "balanco":
            return TelaBalanco(self)
        if self.tela == "investimentos":
            return TelaInvestimentos(self)
        if self.tela == "analise":
            return TelaAnalise(self)
        if self.tela == "dividas":
            return TelaDividas(self)
        if self.tela == "patrimonio":
            return TelaPatrimonio(self)
        if self.tela == "importar":
            return TelaImportar(self)
        if self.tela == "orcamento":
            return TelaOrcamento(self)
        if self.tela == "configuracoes":
            return TelaConfiguracoes(self)
        nome = next(m[1] for m in MENU if m[0] == self.tela)
        nome_icone = next(m[2] for m in MENU if m[0] == self.tela)
        passo, texto = EM_CONSTRUCAO[self.tela]
        return TelaEmConstrucao(self, nome, nome_icone, passo, texto)

    def recarregar(self) -> None:
        self.montar()


def _erros_sem_derrubar_o_app() -> None:
    """Um erro num botão não pode fechar o app: registra no log e mostra um aviso."""
    from flet.messaging import session as sessao

    def erro(self, mensagem: str) -> None:
        logging.error("erro numa ação: %s", mensagem)
        try:
            t.aviso(self.page, "Algo deu errado nessa ação. Se continuar, abra o modo diagnóstico e mande o print.",
                    erro=True)
        except Exception:  # se nem o aviso funcionar, segue o comportamento padrão do Flet
            sessao.Session._erro_original(self, mensagem)

    if not hasattr(sessao.Session, "_erro_original"):
        sessao.Session._erro_original = sessao.Session.error
        sessao.Session.error = erro


def _configurar_log() -> None:
    logging.basicConfig(filename=pasta_dados() / "lastro.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
    sys.excepthook = lambda *a: logging.error("erro não tratado", exc_info=a)


def iniciar(**kw) -> None:
    _configurar_log()
    _erros_sem_derrubar_o_app()
    logging.info("Lastro %s iniciando", VERSAO)
    if not kw:  # app de computador (não a prévia web): atalhos e barra de tarefas no Windows
        from lastro.windows import abrir_ajudante
        abrir_ajudante()
    ft.run(App, assets_dir=str(PASTA_ASSETS), **kw)
