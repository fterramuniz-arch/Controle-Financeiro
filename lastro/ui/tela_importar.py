"""Tela Importar fatura: escolher arquivos, revisar o que entra e desfazer importações."""

import flet as ft

from lastro import cartoes as ct
from lastro import categorias as cat
from lastro import importacao as imp
from lastro.datas import br, mes_extenso
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import formularios_cartao as fc
from lastro.ui import tema as t
from lastro.ui.formularios import _dropdown
from lastro.ui.tela_lancamentos import seletor_mes

GRUPOS = [
    ("novas", "Novas", "Compras que ainda não estão no app", "ADD_SHOPPING_CART_ROUNDED", t.AZUL),
    ("creditos", "Estornos e créditos", "Abatem a fatura de quem fez a compra", "UNDO_ROUNDED", t.VERDE),
    ("encargos", "Juros, IOF e tarifas", "Viram despesa sua (pode passar para outra pessoa)", "PERCENT_ROUNDED",
     t.VERMELHO),
    ("ja", "Já estão no app", "Não entram de novo", "TASK_ALT_ROUNDED", "#64748b"),
    ("pagamentos", "Pagamentos da fatura", "Só para conferência: pague pela tela de Cartões", "PAYMENTS_ROUNDED",
     "#64748b"),
]


class TelaImportar:
    leituras: list = []        # arquivos lidos (imp.Leitura)
    bloqueados: list = []      # (nome, quando) de arquivos já importados
    cartao_id: int | None = None
    mes: str | None = None
    total_banco: int | None = None
    itens: list | None = None  # revisão (imp.Item); None = ainda não conferiu
    abertos: set = {"novas", "creditos", "encargos"}

    def __init__(self, app):
        self.app = app

    # ------------------------------------------------------------ montagem
    def montar(self) -> ft.Control:
        app, p, cls, con = self.app, self.app.p, TelaImportar, self.app.con
        topo = ft.Row([
            ft.Column([ft.Text("Importar fatura", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("PDF, CSV ou OFX do banco. Pode mandar várias versões da mesma fatura de uma vez.",
                               color=p.texto_2, size=13.5)], spacing=2),
            ft.Row([t.botao_secundario(p, "Nova pessoa", lambda e: fc.abrir_pessoa(app), "PERSON_ADD_ROUNDED"),
                    t.botao_primario("Escolher arquivos", self.escolher, "UPLOAD_FILE_ROUNDED")], spacing=10),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
        if not ct.listar_cartoes(con):
            return ft.Column([topo, t.vazio(p, "CREDIT_CARD_ROUNDED", "Cadastre um cartão primeiro",
                                            "A importação precisa saber de qual cartão é a fatura.",
                                            t.botao_primario("Ir para Cartões", lambda e: app.ir("cartoes")))],
                             spacing=18)
        partes: list[ft.Control] = [topo]
        if cls.leituras or cls.bloqueados:
            partes.append(self.card_arquivos())
        if cls.itens is not None:
            partes.append(self.card_conferencia())
            partes.extend(self.grupos())
        elif not cls.leituras:
            partes.append(self.como_funciona())
        partes.append(self.historico())
        return ft.Column(partes, spacing=18)

    def como_funciona(self) -> ft.Control:
        p = self.app.p

        def passo(n, titulo, texto):
            return ft.Container(ft.Column([
                ft.Container(ft.Text(str(n), color="#ffffff", weight=ft.FontWeight.W_800), width=34, height=34,
                             border_radius=999, bgcolor=t.AZUL, alignment=ft.Alignment.CENTER),
                ft.Text(titulo, size=15, weight=ft.FontWeight.W_700, color=p.texto),
                ft.Text(texto, size=13, color=p.texto_2)], spacing=8), expand=True)
        return t.card(p, ft.Column([
            t.titulo_card(p, "AUTO_AWESOME_ROUNDED", t.AZUL, "Como funciona"),
            ft.Row([passo(1, "Escolha os arquivos", "Baixe a fatura no site ou app do banco (PDF, CSV ou OFX). "
                                                     "Pode escolher vários de uma vez."),
                    passo(2, "Revise", "O app separa o que é novo, o que já está cadastrado, estornos e juros. "
                                       "Você marca de quem é cada compra."),
                    passo(3, "Importe", "O resto fica como seu. Parcelas futuras entram sozinhas. "
                                        "Errou? Dá para desfazer.")], spacing=24,
                   vertical_alignment=ft.CrossAxisAlignment.START)], spacing=18))

    # ------------------------------------------------------------ arquivos
    async def escolher(self, e) -> None:
        arquivos = await ft.FilePicker().pick_files(
            dialog_title="Escolha as faturas", allow_multiple=True, with_data=True,
            file_type=ft.FilePickerFileType.CUSTOM, allowed_extensions=["pdf", "csv", "ofx", "txt"])
        if not arquivos:
            return
        brutos = []
        for f in arquivos:
            dados = f.bytes
            if dados is None and f.path:
                with open(f.path, "rb") as arq:
                    dados = arq.read()
            if dados is not None:
                brutos.append((f.name, dados))
        self.receber(brutos)

    def receber(self, brutos: list[tuple[str, bytes]]) -> None:
        """Lê os arquivos escolhidos (também usado nos testes)."""
        cls, con = TelaImportar, self.app.con
        hashes = {le.hash for le in cls.leituras}
        for nome, dados in brutos:
            h = imp.hash_arquivo(dados)
            if h in hashes:
                continue
            quando = imp.ja_importado(con, h)
            if quando:
                cls.bloqueados.append((nome, quando))
                continue
            le = imp.ler_arquivo(nome, dados, cls.mes)
            cls.leituras.append(le)
            hashes.add(h)
        validas = [le for le in cls.leituras if not le.erro]
        if cls.cartao_id is None:
            cls.cartao_id = imp.detectar_cartao(con, validas) or (ct.cartao_padrao(con) or ct.listar_cartoes(con)[0]).id
        if cls.mes is None:
            cls.mes = imp.detectar_mes(con, cls.cartao_id, validas) or ct.fatura_aberta(ct.obter_cartao(con, cls.cartao_id))
        if cls.total_banco is None:
            totais = [le.total_banco for le in validas if le.total_banco]
            cls.total_banco = totais[-1] if totais else None
        self.conferir()

    def conferir(self) -> None:
        cls = TelaImportar
        validas = [le for le in cls.leituras if not le.erro]
        cls.itens = imp.conferir(self.app.con, cls.cartao_id, cls.mes, imp.juntar(validas)) if validas else None
        self.app.recarregar()

    def tirar(self, le) -> None:
        TelaImportar.leituras.remove(le)
        self.conferir()

    def card_arquivos(self) -> ft.Control:
        app, p, cls, con = self.app, self.app.p, TelaImportar, self.app.con
        linhas: list[ft.Control] = []
        for le in cls.leituras:
            ok = not le.erro
            info = (f"{le.formato.upper()} · {len(le.linhas)} linha(s)" + (f" · vence {br(le.vencimento)}"
                                                                           if le.vencimento else "")) if ok else le.erro
            linhas.append(ft.Container(ft.Row([
                t.selo_icone("DESCRIPTION_ROUNDED" if ok else "ERROR_OUTLINE_ROUNDED", t.AZUL if ok else t.VERMELHO,
                             32, 10),
                ft.Column([ft.Text(le.nome, size=13.5, weight=ft.FontWeight.W_700, color=p.texto),
                           ft.Text(info, size=12, color=p.texto_2 if ok else t.VERMELHO)], spacing=1, expand=True),
                ft.IconButton(ft.Icons.CLOSE_ROUNDED, icon_color=p.texto_2, tooltip="Tirar este arquivo",
                              on_click=lambda e, le=le: self.tirar(le)),
            ], spacing=10), bgcolor=p.suave, border_radius=18, padding=ft.Padding.only(left=8, right=4, top=6,
                                                                                      bottom=6)))
        for nome, quando in cls.bloqueados:
            linhas.append(ft.Container(ft.Row([
                t.selo_icone("BLOCK_ROUNDED", t.AMARELO, 32, 10),
                ft.Column([ft.Text(nome, size=13.5, weight=ft.FontWeight.W_700, color=p.texto),
                           ft.Text(f"Esse arquivo já foi importado em {br(quando[:10])}. Não vou usar de novo.",
                                   size=12, color=t.AMARELO)], spacing=1, expand=True)], spacing=10),
                bgcolor=p.suave, border_radius=18, padding=ft.Padding.symmetric(horizontal=8, vertical=8)))

        cartao = _dropdown(p, "Cartão", cls.cartao_id, [(c.id, c.nome) for c in ct.listar_cartoes(con)], width=260)

        def trocar_cartao(e):
            cls.cartao_id = int(cartao.value)
            self.conferir()
        cartao.on_select = trocar_cartao

        def trocar_mes(m):
            cls.mes = m
            self.conferir()
        total = t.campo(p, "Total no banco", para_texto_campo(cls.total_banco) if cls.total_banco else "",
                        "opcional", width=220, prefix=ft.Text("R$ "))

        def trocar_total(e):
            try:
                cls.total_banco = para_centavos(total.value) if (total.value or "").strip() else None
            except ValueError:
                return
            self.app.recarregar()
        total.on_blur = trocar_total
        total.on_submit = trocar_total

        def recomecar(e):
            cls.leituras, cls.bloqueados, cls.itens = [], [], None
            cls.cartao_id = cls.mes = cls.total_banco = None
            app.recarregar()

        return t.card(p, ft.Column([
            t.titulo_card(p, "FOLDER_OPEN_ROUNDED", t.AZUL, f"Arquivos ({len(cls.leituras)})",
                          ft.TextButton("Recomeçar", icon=ft.Icons.RESTART_ALT_ROUNDED, on_click=recomecar)),
            ft.Column(linhas, spacing=6),
            ft.Row([cartao,
                    ft.Column([ft.Text("Fatura de", size=12, color=p.texto_2),
                               seletor_mes(app, cls.mes, trocar_mes)], spacing=2),
                    total], spacing=14, vertical_alignment=ft.CrossAxisAlignment.END, wrap=True),
        ], spacing=14))

    # ------------------------------------------------------------ revisão
    def resumo(self) -> dict:
        cls, con = TelaImportar, self.app.con
        itens = cls.itens or []
        f = ct.fatura(con, cls.cartao_id, cls.mes)
        entra = sum(it.linha.valor for it in itens if it.incluir and it.grupo in ("novas", "creditos", "encargos"))
        reajuste = sum(it.novo_valor_fixo - it.valor_app for it in itens
                       if it.incluir and it.grupo == "ja" and it.novo_valor_fixo)
        arquivos = imp.total_dos_arquivos([it.linha for it in itens])
        return {"app_antes": f.total, "app_depois": f.total + entra + reajuste, "arquivos": arquivos,
                "novas": sum(1 for it in itens if it.incluir and it.grupo != "ja" and it.grupo != "pagamentos")}

    def card_conferencia(self) -> ft.Control:
        p, cls = self.app.p, TelaImportar
        r = self.resumo()
        cartao = ct.obter_cartao(self.app.con, cls.cartao_id)
        alvo = cls.total_banco if cls.total_banco is not None else r["arquivos"]
        dif = alvo - r["app_depois"]
        if dif == 0:
            frase, cor = "Bate certinho com o banco depois de importar.", t.VERDE
        elif cls.total_banco is None:
            frase, cor = (f"Diferença de {brl(abs(dif))} para a soma dos arquivos. Normalmente são compras que só "
                          "estão no app (veja a lista abaixo) ou parcelas antigas que ainda não foram cadastradas."), \
                t.AMARELO
        else:
            frase, cor = (f"Depois de importar, o app vai ficar {brl(abs(dif))} "
                          f"{'abaixo' if dif > 0 else 'acima'} do total do banco."), t.AMARELO

        def bloco(titulo, valor, sub=""):
            return ft.Column([ft.Text(titulo, size=12, color=p.texto_2),
                              ft.Text(valor, size=19, weight=ft.FontWeight.W_800, color=p.texto),
                              ft.Text(sub, size=11.5, color=p.texto_2)], spacing=2, expand=True)
        so_app = imp.so_no_app(self.app.con, cls.cartao_id, cls.mes, cls.itens or [])
        extra: list[ft.Control] = []
        if so_app:
            extra.append(ft.Text("Estão no app mas não vieram nos arquivos: " +
                                 " · ".join(f"{d} {brl(v)}" for d, v in so_app[:8]) +
                                 (" ..." if len(so_app) > 8 else ""), size=12, color=p.texto_2))
        return t.card(p, ft.Column([
            t.titulo_card(p, "FACT_CHECK_ROUNDED", t.AZUL,
                          f"Conferência · {cartao.nome} · fatura de {mes_extenso(cls.mes).lower()}"),
            ft.Row([bloco("Soma dos arquivos", brl(r["arquivos"]), "sem os pagamentos"),
                    bloco("Total no banco", brl(cls.total_banco) if cls.total_banco is not None else "não informado",
                          "do PDF ou digitado acima"),
                    bloco("No app hoje", brl(r["app_antes"])),
                    bloco("No app depois", brl(r["app_depois"]), f"{r['novas']} linha(s) para importar")],
                   spacing=16),
            ft.Container(ft.Text(frase, size=13, weight=ft.FontWeight.W_600, color=cor),
                         bgcolor=t.alfa(cor, 0.12), border_radius=14, padding=ft.Padding.symmetric(horizontal=14, vertical=10)),
            *extra,
            ft.Row([t.botao_primario("Importar · o resto é tudo meu", self.importar, "DONE_ALL_ROUNDED",
                                     cor=t.VERDE)], alignment=ft.MainAxisAlignment.END),
        ], spacing=14))

    def grupos(self) -> list[ft.Control]:
        p, cls = self.app.p, TelaImportar
        con = self.app.con
        pessoas = [("eu", "Minha")] + fc.opcoes_pessoas(con)
        cats = cat.opcoes(con, "despesa")
        saida = []
        for chave, titulo, sub, nome_icone, cor in GRUPOS:
            itens = [it for it in cls.itens if it.grupo == chave]
            if not itens:
                continue
            soma = sum(it.linha.valor for it in itens)
            aberto = chave in cls.abertos

            def alternar(e, chave=chave):
                cls.abertos ^= {chave}
                self.app.recarregar()
            cab = ft.Container(ft.Row([
                ft.Row([t.selo_icone(nome_icone, cor, 32, 11),
                        ft.Column([ft.Text(f"{titulo} ({len(itens)})", size=15, weight=ft.FontWeight.W_700,
                                           color=p.texto),
                                   ft.Text(sub, size=12, color=p.texto_2)], spacing=0)], spacing=10),
                ft.Row([ft.Text(brl(soma), size=14, weight=ft.FontWeight.W_800, color=p.texto),
                        ft.Icon(ft.Icons.EXPAND_LESS_ROUNDED if aberto else ft.Icons.EXPAND_MORE_ROUNDED,
                                color=p.texto_2)], spacing=8),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN), on_click=alternar, ink=True, border_radius=16)
            corpo: list[ft.Control] = [cab]
            if aberto:
                corpo.extend(self.linha(it, pessoas, cats) for it in itens)
            saida.append(t.card(p, ft.Column(corpo, spacing=8), padding=18))
        return saida

    def linha(self, it, pessoas, cats) -> ft.Control:
        p = self.app.p
        ln = it.linha
        editavel = it.grupo in ("novas", "creditos", "encargos")
        selos: list[ft.Control] = []
        if ln.total_parcelas:
            selos.append(t.pilula(f"{ln.parcela}/{ln.total_parcelas}", "#8b5cf6", tamanho=10.5))
        if it.fixo:
            selos.append(t.pilula("todo mês", "#ec4899", tamanho=10.5))
        valor = ft.Text(brl(-ln.valor, True), size=14,
                        weight=ft.FontWeight.W_800, color=p.negativo if ln.valor > 0 else p.positivo, width=120,
                        text_align=ft.TextAlign.RIGHT)
        sub = f"{br(ln.data)} · no banco: {ln.descricao}"
        if not editavel:
            return ft.Container(ft.Row([
                ft.Column([ft.Row([ft.Text(it.descricao, size=13.5, weight=ft.FontWeight.W_700, color=p.texto)]
                                  + selos, spacing=6),
                           ft.Text(it.nota or sub, size=11.5, color=p.texto_2)], spacing=1, expand=True),
                valor], spacing=10), bgcolor=p.suave, border_radius=18,
                padding=ft.Padding.symmetric(horizontal=14, vertical=8))

        marcar = ft.Checkbox(value=it.incluir, active_color=t.AZUL)
        desc = t.campo(p, "", it.descricao, dense=True, expand=True, text_size=13.5,
                       content_padding=ft.Padding.symmetric(horizontal=12, vertical=8))
        dono = _dropdown(p, "De quem", "eu" if it.dono is None else it.dono, pessoas, width=170, dense=True,
                         text_size=13)
        categoria = _dropdown(p, "Categoria", it.categoria_id, cats, width=230, dense=True, text_size=13)

        def mudou(e):
            it.incluir = bool(marcar.value)
            it.descricao = (desc.value or "").strip() or ln.descricao
            it.dono = None if dono.value in (None, "eu") else int(dono.value)
            it.categoria_id = int(categoria.value) if categoria.value else None
        marcar.on_change = lambda e: (mudou(e), self.app.recarregar())
        desc.on_change = mudou
        dono.on_select = mudou
        categoria.on_select = mudou
        controles: list[ft.Control] = [marcar,
                                       ft.Column([ft.Row([desc] + selos, spacing=6),
                                                  ft.Text(it.nota or sub, size=11.5, color=p.texto_2)],
                                                 spacing=3, expand=True),
                                       dono]
        controles.append(categoria if it.grupo != "creditos" else ft.Container(width=230))
        if it.grupo == "novas" and not ln.total_parcelas:
            fixo = ft.Switch(value=it.fixo, label="Todo mês", active_color=t.AZUL, label_text_style=ft.TextStyle(size=12))

            def trocar_fixo(e):
                it.fixo = bool(fixo.value)
                self.app.recarregar()
            fixo.on_change = trocar_fixo
            controles.append(ft.Container(fixo, width=120))
        else:
            controles.append(ft.Container(width=120))
        controles.append(valor)
        return ft.Container(ft.Row(controles, spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                            bgcolor=p.suave, border_radius=18, opacity=1 if it.incluir else 0.5,
                            padding=ft.Padding.only(left=4, right=14, top=6, bottom=6))

    # ------------------------------------------------------------ gravar
    def importar(self, e) -> None:
        cls, con = TelaImportar, self.app.con
        validas = [le for le in cls.leituras if not le.erro]
        try:
            n = imp.aplicar(con, cls.cartao_id, cls.mes, cls.itens or [], validas, cls.total_banco)
        except ValueError as ex:
            t.aviso(self.app.page, str(ex), erro=True)
            return
        qtd = sum(1 for it in cls.itens or [] if it.incluir and it.grupo not in ("ja", "pagamentos"))
        cls.leituras, cls.bloqueados, cls.itens = [], [], None
        cls.total_banco = None
        t.aviso(self.app.page, f"Importação {n} feita: {qtd} linha(s) entraram na fatura. Dá para desfazer abaixo.")
        cls.cartao_id = cls.mes = None
        self.app.recarregar()

    def historico(self) -> ft.Control:
        p, con = self.app.p, self.app.con
        lista = imp.listar_importacoes(con)
        if not lista:
            return ft.Container()

        def desfazer(r):
            def confirmar(e):
                self.app.page.pop_dialog()
                n = imp.desfazer(con, r["id"])
                TelaImportar.bloqueados = []
                t.aviso(self.app.page, f"Importação desfeita: {n} compra(s) removida(s).")
                self.app.recarregar()
            self.app.page.show_dialog(t.dialogo(p, "Desfazer importação?", ft.Text(
                f"Vou apagar as {r['compras']} compra(s) que entraram com essa importação "
                f"({r['cartao']}, fatura de {mes_extenso(r['mes']).lower()}). Os arquivos poderão ser importados "
                "de novo.", color=p.texto_2), [
                ft.TextButton("Cancelar", on_click=lambda e: self.app.page.pop_dialog()),
                ft.FilledButton("Desfazer", bgcolor=t.VERMELHO, color="#ffffff", on_click=confirmar)]))

        linhas = []
        for r in lista[:12]:
            desfeita = bool(r["desfeita"])
            linhas.append(ft.Container(ft.Row([
                t.selo_icone("HISTORY_ROUNDED", "#64748b" if desfeita else t.AZUL, 32, 10),
                ft.Column([ft.Text(f"{r['cartao']} · fatura de {mes_extenso(r['mes']).lower()}", size=13.5,
                                   weight=ft.FontWeight.W_700, color=p.texto),
                           ft.Text(f"{br(r['quando'][:10])} · {r['compras']} compra(s) · {r['arquivos'] or 'sem arquivo'}",
                                   size=11.5, color=p.texto_2, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)],
                          spacing=1, expand=True),
                t.pilula("Desfeita", "#64748b", tamanho=11) if desfeita else
                ft.TextButton("Desfazer", icon=ft.Icons.UNDO_ROUNDED, on_click=lambda e, r=r: desfazer(r)),
            ], spacing=10), bgcolor=p.suave, border_radius=18,
                padding=ft.Padding.only(left=8, right=8, top=6, bottom=6)))
        return t.card(p, ft.Column([t.titulo_card(p, "HISTORY_ROUNDED", "#64748b", "Importações anteriores"),
                                    ft.Column(linhas, spacing=6)], spacing=12))

