"""Tela Investimentos: empréstimos com juros que você faz (agenda, atrasos, carteira e gráficos)."""

import flet as ft

from lastro import emprestimos as em
from lastro.datas import br, hoje_iso, mes_atual, mes_extenso
from lastro.dinheiro import brl
from lastro.ui import formularios_emprestimo as fe
from lastro.ui import tema as t
from lastro.ui.janela_resumo import abrir_resumo
from lastro.ui.tela_lancamentos import seletor_mes

COR_SITUACAO = {"Paga": t.VERDE, "Antecipada": t.VERDE, "Atrasada": t.VERMELHO, "Vence hoje": t.AMARELO,
                "Parcial": t.AMARELO, "A receber": t.AZUL, "Perdoada": "#64748b", "Renegociada": "#64748b"}
ROXO = "#a855f7"


class TelaInvestimentos:
    aba = "agenda"
    mes = mes_atual()
    busca = ""

    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p, cls, con = self.app, self.app.p, TelaInvestimentos, self.app.con
        topo = ft.Row([
            ft.Column([ft.Text("Investimentos", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Seus empréstimos com juros: quanto entra, quem está devendo e quanto rende.",
                               color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([seletor_mes(app, cls.mes, self.trocar_mes),
                    t.botao_primario("Novo empréstimo", lambda e: fe.abrir_emprestimo(app), cor=t.AZUL)],
                   spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        if not em.listar(con):
            return ft.Column([topo, t.vazio(
                p, "HANDSHAKE_ROUNDED", "Nenhum empréstimo ainda",
                "Quando você emprestar dinheiro com juros, cadastre aqui. O app calcula as parcelas pela sua "
                "tabela, cobra o atraso e mostra quanto você ganhou.",
                t.botao_primario("Cadastrar empréstimo", lambda e: fe.abrir_emprestimo(app)))], spacing=18)

        m = cls.mes
        previsto = em.previsto_no_mes(con, m)
        recebido = em.recebido_no_mes(con, m)
        rec_juros, plan_juros = em.juros_recebidos(con, m), em.juros_recebido_planejado(con, m)
        res = em.resumo_mes(con, m)
        cart = em.carteira(con)
        atrasadas = em.em_atraso(con)
        conc = em.concentracao(con)
        maior = f"{conc[0][0]} tem {conc[0][2] * 100:.0f}% da carteira" if conc else "carteira vazia"

        hoje, emps = hoje_iso(), self._emps()
        val_atraso = sum(x.saldo + em.atraso(x, emps[x.emprestimo_id].taxa_atraso, hoje) for x in atrasadas)
        antigas = sum(1 for x in atrasadas if x.vencimento[:7] < mes_atual())
        ano_r = em.juros_recebidos(con, f"{m[:4]}-01", m)
        juros_pror = sum(x.juros for x in res.prorrogados)
        a_receber = sum(1 for x in em.parcelas(con, mes=m, so_abertas=True))
        nome_mes = mes_extenso(m).lower()

        def lista(titulo, itens):
            return (lambda e: self.abrir_lista(f"{titulo} em {nome_mes}", itens)) if itens else None
        cards = ft.Column([
            ft.Row([
                self.mini("EVENT_ROUNDED", t.AZUL, "Previsto no mês", brl(previsto),
                          f"falta receber {brl(previsto - recebido)}\nem {a_receber} parcela(s)", destaque=True),
                self.mini("CALL_RECEIVED_ROUNDED", t.VERDE, "Recebido no mês", brl(recebido),
                          f"{len(res.recebidos)} recebimento(s)"
                          + (f"\n+ {brl(juros_pror)} de juros de prorrogação" if recebido > sum(
                              x.valor for x in res.recebidos) else ""),
                          ao_clicar=lista("Recebido", res.recebidos)),
                self.card_juros(rec_juros, plan_juros, ano_r),
                self.mini("ACCOUNT_BALANCE_WALLET_ROUNDED", ROXO, "Carteira a receber", brl(cart), maior),
            ], spacing=16),
            ft.Row([
                self.mini("HANDSHAKE_ROUNDED", ROXO, "Emprestado no mês", brl(sum(x.valor for x in res.emprestados)),
                          f"{len(res.emprestados)} empréstimo(s)\njuros contratados "
                          f"{brl(sum(x.juros for x in res.emprestados))}",
                          ao_clicar=lista("Emprestado", res.emprestados)),
                self.mini("EVENT_REPEAT_ROUNDED", t.AMARELO, "Prorrogado no mês",
                          brl(sum(x.valor for x in res.prorrogados)),
                          f"{len(res.prorrogados)} parcela(s)\njuros cobrados {brl(juros_pror)}",
                          ao_clicar=lista("Prorrogado", res.prorrogados)),
                self.mini("WARNING_AMBER_ROUNDED", t.VERMELHO, "Em atraso hoje", brl(val_atraso),
                          f"{len(atrasadas)} parcela(s)\n{antigas} de meses anteriores",
                          ao_clicar=(lambda e: self.ir_aba("atraso")) if atrasadas else None),
                self.mini("VOLUNTEER_ACTIVISM_ROUNDED", "#64748b", "Perdoado ou descontado",
                          brl(sum(x.valor for x in res.descontos)), f"{len(res.descontos)} vez(es) no mês",
                          ao_clicar=lista("Perdoado ou descontado", res.descontos)),
            ], spacing=16)], spacing=16)

        def aba(chave, rotulo, nome_icone, contador=0):
            ativo = cls.aba == chave
            itens: list[ft.Control] = [ft.Icon(t.icone(nome_icone), size=16, color="#ffffff" if ativo else p.texto_2),
                                       ft.Text(rotulo, size=13.5, weight=ft.FontWeight.W_700,
                                               color="#ffffff" if ativo else p.texto_2)]
            if contador:
                itens.append(t.pilula(str(contador), t.VERMELHO, solida=True, tamanho=10.5))
            return ft.Container(ft.Row(itens, spacing=6, tight=True),
                                padding=ft.Padding.symmetric(horizontal=16, vertical=9), border_radius=999,
                                bgcolor=t.AZUL_MARINHO_2 if ativo else None, ink=True,
                                on_click=lambda e: self.ir_aba(chave))
        abas = ft.Container(ft.Row([aba("agenda", "Agenda do mês", "CALENDAR_MONTH_ROUNDED"),
                                    aba("atraso", "Em atraso", "WARNING_AMBER_ROUNDED", len(atrasadas)),
                                    aba("carteira", "Carteira", "GROUP_ROUNDED"),
                                    aba("graficos", "Gráficos", "INSERT_CHART_ROUNDED")], spacing=2, tight=True),
                            bgcolor=p.card, border_radius=999, padding=5)
        corpo = {"agenda": self.aba_agenda, "atraso": lambda: self.aba_atraso(atrasadas),
                 "carteira": self.aba_carteira, "graficos": self.aba_graficos}[cls.aba]()
        return ft.Column([topo, cards, ft.Row([abas]), corpo], spacing=18)

    def mini(self, nome_icone, cor, titulo, valor, sub, destaque=False, ao_clicar=None):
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
        return ft.Container(t.card(p, conteudo, padding=20, height=140), expand=True, on_click=ao_clicar,
                            tooltip="Clique para ver a lista" if ao_clicar else None)

    def card_juros(self, recebidos: int, planejados: int, no_ano: int) -> ft.Control:
        """Juros recebidos de quanto era planejado, com a barra do andamento."""
        p = self.app.p
        parte = min(1.0, max(0.0, recebidos / planejados)) if planejados else 0.0
        return ft.Container(t.card(p, ft.Column([
            ft.Row([t.selo_icone("PERCENT_ROUNDED", t.AMARELO, 30, 10),
                    ft.Text("Juros do mês", size=13.5, weight=ft.FontWeight.W_700, color=p.texto)], spacing=10),
            ft.Row([ft.Column([ft.Text(brl(recebidos), size=18, weight=ft.FontWeight.W_800, color=p.positivo),
                               ft.Text("recebidos", size=12, color=p.texto_2)], spacing=0),
                    ft.Column([ft.Text(brl(planejados), size=18, weight=ft.FontWeight.W_800, color=p.texto),
                               ft.Text("planejados", size=12, color=p.texto_2)], spacing=0,
                              horizontal_alignment=ft.CrossAxisAlignment.END)],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.ProgressBar(value=parte, bgcolor=p.suave, color=t.VERDE, border_radius=999, bar_height=6)],
            spacing=8), padding=20, height=140), expand=True, tooltip=f"Recebidos no ano: {brl(no_ano)}")

    def abrir_lista(self, titulo: str, itens: list[em.ItemMes]) -> None:
        """Mostra o que está por trás do número de uma caixinha."""
        app, p = self.app, self.app.p

        def abrir(emprestimo_id):
            app.page.pop_dialog()
            fe.abrir_detalhe(app, emprestimo_id)
        linhas = [ft.Container(ft.Row([
            ft.Column([ft.Text(f"{x.pessoa} · {x.codigo}", size=13.5, weight=ft.FontWeight.W_700, color=p.texto),
                       ft.Text(f"{br(x.data)} · {x.descricao}", size=12, color=p.texto_2)], spacing=1, expand=True),
            ft.Text(brl(x.valor), size=14, weight=ft.FontWeight.W_800, color=p.texto)], spacing=12),
            bgcolor=p.suave, border_radius=16, padding=ft.Padding.symmetric(horizontal=14, vertical=8), ink=True,
            on_click=lambda e, i=x.emprestimo_id: abrir(i)) for x in itens]
        app.page.show_dialog(t.dialogo(p, titulo, ft.Column(
            [ft.Text(f"{len(itens)} item(ns) · {brl(sum(x.valor for x in itens))}. Clique numa linha para abrir o "
                     "empréstimo.", size=13, color=p.texto_2)] + linhas, spacing=8, scroll=ft.ScrollMode.AUTO,
            tight=True, height=min(460, 40 + 72 * len(itens))),
            [ft.TextButton("Fechar", on_click=lambda e: app.page.pop_dialog())], largura=640))

    def trocar_mes(self, m: str) -> None:
        TelaInvestimentos.mes = m
        self.app.recarregar()

    def ir_aba(self, chave: str) -> None:
        TelaInvestimentos.aba = chave
        self.app.recarregar()

    # ------------------------------------------------------------ linhas
    def linha_parcela(self, pa: em.Parcela, emp: em.Emprestimo, hoje: str) -> ft.Control:
        app, p = self.app, self.app.p
        sit = em.situacao_parcela(pa, hoje)
        cor = COR_SITUACAO.get(sit, "#64748b")
        devido = pa.saldo + em.atraso(pa, emp.taxa_atraso, hoje) if pa.aberta else pa.valor
        sub = f"{emp.codigo} · vence {br(pa.vencimento)}" + (f" · {emp.forma_texto}" if emp.forma_texto else "")
        if sit == "Atrasada":
            sub += f" · {pa.dias_atraso(hoje)} dia(s) de atraso"
        if pa.pago and pa.aberta:
            sub += f" · já recebeu {brl(pa.pago)}"
        if pa.quitada_em and sit in ("Paga", "Antecipada"):
            sub += f" · recebida em {br(pa.quitada_em)}"
        botao = ft.Container(ft.Text("Receber", size=12.5, weight=ft.FontWeight.W_700, color=t.VERDE),
                             border=ft.Border.all(1.5, t.VERDE), border_radius=999, ink=True, width=84,
                             alignment=ft.Alignment.CENTER, padding=ft.Padding.symmetric(vertical=6),
                             on_click=lambda e: fe.abrir_receber(app, pa.id), visible=pa.aberta)
        acoes = []
        if pa.aberta:
            acoes += [ft.PopupMenuItem(content=ft.Text("Antecipar parcelas"), icon=ft.Icons.FAST_FORWARD_ROUNDED,
                                       on_click=lambda e: fe.abrir_antecipar(app, emp.id)),
                      ft.PopupMenuItem(content=ft.Text("Prorrogar"), icon=ft.Icons.EVENT_REPEAT_ROUNDED,
                                       on_click=lambda e: fe.abrir_prorrogar(app, pa.id)),
                      ft.PopupMenuItem(content=ft.Text("Renegociar"), icon=ft.Icons.SYNC_ROUNDED,
                                       on_click=lambda e: fe.abrir_renegociar(app, emp.id)),
                      ft.PopupMenuItem(content=ft.Text("Perdoar o saldo"), icon=ft.Icons.VOLUNTEER_ACTIVISM_ROUNDED,
                                       on_click=lambda e: fe.abrir_perdoar(app, emp.id))]
        acoes += [ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                   on_click=lambda e: fe.abrir_editar(app, emp.id)),
                  ft.PopupMenuItem(content=ft.Text("Ligar a outra pessoa"), icon=ft.Icons.LINK_ROUNDED,
                                   on_click=lambda e: fe.abrir_trocar_pessoa(app, emp.pessoa_id, emp.id)),
                  ft.PopupMenuItem(content=ft.Text("Linha do tempo e desfazer"), icon=ft.Icons.HISTORY_ROUNDED,
                                   on_click=lambda e: fe.abrir_detalhe(app, emp.id))]
        if not em.teve_acoes(app.con, emp.id) and not emp.origem_id:
            acoes.append(ft.PopupMenuItem(content=ft.Text("Excluir (lançado errado)"), icon=ft.Icons.DELETE_ROUNDED,
                                          on_click=lambda e: self.excluir(emp)))
        return ft.Container(ft.Row([
            ft.Row([t.selo_icone("HANDSHAKE_ROUNDED", ROXO, 38, 13),
                    ft.Column([ft.Row([ft.Text(emp.pessoa, weight=ft.FontWeight.W_700, color=p.texto, size=14.5),
                                       t.pilula(f"{pa.numero}/{pa.total_parcelas}", ROXO, tamanho=10.5)], spacing=6),
                               ft.Text(sub, size=12, color=p.texto_2)], spacing=1)], spacing=10, expand=True),
            ft.Row([
                ft.Column([ft.Text(brl(devido), weight=ft.FontWeight.W_800, size=15, color=p.positivo),
                           ft.Text(f"juros {brl(pa.juros)}", size=11, color=p.texto_2)], spacing=0,
                          horizontal_alignment=ft.CrossAxisAlignment.END),
                ft.IconButton(ft.Icons.EDIT_ROUNDED, icon_size=17, icon_color=p.texto_2, tooltip="Corrigir o valor",
                              on_click=lambda e: fe.abrir_corrigir_valor(app, emp.id, pa.id), visible=pa.aberta),
                ft.Container(t.pilula(sit, cor, tamanho=11), width=104, alignment=ft.Alignment.CENTER_RIGHT),
                ft.Container(botao, width=92, alignment=ft.Alignment.CENTER),
                ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=acoes),
            ], spacing=6),
        ]), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=6, right=6, top=6, bottom=6),
            on_click=lambda e: fe.abrir_detalhe(app, emp.id), ink=True)

    def excluir(self, emp: em.Emprestimo) -> None:
        app = self.app

        def confirmar(e):
            app.page.pop_dialog()
            try:
                em.excluir(app.con, emp.id)
            except ValueError as ex:
                t.aviso(app.page, str(ex), erro=True)
                return
            t.aviso(app.page, f"{emp.codigo} excluído e o dinheiro voltou para a conta.")
            app.recarregar()
        app.page.show_dialog(t.dialogo(app.p, f"Excluir {emp.codigo}?", ft.Text(
            "Use só se foi lançado errado. Some da carteira e o valor volta para a conta.", color=app.p.texto_2),
            [ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
             ft.FilledButton("Excluir", bgcolor=t.VERMELHO, color="#ffffff", on_click=confirmar)]))

    def _emps(self) -> dict[int, em.Emprestimo]:
        return {e.id: e for e in em.listar(self.app.con)}

    # ------------------------------------------------------------ abas
    def aba_agenda(self) -> ft.Control:
        p, con, m = self.app.p, self.app.con, TelaInvestimentos.mes
        hoje = hoje_iso()
        emps = self._emps()
        lista = [pa for pa in em.parcelas(con, mes=m) if pa.situacao != "renegociada"]
        if not lista:
            return t.vazio(p, "EVENT_AVAILABLE_ROUNDED", f"Nada vencendo em {mes_extenso(m).lower()}",
                           "As parcelas dos seus empréstimos aparecem aqui no mês em que vencem.")
        abertas = [x for x in lista if x.aberta]
        fechadas = [x for x in lista if not x.aberta]
        partes: list[ft.Control] = []
        if abertas:
            partes.append(t.card(p, ft.Column(
                [t.titulo_card(p, "SCHEDULE_ROUNDED", t.AZUL, f"A receber ({len(abertas)})",
                               ft.Text(brl(sum(x.saldo for x in abertas)), weight=ft.FontWeight.W_800, color=p.texto))]
                + [self.linha_parcela(x, emps[x.emprestimo_id], hoje) for x in abertas], spacing=8), padding=18))
        if fechadas:
            partes.append(t.card(p, ft.Column(
                [t.titulo_card(p, "TASK_ALT_ROUNDED", t.VERDE, f"Já resolvidas ({len(fechadas)})")]
                + [self.linha_parcela(x, emps[x.emprestimo_id], hoje) for x in fechadas], spacing=8), padding=18))
        return ft.Column(partes, spacing=16)

    def aba_atraso(self, atrasadas) -> ft.Control:
        p = self.app.p
        hoje = hoje_iso()
        if not atrasadas:
            return t.vazio(p, "SENTIMENT_SATISFIED_ROUNDED", "Ninguém atrasado", "Todas as parcelas estão em dia.")
        emps = self._emps()
        total = sum(x.saldo + em.atraso(x, emps[x.emprestimo_id].taxa_atraso, hoje) for x in atrasadas)
        return t.card(p, ft.Column(
            [t.titulo_card(p, "WARNING_AMBER_ROUNDED", t.VERMELHO, f"Em atraso ({len(atrasadas)})",
                           ft.Text(f"{brl(total)} com atraso até hoje", weight=ft.FontWeight.W_800,
                                   color=t.VERMELHO))]
            + [self.linha_parcela(x, emps[x.emprestimo_id], hoje)
               for x in sorted(atrasadas, key=lambda x: x.vencimento)], spacing=8), padding=18)

    def aba_carteira(self) -> ft.Control:
        app, p, con = self.app, self.app.p, self.app.con
        busca = t.campo(p, "Buscar pessoa ou cheque", TelaInvestimentos.busca, "", width=300, dense=True,
                        prefix_icon=ft.Icons.SEARCH_ROUNDED)

        def buscar(e):
            TelaInvestimentos.busca = busca.value or ""
            app.recarregar()
        busca.on_submit = buscar
        busca.on_blur = buscar
        termo = TelaInvestimentos.busca.strip().lower()
        total = em.carteira(con) or 1
        cards = []
        for pid, nome, valor, qtd in em.por_pessoa(con):
            emps = em.listar(con, pid, so_ativos=True)
            if termo and not any(termo in x.lower() for x in [nome] + [e.cheque_titular for e in emps]):
                continue
            pt = em.pontualidade(con, pid)
            linhas = []
            for e in emps:
                ab = em.parcelas(con, e.id, so_abertas=True)
                prox = ab[0] if ab else None
                linhas.append(ft.Container(ft.Row([
                    ft.Text(e.codigo, size=12.5, weight=ft.FontWeight.W_700, color=p.texto, width=110),
                    ft.Text((f"{len(ab)} parcela(s) · próxima {br(prox.vencimento)}" if prox else "sem parcelas")
                            + (f" · {e.forma_texto}" if e.forma_texto else ""), size=12, color=p.texto_2, expand=True),
                    ft.Text(brl(sum(x.saldo for x in ab)), size=13, weight=ft.FontWeight.W_700, color=p.texto)]),
                    on_click=lambda ev, i=e.id: fe.abrir_detalhe(app, i), ink=True, border_radius=12,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=4)))
            cards.append(t.card(p, ft.Column([
                ft.Row([ft.Row([ft.Container(ft.Text(nome[:1].upper(), color="#ffffff", weight=ft.FontWeight.W_800),
                                             width=34, height=34, border_radius=999, bgcolor=ROXO,
                                             alignment=ft.Alignment.CENTER),
                                ft.Column([ft.Text(nome, size=15, weight=ft.FontWeight.W_800, color=p.texto),
                                           ft.Text(pt.texto, size=11.5, color=p.texto_2)], spacing=0)], spacing=10,
                               expand=True),
                        ft.Column([ft.Text(brl(valor), size=18, weight=ft.FontWeight.W_800, color=p.texto),
                                   ft.Text(f"{valor / total * 100:.0f}% da carteira · {qtd} empréstimo(s)", size=11.5,
                                           color=p.texto_2)], spacing=0,
                                  horizontal_alignment=ft.CrossAxisAlignment.END),
                        t.botao_secundario(p, "Resumo", lambda ev, i=pid: abrir_resumo(app, i), "SEND_ROUNDED"),
                        ft.IconButton(ft.Icons.LINK_ROUNDED, icon_color=p.texto_2,
                                      tooltip="Ligar a outra pessoa (cheque no nome de um, quem deve é outro)",
                                      on_click=lambda ev, i=pid: fe.abrir_trocar_pessoa(app, i)),
                        ft.IconButton(ft.Icons.ADD_ROUNDED, icon_color=t.AZUL, tooltip="Novo empréstimo para essa pessoa",
                                      on_click=lambda ev, i=pid: fe.abrir_emprestimo(app, i))]),
                ft.ProgressBar(value=valor / total, bgcolor=p.suave, color=ROXO, border_radius=999, bar_height=6),
                ft.Column(linhas, spacing=2)], spacing=10), padding=18))
        antigos = [e for e in em.listar(con) if e.situacao != "ativo"]
        if antigos:
            cards.append(t.card(p, ft.Column(
                [t.titulo_card(p, "INVENTORY_2_ROUNDED", "#64748b", f"Encerrados ({len(antigos)})")]
                + [ft.Container(ft.Row([
                    ft.Text(f"{e.codigo} · {e.pessoa}", size=13, color=p.texto, expand=True),
                    ft.Text(f"{brl(e.valor)} em {br(e.data)}", size=12, color=p.texto_2),
                    t.pilula(e.situacao.capitalize(), "#64748b", tamanho=10.5)], spacing=10),
                    on_click=lambda ev, i=e.id: fe.abrir_detalhe(app, i), ink=True, border_radius=12,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6)) for e in antigos[:30]],
                spacing=4), padding=18))
        return ft.Column([ft.Row([busca])] + (cards or [t.vazio(p, "SEARCH_OFF_ROUNDED", "Ninguém encontrado",
                                                                  "Tente outro nome.")]), spacing=14)

    def aba_graficos(self) -> ft.Control:
        p, con = self.app.p, self.app.con
        serie = em.serie_12m(con, TelaInvestimentos.mes)
        # meses do começo sem nenhum movimento não ajudam: mostra a partir do primeiro com algo
        while len(serie) > 3 and not any(serie[0][k] for k in ("previsto", "recebido", "contratado", "carteira")):
            serie.pop(0)

        def barras(titulo, nome_icone, cor1, cor2, chave1, chave2, rotulo1, rotulo2):
            maximo = max([max(abs(x[chave1]), abs(x[chave2])) for x in serie] + [1])
            linhas = []
            for x in serie:
                linhas.append(ft.Row([
                    ft.Text(f"{mes_extenso(x['mes'])[:3]}/{x['mes'][2:4]}", size=12, color=p.texto_2, width=56),
                    ft.Column([
                        ft.Row([ft.Container(height=9, width=max(2, 360 * abs(x[chave1]) / maximo), bgcolor=cor1,
                                             border_radius=999),
                                ft.Text(brl(x[chave1]), size=11, color=p.texto_2)], spacing=6),
                        ft.Row([ft.Container(height=9, width=max(2, 360 * abs(x[chave2]) / maximo), bgcolor=cor2,
                                             border_radius=999),
                                ft.Text(brl(x[chave2]), size=11, color=p.texto_2)], spacing=6)], spacing=2)],
                    spacing=8))
            legenda = ft.Row([t.pilula(rotulo1, cor1, tamanho=10.5), t.pilula(rotulo2, cor2, tamanho=10.5)], spacing=6)
            return t.card(p, ft.Column([t.titulo_card(p, nome_icone, cor1, titulo, legenda)] + linhas, spacing=6),
                          padding=18, expand=True)

        maximo = max([x["carteira"] for x in serie] + [1])
        evolucao = t.card(p, ft.Column(
            [t.titulo_card(p, "SHOW_CHART_ROUNDED", ROXO, "Evolução da carteira (fim de cada mês)")]
            + [ft.Row([ft.Text(f"{mes_extenso(x['mes'])[:3]}/{x['mes'][2:4]}", size=12, color=p.texto_2, width=56),
                       ft.Container(height=12, width=max(2, 700 * x["carteira"] / maximo), bgcolor=ROXO,
                                    border_radius=999),
                       ft.Text(brl(x["carteira"]), size=11.5, color=p.texto_2)], spacing=8) for x in serie],
            spacing=6), padding=18)
        return ft.Column([
            ft.Row([barras("Recebimentos: previsto x recebido", "CALL_RECEIVED_ROUNDED", t.AZUL, t.VERDE,
                           "previsto", "recebido", "previsto", "recebido"),
                    barras("Juros: contratado x recebido", "PERCENT_ROUNDED", t.AMARELO, t.VERDE,
                           "contratado", "juros_recebidos", "contratado", "recebido")], spacing=16,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            evolucao], spacing=16)
