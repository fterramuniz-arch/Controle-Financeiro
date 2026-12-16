"""Tela Lançamentos: o mês dia a dia, com filtros, efetivar e efetivar em lote."""

import flet as ft

from lastro import categorias as cat
from lastro import cartoes as ct
from lastro import contas
from lastro import lancamentos as lanc
from lastro.datas import br, dia_curto, hoje_iso, mes_atual, mes_extenso, somar_meses
from lastro.dinheiro import brl
from lastro.ui import formularios as f
from lastro.ui import formularios_cartao as fc
from lastro.ui import tema as t


def seletor_mes(app, mes: str, ao_mudar) -> ft.Container:
    p = app.p
    return ft.Container(ft.Row([
        ft.IconButton(ft.Icons.CHEVRON_LEFT_ROUNDED, icon_color=p.texto, on_click=lambda e: ao_mudar(somar_meses(mes, -1))),
        ft.Container(ft.Text(mes_extenso(mes), weight=ft.FontWeight.W_700, color=p.texto, size=14.5), width=140,
                     alignment=ft.Alignment.CENTER, on_click=lambda e: ao_mudar(mes_atual()),
                     tooltip="Clique para voltar ao mês atual"),
        ft.IconButton(ft.Icons.CHEVRON_RIGHT_ROUNDED, icon_color=p.texto, on_click=lambda e: ao_mudar(somar_meses(mes, 1))),
    ], spacing=0, tight=True), bgcolor=p.card, border_radius=999, padding=2)


MODULOS_ORIGEM = {
    "fatura": ("cartoes", "Ver em Cartões e Pessoas"),
    "pessoa": ("cartoes", "Ver em Cartões e Pessoas"),
    "emprestimo": ("investimentos", "Ver em Investimentos"),
    "emprestimo_juros": ("investimentos", "Ver em Investimentos"),
    "divida": ("dividas", "Ver em Dívidas"),
    "divida_prevista": ("dividas", "Ver em Dívidas"),
}

ORIGEM_VISUAL = {
    "pessoa": ("Pessoas", "GROUP_ROUNDED", "#14b8a6"),
    "emprestimo": ("Investimentos", "HANDSHAKE_ROUNDED", "#a855f7"),
    "fatura": ("Cartão", "CREDIT_CARD_ROUNDED", "#14b8a6"),
    "divida": ("Dívidas", "TRENDING_DOWN_ROUNDED", "#f97316"),
    "divida_prevista": ("Dívidas", "TRENDING_DOWN_ROUNDED", "#f97316"),
}


class TelaLancamentos:
    mes = mes_atual()
    tipo = "todos"
    situacao = "todas"
    categoria: int | None = None
    conta: int | None = None
    busca = ""
    selecionados: set = set()

    def __init__(self, app):
        self.app = app

    # ---------- dados ----------
    def _cats(self):
        mapa = {}
        for r in self.app.con.execute("SELECT * FROM categorias"):
            mapa[r["id"]] = (r["nome"], r["icone"], r["cor"], r["pai_id"])
        return mapa

    def _filtrar(self, itens: list[lanc.Item]) -> list[lanc.Item]:
        cls = TelaLancamentos
        saida = []
        filhos = set()
        if cls.categoria:
            filhos = {cls.categoria} | {r[0] for r in self.app.con.execute(
                "SELECT id FROM categorias WHERE pai_id = ?", (cls.categoria,))}
        for i in itens:
            if cls.tipo in ("despesa", "receita") and i.tipo != cls.tipo:
                continue
            if cls.tipo == "transferencias":
                continue
            if cls.situacao == "aberto" and i.efetivado:
                continue
            if cls.situacao == "efetivado" and not i.efetivado:
                continue
            if cls.situacao == "atrasado" and not i.atrasado:
                continue
            if cls.categoria and i.categoria_id not in filhos:
                continue
            if cls.conta and i.conta_id != cls.conta:
                continue
            if cls.busca and cls.busca.lower() not in i.descricao.lower():
                continue
            saida.append(i)
        return saida

    # ---------- tela ----------
    def montar(self) -> ft.Control:
        app, p, cls = self.app, self.app.p, TelaLancamentos
        con = app.con
        itens = ct.itens_do_mes_com_cartoes(con, cls.mes)
        tot = lanc.totais(itens)
        cats = self._cats()
        nomes_contas = {c.id: c.nome for c in contas.listar(con, incluir_inativas=True)}

        topo = ft.Row([
            ft.Column([ft.Text("Lançamentos", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Tudo o que entra e sai, dia a dia.", color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([seletor_mes(app, cls.mes, self.trocar_mes),
                    t.botao_secundario(p, "Transferência", lambda e: f.abrir_transferencia(app), "SWAP_HORIZ_ROUNDED"),
                    t.botao_primario("Receita", lambda e: f.abrir_lancamento(app, "receita"), cor=t.VERDE),
                    t.botao_primario("Despesa", lambda e: f.abrir_lancamento(app, "despesa"), cor=t.VERMELHO)],
                   spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

        def total_card(nome_icone, cor, titulo, valor, sub, filtro):
            return ft.Container(t.card(p, ft.Column([
                t.titulo_card(p, nome_icone, cor, titulo),
                ft.Text(valor, size=24, weight=ft.FontWeight.W_800, color=p.texto),
                ft.Text(sub, size=12.5, color=p.texto_2),
            ], spacing=6), padding=20, height=136), expand=True,
                on_click=(lambda e: self.filtrar(**filtro)) if filtro else None)

        totais = ft.Row([
            total_card("ARROW_UPWARD_ROUNDED", t.VERDE, "Receitas", brl(tot.receitas_previstas),
                       f"{brl(tot.receitas_efetivadas)} já recebido", {"tipo": "receita"}),
            total_card("ARROW_DOWNWARD_ROUNDED", t.VERMELHO, "Despesas", brl(tot.despesas_previstas),
                       f"{brl(tot.despesas_efetivadas)} já pago", {"tipo": "despesa"}),
            total_card("BALANCE_ROUNDED", t.AZUL, "Balanço planejado", brl(tot.balanco_planejado, True),
                       "tudo o que foi lançado", None),
            total_card("TASK_ALT_ROUNDED", "#14b8a6", "Balanço realizado", brl(tot.balanco_realizado, True),
                       f"{tot.a_efetivar} item(ns) a efetivar", {"situacao": "aberto"}),
        ], spacing=16)

        filtros, busca = self.barra_filtros(cats)
        # a barra de seleção fica na mesma linha da busca: aparecer ou sumir não empurra a lista
        sel = [i for i in itens + (lanc.atrasados_anteriores(con, cls.mes) if cls.mes == mes_atual() else [])
               if self._chave(i) in cls.selecionados]
        barra_sel = ft.Container(ft.Row([
            ft.Text(f"{len(sel)} selecionado(s) · {brl(sum(i.sinal for i in sel), True)}",
                    color="#ffffff", weight=ft.FontWeight.W_700),
            ft.TextButton("Limpar", on_click=lambda e: self.limpar_selecao(), style=ft.ButtonStyle(color="#ffffff")),
            t.botao_primario("Efetivar selecionados", lambda e: self.efetivar_lote(sel), "DONE_ALL_ROUNDED",
                             cor=t.VERDE),
        ], spacing=14, tight=True), bgcolor=t.AZUL_MARINHO, border_radius=999,
            padding=ft.Padding.only(left=22, right=6, top=4, bottom=4), visible=bool(sel))
        linha_busca = ft.Row([busca, barra_sel], alignment=ft.MainAxisAlignment.SPACE_BETWEEN, height=52)
        partes: list[ft.Control] = [topo, totais, filtros, linha_busca]

        if cls.mes == mes_atual():
            atrasados = lanc.atrasados_anteriores(con, cls.mes)
            if atrasados:
                partes.append(t.card(p, ft.Column(
                    [t.titulo_card(p, "WARNING_ROUNDED", t.VERMELHO, f"Ficaram de meses anteriores ({len(atrasados)})")]
                    + [self.linha(i, cats, nomes_contas) for i in atrasados], spacing=4)))

        visiveis = self._filtrar(itens)
        transfs = [] if cls.tipo in ("despesa", "receita") or cls.situacao in ("aberto", "atrasado") \
            or cls.categoria else contas.transferencias_do_mes(con, cls.mes)
        if cls.conta:
            transfs = [x for x in transfs if cls.conta in (x.de_conta_id, x.para_conta_id)]
        if cls.busca:
            transfs = []

        dias: dict[str, list] = {}
        for i in visiveis:
            dias.setdefault(i.data, []).append(i)
        for x in transfs:
            dias.setdefault(x.data, []).append(x)

        if not dias:
            partes.append(t.vazio(p, "RECEIPT_LONG_ROUNDED", "Nada por aqui",
                                  "Nenhum lançamento neste mês com esses filtros.",
                                  t.botao_primario("Lançar despesa", lambda e: f.abrir_lancamento(app, "despesa"))))
        for d in sorted(dias):
            lista = dias[d]
            soma = sum(i.sinal for i in lista if isinstance(i, lanc.Item) and not i.fora_balanco)
            partes.append(t.card(p, ft.Column([
                ft.Row([ft.Text(dia_curto(d), weight=ft.FontWeight.W_800, color=p.texto, size=14.5),
                        ft.Text(brl(soma, True) if soma else "", color=p.texto_2, size=13,
                                weight=ft.FontWeight.W_600)], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ] + [self.linha(i, cats, nomes_contas) if isinstance(i, lanc.Item)
                 else self.linha_transferencia(i, nomes_contas) for i in lista], spacing=4),
                padding=ft.Padding.symmetric(horizontal=18, vertical=14)))
        return ft.Column(partes, spacing=16)

    def barra_filtros(self, cats) -> tuple[ft.Control, ft.Control]:
        app, p, cls = self.app, self.app.p, TelaLancamentos

        def grupo(opcoes, atual, chave):
            return ft.Container(ft.Row([
                ft.Container(ft.Text(rot, size=13, weight=ft.FontWeight.W_700,
                                     color="#ffffff" if v == atual else p.texto_2),
                             padding=ft.Padding.symmetric(horizontal=14, vertical=8), border_radius=999,
                             bgcolor=t.AZUL_MARINHO_2 if v == atual else None, ink=True,
                             on_click=lambda e, v=v: self.filtrar(**{chave: v}))
                for v, rot in opcoes], spacing=2, tight=True), bgcolor=p.card, border_radius=999, padding=4)

        categoria = ft.Dropdown(
            label="Categoria", value=str(cls.categoria) if cls.categoria else "0", width=230, dense=True,
            border_radius=999, filled=True, fill_color=p.card, border_color=ft.Colors.TRANSPARENT, menu_height=360,
            options=[ft.DropdownOption(key="0", text="Todas")]
            + [ft.DropdownOption(key=str(k), text=v) for k, v in cat.opcoes(app.con, "despesa") + cat.opcoes(app.con, "receita")],
            on_select=lambda e: self.filtrar(categoria=int(e.control.value) or None))
        conta = ft.Dropdown(
            label="Conta", value=str(cls.conta) if cls.conta else "0", width=190, dense=True,
            border_radius=999, filled=True, fill_color=p.card, border_color=ft.Colors.TRANSPARENT,
            options=[ft.DropdownOption(key="0", text="Todas")]
            + [ft.DropdownOption(key=str(c.id), text=c.nome) for c in contas.listar(app.con)],
            on_select=lambda e: self.filtrar(conta=int(e.control.value) or None))
        busca = ft.TextField(value=cls.busca, hint_text="Buscar", prefix_icon=ft.Icons.SEARCH_ROUNDED, width=200,
                             dense=True, border_radius=999, filled=True, fill_color=p.card,
                             border_color=ft.Colors.TRANSPARENT, on_submit=lambda e: self.filtrar(busca=e.control.value),
                             on_blur=lambda e: self.filtrar(busca=e.control.value) if e.control.value != cls.busca else None)
        return ft.Row([
            grupo([("todos", "Todos"), ("despesa", "Despesas"), ("receita", "Receitas"),
                   ("transferencias", "Transferências")], cls.tipo, "tipo"),
            grupo([("todas", "Todas"), ("aberto", "A efetivar"), ("efetivado", "Efetivados"),
                   ("atrasado", "Atrasados")], cls.situacao, "situacao"),
            categoria, conta,
        ], spacing=10, wrap=True, run_spacing=10), busca

    @staticmethod
    def _chave(i: lanc.Item):
        if i.origem == "fatura_resumo":
            return ("fatura", i.origem_id, i.efetivado)
        return i.id if i.id else (i.regra_id, i.regra_mes)

    def linha(self, i: lanc.Item, cats, nomes_contas) -> ft.Control:
        p = self.app.p
        if i.origem == "fatura_resumo":
            return self.linha_fatura(i)
        nome_cat, icone, cor, pai = cats.get(i.categoria_id, ("Sem categoria", "LABEL_ROUNDED", "#94a3b8", None))
        if i.categoria_id is None and i.origem in ORIGEM_VISUAL:
            nome_cat, icone, cor = ORIGEM_VISUAL[i.origem]
        if pai and pai in cats:
            nome_cat = f"{cats[pai][0]} › {nome_cat}"
        selos: list[ft.Control] = []
        if i.regra_id:
            selos.append(t.pilula("Fixo", "#0ea5e9", tamanho=10.5))
        if i.grupo:
            selos.append(t.pilula(f"{i.parcela}/{i.parcelas}", "#a855f7", tamanho=10.5))
        if i.fora_balanco:
            selos.append(t.pilula("fora do balanço", "#64748b", tamanho=10.5))
        situacao = {"efetivado": ("Efetivado", t.VERDE), "provisionado": ("Provisionado", "#64748b"),
                    "atrasado": ("Atrasado", t.VERMELHO)}[i.situacao]
        chave = self._chave(i)
        so_modulo = i.origem == "divida_prevista"
        marcador = ft.Checkbox(value=chave in TelaLancamentos.selecionados, active_color=t.AZUL,
                               on_change=lambda e: self.selecionar(chave, e.control.value),
                               opacity=0 if i.efetivado or so_modulo else 1, disabled=i.efetivado or so_modulo)
        acoes: list[ft.PopupMenuItem] = [
            ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                             on_click=lambda e: f.abrir_lancamento(self.app, i.tipo, i))]
        if i.efetivado and i.id:
            acoes.append(ft.PopupMenuItem(content=ft.Text("Desfazer efetivação"), icon=ft.Icons.UNDO_ROUNDED,
                                          on_click=lambda e: self.desfazer(i)))
        if i.regra_id:
            acoes.append(ft.PopupMenuItem(content=ft.Text("Encerrar repetição"), icon=ft.Icons.STOP_CIRCLE_ROUNDED,
                                          on_click=lambda e: self.excluir(i, forcar="proximos")))
        acoes.append(ft.PopupMenuItem(content=ft.Text("Excluir"), icon=ft.Icons.DELETE_ROUNDED,
                                      on_click=lambda e: self.excluir(i)))
        if i.origem in MODULOS_ORIGEM:
            # nasceu em outro módulo: muda-se por lá, para não desencontrar os números
            destino, rotulo = MODULOS_ORIGEM[i.origem]
            acoes = [ft.PopupMenuItem(content=ft.Text(rotulo), icon=ft.Icons.OPEN_IN_NEW_ROUNDED,
                                      on_click=lambda e: self.app.ir(destino))]
        if so_modulo:
            from lastro.ui import formularios_divida as fdv
            rotulo_botao, ao_clicar = "Pagar", (lambda e: fdv.abrir_pagar(self.app, i.origem_id))
        else:
            rotulo_botao = "Efetivar" if i.tipo == "despesa" else "Receber"
            ao_clicar = lambda e: f.abrir_efetivar(self.app, i)
        botao = ft.Container(
            ft.Text(rotulo_botao, size=12.5, weight=ft.FontWeight.W_700, color=t.VERDE),
            border=ft.Border.all(1.5, t.VERDE), border_radius=999, ink=True, width=84,
            alignment=ft.Alignment.CENTER, padding=ft.Padding.symmetric(vertical=6),
            on_click=ao_clicar, visible=not i.efetivado)
        sub = nome_cat + (f"  ·  {nomes_contas[i.conta_id]}" if i.conta_id in nomes_contas else "")
        if i.data[:7] != TelaLancamentos.mes:
            sub += f"  ·  venceu {br(i.data)}"
        return ft.Container(ft.Row([
            ft.Row([marcador, t.selo_icone(icone, cor, 38, 13),
                    ft.Column([ft.Row([ft.Text(i.descricao, weight=ft.FontWeight.W_700, color=p.texto, size=14.5)]
                                      + selos, spacing=6),
                               ft.Text(sub, size=12, color=p.texto_2)], spacing=1)], spacing=10, expand=True),
            ft.Row([
                ft.Text(brl(i.sinal, True), weight=ft.FontWeight.W_800, size=15,
                        color=p.positivo if i.tipo == "receita" else p.negativo),
                ft.Container(t.pilula(situacao[0], situacao[1], tamanho=11), width=104,
                             alignment=ft.Alignment.CENTER_RIGHT),
                ft.Container(botao, width=92, alignment=ft.Alignment.CENTER),
                ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=acoes),
            ], spacing=6),
        ]), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=4, right=6, top=6, bottom=6))

    def linha_fatura(self, i: lanc.Item) -> ft.Control:
        """A sua parte de uma fatura de cartão: entra no balanço do mês no dia do vencimento."""
        app, p = self.app, self.app.p
        cartao = ct.obter_cartao(app.con, i.origem_id)
        f = ct.fatura(app.con, cartao.id, TelaLancamentos.mes)
        situacao = "Paga" if i.efetivado else ("Atrasada" if i.atrasado else "A pagar")
        cor_sit = t.VERDE if i.efetivado else (t.VERMELHO if i.atrasado else "#64748b")
        botao = ft.Container(ft.Text("Pagar", size=12.5, weight=ft.FontWeight.W_700, color=t.VERDE),
                             border=ft.Border.all(1.5, t.VERDE), border_radius=999, ink=True, width=84,
                             alignment=ft.Alignment.CENTER, padding=ft.Padding.symmetric(vertical=6),
                             on_click=lambda e: fc.abrir_pagamento(app, cartao.id, TelaLancamentos.mes),
                             visible=not i.efetivado)
        sub = f"Cartão · fatura total {brl(max(0, f.total))}"
        if f.dos_outros:
            sub += f" · dos outros {brl(f.dos_outros)}"
        return ft.Container(ft.Row([
            ft.Row([ft.Container(width=40), t.selo_icone("CREDIT_CARD_ROUNDED", cartao.cor, 38, 13),
                    ft.Column([ft.Row([ft.Text(i.descricao, weight=ft.FontWeight.W_700, color=p.texto, size=14.5),
                                       t.pilula("sua parte", "#14b8a6", tamanho=10.5)], spacing=6),
                               ft.Text(sub, size=12, color=p.texto_2)], spacing=1)], spacing=10, expand=True),
            ft.Row([
                ft.Text(brl(i.sinal, True), weight=ft.FontWeight.W_800, size=15, color=p.negativo),
                ft.Container(t.pilula(situacao, cor_sit, tamanho=11), width=104, alignment=ft.Alignment.CENTER_RIGHT),
                ft.Container(botao, width=92, alignment=ft.Alignment.CENTER),
                ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=[
                    ft.PopupMenuItem(content=ft.Text("Ver a fatura"), icon=ft.Icons.LIST_ALT_ROUNDED,
                                     on_click=lambda e: self.ver_fatura(cartao.id))]),
            ], spacing=6),
        ]), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=4, right=6, top=6, bottom=6))

    def ver_fatura(self, cartao_id: int) -> None:
        from lastro.ui.tela_cartoes import TelaCartoes
        TelaCartoes.mes, TelaCartoes.aba, TelaCartoes.cartao_aberto = TelaLancamentos.mes, "faturas", cartao_id
        self.app.ir("cartoes")

    def linha_transferencia(self, x: contas.Transferencia, nomes_contas) -> ft.Control:
        p = self.app.p
        selos = [t.pilula("fora do balanço", "#64748b", tamanho=10.5)]
        if x.regra_id:
            selos.insert(0, t.pilula("Todo mês", "#0ea5e9", tamanho=10.5))
        if x.virtual:
            itens_menu = [ft.PopupMenuItem(content=ft.Text("Encerrar repetição (deste mês em diante)"),
                                           icon=ft.Icons.STOP_CIRCLE_ROUNDED,
                                           on_click=lambda e: self.encerrar_transf(x, somar_meses(x.regra_mes, -1)))]
        else:
            itens_menu = [ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                           on_click=lambda e: f.abrir_transferencia(self.app, transf=x)),
                          ft.PopupMenuItem(content=ft.Text("Excluir"), icon=ft.Icons.DELETE_ROUNDED,
                                           on_click=lambda e: self.excluir_transf(x))]
            if x.regra_id:
                itens_menu.append(ft.PopupMenuItem(content=ft.Text("Encerrar repetição (depois deste mês)"),
                                                   icon=ft.Icons.STOP_CIRCLE_ROUNDED,
                                                   on_click=lambda e: self.encerrar_transf(x, x.regra_mes or x.data[:7])))
        if x.virtual:
            situacao = t.pilula("Atrasada" if x.data < hoje_iso() else "Provisionada",
                                t.VERMELHO if x.data < hoje_iso() else "#64748b", tamanho=11)
            botao = ft.Container(ft.Text("Efetivar", size=12.5, weight=ft.FontWeight.W_700, color=t.VERDE),
                                 border=ft.Border.all(1.5, t.VERDE), border_radius=999, ink=True, width=84,
                                 alignment=ft.Alignment.CENTER, padding=ft.Padding.symmetric(vertical=6),
                                 on_click=lambda e: f.abrir_transferencia(self.app, transf=x))
            meio = [ft.Container(situacao, width=104, alignment=ft.Alignment.CENTER_RIGHT),
                    ft.Container(botao, width=92, alignment=ft.Alignment.CENTER)]
        else:
            meio = [ft.Container(width=202)]  # mesmo espaço da situação + botão, para alinhar o valor
        return ft.Container(ft.Row([
            ft.Row([ft.Container(width=40), t.selo_icone("SWAP_HORIZ_ROUNDED", t.AZUL, 38, 13),
                    ft.Column([ft.Row([ft.Text("Transferência", weight=ft.FontWeight.W_700, color=p.texto)] + selos,
                                      spacing=6),
                               ft.Text(f"{nomes_contas.get(x.de_conta_id, '?')} → {nomes_contas.get(x.para_conta_id, '?')}"
                                       + (f"  ·  {x.obs}" if x.obs else ""), size=12, color=p.texto_2)],
                              spacing=1)], spacing=10, expand=True),
            ft.Row([ft.Text(brl(x.valor), weight=ft.FontWeight.W_800, size=15, color=p.texto)] + meio +
                   [ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=itens_menu)],
                   spacing=6),
        ]), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=4, right=6, top=6, bottom=6))

    def encerrar_transf(self, x: contas.Transferencia, ultimo_mes: str) -> None:
        contas.encerrar_transferencia_recorrente(self.app.con, x.regra_id, ultimo_mes)
        self.app.recarregar()
        t.aviso(self.app.page, "Repetição encerrada.")

    # ---------- ações ----------
    def trocar_mes(self, mes: str) -> None:
        TelaLancamentos.mes = mes
        TelaLancamentos.selecionados = set()
        self.app.recarregar()

    def filtrar(self, **kw) -> None:
        for k, v in kw.items():
            setattr(TelaLancamentos, k, v)
        self.app.recarregar()

    def selecionar(self, chave, marcado: bool) -> None:
        if marcado:
            TelaLancamentos.selecionados.add(chave)
        else:
            TelaLancamentos.selecionados.discard(chave)
        self.app.recarregar()

    def limpar_selecao(self) -> None:
        TelaLancamentos.selecionados = set()
        self.app.recarregar()

    def efetivar_lote(self, itens: list[lanc.Item]) -> None:
        try:
            n = lanc.efetivar_lote(self.app.con, itens)
        except ValueError as ex:
            t.aviso(self.app.page, str(ex), erro=True)
            return
        pulados = len(itens) - n
        TelaLancamentos.selecionados = set()
        self.app.recarregar()
        t.aviso(self.app.page, f"{n} efetivado(s)." + (f" {pulados} sem conta ficaram de fora." if pulados else ""))

    def desfazer(self, i: lanc.Item) -> None:
        lanc.desfazer_efetivacao(self.app.con, i.id)
        self.app.recarregar()
        t.aviso(self.app.page, "Efetivação desfeita. O valor voltou para a conta.")

    def excluir(self, i: lanc.Item, forcar: str | None = None) -> None:
        def fazer(escopo):
            lanc.excluir(self.app.con, i, escopo)
            self.app.recarregar()
            t.aviso(self.app.page, "Excluído." if escopo == "este" else "Pronto, não repete mais daqui pra frente.")

        if forcar:
            f.escolher_escopo(self.app, "Encerrar a repetição?",
                              f"\"{i.descricao}\" deixa de aparecer a partir deste mês. Os meses anteriores ficam.",
                              [("proximos", "Encerrar")], fazer)
        elif i.regra_id or i.grupo:
            rot = ([("este", "Só este mês"), ("proximos", "Este e os próximos")] if i.regra_id
                   else [("este", "Só esta parcela"), ("proximos", "Esta e as próximas")])
            f.escolher_escopo(self.app, "Excluir", f"O que excluir de \"{i.descricao}\"?", rot, fazer)
        else:
            f.escolher_escopo(self.app, "Excluir lançamento?",
                              f"\"{i.descricao}\" de {brl(i.valor)}." + (" O valor volta para a conta." if i.efetivado else ""),
                              [("este", "Excluir")], fazer)

    def excluir_transf(self, x: contas.Transferencia) -> None:
        def fazer(_):
            contas.excluir_transferencia(self.app.con, x.id)
            self.app.recarregar()
            t.aviso(self.app.page, "Transferência excluída.")
        f.escolher_escopo(self.app, "Excluir transferência?", f"{brl(x.valor)} em {br(x.data)}.",
                          [("sim", "Excluir")], fazer)
