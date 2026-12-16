"""Painel: o mês de bater o olho (termômetros, balanço em 4 visões, faturas, investimentos, saúde, saldo por mês)."""

import flet as ft

from lastro import cartoes as ct
from lastro import contas
from lastro import emprestimos as em
from lastro import orcamento as orc
from lastro import painel as pn
from lastro.banco import gravar_config, ler_config
from lastro.datas import mes_atual, mes_extenso
from lastro.dinheiro import brl
from lastro.ui import tema as t
from lastro.ui.tela_lancamentos import seletor_mes

ROXO = "#a855f7"
CARDS = [("termometros", "Termômetros do saldo do mês"), ("contas", "Saldo nas contas hoje"),
         ("balanco", "Balanço do mês"), ("faturas", "Faturas do mês"), ("investimentos", "Investimentos"),
         ("saude", "Saúde financeira"), ("saldo_mes", "Saldo por mês"), ("categorias", "Categorias × orçamento")]
COR_FATURA = {"Paga": t.VERDE, "Atrasada": t.VERMELHO, "Fechada": t.AMARELO, "Vence hoje": t.AMARELO,
              "Parcial": t.AMARELO, "Aberta": t.AZUL, "Sem fatura": "#64748b"}
COR_NIVEL = {2: t.VERDE, 1: t.AMARELO, 0: t.VERMELHO, None: "#94a3b8"}
ICONE_SAUDE = {"sobra": "SAVINGS_ROUNDED", "reserva": "SHIELD_ROUNDED", "dividas": "BALANCE_ROUNDED",
               "patrimonio": "ROCKET_LAUNCH_ROUNDED"}


def curto(c: int) -> str:
    """Reais sem centavos: 216000 -> 2.160."""
    return f"{round(c / 100):,}".replace(",", ".")


class TelaPainel:
    mes = mes_atual()

    def __init__(self, app):
        self.app = app

    def ocultos(self) -> set[str]:
        return {x for x in ler_config(self.app.con, "painel_ocultos", "").split(",") if x}

    def montar(self) -> ft.Control:
        app, p, con, cls = self.app, self.app.p, self.app.con, TelaPainel
        m = cls.mes
        itens = ct.itens_do_mes_com_cartoes(con, m)
        b = pn.balanco(con, m, itens)
        esconder = self.ocultos()
        topo = ft.Row([
            ft.Column([ft.Text("Painel", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("O seu mês de bater o olho.", color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([seletor_mes(app, m, self.trocar_mes),
                    t.botao_secundario(p, "Personalizar", lambda e: self.personalizar(), "TUNE_ROUNDED")],
                   spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        blocos: list[ft.Control] = [topo]

        linha1 = []
        if "termometros" not in esconder:
            cols = b.colunas()
            linha1 += [self.termometro("juros recebidos", cols[0], b, [t.AZUL_MARINHO, t.AZUL_MARINHO_2]),
                       self.termometro("juros contratados", cols[1], b, ["#0f1d3d", "#1d4b85"])]
        if "contas" not in esconder:
            linha1.append(self.card_contas())
        if linha1:
            blocos.append(ft.Row(linha1, spacing=20, vertical_alignment=ft.CrossAxisAlignment.START))

        linha2 = []
        if "balanco" not in esconder:
            linha2.append(self.card_balanco(b))
        if "faturas" not in esconder:
            linha2.append(self.card_faturas(m, cheio="balanco" in esconder))
        if linha2:
            blocos.append(ft.Row(linha2, spacing=20, vertical_alignment=ft.CrossAxisAlignment.START))
        if "investimentos" not in esconder:
            blocos.append(self.card_investimentos(m))
        if "saude" not in esconder:
            blocos.append(self.card_saude(m))
        linha5 = []
        if "saldo_mes" not in esconder:
            linha5.append(self.card_saldo_mes(int(m[:4])))
        if "categorias" not in esconder:
            linha5.append(self.card_categorias(m, cheio="saldo_mes" in esconder))
        if linha5:
            blocos.append(ft.Row(linha5, spacing=20, vertical_alignment=ft.CrossAxisAlignment.START))
        return ft.Column(blocos, spacing=20)

    def trocar_mes(self, m: str) -> None:
        TelaPainel.mes = m
        self.app.recarregar()

    # ------------------------------------------------------------ linha 1
    def termometro(self, etiqueta: str, col: dict, b: pn.Balanco, cores: list[str]) -> ft.Control:
        saldo = col["balanco"]
        pct = b.percentual_efetivado
        entra = col["receitas"] + col["juros"]
        sai = col["despesas"] + col["cartoes"]
        return ft.Container(
            expand=True, padding=24, border_radius=30, height=228, ink=True,
            on_click=lambda e: self.app.ir("lancamentos"),
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT, colors=cores),
            content=ft.Column([
                ft.Row([t.selo_icone("THERMOSTAT_ROUNDED", "#ffffff", 32, 11),
                        ft.Text("Saldo do mês", color="#ffffff", weight=ft.FontWeight.W_700, size=15),
                        t.pilula(etiqueta, "#ffffff", tamanho=11)], spacing=10),
                ft.Text(("Sobram " if saldo >= 0 else "Faltam ") + brl(abs(saldo)), size=32,
                        weight=ft.FontWeight.W_800, color="#ffffff", max_lines=1),
                ft.Text(f"Planejado: entra {brl(entra)} · sai {brl(sai)}", color=t.alfa("#ffffff", 0.8), size=12.5),
                ft.Container(ft.Row([
                    ft.Container(bgcolor="#34d399", expand=max(int(pct * 1000), 1), border_radius=999),
                    ft.Container(expand=max(int((1 - pct) * 1000), 1)),
                ], spacing=0), height=12, bgcolor=t.alfa("#ffffff", 0.2), border_radius=999, padding=2),
                ft.Row([ft.Text(f"● {round(pct * 100)}% efetivado", color="#a7f3d0", size=12.5),
                        ft.Text(f"● {100 - round(pct * 100)}% a efetivar", color=t.alfa("#ffffff", 0.7), size=12.5)],
                       spacing=16),
            ], spacing=10),
        )

    def card_contas(self) -> ft.Control:
        app, p, con = self.app, self.app.p, self.app.con
        r = contas.resumo(con)
        lista = contas.listar(con)
        pilulas = [ft.Container(ft.Row([ft.Text(c.nome, size=12, color=p.texto_2),
                                        ft.Text(brl(contas.saldo(con, c.id)), size=12, weight=ft.FontWeight.W_700,
                                                color=p.texto)], spacing=6, tight=True),
                                bgcolor=p.suave, border_radius=999,
                                padding=ft.Padding.symmetric(horizontal=12, vertical=6)) for c in lista[:4]]
        return t.card(p, ft.Column([
            t.titulo_card(p, "ACCOUNT_BALANCE_ROUNDED", "#34d399", "Saldo nas contas hoje",
                          ft.TextButton("Contas", on_click=lambda e: app.ir("contas"))),
            ft.Text(brl(r["total"]), size=30, weight=ft.FontWeight.W_800, color=p.texto),
            ft.Row([ft.Text("Previsto no fim do mês:", size=12.5, color=p.texto_2),
                    ft.Text(brl(r["previsto_fim_mes"] + r["fora"]), size=12.5, weight=ft.FontWeight.W_700,
                            color=p.positivo if r["previsto_fim_mes"] + r["fora"] >= 0 else p.negativo)], spacing=4),
            ft.Row(pilulas, wrap=True, spacing=6, run_spacing=6) if pilulas else
            ft.Text("Nenhuma conta cadastrada ainda.", size=12.5, color=p.texto_2),
        ], spacing=8), padding=22, width=420, height=228)

    # ------------------------------------------------------------ linha 2
    def card_balanco(self, b: pn.Balanco) -> ft.Control:
        app, p = self.app, self.app.p
        cols = b.colunas()
        w_nome, w = 175, 118

        def cab():
            return ft.Container(ft.Row(
                [ft.Container(width=w_nome)] +
                [ft.Column([ft.Text(c["titulo"], size=12, weight=ft.FontWeight.W_700, color=p.texto_2),
                            ft.Text(c["sub"], size=10.5, color=p.texto_3)], spacing=0, width=w,
                           horizontal_alignment=ft.CrossAxisAlignment.END) for c in cols], spacing=8),
                padding=ft.Padding.symmetric(horizontal=14))

        def linha(nome, chave, sinal, destaque=False):
            celulas = []
            for c in cols:
                v = c[chave] * sinal
                cor = p.positivo if v > 0 else (p.negativo if v < 0 else p.texto_2)
                celulas.append(ft.Text(brl(v, True) if destaque else (brl(v) if v >= 0 else brl(v, True)),
                                       size=15 if destaque else 13, weight=ft.FontWeight.W_800 if destaque
                                       else ft.FontWeight.W_700, color=cor, width=w, text_align=ft.TextAlign.RIGHT))
            return ft.Container(ft.Row([ft.Text(nome, size=14 if destaque else 13, color=p.texto, width=w_nome,
                                                weight=ft.FontWeight.W_800 if destaque else ft.FontWeight.W_500)]
                                       + celulas, spacing=8),
                                bgcolor=t.alfa(t.VERDE, 0.10) if destaque else p.suave, border_radius=999,
                                padding=ft.Padding.symmetric(horizontal=14, vertical=11 if destaque else 9))
        return t.card(p, ft.Column([
            t.titulo_card(p, "BALANCE_ROUNDED", t.AZUL, "Balanço do mês",
                          ft.TextButton("Lançamentos", on_click=lambda e: app.ir("lancamentos"))),
            cab(), linha("Receitas", "receitas", 1), linha("Juros de investimentos", "juros", 1),
            linha("Despesas", "despesas", -1), linha("Cartões (sua parte)", "cartoes", -1),
            linha("Balanço", "balanco", 1, True)], spacing=7), padding=22, expand=True)

    def card_faturas(self, mes: str, cheio: bool = False) -> ft.Control:
        app, p, con = self.app, self.app.p, self.app.con
        linhas: list[ft.Control] = []
        for f in ct.faturas_do_mes(con, mes):
            sit = f.situacao()
            if sit == "Sem fatura":
                continue
            linhas.append(ft.Container(ft.Row([
                ft.Container(width=10, height=10, border_radius=999, bgcolor=f.cartao.cor),
                ft.Text(f.cartao.nome, size=13.5, weight=ft.FontWeight.W_600, color=p.texto, expand=True),
                t.pilula(sit, COR_FATURA.get(sit, "#64748b"), tamanho=11),
                ft.Text(brl(max(0, f.total)), size=13.5, weight=ft.FontWeight.W_800, color=p.texto, width=110,
                        text_align=ft.TextAlign.RIGHT)], spacing=10),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=16, vertical=10)))
        if not linhas:
            linhas.append(ft.Text("Nenhuma fatura neste mês.", size=13, color=p.texto_2))
        tc = pn.termometro_cartao(con, mes)

        def mini(icone, titulo, antes, depois, sub_antes, sub_depois, cor):
            if antes is None:
                valor, sub = brl(depois), f"hoje · {sub_depois}"
            else:
                dif = depois - antes
                seta = "↓" if dif < 0 else ("↑" if dif > 0 else "=")
                valor = f"{brl(antes)} → {brl(depois)}"
                sub = f"dia 1º → hoje · {seta} {brl(abs(dif))}" if not sub_antes else \
                    f"{sub_antes} → {sub_depois} · {seta} {brl(abs(dif))}"
            return ft.Container(ft.Column([
                ft.Row([ft.Icon(t.icone(icone), size=15, color=cor),
                        ft.Text(titulo, size=12, weight=ft.FontWeight.W_700, color=p.texto_2)], spacing=6),
                ft.Text(valor, size=14, weight=ft.FontWeight.W_800, color=p.texto, max_lines=1),
                ft.Text(sub, size=11.5, color=p.texto_2)], spacing=3),
                bgcolor=t.alfa(cor, 0.10), border_radius=20, padding=14, expand=True)
        termo = ft.Row([
            mini("CREDIT_SCORE_ROUNDED", "Dívida do cartão (sua parte)", tc.divida_inicio, tc.divida_hoje, "", "sua parte",
                 "#0ea5e9"),
            mini("EXTENSION_ROUNDED", "Parceladas ativas", tc.parceladas_inicio, tc.parceladas_hoje,
                 f"{tc.parceladas_qtd_inicio} compras" if tc.parceladas_qtd_inicio is not None else "",
                 f"{tc.parceladas_qtd_hoje} compras", "#ec4899")], spacing=10)
        return t.card(p, ft.Column([
            t.titulo_card(p, "CREDIT_CARD_ROUNDED", "#14b8a6", "Faturas do mês",
                          ft.TextButton("Cartões", on_click=lambda e: app.ir("cartoes")))] + linhas + [termo],
            spacing=8), padding=22, **({"expand": True} if cheio else {"width": 480}))

    # ------------------------------------------------------------ investimentos
    def card_investimentos(self, m: str) -> ft.Control:
        app, p, con = self.app, self.app.p, self.app.con
        previsto, recebido = em.previsto_no_mes(con, m), em.recebido_no_mes(con, m)
        contratado, rec_juros = em.juros_contratados(con, m), em.juros_recebidos(con, m)
        ano_c, ano_r = em.juros_contratados(con, f"{m[:4]}-01", m), em.juros_recebidos(con, f"{m[:4]}-01", m)
        ativos = em.listar(con, so_ativos=True)
        atrasos = em.em_atraso(con)
        novos = [e for e in em.listar(con) if e.data[:7] == m and not e.origem_id]
        pct = min(1, recebido / previsto) if previsto else 0

        def tile(icone, cor, titulo, valor, sub, cor_valor=None, barra=None):
            itens = [ft.Row([t.selo_icone(icone, cor, 26, 9),
                             ft.Text(titulo, size=12.5, weight=ft.FontWeight.W_700, color=p.texto_2)], spacing=8),
                     valor if isinstance(valor, ft.Control) else
                     ft.Text(valor, size=21, weight=ft.FontWeight.W_800, color=cor_valor or p.texto, max_lines=1)]
            if barra is not None:
                itens.append(ft.Container(ft.Row([
                    ft.Container(bgcolor=cor, expand=max(int(barra * 1000), 1), border_radius=999),
                    ft.Container(expand=max(int((1 - barra) * 1000), 1))], spacing=0),
                    height=8, bgcolor=p.suave, border_radius=999))
            itens.append(ft.Text(sub, size=11.5, color=p.texto_2))
            return ft.Container(ft.Column(itens, spacing=8), bgcolor=t.alfa(cor, 0.08), border_radius=22, padding=16,
                                expand=True, height=128)
        juros = ft.Row([ft.Text(brl(contratado), size=19, weight=ft.FontWeight.W_800, color=p.texto),
                        ft.Text("|", size=19, color=p.texto_3),
                        ft.Text(brl(rec_juros), size=19, weight=ft.FontWeight.W_800, color=p.positivo)], spacing=6)
        return t.card(p, ft.Column([
            t.titulo_card(p, "TRENDING_UP_ROUNDED", ROXO, f"Investimentos · {mes_extenso(m).split()[0].lower()}",
                          ft.TextButton("Investimentos", on_click=lambda e: app.ir("investimentos"))),
            ft.Row([
                tile("ACCOUNT_BALANCE_WALLET_ROUNDED", ROXO, "Carteira a receber", brl(em.carteira(con)),
                     f"{len(ativos)} contrato(s) · {len(atrasos)} em atraso"),
                tile("EVENT_ROUNDED", t.AZUL, "Previsto no mês", brl(previsto),
                     f"faltam {brl(max(0, previsto - recebido))}" if previsto else "nada vence no mês"),
                tile("CHECK_CIRCLE_ROUNDED", t.VERDE, "Recebido no mês", brl(recebido),
                     f"{round(pct * 100)}% do previsto" if previsto else "", p.positivo, pct),
                tile("HANDSHAKE_ROUNDED", t.AMARELO, "Emprestado no mês", brl(em.emprestado_no_mes(con, m)),
                     f"{len(novos)} contrato(s) novo(s)"),
                tile("PERCENT_ROUNDED", "#ec4899", "Juros contratado | recebido", juros,
                     f"No ano: {brl(ano_c)} | {brl(ano_r)}"),
            ], spacing=12)], spacing=14), padding=22)

    # ------------------------------------------------------------ saúde
    def card_saude(self, m: str) -> ft.Control:
        p = self.app.p
        s = pn.saude(self.app.con, m)
        frase, cor_nome = s.veredito
        cor_nota = {"verde": t.VERDE, "amarelo": t.AMARELO, "vermelho": t.VERMELHO}.get(cor_nome, "#64748b")
        pilulas = []
        for i in s.indicadores:
            cor = COR_NIVEL[i.nivel]
            pilulas.append(ft.Container(ft.Row([
                ft.Container(ft.Icon(t.icone(ICONE_SAUDE[i.chave]), color=cor, size=20), width=40, height=40,
                             border_radius=999, bgcolor=t.alfa(cor, 0.16), alignment=ft.Alignment.CENTER),
                ft.Column([ft.Text(i.texto, size=17, weight=ft.FontWeight.W_800, color=p.texto),
                           ft.Text(i.rotulo, size=11.5, color=p.texto_2)], spacing=0)], spacing=10),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=12, right=18, top=10, bottom=10),
                expand=True, tooltip=i.explicacao))
        nota = ft.Container(ft.Row([
            ft.Text(s.nota, size=30, weight=ft.FontWeight.W_800, color="#ffffff"),
            ft.Text(frase, size=13, weight=ft.FontWeight.W_700, color="#ffffff", width=90)], spacing=10,
            alignment=ft.MainAxisAlignment.CENTER),
            gradient=ft.LinearGradient(colors=[cor_nota, t.alfa(cor_nota, 0.75)]), border_radius=999,
            padding=ft.Padding.symmetric(horizontal=22, vertical=10), width=200, height=62,
            on_click=lambda e: self.app.ir("analise"), ink=True, tooltip="Ver a Análise do mês")
        return t.card(p, ft.Column([
            t.titulo_card(p, "FAVORITE_ROUNDED", t.VERDE, "Saúde financeira",
                          ft.Text("passe o mouse para ver a conta", size=11.5, color=p.texto_3)),
            ft.Row(pilulas + [nota], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)], spacing=14),
            padding=22)

    # ------------------------------------------------------------ linha 5
    def card_saldo_mes(self, ano: int) -> ft.Control:
        p = self.app.p
        linhas_mes = pn.meses_com_movimento(pn.saldo_por_mes(self.app.con, ano))
        w = 138

        def cel(v, cor, sinal=False, peso=ft.FontWeight.W_700, tam=13):
            return ft.Text(brl(v, True) if sinal and v else brl(v), size=tam, weight=peso,
                           color=cor if v else p.texto_3, width=w,
                           text_align=ft.TextAlign.RIGHT)

        def cor_bal(v):
            return p.positivo if v >= 0 else p.negativo
        cab = ft.Container(ft.Row([
            ft.Text("Mês", size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=165)] +
            [ft.Text(x, size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=w, text_align=ft.TextAlign.RIGHT)
             for x in ("Receitas", "Despesas + cartões", "Balanço recebido", "Balanço contratado")], spacing=8),
            padding=ft.Padding.symmetric(horizontal=14))
        linhas: list[ft.Control] = [cab]
        for l in linhas_mes:
            nome = ft.Row([ft.Text(mes_extenso(l.mes).lower(), size=13, weight=ft.FontWeight.W_600, color=p.texto)]
                          + ([t.pilula("previsto", t.AZUL, solida=True, tamanho=10)] if l.previsto else []),
                          spacing=6, width=165)
            linhas.append(ft.Container(ft.Row([
                nome, cel(l.receitas, p.positivo), cel(-l.saidas, p.negativo, True),
                cel(l.balanco_recebido, cor_bal(l.balanco_recebido), True),
                cel(l.balanco_contratado, cor_bal(l.balanco_contratado), True)], spacing=8),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=14), height=40))
        if linhas_mes:
            tr, ts = sum(l.receitas for l in linhas_mes), sum(l.saidas for l in linhas_mes)
            br_, bc = sum(l.balanco_recebido for l in linhas_mes), sum(l.balanco_contratado for l in linhas_mes)
            linhas.append(ft.Container(ft.Row([
                ft.Text("Total do ano", size=14, weight=ft.FontWeight.W_800, color=p.texto, width=165),
                cel(tr, p.positivo, peso=ft.FontWeight.W_800), cel(-ts, p.negativo, True, ft.FontWeight.W_800),
                cel(br_, cor_bal(br_), True, ft.FontWeight.W_800), cel(bc, cor_bal(bc), True, ft.FontWeight.W_800)],
                spacing=8), bgcolor=t.alfa(t.VERDE, 0.10), border_radius=999,
                padding=ft.Padding.symmetric(horizontal=14, vertical=11)))
        else:
            linhas.append(ft.Text("Nenhum movimento neste ano.", size=13, color=p.texto_2))
        rotulo = f"{mes_extenso(linhas_mes[0].mes)[:3].lower()} → dez {ano}" if linhas_mes else str(ano)
        return t.card(p, ft.Column([t.titulo_card(p, "CALENDAR_MONTH_ROUNDED", t.AZUL, "Saldo por mês",
                                                  t.pilula(rotulo, t.AZUL))] + linhas, spacing=7),
                      padding=22, expand=True)

    def card_categorias(self, m: str, cheio: bool = False) -> ft.Control:
        app, p = self.app, self.app.p
        lista = [l for l in orc.painel(app.con, m) if l.limite]
        lista.sort(key=lambda l: -l.percentual)
        cores = {"verde": t.VERDE, "amarelo": t.AMARELO, "vermelho": t.VERMELHO}
        linhas: list[ft.Control] = []
        for l in lista[:12]:
            frac = min(1, l.percentual)
            cor = cores[l.cor_barra]
            linhas.append(ft.Row([
                t.selo_icone(l.icone, l.cor, 32, 10),
                ft.Text(l.nome.split(" › ")[-1], size=13, weight=ft.FontWeight.W_600, color=p.texto, width=110,
                        max_lines=1),
                ft.Container(ft.Row([ft.Container(bgcolor=cor, expand=max(int(frac * 1000), 1), border_radius=999),
                                     ft.Container(expand=max(int((1 - frac) * 1000), 1))], spacing=0),
                             height=10, bgcolor=p.suave, border_radius=999, expand=True),
                ft.Text(f"{curto(l.usado)} / {curto(l.disponivel)}", size=12.5, color=p.texto_2, width=100,
                        text_align=ft.TextAlign.RIGHT)], spacing=10))
        if not linhas:
            linhas.append(ft.Text("Defina limites no Orçamento para acompanhar aqui.", size=13, color=p.texto_2))
        return t.card(p, ft.Column([t.titulo_card(p, "TRACK_CHANGES_ROUNDED", t.AMARELO, "Categorias × orçamento",
                                                  ft.TextButton("Orçamento", on_click=lambda e: app.ir("orcamento")))]
                                   + linhas, spacing=10), padding=22,
                      **({"expand": True} if cheio else {"width": 440}))

    # ------------------------------------------------------------ personalizar
    def personalizar(self) -> None:
        app, p = self.app, self.app.p
        esconder = self.ocultos()
        chaves = {}
        linhas = []
        for chave, nome in CARDS:
            s = ft.Switch(label=nome, value=chave not in esconder, active_color=t.AZUL)
            chaves[chave] = s
            linhas.append(s)

        def salvar(e):
            ocultos = [k for k, s in chaves.items() if not s.value]
            gravar_config(app.con, "painel_ocultos", ",".join(ocultos))
            app.page.pop_dialog()
            app.recarregar()

        app.page.show_dialog(t.dialogo(p, "Personalizar o Painel", ft.Column(
            [ft.Text("Escolha o que aparece no Painel.", size=13, color=p.texto_2)] + linhas, spacing=8, tight=True),
            [ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
             t.botao_primario("Salvar", salvar, "SAVE_ROUNDED")], largura=420))
