"""Janelas do módulo Cartões e Pessoas: cartão, compra, pagamento de fatura, estorno, antecipação e pessoas."""

import flet as ft

from lastro import cartoes as ct
from lastro import categorias as cat
from lastro import lancamentos as lanc
from lastro import pessoas as ps
from lastro.datas import br, hoje_iso, mes_extenso, para_iso, somar_meses
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import tema as t
from lastro.ui.formularios import _dropdown, _pilulas, opcoes_contas

EU = "eu"


def _para_mes(texto: str) -> str:
    """'01/2027', '1/27', '012027' -> '2027-01'."""
    s = texto.strip().replace("-", "/").replace(".", "/")
    if "/" in s:
        m, a = s.split("/", 1)
    elif len(s) in (4, 6):
        m, a = s[:2], s[2:]
    else:
        raise ValueError("Mês inválido. Use mm/aaaa.")
    m, a = int(m), int(a)
    if a < 100:
        a += 2000
    if not 1 <= m <= 12:
        raise ValueError("Mês inválido. Use mm/aaaa.")
    return f"{a:04d}-{m:02d}"


def _mes_br(mes: str) -> str:
    return f"{mes[5:]}/{mes[:4]}"


def _mostrar(app, titulo, conteudo, botao_texto, ao_salvar, icone="CHECK_ROUNDED", cor=t.AZUL, largura=560):
    app.page.show_dialog(t.dialogo(app.p, titulo, conteudo, [
        ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
        t.botao_primario(botao_texto, ao_salvar, icone, cor=cor)], largura=largura))


def _coluna(*itens):
    # "expand" dentro de uma coluna estica na vertical e deixa a janela enorme; a largura já vem do STRETCH
    # (dentro de uma linha ele estica só na horizontal, que é o que se quer)
    itens = tuple(ft.Row([i]) if getattr(i, "expand", None) else i for i in itens)
    return ft.Column(list(itens), spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH)


def _erro():
    return ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)


def _falhou(erro: ft.Text, ex: Exception) -> None:
    msg = str(ex)
    erro.value = "Confira os valores e as datas." if "inválid" in msg.lower() and "mês" not in msg.lower() \
        else msg
    erro.update()


SEM_PESSOA = "Escolha a pessoa (ou digite o nome de alguém novo)."


def opcoes_pessoas(con) -> list[tuple]:
    return [(p.id, p.apelido or p.nome) for p in ps.listar(con)]


def _ler_pessoa(con, dropdown: ft.Dropdown) -> tuple[int | None, str]:
    """O que está no campo Pessoa: (id, nome). O id é None quando o nome ainda não está cadastrado.
    Vale o texto que está à vista: ao digitar por cima de alguém já escolhido, dropdown.value continua
    com a pessoa anterior."""
    opcoes = {str(k): n for k, n in opcoes_pessoas(con)}
    v = (dropdown.value or "").strip()
    if dropdown.text is None:  # campo ainda não mexido
        return (int(v), opcoes[v]) if v in opcoes else (None, "")
    texto = dropdown.text.strip()
    if not texto:
        return None, ""
    if opcoes.get(v, "").lower() == texto.lower():
        return int(v), opcoes[v]
    achada = next((int(k) for k, n in opcoes.items() if n.lower() == texto.lower()), None)
    return achada or ps.id_por_nome(con, texto), texto


def _pessoa_escolhida(con, dropdown: ft.Dropdown) -> int:
    """Aceita uma pessoa da lista ou um nome novo digitado (cria na hora)."""
    pid, nome = _ler_pessoa(con, dropdown)
    if not nome:
        raise ValueError(SEM_PESSOA)
    return pid or ps.criar_rapido(con, nome)


# ---------------------------------------------------------------- cartão

def abrir_cartao(app, c: ct.Cartao | None = None) -> None:
    con, p = app.con, app.p
    novo = c is None
    usadas = {x.cor for x in ct.listar_cartoes(con, incluir_inativos=True)}
    c = c or ct.Cartao(None, "", 0, 0, cor=next((x for x in t.CORES_ESCOLHA if x not in usadas), t.AZUL))
    cor = {"v": c.cor}
    nome = t.campo(p, "Nome do cartão", c.nome, "Ex.: Cartão do banco X", autofocus=True)
    final = t.campo(p, "4 últimos números (opcional)", c.final, "1234", expand=True, max_length=4)
    fech = t.campo(p, "Dia do fechamento", str(c.fechamento or ""), "Ex.: 3", expand=True)
    venc = t.campo(p, "Dia do vencimento", str(c.vencimento or ""), "Ex.: 10", expand=True)
    limite = t.campo(p, "Limite total (R$)", para_texto_campo(c.limite) if c.limite else "", "0,00", expand=True,
                     prefix=ft.Text("R$ "))
    padrao = ft.Switch(label="Cartão principal (já vem escolhido nas compras)", value=c.padrao,
                       active_color=t.AZUL, label_text_style=ft.TextStyle(color=p.texto_2, size=13))
    erro = _erro()

    def salvar(e):
        try:
            c.nome, c.final = nome.value or "", (final.value or "").strip()
            c.fechamento, c.vencimento = int(fech.value or 0), int(venc.value or 0)
            c.limite = para_centavos(limite.value or "0")
            c.cor, c.padrao = cor["v"], bool(padrao.value)
            ct.salvar_cartao(con, c)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, f"Cartão \"{c.nome}\" cadastrado." if novo else "Cartão salvo.")
        app.recarregar()

    _mostrar(app, "Novo cartão" if novo else "Editar cartão", _coluna(
        nome, ft.Row([fech, venc], spacing=12), ft.Row([limite, final], spacing=12),
        ft.Text("O limite é o total do cartão, contando o que os outros usam também.", size=12, color=p.texto_2),
        ft.Text("Cor", color=p.texto_2, size=13, weight=ft.FontWeight.W_600),
        t.seletor_cor(p, c.cor, lambda v: cor.update(v=v)), padrao, erro), "Salvar", salvar)


def abrir_corrigir_limite(app, c: ct.Cartao) -> None:
    p = app.p
    atual = ct.limite_disponivel(app.con, c)
    valor = t.campo(p, "Disponível que o banco mostra (R$)", "", autofocus=True, text_size=20, prefix=ft.Text("R$ "))
    erro = _erro()

    def salvar(e):
        try:
            ct.corrigir_limite(app.con, c.id, para_centavos(valor.value or ""))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Limite corrigido.")
        app.recarregar()

    _mostrar(app, f"Corrigir limite: {c.nome}", _coluna(
        ft.Text(f"Pelas contas do Lastro, o disponível hoje é {brl(atual)}.", color=p.texto_2, size=13),
        valor, erro), "Corrigir", salvar)


# ---------------------------------------------------------------- compra

def abrir_compra(app, compra: ct.Compra | None = None, cartao_id: int | None = None) -> None:
    con, p = app.con, app.p
    cartoes = ct.listar_cartoes(con)
    if not cartoes:
        t.aviso(app.page, "Cadastre um cartão primeiro (botão Novo cartão).", erro=True)
        return
    novo = compra is None
    padrao = cartao_id or (ct.cartao_padrao(con).id if ct.cartao_padrao(con) else cartoes[0].id)
    c = compra or ct.Compra(None, padrao, "", hoje_iso(), 0, 1)

    valor = t.campo(p, "Valor total (R$)", para_texto_campo(c.valor) if c.valor else "", autofocus=True,
                    text_size=22, prefix=ft.Text("R$ "))
    data = t.campo(p, "Data da compra", br(c.data), "dd/mm/aaaa", expand=True)
    cartao = _dropdown(p, "Cartão", c.cartao_id, [(x.id, x.nome) for x in cartoes], expand=True)
    descricao = t.campo(p, "Descrição", c.descricao, "Ex.: Mercado")
    categoria = _dropdown(p, "Categoria (da sua parte)", c.categoria_id, cat.opcoes(con, "despesa"), expand=True)

    # parcelas
    n_parc = t.campo(p, "Nº de parcelas", str(c.parcelas) if c.parcelas > 1 else "2", width=150)
    andamento = ft.Switch(label="Já está em andamento (cadastro de compra antiga)", value=c.parcela_inicial > 1,
                          active_color=t.AZUL, label_text_style=ft.TextStyle(color=p.texto_2, size=13))
    parc_atual = t.campo(p, "Parcela que vem agora", str(c.parcela_inicial) if c.parcela_inicial > 1 else "",
                         "Ex.: 4", expand=True)
    mes_atual_parc = t.campo(p, "Na fatura de (mm/aaaa)", "", "Ex.: 01/2027", expand=True)
    linha_andamento = ft.Row([parc_atual, mes_atual_parc], spacing=12, visible=andamento.value)
    andamento.on_change = lambda e: (setattr(linha_andamento, "visible", bool(andamento.value)), linha_andamento.update())
    bloco_parc = ft.Column([ft.Row([n_parc], spacing=12), andamento, linha_andamento], spacing=8,
                           visible=c.parcelas > 1)

    def trocar_repeticao(v):
        bloco_parc.visible = v == "parcelado"
        valor.label = "Valor por mês (R$)" if v == "fixo" else "Valor total (R$)"
        bloco_parc.update()
        valor.update()

    rep_atual = "fixo" if c.parcelas == 0 else ("parcelado" if c.parcelas > 1 else "avista")
    rep, rep_estado, _ = _pilulas(p, [("avista", "À vista"), ("parcelado", "Parcelado"), ("fixo", "Todo mês")],
                                  rep_atual, trocar_repeticao)

    # de quem
    donos = c.donos or [(None, c.valor)]
    dono_atual = EU if donos == [(None, c.valor)] or not c.valor else ("pessoa" if len(donos) == 1 else "dividir")
    pessoa = _dropdown(p, "Pessoa (ou digite um nome novo)", donos[0][0] if dono_atual == "pessoa" else None,
                       opcoes_pessoas(con), expand=True, editable=True)
    linhas_div: list[tuple[ft.Dropdown, ft.TextField]] = []
    caixa_div = ft.Column(spacing=8)

    def add_linha(pid=None, v=0):
        dd = _dropdown(p, "Pessoa", pid, opcoes_pessoas(con), expand=True, editable=True)
        tf = t.campo(p, "Parte da pessoa (R$)", para_texto_campo(v) if v else "", width=170, prefix=ft.Text("R$ "))
        linhas_div.append((dd, tf))
        caixa_div.controls.insert(len(caixa_div.controls) - 1, ft.Row([dd, tf], spacing=12))

    caixa_div.controls.append(ft.TextButton("+ outra pessoa", on_click=lambda e: (add_linha(), caixa_div.update())))
    if dono_atual == "dividir":
        for pid, v in donos:
            if pid is not None:
                add_linha(pid, v)
    else:
        add_linha()
    ajuda_div = ft.Text("O que sobrar do total fica como sua parte.", size=12, color=p.texto_2)
    bloco_pessoa = ft.Column([pessoa], visible=dono_atual == "pessoa")
    bloco_div = ft.Column([caixa_div, ajuda_div], spacing=6, visible=dono_atual == "dividir")

    def trocar_dono(v):
        bloco_pessoa.visible = v == "pessoa"
        bloco_div.visible = v == "dividir"
        categoria.visible = v != "pessoa"
        bloco_pessoa.update(), bloco_div.update(), categoria.update()

    dono, dono_estado, _ = _pilulas(p, [(EU, "Minha"), ("pessoa", "De outra pessoa"), ("dividir", "Dividida")],
                                    dono_atual, trocar_dono)
    categoria.visible = dono_atual != "pessoa"

    # categoria automática pela palavra / histórico
    def sugerir_categoria(e):
        if categoria.value:
            return
        cid = lanc.categoria_por_palavra(con, descricao.value or "")
        if not cid:
            r = con.execute("SELECT categoria_id FROM compras WHERE descricao = ? COLLATE NOCASE AND categoria_id "
                            "IS NOT NULL ORDER BY id DESC LIMIT 1", ((descricao.value or "").strip(),)).fetchone()
            cid = r[0] if r else None
        if cid:
            categoria.value = str(cid)
            categoria.update()
    descricao.on_blur = sugerir_categoria

    erro = _erro()

    def salvar(e):
        try:
            total = para_centavos(valor.value or "")
            c.valor = total
            c.data = para_iso(data.value or "")
            c.cartao_id = int(cartao.value)
            c.descricao = descricao.value or ""
            r = rep_estado["v"]
            c.parcelas = 0 if r == "fixo" else (int(n_parc.value or 0) if r == "parcelado" else 1)
            if r == "parcelado" and c.parcelas < 2:
                raise ValueError("Parcelado precisa ter 2 parcelas ou mais.")
            d = dono_estado["v"]
            if d == EU:
                c.donos = [(None, total)]
            elif d == "pessoa":
                c.donos = [(_pessoa_escolhida(con, pessoa), total)]
            else:
                partes = []
                for dd, tf in linhas_div:
                    if not (tf.value or "").strip() and not dd.value:
                        continue
                    partes.append((_pessoa_escolhida(con, dd), para_centavos(tf.value or "")))
                minha = total - sum(v for _, v in partes)
                if minha < 0:
                    raise ValueError("As partes dos outros passam do valor total.")
                c.donos = ([(None, minha)] if minha else []) + partes
            c.categoria_id = int(categoria.value) if categoria.value and d != "pessoa" else None
            if novo or not c.mes_primeira:
                c.mes_primeira = ""
            if r == "parcelado" and andamento.value:
                k = int(parc_atual.value or 0)
                if not 1 <= k <= c.parcelas:
                    raise ValueError("A parcela de agora precisa estar entre 1 e o total.")
                ct.compra_em_andamento(con, c, k, _para_mes(mes_atual_parc.value or ""))
            else:
                if not novo:
                    cartao_obj = ct.obter_cartao(con, c.cartao_id)
                    c.mes_primeira = ct.mes_da_fatura(cartao_obj, c.data) if c.parcela_inicial == 1 else c.mes_primeira
                ct.salvar_compra(con, c)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        cartao_obj = ct.obter_cartao(con, c.cartao_id)
        t.aviso(app.page, f"Compra salva. Entra na fatura de {mes_extenso(c.mes_primeira).lower()} do {cartao_obj.nome}."
                if c.parcela_inicial == 1 else "Compra salva.")
        app.recarregar()

    _mostrar(app, "Nova compra no cartão" if novo else "Editar compra", _coluna(
        valor, ft.Row([data, cartao], spacing=12), descricao, rep, bloco_parc,
        ft.Text("De quem é a compra?", color=p.texto_2, size=13, weight=ft.FontWeight.W_600),
        dono, bloco_pessoa, bloco_div, categoria, erro), "Salvar", salvar, largura=600)


def abrir_reajuste(app, compra: ct.Compra) -> None:
    p = app.p
    valor = t.campo(p, "Novo valor por mês (R$)", "", autofocus=True, text_size=20, prefix=ft.Text("R$ "))
    mes = t.campo(p, "A partir da fatura de (mm/aaaa)", _mes_br(somar_meses(ct.fatura_aberta(
        ct.obter_cartao(app.con, compra.cartao_id)), 0)))
    erro = _erro()

    def salvar(e):
        try:
            ct.reajustar_fixo(app.con, compra.id, _para_mes(mes.value or ""), para_centavos(valor.value or ""))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Novo valor salvo.")
        app.recarregar()

    _mostrar(app, f"Mudou o valor: {compra.descricao}", _coluna(valor, mes, erro), "Salvar", salvar)


def abrir_estorno(app, compra: ct.Compra) -> None:
    p = app.p
    total = ft.Switch(label="Estorno total (cancela as parcelas que ainda não vieram)", value=True,
                      active_color=t.AZUL, label_text_style=ft.TextStyle(color=p.texto_2, size=13))
    valor = t.campo(p, "Valor estornado (R$)", "", prefix=ft.Text("R$ "), visible=False)
    total.on_change = lambda e: (setattr(valor, "visible", not total.value), valor.update())
    data = t.campo(p, "Data do estorno", br(hoje_iso()), "dd/mm/aaaa")
    erro = _erro()

    def salvar(e):
        try:
            v = None if total.value else para_centavos(valor.value or "")
            ct.estornar(app.con, compra.id, para_iso(data.value or ""), v)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Estorno registrado. O crédito vai para o dono da compra.")
        app.recarregar()

    _mostrar(app, f"Estorno: {compra.descricao}", _coluna(total, valor, data, erro), "Estornar", salvar,
             "UNDO_ROUNDED")


def abrir_antecipar(app, compra: ct.Compra) -> None:
    p = app.p
    cartao = ct.obter_cartao(app.con, compra.cartao_id)
    aberta = ct.fatura_aberta(cartao)
    futuras = sorted({x.numero for x in ct.parcelas(app.con, somar_meses(aberta, 1), "9999-12", compras=[compra])
                      if x.tipo == "compra"})
    if not futuras:
        t.aviso(app.page, "Essa compra não tem parcelas futuras para antecipar.", erro=True)
        return
    quantas = t.campo(p, f"Quantas parcelas (de 1 a {len(futuras)})", str(len(futuras)), autofocus=True, expand=True)
    desconto = t.campo(p, "Desconto que você ganhou (R$)", "", "0,00", expand=True, prefix=ft.Text("R$ "))
    passar = ft.Switch(label="Passar o desconto e adiantar o extrato da pessoa", value=False, active_color=t.AZUL,
                       label_text_style=ft.TextStyle(color=p.texto_2, size=13),
                       visible=any(pid is not None for pid, _ in compra.donos))
    erro = _erro()

    def salvar(e):
        try:
            ct.antecipar(app.con, compra.id, int(quantas.value or 0), para_centavos(desconto.value or "0"),
                         passar_para_pessoa=bool(passar.value))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, f"Parcelas antecipadas para a fatura de {mes_extenso(aberta).lower()}.")
        app.recarregar()

    _mostrar(app, f"Antecipar: {compra.descricao}", _coluna(
        ft.Text(f"As últimas parcelas vão para a fatura aberta ({mes_extenso(aberta).lower()}).", size=13,
                color=p.texto_2),
        ft.Row([quantas, desconto], spacing=12), passar, erro), "Antecipar", salvar, "FAST_FORWARD_ROUNDED")


# ---------------------------------------------------------------- pagamento da fatura

def abrir_pagamento(app, cartao_id: int, mes: str) -> None:
    con, p = app.con, app.p
    f = ct.fatura(con, cartao_id, mes)
    contas_ = opcoes_contas(con)
    linhas: list[dict] = []
    caixa = ft.Column(spacing=8)
    resumo = ft.Text("", size=13, color=p.texto_2)
    data = t.campo(p, "Data do pagamento", br(min(hoje_iso(), f.vencimento) if f.vencimento < hoje_iso()
                                             else hoje_iso()), "dd/mm/aaaa")
    erro = _erro()
    quem_opcoes = [(f"c{k}", f"Eu, da conta {n}") for k, n in contas_] + \
                  [(f"p{k}", f"{n} pagou direto no cartão") for k, n in opcoes_pessoas(con)]

    def atualizar_resumo(e=None):
        soma = 0
        for l in linhas:
            try:
                soma += para_centavos(l["valor"].value or "0")
            except ValueError:
                pass
        falta = f.falta - soma
        resumo.value = (f"Total {brl(f.total)} · já pago {brl(f.pago)} · nesta vez {brl(soma)} · "
                        + (f"falta {brl(falta)}" if falta > 0 else ("fica quitada" if falta == 0
                                                                     else f"sobra {brl(-falta)} para a próxima")))
        if e is not None:
            resumo.update()

    def add_linha(quem=None, v=0):
        dd = _dropdown(p, "Quem pagou", quem, quem_opcoes, expand=True)
        tf = t.campo(p, "Valor (R$)", para_texto_campo(v) if v else "", width=170, prefix=ft.Text("R$ "),
                     on_change=atualizar_resumo)
        linhas.append({"quem": dd, "valor": tf})
        caixa.controls.append(ft.Row([dd, tf], spacing=12))

    # sugestão: cada pessoa com a parte dela e você com a sua
    outros = f.por_pessoa
    add_linha(f"c{contas_[0][0]}" if contas_ else None, max(0, f.falta - sum(outros.values())) if f.pago == 0
              else f.falta)
    if f.pago == 0:
        for pid, v in outros.items():
            if v > 0:
                add_linha(f"p{pid}", 0)
    atualizar_resumo()

    def pagar_o_que_falta(e):
        for l in linhas[1:]:
            l["valor"].value = ""
        linhas[0]["valor"].value = para_texto_campo(f.falta)
        for l in linhas:
            l["valor"].update()
        atualizar_resumo(e)

    def salvar(e):
        try:
            pags = []
            for l in linhas:
                txt = (l["valor"].value or "").strip()
                if not txt:
                    continue
                q = l["quem"].value or ""
                if not q:
                    raise ValueError("Escolha quem pagou em cada linha com valor.")
                v = para_centavos(txt)
                pags.append(ct.LinhaPagamento(v, conta_id=int(q[1:])) if q[0] == "c"
                            else ct.LinhaPagamento(v, pessoa_id=int(q[1:])))
            ct.pagar(con, cartao_id, mes, pags, para_iso(data.value or ""))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Pagamento registrado.")
        app.recarregar()

    nomes = ps.nomes(con)
    partes = " · ".join([f"sua parte {brl(f.parte_felipe)}"] + [f"{nomes.get(k, '?')} {brl(v)}"
                                                               for k, v in outros.items()])
    _mostrar(app, f"Pagar fatura: {f.cartao.nome} · {mes_extenso(mes).lower()}", _coluna(
        ft.Text(partes, size=13, color=p.texto_2),
        caixa,
        ft.Row([ft.TextButton("+ outra linha", on_click=lambda e: (add_linha(), caixa.update())),
                ft.TextButton("Eu pago tudo o que falta", on_click=pagar_o_que_falta)], spacing=4),
        data, resumo, erro), "Pagar", salvar, "PAYMENTS_ROUNDED", cor=t.VERDE, largura=600)


# ---------------------------------------------------------------- pessoas

def abrir_pessoa(app, pessoa: ps.Pessoa | None = None) -> None:
    p = app.p
    novo = pessoa is None
    x = pessoa or ps.Pessoa(None, "")
    nome = t.campo(p, "Nome", x.nome, autofocus=True)
    apelido = t.campo(p, "Apelido (opcional, aparece nas listas)", x.apelido, expand=True)
    telefone = t.campo(p, "Telefone (opcional)", x.telefone, expand=True)
    saldo = t.campo(p, "Já devia antes do app (R$)", para_texto_campo(x.saldo_inicial) if x.saldo_inicial else "",
                    "0,00", expand=True, prefix=ft.Text("R$ "))
    data = t.campo(p, "Desde (data)", br(x.data_saldo_inicial) if x.data_saldo_inicial else br(hoje_iso()),
                   expand=True)
    erro = _erro()

    def salvar(e):
        try:
            x.nome, x.apelido, x.telefone = nome.value or "", apelido.value or "", telefone.value or ""
            x.saldo_inicial = para_centavos(saldo.value or "0")
            x.data_saldo_inicial = para_iso(data.value or "") if x.saldo_inicial else None
            ps.salvar(app.con, x)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Pessoa salva.")
        app.recarregar()

    _mostrar(app, "Nova pessoa" if novo else "Editar pessoa", _coluna(
        nome, ft.Row([apelido, telefone], spacing=12), ft.Row([saldo, data], spacing=12),
        ft.Text("Use o saldo para começar com o que a pessoa já devia (ex.: o total da sua lista no WhatsApp).",
                size=12, color=p.texto_2), erro), "Salvar", salvar)


def abrir_movimento_pessoa(app, pessoa_id: int, tipo: str) -> None:
    """tipo: 'receber' (ela pagou na sua conta), 'emprestar' (sem juros), 'perdoar' (deixa pra lá)."""
    con, p = app.con, app.p
    pe = ps.obter(con, pessoa_id)
    nome = pe.apelido or pe.nome
    deve = ps.saldo(con, pessoa_id)
    titulos = {"receber": f"{nome} pagou", "emprestar": f"Emprestar para {nome} (sem juros)",
               "perdoar": f"Deixar pra lá: {nome}"}
    valor = t.campo(p, "Valor (R$)", para_texto_campo(deve) if tipo == "perdoar" and deve > 0 else "",
                    autofocus=True, text_size=20, prefix=ft.Text("R$ "))
    data = t.campo(p, "Data", br(hoje_iso()), "dd/mm/aaaa", expand=True)
    conta = _dropdown(p, "Entrou na conta" if tipo == "receber" else "Saiu da conta", None, opcoes_contas(con),
                      expand=True, visible=tipo != "perdoar")
    obs = t.campo(p, "Observação (opcional)", "")
    explica = {"receber": "Entra na sua conta e abate o que a pessoa deve (o mais antigo primeiro). "
                          "Não entra no balanço do mês.",
               "emprestar": "Sai da sua conta e fica a receber dessa pessoa. Não é despesa.",
               "perdoar": "Abate o que a pessoa deve e vira despesa sua na categoria Ajuda à família."}[tipo]
    erro = _erro()

    def salvar(e):
        try:
            v, d = para_centavos(valor.value or ""), para_iso(data.value or "")
            cid = int(conta.value) if conta.value else 0
            if tipo == "receber":
                ps.receber(con, pessoa_id, v, d, cid, obs.value or "")
            elif tipo == "emprestar":
                ps.emprestar(con, pessoa_id, v, d, cid, obs.value or "")
            else:
                ps.perdoar(con, pessoa_id, v, d, obs.value or "")
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Registrado.")
        app.recarregar()

    _mostrar(app, titulos[tipo], _coluna(
        ft.Text(f"Hoje {nome} deve {brl(deve)}." if deve >= 0 else f"Você deve {brl(-deve)} para {nome}.",
                size=13, color=p.texto_2),
        valor, ft.Row([data, conta], spacing=12), obs, ft.Text(explica, size=12, color=p.texto_2), erro),
        "Registrar", salvar, cor=t.VERDE if tipo == "receber" else t.AZUL)
