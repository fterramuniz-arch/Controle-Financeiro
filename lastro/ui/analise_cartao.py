"""Aba Análise de Cartões e Pessoas: este mês comparado com o mês passado."""

import flet as ft

from lastro import analise_cartao as ac
from lastro import cartoes as ct
from lastro.datas import MESES, mes_extenso, somar_meses
from lastro.dinheiro import brl
from lastro.ui import tema as t

ROSA, ROXO, CIANO = "#ec4899", "#8b5cf6", "#0ea5e9"
SITUACAO = {"nova": ("Nova", t.AMARELO), "parou": ("Parou", t.VERDE), "mais cara": ("Mais cara", t.VERMELHO),
            "mais barata": ("Mais barata", t.VERDE)}


def _mes(mes: str) -> str:
    return MESES[int(mes[5:7]) - 1]


class AbaAnaliseCartao:
    cartao_id: int | None = None      # None = todos somados

    def __init__(self, app, mes: str):
        self.app, self.mes = app, mes

    def montar(self) -> ft.Control:
        p, con, cls = self.app.p, self.app.con, AbaAnaliseCartao
        cartoes = ct.listar_cartoes(con)
        if cls.cartao_id not in {c.id for c in cartoes}:
            cls.cartao_id = None
        a = ac.analisar(con, self.mes, cls.cartao_id)
        partes: list[ft.Control] = [self.filtro(cartoes)] if len(cartoes) > 1 else []
        if not a.tem_dados:
            return ft.Column(partes + [t.vazio(p, "INSIGHTS_ROUNDED", "Nada para analisar neste mês",
                                               "Lance ou importe as compras do cartão e a comparação aparece aqui.")],
                             spacing=18)
        aviso = ac.aviso_sem_base(a)
        if a.frases:
            partes.append(self.card_frases(a))
        if aviso:
            partes.append(self.faixa(aviso))
        partes.append(ft.Row([
            self.mini("ACCOUNT_BALANCE_WALLET_ROUNDED", t.VERMELHO, "Saldo devedor", a.saldo,
                      f"já pago desta fatura: {brl(a.ja_pago)}" if a.ja_pago else "fatura do mês + parcelas futuras"),
            self.mini("EXTENSION_ROUNDED", ROSA, "Falta em parceladas", a.falta_parceladas, "tudo o que ainda vai vencer"),
            self.mini("CALENDAR_MONTH_ROUNDED", ROXO, "Parcelas por mês", a.parcela_mes, "o que pesa nesta fatura"),
            self.mini("SHOPPING_BAG_ROUNDED", t.AMARELO, "Dia a dia", a.dia_a_dia, self.nota_dia(a)),
        ], spacing=14))
        partes.append(self.linha(self.card_parceladas(a), self.card_alivio(a)))
        if a.comparavel:
            partes.append(self.linha(self.card_dia_a_dia(a), self.card_assinaturas(a)))
        return ft.Column(partes, spacing=18)

    @staticmethod
    def linha(esquerda, direita) -> ft.Control:
        return ft.ResponsiveRow([ft.Container(esquerda, col={"xs": 12, "lg": 7}),
                                 ft.Container(direita, col={"xs": 12, "lg": 5})], spacing=18, run_spacing=18)

    def escolher(self, cartao_id: int | None) -> None:
        AbaAnaliseCartao.cartao_id = cartao_id
        self.app.recarregar()

    # ------------------------------------------------------------ peças
    def filtro(self, cartoes) -> ft.Control:
        p = self.app.p

        def opcao(cid, rotulo):
            ativo = AbaAnaliseCartao.cartao_id == cid
            return ft.Container(ft.Text(rotulo, size=12.5, weight=ft.FontWeight.W_700,
                                        color="#ffffff" if ativo else p.texto_2),
                                padding=ft.Padding.symmetric(horizontal=14, vertical=7), border_radius=999,
                                bgcolor=t.AZUL_MARINHO_2 if ativo else p.card, ink=True,
                                on_click=lambda e: self.escolher(cid))
        return ft.Row([opcao(None, "Todos os cartões")] + [opcao(c.id, c.nome) for c in cartoes], spacing=6, wrap=True)

    def faixa(self, texto: str) -> ft.Control:
        p = self.app.p
        return ft.Container(ft.Row([ft.Icon(ft.Icons.INFO_ROUNDED, size=18, color=t.AMARELO),
                                    ft.Text(texto, size=13, color=p.texto, expand=True)], spacing=10),
                            bgcolor=t.alfa(t.AMARELO, 0.12), border_radius=18,
                            padding=ft.Padding.symmetric(horizontal=16, vertical=10))

    def card_frases(self, a: ac.AnaliseCartao) -> ft.Control:
        seta = {"ruim": "NORTH_EAST_ROUNDED", "bom": "SOUTH_EAST_ROUNDED"}
        cor = {"ruim": t.VERMELHO, "bom": t.VERDE}
        linhas = [ft.Row([ft.Container(ft.Icon(t.icone(f.icone), size=17, color="#ffffff"), width=34, height=34,
                                       border_radius=999, bgcolor=t.alfa("#ffffff", 0.16),
                                       alignment=ft.Alignment.CENTER),
                          ft.Text(f.texto.replace("R$ ", "R$\u00a0"), size=14.5, color="#ffffff", weight=ft.FontWeight.W_600, expand=True),
                          ft.Container(ft.Icon(t.icone(seta[f.tipo]), size=16, color="#ffffff"), width=28, height=28,
                                       border_radius=999, bgcolor=cor[f.tipo], alignment=ft.Alignment.CENTER)
                          if f.tipo in seta else ft.Container(width=28)], spacing=12) for f in a.frases]
        return ft.Container(ft.Column([
            ft.Text(f"{_mes(a.mes).capitalize()} comparado com {_mes(somar_meses(a.mes, -1))}", size=20,
                    weight=ft.FontWeight.W_800, color="#ffffff"),
            ft.Text("Faturas que vencem no mês, só a sua parte.", size=12.5, color=t.alfa("#ffffff", 0.75)),
            ft.Container(height=2), *linhas], spacing=10),
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=[t.AZUL_MARINHO, t.AZUL_MARINHO_2]), border_radius=30, padding=26)

    def diferenca(self, par: ac.Par, tamanho: float = 12.5) -> ft.Control:
        """Quanto mudou: subir gasto é vermelho, cair é verde."""
        p = self.app.p
        if par.anterior is None:
            return ft.Text("sem mês passado", size=tamanho, color=p.texto_3)
        d = par.diferenca
        return ft.Text(brl(d, True) if d else "igual", size=tamanho, weight=ft.FontWeight.W_700,
                       color=p.negativo if d > 0 else (p.positivo if d < 0 else p.texto_2))

    def mini(self, nome_icone, cor, titulo, par: ac.Par, nota: str) -> ft.Control:
        p = self.app.p
        antes = f"mês passado {brl(par.anterior)}" if par.anterior is not None else ""
        return ft.Container(t.card(p, ft.Column([
            ft.Row([t.selo_icone(nome_icone, cor, 30, 10),
                    ft.Text(titulo, size=13.5, weight=ft.FontWeight.W_700, color=p.texto)], spacing=10),
            ft.Text(brl(par.atual), size=21, weight=ft.FontWeight.W_800, color=p.texto),
            ft.Column([self.diferenca(par), ft.Text(antes, size=12, color=p.texto_2)], spacing=1),
            ft.Text(nota, size=11.5, color=p.texto_3)], spacing=5), padding=20, height=158), expand=True)

    @staticmethod
    def nota_dia(a: ac.AnaliseCartao) -> str:
        if a.comparavel and a.passado_inteiro:
            return "fatura aberta x mês passado inteiro"
        if a.comparavel and a.aberta:
            return "comparado até o mesmo ponto"
        return "compras sem parcelar"

    def item(self, titulo: str, sub: str, valor: str, selo: ft.Control | None = None, cor: str | None = None):
        p = self.app.p
        return ft.Container(ft.Row([
            ft.Column([ft.Row([ft.Text(titulo, size=13.5, weight=ft.FontWeight.W_700, color=p.texto, max_lines=1,
                                       overflow=ft.TextOverflow.ELLIPSIS)] + ([selo] if selo else []), spacing=8),
                       ft.Text(sub, size=11.5, color=p.texto_2)], spacing=1, expand=True),
            ft.Text(valor, size=13.5, weight=ft.FontWeight.W_800, color=cor or p.texto)], spacing=8),
            bgcolor=p.suave, border_radius=18, padding=ft.Padding.symmetric(horizontal=16, vertical=8))

    def subtitulo(self, texto: str) -> ft.Control:
        return ft.Text(texto, size=13, weight=ft.FontWeight.W_800, color=self.app.p.texto)

    def nada(self, texto: str) -> ft.Control:
        return ft.Text(texto, size=13, color=self.app.p.texto_2)

    # ------------------------------------------------------------ cards
    def card_parceladas(self, a: ac.AnaliseCartao) -> ft.Control:
        p = self.app.p
        linhas: list[ft.Control] = []

        def conta(rotulo, valor, cor=None, forte=False):
            peso = ft.FontWeight.W_800 if forte else ft.FontWeight.W_500
            return ft.Row([ft.Text(rotulo, size=13.5, color=p.texto, weight=peso, expand=True),
                           ft.Text(valor, size=13.5, color=cor or p.texto, weight=ft.FontWeight.W_800)])
        if a.comparavel:
            linhas += [conta("Faltava pagar no mês passado", brl(a.falta_parceladas.anterior)),
                       conta("Parcelas da fatura passada", brl(-a.parcela_mes.anterior), p.positivo),
                       conta("Compras novas", brl(a.total_novas, True), p.negativo if a.total_novas else None)]
            if a.canceladas:
                linhas.append(conta("Compras canceladas", brl(-a.canceladas), p.positivo))
            linhas += [conta("Falta pagar agora", brl(a.falta_parceladas.atual), forte=True), ft.Divider(color=p.linha)]
        if a.antecipado:
            linhas.append(self.nada(f"Esta fatura inclui {brl(a.antecipado)} de parcelas que você antecipou."))
        linhas.append(self.subtitulo(f"Novas neste mês · {brl(a.novas_por_mes)} por mês" if a.novas
                                     else "Nenhuma parcelada nova neste mês"))
        linhas += [self.item(i.descricao, f"{i.parcelas}x · {brl(i.total)} no total", f"{brl(i.por_mes)} /mês")
                   for i in a.novas[:8]]
        if len(a.novas) > 8:
            linhas.append(self.nada(f"e mais {len(a.novas) - 8}, que estão na aba Faturas."))
        if a.terminaram:
            linhas.append(self.subtitulo(f"Terminaram no mês passado · {brl(sum(i.por_mes for i in a.terminaram))} "
                                         "por mês a menos"))
            linhas += [self.item(i.descricao, f"{i.parcelas}x", f"{brl(-i.por_mes)} /mês", cor=p.positivo)
                       for i in a.terminaram[:8]]
        return t.card(p, ft.Column([t.titulo_card(p, "EXTENSION_ROUNDED", ROSA, "Compras parceladas")] + linhas,
                                   spacing=9))

    def card_alivio(self, a: ac.AnaliseCartao) -> ft.Control:
        p = self.app.p
        linhas = [self.item(f"{mes_extenso(x.mes)}", f"{x.quantas} parcelada{'s' if x.quantas > 1 else ''} "
                            f"termina{'m' if x.quantas > 1 else ''}", f"sobram {brl(x.por_mes)} /mês",
                            cor=p.positivo) for x in a.alivios[:6]]
        return t.card(p, ft.Column([t.titulo_card(p, "SAVINGS_ROUNDED", t.VERDE, "Alívio à vista"),
                                    self.nada("Quando suas parcelas terminam e quanto sobra a partir do mês seguinte.")]
                                   + (linhas or [self.nada("Você não tem parceladas em aberto.")]), spacing=9))

    def card_dia_a_dia(self, a: ac.AnaliseCartao) -> ft.Control:
        p = self.app.p
        w = 112

        def tabela(titulo, pares):
            linhas = [ft.Row([ft.Text(titulo, size=12, weight=ft.FontWeight.W_700, color=p.texto_2, expand=True)]
                             + [ft.Text(x, size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=w,
                                        text_align=ft.TextAlign.RIGHT) for x in ("Mês passado", "Este mês", "Mudou")])]
            for nome, par in pares:
                dif = self.diferenca(par, 13)
                dif.width, dif.text_align = w, ft.TextAlign.RIGHT
                linhas.append(ft.Row([ft.Text(nome, size=13, color=p.texto, weight=ft.FontWeight.W_600, expand=True,
                                              max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)]
                                     + [ft.Text(brl(v), size=13, color=p.texto, width=w, text_align=ft.TextAlign.RIGHT)
                                        for v in (par.anterior, par.atual)] + [dif]))
            return ft.Container(ft.Column(linhas, spacing=8), bgcolor=p.suave, border_radius=20, padding=16)
        q, m = a.qtd_compras, a.valor_medio
        corpo: list[ft.Control] = []
        if a.passado_inteiro:
            corpo.append(self.nada("A fatura ainda está aberta, e as compras do mês passado foram importadas sem a "
                                   "data. Por isso a comparação é com o mês passado inteiro."))
        elif a.aberta:
            corpo.append(self.nada("A fatura ainda está aberta: o mês passado conta só até este mesmo ponto."))
        if q.anterior or q.atual:
            corpo.append(ft.Text(f"{q.atual} compra{'s' if q.atual != 1 else ''}, contra {q.anterior}. Valor médio de "
                                 f"{brl(m.atual)}, contra {brl(m.anterior)}.", size=13.5, color=p.texto,
                                 weight=ft.FontWeight.W_600))
            corpo.append(tabela("Onde mais mudou", a.lugares[:6]))
            if any(n != "Sem categoria" for n, _ in a.categorias):
                corpo.append(tabela("Por categoria", a.categorias[:6]))
        else:
            corpo.append(self.nada("Nenhuma compra do dia a dia para comparar."))
        return t.card(p, ft.Column([t.titulo_card(p, "SHOPPING_BAG_ROUNDED", t.AMARELO, "Dia a dia")] + corpo,
                                   spacing=10))

    def card_assinaturas(self, a: ac.AnaliseCartao) -> ft.Control:
        p = self.app.p
        linhas: list[ft.Control] = [ft.Row([
            ft.Text(f"{brl(a.assinaturas.atual)} por mês", size=17, weight=ft.FontWeight.W_800, color=p.texto),
            self.diferenca(a.assinaturas)], spacing=10)]
        for x in a.mudancas_assinaturas[:8]:
            rotulo, cor = SITUACAO[x.situacao]
            sub = {"nova": "não existia no mês passado", "parou": f"era {brl(x.anterior)}"}.get(
                x.situacao, f"de {brl(x.anterior)} para {brl(x.atual)}")
            linhas.append(self.item(x.descricao, sub, brl(x.atual - x.anterior, True), t.pilula(rotulo, cor, tamanho=10.5),
                                    p.negativo if x.atual > x.anterior else p.positivo))
        if not a.mudancas_assinaturas:
            linhas.append(self.nada("Nenhuma mudança em relação ao mês passado."))
        if a.ajustes.anterior or a.ajustes.atual:
            linhas += [ft.Divider(color=p.linha), self.subtitulo("Juros, tarifas, cashback e créditos"),
                       ft.Row([ft.Text(f"{brl(a.ajustes.atual)}, contra {brl(a.ajustes.anterior)}", size=13,
                                       color=p.texto, expand=True), self.diferenca(a.ajustes)])]
        return t.card(p, ft.Column([t.titulo_card(p, "SUBSCRIPTIONS_ROUNDED", CIANO, "Assinaturas")] + linhas,
                                   spacing=9))
