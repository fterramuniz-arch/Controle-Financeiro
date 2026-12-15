"""Tela Contas: resumo no topo, um cartãozinho por conta, cadastro e edição."""

import flet as ft

from lastro import contas
from lastro.datas import br, hoje_iso, para_iso
from lastro.dinheiro import brl, para_centavos, para_texto_campo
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
            t.botao_primario("Nova conta", lambda e: self.abrir_formulario()),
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
            self.mini_card("EVENT_ROUNDED", "#0ea5e9", "Previsto no fim do mês", brl(r["previsto_fim_mes"]),
                           "Vai considerar os lançamentos a partir do passo 5."),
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

        partes: list[ft.Control] = [topo, resumo, cartoes]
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
            items=[ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                    on_click=lambda e: self.abrir_formulario(c)),
                   ft.PopupMenuItem(content=ft.Text("Desativar"), icon=ft.Icons.ARCHIVE_ROUNDED,
                                    on_click=lambda e: self.desativar(c))])
        selos = [t.pilula(contas.TIPOS[c.tipo], c.cor, tamanho=11)]
        if not c.no_disponivel:
            selos.append(t.pilula("Fora do disponível", "#a855f7", tamanho=11))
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
                ft.Row(selos, spacing=6),
                ft.Text(f"Saldo inicial de {brl(c.saldo_inicial)} em {br(c.data_saldo_inicial)}",
                        size=12, color=p.texto_3),
            ], spacing=10)),
        )

    # ---------- ações ----------
    def abrir_formulario(self, c: contas.Conta | None = None) -> None:
        app, p = self.app, self.app.p
        nova = c is None
        c = c or contas.Conta(None, "", "corrente", "", t.AZUL, 0, hoje_iso())
        cor = {"valor": c.cor}
        nome = t.campo(p, "Nome da conta", c.nome, "Ex.: Conta corrente", autofocus=True)
        tipo = ft.Dropdown(label="Tipo", value=c.tipo, border_radius=16, filled=True, fill_color=p.suave,
                           border_color=ft.Colors.TRANSPARENT, expand=True,
                           options=[ft.DropdownOption(key=k, text=v) for k, v in contas.TIPOS.items()])
        banco = t.campo(p, "Banco", c.banco, "Ex.: Banco X", expand=True)
        saldo = t.campo(p, "Saldo nessa data (R$)", para_texto_campo(c.saldo_inicial) if not nova else "",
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
