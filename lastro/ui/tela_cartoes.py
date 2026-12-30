"""Tela Cartões e Pessoas: faturas, compras, pessoas, próximos meses, assinaturas e análise."""

import os

import flet as ft

from lastro import cartoes as ct
from lastro import categorias as cat
from lastro import pessoas as ps
from lastro.datas import MESES, br, hoje_iso, mes_atual, mes_extenso, somar_meses
from lastro.dinheiro import brl
from lastro.ui import formularios_cartao as fc
from lastro.ui import tema as t
from lastro.ui.janela_resumo import abrir_resumo
from lastro.ui.analise_cartao import AbaAnaliseCartao
from lastro.ui.tela_lancamentos import seletor_mes

SITUACAO_COR = {"Paga": t.VERDE, "Aberta": t.AZUL, "Fechada": "#8b5cf6", "Parcial": t.AMARELO,
                "Vence hoje": t.AMARELO, "Atrasada": t.VERMELHO, "Sem fatura": "#64748b"}


class TelaCartoes:
    aba = os.environ.get("LASTRO_ABA_CARTOES", "faturas")  # a variável é só para a prévia
    mes = mes_atual()
    cartao_aberto: int | None = None
    pessoa_aberta: int | None = None
    filtro_dono = "todos"  # todos, minhas, outros

    def __init__(self, app):
        self.app = app

    # ------------------------------------------------------------ montagem
    def montar(self) -> ft.Control:
        app, p, cls = self.app, self.app.p, TelaCartoes
        topo = ft.Row([
            ft.Column([ft.Text("Cartões e Pessoas", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Faturas, compras e quem usa seus cartões.", color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([seletor_mes(app, cls.mes, self.trocar_mes),
                    t.botao_secundario(p, "Novo cartão", lambda e: fc.abrir_cartao(app), "CREDIT_CARD_ROUNDED"),
                    t.botao_primario("Nova compra", lambda e: fc.abrir_compra(app))], spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

        def aba(chave, rotulo, nome_icone):
            ativo = cls.aba == chave
            return ft.Container(ft.Row([ft.Icon(t.icone(nome_icone), size=16, color="#ffffff" if ativo else p.texto_2),
                                        ft.Text(rotulo, size=13.5, weight=ft.FontWeight.W_700,
                                                color="#ffffff" if ativo else p.texto_2)], spacing=6, tight=True),
                                padding=ft.Padding.symmetric(horizontal=16, vertical=9), border_radius=999,
                                bgcolor=t.AZUL_MARINHO_2 if ativo else None, ink=True,
                                on_click=lambda e: self.ir_aba(chave))
        abas = ft.Container(ft.Row([aba("faturas", "Faturas", "CREDIT_CARD_ROUNDED"),
                                    aba("pessoas", "Pessoas", "GROUP_ROUNDED"),
                                    aba("proximos", "Próximos meses", "CALENDAR_MONTH_ROUNDED"),
                                    aba("assinaturas", "Assinaturas", "SUBSCRIPTIONS_ROUNDED"),
                                    aba("analise", "Análise", "INSIGHTS_ROUNDED")], spacing=2, tight=True),
                            bgcolor=p.card, border_radius=999, padding=5)
        corpo = {"faturas": self.aba_faturas, "pessoas": self.aba_pessoas, "proximos": self.aba_proximos,
                 "assinaturas": self.aba_assinaturas,
                 "analise": lambda: AbaAnaliseCartao(app, cls.mes).montar()}[cls.aba]()
        return ft.Column([topo, ft.Row([abas]), corpo], spacing=18)

    # ------------------------------------------------------------ faturas
    def mini(self, nome_icone, cor, titulo, valor, sub, destaque=False):
        p = self.app.p
        cor_txt = "#ffffff" if destaque else p.texto
        conteudo = ft.Column([
            ft.Row([t.selo_icone(nome_icone, "#ffffff" if destaque else cor, 30, 10),
                    ft.Text(titulo, size=13.5, weight=ft.FontWeight.W_700, color=cor_txt)], spacing=10),
            ft.Text(valor, size=21, weight=ft.FontWeight.W_800, color=cor_txt),
            ft.Text(sub, size=12, color=t.alfa("#ffffff", 0.75) if destaque else p.texto_2)], spacing=6)
        if destaque:
            return ft.Container(conteudo, padding=20, border_radius=28, height=132, expand=True,
                                gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                                           colors=[t.AZUL_MARINHO, t.AZUL_MARINHO_2]))
        return ft.Container(t.card(p, conteudo, padding=20, height=132), expand=True)

    def aba_faturas(self) -> ft.Control:
        app, p, cls, con = self.app, self.app.p, TelaCartoes, self.app.con
        cartoes = ct.listar_cartoes(con)
        if not cartoes:
            return t.vazio(p, "CREDIT_CARD_ROUNDED", "Nenhum cartão ainda",
                           "Cadastre seus cartões com o dia do fechamento, do vencimento e o limite.",
                           t.botao_primario("Cadastrar primeiro cartão", lambda e: fc.abrir_cartao(app)))
        r = ct.resumo_mes(con, cls.mes)
        limite_total = sum(c.limite for c in cartoes)
        disponivel = sum(ct.limite_disponivel(con, c) for c in cartoes)
        n_parc, falta_parc = ct.parceladas_ativas(con)
        cards = ft.Row([
            self.mini("RECEIPT_LONG_ROUNDED", t.AZUL, "Faturas do mês", brl(r["total"]),
                      f"falta pagar {brl(r['falta'])}", destaque=True),
            self.mini("PERSON_ROUNDED", t.VERMELHO, "Sua parte", brl(r["parte_felipe"]), "é o que entra no balanço"),
            self.mini("GROUP_ROUNDED", "#8b5cf6", "Dos outros", brl(r["dos_outros"]), "a receber das pessoas"),
            self.mini("TRENDING_DOWN_ROUNDED", t.AMARELO, "Sua dívida daqui pra frente",
                      brl(ct.divida_felipe(con)), f"{n_parc} parcelada(s) · {brl(falta_parc)}"),
            self.mini("SPEED_ROUNDED", t.VERDE, "Limite disponível", brl(disponivel), f"de {brl(limite_total)}"),
        ], spacing=14)
        faturas = {f.cartao.id: f for f in r["faturas"]}
        visuais = [self.cartao_visual(c, faturas.get(c.id) or ct.fatura(con, c.id, cls.mes)) for c in cartoes]
        grade = ft.ResponsiveRow([ft.Container(v, col={"xs": 12, "md": 6, "xl": 4}) for v in visuais],
                                 spacing=16, run_spacing=16)
        partes = [cards, grade]
        if cls.cartao_aberto and any(c.id == cls.cartao_aberto for c in cartoes):
            partes.append(self.detalhe_fatura(ct.fatura(con, cls.cartao_aberto, cls.mes)))
        return ft.Column(partes, spacing=18)

    def cartao_visual(self, c: ct.Cartao, f: ct.Fatura) -> ft.Control:
        app, con = self.app, self.app.con
        situacao = f.situacao()
        disp = ct.limite_disponivel(con, c)
        usado = 0 if c.limite <= 0 else max(0.0, min(1.0, 1 - disp / c.limite))
        branco, suave = "#ffffff", t.alfa("#ffffff", 0.78)

        def par(rotulo, valor):
            return ft.Column([ft.Text(rotulo, size=11.5, color=suave),
                              ft.Text(valor, size=14.5, weight=ft.FontWeight.W_700, color=branco)], spacing=0,
                             expand=True)

        def acao(rotulo, nome_icone, fn):
            return ft.Container(ft.Row([ft.Icon(t.icone(nome_icone), size=16, color=branco),
                                        ft.Text(rotulo, size=12.5, weight=ft.FontWeight.W_700, color=branco)],
                                       spacing=6, tight=True),
                                bgcolor=t.alfa("#ffffff", 0.16), border_radius=999, ink=True,
                                padding=ft.Padding.symmetric(horizontal=14, vertical=8), on_click=fn)

        menu = ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=branco, items=[
            ft.PopupMenuItem(content=ft.Text("Editar cartão"), icon=ft.Icons.EDIT_ROUNDED,
                             on_click=lambda e: fc.abrir_cartao(app, c)),
            ft.PopupMenuItem(content=ft.Text("Corrigir limite pelo banco"), icon=ft.Icons.TUNE_ROUNDED,
                             on_click=lambda e: fc.abrir_corrigir_limite(app, c)),
            ft.PopupMenuItem(content=ft.Text("Desativar"), icon=ft.Icons.ARCHIVE_ROUNDED,
                             on_click=lambda e: self.desativar(c))])
        selo = ft.Container(ft.Text(situacao, size=11.5, weight=ft.FontWeight.W_800, color=branco),
                            bgcolor=t.alfa(SITUACAO_COR.get(situacao, "#64748b"), 0.9), border_radius=999,
                            padding=ft.Padding.symmetric(horizontal=10, vertical=4))
        aberto = TelaCartoes.cartao_aberto == c.id
        prox = ct.proxima_fatura(con, c.id, f.mes) if situacao == "Sem fatura" else None
        return ft.Container(ft.Column([
            ft.Row([ft.Row([ft.Icon(ft.Icons.CREDIT_CARD_ROUNDED, color=branco, size=22),
                            ft.Text(c.nome, size=17, weight=ft.FontWeight.W_800, color=branco),
                            ft.Text(f"•••• {c.final}" if c.final else "", size=12.5, color=suave)], spacing=8),
                    ft.Row([selo, menu], spacing=0)], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            *self.valores_fatura(f, suave, branco, par),
            ft.Column([
                ft.ProgressBar(value=usado, color=branco, bgcolor=t.alfa("#ffffff", 0.22), bar_height=7,
                               border_radius=999),
                ft.Text(f"Disponível {brl(disp)} de {brl(c.limite)}", size=11.5, color=suave)], spacing=4),
            ft.Row([acao("Ver a próxima", "ARROW_FORWARD_ROUNDED", lambda e: self.ir_para(c.id, prox.mes))
                    if prox else
                    acao("Fechar compras" if aberto else "Ver compras", "LIST_ALT_ROUNDED",
                         lambda e: self.abrir_fatura(c.id)),
                    acao("Pagar", "PAYMENTS_ROUNDED", lambda e: fc.abrir_pagamento(app, c.id, TelaCartoes.mes))
                    if f.falta > 0 else ft.Container()], spacing=8),
        ], spacing=10), padding=22, border_radius=28, height=300,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=[c.cor, t.AZUL_MARINHO]),
            border=ft.Border.all(3, "#ffffff" if aberto else ft.Colors.TRANSPARENT))

    def detalhe_fatura(self, f: ct.Fatura) -> ft.Control:
        app, p, con, cls = self.app, self.app.p, self.app.con, TelaCartoes
        nomes = ps.nomes(con)
        cats = {}
        for principal in cat.arvore(con, None):
            for x in [principal] + principal.filhas:
                cats[x.id] = x
        itens = f.itens
        if cls.filtro_dono == "minhas":
            itens = [i for i in itens if i.pessoa_id is None]
        elif cls.filtro_dono == "outros":
            itens = [i for i in itens if i.pessoa_id is not None]

        def filtro(chave, rotulo):
            ativo = cls.filtro_dono == chave
            return ft.Container(ft.Text(rotulo, size=12.5, weight=ft.FontWeight.W_700,
                                        color="#ffffff" if ativo else p.texto_2),
                                padding=ft.Padding.symmetric(horizontal=12, vertical=6), border_radius=999,
                                bgcolor=t.AZUL_MARINHO_2 if ativo else None, ink=True,
                                on_click=lambda e: self.filtrar_dono(chave))

        linhas = []
        for i in itens:
            c = cats.get(i.categoria_id)
            nome_icone, cor = (c.icone, c.cor) if c else ("LABEL_ROUNDED", "#94a3b8")
            dono = t.pilula(nomes.get(i.pessoa_id, "?"), "#8b5cf6", tamanho=10.5) if i.pessoa_id \
                else t.pilula("Sua", t.AZUL, tamanho=10.5)
            selos = [dono]
            if i.rotulo:
                selos.append(t.pilula(i.rotulo, "#0ea5e9" if i.rotulo == "Fixo" else "#a855f7", tamanho=10.5))
            if i.tipo != "compra":
                selos.append(t.pilula(ct.TIPOS_COMPRA[i.tipo], "#64748b", tamanho=10.5))
            sub = br(i.data) + (f"  ·  {cat.nome_completo(con, i.categoria_id)}" if i.categoria_id and
                                not i.pessoa_id else "")
            linhas.append(ft.Container(ft.Row([
                ft.Row([t.selo_icone(nome_icone, cor, 36, 12),
                        ft.Column([ft.Row([ft.Text(i.descricao, weight=ft.FontWeight.W_700, color=p.texto,
                                                   size=14)] + selos, spacing=6),
                                   ft.Text(sub, size=12, color=p.texto_2)], spacing=1)], spacing=10, expand=True),
                ft.Text(brl(i.valor, i.valor < 0), weight=ft.FontWeight.W_800, size=14.5,
                        color=p.positivo if i.valor < 0 else p.texto),
                ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2,
                                   items=self.menu_compra(i.compra_id)),
            ], spacing=8), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=6, right=6, top=6,
                                                                                        bottom=6)))
        if f.credito_anterior:
            linhas.insert(0, ft.Container(ft.Row([
                ft.Row([t.selo_icone("SAVINGS_ROUNDED", t.VERDE, 36, 12),
                        ft.Text("Crédito da fatura anterior (pagou a mais)", weight=ft.FontWeight.W_700,
                                color=p.texto)], spacing=10, expand=True),
                ft.Text(brl(-f.credito_anterior, True), weight=ft.FontWeight.W_800, color=p.positivo),
                ft.Container(width=40)], spacing=8), bgcolor=p.suave, border_radius=999, padding=6))
        if not linhas:
            linhas.append(ft.Text("Nenhuma compra nesta fatura.", color=p.texto_2))

        pags = ct.pagamentos(con, f.cartao.id, f.mes)
        nomes_contas = {k: v for k, v in fc.opcoes_contas(con)}
        bloco_pag = []
        for r in pags:
            quem = (f"Você, da {nomes_contas.get(r['conta_id'], 'conta')}" if r["conta_id"]
                    else f"{nomes.get(r['pessoa_id'], '?')} pagou direto")
            bloco_pag.append(ft.Row([
                ft.Text(f"{br(r['data'])}  ·  {quem}", color=p.texto_2, size=13, expand=True),
                ft.Text(brl(r["valor"]), weight=ft.FontWeight.W_700, color=p.texto),
                ft.IconButton(ft.Icons.UNDO_ROUNDED, icon_color=p.texto_2, icon_size=18,
                              tooltip="Desfazer este pagamento", on_click=lambda e, i=r["id"]: self.desfazer_pag(i)),
            ], spacing=8))

        return t.card(p, ft.Column([
            t.titulo_card(p, "LIST_ALT_ROUNDED", f.cartao.cor,
                          f"{f.cartao.nome} · fatura de {mes_extenso(f.mes).lower()}",
                          ft.Container(ft.Row([filtro("todos", "Todas"), filtro("minhas", "Só minhas"),
                                               filtro("outros", "Dos outros")], spacing=2, tight=True),
                                       bgcolor=p.suave, border_radius=999, padding=4)),
            ft.Column(linhas, spacing=4),
            ft.Divider(color=p.linha) if bloco_pag else ft.Container(),
            ft.Text("Pagamentos", weight=ft.FontWeight.W_700, color=p.texto) if bloco_pag else ft.Container(),
            ft.Column(bloco_pag, spacing=2),
        ], spacing=10))

    def menu_compra(self, compra_id: int) -> list:
        app = self.app
        compra = ct.obter_compra(app.con, compra_id)
        itens = [ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                  on_click=lambda e: fc.abrir_compra(app, compra))]
        if compra.tipo == "compra":
            itens.append(ft.PopupMenuItem(content=ft.Text("Estorno"), icon=ft.Icons.UNDO_ROUNDED,
                                          on_click=lambda e: fc.abrir_estorno(app, compra)))
            if compra.fixo:
                itens.append(ft.PopupMenuItem(content=ft.Text("Mudou o valor"), icon=ft.Icons.PRICE_CHANGE_ROUNDED,
                                              on_click=lambda e: fc.abrir_reajuste(app, compra)))
            elif compra.parcelas > 1:
                itens.append(ft.PopupMenuItem(content=ft.Text("Antecipar parcelas"),
                                              icon=ft.Icons.FAST_FORWARD_ROUNDED,
                                              on_click=lambda e: fc.abrir_antecipar(app, compra)))
        itens.append(ft.PopupMenuItem(content=ft.Text("Excluir compra"), icon=ft.Icons.DELETE_ROUNDED,
                                      on_click=lambda e: self.excluir_compra(compra)))
        return itens

    # ------------------------------------------------------------ pessoas
    def aba_pessoas(self) -> ft.Control:
        app, p, con, cls = self.app, self.app.p, self.app.con, TelaCartoes
        if cls.pessoa_aberta:
            try:
                return self.extrato_pessoa(cls.pessoa_aberta)
            except ValueError:
                cls.pessoa_aberta = None
        lista = ps.resumo(con)
        topo = ft.Row([ft.Text("Quem usa seus cartões ou pegou dinheiro sem juros.", color=p.texto_2, size=13.5),
                       t.botao_primario("Nova pessoa", lambda e: fc.abrir_pessoa(app))],
                      alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        if not lista:
            return ft.Column([topo, t.vazio(p, "GROUP_ROUNDED", "Nenhuma pessoa ainda",
                                            "Elas aparecem aqui quando você marca uma compra como de outra pessoa.")],
                             spacing=16)
        total = sum(max(0, d) for _, d, _ in lista)
        cards = []
        for pe, deve, futuro in lista:
            nome = pe.apelido or pe.nome
            cor = t.VERMELHO if deve > 0 else (t.VERDE if deve < 0 else "#64748b")
            texto = "deve hoje" if deve >= 0 else "você deve a essa pessoa"
            cards.append(ft.Container(t.card(p, ft.Column([
                ft.Row([ft.Row([ft.Container(ft.Text(nome[:1].upper(), color="#ffffff", weight=ft.FontWeight.W_800),
                                             width=38, height=38, border_radius=999, bgcolor="#8b5cf6",
                                             alignment=ft.Alignment.CENTER),
                                ft.Text(nome, size=16, weight=ft.FontWeight.W_800, color=p.texto, expand=True,
                                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)], spacing=10, expand=True),
                        ft.IconButton(ft.Icons.SEND_ROUNDED, icon_color=t.VERDE, icon_size=20,
                                      tooltip="Resumo de tudo para o WhatsApp",
                                      on_click=lambda e, pe=pe: abrir_resumo(app, pe.id)),
                        ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=[
                            ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                             on_click=lambda e, pe=pe: fc.abrir_pessoa(app, pe)),
                            ft.PopupMenuItem(content=ft.Text("Emprestar sem juros"), icon=ft.Icons.OUTBOX_ROUNDED,
                                             on_click=lambda e, pe=pe: fc.abrir_movimento_pessoa(app, pe.id,
                                                                                                 "emprestar")),
                            ft.PopupMenuItem(content=ft.Text("Deixar pra lá"), icon=ft.Icons.VOLUNTEER_ACTIVISM_ROUNDED,
                                             on_click=lambda e, pe=pe: fc.abrir_movimento_pessoa(app, pe.id,
                                                                                                 "perdoar"))])],
                       alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Text(brl(abs(deve)), size=24, weight=ft.FontWeight.W_800, color=cor),
                ft.Text(f"{texto} · a vencer {brl(futuro)}", size=12.5, color=p.texto_2),
                ft.Row([t.botao_secundario(p, "Extrato", lambda e, pe=pe: self.abrir_pessoa(pe.id),
                                           "RECEIPT_LONG_ROUNDED"),
                        t.botao_secundario(p, "Recebi", lambda e, pe=pe: fc.abrir_movimento_pessoa(app, pe.id,
                                                                                                    "receber"),
                                           "CALL_RECEIVED_ROUNDED")], spacing=8),
            ], spacing=8), height=200), col={"xs": 12, "md": 6, "xl": 4}))
        return ft.Column([topo, ft.Text(f"Somando tudo, as pessoas te devem {brl(total)} hoje.", color=p.texto,
                                        weight=ft.FontWeight.W_700),
                          ft.ResponsiveRow(cards, spacing=16, run_spacing=16)], spacing=16)

    def extrato_pessoa(self, pessoa_id: int) -> ft.Control:
        app, p, con, cls = self.app, self.app.p, self.app.con, TelaCartoes
        e = ps.extrato(con, pessoa_id, cls.mes)
        nome = e.pessoa.apelido or e.pessoa.nome
        grupos: dict[str, list] = {}
        for l in e.linhas:
            grupos.setdefault(l.grupo, []).append(l)
        blocos = [ft.Row([ft.Text("Saldo anterior", color=p.texto_2), ft.Text(brl(e.saldo_anterior), color=p.texto,
                                                                             weight=ft.FontWeight.W_700)],
                         alignment=ft.MainAxisAlignment.SPACE_BETWEEN)]
        for g, ls in grupos.items():
            blocos.append(ft.Text(g, weight=ft.FontWeight.W_800, color=p.texto, size=14))
            for l in ls:
                blocos.append(ft.Container(ft.Row([
                    ft.Row([ft.Text(l.descricao, color=p.texto, weight=ft.FontWeight.W_600)]
                           + ([t.pilula(l.rotulo, "#a855f7", tamanho=10.5)] if l.rotulo else []), spacing=6,
                           expand=True),
                    ft.Text(br(l.data)[:5], color=p.texto_2, size=12.5, width=50),
                    ft.Text(brl(l.valor, l.valor < 0), weight=ft.FontWeight.W_700, width=120,
                            text_align=ft.TextAlign.RIGHT, color=p.positivo if l.valor < 0 else p.texto),
                    ft.IconButton(ft.Icons.UNDO_ROUNDED, icon_size=16, icon_color=p.texto_2, tooltip="Desfazer",
                                  on_click=lambda ev, l=l: self.desfazer_mov(l))
                    if l.tipo in ("pagamento", "emprestimo", "perdao") else ft.Container(width=40),
                ], spacing=8), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=16, right=6, top=2,
                                                                                            bottom=2)))
        cor_saldo = t.VERMELHO if e.saldo > 0 else t.VERDE
        blocos.append(ft.Row([ft.Text("Saldo", weight=ft.FontWeight.W_800, color=p.texto, size=16),
                              ft.Text(brl(e.saldo), weight=ft.FontWeight.W_800, color=cor_saldo, size=18)],
                             alignment=ft.MainAxisAlignment.SPACE_BETWEEN))
        proj = ps.projecao(con, pessoa_id, 6)
        linhas_proj = [ft.Row([ft.Text(mes_extenso(m), color=p.texto, expand=True),
                               ft.Text(f"+ {brl(v)}", color=p.texto_2, width=130, text_align=ft.TextAlign.RIGHT),
                               ft.Text(brl(s), color=p.texto, weight=ft.FontWeight.W_700, width=130,
                                       text_align=ft.TextAlign.RIGHT)]) for m, v, s in proj]
        return ft.Column([
            ft.Row([ft.Row([ft.IconButton(ft.Icons.ARROW_BACK_ROUNDED, icon_color=p.texto,
                                          on_click=lambda ev: self.abrir_pessoa(None)),
                            ft.Text(f"Extrato de {nome} · {mes_extenso(cls.mes).lower()}", size=18,
                                    weight=ft.FontWeight.W_800, color=p.texto)], spacing=4),
                    ft.Row([t.botao_secundario(p, "Resumo de tudo", lambda ev: abrir_resumo(app, pessoa_id),
                                               "SEND_ROUNDED"),
                            t.botao_secundario(p, "Copiar este mês", lambda ev: self.copiar(pessoa_id),
                                               "CONTENT_COPY_ROUNDED"),
                            t.botao_primario("Recebi", lambda ev: fc.abrir_movimento_pessoa(app, pessoa_id, "receber"),
                                             "CALL_RECEIVED_ROUNDED", cor=t.VERDE)], spacing=8)],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.ResponsiveRow([
                ft.Container(t.card(p, ft.Column(blocos, spacing=6)), col={"xs": 12, "lg": 7}),
                ft.Container(t.card(p, ft.Column([t.titulo_card(p, "CALENDAR_MONTH_ROUNDED", t.AZUL,
                                                                "Próximos meses (sem nenhum pagamento)"),
                                                  ft.Row([ft.Text("Mês", color=p.texto_2, size=12, expand=True),
                                                          ft.Text("Entra", color=p.texto_2, size=12, width=130,
                                                                  text_align=ft.TextAlign.RIGHT),
                                                          ft.Text("Saldo", color=p.texto_2, size=12, width=130,
                                                                  text_align=ft.TextAlign.RIGHT)])]
                                                 + linhas_proj, spacing=8)), col={"xs": 12, "lg": 5}),
            ], spacing=16, run_spacing=16),
        ], spacing=14)

    # ------------------------------------------------------------ próximos meses
    def aba_proximos(self) -> ft.Control:
        p, con = self.app.p, self.app.con
        cartoes = ct.listar_cartoes(con, incluir_inativos=True)
        inicio = mes_atual()
        cab = ft.Container(ft.Row([ft.Text("Mês", expand=True, color=p.texto_2, weight=ft.FontWeight.W_700, size=12.5)]
                                  + [ft.Text(x, width=150, text_align=ft.TextAlign.RIGHT, color=p.texto_2,
                                             weight=ft.FontWeight.W_700, size=12.5)
                                     for x in ("Total das faturas", "Sua parte", "Dos outros")]),
                           padding=ft.Padding.symmetric(horizontal=16))
        linhas, tot = [cab], [0, 0, 0]
        for n in range(12):
            mes = somar_meses(inicio, n)
            fs = [ct.fatura(con, c.id, mes) for c in cartoes]
            v = [sum(max(0, f.total) for f in fs), sum(f.parte_felipe for f in fs), sum(f.dos_outros for f in fs)]
            tot = [a + b for a, b in zip(tot, v)]
            linhas.append(ft.Container(ft.Row([ft.Text(mes_extenso(mes), expand=True, color=p.texto,
                                                       weight=ft.FontWeight.W_600)]
                                              + [ft.Text(brl(x), width=150, text_align=ft.TextAlign.RIGHT,
                                                         color=p.texto) for x in v]),
                                       bgcolor=p.suave, border_radius=999,
                                       padding=ft.Padding.symmetric(horizontal=16, vertical=10)))
        linhas.append(ft.Container(ft.Row([ft.Text("Total 12 meses", expand=True, color=p.texto,
                                                   weight=ft.FontWeight.W_800)]
                                          + [ft.Text(brl(x), width=150, text_align=ft.TextAlign.RIGHT, color=p.texto,
                                                     weight=ft.FontWeight.W_800) for x in tot]),
                                   padding=ft.Padding.symmetric(horizontal=16, vertical=10)))
        return t.card(p, ft.Column([t.titulo_card(p, "CALENDAR_MONTH_ROUNDED", t.AZUL,
                                                  "Próximos 12 meses (parcelas e assinaturas já lançadas)")]
                                   + linhas, spacing=6))

    # ------------------------------------------------------------ assinaturas
    def aba_assinaturas(self) -> ft.Control:
        app, p, con = self.app, self.app.p, self.app.con
        lista = ct.assinaturas(con)
        cartoes = {c.id: c.nome for c in ct.listar_cartoes(con, incluir_inativos=True)}
        nomes = ps.nomes(con)
        if not lista:
            return t.vazio(p, "SUBSCRIPTIONS_ROUNDED", "Nenhuma assinatura",
                           "Compras marcadas como \"Todo mês\" (streaming, academia, apps) aparecem aqui.")
        linhas = []
        for c, v in sorted(lista, key=lambda x: -x[1]):
            dono = ", ".join(nomes.get(pid, "?") if pid else "Sua" for pid, _ in c.donos)
            linhas.append(ft.Container(ft.Row([
                ft.Row([t.selo_icone("SUBSCRIPTIONS_ROUNDED", "#ec4899", 36, 12),
                        ft.Column([ft.Text(c.descricao, weight=ft.FontWeight.W_700, color=p.texto),
                                   ft.Text(f"{cartoes.get(c.cartao_id, '?')} · {dono}"
                                           + (f" · até {mes_extenso(c.mes_fim).lower()}" if c.mes_fim else ""),
                                           size=12, color=p.texto_2)], spacing=1)], spacing=10, expand=True),
                ft.Text(brl(v) + " /mês", weight=ft.FontWeight.W_800, color=p.texto),
                ft.PopupMenuButton(icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2, items=[
                    ft.PopupMenuItem(content=ft.Text("Mudou o valor"), icon=ft.Icons.PRICE_CHANGE_ROUNDED,
                                     on_click=lambda e, c=c: fc.abrir_reajuste(app, c)),
                    ft.PopupMenuItem(content=ft.Text("Cancelei (parar)"), icon=ft.Icons.STOP_CIRCLE_ROUNDED,
                                     on_click=lambda e, c=c: self.cancelar_assinatura(c))])],
                spacing=8), bgcolor=p.suave, border_radius=999, padding=6))
        total = sum(v for _, v in lista)
        return t.card(p, ft.Column([t.titulo_card(p, "SUBSCRIPTIONS_ROUNDED", "#ec4899",
                                                  f"Assinaturas ativas · {brl(total)} por mês "
                                                  f"({brl(total * 12)} por ano)")] + linhas, spacing=6))

    # ------------------------------------------------------------ ações
    def trocar_mes(self, mes: str) -> None:
        TelaCartoes.mes = mes
        self.app.recarregar()

    def ir_aba(self, aba: str) -> None:
        TelaCartoes.aba = aba
        TelaCartoes.pessoa_aberta = None
        self.app.recarregar()

    def valores_fatura(self, f: ct.Fatura, suave: str, branco: str, par) -> list[ft.Control]:
        """Valor grande da fatura. Mês sem fatura: mostra a próxima em vez de R$ 0."""
        prox = ct.proxima_fatura(self.app.con, f.cartao.id, f.mes) if f.situacao() == "Sem fatura" else None
        if prox is None:
            return [ft.Text(f"Fecha {br(f.fechamento)[:5]} · vence {br(f.vencimento)[:5]}", size=12, color=suave),
                    ft.Text(brl(max(0, f.total)), size=28, weight=ft.FontWeight.W_800, color=branco),
                    ft.Row([par("Sua parte", brl(f.parte_felipe)), par("Dos outros", brl(f.dos_outros)),
                            par("Pago" if f.falta == 0 else "Falta", brl(f.pago if f.falta == 0 else f.falta))],
                           spacing=8)]
        nome = MESES[int(prox.mes[5:7]) - 1]
        return [ft.Text(f"Nada neste mês · próxima: {nome}, vence {br(prox.vencimento)[:5]}", size=12, color=suave),
                ft.Text(brl(max(0, prox.total)), size=28, weight=ft.FontWeight.W_800, color=branco),
                ft.Row([par("Sua parte", brl(prox.parte_felipe)), par("Dos outros", brl(prox.dos_outros)),
                        par("Fatura de", nome.capitalize())], spacing=8)]

    def ir_para(self, cartao_id: int, mes: str) -> None:
        TelaCartoes.mes, TelaCartoes.cartao_aberto = mes, cartao_id
        self.app.recarregar()

    def abrir_fatura(self, cartao_id: int) -> None:
        TelaCartoes.cartao_aberto = None if TelaCartoes.cartao_aberto == cartao_id else cartao_id
        self.app.recarregar()

    def filtrar_dono(self, chave: str) -> None:
        TelaCartoes.filtro_dono = chave
        self.app.recarregar()

    def abrir_pessoa(self, pessoa_id: int | None) -> None:
        TelaCartoes.pessoa_aberta = pessoa_id
        self.app.recarregar()

    def copiar(self, pessoa_id: int) -> None:
        texto = ps.texto_whatsapp(self.app.con, pessoa_id, TelaCartoes.mes)
        self.app.page.run_task(ft.Clipboard().set, texto)
        t.aviso(self.app.page, "Copiado. É só colar no WhatsApp.")

    def desativar(self, c: ct.Cartao) -> None:
        try:
            ct.desativar_cartao(self.app.con, c.id)
        except ValueError as ex:
            t.aviso(self.app.page, str(ex), erro=True)
            return
        t.aviso(self.app.page, f"{c.nome} desativado.")
        self.app.recarregar()

    def desfazer_pag(self, pagamento_id: int) -> None:
        ct.desfazer_pagamento(self.app.con, pagamento_id)
        t.aviso(self.app.page, "Pagamento desfeito.")
        self.app.recarregar()

    def desfazer_mov(self, l: ps.LinhaExtrato) -> None:
        if l.tipo == "pagamento_cartao":
            ct.desfazer_pagamento(self.app.con, l.ref_id)
        else:
            ps.desfazer_movimento(self.app.con, l.ref_id)
        t.aviso(self.app.page, "Desfeito.")
        self.app.recarregar()

    def cancelar_assinatura(self, c: ct.Compra) -> None:
        cartao = ct.obter_cartao(self.app.con, c.cartao_id)
        ultimo = ct.fatura_aberta(cartao)
        ct.encerrar_fixo(self.app.con, c.id, ultimo)
        t.aviso(self.app.page, f"Assinatura encerrada. A última cobrança é na fatura de {mes_extenso(ultimo).lower()}.")
        self.app.recarregar()

    def excluir_compra(self, compra: ct.Compra) -> None:
        p = self.app.p

        def fazer(e):
            self.app.page.pop_dialog()
            ct.excluir_compra(self.app.con, compra.id)
            t.aviso(self.app.page, "Compra excluída.")
            self.app.recarregar()

        self.app.page.show_dialog(t.dialogo(p, "Excluir compra?", ft.Text(
            f"\"{compra.descricao}\" de {brl(compra.valor)}, com todas as parcelas.", color=p.texto_2), [
            ft.TextButton("Cancelar", on_click=lambda e: self.app.page.pop_dialog()),
            t.botao_primario("Excluir", fazer, "DELETE_ROUNDED", cor=t.VERMELHO)], largura=440))
