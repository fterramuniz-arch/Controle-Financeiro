"""Tela Contas: resumo no topo, um cartãozinho por conta, cadastro e edição."""

import flet as ft

from datetime import date, timedelta

from lastro import contas
from lastro import lancamentos as lanc
from lastro.datas import br, hoje_iso, mes_atual, para_iso
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import formularios as f
from lastro.ui import tema as t

ICONE_TIPO = {
    "corrente": "ACCOUNT_BALANCE_ROUNDED",
    "poupanca": "SAVINGS_ROUNDED",
    "digital": "PHONE_IPHONE_ROUNDED",
    "dinheiro": "PAYMENTS_ROUNDED",
}


class TelaContas:
    def __init__(self, app):
        self.app = app

    # ---------- tela ----------
    def montar(self) -> ft.Control:
        app, p = self.app, self.app.p
        r = contas.resumo(app.con)
        lista = contas.listar(app.con)
        inativas = [c for c in contas.listar(app.con, incluir_inativas=True) if not c.ativa]

        topo = ft.Row([
            ft.Column([ft.Text("Contas", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Onde o seu dinheiro está guardado.", color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([t.botao_secundario(p, "Transferir", lambda e: f.abrir_transferencia(app), "SWAP_HORIZ_ROUNDED"),
                    t.botao_primario("Nova conta", lambda e: self.abrir_formulario())], spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

        resumo = ft.Row([
            ft.Container(
                expand=True, padding=24, border_radius=30, height=150,
                gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                           colors=[t.AZUL_MARINHO, t.AZUL_MARINHO_2]),
                content=ft.Column([
                    ft.Row([t.selo_icone("ACCOUNT_BALANCE_WALLET_ROUNDED", "#ffffff", 32, 11),
                            ft.Text("Saldo disponível", color="#ffffff", weight=ft.FontWeight.W_700)], spacing=10),
                    ft.Text(brl(r["disponivel"]), size=32, weight=ft.FontWeight.W_800, color="#ffffff"),
                    ft.Text("Soma das contas que entram no dia a dia.", size=12.5, color=t.alfa("#ffffff", 0.75)),
                ], spacing=8)),
            self.mini_card("EVENT_ROUNDED", t.VERMELHO if r["previsto_fim_mes"] < 0 else "#0ea5e9",
                           "Previsto no fim do mês", brl(r["previsto_fim_mes"]),
                           "Atenção: vai faltar dinheiro." if r["previsto_fim_mes"] < 0
                           else "Saldo de hoje + o que ainda vai entrar e sair."),
            self.mini_card("SHIELD_ROUNDED", "#a855f7", "Fora do disponível", brl(r["fora"]),
                           "Reservas que você separou do dia a dia."),
        ], spacing=20)

        if lista:
            cartoes = ft.ResponsiveRow([self.cartao_conta(c) for c in lista], spacing=20, run_spacing=20)
        else:
            cartoes = t.vazio(p, "ACCOUNT_BALANCE_ROUNDED", "Nenhuma conta ainda",
                              "Cadastre a sua conta corrente, a poupança, as caixinhas e o dinheiro vivo.\n"
                              "Basta o nome e o saldo de hoje.",
                              t.botao_primario("Cadastrar primeira conta", lambda e: self.abrir_formulario()))

        partes: list[ft.Control] = [topo, resumo]
        negativas = [c for c in lista if contas.previsto_fim_mes(app.con, c.id) < 0]
        if negativas:
            partes.append(ft.Container(ft.Row([
                ft.Icon(ft.Icons.WARNING_ROUNDED, color="#ffffff"),
                ft.Text("Saldo negativo previsto até o fim do mês em: " + ", ".join(c.nome for c in negativas)
                        + ". Vale transferir ou rever as contas a pagar.", color="#ffffff", weight=ft.FontWeight.W_600,
                        expand=True)], spacing=10), bgcolor=t.VERMELHO, border_radius=22, padding=16))
        partes.append(cartoes)
        if inativas:
            partes.append(t.card(p, ft.Column(
                [t.titulo_card(p, "INVENTORY_2_ROUNDED", "#64748b", f"Contas desativadas ({len(inativas)})")]
                + [ft.Container(ft.Row([
                    ft.Text(c.nome, color=p.texto_2, weight=ft.FontWeight.W_600),
                    ft.TextButton("Reativar", on_click=lambda e, c=c: self.reativar(c.id))],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=18, vertical=4))
                   for c in inativas], spacing=8)))
        return ft.Column(partes, spacing=20)

    def mini_card(self, nome_icone, cor, titulo, valor, texto) -> ft.Container:
        p = self.app.p
        return t.card(p, ft.Column([
            t.titulo_card(p, nome_icone, cor, titulo),
            ft.Text(valor, size=26, weight=ft.FontWeight.W_800, color=p.texto),
            ft.Text(texto, size=12.5, color=p.texto_2),
        ], spacing=8), expand=True, height=150, padding=22)

    def cartao_conta(self, c: contas.Conta) -> ft.Container:
        p = self.app.p
        valor = contas.saldo(self.app.con, c.id)
        menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2,
            items=[ft.PopupMenuItem(content=ft.Text("Editar conta"), icon=ft.Icons.EDIT_ROUNDED,
                                    on_click=lambda e: self.abrir_formulario(c)),
                   ft.PopupMenuItem(content=ft.Text("Desativar"), icon=ft.Icons.ARCHIVE_ROUNDED,
                                    on_click=lambda e: self.desativar(c))])
        selos = [t.pilula(contas.TIPOS[c.tipo], c.cor, tamanho=11)]
        if not c.no_disponivel:
            selos.append(t.pilula("Fora do disponível", "#a855f7", tamanho=11))
        ultima = contas.ultima_conferencia(self.app.con, c.id)
        limite = (date.today() - timedelta(days=30)).isoformat()
        if (ultima or c.data_saldo_inicial) < limite:
            selos.append(t.pilula("Conferir saldo", t.AMARELO, tamanho=11))
        previsto = contas.previsto_fim_mes(self.app.con, c.id)

        def acao(nome_icone, rotulo, fn):
            return ft.Container(ft.Row([ft.Icon(t.icone(nome_icone), size=16, color=p.texto_2),
                                        ft.Text(rotulo, size=12.5, weight=ft.FontWeight.W_600, color=p.texto)],
                                       spacing=4, tight=True),
                                bgcolor=p.suave, border_radius=999, ink=True, on_click=fn,
                                padding=ft.Padding.symmetric(horizontal=12, vertical=7))

        return ft.Container(
            col={"xs": 12, "md": 6, "xl": 4},
            content=t.card(p, ft.Column([
                ft.Row([
                    ft.Row([t.selo_icone(ICONE_TIPO[c.tipo], c.cor, 44, 15, solido=True),
                            ft.Column([ft.Text(c.nome, size=16, weight=ft.FontWeight.W_800, color=p.texto),
                                       ft.Text(c.banco or "—", size=12.5, color=p.texto_2)], spacing=0)],
                           spacing=12),
                    menu,
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Text(brl(valor), size=26, weight=ft.FontWeight.W_800,
                        color=p.negativo if valor < 0 else p.texto),
                ft.Text(f"Previsto no fim do mês: {brl(previsto)}", size=12.5,
                        color=p.negativo if previsto < 0 else p.texto_2, weight=ft.FontWeight.W_600),
                ft.Row(selos, spacing=6, wrap=True),
                ft.Text(f"Última conferência: {br(ultima)}" if ultima else
                        f"Saldo inicial de {brl(c.saldo_inicial)} em {br(c.data_saldo_inicial)}",
                        size=12, color=p.texto_3),
                ft.Row([acao("EDIT_ROUNDED", "Editar saldo", lambda e: self.abrir_editar_saldo(c)),
                        acao("FACT_CHECK_ROUNDED", "Conferir", lambda e: self.abrir_conferencia(c)),
                        acao("LIST_ALT_ROUNDED", "Extrato", lambda e: self.abrir_extrato(c)),
                        acao("TRENDING_UP_ROUNDED", "Rendeu", lambda e: self.abrir_rendeu(c))], spacing=6, wrap=True),
            ], spacing=8)),
        )

    # ---------- ações ----------
    def abrir_formulario(self, c: contas.Conta | None = None) -> None:
        app, p = self.app, self.app.p
        nova = c is None
        usadas = {x.cor for x in contas.listar(app.con, incluir_inativas=True)}
        livre = next((x for x in t.CORES_ESCOLHA if x not in usadas), t.AZUL)
        c = c or contas.Conta(None, "", "corrente", "", livre, 0, hoje_iso())
        cor = {"valor": c.cor}
        nome = t.campo(p, "Nome da conta", c.nome, "Ex.: Conta corrente", autofocus=True)
        tipo = ft.Dropdown(label="Tipo", value=c.tipo, border_radius=16, filled=True, fill_color=p.suave,
                           border_color=ft.Colors.TRANSPARENT, expand=True,
                           options=[ft.DropdownOption(key=k, text=v) for k, v in contas.TIPOS.items()])
        banco = t.campo(p, "Banco", c.banco, "Ex.: Banco X", expand=True)
        saldo = t.campo(p, "Saldo inicial (R$)", para_texto_campo(c.saldo_inicial) if not nova else "",
                        "0,00", expand=True, prefix=ft.Text("R$ "))
        data = t.campo(p, "Data do saldo", br(c.data_saldo_inicial), "dd/mm/aaaa", expand=True)
        disponivel = ft.Switch(value=c.no_disponivel, active_color=t.AZUL)
        erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

        def salvar(e):
            try:
                c.nome = nome.value or ""
                c.tipo = tipo.value or "corrente"
                c.banco = banco.value or ""
                c.saldo_inicial = para_centavos(saldo.value) if (saldo.value or "").strip() else 0
                c.data_saldo_inicial = para_iso(data.value or "")
                c.no_disponivel = bool(disponivel.value)
                c.cor = cor["valor"]
                contas.salvar(app.con, c)
            except ValueError as ex:
                msg = str(ex)
                if "valor" in msg:
                    msg = "Confira o saldo. Exemplo: 1.234,56"
                elif "data" in msg:
                    msg = "Confira a data. Exemplo: 15/12/2026"
                erro.value = msg
                erro.update()
                return
            app.page.pop_dialog()
            t.aviso(app.page, "Conta salva." if not nova else f"Conta \"{c.nome}\" cadastrada.")
            app.recarregar()

        conteudo = ft.Column([
            nome,
            ft.Row([tipo, banco], spacing=12),
            ft.Row([saldo, data], spacing=12),
            ft.Text("Cor", color=p.texto_2, size=13, weight=ft.FontWeight.W_600),
            t.seletor_cor(p, c.cor, lambda v: cor.update(valor=v)),
            ft.Container(ft.Row([
                ft.Column([ft.Text("Entra no saldo disponível?", color=p.texto, weight=ft.FontWeight.W_600),
                           ft.Text("Desligue para reservas que você não quer misturar com o dia a dia.",
                                   size=12, color=p.texto_2)], spacing=2, expand=True),
                disponivel], spacing=12), bgcolor=p.suave, border_radius=18, padding=14),
            erro,
        ], spacing=14, tight=True,
           horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        app.page.show_dialog(t.dialogo(p, "Nova conta" if nova else "Editar conta", conteudo, [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            t.botao_primario("Salvar", salvar, "CHECK_ROUNDED"),
        ]))

    def desativar(self, c: contas.Conta) -> None:
        try:
            contas.desativar(self.app.con, c.id)
        except ValueError as ex:
            t.aviso(self.app.page, str(ex), erro=True)
            return
        t.aviso(self.app.page, f"Conta \"{c.nome}\" desativada.")
        self.app.recarregar()

    def reativar(self, conta_id: int) -> None:
        contas.reativar(self.app.con, conta_id)
        self.app.recarregar()

    def abrir_editar_saldo(self, c: contas.Conta) -> None:
        app, p = self.app, self.app.p
        atual = contas.saldo(app.con, c.id)
        valor = t.campo(p, "Novo saldo (R$)", para_texto_campo(atual), autofocus=True, text_size=22,
                        prefix=ft.Text("R$ "))
        erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

        def salvar(e):
            try:
                novo = para_centavos(valor.value or "")
            except ValueError:
                erro.value = "Confira o saldo. Exemplo: 1.234,56"
                erro.update()
                return
            contas.editar_saldo(app.con, c.id, novo)
            app.page.pop_dialog()
            app.recarregar()
            t.aviso(app.page, f"Saldo de {c.nome} alterado para {brl(novo)}.")

        valor.on_submit = salvar
        app.page.show_dialog(t.dialogo(p, f"Editar saldo de {c.nome}", ft.Column([
            ft.Text(f"Saldo atual no Lastro: {brl(atual)}", color=p.texto_2),
            valor,
            ft.Text("Só o saldo muda. Nenhuma movimentação é criada e o balanço do mês continua igual.",
                    size=13, color=p.texto_2),
            erro,
        ], spacing=14, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            t.botao_primario("Salvar", salvar, "CHECK_ROUNDED"),
        ]))

    def abrir_conferencia(self, c: contas.Conta) -> None:
        app, p = self.app, self.app.p
        atual = contas.saldo(app.con, c.id)
        valor = t.campo(p, "Saldo que o banco mostra (R$)", "", autofocus=True, text_size=22, prefix=ft.Text("R$ "))
        data = t.campo(p, "Data", br(hoje_iso()), "dd/mm/aaaa")
        diferenca = ft.Text("", size=15, weight=ft.FontWeight.W_700, color=p.texto)
        como = {"v": "ajuste"}
        erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

        def calcular(e=None):
            try:
                v = para_centavos(valor.value or "")
                d = para_iso(data.value or "")
            except ValueError:
                diferenca.value = ""
                diferenca.update()
                return
            dif = v - contas.saldo(app.con, c.id, ate=d)
            diferenca.value = ("Bateu certinho!" if dif == 0 else
                               f"Diferença: {brl(dif, True)} ({'o banco tem mais' if dif > 0 else 'o banco tem menos'})")
            diferenca.color = t.VERDE if dif == 0 else (t.AMARELO)
            diferenca.update()

        valor.on_change = calcular
        data.on_change = calcular
        opcoes = ft.RadioGroup(value="ajuste", on_change=lambda e: como.update(v=e.control.value), content=ft.Column([
            ft.Radio(value="ajuste", label="Ajuste de saldo (não entra no balanço do mês). Recomendado."),
            ft.Radio(value="esquecido", label="Foi um lançamento que esqueci (entra no balanço do mês)."),
        ], spacing=0))

        def salvar(e):
            try:
                v = para_centavos(valor.value or "")
                d = para_iso(data.value or "")
                dif = v - contas.saldo(app.con, c.id, ate=d)
                modo = como["v"] if como["v"] == "ajuste" else ("receita" if dif > 0 else "despesa")
                contas.conferir(app.con, c.id, v, d, modo)
            except ValueError:
                erro.value = "Confira o valor e a data."
                erro.update()
                return
            app.page.pop_dialog()
            app.recarregar()
            t.aviso(app.page, "Conta conferida." if dif == 0 else f"Conta conferida. Diferença de {brl(dif, True)} registrada.")

        app.page.show_dialog(t.dialogo(p, f"Conferir: {c.nome}", ft.Column([
            ft.Text(f"No Lastro o saldo de hoje é {brl(atual)}. Digite o que o banco mostra.", color=p.texto_2, size=13),
            valor, data, diferenca, opcoes, erro,
        ], spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            t.botao_primario("Confirmar", salvar, "CHECK_ROUNDED"),
        ], largura=540))

    def abrir_extrato(self, c: contas.Conta) -> None:
        app, p = self.app, self.app.p
        linhas = contas.extrato(app.con, c.id)
        itens = [ft.Container(ft.Row([
            ft.Text(br(l.data), size=12.5, color=p.texto_2, width=86),
            ft.Text(l.descricao, size=13.5, color=p.texto, weight=ft.FontWeight.W_600, expand=True),
            ft.Text("" if l.tipo == "inicial" else brl(l.valor, True), size=13.5, weight=ft.FontWeight.W_700,
                    color=p.positivo if l.valor > 0 else p.negativo, width=130, text_align=ft.TextAlign.RIGHT),
            ft.Text(brl(l.saldo), size=13.5, weight=ft.FontWeight.W_800, color=p.texto, width=130,
                    text_align=ft.TextAlign.RIGHT),
        ]), bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=16, vertical=9))
            for l in linhas]
        cab = ft.Container(ft.Row([
            ft.Text("Data", size=12, color=p.texto_3, width=86), ft.Text("Descrição", size=12, color=p.texto_3, expand=True),
            ft.Text("Valor", size=12, color=p.texto_3, width=130, text_align=ft.TextAlign.RIGHT),
            ft.Text("Saldo", size=12, color=p.texto_3, width=130, text_align=ft.TextAlign.RIGHT)]),
            padding=ft.Padding.symmetric(horizontal=16))
        app.page.show_dialog(t.dialogo(p, f"Extrato: {c.nome}", ft.Container(
            ft.Column([cab] + itens, spacing=5, scroll=ft.ScrollMode.AUTO), height=520),
            [ft.TextButton("Fechar", on_click=lambda e: app.page.pop_dialog())], largura=720))

    def abrir_rendeu(self, c: contas.Conta) -> None:
        app, p = self.app, self.app.p
        valor = t.campo(p, "Quanto rendeu (R$)", "", autofocus=True, text_size=22, prefix=ft.Text("R$ "))
        erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

        def salvar(e):
            try:
                v = para_centavos(valor.value or "")
                r = app.con.execute("SELECT id FROM categorias WHERE chave_sistema = 'rendimentos'").fetchone()
                lanc.salvar(app.con, lanc.Item(None, "receita", "Rendimento", v, hoje_iso(), True, c.id,
                                               r[0] if r else None))
            except ValueError:
                erro.value = "Confira o valor."
                erro.update()
                return
            app.page.pop_dialog()
            app.recarregar()
            t.aviso(app.page, f"Rendimento de {brl(v)} lançado em {c.nome}.")

        app.page.show_dialog(t.dialogo(p, f"Rendeu: {c.nome}", ft.Column([
            ft.Text("Lança uma receita na categoria Rendimentos, com a data de hoje.", color=p.texto_2, size=13),
            valor, erro], spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            t.botao_primario("Lançar", salvar, "CHECK_ROUNDED", cor=t.VERDE),
        ], largura=460))
