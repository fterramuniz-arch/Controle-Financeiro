"""Formulários usados em várias telas: lançamento, efetivar, transferência, escolha de escopo."""

from dataclasses import replace
from datetime import date, timedelta

import flet as ft

from lastro import categorias as cat
from lastro import contas
from lastro import lancamentos as lanc
from lastro import orcamento as orc
from lastro.datas import br, hoje_iso, mes_de, para_iso, ultimo_mes_ate
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import tema as t


def _dropdown(p: t.Paleta, rotulo: str, valor, opcoes: list[tuple], **kw) -> ft.Dropdown:
    return ft.Dropdown(
        label=rotulo, value=None if valor is None else str(valor), border_radius=16, filled=True,
        fill_color=p.suave, border_color=ft.Colors.TRANSPARENT, menu_height=360, enable_filter=True,
        editable=kw.get("editable", False),
        # com um tratador, o texto digitado (nome novo) volta para o Python
        on_text_change=kw.pop("on_text_change", (lambda e: None) if kw.pop("editable", False) else None),
        options=[ft.DropdownOption(key=str(k), text=v) for k, v in opcoes], **kw)


def _tem_origem(con) -> bool:
    return any(r[1] == "origem" for r in con.execute("PRAGMA table_info(lancamentos)"))


def _pilulas(p: t.Paleta, opcoes: list[tuple[str, str]], atual: str, ao_mudar):
    """Botões em pílula para escolher uma opção (ex.: Provisionado / Efetivado)."""
    linha = ft.Row(spacing=2, tight=True)
    estado = {"v": atual}

    def montar():
        linha.controls = [
            ft.Container(ft.Text(rot, size=13, weight=ft.FontWeight.W_700,
                                 color="#ffffff" if v == estado["v"] else p.texto_2),
                         padding=ft.Padding.symmetric(horizontal=14, vertical=8), border_radius=999,
                         bgcolor=t.AZUL_MARINHO_2 if v == estado["v"] else None, ink=True,
                         on_click=lambda e, v=v: escolher(v))
            for v, rot in opcoes]

    def escolher(v):
        estado["v"] = v
        montar()
        linha.update()
        ao_mudar(v)

    montar()
    caixa = ft.Container(linha, bgcolor=p.suave, border_radius=999, padding=4)
    return caixa, estado, escolher


def opcoes_contas(con) -> list[tuple[int, str]]:
    return [(c.id, c.nome) for c in contas.listar(con)]


def escolher_escopo(app, titulo: str, pergunta: str, opcoes: list[tuple[str, str]], ao_escolher) -> None:
    """Pergunta "só este mês" ou "deste mês em diante"."""
    p = app.p
    botoes = [ft.Container(
        ft.Text(rot, color="#ffffff" if n == 0 else p.texto, weight=ft.FontWeight.W_700),
        bgcolor=(t.VERMELHO if "Excluir" in rot else t.AZUL) if n == 0 else p.suave, border_radius=999, ink=True,
        padding=ft.Padding.symmetric(horizontal=18, vertical=12),
        on_click=lambda e, v=v: (app.page.pop_dialog(), ao_escolher(v)))
        for n, (v, rot) in enumerate(opcoes)]
    app.page.show_dialog(t.dialogo(p, titulo, ft.Text(pergunta, color=p.texto_2),
                                   [ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog())] + botoes,
                                   largura=440))


# ---------------------------------------------------------------- lançamento

def abrir_lancamento(app, tipo: str = "despesa", item: lanc.Item | None = None, ao_salvar=None) -> None:
    con, p = app.con, app.p
    novo = item is None
    original = replace(item) if item else None
    i = item or lanc.Item(None, tipo, "", 0, hoje_iso(), True)
    if novo:
        # já vem com a conta usada no último lançamento (ou a única conta)
        ativas = {c.id for c in contas.listar(con)}
        ultima = con.execute("SELECT conta_id FROM lancamentos WHERE conta_id IS NOT NULL AND origem IS NULL "
                             "ORDER BY id DESC LIMIT 1").fetchone() if _tem_origem(con) else \
            con.execute("SELECT conta_id FROM lancamentos WHERE conta_id IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        if ultima and ultima[0] in ativas:
            i.conta_id = ultima[0]
        elif len(ativas) == 1:
            i.conta_id = next(iter(ativas))
    estado = {"tipo": i.tipo, "situacao": "efetivado" if i.efetivado else "provisionado", "repetir": "nao",
              "mexeu_situacao": not novo}

    valor = t.campo(p, "Valor (R$)", para_texto_campo(i.valor) if i.valor else "", "0,00", autofocus=True,
                    text_size=22, prefix=ft.Text("R$ "))
    data = t.campo_data(p, "Data", br(i.data), expand=True,
                        ao_mudar=lambda e: ajustar_situacao_pela_data())
    descricao = t.campo(p, "Descrição", i.descricao, "Ex.: Mercado")
    sugestoes = ft.Row(wrap=True, spacing=6, run_spacing=6)
    categoria = _dropdown(p, "Categoria", i.categoria_id, cat.opcoes(con, i.tipo), expand=True, editable=True)
    conta = _dropdown(p, "Conta", i.conta_id, opcoes_contas(con), expand=True)
    obs = t.campo(p, "Observação (opcional)", i.obs, multiline=True, min_lines=1, max_lines=3)
    parcelas = t.campo(p, "Nº de parcelas", "3", width=150, visible=False)
    ate = t.campo_data(p, "Repetir até (mês/ano ou data, opcional)", "", "sem fim", so_mes=True, expand=True, visible=False)
    varia = ft.Switch(label="Valor varia (prever pela média dos últimos 3 meses)", value=False, visible=False,
                      active_color=t.AZUL, label_text_style=ft.TextStyle(color=p.texto_2, size=13))
    erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

    def ao_tipo(v):
        estado["tipo"] = v
        categoria.options = [ft.DropdownOption(key=str(k), text=n) for k, n in cat.opcoes(con, v)]
        categoria.value = None
        categoria.update()

    def ao_situacao(v):
        estado["situacao"] = v
        estado["mexeu_situacao"] = True

    situacao, sit_estado, sit_escolher = _pilulas(
        p, [("provisionado", "Provisionado"), ("efetivado", "Efetivado")], estado["situacao"], ao_situacao)

    def ajustar_situacao_pela_data():
        if estado["mexeu_situacao"]:
            return
        try:
            iso = para_iso(data.value or "")
        except ValueError:
            return
        alvo = "efetivado" if iso <= hoje_iso() else "provisionado"
        if alvo != sit_estado["v"]:
            sit_escolher(alvo)
            estado["mexeu_situacao"] = False

    def atalho_data(dias):
        data.value = br((date.today() - timedelta(days=dias)).isoformat())
        data.update()
        ajustar_situacao_pela_data()

    def ao_repetir(v):
        estado["repetir"] = v
        parcelas.visible = v == "parcelado"
        ate.visible = varia.visible = v == "mes"
        valor.label = "Valor total (R$)" if v == "parcelado" else "Valor (R$)"
        for c in (parcelas, ate, varia, valor):
            c.update()

    repetir, _, _ = _pilulas(p, [("nao", "Não repete"), ("mes", "Todo mês"), ("parcelado", "Parcelado")], "nao",
                       ao_repetir)

    def usar_sugestao(s: lanc.Sugestao):
        descricao.value = s.descricao
        if s.categoria_id:
            categoria.value = str(s.categoria_id)
        if s.conta_id:
            conta.value = str(s.conta_id)
        if s.valor_medio and not (valor.value or "").strip():
            valor.value = para_texto_campo(s.valor_medio)
        sugestoes.controls = []
        for c in (descricao, categoria, conta, valor, sugestoes):
            c.update()

    def ao_digitar(e):
        texto = descricao.value or ""
        lista = lanc.sugestoes(con, texto, estado["tipo"])
        sugestoes.controls = [
            ft.Container(ft.Row([ft.Icon(ft.Icons.HISTORY_ROUNDED, size=14, color=p.texto_2),
                                 ft.Text(s.descricao + (f"  ·  {brl(s.valor_medio)}" if s.valor_medio else ""),
                                         size=12.5, color=p.texto, weight=ft.FontWeight.W_600)],
                                spacing=4, tight=True),
                         bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                         on_click=lambda e, s=s: usar_sugestao(s), ink=True)
            for s in lista if s.descricao.lower() != texto.strip().lower()]
        if not categoria.value:
            cid = lanc.categoria_por_palavra(con, texto)
            if cid:
                categoria.value = str(cid)
                categoria.update()
        sugestoes.update()

    descricao.on_change = ao_digitar

    def montar_item() -> tuple[lanc.Item, int]:
        v = para_centavos(valor.value or "")
        n = int(parcelas.value or "0") if estado["repetir"] == "parcelado" else 0
        novo_item = replace(i, tipo=estado["tipo"], descricao=descricao.value or "", valor=v,
                            data=para_iso(data.value or ""), efetivado=sit_estado["v"] == "efetivado",
                            categoria_id=int(categoria.value) if categoria.value else None,
                            conta_id=int(conta.value) if conta.value else None, obs=obs.value or "")
        return novo_item, n

    def concluir(mensagem: str, item_salvo: lanc.Item | None = None):
        app.page.pop_dialog()
        alerta = orc.alerta_ao_lancar(con, item_salvo) if item_salvo else None
        t.aviso(app.page, alerta or mensagem, erro=bool(alerta))
        if ao_salvar:
            ao_salvar()
        else:
            app.recarregar()

    def gravar(novo_item: lanc.Item, n: int):
        if not novo:
            if original and (original.regra_id or original.grupo):
                rot = ([("este", "Só este mês"), ("proximos", "Deste mês em diante")] if original.regra_id
                       else [("este", "Só esta parcela"), ("proximos", "Esta e as próximas")])

                def aplicar(escopo):
                    try:
                        if escopo == "proximos":
                            lanc.alterar_proximos(con, original, novo_item)
                        else:
                            lanc.salvar(con, novo_item)
                    except ValueError as ex:
                        t.aviso(app.page, str(ex), erro=True)
                        return
                    if ao_salvar:
                        ao_salvar()
                    else:
                        app.recarregar()
                    t.aviso(app.page, "Alteração salva.")

                app.page.pop_dialog()
                escolher_escopo(app, "Mudar só este ou os próximos também?",
                                "Esse lançamento se repete. Onde a mudança deve valer?", rot, aplicar)
                return
            lanc.salvar(con, novo_item)
            concluir("Alteração salva.", novo_item)
            return
        if estado["repetir"] == "parcelado":
            lanc.criar_parcelado(con, novo_item, n)
            concluir(f"Parcelado em {n}x criado.", novo_item)
        elif estado["repetir"] == "mes":
            fim = None
            if (ate.value or "").strip():
                fim = ultimo_mes_ate(ate.value.strip(), int(novo_item.data[8:10]))
                if fim < mes_de(novo_item.data):
                    raise ValueError("O \"Repetir até\" está antes da data do lançamento.")
            lanc.criar_repeticao(con, novo_item, fim, estimar=bool(varia.value))
            concluir("Repetição criada. Ela aparece todo mês.", novo_item)
        else:
            lanc.salvar(con, novo_item)
            concluir("Lançamento salvo.", novo_item)

    def salvar(e):
        try:
            novo_item, n = montar_item()
            if novo_item.efetivado and not novo_item.conta_id:
                raise ValueError("Para efetivar, escolha a conta.")
            lanc.validar(replace(novo_item, efetivado=False))
            if novo_item.efetivado:
                lanc.validar(novo_item)
        except ValueError as ex:
            msg = str(ex)
            if "valor inválido" in msg or "valor vazio" in msg:
                msg = "Confira o valor. Exemplo: 1.234,56"
            elif "data inválida" in msg:
                msg = "Confira a data. Exemplo: 15/12/2026"
            elif "parcelas" in msg or "invalid literal" in msg:
                msg = "Informe de 2 a 120 parcelas."
            erro.value = msg
            erro.update()
            return
        dup = lanc.possivel_duplicado(con, novo_item) if novo else None
        if dup:
            def confirmar(v):
                if v == "sim":
                    gravar(novo_item, n)
            app.page.pop_dialog()
            escolher_escopo(app, "Parece repetido",
                            f"Já existe \"{dup.descricao}\" de {brl(dup.valor)} em {br(dup.data)}. "
                            "Quer lançar mesmo assim?", [("sim", "Lançar mesmo assim")], confirmar)
            return
        try:
            gravar(novo_item, n)
        except ValueError as ex:
            erro.value = str(ex)
            erro.update()

    tipo_sel, _, _ = _pilulas(p, [("despesa", "Despesa"), ("receita", "Receita")], i.tipo, ao_tipo)
    atalhos = ft.Row([t.botao_secundario(p, "Hoje", lambda e: atalho_data(0)),
                      t.botao_secundario(p, "Ontem", lambda e: atalho_data(1))], spacing=6)
    linhas: list[ft.Control] = [
        ft.Row([tipo_sel, situacao], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        valor,
        ft.Row([data, atalhos], spacing=10),
        descricao, sugestoes,
        ft.Row([categoria, conta], spacing=12),
    ]
    if novo:
        linhas += [ft.Text("Repetir", color=p.texto_2, size=13, weight=ft.FontWeight.W_600), repetir,
                   ft.Row([parcelas, ate], spacing=12), varia]
    linhas += [obs, erro]
    titulo = ("Nova " if novo else "Editar ") + ("receita" if i.tipo == "receita" else "despesa")
    if not novo and (i.regra_id or i.grupo):
        titulo += "  ·  " + (f"parcela {i.parcela}/{i.parcelas}" if i.grupo else "repete todo mês")
    app.page.show_dialog(t.dialogo(p, titulo, ft.Column(
        linhas, spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
        ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
        t.botao_primario("Salvar", salvar, "CHECK_ROUNDED"),
    ], largura=600))


# ---------------------------------------------------------------- efetivar

def abrir_efetivar(app, i: lanc.Item, ao_salvar=None) -> None:
    con, p = app.con, app.p
    valor = t.campo(p, "Valor pago (R$)" if i.tipo == "despesa" else "Valor recebido (R$)",
                    para_texto_campo(i.valor), autofocus=True, text_size=22, prefix=ft.Text("R$ "))
    data = t.campo_data(p, "Data", br(min(i.data, hoje_iso())), "dd/mm/aaaa", expand=True)
    conta = _dropdown(p, "Conta", i.conta_id, opcoes_contas(con), expand=True)
    parcial = ft.Switch(label="Foi só uma parte (o resto continua em aberto)", value=False, active_color=t.AZUL,
                        label_text_style=ft.TextStyle(color=p.texto_2, size=13))
    erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

    def salvar(e):
        try:
            v = para_centavos(valor.value or "")
            lanc.efetivar(con, i, v, para_iso(data.value or ""), int(conta.value) if conta.value else 0,
                          parcial=bool(parcial.value))
        except ValueError as ex:
            msg = str(ex)
            erro.value = "Confira o valor e a data." if "inválid" in msg or "vazio" in msg else msg
            erro.update()
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Pronto, efetivado." if not parcial.value else "Parte paga. O resto continua em aberto.")
        (ao_salvar or app.recarregar)()

    app.page.show_dialog(t.dialogo(p, f"Efetivar: {i.descricao}", ft.Column([
        ft.Text(f"Previsto: {brl(i.valor)} em {br(i.data)}", color=p.texto_2, size=13),
        valor, ft.Row([data, conta], spacing=12), parcial, erro,
    ], spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
        ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
        t.botao_primario("Efetivar", salvar, "DONE_ALL_ROUNDED", cor=t.VERDE),
    ], largura=520))


# ---------------------------------------------------------------- transferência

def abrir_transferencia(app, de_conta: int | None = None, ao_salvar=None,
                        transf: contas.Transferencia | None = None) -> None:
    con, p = app.con, app.p
    lista = opcoes_contas(con)
    if len(lista) < 2:
        t.aviso(app.page, "Cadastre pelo menos duas contas para transferir.", erro=True)
        return
    tr = transf or contas.Transferencia(None, de_conta or lista[0][0], 0, 0, hoje_iso())
    de = _dropdown(p, "De", tr.de_conta_id, lista, expand=True)
    para = _dropdown(p, "Para", tr.para_conta_id or None, [x for x in lista if x[0] != tr.de_conta_id], expand=True)

    def trocar_de(e):
        origem = int(de.value) if de.value else 0
        para.options = [ft.DropdownOption(key=str(k), text=v) for k, v in lista if k != origem]
        if para.value == str(origem):
            para.value = None
        para.update()
    de.on_select = trocar_de
    valor = t.campo(p, "Valor (R$)", para_texto_campo(tr.valor) if tr.valor else "", autofocus=True,
                    text_size=22, prefix=ft.Text("R$ "))
    data = t.campo_data(p, "Data", br(min(tr.data, hoje_iso()) if tr.virtual else tr.data), "dd/mm/aaaa")
    obs = t.campo(p, "Observação (opcional)", tr.obs)
    erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)
    estado = {"avisou": False}
    nova = tr.id is None and tr.regra_id is None
    repetir = ft.Switch(label="Repetir todo mês neste dia (ex.: guardar na reserva)", value=False,
                        active_color=t.AZUL, visible=nova)

    def salvar(e):
        try:
            tr.de_conta_id = int(de.value) if de.value else 0
            tr.para_conta_id = int(para.value) if para.value else 0
            tr.valor = para_centavos(valor.value or "")
            tr.data = para_iso(data.value or "")
            tr.obs = obs.value or ""
            if not tr.para_conta_id:
                raise ValueError("Escolha a conta de destino.")
            if tr.id is None and tr.data <= hoje_iso() and contas.deixa_negativa(con, tr.de_conta_id, tr.valor) \
                    and not estado["avisou"]:
                estado["avisou"] = True
                erro.value = "Atenção: a conta de origem vai ficar negativa. Clique em Transferir de novo para confirmar."
                erro.update()
                return
            if nova and repetir.value:
                contas.criar_transferencia_recorrente(con, tr)
            else:
                if tr.virtual:
                    tr.regra_mes = tr.regra_mes or tr.data[:7]
                contas.transferir(con, tr)
        except ValueError as ex:
            msg = str(ex)
            erro.value = "Confira o valor e a data." if "inválid" in msg or "vazio" in msg else msg
            erro.update()
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Transferência todo mês criada. Ela não entra no balanço do mês." if nova and repetir.value
                else "Transferência registrada. Ela não entra no balanço do mês.")
        (ao_salvar or app.recarregar)()

    titulo = "Efetivar transferência" if tr.virtual else "Transferência entre contas"
    app.page.show_dialog(t.dialogo(p, titulo, ft.Column([
        ft.Text("Dinheiro que só muda de lugar entre contas suas. Pix para outra pessoa é despesa.",
                color=p.texto_2, size=12.5),
        ft.Row([de, ft.Icon(ft.Icons.ARROW_FORWARD_ROUNDED, color=p.texto_2), para], spacing=8),
        valor, data, obs, repetir, erro,
    ], spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
        ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
        t.botao_primario("Transferir", salvar, "SWAP_HORIZ_ROUNDED"),
    ], largura=560))


def abrir_menu_novo(app) -> None:
    """Botão "+ Novo lançamento": escolhe o tipo."""
    p = app.p

    def opcao(nome_icone, cor, titulo, texto, acao, ativo=True):
        return ft.Container(
            ft.Row([t.selo_icone(nome_icone, cor, 44, 15, solido=ativo),
                    ft.Column([ft.Text(titulo, weight=ft.FontWeight.W_700, color=p.texto if ativo else p.texto_3),
                               ft.Text(texto, size=12, color=p.texto_2)], spacing=1, expand=True)], spacing=14),
            padding=12, border_radius=20, bgcolor=p.suave, ink=ativo,
            on_click=(lambda e: (app.page.pop_dialog(), acao())) if ativo else None)

    app.page.show_dialog(t.dialogo(p, "O que você quer lançar?", ft.Column([
        opcao("ARROW_DOWNWARD_ROUNDED", t.VERMELHO, "Despesa", "Conta, compra no débito, Pix que você pagou",
              lambda: abrir_lancamento(app, "despesa")),
        opcao("ARROW_UPWARD_ROUNDED", t.VERDE, "Receita", "Salário, renda extra, rendimento",
              lambda: abrir_lancamento(app, "receita")),
        opcao("SWAP_HORIZ_ROUNDED", t.AZUL, "Transferência", "Entre contas suas",
              lambda: abrir_transferencia(app)),
        opcao("CREDIT_CARD_ROUNDED", "#14b8a6", "Compra no cartão", "Sua, de outra pessoa ou dividida",
              lambda: __import__("lastro.ui.formularios_cartao", fromlist=["x"]).abrir_compra(app)),
        opcao("HANDSHAKE_ROUNDED", "#a855f7", "Empréstimo (investimento)", "Dinheiro que você empresta com juros",
              lambda: __import__("lastro.ui.formularios_emprestimo", fromlist=["x"]).abrir_emprestimo(app)),
    ], spacing=8, tight=True), [ft.TextButton("Fechar", on_click=lambda e: app.page.pop_dialog())], largura=460))
