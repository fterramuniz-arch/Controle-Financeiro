"""Tela Análise: o app conversando sobre o mês (veredito, frases principais, ritmo, alertas, elogios, comparações)."""

import flet as ft

from lastro import analise as an
from lastro.datas import br, mes_atual, mes_extenso
from lastro.dinheiro import brl
from lastro.ui import tema as t
from lastro.ui.tela_lancamentos import seletor_mes

CORES = {"verde": (t.VERDE, "#0d9488"), "amarelo": (t.AMARELO, "#ea580c"), "vermelho": (t.VERMELHO, "#be123c")}
COR_FRASE = {"bom": t.VERDE, "ruim": t.VERMELHO, "info": t.AZUL}


class TelaAnalise:
    mes = mes_atual()

    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p, cls = self.app, self.app.p, TelaAnalise
        a = an.analisar(app.con, cls.mes)
        titulo = f"Relatório de {mes_extenso(a.mes).lower()}" if a.fechado else "Análise do mês"
        topo = ft.Row([
            ft.Column([ft.Text(titulo, size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("O que os seus números dizem, em poucas palavras.", color=p.texto_2, size=13.5)],
                      spacing=2),
            seletor_mes(app, cls.mes, self.trocar_mes),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        return ft.Column([
            topo,
            ft.Row([self.card_veredito(a), self.card_ritmo(a)], spacing=20,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([self.card_lista("Alertas", "NOTIFICATIONS_ACTIVE_ROUNDED", t.VERMELHO, a.alertas,
                                    "Nenhum alerta. Tudo sob controle."),
                    self.card_lista("Elogios", "EMOJI_EVENTS_ROUNDED", t.VERDE, a.elogios,
                                    "Ainda sem elogios neste mês.")], spacing=20,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            self.card_comparacoes(a),
            ft.Row([self.card_categorias(a), self.card_maiores(a)], spacing=20,
                   vertical_alignment=ft.CrossAxisAlignment.START),
        ], spacing=20)

    def trocar_mes(self, m: str) -> None:
        TelaAnalise.mes = m
        self.app.recarregar()

    # ------------------------------------------------------------ cards
    def card_veredito(self, a: an.Analise) -> ft.Control:
        c1, c2 = CORES[a.cor]
        frases = [ft.Row([ft.Container(ft.Icon(t.icone(f.icone), size=16, color="#ffffff"), width=30, height=30,
                                       border_radius=999, bgcolor=t.alfa("#ffffff", 0.18),
                                       alignment=ft.Alignment.CENTER),
                          ft.Text(f.texto, size=14, color="#ffffff", weight=ft.FontWeight.W_600, expand=True)],
                         spacing=10) for f in a.principais]
        if not frases:
            frases = [ft.Text("Lance receitas e despesas do mês para a análise começar a falar.", size=14,
                              color="#ffffff")]
        return ft.Container(ft.Column([
            ft.Row([ft.Container(ft.Text(a.nota, size=24, weight=ft.FontWeight.W_800, color=c2), width=56, height=56,
                                 border_radius=999, bgcolor="#ffffff", alignment=ft.Alignment.CENTER),
                    ft.Column([ft.Text(a.veredito, size=28, weight=ft.FontWeight.W_800, color="#ffffff"),
                               ft.Text(f"Veredito de {mes_extenso(a.mes).lower()} · nota da saúde financeira",
                                       size=12.5, color=t.alfa("#ffffff", 0.85))], spacing=0)], spacing=14),
            ft.Container(height=4),
            *frases], spacing=10),
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT, colors=[c1, c2]),
            border_radius=30, padding=26, expand=True, height=270)

    def card_ritmo(self, a: an.Analise) -> ft.Control:
        p = self.app.p
        r = a.ritmo
        pm = r.pct_mes
        pg = min(1.2, r.pct_gasto) if r.pct_gasto is not None else 0

        def barra(frac, cor, rotulo):
            frac = max(0, min(1, frac))
            return ft.Column([
                ft.Text(rotulo, size=12, color=p.texto_2),
                ft.Container(ft.Row([ft.Container(bgcolor=cor, expand=max(int(frac * 1000), 1), border_radius=999),
                                     ft.Container(expand=max(int((1 - frac) * 1000), 1))], spacing=0),
                             height=12, bgcolor=p.suave, border_radius=999)], spacing=4)
        base = "do seu mês típico (média de 3 meses)" if r.base == "historico" else "do que está planejado para o mês"
        cor_g = {"acima": t.VERMELHO, "abaixo": t.VERDE}.get(r.situacao, t.AZUL)
        if r.situacao == "acima":
            frase = "Você está gastando mais rápido que o normal."
        elif r.situacao == "abaixo":
            frase = "Você está gastando mais devagar que o normal."
        elif r.situacao == "no ritmo":
            frase = "Gastos no ritmo normal."
        else:
            frase = "Ainda sem meses anteriores para comparar o ritmo."
        return t.card(p, ft.Column([
            t.titulo_card(p, "SPEED_ROUNDED", cor_g, "Ritmo do mês"),
            ft.Text(f"Dia {r.dia} de {r.dias}", size=24, weight=ft.FontWeight.W_800, color=p.texto),
            barra(pm, "#94a3b8", f"{pm * 100:.0f}% do mês passou"),
            barra(pg, cor_g, f"já saiu {brl(r.gasto)}: {(r.pct_gasto or 0) * 100:.0f}% {base}"),
            ft.Text(frase, size=13, color=p.texto, weight=ft.FontWeight.W_600)], spacing=10),
            padding=22, width=440, height=270)

    def card_lista(self, titulo, icone, cor, frases: list[an.Frase], vazio: str) -> ft.Control:
        p = self.app.p
        linhas: list[ft.Control] = []
        for f in frases[:8]:
            c = COR_FRASE.get(f.tipo, t.AZUL)
            linhas.append(ft.Container(ft.Row([
                ft.Container(ft.Icon(t.icone(f.icone), size=16, color=c), width=32, height=32, border_radius=999,
                             bgcolor=t.alfa(c, 0.14), alignment=ft.Alignment.CENTER),
                ft.Text(f.texto, size=13, color=p.texto, expand=True)], spacing=10),
                bgcolor=p.suave, border_radius=18, padding=ft.Padding.symmetric(horizontal=10, vertical=8)))
        if not linhas:
            linhas.append(ft.Text(vazio, size=13, color=p.texto_2))
        extra = t.pilula(str(len(frases)), cor, solida=True, tamanho=11) if frases else None
        return t.card(p, ft.Column([t.titulo_card(p, icone, cor, titulo, extra)] + linhas, spacing=8), padding=22,
                      expand=True)

    def card_comparacoes(self, a: an.Analise) -> ft.Control:
        p = self.app.p
        w = 200
        base = a.comparacoes[0]

        def cel(v, ref=None, inverter=False):
            if v is None:
                return ft.Text("—", size=13, color=p.texto_3, width=w, text_align=ft.TextAlign.RIGHT)
            itens = [ft.Text(brl(v), size=13, weight=ft.FontWeight.W_700, color=p.texto)]
            if ref is not None and v != ref and v and ref is not None and abs((ref - v) / abs(v)) <= 3:
                dif = (ref - v) / abs(v) * 100
                bom = dif < 0 if inverter else dif > 0
                itens.append(ft.Text(f"{'+' if dif > 0 else ''}{dif:.0f}%".replace("-", "−"), size=11,
                                     color=p.positivo if bom else p.negativo))
            return ft.Container(ft.Column(itens, spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END), width=w)
        cab = ft.Container(ft.Row([ft.Text("", width=280)] + [
            ft.Text(x, size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=w, text_align=ft.TextAlign.RIGHT)
            for x in ("Entradas", "Saídas", "Balanço")], spacing=10), padding=ft.Padding.symmetric(horizontal=14))
        linhas: list[ft.Control] = [cab]
        for i, c in enumerate(a.comparacoes):
            ref = base if i else None
            linhas.append(ft.Container(ft.Row([
                ft.Text(c.rotulo, size=13, weight=ft.FontWeight.W_700 if not i else ft.FontWeight.W_500,
                        color=p.texto, width=280),
                cel(c.receitas, ref.receitas if ref else None),
                cel(c.saidas, ref.saidas if ref else None, inverter=True),
                cel(c.balanco, ref.balanco if ref else None)], spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER),
                bgcolor=t.alfa(t.AZUL, 0.08) if not i else p.suave, border_radius=999,
                padding=ft.Padding.symmetric(horizontal=14, vertical=8)))
        return t.card(p, ft.Column([
            t.titulo_card(p, "COMPARE_ARROWS_ROUNDED", t.AZUL, "Comparações",
                          ft.Text("% = como este mês está em relação a cada um", size=11.5, color=p.texto_3))]
            + linhas, spacing=7), padding=22)

    def card_categorias(self, a: an.Analise) -> ft.Control:
        p = self.app.p
        lista = [c for c in a.categorias if c.atual or c.media][:8]
        maior = max([max(c.atual, c.media) for c in lista] + [1])
        linhas: list[ft.Control] = []
        for c in lista:
            dif = c.diferenca
            cor_dif = p.negativo if dif > 0 else (p.positivo if dif < 0 else p.texto_2)
            linhas.append(ft.Row([
                t.selo_icone(c.icone, c.cor, 32, 10),
                ft.Column([
                    ft.Row([ft.Text(c.nome, size=13, weight=ft.FontWeight.W_700, color=p.texto, expand=True),
                            ft.Text(brl(c.atual), size=13, weight=ft.FontWeight.W_700, color=p.texto),
                            ft.Text((f"+{brl(dif)}" if dif > 0 else (f"−{brl(-dif)}" if dif < 0 else "=")),
                                    size=12, color=cor_dif, width=110, text_align=ft.TextAlign.RIGHT)]),
                    ft.Stack([
                        ft.Container(height=8, bgcolor=p.suave, border_radius=999),
                        ft.Row([ft.Container(height=8, bgcolor=c.cor, border_radius=999,
                                             expand=max(1, round(1000 * c.atual / maior))),
                                ft.Container(height=8, expand=max(1, 1000 - round(1000 * c.atual / maior)))],
                               spacing=0)], height=8),
                    ft.Text(f"média de 3 meses: {brl(c.media)}", size=11, color=p.texto_3)], spacing=3,
                    expand=True)], spacing=10))
        if not linhas:
            linhas.append(ft.Text("Sem gastos com categoria neste mês.", size=13, color=p.texto_2))
        return t.card(p, ft.Column([t.titulo_card(p, "CATEGORY_ROUNDED", t.AMARELO,
                                                  "Categorias: este mês × média")] + linhas, spacing=12),
                      padding=22, expand=True)

    def card_maiores(self, a: an.Analise) -> ft.Control:
        p = self.app.p
        linhas: list[ft.Control] = []
        for i, (desc, valor, data) in enumerate(a.maiores, start=1):
            linhas.append(ft.Container(ft.Row([
                ft.Text(f"{i}º", size=13, weight=ft.FontWeight.W_800, color=p.texto_3, width=26),
                ft.Column([ft.Text(desc, size=13, weight=ft.FontWeight.W_700, color=p.texto, max_lines=1),
                           ft.Text(br(data), size=11.5, color=p.texto_2)], spacing=0, expand=True),
                ft.Text(brl(valor), size=13.5, weight=ft.FontWeight.W_800, color=p.negativo)], spacing=8),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=14, vertical=8)))
        if not linhas:
            linhas.append(ft.Text("Nenhum gasto neste mês.", size=13, color=p.texto_2))
        return t.card(p, ft.Column([t.titulo_card(p, "LOCAL_FIRE_DEPARTMENT_ROUNDED", t.VERMELHO, "Maiores gastos")]
                                   + linhas, spacing=8), padding=22, width=440)
