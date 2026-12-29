"""Cores e peças visuais do Lastro (tema claro e escuro)."""

from dataclasses import dataclass

import flet as ft

from lastro.datas import com_barras

AZUL_MARINHO = "#0b1530"
AZUL_MARINHO_2 = "#163a6b"
AZUL = "#2563eb"
VERDE = "#10b981"
VERMELHO = "#f43f5e"
AMARELO = "#f59e0b"

CORES_ESCOLHA = ["#2563eb", "#0ea5e9", "#14b8a6", "#10b981", "#84cc16", "#f59e0b",
                 "#f97316", "#f43f5e", "#ec4899", "#a855f7", "#8b5cf6", "#64748b"]


@dataclass(frozen=True)
class Paleta:
    escuro: bool
    fundo: str
    fundo_2: str
    card: str
    suave: str
    linha: str
    texto: str
    texto_2: str
    texto_3: str
    positivo: str
    negativo: str
    menu: tuple[str, str]


CLARA = Paleta(False, "#f1f4fa", "#e9eefb", "#ffffff", "#f4f6fb", "#e8ecf4", "#121a33", "#5f6b85", "#9aa4ba",
               "#059669", "#e11d48", (AZUL_MARINHO, AZUL_MARINHO_2))
ESCURA = Paleta(True, "#0e1220", "#111a2e", "#1a2134", "#232b40", "#2a3349", "#eef2ff", "#a5b0c8", "#6b7690",
                "#34d399", "#fb7185", (AZUL_MARINHO, "#13305a"))


def alfa(cor: str, opacidade: float) -> str:
    return ft.Colors.with_opacity(opacidade, cor)


def icone(nome: str) -> ft.IconData:
    return getattr(ft.Icons, nome, ft.Icons.LABEL_ROUNDED)


def selo_icone(nome: str, cor: str, tamanho: int = 36, raio: int = 12, solido: bool = False) -> ft.Container:
    """Ícone dentro de um quadradinho arredondado colorido."""
    return ft.Container(
        width=tamanho, height=tamanho, border_radius=raio,
        bgcolor=cor if solido else alfa(cor, 0.18),
        alignment=ft.Alignment.CENTER,
        content=ft.Icon(icone(nome), color="#ffffff" if solido else cor, size=tamanho * 0.52),
    )


def card(p: Paleta, conteudo: ft.Control, padding: int = 22, raio: int = 28, **kw) -> ft.Container:
    return ft.Container(
        content=conteudo, padding=padding, border_radius=raio, bgcolor=p.card,
        border=ft.Border.all(1, alfa("#ffffff", 0.05) if p.escuro else alfa("#0b1530", 0.04)),
        shadow=None if p.escuro else ft.BoxShadow(blur_radius=36, spread_radius=-6,
                                                  color=alfa("#1e3a8a", 0.10), offset=ft.Offset(0, 10)),
        **kw,
    )


def titulo_card(p: Paleta, nome_icone: str, cor: str, texto: str, direita: ft.Control | None = None) -> ft.Row:
    itens: list[ft.Control] = [selo_icone(nome_icone, cor, 32, 11),
                               ft.Text(texto, size=15, weight=ft.FontWeight.W_700, color=p.texto)]
    linha = ft.Row(itens, spacing=10)
    return ft.Row([linha, direita] if direita else [linha],
                  alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                  vertical_alignment=ft.CrossAxisAlignment.CENTER)


def pilula(texto: str, cor: str, solida: bool = False, tamanho: int = 12) -> ft.Container:
    return ft.Container(
        content=ft.Text(texto, size=tamanho, weight=ft.FontWeight.W_700, color="#ffffff" if solida else cor),
        bgcolor=cor if solida else alfa(cor, 0.14),
        padding=ft.Padding.symmetric(horizontal=12, vertical=5), border_radius=999,
    )


def botao_primario(texto: str, ao_clicar, nome_icone: str = "ADD_ROUNDED", cor: str = AZUL) -> ft.Container:
    return ft.Container(
        content=ft.Row([ft.Icon(icone(nome_icone), color="#ffffff", size=20),
                        ft.Text(texto, color="#ffffff", weight=ft.FontWeight.W_700, size=14)],
                       spacing=8, tight=True),
        bgcolor=cor, border_radius=999, padding=ft.Padding.symmetric(horizontal=20, vertical=12),
        on_click=ao_clicar, ink=True,
        shadow=ft.BoxShadow(blur_radius=20, spread_radius=-4, color=alfa(cor, 0.45), offset=ft.Offset(0, 6)),
    )


def botao_secundario(p: Paleta, texto: str, ao_clicar, nome_icone: str | None = None) -> ft.Container:
    itens: list[ft.Control] = []
    if nome_icone:
        itens.append(ft.Icon(icone(nome_icone), color=p.texto_2, size=18))
    itens.append(ft.Text(texto, color=p.texto, weight=ft.FontWeight.W_600, size=13.5))
    return ft.Container(content=ft.Row(itens, spacing=6, tight=True), bgcolor=p.suave, border_radius=999,
                        padding=ft.Padding.symmetric(horizontal=16, vertical=10), on_click=ao_clicar, ink=True)


def campo(p: Paleta, rotulo: str, valor: str = "", dica: str = "", **kw) -> ft.TextField:
    opcoes = dict(border_radius=16, filled=True, fill_color=p.suave, border_color=ft.Colors.TRANSPARENT,
                  focused_border_color=AZUL, focused_border_width=2, text_size=14, color=p.texto,
                  label_style=ft.TextStyle(color=p.texto_2))
    opcoes.update(kw)
    return ft.TextField(label=rotulo, value=valor, hint_text=dica, **opcoes)


def campo_data(p: Paleta, rotulo: str, valor: str = "", dica: str = "dd/mm/aaaa", so_mes: bool = False,
               ao_mudar=None, **kw) -> ft.TextField:
    """Campo de data que coloca as barras sozinho: basta digitar os números."""
    antes = {"v": valor}

    def mudou(e):
        novo = com_barras(c.value or "", antes["v"], so_mes)
        antes["v"] = novo
        if novo != c.value:
            c.value = novo
            c.selection = ft.TextSelection(base_offset=len(novo), extent_offset=len(novo))
            c.update()
        if ao_mudar:
            ao_mudar(e)

    c = campo(p, rotulo, valor, dica, on_change=mudou, **kw)
    return c


def seletor_cor(p: Paleta, atual: str, ao_mudar) -> ft.Row:
    """Bolinhas de cor para escolher."""
    linha = ft.Row(spacing=8, wrap=True)

    def montar(selecionada: str):
        linha.controls = [
            ft.Container(
                width=30, height=30, border_radius=999, bgcolor=c,
                border=ft.Border.all(3, p.texto) if c == selecionada else None,
                on_click=lambda e, c=c: (montar(c), ao_mudar(c), linha.update()),
            )
            for c in CORES_ESCOLHA
        ]

    montar(atual)
    return linha


def aviso(page: ft.Page, texto: str, erro: bool = False) -> None:
    page.show_dialog(ft.SnackBar(
        content=ft.Text(texto, color="#ffffff", weight=ft.FontWeight.W_600),
        bgcolor=VERMELHO if erro else AZUL_MARINHO, behavior=ft.SnackBarBehavior.FLOATING,
        shape=ft.RoundedRectangleBorder(radius=16), width=460,
    ))


def dialogo(p: Paleta, titulo: str, conteudo: ft.Control, acoes: list[ft.Control], largura: int = 520) -> ft.AlertDialog:
    return ft.AlertDialog(
        modal=True, bgcolor=p.card, shape=ft.RoundedRectangleBorder(radius=28),
        title=ft.Text(titulo, size=20, weight=ft.FontWeight.W_800, color=p.texto),
        content=ft.Container(conteudo, width=largura),
        actions=acoes, actions_alignment=ft.MainAxisAlignment.END,
    )


def vazio(p: Paleta, nome_icone: str, titulo: str, texto: str, acao: ft.Control | None = None) -> ft.Container:
    itens: list[ft.Control] = [
        selo_icone(nome_icone, AZUL, 64, 22),
        ft.Text(titulo, size=18, weight=ft.FontWeight.W_800, color=p.texto),
        ft.Text(texto, size=14, color=p.texto_2, text_align=ft.TextAlign.CENTER),
    ]
    if acao:
        itens.append(ft.Container(acao, margin=ft.Margin.only(top=8)))
    return card(p, ft.Column(itens, horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=10),
                padding=40)
