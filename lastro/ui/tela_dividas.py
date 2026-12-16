"""Tela Dívidas: financiamentos, consórcios, empréstimos e dívidas de família."""

import flet as ft

from lastro import dividas as dv
from lastro.datas import br, data_no_mes, hoje_iso, mes_atual, mes_extenso, somar_meses
from lastro.dinheiro import brl, para_centavos
from lastro.ui import formularios_divida as fd
from lastro.ui import tema as t
from lastro.ui.formularios import _dropdown, _pilulas

LARANJA = "#f97316"


class TelaDividas:
    aba = "dividas"
    sim_divida: int | None = None
    sim_valor = ""
    sim_modo = "prazo"

    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p, cls, con = self.app, self.app.p, TelaDividas, self.app.con
        topo = ft.Row([
            ft.Column([ft.Text("Dívidas", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("O que você deve: quanto falta, quanto paga de juros e quando termina.",
                               color=p.texto_2, size=13.5)], spacing=2),
            t.botao_primario("Nova dívida", lambda e: fd.abrir_divida(app), cor=t.AZUL),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        dividas = dv.listar(con)
        encerradas = [d for d in dv.listar(con, incluir_encerradas=True) if not d.ativa]
        if not dividas and not encerradas:
            return ft.Column([topo, t.vazio(
                p, "TRENDING_DOWN_ROUNDED", "Nenhuma dívida cadastrada",
                "Cadastre financiamentos, consórcios, empréstimos e dívidas de família. O app separa juros e "
                "amortização, mostra quando cada uma termina e quanto você economiza adiantando.",
                t.botao_primario("Cadastrar dívida", lambda e: fd.abrir_divida(app)))], spacing=18)

        mes = mes_atual()
        total = dv.total_devido(con)
        pago, juros = dv.pago_no_mes(con, mes), dv.juros_pagos(con, mes)
        previsto = sum(i.valor for i in dv.itens_previstos(con, mes))
        prox = dv.proxima_quitacao(con)
        juros_futuros = sum(dv.quitacao(con, d)[1] for d in dividas)
        cards = ft.Row([
            self.mini("ACCOUNT_BALANCE_ROUNDED", LARANJA, "Total devido", brl(total),
                      f"{len(dividas)} dívida(s) em aberto", destaque=True),
            self.mini("CHECK_CIRCLE_ROUNDED", t.VERDE, "Pago no mês", brl(pago),
                      f"falta pagar {brl(previsto)}" if previsto else "tudo pago neste mês"),
            self.mini("PERCENT_ROUNDED", t.VERMELHO, "Juros do mês", brl(juros),
                      f"até o fim: {brl(juros_futuros)} de juros"),
            self.mini("FLAG_ROUNDED", t.AZUL, "Próxima quitação",
                      mes_extenso(prox[1]) if prox else "—", prox[0].nome if prox else "sem previsão"),
        ], spacing=16)

        def aba(chave, rotulo, nome_icone):
            ativo = cls.aba == chave
            return ft.Container(ft.Row([ft.Icon(t.icone(nome_icone), size=16, color="#ffffff" if ativo else p.texto_2),
                                        ft.Text(rotulo, size=13.5, weight=ft.FontWeight.W_700,
                                                color="#ffffff" if ativo else p.texto_2)], spacing=6, tight=True),
                                padding=ft.Padding.symmetric(horizontal=16, vertical=9), border_radius=999,
                                bgcolor=t.AZUL_MARINHO_2 if ativo else None, ink=True,
                                on_click=lambda e: self.ir_aba(chave))
        abas = ft.Container(ft.Row([aba("dividas", "Minhas dívidas", "LIST_ALT_ROUNDED"),
                                    aba("projecao", "Projeção", "TIMELINE_ROUNDED"),
                                    aba("simulador", "Simulador de amortização", "SAVINGS_ROUNDED")],
                                   spacing=2, tight=True), bgcolor=p.card, border_radius=999, padding=5)
        corpo = {"dividas": lambda: self.aba_lista(dividas, encerradas),
                 "projecao": lambda: self.aba_projecao(dividas),
                 "simulador": lambda: self.aba_simulador(dividas)}[cls.aba]()
        return ft.Column([topo, cards, ft.Row([abas]), corpo], spacing=18)

    def mini(self, nome_icone, cor, titulo, valor, sub, destaque=False):
        p = self.app.p
        cor_txt = "#ffffff" if destaque else p.texto
        conteudo = ft.Column([
            ft.Row([t.selo_icone(nome_icone, "#ffffff" if destaque else cor, 30, 10),
                    ft.Text(titulo, size=13.5, weight=ft.FontWeight.W_700, color=cor_txt)], spacing=10),
            ft.Text(valor, size=21, weight=ft.FontWeight.W_800, color=cor_txt, max_lines=1),
            ft.Text(sub, size=12, color=t.alfa("#ffffff", 0.75) if destaque else p.texto_2, max_lines=2)], spacing=6)
        if destaque:
            return ft.Container(conteudo, padding=20, border_radius=28, height=140, expand=True,
                                gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                                           colors=[t.AZUL_MARINHO, t.AZUL_MARINHO_2]))
        return ft.Container(t.card(p, conteudo, padding=20, height=140), expand=True)

    def ir_aba(self, chave: str) -> None:
        TelaDividas.aba = chave
        self.app.recarregar()

    # ------------------------------------------------------------ lista
    def aba_lista(self, dividas, encerradas) -> ft.Control:
        p = self.app.p
        cards = [self.card_divida(d) for d in dividas]
        if not cards:
            cards.append(t.card(p, ft.Text("Nenhuma dívida em aberto.", color=p.texto_2), padding=22))
        if encerradas:
            cards.append(t.card(p, ft.Column(
                [t.titulo_card(p, "TASK_ALT_ROUNDED", t.VERDE, "Quitadas ou encerradas")]
                + [ft.Row([ft.Text(d.nome, color=p.texto, weight=ft.FontWeight.W_600, expand=True),
                           ft.Text(dv.TIPOS[d.tipo], color=p.texto_2, size=12.5),
                           ft.TextButton("Reabrir", on_click=lambda e, d=d: self.reabrir(d))])
                   for d in encerradas], spacing=6), padding=20))
        return ft.Column(cards, spacing=14)

    def card_divida(self, d: dv.Divida) -> ft.Control:
        app, p, con = self.app, self.app.p, self.app.con
        nome_icone, cor = dv.ICONES.get(d.tipo, dv.ICONES["outro"])
        s = dv.saldo(con, d)
        hoje = hoje_iso()
        prox = dv.proxima_parcela(con, d, hoje)
        pagas = dv.parcelas_pagas_total(con, d)
        q, juros_rest = dv.quitacao(con, d)
        sub = [dv.TIPOS[d.tipo]]
        if d.credor:
            sub.append(d.credor)
        if d.taxa:
            sub.append(dv.taxa_texto(d.taxa))
        if d.tipo in ("financiamento", "emprestimo"):
            sub.append("SAC" if d.sistema == "sac" else "Price")
        if not d.entra_balanco:
            sub.append("fora do balanço")

        # progresso: por parcelas quando tem prazo; senão pelo quanto já abateu
        if d.parcelas_totais:
            frac = min(1, pagas / d.parcelas_totais)
            rot_prog = f"Parcela {pagas} de {d.parcelas_totais}"
        else:
            base = max(d.saldo_inicial, s, 1)
            frac = max(0, min(1, 1 - s / base))
            rot_prog = f"Já abateu {brl(max(0, d.saldo_inicial - s))} desde {br(d.data_saldo)}"
        if d.tipo == "consorcio":
            pago_total = d.ja_pago + sum(m["amortizacao"] for m in dv.movimentos(con, d.id))
            rot_prog += f" · já pagou {brl(pago_total)}" + (f" de {brl(d.carta)} de carta" if d.carta else "")
        barra = ft.Row([ft.Container(height=10, bgcolor=t.VERDE, border_radius=999, expand=max(1, round(frac * 1000))),
                        ft.Container(height=10, bgcolor=p.suave, border_radius=999,
                                     expand=max(1, 1000 - round(frac * 1000)))], spacing=0)

        pago_mes = any(m["tipo"] == "pagamento" and m["data"][:7] == mes_atual() for m in dv.movimentos(con, d.id))
        if d.tipo == "familia":
            linha_prox = f"Juros que já correram: {brl(prox.juros)}"
            if d.valor_parcela:
                linha_prox += f" · costuma pagar {brl(d.valor_parcela)}"
        else:
            mes_prox = max(somar_meses(mes_atual(), 1) if pago_mes else mes_atual(), dv.primeiro_vencimento(d))
            linha_prox = ("Parcela deste mês paga · próxima " if pago_mes else "Parcela ") + \
                f"{brl(prox.valor)} vence {br(data_no_mes(mes_prox, d.dia))}"
            if prox.juros and not pago_mes:
                linha_prox += f" (juros {brl(prox.juros)} + abate {brl(prox.amortizacao)}"
                linha_prox += f" + seguros {brl(prox.encargos)})" if prox.encargos else ")"
        if q:
            fim = f"Termina em {mes_extenso(q)}" + (f" · ainda vai pagar {brl(juros_rest)} de juros" if juros_rest else "")
        else:
            fim = "Sem previsão de término (informe quanto costuma pagar)" if d.tipo == "familia" else ""
        aviso = dv.aviso_familia(con, d)

        acoes = [ft.PopupMenuItem(content=ft.Text("Amortização extra"), icon=ft.Icons.SAVINGS_ROUNDED,
                                  on_click=lambda e: fd.abrir_amortizar(app, d.id)),
                 ft.PopupMenuItem(content=ft.Text("Corrigir saldo pelo extrato"), icon=ft.Icons.TUNE_ROUNDED,
                                  on_click=lambda e: fd.abrir_corrigir(app, d.id)),
                 ft.PopupMenuItem(content=ft.Text("Histórico e desfazer"), icon=ft.Icons.HISTORY_ROUNDED,
                                  on_click=lambda e: fd.abrir_historico(app, d.id)),
                 ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                  on_click=lambda e: fd.abrir_divida(app, d.id)),
                 ft.PopupMenuItem(content=ft.Text("Marcar como quitada"), icon=ft.Icons.TASK_ALT_ROUNDED,
                                  on_click=lambda e: self.encerrar(d))]
        if not dv.movimentos(con, d.id):
            acoes.append(ft.PopupMenuItem(content=ft.Text("Excluir (cadastrada errado)"), icon=ft.Icons.DELETE_ROUNDED,
                                          on_click=lambda e: self.excluir(d)))
        botao = ft.Container(ft.Text("Pagar", size=12.5, weight=ft.FontWeight.W_700, color=t.VERDE),
                             border=ft.Border.all(1.5, t.VERDE), border_radius=999, ink=True, width=84,
                             alignment=ft.Alignment.CENTER, padding=ft.Padding.symmetric(vertical=6),
                             on_click=lambda e: fd.abrir_pagar(app, d.id), visible=s > 0)
        cabeca = ft.Row([
            ft.Row([t.selo_icone(nome_icone, cor, 44, 15),
                    ft.Column([ft.Text(d.nome, size=16, weight=ft.FontWeight.W_800, color=p.texto),
                               ft.Text(" · ".join(sub), size=12.5, color=p.texto_2)], spacing=1)], spacing=12,
                   expand=True),
            ft.Column([ft.Text("saldo devedor", size=11.5, color=p.texto_2),
                       ft.Text(brl(s), size=19, weight=ft.FontWeight.W_800, color=p.negativo)], spacing=0,
                      horizontal_alignment=ft.CrossAxisAlignment.END),
            ft.Container(botao, width=92, alignment=ft.Alignment.CENTER),
            ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=acoes),
        ], spacing=10)
        itens = [cabeca,
                 ft.Row([ft.Text(rot_prog, size=12.5, color=p.texto_2, weight=ft.FontWeight.W_600),
                         ft.Text(f"{frac * 100:.0f}%", size=12.5, color=p.texto_2)],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                 barra,
                 ft.Row([ft.Text(linha_prox, size=13, color=p.texto, expand=True),
                         ft.Text(fim, size=12.5, color=p.texto_2)], spacing=12)]
        if aviso:
            itens.append(ft.Container(ft.Row([ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=t.AMARELO, size=18),
                                              ft.Text(aviso, size=12.5, color=p.texto, expand=True)], spacing=8),
                                      bgcolor=t.alfa(t.AMARELO, 0.12), border_radius=14,
                                      padding=ft.Padding.symmetric(horizontal=12, vertical=8)))
        return t.card(p, ft.Column(itens, spacing=10), padding=20)

    def encerrar(self, d: dv.Divida) -> None:
        dv.encerrar(self.app.con, d.id)
        t.aviso(self.app.page, f"{d.nome} marcada como quitada.")
        self.app.recarregar()

    def reabrir(self, d: dv.Divida) -> None:
        dv.encerrar(self.app.con, d.id, ativa=True)
        self.app.recarregar()

    def excluir(self, d: dv.Divida) -> None:
        app = self.app

        def sim(e):
            dv.excluir(app.con, d.id)
            app.page.pop_dialog()
            t.aviso(app.page, "Dívida excluída.")
            app.recarregar()
        app.page.show_dialog(t.dialogo(app.p, "Excluir dívida?", ft.Text(
            f"{d.nome} será apagada. Use só se cadastrou errado.", color=app.p.texto), [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            ft.FilledButton("Excluir", on_click=sim, style=ft.ButtonStyle(bgcolor=t.VERMELHO, color="#ffffff"))],
            largura=420))

    # ------------------------------------------------------------ projeção
    def aba_projecao(self, dividas) -> ft.Control:
        p, con = self.app.p, self.app.con
        por_mes: dict[str, list[int]] = {}
        resumo = []
        for d in dividas:
            proj = dv.projecao(con, d)
            for x in proj:
                v = por_mes.setdefault(x.mes, [0, 0, 0, 0])
                v[0] += x.parcela
                v[1] += x.juros
                v[2] += x.amortizacao
            resumo.append((d, proj))
        meses = sorted(por_mes)[:24]
        # saldo total no fim de cada mês: soma o saldo de cada dívida naquele mês
        for m in meses:
            tot = 0
            for d, proj in resumo:
                ant = [x for x in proj if x.mes <= m]
                tot += ant[-1].saldo if ant else dv.saldo(con, d)
            por_mes[m][3] = tot

        def cab(txt, w, direita=True):
            return ft.Text(txt, size=12, weight=ft.FontWeight.W_700, color=p.texto_2, width=w,
                           text_align=ft.TextAlign.RIGHT if direita else ft.TextAlign.LEFT)

        def cel(txt, w, cor=None, peso=ft.FontWeight.W_600):
            return ft.Text(txt, size=13, color=cor or p.texto, width=w, weight=peso, text_align=ft.TextAlign.RIGHT)
        linhas = [ft.Container(ft.Row([cab("Mês", 110, False), cab("Parcelas", 130), cab("Juros", 120),
                                       cab("Abate", 130), cab("Saldo no fim", 150)], spacing=10),
                               padding=ft.Padding.symmetric(horizontal=14))]
        for m in meses:
            v = por_mes[m]
            linhas.append(ft.Container(ft.Row([
                ft.Text(mes_extenso(m), size=13, color=p.texto, width=110, weight=ft.FontWeight.W_600),
                cel(brl(v[0]), 130), cel(brl(v[1]), 120, p.negativo), cel(brl(v[2]), 130, p.positivo),
                cel(brl(v[3]), 150, peso=ft.FontWeight.W_800)], spacing=10),
                bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=14, vertical=8)))
        if not meses:
            linhas.append(ft.Text("Sem projeção: cadastre taxa, prazo ou o valor que costuma pagar.", color=p.texto_2))
        tabela = t.card(p, ft.Column([t.titulo_card(p, "TIMELINE_ROUNDED", t.AZUL, "Próximos meses (todas as dívidas)")]
                                     + linhas, spacing=6), padding=20, expand=True)

        fins = []
        for d, proj in resumo:
            nome_icone, cor = dv.ICONES.get(d.tipo, dv.ICONES["outro"])
            if proj:
                txt = f"termina em {mes_extenso(proj[-1].mes)} · {len(proj)} parcela(s) · juros {brl(sum(x.juros for x in proj))}"
            else:
                txt = "sem previsão"
            fins.append(ft.Row([t.selo_icone(nome_icone, cor, 30, 10),
                                ft.Column([ft.Text(d.nome, size=13.5, weight=ft.FontWeight.W_700, color=p.texto),
                                           ft.Text(txt, size=12, color=p.texto_2)], spacing=0, expand=True)],
                               spacing=10))
        lado = t.card(p, ft.Column([t.titulo_card(p, "FLAG_ROUNDED", t.VERDE, "Quando cada uma termina")] + fins,
                                   spacing=10), padding=20, width=360)
        return ft.Row([tabela, lado], spacing=16, vertical_alignment=ft.CrossAxisAlignment.START)

    # ------------------------------------------------------------ simulador
    def aba_simulador(self, dividas) -> ft.Control:
        app, p, con, cls = self.app, self.app.p, self.app.con, TelaDividas
        candidatas = [d for d in dividas if d.tipo != "familia"] or dividas
        if not candidatas:
            return t.card(p, ft.Text("Nenhuma dívida para simular.", color=p.texto_2), padding=22)
        if cls.sim_divida not in [d.id for d in candidatas]:
            cls.sim_divida = candidatas[0].id
        escolha = _dropdown(p, "Dívida", cls.sim_divida, [(d.id, d.nome) for d in candidatas], width=320,
                            on_select=lambda e: self.sim(divida=int(e.control.value)))
        valor = t.campo(p, "Quanto a mais você pagaria", cls.sim_valor, "ex.: 5.000", width=260, prefix=ft.Text("R$ "),
                        on_submit=lambda e: self.sim(valor=e.control.value),
                        on_blur=lambda e: self.sim(valor=e.control.value) if e.control.value != cls.sim_valor else None)
        d = dv.obter(con, cls.sim_divida)
        pil, _, _ = _pilulas(p, [("prazo", "Diminuir o prazo"), ("parcela", "Diminuir a parcela")], cls.sim_modo,
                             lambda v: self.sim(modo=v))
        try:
            extra = para_centavos(cls.sim_valor) if cls.sim_valor.strip() else 0
        except ValueError:
            extra = 0
        s = dv.saldo(con, d)
        extra = min(extra, s)
        blocos: list[ft.Control] = [ft.Row([escolha, valor] + ([pil] if d.calculada else []), spacing=14,
                                           vertical_alignment=ft.CrossAxisAlignment.CENTER, wrap=True)]
        if extra:
            sim = dv.simular_extra(con, d, extra, cls.sim_modo if d.calculada else "prazo")

            def caixa(titulo, antes, depois, cor, sub=None):
                return ft.Container(t.card(p, ft.Column([
                    ft.Text(titulo, size=13, weight=ft.FontWeight.W_700, color=p.texto_2),
                    ft.Text(depois, size=20, weight=ft.FontWeight.W_800, color=cor),
                    ft.Text(sub or f"hoje: {antes}", size=12, color=p.texto_2)], spacing=4), padding=18), expand=True)
            blocos.append(ft.Row([
                caixa("Termina em", mes_extenso(sim.quitacao_antes) if sim.quitacao_antes else "—",
                      mes_extenso(sim.quitacao_depois) if sim.quitacao_depois else "—", t.AZUL),
                caixa("Juros até o fim", brl(sim.juros_antes), brl(sim.juros_depois), p.texto),
                caixa("Você economiza", "", brl(max(0, sim.economia)), t.VERDE, "de juros até o fim"),
                caixa("Próxima parcela", brl(sim.parcela_antes), brl(sim.parcela_depois), p.texto),
            ], spacing=14))
            blocos.append(ft.Row([t.botao_primario("Registrar esta amortização",
                                                   lambda e: fd.abrir_amortizar(app, d.id, extra, cls.sim_modo),
                                                   "SAVINGS_ROUNDED", cor=t.VERDE)]))
        else:
            blocos.append(ft.Text(f"Saldo de {d.nome}: {brl(s)}. Digite um valor e aperte Enter para ver quanto "
                                  "você economiza de juros e quantos meses a menos vai pagar.",
                                  size=13, color=p.texto_2))
        return t.card(p, ft.Column([t.titulo_card(p, "SAVINGS_ROUNDED", t.VERDE, "E se eu adiantar um valor?")]
                                   + blocos, spacing=16), padding=22)

    def sim(self, divida=None, valor=None, modo=None) -> None:
        cls = TelaDividas
        if divida is not None:
            cls.sim_divida = divida
        if valor is not None:
            cls.sim_valor = valor
        if modo is not None:
            cls.sim_modo = modo
        self.app.recarregar()
