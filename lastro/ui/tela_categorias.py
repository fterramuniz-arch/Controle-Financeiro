"""Tela Categorias: despesas e receitas, subcategorias, arquivar."""

import flet as ft

from lastro import categorias as cat
from lastro import lancamentos as lanc
from lastro.ui import tema as t

ICONES = [
    "HOME_ROUNDED", "SHOPPING_CART_ROUNDED", "RESTAURANT_ROUNDED", "DIRECTIONS_CAR_ROUNDED",
    "MEDICAL_SERVICES_ROUNDED", "SCHOOL_ROUNDED", "CELEBRATION_ROUNDED", "SUBSCRIPTIONS_ROUNDED",
    "CHECKROOM_ROUNDED", "CHAIR_ROUNDED", "PETS_ROUNDED", "CARD_GIFTCARD_ROUNDED", "ACCOUNT_BALANCE_ROUNDED",
    "SPA_ROUNDED", "WORK_ROUNDED", "PAYMENTS_ROUNDED", "SAVINGS_ROUNDED", "FLIGHT_ROUNDED",
    "LOCAL_GAS_STATION_ROUNDED", "FITNESS_CENTER_ROUNDED", "CHILD_CARE_ROUNDED", "SPORTS_ESPORTS_ROUNDED",
    "PHONE_IPHONE_ROUNDED", "BOLT_ROUNDED", "WATER_DROP_ROUNDED", "WIFI_ROUNDED", "BUILD_ROUNDED",
    "LOCAL_CAFE_ROUNDED", "MOVIE_ROUNDED", "MUSIC_NOTE_ROUNDED", "VOLUNTEER_ACTIVISM_ROUNDED",
    "CHURCH_ROUNDED", "BRUSH_ROUNDED", "LABEL_ROUNDED",
]


class TelaCategorias:
    tipo = "despesa"
    ver_arquivadas = False

    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p = self.app, self.app.p
        cls = TelaCategorias

        def aba(tipo, rotulo, nome_icone):
            ativo = cls.tipo == tipo and not cls.ver_arquivadas
            return ft.Container(
                ft.Row([ft.Icon(t.icone(nome_icone), size=18, color="#ffffff" if ativo else p.texto_2),
                        ft.Text(rotulo, weight=ft.FontWeight.W_700, color="#ffffff" if ativo else p.texto_2)],
                       spacing=6, tight=True),
                padding=ft.Padding.symmetric(horizontal=18, vertical=10), border_radius=999,
                bgcolor=t.AZUL_MARINHO_2 if ativo else None, ink=True,
                on_click=lambda e: self.trocar(tipo, False))

        abas = ft.Container(ft.Row([
            aba("despesa", "Despesas", "ARROW_DOWNWARD_ROUNDED"),
            aba("receita", "Receitas", "ARROW_UPWARD_ROUNDED"),
            ft.Container(
                ft.Row([ft.Icon(ft.Icons.INVENTORY_2_ROUNDED, size=18,
                                color="#ffffff" if cls.ver_arquivadas else p.texto_2),
                        ft.Text("Arquivadas", weight=ft.FontWeight.W_700,
                                color="#ffffff" if cls.ver_arquivadas else p.texto_2)], spacing=6, tight=True),
                padding=ft.Padding.symmetric(horizontal=18, vertical=10), border_radius=999,
                bgcolor=t.AZUL_MARINHO_2 if cls.ver_arquivadas else None, ink=True,
                on_click=lambda e: self.trocar(cls.tipo, True)),
        ], spacing=4, tight=True), bgcolor=p.card, border_radius=999, padding=5)

        topo = ft.Row([
            ft.Column([ft.Text("Categorias", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Organize seus gastos e receitas. Nada é apagado: o que sai vai para Arquivadas.",
                               color=p.texto_2, size=13.5)], spacing=2),
            t.botao_primario("Nova categoria", lambda e: self.abrir_formulario()),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

        if cls.ver_arquivadas:
            corpo = self.lista_arquivadas()
        else:
            raizes = cat.arvore(app.con, cls.tipo)
            if cls.tipo == "despesa":  # o ajuste de saldo aparece junto das despesas
                raizes += cat.arvore(app.con, "ajuste")
            comuns = [c for c in raizes if not c.do_sistema]
            sistema = [c for c in raizes if c.do_sistema]
            corpo = ft.Column([
                ft.ResponsiveRow([self.cartao(c) for c in comuns], spacing=20, run_spacing=20),
                t.card(p, ft.Column([
                    t.titulo_card(p, "LOCK_ROUNDED", "#64748b", "Usadas pelo próprio app",
                                  t.pilula("não podem ser arquivadas", "#64748b", tamanho=11)),
                    ft.Row([self.pilula_categoria(c) for c in sistema], wrap=True, spacing=8, run_spacing=8),
                ], spacing=14)) if sistema else ft.Container(),
            ], spacing=20)
        extras: list[ft.Control] = []
        n_sem = lanc.sem_categoria(app.con)
        if n_sem:
            extras.append(ft.Container(ft.Row([
                ft.Icon(ft.Icons.LABEL_OFF_ROUNDED, color=t.AMARELO),
                ft.Text(f"{n_sem} lançamento(s) sem categoria.", color=p.texto, weight=ft.FontWeight.W_600, expand=True),
                ft.TextButton("Revisar em Lançamentos", on_click=lambda e: app.ir("lancamentos")),
            ], spacing=10), bgcolor=t.alfa(t.AMARELO, 0.14), border_radius=999,
                padding=ft.Padding.symmetric(horizontal=18, vertical=6)))
        if not cls.ver_arquivadas:
            extras_fim = [self.card_regras()]
        else:
            extras_fim = []
        return ft.Column([topo, abas] + extras + [corpo] + extras_fim, spacing=20)

    def card_regras(self) -> ft.Control:
        app, p = self.app, self.app.p
        regras = cat.regras_palavra(app.con)
        nomes = dict(cat.opcoes(app.con, "despesa") + cat.opcoes(app.con, "receita"))
        palavra = t.campo(p, "Se a descrição tiver…", "", "Ex.: UBER", width=220)
        destino = ft.Dropdown(label="…use a categoria", width=280, border_radius=16, filled=True, fill_color=p.suave,
                              border_color=ft.Colors.TRANSPARENT, menu_height=360, enable_filter=True, editable=True,
                              options=[ft.DropdownOption(key=str(k), text=v) for k, v in nomes.items()])

        def adicionar(e):
            try:
                if not destino.value:
                    raise ValueError("Escolha a categoria.")
                cat.salvar_regra_palavra(app.con, palavra.value or "", int(destino.value))
            except ValueError as ex:
                t.aviso(app.page, str(ex), erro=True)
                return
            app.recarregar()
            t.aviso(app.page, "Regra criada. Vale nos lançamentos e na importação de faturas.")

        def remover(rid):
            cat.excluir_regra_palavra(app.con, rid)
            app.recarregar()

        pilulas = [ft.Container(ft.Row([
            ft.Text(f"\"{pal}\"", weight=ft.FontWeight.W_700, color=p.texto, size=13),
            ft.Icon(ft.Icons.ARROW_FORWARD_ROUNDED, size=14, color=p.texto_2),
            ft.Text(nomes.get(cid, "?"), color=p.texto, size=13),
            ft.IconButton(ft.Icons.CLOSE_ROUNDED, icon_size=14, icon_color=p.texto_2,
                          on_click=lambda e, rid=rid: remover(rid))], spacing=4, tight=True),
            bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=14, right=2))
            for rid, pal, cid in regras]
        return t.card(p, ft.Column([
            t.titulo_card(p, "AUTO_FIX_HIGH_ROUNDED", "#a855f7", "Regras automáticas"),
            ft.Text("Quando a descrição tiver a palavra, o app já escolhe a categoria.", color=p.texto_2, size=13),
            ft.Row([palavra, destino, t.botao_primario("Adicionar", adicionar)], spacing=10, wrap=True),
            ft.Row(pilulas, wrap=True, spacing=8, run_spacing=8) if pilulas else ft.Container(),
        ], spacing=12))

    def abrir_juntar(self, origem: cat.Categoria) -> None:
        app, p = self.app, self.app.p
        destinos = [(k, v) for k, v in cat.opcoes(app.con, origem.tipo) if k != origem.id
                    and k not in {f.id for f in origem.filhas}]
        destino = ft.Dropdown(label="Juntar dentro de", border_radius=16, filled=True, fill_color=p.suave,
                              border_color=ft.Colors.TRANSPARENT, menu_height=360, enable_filter=True, editable=True,
                              options=[ft.DropdownOption(key=str(k), text=v) for k, v in destinos])

        def juntar(e):
            if not destino.value:
                return
            try:
                cat.juntar(app.con, origem.id, int(destino.value))
            except ValueError as ex:
                t.aviso(app.page, str(ex), erro=True)
                return
            app.page.pop_dialog()
            app.recarregar()
            t.aviso(app.page, f"\"{origem.nome}\" foi juntada. Os lançamentos passaram para a nova categoria.")

        app.page.show_dialog(t.dialogo(p, f"Juntar \"{origem.nome}\"", ft.Column([
            ft.Text("Todos os lançamentos, repetições e regras vão para a categoria escolhida. "
                    f"\"{origem.nome}\" vai para Arquivadas.", color=p.texto_2, size=13),
            destino], spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            t.botao_primario("Juntar", juntar, "MERGE_ROUNDED"),
        ], largura=480))

    def trocar(self, tipo: str, arquivadas: bool) -> None:
        TelaCategorias.tipo = tipo
        TelaCategorias.ver_arquivadas = arquivadas
        self.app.recarregar()

    def pilula_categoria(self, c: cat.Categoria) -> ft.Container:
        p = self.app.p
        return ft.Container(
            ft.Row([ft.Icon(t.icone(c.icone), size=16, color=c.cor),
                    ft.Text(c.nome, size=13, weight=ft.FontWeight.W_600, color=p.texto)], spacing=6, tight=True),
            bgcolor=t.alfa(c.cor, 0.12), border_radius=999, padding=ft.Padding.symmetric(horizontal=12, vertical=7),
            on_click=lambda e: self.abrir_formulario(c), ink=True, tooltip="Clique para editar")

    def cartao(self, c: cat.Categoria) -> ft.Container:
        p = self.app.p
        menu = ft.PopupMenuButton(
            icon=ft.Icons.MORE_HORIZ_ROUNDED, icon_color=p.texto_2,
            items=[ft.PopupMenuItem(content=ft.Text("Nova subcategoria"), icon=ft.Icons.ADD_ROUNDED,
                                    on_click=lambda e: self.abrir_formulario(pai=c)),
                   ft.PopupMenuItem(content=ft.Text("Editar"), icon=ft.Icons.EDIT_ROUNDED,
                                    on_click=lambda e: self.abrir_formulario(c)),
                   ft.PopupMenuItem(content=ft.Text("Juntar com outra"), icon=ft.Icons.MERGE_ROUNDED,
                                    on_click=lambda e: self.abrir_juntar(c)),
                   ft.PopupMenuItem(content=ft.Text("Arquivar"), icon=ft.Icons.ARCHIVE_ROUNDED,
                                    on_click=lambda e: self.arquivar(c))])
        subs = [self.pilula_categoria(f) for f in c.filhas]
        subs.append(ft.Container(
            ft.Row([ft.Icon(ft.Icons.ADD_ROUNDED, size=16, color=p.texto_2),
                    ft.Text("sub", size=13, color=p.texto_2, weight=ft.FontWeight.W_600)], spacing=2, tight=True),
            border=ft.Border.all(1.5, p.linha), border_radius=999,
            padding=ft.Padding.symmetric(horizontal=10, vertical=6),
            on_click=lambda e: self.abrir_formulario(pai=c), ink=True, tooltip="Nova subcategoria"))
        return ft.Container(col={"xs": 12, "md": 6, "xl": 4}, content=t.card(p, ft.Column([
            ft.Row([
                ft.Row([t.selo_icone(c.icone, c.cor, 44, 15),
                        ft.Column([ft.Text(c.nome, size=16, weight=ft.FontWeight.W_800, color=p.texto),
                                   ft.Text(f"{len(c.filhas)} subcategoria(s)" if c.filhas else "Sem subcategorias",
                                           size=12, color=p.texto_2)], spacing=0)], spacing=12),
                menu,
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Row(subs, wrap=True, spacing=6, run_spacing=6),
        ], spacing=14)))

    def lista_arquivadas(self) -> ft.Control:
        app, p = self.app, self.app.p
        linhas = []
        for tipo in ("despesa", "receita"):
            for c in cat.arvore(app.con, tipo, arquivadas=True):
                for item in [c] + c.filhas:
                    pai = "" if item is c else f"{c.nome} › "
                    linhas.append(ft.Container(ft.Row([
                        ft.Row([t.selo_icone(item.icone, item.cor, 32, 11),
                                ft.Text(pai + item.nome, color=p.texto, weight=ft.FontWeight.W_600),
                                t.pilula(cat.TIPOS.get(item.tipo, item.tipo), p.texto_2, tamanho=11)], spacing=10),
                        ft.TextButton("Desarquivar", icon=ft.Icons.UNARCHIVE_ROUNDED,
                                      on_click=lambda e, i=item: self.desarquivar(i)),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN), bgcolor=p.suave, border_radius=999,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=4)))
        if not linhas:
            return t.vazio(p, "INVENTORY_2_ROUNDED", "Nenhuma categoria arquivada",
                           "Quando você arquivar uma categoria, ela aparece aqui e pode voltar quando quiser.")
        return t.card(p, ft.Column(linhas, spacing=8))

    # ---------- ações ----------
    def abrir_formulario(self, c: cat.Categoria | None = None, pai: cat.Categoria | None = None) -> None:
        app, p = self.app, self.app.p
        nova = c is None
        if c is None:
            c = cat.Categoria(None, "", pai.tipo if pai else TelaCategorias.tipo,
                              pai.icone if pai else "LABEL_ROUNDED", pai.cor if pai else t.AZUL,
                              pai.id if pai else None)
        escolha = {"icone": c.icone, "cor": c.cor}
        nome = t.campo(p, "Nome", c.nome, "Ex.: Academia", autofocus=True)
        tipo = ft.Dropdown(label="Tipo", value=c.tipo if c.tipo != "ajuste" else "despesa", border_radius=16,
                           filled=True, fill_color=p.suave, border_color=ft.Colors.TRANSPARENT, expand=True,
                           options=[ft.DropdownOption(key=k, text=v) for k, v in cat.TIPOS.items()],
                           disabled=c.do_sistema or bool(c.pai_id))
        principais = [x for x in cat.arvore(app.con, c.tipo if c.tipo != "ajuste" else "despesa")
                      if x.id != c.id and not x.do_sistema]
        dentro = ft.Dropdown(
            label="Fica dentro de", value=str(c.pai_id) if c.pai_id else "0", border_radius=16, filled=True,
            fill_color=p.suave, border_color=ft.Colors.TRANSPARENT, expand=True,
            options=[ft.DropdownOption(key="0", text="Nenhuma (é principal)")]
            + [ft.DropdownOption(key=str(x.id), text=x.nome) for x in principais],
            disabled=c.do_sistema)
        def trocar_tipo(e):
            novos = [x for x in cat.arvore(app.con, tipo.value) if x.id != c.id and not x.do_sistema]
            dentro.options = [ft.DropdownOption(key="0", text="Nenhuma (é principal)")] + [
                ft.DropdownOption(key=str(x.id), text=x.nome) for x in novos]
            dentro.value = "0"
            dentro.update()

        tipo.on_select = trocar_tipo
        grade = ft.Row(wrap=True, spacing=6, run_spacing=6)

        def montar_grade():
            grade.controls = [
                ft.Container(ft.Icon(t.icone(n), size=20,
                                     color="#ffffff" if n == escolha["icone"] else p.texto_2),
                             width=38, height=38, border_radius=12, alignment=ft.Alignment.CENTER,
                             bgcolor=escolha["cor"] if n == escolha["icone"] else p.suave,
                             on_click=lambda e, n=n: (escolha.update(icone=n), montar_grade(), grade.update()))
                for n in ICONES]

        montar_grade()
        erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

        def mudar_cor(v):
            escolha["cor"] = v
            montar_grade()
            grade.update()

        def salvar(e):
            c.nome = nome.value or ""
            if not c.do_sistema:
                c.tipo = tipo.value or "despesa"
                c.pai_id = int(dentro.value) if dentro.value and dentro.value != "0" else None
            c.icone, c.cor = escolha["icone"], escolha["cor"]
            try:
                cat.salvar(app.con, c)
            except ValueError as ex:
                erro.value = str(ex)
                erro.update()
                return
            app.page.pop_dialog()
            t.aviso(app.page, "Categoria salva.")
            app.recarregar()

        titulo = "Nova subcategoria" if pai else ("Nova categoria" if nova else "Editar categoria")
        conteudo = ft.Column([
            nome,
            ft.Row([tipo, dentro], spacing=12),
            ft.Text("Cor", color=p.texto_2, size=13, weight=ft.FontWeight.W_600),
            t.seletor_cor(p, c.cor, mudar_cor),
            ft.Text("Ícone", color=p.texto_2, size=13, weight=ft.FontWeight.W_600),
            grade,
            erro,
        ], spacing=12, tight=True,
           horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
        app.page.show_dialog(t.dialogo(p, titulo, conteudo, [
            ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
            t.botao_primario("Salvar", salvar, "CHECK_ROUNDED"),
        ], largura=560))

    def arquivar(self, c: cat.Categoria) -> None:
        try:
            cat.arquivar(self.app.con, c.id)
        except ValueError as ex:
            t.aviso(self.app.page, str(ex), erro=True)
            return
        t.aviso(self.app.page, f"\"{c.nome}\" foi para Arquivadas.")
        self.app.recarregar()

    def desarquivar(self, c: cat.Categoria) -> None:
        cat.desarquivar(self.app.con, c.id)
        t.aviso(self.app.page, f"\"{c.nome}\" voltou.")
        self.app.recarregar()
