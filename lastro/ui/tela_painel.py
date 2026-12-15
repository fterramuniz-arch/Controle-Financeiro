"""Painel. Por enquanto mostra o andamento da construção e o que já dá para usar."""

import flet as ft

from lastro import contas
from lastro.dinheiro import brl
from lastro.ui import tema as t

PASSOS = [
    ("Esqueleto do app, tema claro e escuro", True),
    ("Banco de dados", True),
    ("Contas e Categorias", True),
    ("Lançamentos, transferências e Orçamento", False),
    ("Cartões, Pessoas e importação de faturas", False),
    ("Investimentos", False),
    ("Dívidas e Patrimônio", False),
    ("Painel completo e Análise", False),
]


class TelaPainel:
    def __init__(self, app):
        self.app = app

    def termometro(self, titulo: str, etiqueta: str, cores: list[str]) -> ft.Container:
        return ft.Container(
            expand=True, padding=24, border_radius=30, height=200,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT, colors=cores),
            content=ft.Column([
                ft.Row([t.selo_icone("THERMOSTAT_ROUNDED", "#ffffff", 32, 11),
                        ft.Text(titulo, color="#ffffff", weight=ft.FontWeight.W_700, size=15),
                        t.pilula(etiqueta, "#ffffff", tamanho=11)], spacing=10),
                ft.Text("R$ 0,00", size=36, weight=ft.FontWeight.W_800, color="#ffffff"),
                ft.Text("Aparece quando os lançamentos chegarem (passo 5).", color=t.alfa("#ffffff", 0.8), size=13),
            ], spacing=10),
        )

    def montar(self) -> ft.Control:
        app, p = self.app, self.app.p
        r = contas.resumo(app.con)
        qtd_contas = len(contas.listar(app.con))
        feitos = sum(1 for _, ok in PASSOS if ok)

        linhas = []
        for i, (nome, ok) in enumerate(PASSOS, start=1):
            linhas.append(ft.Container(
                ft.Row([
                    ft.Container(ft.Icon(ft.Icons.CHECK_ROUNDED if ok else ft.Icons.SCHEDULE_ROUNDED,
                                         color="#ffffff", size=16),
                                 width=28, height=28, border_radius=999, alignment=ft.Alignment.CENTER,
                                 bgcolor=t.VERDE if ok else p.texto_3),
                    ft.Text(f"Passo {i + 1}: {nome}", color=p.texto if ok else p.texto_2,
                            weight=ft.FontWeight.W_600 if ok else ft.FontWeight.W_500),
                ], spacing=12),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=12, vertical=8)))

        saldo_card = t.card(p, ft.Column([
            t.titulo_card(p, "ACCOUNT_BALANCE_ROUNDED", "#34d399", "Saldo nas contas hoje",
                          ft.TextButton("Contas", on_click=lambda e: app.ir("contas"))),
            ft.Text(brl(r["total"]), size=32, weight=ft.FontWeight.W_800, color=p.texto),
            ft.Text(f"{qtd_contas} conta(s) cadastrada(s)" if qtd_contas else "Nenhuma conta cadastrada ainda.",
                    color=p.texto_2, size=13),
        ], spacing=10), expand=True, height=200)

        return ft.Column([
            ft.Row([self.termometro("Saldo do mês", "juros recebidos", [t.AZUL_MARINHO, t.AZUL_MARINHO_2]),
                    self.termometro("Saldo do mês", "juros contratados", ["#0f1d3d", "#1d4b85"]),
                    saldo_card], spacing=20),
            t.card(p, ft.Column([
                t.titulo_card(p, "CONSTRUCTION_ROUNDED", t.AMARELO, "Construção do Lastro",
                              t.pilula(f"{feitos + 1} de {len(PASSOS) + 1} passos", t.AZUL)),
                ft.ProgressBar(value=(feitos + 1) / (len(PASSOS) + 1), bgcolor=p.suave, color=t.VERDE,
                               border_radius=999, bar_height=12),
                ft.Text("O Painel completo, com balanço do mês, investimentos, faturas, saúde financeira e "
                        "saldo por mês, fica pronto no último passo. Enquanto isso, já dá para cadastrar "
                        "suas contas e revisar as categorias.", color=p.texto_2, size=13.5),
                ft.Column(linhas, spacing=6),
            ], spacing=14)),
        ], spacing=20)
