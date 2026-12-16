"""Painel. Por enquanto mostra o andamento da construção e o que já dá para usar."""

import flet as ft

from lastro import cartoes, contas
from lastro import lancamentos as lanc
from lastro.datas import mes_atual
from lastro.dinheiro import brl
from lastro.ui import tema as t

PASSOS = [
    ("Esqueleto do app, tema claro e escuro", True),
    ("Banco de dados", True),
    ("Contas e Categorias", True),
    ("Lançamentos, transferências e Orçamento", True),
    ("Cartões, Pessoas e importação de faturas", True),
    ("Investimentos", True),
    ("Dívidas e Patrimônio", True),
    ("Painel completo e Análise", False),
]


class TelaPainel:
    def __init__(self, app):
        self.app = app

    def termometro(self, titulo: str, etiqueta: str, cores: list[str], tot: lanc.TotaisMes, nota: str) -> ft.Container:
        saldo = tot.balanco_planejado
        pct = tot.percentual_efetivado
        return ft.Container(
            expand=True, padding=24, border_radius=30, height=210, ink=True,
            on_click=lambda e: self.app.ir("lancamentos"),
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT, colors=cores),
            content=ft.Column([
                ft.Row([t.selo_icone("THERMOSTAT_ROUNDED", "#ffffff", 32, 11),
                        ft.Text(titulo, color="#ffffff", weight=ft.FontWeight.W_700, size=15),
                        t.pilula(etiqueta, "#ffffff", tamanho=11)], spacing=10),
                ft.Text(("Sobram " if saldo >= 0 else "Faltam ") + brl(abs(saldo)), size=34,
                        weight=ft.FontWeight.W_800, color="#ffffff"),
                ft.Text(f"Planejado: entra {brl(tot.receitas_previstas)} · sai {brl(tot.despesas_previstas)}"
                        + (f" · {nota}" if nota else ""), color=t.alfa("#ffffff", 0.8), size=12.5),
                ft.Container(ft.Row([
                    ft.Container(bgcolor="#34d399", expand=max(int(pct * 1000), 1), border_radius=999),
                    ft.Container(expand=max(int((1 - pct) * 1000), 1)),
                ], spacing=0), height=12, bgcolor=t.alfa("#ffffff", 0.2), border_radius=999, padding=2),
                ft.Text(f"{round(pct * 100)}% efetivado · {tot.a_efetivar} a efetivar", color=t.alfa("#ffffff", 0.85),
                        size=12.5),
            ], spacing=8),
        )

    def montar(self) -> ft.Control:
        app, p = self.app, self.app.p
        r = contas.resumo(app.con)
        qtd_contas = len(contas.listar(app.con))
        feitos = sum(1 for _, ok in PASSOS if ok)
        tot = lanc.totais(cartoes.itens_do_mes_com_cartoes(app.con, mes_atual()))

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
        ], spacing=10), expand=True, height=210)

        return ft.Column([
            ft.Row([self.termometro("Saldo do mês", "juros recebidos", [t.AZUL_MARINHO, t.AZUL_MARINHO_2], tot,
                                    ""),
                    self.termometro("Saldo do mês", "juros contratados", ["#0f1d3d", "#1d4b85"], tot, ""),
                    saldo_card], spacing=20),
            t.card(p, ft.Column([
                t.titulo_card(p, "CONSTRUCTION_ROUNDED", t.AMARELO, "Construção do Lastro",
                              t.pilula(f"{feitos + 1} de {len(PASSOS) + 1} passos", t.AZUL)),
                ft.ProgressBar(value=(feitos + 1) / (len(PASSOS) + 1), bgcolor=p.suave, color=t.VERDE,
                               border_radius=999, bar_height=12),
                ft.Text("O Painel completo, com balanço do mês, investimentos, faturas, saúde financeira e "
                        "saldo por mês, fica pronto no último passo. Contas, categorias, lançamentos, orçamento, "
                        "cartões, pessoas, importação, investimentos, dívidas e patrimônio já funcionam.", color=p.texto_2, size=13.5),
                ft.Column(linhas, spacing=6),
            ], spacing=14)),
        ], spacing=20)
