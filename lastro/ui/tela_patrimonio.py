"""Tela Patrimônio: tudo o que você tem menos tudo o que deve, com a evolução mês a mês."""

import logging

import flet as ft

from lastro import patrimonio as pt
from lastro.datas import mes_atual, mes_extenso
from lastro.dinheiro import brl
from lastro.ui import formularios_divida as fd
from lastro.ui import tema as t


class TelaPatrimonio:
    ano: int | None = None

    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p, con, cls = self.app, self.app.p, self.app.con, TelaPatrimonio
        r = pt.retrato(con)
        try:
            pt.registrar_foto(con, r)
        except Exception:  # a foto é um extra: se falhar, a tela continua
            logging.exception("foto do patrimônio")
        topo = ft.Row([
            ft.Column([ft.Text("Patrimônio", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Tudo o que você tem menos tudo o que deve.", color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([t.botao_secundario(p, "Meta", lambda e: fd.abrir_meta(app), "FLAG_ROUNDED"),
                    t.botao_primario("Novo bem", lambda e: fd.abrir_bem(app), cor=t.AZUL)], spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

        var = pt.variacao_mes_anterior(con, r.liquido)
        if var is None or (var == 0 and not con.execute(
                "SELECT 1 FROM patrimonio_fotos WHERE mes < ?", (mes_atual(),)).fetchone()):
            txt_var = "a evolução aparece a partir do próximo mês"
        else:
            txt_var = f"{brl(var, True)} desde o fim do mês passado"
        destaque = ft.Container(ft.Column([
            ft.Row([t.selo_icone("DIAMOND_ROUNDED", "#ffffff", 34, 11),
                    ft.Text("Patrimônio líquido", size=14.5, weight=ft.FontWeight.W_700, color="#ffffff")], spacing=10),
            ft.Text(brl(r.liquido), size=32, weight=ft.FontWeight.W_800, color="#ffffff"),
            ft.Text(txt_var, size=13, color=t.alfa("#ffffff", 0.8)),
            ft.Row([ft.Text(f"Tem {brl(r.total_ativos)}", size=13, color="#ffffff", weight=ft.FontWeight.W_600),
                    ft.Text("·", color=t.alfa("#ffffff", 0.6)),
                    ft.Text(f"Deve {brl(r.total_passivos)}", size=13, color="#ffffff", weight=ft.FontWeight.W_600)],
                   spacing=8)], spacing=6),
            padding=24, border_radius=28, expand=True, height=224,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=[t.AZUL_MARINHO, t.AZUL_MARINHO_2]))
        linha1 = ft.Row([destaque, self.card_meta(r.liquido), self.card_composicao(r)], spacing=16,
                        vertical_alignment=ft.CrossAxisAlignment.START)

        listas = ft.Row([self.card_lista("Você tem", "SAVINGS_ROUNDED", t.VERDE, r.ativos, r.total_ativos),
                         self.card_lista("Você deve", "TRENDING_DOWN_ROUNDED", t.VERMELHO, r.passivos,
                                         r.total_passivos)],
                        spacing=16, vertical_alignment=ft.CrossAxisAlignment.START)
        return ft.Column([topo, linha1, listas, self.card_ano()], spacing=18)

    # ------------------------------------------------------------ cards
    def card_meta(self, liquido: int) -> ft.Control:
        app, p = self.app, self.app.p
        meta = pt.meta(app.con)
        if not meta:
            conteudo = ft.Column([
                t.titulo_card(p, "FLAG_ROUNDED", t.AMARELO, "Meta"),
                ft.Text("Defina quanto quer ter e acompanhe aqui.", size=12.5, color=p.texto_2),
                ft.Container(t.botao_secundario(p, "Definir meta", lambda e: fd.abrir_meta(app), "ADD_ROUNDED"))],
                spacing=10)
        else:
            frac = max(0, min(1, liquido / meta)) if meta else 0
            conteudo = ft.Column([
                t.titulo_card(p, "FLAG_ROUNDED", t.AMARELO, "Meta"),
                ft.Text(brl(meta), size=20, weight=ft.FontWeight.W_800, color=p.texto),
                ft.Row([ft.Container(height=12, bgcolor=t.AMARELO, border_radius=999,
                                     expand=max(1, round(frac * 1000))),
                        ft.Container(height=12, bgcolor=p.suave, border_radius=999,
                                     expand=max(1, 1000 - round(frac * 1000)))], spacing=0),
                ft.Text(f"{frac * 100:.0f}% · faltam {brl(max(0, meta - liquido))}" if frac < 1 else "Meta atingida!",
                        size=12.5, color=p.texto_2)], spacing=8)
        return t.card(p, conteudo, padding=20, width=260, height=224)

    def card_composicao(self, r: pt.Retrato) -> ft.Control:
        p = self.app.p
        grupos = r.ativos + r.passivos
        base = max([abs(g.total) for g in grupos] + [1])
        linhas = []
        for g in grupos:
            negativo = g in r.passivos
            parte = max(1, round(1000 * abs(g.total) / base))
            cor = t.VERMELHO if negativo or g.total < 0 else g.cor
            linhas.append(ft.Row([
                ft.Text(g.nome, size=12.5, color=p.texto_2, width=140, max_lines=1),
                ft.Row([ft.Container(height=10, bgcolor=cor, border_radius=999, expand=parte),
                        ft.Container(height=10, expand=max(1, 1000 - parte))], spacing=0, expand=True),
                ft.Text(("−" if negativo else "") + brl(g.total), size=12.5, color=p.texto, weight=ft.FontWeight.W_700,
                        width=110, text_align=ft.TextAlign.RIGHT)], spacing=8))
        if not linhas:
            linhas.append(ft.Text("Cadastre contas, bens e dívidas para ver a composição.", size=12.5,
                                  color=p.texto_2))
        return t.card(p, ft.Column([t.titulo_card(p, "DONUT_SMALL_ROUNDED", t.AZUL, "Composição")] + linhas,
                                   spacing=7, scroll=ft.ScrollMode.AUTO), padding=20, height=224, expand=True)

    def card_lista(self, titulo, nome_icone, cor, grupos: list[pt.Grupo], total: int) -> ft.Control:
        app, p = self.app, self.app.p
        itens: list[ft.Control] = [t.titulo_card(p, nome_icone, cor, titulo,
                                                 ft.Text(brl(total), size=17, weight=ft.FontWeight.W_800, color=cor))]
        for g in grupos:
            itens.append(ft.Row([ft.Text(g.nome.upper(), size=11.5, weight=ft.FontWeight.W_800, color=p.texto_2),
                                 ft.Text(brl(g.total), size=12, weight=ft.FontWeight.W_700, color=p.texto_2)],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN))
            for l in g.linhas:
                if l.bem_id:
                    clique = lambda e, i=l.bem_id: fd.abrir_bem(app, i)
                elif l.destino:
                    clique = lambda e, d=l.destino: app.ir(d)
                else:
                    clique = None
                itens.append(ft.Container(ft.Row([
                    ft.Row([t.selo_icone(l.icone, l.cor, 34, 11),
                            ft.Column([ft.Text(l.nome, size=13.5, weight=ft.FontWeight.W_700, color=p.texto),
                                       ft.Text(l.detalhe, size=11.5, color=p.texto_2)], spacing=0)],
                           spacing=10, expand=True),
                    ft.Text(brl(l.valor), size=14, weight=ft.FontWeight.W_800, color=p.texto)]),
                    bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=6, right=16, top=6, bottom=6),
                    ink=clique is not None, on_click=clique))
        if not grupos:
            itens.append(ft.Text("Nada por aqui ainda.", size=13, color=p.texto_2))
        return t.card(p, ft.Column(itens, spacing=8), padding=20, expand=True)

    def card_ano(self) -> ft.Control:
        p, con, cls = self.app.p, self.app.con, TelaPatrimonio
        anos = pt.anos_com_fotos(con)
        ano = cls.ano if cls.ano in anos else int(mes_atual()[:4])
        meses = [m for m in pt.ano(con, ano) if m.inicio is not None or m.fim is not None]
        seletor = ft.Container(ft.Row([
            ft.IconButton(ft.Icons.CHEVRON_LEFT_ROUNDED, icon_color=p.texto, disabled=ano <= min(anos),
                          on_click=lambda e: self.trocar_ano(ano - 1)),
            ft.Text(str(ano), weight=ft.FontWeight.W_700, color=p.texto, size=14.5),
            ft.IconButton(ft.Icons.CHEVRON_RIGHT_ROUNDED, icon_color=p.texto, disabled=ano >= max(anos),
                          on_click=lambda e: self.trocar_ano(ano + 1))], spacing=0, tight=True),
            bgcolor=p.suave, border_radius=999, padding=2)

        def cab(txt, w):
            return ft.Text(txt, size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=w,
                           text_align=ft.TextAlign.RIGHT)
        linhas: list[ft.Control] = [ft.Container(ft.Row([
            ft.Text("Mês", size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=120),
            cab("Início", 140), cab("Fim", 140), cab("Variação", 130), cab("%", 70),
            ft.Container(width=260)], spacing=10), padding=ft.Padding.symmetric(horizontal=14))]
        maior = max([abs(m.variacao or 0) for m in meses] + [1])
        for m in meses:
            v = m.variacao
            cor = p.texto_2 if not v else (p.positivo if v > 0 else p.negativo)
            barra = ft.Container(height=10, width=max(2, 250 * abs(v or 0) / maior),
                                 bgcolor=t.VERDE if (v or 0) >= 0 else t.VERMELHO, border_radius=999)
            pct = m.variacao_pct
            linhas.append(ft.Container(ft.Row([
                ft.Text(mes_extenso(m.mes), size=13, weight=ft.FontWeight.W_600, color=p.texto, width=120),
                ft.Text(brl(m.inicio) if m.inicio is not None else "—", size=13, color=p.texto, width=140,
                        text_align=ft.TextAlign.RIGHT),
                ft.Text(brl(m.fim) if m.fim is not None else "—", size=13, color=p.texto, width=140,
                        text_align=ft.TextAlign.RIGHT, weight=ft.FontWeight.W_700),
                ft.Text(brl(v, True) if v is not None else "—", size=13, color=cor, width=130,
                        text_align=ft.TextAlign.RIGHT, weight=ft.FontWeight.W_700),
                ft.Text(f"{pct:+.1f}%".replace(".", ",") if pct is not None else "—", size=12.5, color=cor, width=70,
                        text_align=ft.TextAlign.RIGHT),
                ft.Container(barra, width=260)], spacing=10),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=14, vertical=8)))
        if not meses:
            linhas.append(ft.Text("Sem fotos neste ano.", size=13, color=p.texto_2))
        linhas.append(ft.Text("O app tira uma foto do patrimônio no primeiro dia em que é aberto no mês (início) e "
                              "atualiza a do fim a cada abertura; assim o fim de um mês fica com o último dia usado.",
                              size=11.5, color=p.texto_3))
        return t.card(p, ft.Column([t.titulo_card(p, "CALENDAR_MONTH_ROUNDED", t.AZUL, "O ano mês a mês", seletor)]
                                   + linhas, spacing=6), padding=20)

    def trocar_ano(self, ano: int) -> None:
        TelaPatrimonio.ano = ano
        self.app.recarregar()
