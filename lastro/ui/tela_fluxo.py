"""Abas Despesas, Receitas e Balanço: o mês aberto em cards + gráfico de 12 meses que anda com as setas.

Regra dos números (combinada com o Felipe): mês que passou = realizado (como fechou no último dia);
mês atual e meses futuros = planejado. O mês aberto é o mesmo da tela Lançamentos.
"""
from __future__ import annotations

import flet as ft

from lastro import analise as an
from lastro import cartoes as ct
from lastro import categorias as cat
from lastro import contas
from lastro import emprestimos as em
from lastro import lancamentos as lanc
from lastro import orcamento as orc
from lastro import painel as pn
from lastro.datas import MESES, br, dia_curto, hoje_iso, mes_atual, somar_meses
from lastro.dinheiro import brl
from lastro.ui import formularios as f
from lastro.ui import grafico as g
from lastro.ui import tema as t
from lastro.ui.tela_lancamentos import TelaLancamentos, seletor_mes

ROXO = "#9333ea"
ANTES = 3        # meses a mais antes da janela, para a média de 3 meses


def _pct(parte: int, todo: int) -> str:
    return f"{round(100 * parte / todo)}%" if todo else "—"


class _Base:
    tipo = "despesa"
    situacao = "todas"
    categoria: int | None = None

    def __init__(self, app):
        self.app = app

    @property
    def mes(self) -> str:
        return TelaLancamentos.mes

    @property
    def nome_mes(self) -> str:
        return MESES[int(self.mes[5:7]) - 1]

    # ------------------------------------------------------------ navegação
    def abrir_mes(self, m: str) -> None:
        TelaLancamentos.mes = m
        TelaLancamentos.selecionados = set()
        g.Janela.mostrar(m)
        self.app.recarregar()

    def redesenhar(self) -> None:
        self.app.recarregar()

    def filtrar(self, **kw) -> None:
        for k, v in kw.items():
            setattr(type(self), k, v)
        self.app.recarregar()

    # ------------------------------------------------------------ peças
    def topo(self, titulo: str, sub: str) -> ft.Row:
        p = self.app.p
        g.Janela.mostrar(self.mes)
        return ft.Row([
            ft.Column([ft.Text(titulo, size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text(sub, color=p.texto_2, size=13.5)], spacing=2),
            seletor_mes(self.app, self.mes, self.abrir_mes),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    def serie(self) -> tuple[list[pn.PontoMes], list[pn.PontoMes]]:
        """(12 meses da janela, mesma lista com 3 meses antes para as médias)."""
        ini = g.Janela.atual()
        tudo = pn.serie_meses(self.app.con, somar_meses(ini, -ANTES), 12 + ANTES)
        return tudo[ANTES:], tudo

    def media_antes(self, valor) -> int:
        """Média dos 3 meses antes do mês aberto (pela regra: passado = realizado)."""
        vals = [valor(pn.ponto_mes(self.app.con, somar_meses(self.mes, -k))) for k in (1, 2, 3)]
        vals = [v for v in vals if v]       # meses antes de começar a usar o app não contam
        return round(sum(vals) / len(vals)) if vals else 0

    def mini(self, titulo: str, valor: str, cor: str, sub: str) -> ft.Control:
        p = self.app.p
        return t.card(p, ft.Column([
            ft.Text(titulo, size=13, weight=ft.FontWeight.W_600, color=p.texto_2),
            ft.Text(valor, size=25, weight=ft.FontWeight.W_800, color=cor, max_lines=1),
            ft.Text(sub, size=12.5, color=p.texto_2, max_lines=2),
        ], spacing=4), padding=ft.Padding.symmetric(horizontal=22, vertical=18), expand=True, height=124)

    def card_grafico(self, titulo: str, icone: str, cor: str, direita: list[ft.Control], grafico: ft.Control,
                     rodape: ft.Control | None = None) -> ft.Control:
        p = self.app.p
        cabeca = ft.Row([
            ft.Row([t.selo_icone(icone, cor, 32, 11),
                    ft.Text(titulo, size=15, weight=ft.FontWeight.W_700, color=p.texto),
                    ft.Container(width=8), g.navegacao(self.app, self.redesenhar)], spacing=10, tight=True),
            ft.Row(direita, spacing=14, tight=True),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        itens: list[ft.Control] = [cabeca, grafico]
        if rodape:
            itens.append(ft.Row([rodape], alignment=ft.MainAxisAlignment.CENTER))
        return t.card(p, ft.Column(itens, spacing=10), padding=22)

    def barras_horizontais(self, titulo, icone, cor_titulo, linhas: list[tuple], vazio: str,
                           acao: ft.Control | None = None) -> ft.Control:
        """linhas: (ícone, cor, nome, fração 0..1, texto da direita, cor da barra)."""
        p = self.app.p
        corpo: list[ft.Control] = []
        for nome_icone, cor, nome, frac, texto, cor_barra in linhas:
            frac = max(0.0, min(1.0, frac))
            corpo.append(ft.Row([
                t.selo_icone(nome_icone, cor, 30, 10),
                ft.Text(nome, size=13, weight=ft.FontWeight.W_600, color=p.texto, width=150, max_lines=1),
                ft.Container(ft.Row([ft.Container(bgcolor=cor_barra, expand=max(int(frac * 1000), 1),
                                                  border_radius=999),
                                     ft.Container(expand=max(int((1 - frac) * 1000), 1))], spacing=0),
                             height=10, bgcolor=p.suave, border_radius=999, expand=True),
                ft.Text(texto, size=12.5, color=p.texto_2, width=170, text_align=ft.TextAlign.RIGHT,
                        weight=ft.FontWeight.W_600)], spacing=10))
        if not corpo:
            corpo.append(ft.Text(vazio, size=13, color=p.texto_2))
        return t.card(p, ft.Column([t.titulo_card(p, icone, cor_titulo, titulo, acao)] + corpo, spacing=10),
                      padding=22, expand=True)

    # ------------------------------------------------------------ lista do mês (igual à de Lançamentos)
    def lista(self, itens: list[lanc.Item], titulo: str, icone: str, cor: str) -> ft.Control:
        app, p, cls = self.app, self.app.p, type(self)
        receita = cls.tipo == "receita"
        opcoes = [("todas", "Todas"), ("aberto", "A receber" if receita else "A pagar"),
                  ("efetivado", "Recebidas" if receita else "Pagas"), ("atrasado", "Atrasadas")]
        pilulas = g.alternador(p, opcoes, cls.situacao, lambda v: self.filtrar(situacao=v))
        categoria = ft.Dropdown(
            label="Categoria", value=str(cls.categoria) if cls.categoria else "0", width=230, dense=True,
            border_radius=999, filled=True, fill_color=p.suave, border_color=ft.Colors.TRANSPARENT, menu_height=360,
            options=[ft.DropdownOption(key="0", text="Todas")]
            + [ft.DropdownOption(key=str(k), text=v) for k, v in cat.opcoes(app.con, cls.tipo)],
            on_select=lambda e: self.filtrar(categoria=int(e.control.value) or None))

        filhos: set = set()
        if cls.categoria:
            filhos = {cls.categoria} | {r[0] for r in app.con.execute(
                "SELECT id FROM categorias WHERE pai_id = ?", (cls.categoria,))}
        vis = []
        for i in itens:
            if cls.situacao == "aberto" and i.efetivado:
                continue
            if cls.situacao == "efetivado" and not i.efetivado:
                continue
            if cls.situacao == "atrasado" and not i.atrasado:
                continue
            if cls.categoria and i.categoria_id not in filhos:
                continue
            vis.append(i)

        base = TelaLancamentos(app)
        cats = base._cats()
        nomes_contas = {c.id: c.nome for c in contas.listar(app.con, incluir_inativas=True)}
        dias: dict[str, list] = {}
        for i in vis:
            dias.setdefault(i.data, []).append(i)
        corpo: list[ft.Control] = []
        for d in sorted(dias):
            soma = sum(i.valor for i in dias[d] if not i.fora_balanco)
            corpo.append(ft.Row([ft.Text(dia_curto(d), weight=ft.FontWeight.W_800, color=p.texto, size=13.5),
                                 ft.Text(brl(soma), color=p.texto_2, size=12.5, weight=ft.FontWeight.W_600)],
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN))
            corpo += [base.linha(i, cats, nomes_contas) for i in dias[d]]
        if not corpo:
            corpo.append(ft.Container(ft.Text("Nada por aqui com esses filtros.", size=13, color=p.texto_2),
                                      padding=ft.Padding.symmetric(vertical=10)))
        total = sum(i.valor for i in vis if not i.fora_balanco)
        novo = t.botao_primario("Receita" if receita else "Despesa",
                                lambda e: f.abrir_lancamento(app, cls.tipo), cor=t.VERDE if receita else t.VERMELHO)
        cabeca = ft.Row([
            ft.Row([t.selo_icone(icone, cor, 32, 11),
                    ft.Text(f"{titulo} de {self.nome_mes}", size=15, weight=ft.FontWeight.W_700, color=p.texto),
                    t.pilula(f"{len(vis)} · {brl(total)}", cor, tamanho=11.5)], spacing=10, tight=True),
            ft.Row([pilulas, categoria, novo], spacing=10, tight=True),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        return t.card(p, ft.Column([cabeca, ft.Container(height=4)] + corpo, spacing=6),
                      padding=ft.Padding.symmetric(horizontal=20, vertical=18))


# ==================================================================== DESPESAS

class TelaDespesas(_Base):
    tipo = "despesa"
    situacao = "todas"
    categoria = None

    def montar(self) -> ft.Control:
        app, p, con, m = self.app, self.app.p, self.app.con, self.mes
        b = pn.balanco(con, m)
        pt = pn.ponto_mes(con, m)
        itens = [i for i in ct.itens_do_mes_com_cartoes(con, m) if i.tipo == "despesa"]
        blocos: list[ft.Control] = [self.topo("Despesas", "Tudo o que sai: como está o mês e como vem sendo mês a mês.")]

        # --- cards
        fase = "planejado" if pt.fase != "passado" else "realizado"
        abertos = [i for i in itens if not i.efetivado and not i.fora_balanco]
        hoje = hoje_iso()
        proximos = sorted(i.data for i in abertos if i.data >= hoje)
        atrasados = sum(1 for i in abertos if i.atrasado)
        falta = max(b.saidas_plan - b.saidas_real, 0)
        sub_falta = f"{len(abertos)} lançamento(s)"
        if atrasados:
            sub_falta += f", {atrasados} atrasado(s)"
        elif proximos:
            sub_falta += f", próximo dia {int(proximos[0][8:10])}"
        media = self.media_antes(lambda x: x.saidas)
        dif = pt.saidas - media
        subiu = [c for c in an.categorias(con, m) if c.diferenca > 0]
        sub_media = (f"{_pct(abs(dif), media)} {'acima' if dif > 0 else 'abaixo'}" if media else "sem meses anteriores")
        if subiu and media and dif > 0:
            sub_media += f" · {subiu[0].nome} foi quem mais subiu"
        blocos.append(ft.Row([
            self.mini(f"Despesas do mês · {fase}", brl(pt.saidas), p.negativo,
                      f"despesas {brl(pt.despesas)} + cartões {brl(pt.cartoes)}"),
            self.mini("Já pago", brl(b.saidas_real), p.texto, f"{_pct(b.saidas_real, b.saidas_plan)} do planejado"),
            self.mini("Falta pagar", brl(falta), p.texto, sub_falta),
            self.mini("Contra a média de 3 meses", brl(dif, True) if media else "—",
                      p.negativo if dif > 0 else p.positivo, sub_media),
        ], spacing=16))

        # --- gráfico
        janela, tudo = self.serie()
        colunas = [g.Coluna(x.mes, x.fase, [x.despesas, x.cartoes],
                            g.dica_mes(x, [("Despesas", x.despesas), ("Cartões (sua parte)", x.cartoes),
                                           ("Total", x.saidas)])) for x in janela]
        medias = [pn.media_3m(tudo, k + ANTES, lambda x: x.saidas) if x.fase != "futuro" else None
                  for k, x in enumerate(janela)]
        cor_media = p.texto_3
        grafico = g.Grafico(app, colunas, [("#fb7185", "#e11d48"), ("#fdba74", "#f97316")],
                            [g.Linha(medias, cor_media, grossura=1.8, tracejada=True, pontos=False, rotulos=False)],
                            ao_clicar=self.abrir_mes, selecionado=m).montar()
        blocos.append(self.card_grafico(
            "Despesas mês a mês", "BAR_CHART_ROUNDED", t.VERMELHO,
            [g.legenda(p, [("despesas", "#f43f5e", "bola"), ("cartões (sua parte)", "#f97316", "bola"),
                           ("média 3 meses", cor_media, "tracejado")])],
            grafico, g.nota_fases(p)))

        # --- categorias × orçamento e maiores
        limites = {l.categoria_id: l for l in orc.painel(con, m) if l.limite}
        cats = [c for c in an.categorias(con, m) if c.atual]
        cats.sort(key=lambda c: -c.atual)
        maior = max([c.atual for c in cats] + [1])
        linhas = []
        cores = {"verde": t.VERDE, "amarelo": t.AMARELO, "vermelho": t.VERMELHO}
        for c in cats[:9]:
            lim = limites.get(c.id)
            if lim:
                linhas.append((c.icone, c.cor, c.nome, c.atual / max(lim.disponivel, 1),
                               f"{g.curto(c.atual)} / {g.curto(lim.disponivel)}", cores[lim.cor_barra]))
            else:
                linhas.append((c.icone, c.cor, c.nome, c.atual / maior, f"{g.curto(c.atual)} · sem limite", c.cor))
        maiores = an.maiores_gastos(con, m, 6)
        lista_maiores: list[ft.Control] = []
        for k, (desc, valor, data) in enumerate(maiores, start=1):
            lista_maiores.append(ft.Container(ft.Row([
                ft.Text(f"{k}º", size=13, weight=ft.FontWeight.W_800, color=p.texto_3, width=26),
                ft.Column([ft.Text(desc, size=13, weight=ft.FontWeight.W_700, color=p.texto, max_lines=1),
                           ft.Text(br(data), size=11.5, color=p.texto_2)], spacing=0, expand=True),
                ft.Text(brl(valor), size=13.5, weight=ft.FontWeight.W_800, color=p.negativo)], spacing=8),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=14, vertical=7)))
        if not lista_maiores:
            lista_maiores.append(ft.Text("Nenhuma despesa neste mês.", size=13, color=p.texto_2))
        blocos.append(ft.Row([
            self.barras_horizontais(f"Por categoria × orçamento ({self.nome_mes})", "TRACK_CHANGES_ROUNDED",
                                    t.AMARELO, linhas, "Sem despesas com categoria neste mês.",
                                    ft.TextButton("Orçamento", on_click=lambda e: app.ir("orcamento"))),
            t.card(p, ft.Column([t.titulo_card(p, "LOCAL_FIRE_DEPARTMENT_ROUNDED", t.VERMELHO,
                                               "Maiores despesas do mês")] + lista_maiores, spacing=8),
                   padding=22, width=440),
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START))

        blocos.append(self.lista(itens, "Despesas", "RECEIPT_LONG_ROUNDED", t.VERMELHO))
        return ft.Column(blocos, spacing=20)


# ==================================================================== RECEITAS

class TelaReceitas(_Base):
    tipo = "receita"
    situacao = "todas"
    categoria = None
    visao = "recebidos"

    def montar(self) -> ft.Control:
        app, p, con, m = self.app, self.app.p, self.app.con, self.mes
        cls = TelaReceitas
        b = pn.balanco(con, m)
        pt = pn.ponto_mes(con, m)
        itens = [i for i in ct.itens_do_mes_com_cartoes(con, m) if i.tipo == "receita"]
        blocos: list[ft.Control] = [self.topo("Receitas", "Tudo o que entra: salário, rendas e juros dos seus empréstimos.")]

        # --- cards
        fase = "planejado" if pt.fase != "passado" else "realizado"
        nome_juros = "juros"
        total = pt.receitas + pt.juros(cls.visao)
        recebido = b.receitas_real + b.juros_rec_real
        plano = b.receitas_plan + b.juros_rec_plan
        falta = max(plano - recebido, 0)
        abertos = [i for i in itens if not i.efetivado and not i.fora_balanco and i.origem != "emprestimo_juros"]
        parcelas_abertas = [x for x in em.parcelas(con, mes=m) if x.situacao == "aberta"]
        partes = []
        if abertos:
            partes.append(f"{len(abertos)} lançamento(s)")
        if parcelas_abertas:
            partes.append(f"{len(parcelas_abertas)} parcela(s) de empréstimo")
        sub_falta = " + ".join(partes) or "nada em aberto"
        media = self.media_antes(lambda x: x.receitas + x.juros(cls.visao))
        dif = total - media
        blocos.append(ft.Row([
            self.mini(f"Receitas do mês · {fase}", brl(total), p.positivo,
                      f"receitas {brl(pt.receitas)} + {nome_juros} {brl(pt.juros(cls.visao))}"),
            self.mini("Já recebido", brl(recebido), p.texto, f"{_pct(recebido, plano)} do planejado"),
            self.mini("Falta receber", brl(falta), p.texto, sub_falta),
            self.mini("Contra a média de 3 meses", brl(dif, True) if media else "—",
                      p.positivo if dif >= 0 else p.negativo,
                      f"{_pct(abs(dif), media)} {'acima' if dif >= 0 else 'abaixo'}" if media else "sem meses anteriores"),
        ], spacing=16))

        # --- gráfico
        janela, _ = self.serie()
        rotulo_j = "Juros contratados" if cls.visao == "contratados" else "Juros recebidos"
        colunas = [g.Coluna(x.mes, x.fase, [x.receitas, x.juros(cls.visao)],
                            g.dica_mes(x, [("Receitas", x.receitas), (rotulo_j, x.juros(cls.visao)),
                                           ("Total", x.receitas + x.juros(cls.visao))])) for x in janela]
        grafico = g.Grafico(app, colunas, [("#34d399", "#059669"), ("#c084fc", "#9333ea")],
                            ao_clicar=self.abrir_mes, selecionado=m).montar()
        blocos.append(self.card_grafico(
            "Receitas mês a mês", "BAR_CHART_ROUNDED", t.VERDE,
            [g.legenda(p, [("receitas", "#10b981", "bola"), ("juros", "#a855f7", "bola")]),
             g.alternador(p, [("recebidos", "Juros recebidos"), ("contratados", "Juros contratados")], cls.visao,
                          lambda v: self.filtrar(visao=v))],
            grafico, g.nota_fases(p)))

        # --- de onde vem + juros do mês
        origens = an.receitas_por_categoria(con, m)
        maior = max([c.atual for c in origens] + [1])
        linhas = [(c.icone, c.cor, c.nome, c.atual / maior, brl(c.atual), c.cor) for c in origens[:9]]

        def linha_juros(nome, valor, cor, explicacao):
            return ft.Container(ft.Row([
                ft.Column([ft.Text(nome, size=13.5, weight=ft.FontWeight.W_700, color=p.texto),
                           ft.Text(explicacao, size=11.5, color=p.texto_2)], spacing=0, expand=True),
                ft.Text(brl(valor), size=15, weight=ft.FontWeight.W_800, color=cor)]),
                bgcolor=p.suave, border_radius=18, padding=ft.Padding.symmetric(horizontal=16, vertical=9))
        juros = t.card(p, ft.Column([
            t.titulo_card(p, "PERCENT_ROUNDED", ROXO, "Juros do mês",
                          ft.TextButton("Investimentos", on_click=lambda e: app.ir("investimentos"))),
            linha_juros("Contratado", b.juros_contratado, p.texto, "dos empréstimos feitos no mês"),
            linha_juros("Recebido", b.juros_rec_real, p.positivo, "o que já entrou de juros"),
            linha_juros("Recebido planejado", b.juros_rec_plan, p.texto, "juros das parcelas que vencem no mês"),
        ], spacing=8), padding=22, width=440)
        blocos.append(ft.Row([
            self.barras_horizontais(f"De onde vem ({self.nome_mes})", "SAVINGS_ROUNDED", t.VERDE, linhas,
                                    "Nenhuma receita lançada neste mês."),
            juros,
        ], spacing=20, vertical_alignment=ft.CrossAxisAlignment.START))

        blocos.append(self.lista(itens, "Receitas", "RECEIPT_LONG_ROUNDED", t.VERDE))
        return ft.Column(blocos, spacing=20)


# ==================================================================== BALANÇO

class TelaBalanco(_Base):
    visao = "recebidos"          # recebidos | contratados | dois
    acumulado = False

    def montar(self) -> ft.Control:
        app, p, con, m = self.app, self.app.p, self.app.con, self.mes
        cls = TelaBalanco
        b = pn.balanco(con, m)
        blocos: list[ft.Control] = [self.topo("Balanço do mês",
                                              "Receitas + juros − despesas − cartões, mês a mês.")]

        # --- 4 cards (as mesmas 4 visões do Painel)
        subs = ["tudo o que foi lançado", "tudo o que foi lançado", "só o que já foi efetivado",
                "só o que já foi efetivado"]
        cards = []
        for col, sub in zip(b.colunas(), subs):
            v = col["balanco"]
            cards.append(self.mini(f"{col['titulo']} · {col['sub']}", brl(v), p.positivo if v >= 0 else p.negativo,
                                   sub))
        blocos.append(ft.Row(cards, spacing=16))

        # --- gráfico único
        janela, _ = self.serie()
        visoes = ["recebidos", "contratados"] if cls.visao == "dois" else [cls.visao]
        linhas = []
        legenda = []
        for v in visoes:
            cor = ROXO if v == "contratados" else g.AZUL_LINHA
            valores = [x.balanco(v) for x in janela]
            # com as duas linhas, só a primeira escreve valores (senão as etiquetas se sobrepõem)
            linhas.append(g.Linha(valores, cor, area=cls.visao != "dois", grossura=2.6, rotulos=v == visoes[0]))
            legenda.append((f"balanço com juros {v}", cor, "traco"))
            if cls.acumulado:
                soma, acum = 0, []
                for x in valores:
                    soma += x
                    acum.append(soma)
                cor_a = "#f59e0b" if v == "recebidos" else "#ec4899"
                linhas.append(g.Linha(acum, cor_a, grossura=1.8, pontos=False, rotulos=False))
                legenda.append((f"acumulado ({v})", cor_a, "traco"))
        colunas = []
        for x in janela:
            dados = [("Receitas", x.receitas), ("Juros recebidos", x.juros_recebidos),
                     ("Juros contratados", x.juros_contratados), ("Despesas", -x.despesas), ("Cartões", -x.cartoes),
                     ("Balanço recebido", x.balanco_recebido), ("Balanço contratado", x.balanco_contratado)]
            colunas.append(g.Coluna(x.mes, x.fase, [], g.dica_mes(x, dados)))
        grafico = g.Grafico(app, colunas, linhas=linhas, ao_clicar=self.abrir_mes, selecionado=m).montar()
        acum = ft.Container(ft.Row([
            ft.Icon(ft.Icons.STACKED_LINE_CHART_ROUNDED, size=16, color="#ffffff" if cls.acumulado else p.texto_2),
            ft.Text("Acumulado", size=12.5, weight=ft.FontWeight.W_700,
                    color="#ffffff" if cls.acumulado else p.texto_2)], spacing=6, tight=True),
            bgcolor="#f59e0b" if cls.acumulado else p.suave, border_radius=999, ink=True,
            padding=ft.Padding.symmetric(horizontal=13, vertical=8),
            tooltip="Liga ou desliga a linha do saldo acumulado desde o primeiro mês da tela",
            on_click=lambda e: self.filtrar(acumulado=not cls.acumulado))
        blocos.append(self.card_grafico(
            "Balanço mês a mês", "SHOW_CHART_ROUNDED", t.AZUL,
            [g.alternador(p, [("recebidos", "Juros recebidos"), ("contratados", "Juros contratados"),
                              ("dois", "Os dois")], cls.visao, lambda v: self.filtrar(visao=v)), acum],
            grafico,
            ft.Column([g.legenda(p, legenda),
                       ft.Text("passado = realizado (como fechou no último dia) · mês atual = planejado · "
                               "futuro = planejado (tracejado)", size=12, color=p.texto_3)],
                      spacing=6, horizontal_alignment=ft.CrossAxisAlignment.CENTER)))

        blocos.append(self.tabela(janela))
        return ft.Column(blocos, spacing=20)

    def tabela(self, janela: list[pn.PontoMes]) -> ft.Control:
        p, m = self.app.p, self.mes
        larguras = [None, 118, 128, 136, 124, 116, 140, 150]
        nomes = ["Mês", "Receitas", "Juros recebidos", "Juros contratados", "Despesas", "Cartões",
                 "Balanço recebido", "Balanço contratado"]

        def cel(texto, k, cor=None, peso=ft.FontWeight.W_700, tamanho=13):
            if texto == brl(0):
                cor, peso = p.texto_3, ft.FontWeight.W_500     # zero fica apagadinho
            return ft.Text(texto, size=tamanho, color=cor or p.texto, weight=peso, width=larguras[k],
                           text_align=ft.TextAlign.RIGHT if k else ft.TextAlign.LEFT, max_lines=1)

        cab = ft.Container(ft.Row(
            [ft.Container(cel(nomes[0], 0, p.texto_2, ft.FontWeight.W_600, 12), expand=True)]
            + [cel(nomes[k], k, p.texto_2, ft.FontWeight.W_600, 12) for k in range(1, 8)], spacing=8),
            padding=ft.Padding.symmetric(horizontal=16))
        linhas: list[ft.Control] = [cab]
        for x in janela:
            def sinal(v):
                return p.positivo if v >= 0 else p.negativo
            selo = []
            if x.fase == "atual":
                selo.append(t.pilula("atual", t.AZUL, solida=True, tamanho=10.5))
            elif x.fase == "futuro":
                selo.append(ft.Text("previsto", size=11, color=p.texto_3))
            nome = ft.Row([ft.Text(g.rotulo_mes(x.mes), size=13, weight=ft.FontWeight.W_800, color=p.texto)] + selo,
                          spacing=6, tight=True)
            linhas.append(ft.Container(ft.Row(
                [ft.Container(nome, expand=True),
                 cel(brl(x.receitas), 1, p.positivo), cel(brl(x.juros_recebidos), 2, p.positivo),
                 cel(brl(x.juros_contratados), 3, p.positivo), cel(brl(-x.despesas), 4, p.negativo),
                 cel(brl(-x.cartoes), 5, p.negativo), cel(brl(x.balanco_recebido), 6, sinal(x.balanco_recebido)),
                 cel(brl(x.balanco_contratado), 7, sinal(x.balanco_contratado))], spacing=8),
                bgcolor=t.alfa(t.AZUL, 0.10) if x.mes == m else p.suave, border_radius=999, height=40,
                padding=ft.Padding.symmetric(horizontal=16), ink=True, on_click=lambda e, mm=x.mes: self.abrir_mes(mm),
                opacity=0.75 if x.fase == "futuro" else 1))
        return t.card(p, ft.Column([t.titulo_card(p, "TABLE_ROWS_ROUNDED", t.AZUL, "Mês a mês em números",
                                                  ft.Text("os mesmos 12 meses do gráfico · clique num mês para abri-lo",
                                                          size=12, color=p.texto_3))] + linhas, spacing=6),
                      padding=22)
