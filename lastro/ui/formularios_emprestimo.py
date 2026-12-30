"""Janelas do módulo Investimentos: novo empréstimo, receber, antecipar, prorrogar, renegociar, perdoar."""

import re

import flet as ft

from lastro import emprestimos as em
from lastro import pessoas as ps
from lastro.datas import br, hoje_iso, para_iso, somar_meses
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import tema as t
from lastro.ui.formularios import _dropdown, _pilulas, opcoes_contas
from lastro.ui.formularios_cartao import (SEM_PESSOA, _coluna, _erro, _falhou, _ler_pessoa, _mostrar,
                                          _pessoa_escolhida, opcoes_pessoas)


def _montado(c: ft.Control) -> bool:
    """O controle já está na tela? (antes disso, .update() dá erro)."""
    try:
        return c.page is not None
    except RuntimeError:
        return False


def _iso_ou_none(texto: str) -> str | None:
    try:
        return para_iso(texto or "")
    except ValueError:
        return None


def _centavos_ou_none(texto: str) -> int | None:
    try:
        return para_centavos(texto) if (texto or "").strip() else None
    except ValueError:
        return None


def _conta_padrao(con) -> str | None:
    contas_ = opcoes_contas(con)
    return str(contas_[0][0]) if contas_ else None


def copiar(app, texto: str, aviso: str = "Copiado. É só colar no WhatsApp.") -> None:
    app.page.run_task(ft.Clipboard().set, texto)
    t.aviso(app.page, aviso)


def _campos_forma(p, forma: str = "", titular: str = "", banco: str = ""):
    """Escolha Cheque / Nota promissória / Outro; no cheque aparecem "de quem é" e o banco.
    Devolve (controle para pôr na janela, função que lê (forma, titular, banco))."""
    estado = {"v": forma}
    dono = t.campo(p, "Nome que está no cheque", titular, "pode ser outra pessoa ou empresa", expand=True)
    bco = t.campo(p, "Banco do cheque (opcional)", banco, "ex.: Itaú", expand=True)
    linha_cheque = ft.Row([dono, bco], spacing=12, visible=forma == "cheque")

    def mudou(v):
        estado["v"] = v
        linha_cheque.visible = v == "cheque"
        linha_cheque.update()

    pilulas, _, _ = _pilulas(p, list(em.FORMAS.items()), forma, mudou)
    controle = ft.Column([ft.Row([ft.Text("Forma", size=12.5, color=p.texto_2), pilulas], spacing=10, wrap=True),
                          linha_cheque], spacing=8)
    return controle, lambda: (estado["v"], dono.value or "", bco.value or "")


# ---------------------------------------------------------------- novo empréstimo

def abrir_emprestimo(app, pessoa_id: int | None = None) -> None:
    con, p = app.con, app.p
    pessoa = _dropdown(p, "Quem está devendo (escolha ou digite um nome novo)", pessoa_id, opcoes_pessoas(con),
                       editable=True, expand=True)
    info_pessoa = ft.Text("", size=12.5, color=p.texto_2)
    aviso_nova = ft.Text("", size=13, weight=ft.FontWeight.W_700, color=p.texto)
    telefone = t.campo(p, "Telefone (opcional)", "", expand=True)
    bloco_nova = ft.Container(ft.Column([
        aviso_nova,
        ft.Row([telefone, t.botao_primario("Cadastrar pessoa", lambda e: cadastrar_pessoa(),
                                           "PERSON_ADD_ROUNDED")], spacing=12)], spacing=10),
        border=ft.Border.all(1.5, t.AZUL), border_radius=16, padding=14, visible=False)
    valor = t.campo(p, "Valor emprestado (R$)", "", "0,00", expand=True, prefix=ft.Text("R$ "), autofocus=True)
    data = t.campo_data(p, "Data do empréstimo", br(hoje_iso()), "dd/mm/aaaa", expand=True)
    taxa = t.campo(p, "Taxa (% ao mês)", em.taxa_texto(em.TAXA_PADRAO).rstrip("%"), width=150)
    n = t.campo(p, "Parcelas", "1", width=110)
    primeiro = t.campo_data(p, "1º vencimento", br(_um_mes(hoje_iso())), "dd/mm/aaaa", expand=True)
    combinada = t.campo(p, "Parcela combinada (opcional)", "", "ex.: 380", expand=True, prefix=ft.Text("R$ "))
    atraso = t.campo(p, "Juros de atraso ao mês (%)", em.taxa_texto(em.ATRASO_PADRAO).rstrip("%"), expand=True)
    conta = _dropdown(p, "Saiu da conta", _conta_padrao(con), opcoes_contas(con), expand=True)
    obs = t.campo(p, "Observação (opcional)", "")
    forma_ctl, ler_forma = _campos_forma(p)
    freq = {"v": "mensal"}
    pilulas_freq, _, _ = _pilulas(p, list(em.FREQUENCIAS.items()), "mensal",
                                  lambda v: (freq.update(v=v), refazer_datas()))
    datas = ft.Row(wrap=True, spacing=8, run_spacing=8)
    previa = ft.Column(spacing=4)
    simulador = ft.Row(wrap=True, spacing=6, run_spacing=6)
    erro = _erro()
    campos_data: list[ft.TextField] = []

    def refazer_datas(e=None):
        """Sugere os vencimentos; na 'personalizada' cada data pode ser mudada à mão."""
        qtd = _int(n.value, 1)
        ini = _iso_ou_none(primeiro.value)
        if not ini or not 1 <= qtd <= 60:
            return
        sugestao = em.vencimentos_sugeridos(ini, qtd, "mensal" if freq["v"] == "personalizada" else freq["v"])
        if freq["v"] == "personalizada" and len(campos_data) == qtd:
            sugestao = [_iso_ou_none(c.value) or s for c, s in zip(campos_data, sugestao)]
        campos_data.clear()
        for k, d in enumerate(sugestao, start=1):
            campos_data.append(t.campo_data(p, f"Parcela {k}", br(d), width=130, dense=True,
                                       disabled=freq["v"] != "personalizada", on_blur=atualizar))
        datas.controls = campos_data
        if _montado(datas):
            datas.update()
        atualizar()

    def vencs() -> list[str]:
        return [x for x in (_iso_ou_none(c.value) for c in campos_data) if x]

    def atualizar(e=None):
        previa.controls.clear()
        simulador.controls.clear()
        previa.controls.append(ft.Text("Digite o valor para ver as parcelas e os juros.", size=12.5,
                                       color=p.texto_2))
        cap, d0 = _centavos_ou_none(valor.value), _iso_ou_none(data.value)
        try:
            tx = em.para_taxa(taxa.value)
        except ValueError:
            tx = None
        if cap and d0 and tx is not None and vencs():
            try:
                linhas = em.calcular(cap, d0, vencs(), tx, _centavos_ou_none(combinada.value))
                total = sum(x.valor for x in linhas)
                previa.controls.clear()
                previa.controls.append(ft.Row([
                    ft.Text("Vencimento", size=11.5, color=p.texto_2, width=110),
                    ft.Text("Dias", size=11.5, color=p.texto_2, width=50, text_align=ft.TextAlign.RIGHT),
                    ft.Text("Parcela", size=11.5, color=p.texto_2, width=110, text_align=ft.TextAlign.RIGHT),
                    ft.Text("Vale hoje", size=11.5, color=p.texto_2, width=110, text_align=ft.TextAlign.RIGHT)]))
                for x in linhas:
                    previa.controls.append(ft.Row([
                        ft.Text(br(x.vencimento), size=13, color=p.texto, width=110),
                        ft.Text(str(x.dias), size=13, color=p.texto_2, width=50, text_align=ft.TextAlign.RIGHT),
                        ft.Text(brl(x.valor), size=13, weight=ft.FontWeight.W_700, color=p.texto, width=110,
                                text_align=ft.TextAlign.RIGHT),
                        ft.Text(brl(x.liquido), size=13, color=p.texto_2, width=110,
                                text_align=ft.TextAlign.RIGHT)]))
                previa.controls.append(ft.Text(
                    f"Total {brl(total)} · juros contratados {brl(total - cap)}", size=13.5,
                    weight=ft.FontWeight.W_800, color=t.VERDE))
            except ValueError as ex:
                previa.controls[:] = [ft.Text(str(ex), size=12.5, color=t.VERMELHO)]
            ini = _iso_ou_none(primeiro.value)
            if ini:
                for qtd, parcela, total, juros in em.simular(cap, d0, ini, tx, 10, "mensal"):
                    simulador.controls.append(ft.Container(ft.Column([
                        ft.Text(f"{qtd}x", size=11, weight=ft.FontWeight.W_800, color=t.AZUL),
                        ft.Text(brl(parcela), size=12, weight=ft.FontWeight.W_700, color=p.texto),
                        ft.Text(f"+{brl(juros)}", size=10.5, color=p.texto_2)], spacing=0,
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        bgcolor=p.suave, border_radius=12, padding=ft.Padding.symmetric(horizontal=8, vertical=5),
                        tooltip=f"Total {brl(total)}", ink=True,
                        on_click=lambda e, q=qtd: (setattr(n, "value", str(q)), n.update(), refazer_datas())))
        if _montado(previa):
            previa.update()
            simulador.update()

    def mudou_pessoa(e=None):
        pid, nome = _ler_pessoa(con, pessoa)
        bloco_nova.visible = bool(nome) and pid is None
        aviso_nova.value = f"\"{nome}\" ainda não tem cadastro. Cadastre aqui mesmo:"
        if pid:
            deve = em.deve_total(con, pid)
            pt = em.pontualidade(con, pid)
            info_pessoa.value = (f"Já deve {brl(deve)} em empréstimos. " if deve else "Não deve nada hoje. ") + pt.texto
        else:
            info_pessoa.value = ""
        info_pessoa.visible = bool(info_pessoa.value)
        if _montado(topo):
            topo.update()

    def cadastrar_pessoa():
        pid, nome = _ler_pessoa(con, pessoa)
        if nome and pid is None:
            pid = ps.criar_rapido(con, nome, telefone.value or "")
            pessoa.options.append(ft.DropdownOption(key=str(pid), text=nome))
            pessoa.value = str(pid)
        mudou_pessoa()
        info_pessoa.value = f"Cadastro de {nome} feito. {info_pessoa.value}"
        topo.update()

    topo = ft.Column([ft.Row([pessoa]), bloco_nova, info_pessoa], spacing=8)
    pessoa.on_select = mudou_pessoa
    pessoa.on_text_change = mudou_pessoa
    for c in (valor, data, taxa, combinada):
        c.on_blur = atualizar
    n.on_blur = refazer_datas
    primeiro.on_blur = refazer_datas
    mudou_pessoa()
    refazer_datas()

    def salvar(e):
        onde = "topo"
        try:
            pid, nome = _ler_pessoa(con, pessoa)
            if not nome:
                raise ValueError(SEM_PESSOA)
            if not (valor.value or "").strip():
                raise ValueError("Digite o valor emprestado.")
            cap, dia, tx = para_centavos(valor.value or ""), para_iso(data.value or ""), em.para_taxa(taxa.value)
            comb = _centavos_ou_none(combinada.value)
            em.calcular(cap, dia, vencs(), tx, comb)  # confere tudo antes de cadastrar a pessoa nova
            onde = "forma"
            tx_atraso = em.para_taxa(atraso.value)
            forma, titular, banco = ler_forma()
            if not forma:
                raise ValueError("Falta escolher a forma: cheque, nota promissória ou outro.")
            if forma == "cheque" and not titular.strip():
                raise ValueError("Informe de quem é o cheque.")
            pid = pid or ps.criar_rapido(con, nome, telefone.value or "")
            eid = em.criar(con, pid, cap, dia, vencs(), tx, int(conta.value) if conta.value else None, comb,
                           tx_atraso, freq["v"], obs.value or "", forma, titular, banco)
        except ValueError as ex:
            _falhou(erro, ex)
            # leva a janela até o que falta
            app.page.run_task(rolagem.scroll_to, **({"scroll_key": "forma"} if onde == "forma" else {"offset": 0}),
                              duration=300)
            return
        app.page.pop_dialog()
        app.recarregar()
        mostrar_acordo(app, eid)

    forma_ctl.key = ft.ScrollKey("forma")
    rolagem = ft.Column([ft.Container(_coluna(
        topo,
        ft.Row([valor, data], spacing=12),
        ft.Row([taxa, n, primeiro], spacing=12),
        ft.Row([ft.Text("Frequência", size=12.5, color=p.texto_2), pilulas_freq], spacing=10),
        datas,
        ft.Text("Simulador (clique para escolher)", size=12, color=p.texto_2), simulador,
        t.card(p, previa, padding=14, raio=18),
        ft.Row([combinada, atraso], spacing=12),
        forma_ctl, conta, obs), padding=ft.Padding.only(top=8))], scroll=ft.ScrollMode.AUTO, height=540)
    # o aviso de erro fica fora da rolagem, sempre à vista em cima do botão
    _mostrar(app, "Novo empréstimo", ft.Column([rolagem, erro], spacing=8, tight=True),
        "Emprestar", salvar, "HANDSHAKE_ROUNDED", largura=640)


def _int(texto, padrao: int) -> int:
    try:
        return int((texto or "").strip())
    except ValueError:
        return padrao


def _um_mes(iso: str) -> str:
    from lastro.datas import data_no_mes
    return data_no_mes(somar_meses(iso[:7], 1), int(iso[8:10]))


def mostrar_acordo(app, eid: int) -> None:
    p = app.p
    texto = em.texto_acordo(app.con, eid)
    app.page.show_dialog(t.dialogo(p, "Empréstimo registrado", _coluna(
        ft.Text("Mensagem com o cronograma para mandar no WhatsApp:", size=13, color=p.texto_2),
        ft.Container(ft.Text(texto, size=13, color=p.texto, selectable=True), bgcolor=p.suave, border_radius=16,
                     padding=14)), [
        ft.TextButton("Fechar", on_click=lambda e: app.page.pop_dialog()),
        t.botao_primario("Copiar para WhatsApp", lambda e: copiar(app, texto), "CONTENT_COPY_ROUNDED")],
        largura=460))


# ---------------------------------------------------------------- receber

def abrir_receber(app, parcela_id: int) -> None:
    con, p = app.con, app.p
    pa = em.obter_parcela(con, parcela_id)
    e = em.obter(con, pa.emprestimo_id)
    hoje = hoje_iso()
    devido = em.devido(con, parcela_id, hoje)
    data = t.campo_data(p, "Data", br(hoje), "dd/mm/aaaa", expand=True)
    valor = t.campo(p, "Valor recebido (R$)", para_texto_campo(devido), expand=True, prefix=ft.Text("R$ "),
                    autofocus=True)
    conta = _dropdown(p, "Entrou na conta", e.conta_id or _conta_padrao(con), opcoes_contas(con), expand=True)
    resumo = ft.Text("", size=12.5, color=p.texto_2)
    encerrar = ft.Switch(label="Encerrar esta parcela, sem saldo restante", value=False, active_color=t.VERDE)
    erro = _erro()

    def atualizar(ev=None):
        d = _iso_ou_none(data.value) or hoje
        dev = em.devido(con, parcela_id, d)
        atr = dev - pa.saldo
        v = _centavos_ou_none(valor.value) or 0
        partes = [f"Devido em {br(d)}: {brl(dev)}"]
        if atr:
            partes.append(f"inclui {brl(atr)} de atraso ({pa.dias_atraso(d)} dias)")
        if v and v < dev and encerrar.value:
            partes.append(f"a parcela fecha e {brl(dev - v)} ficam dispensados (primeiro o atraso, depois os juros)")
        elif v and v < dev:
            partes.append(f"fica faltando {brl(dev - v)} (o atraso continua correndo sobre o saldo)")
        elif v > dev:
            partes.append(f"{brl(v - dev)} a mais entram como juros extra")
        resumo.value = " · ".join(partes)
        if _montado(resumo):
            resumo.update()

    def mudou_data(ev):
        d = _iso_ou_none(data.value)
        if d:
            valor.value = para_texto_campo(em.devido(con, parcela_id, d))
            valor.update()
        atualizar()
    data.on_blur = mudou_data
    valor.on_change = atualizar
    encerrar.on_change = atualizar
    atualizar()

    def salvar(ev):
        try:
            em.receber(con, parcela_id, para_centavos(valor.value or ""), para_iso(data.value or ""),
                       int(conta.value) if conta.value else None, encerrar=bool(encerrar.value))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Recebimento registrado.")
        app.recarregar()

    _mostrar(app, f"Receber · {e.pessoa} · parcela {pa.numero}/{pa.total_parcelas}", _coluna(
        ft.Text(f"{e.codigo} · vence {br(pa.vencimento)} · parcela {brl(pa.valor)}"
                + (f" · já recebeu {brl(pa.pago)}" if pa.pago else ""), size=13, color=p.texto_2),
        ft.Row([valor, data], spacing=12), conta, encerrar, resumo, erro), "Receber", salvar, "CALL_RECEIVED_ROUNDED",
        cor=t.VERDE)


# ---------------------------------------------------------------- antecipar

def abrir_antecipar(app, emprestimo_id: int) -> None:
    con, p = app.con, app.p
    e = em.obter(con, emprestimo_id)
    hoje = hoje_iso()
    futuras = [x for x in em.parcelas(con, emprestimo_id, so_abertas=True) if x.vencimento > hoje]
    if not futuras:
        t.aviso(app.page, "Não há parcelas futuras para antecipar.", erro=True)
        return
    quantas = t.campo(p, f"Quantas parcelas (1 a {len(futuras)})", str(len(futuras)), expand=True)
    taxa = t.campo(p, "Desconto ao mês (%)", em.taxa_texto(e.taxa).rstrip("%"), expand=True)
    data = t.campo_data(p, "Data", br(hoje), "dd/mm/aaaa", expand=True)
    combinado = t.campo(p, "Valor combinado (opcional)", "", expand=True, prefix=ft.Text("R$ "))
    conta = _dropdown(p, "Entrou na conta", e.conta_id or _conta_padrao(con), opcoes_contas(con), expand=True)
    resumo = ft.Text("", size=13, color=p.texto)
    erro = _erro()
    calc = {"valor": 0}

    def atualizar(ev=None):
        try:
            esc, v, ren = em.calcular_antecipacao(con, emprestimo_id, _int(quantas.value, 0),
                                                  em.para_taxa(taxa.value), para_iso(data.value or ""))
            calc["valor"] = v
            resumo.value = (f"Parcelas {', '.join(str(x.numero) for x in esc)} somam {brl(v + ren)}. "
                            f"Recebendo hoje: {brl(v)}. Você deixa de ganhar {brl(ren)} de juros "
                            "(sai do Contratado e do patrimônio).")
            resumo.color = p.texto
        except ValueError as ex:
            resumo.value, resumo.color = str(ex), t.VERMELHO
        if _montado(resumo):
            resumo.update()
    for c in (quantas, taxa, data):
        c.on_blur = atualizar
    atualizar()

    def salvar(ev):
        try:
            em.antecipar(con, emprestimo_id, _int(quantas.value, 0), em.para_taxa(taxa.value),
                         para_iso(data.value or ""), int(conta.value) if conta.value else None,
                         _centavos_ou_none(combinado.value))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Antecipação registrada.")
        app.recarregar()

    _mostrar(app, f"Antecipar · {e.pessoa} · {e.codigo}", _coluna(
        ft.Row([quantas, taxa], spacing=12), ft.Row([data, combinado], spacing=12), conta, resumo, erro),
        "Receber antecipado", salvar, "FAST_FORWARD_ROUNDED", cor=t.VERDE)


# ---------------------------------------------------------------- prorrogar

def abrir_prorrogar(app, parcela_id: int) -> None:
    con, p = app.con, app.p
    pa = em.obter_parcela(con, parcela_id)
    e = em.obter(con, pa.emprestimo_id)
    nova = t.campo_data(p, "Novo vencimento", br(_um_mes(pa.vencimento)), "dd/mm/aaaa", expand=True, autofocus=True)
    juros = t.campo(p, "Juros da prorrogação (R$)", "", expand=True, prefix=ft.Text("R$ "))
    conta = _dropdown(p, "Juros entraram na conta", e.conta_id or _conta_padrao(con), opcoes_contas(con),
                      expand=True)
    modo = {"v": "agora"}
    explica = ft.Text("", size=12.5, color=p.texto_2)
    erro = _erro()
    textos = {"agora": "A pessoa paga os juros hoje: entram em Contratado, Recebido e no saldo do mês. "
                       "O valor da parcela fica igual, só muda a data.",
              "incorporar": "Os juros somam na parcela: entram em Contratado hoje e em Recebido quando ela pagar.",
              "sem": "Só muda a data, sem juros."}

    def calcular(ev=None):
        d = _iso_ou_none(nova.value)
        if d and d > pa.vencimento:
            juros.value = para_texto_campo(em.juros_prorrogacao(pa, e.taxa, d))
            juros.update() if _montado(juros) else None
    nova.on_blur = calcular
    calcular()

    def trocar(v):
        modo["v"] = v
        explica.value = textos[v]
        juros.visible = v != "sem"
        conta.visible = v == "agora"
        for c in (explica, juros, conta):
            c.update()
    pilulas, _, _ = _pilulas(p, [("agora", "Juros agora"), ("incorporar", "Juros na parcela"), ("sem", "Sem juros")],
                             "agora", trocar)
    explica.value = textos["agora"]

    def salvar(ev):
        try:
            em.prorrogar(con, parcela_id, para_iso(nova.value or ""), modo["v"], hoje_iso(),
                         int(conta.value) if conta.value else None, _centavos_ou_none(juros.value))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Prorrogação registrada.")
        app.recarregar()

    _mostrar(app, f"Prorrogar · {e.pessoa} · parcela {pa.numero}/{pa.total_parcelas}", _coluna(
        ft.Text(f"Vence {br(pa.vencimento)} · falta {brl(pa.saldo)}. Um mês = {em.taxa_texto(e.taxa)} redondo; "
                f"outros prazos = {em.taxa_texto(e.taxa)}/30 por dia.", size=13, color=p.texto_2),
        ft.Row([pilulas]), explica, ft.Row([nova, juros], spacing=12), conta, erro),
        "Prorrogar", salvar, "EVENT_REPEAT_ROUNDED")


# ---------------------------------------------------------------- renegociar

def abrir_renegociar(app, emprestimo_id: int) -> None:
    con, p = app.con, app.p
    e = em.obter(con, emprestimo_id)
    hoje = hoje_iso()
    saldo, atr, _cap = em.saldo_para_renegociar(con, emprestimo_id, hoje)
    data = t.campo_data(p, "Data da renegociação", br(hoje), "dd/mm/aaaa", expand=True)
    taxa = t.campo(p, "Taxa nova ao mês (%)", em.taxa_texto(e.taxa).rstrip("%"), expand=True)
    n = t.campo(p, "Nº de parcelas", "3", expand=True)
    primeiro = t.campo_data(p, "1º vencimento", br(_um_mes(hoje)), "dd/mm/aaaa", expand=True)
    combinada = t.campo(p, "Parcela combinada (opcional)", "", expand=True, prefix=ft.Text("R$ "))
    previa = ft.Text("", size=13, color=p.texto)
    erro = _erro()

    def dados():
        d = para_iso(data.value or "")
        s, a, _ = em.saldo_para_renegociar(con, emprestimo_id, d)
        v = em.vencimentos_sugeridos(para_iso(primeiro.value or ""), _int(n.value, 1))
        return d, s + a, v

    def atualizar(ev=None):
        try:
            d, base, v = dados()
            linhas = em.calcular(base, d, v, em.para_taxa(taxa.value), _centavos_ou_none(combinada.value))
            total = sum(x.valor for x in linhas)
            previa.value = (f"Base {brl(base)} → {len(linhas)}x de {brl(linhas[0].valor)} = {brl(total)}. "
                            f"Acréscimo {brl(total - base)}. Entram em Contratado hoje: atraso + acréscimo.")
            previa.color = p.texto
        except ValueError as ex:
            previa.value, previa.color = str(ex), t.VERMELHO
        if _montado(previa):
            previa.update()
    for c in (data, taxa, n, primeiro, combinada):
        c.on_blur = atualizar
    atualizar()

    def salvar(ev):
        try:
            d, _, v = dados()
            novo = em.renegociar(con, emprestimo_id, d, v, em.para_taxa(taxa.value), _centavos_ou_none(combinada.value))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        app.recarregar()
        mostrar_acordo(app, novo)

    _mostrar(app, f"Renegociar · {e.pessoa} · {e.codigo}", _coluna(
        ft.Text(f"Falta receber {brl(saldo)}" + (f" + {brl(atr)} de atraso até hoje" if atr else "") + ".",
                size=13, color=p.texto_2),
        ft.Row([data, taxa], spacing=12), ft.Row([n, primeiro], spacing=12), combinada,
        t.card(p, previa, padding=14, raio=18), erro), "Renegociar", salvar, "HANDSHAKE_ROUNDED")


# ---------------------------------------------------------------- perdoar, editar, linha do tempo

def abrir_perdoar(app, emprestimo_id: int) -> None:
    con, p = app.con, app.p
    e = em.obter(con, emprestimo_id)
    saldo = em.saldo_emprestimo(con, emprestimo_id)
    obs = t.campo(p, "Motivo (opcional)", "")

    def confirmar(ev):
        em.perdoar(con, emprestimo_id, hoje_iso(), obs.value or "")
        app.page.pop_dialog()
        t.aviso(app.page, "Saldo perdoado. Dá para desfazer pela linha do tempo.")
        app.recarregar()

    _mostrar(app, f"Perdoar o saldo de {e.pessoa}?", _coluna(
        ft.Text(f"{e.codigo}: falta receber {brl(saldo)}. Os juros que não vieram saem do Contratado e o saldo "
                "sai do patrimônio. Não mexe nas contas.", size=13, color=p.texto_2), obs),
        "Perdoar", confirmar, "VOLUNTEER_ACTIVISM_ROUNDED", cor=t.VERMELHO)


def abrir_editar(app, emprestimo_id: int) -> None:
    con, p = app.con, app.p
    e = em.obter(con, emprestimo_id)
    atraso = t.campo(p, "Juros de atraso ao mês (%)", em.taxa_texto(e.taxa_atraso).rstrip("%"), expand=True)
    conta = _dropdown(p, "Conta padrão para receber", e.conta_id, opcoes_contas(con), expand=True)
    obs = t.campo(p, "Observação", e.obs, multiline=True, min_lines=2)
    forma_ctl, ler_forma = _campos_forma(p, e.forma, e.cheque_titular, e.cheque_banco)
    erro = _erro()

    def salvar(ev):
        try:
            em.editar(con, emprestimo_id, em.para_taxa(atraso.value), obs.value or "",
                      int(conta.value) if conta.value else None, *ler_forma())
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        app.recarregar()

    _mostrar(app, f"Editar · {e.codigo}", _coluna(
        ft.Text("Para mudar o valor, use o lápis ao lado dele na lista. Para mudar a data, use Prorrogar.",
                size=12.5, color=p.texto_2), ft.Row([atraso, conta], spacing=12), forma_ctl, obs, erro),
        "Salvar", salvar)


def abrir_corrigir_valor(app, emprestimo_id: int, parcela_id: int | None = None) -> None:
    """Corrige o valor da parcela (só ela ou todas em aberto) e o valor emprestado, numa janela só."""
    con, p = app.con, app.p
    e = em.obter(con, emprestimo_id)
    abertas = em.parcelas(con, emprestimo_id, so_abertas=True)
    if not abertas:
        t.aviso(app.page, "Esse empréstimo não tem parcela em aberto para corrigir.", erro=True)
        return
    pa = next((x for x in abertas if x.id == parcela_id), abertas[0])
    varias = len(abertas) > 1
    parcela = t.campo(p, "Valor da parcela (R$)", para_texto_campo(pa.valor), expand=True, prefix=ft.Text("R$ "),
                      autofocus=True)
    emprestado = t.campo(p, "Valor que você emprestou (R$)", para_texto_campo(e.valor), expand=True,
                         prefix=ft.Text("R$ "), disabled=bool(e.origem_id))
    resumo = ft.Text("", size=13, weight=ft.FontWeight.W_600, color=p.texto)
    dica = ft.Text("", size=12.5, color=p.texto_2)
    erro = _erro()
    mexeu = {"parcela": False}
    recalculou = {"v": False}

    def valores(v: int) -> dict[int, int]:
        return {x.id: v for x in (abertas if modo["v"] == "todas" else [pa])}

    def atualizar(ev=None):
        v, emp = _centavos_ou_none(parcela.value), _centavos_ou_none(emprestado.value)
        if v and emp:
            novos = valores(v)
            receber = sum(novos.get(x.id, x.valor) - x.pago for x in abertas)
            juros = sum(novos.get(x.id, x.valor) - x.valor for x in abertas) - (emp - e.valor) \
                + sum(x.juros for x in em.parcelas(con, emprestimo_id))
            resumo.value = f"Falta receber: {brl(receber)} · juros do empréstimo: {brl(juros)}"
        else:
            resumo.value = "Digite os dois valores."
        dicas = []
        if recalculou["v"]:
            dicas.append(f"Recalculei a parcela pela taxa de {em.taxa_texto(e.taxa)}. Se combinou outro valor, é só "
                         "digitar por cima.")
        if emp and emp != e.valor and tem_saida:
            dicas.append("A saída na conta também será corrigida.")
        dica.value = " ".join(dicas)
        dica.visible = bool(dicas)
        if _montado(resumo):
            resumo.update()
            dica.update()

    def mudou_parcela(ev):
        mexeu["parcela"] = True
        recalculou["v"] = False
        atualizar()

    def mudou_emprestado(ev):
        emp = _centavos_ou_none(emprestado.value)
        nova = em.parcela_pela_regra(con, emprestimo_id, emp) if emp and not mexeu["parcela"] else None
        if nova:
            parcela.value = para_texto_campo(nova)
            parcela.update()
            recalculou["v"] = emp != e.valor
            if varias and modo["v"] != "todas":
                escolher("todas")     # já chama atualizar()
                return
        atualizar()

    pilulas, modo, escolher = _pilulas(
        p, [("parcela", f"Só a parcela {pa.numero}/{pa.total_parcelas}"), ("todas", f"Todas em aberto ({len(abertas)})")],
        "parcela" if parcela_id else "todas", atualizar)
    tem_saida = con.execute(
        "SELECT 1 FROM lancamentos WHERE origem = 'emprestimo' AND origem_id = (SELECT id FROM emprestimo_eventos "
        "WHERE emprestimo_id = ? AND tipo = 'criado')", (emprestimo_id,)).fetchone() is not None
    parcela.on_change = mudou_parcela
    emprestado.on_change = mudou_emprestado
    atualizar()

    def salvar(ev):
        try:
            em.corrigir_valor(con, emprestimo_id, valores(para_centavos(parcela.value or "")),
                              para_centavos(emprestado.value or ""))
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Valor corrigido. Dá para desfazer pela linha do tempo.")
        app.recarregar()

    _mostrar(app, f"Corrigir valor · {e.pessoa}", _coluna(
        ft.Text(f"{e.codigo} · vence {br(pa.vencimento)}" + (f" · já recebeu {brl(pa.pago)} dessa parcela"
                                                             if pa.pago else ""), size=13, color=p.texto_2),
        ft.Row([pilulas], visible=varias), ft.Row([parcela, emprestado], spacing=12), resumo, dica,
        ft.Text("Use para acertar um valor digitado errado. O atraso é somado à parte, sozinho.", size=12,
                color=p.texto_2), erro), "Salvar", salvar)


def abrir_trocar_pessoa(app, pessoa_id: int, emprestimo_id: int | None = None) -> None:
    """Liga empréstimos à pessoa que deve de verdade (o cheque pode estar no nome de outra).
    Com emprestimo_id, só ele vem marcado; sem, vêm todos os da pessoa."""
    con, p = app.con, app.p
    atual = ps.nomes(con)[pessoa_id]
    emps = em.listar(con, pessoa_id)
    pessoa = _dropdown(p, "Quem está devendo (escolha ou digite um nome novo)", None,
                       [x for x in opcoes_pessoas(con) if x[0] != pessoa_id], editable=True, expand=True)
    # "Antonio (Adamo)" -> "Antonio": a anotação entre parênteses não faz parte do nome no cheque
    titular = t.campo(p, "Nome que está no cheque", re.sub(r"\s*\([^)]*\)\s*$", "", atual),
                      "deixe vazio se não for cheque", expand=True)
    bloco_titular = ft.Column([ft.Row([titular]), ft.Text(
        "Vale para os empréstimos sem forma informada. Se não for cheque, apague o nome.", size=12,
        color=p.texto_2)], spacing=4)
    caixas: dict[int, ft.Checkbox] = {}
    erro = _erro()

    def mudou(ev=None):
        bloco_titular.visible = any(caixas[e.id].value and not e.forma for e in emps)
        if _montado(bloco_titular):
            bloco_titular.update()

    linhas = []
    for e in emps:
        caixas[e.id] = ft.Checkbox(value=emprestimo_id in (None, e.id), active_color=t.AZUL, on_change=mudou)
        saldo = em.saldo_emprestimo(con, e.id)
        linhas.append(ft.Row([caixas[e.id], ft.Column([
            ft.Text(f"{e.codigo} · {f'falta {brl(saldo)}' if saldo else 'encerrado'}", size=13,
                    weight=ft.FontWeight.W_700, color=p.texto),
            ft.Text(f"{brl(e.valor)} em {br(e.data)} · {e.forma_texto or 'forma não informada'}", size=12,
                    color=p.texto_2)], spacing=0, expand=True)], spacing=6))
    mudou()

    def salvar(ev):
        try:
            ids = [i for i, c in caixas.items() if c.value]
            if not ids:
                raise ValueError("Marque pelo menos um empréstimo.")
            novo = _pessoa_escolhida(con, pessoa)
            n = em.trocar_pessoa(con, ids, novo, titular.value or "")
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, f"{n} empréstimo(s) agora no nome de {ps.nomes(con)[novo]}.")
        app.recarregar()

    _mostrar(app, "Ligar a outra pessoa", _coluna(
        ft.Text(f"Hoje no nome de {atual}. Escolha quem pegou o dinheiro com você. Valores e datas não mudam.",
                size=13, color=p.texto_2),
        pessoa, bloco_titular,
        ft.Column(linhas, spacing=6, scroll=ft.ScrollMode.AUTO, height=min(240, 48 * len(linhas))), erro),
        "Ligar", salvar, "LINK_ROUNDED")


ICONES_EVENTO = {"criado": ("HANDSHAKE_ROUNDED", "#a855f7"), "recebimento": ("CALL_RECEIVED_ROUNDED", t.VERDE),
                 "antecipacao": ("FAST_FORWARD_ROUNDED", t.VERDE), "prorrogacao": ("EVENT_REPEAT_ROUNDED", t.AMARELO),
                 "renegociacao": ("SYNC_ROUNDED", t.AZUL), "perdao": ("VOLUNTEER_ACTIVISM_ROUNDED", t.VERMELHO),
                 "pessoa": ("LINK_ROUNDED", t.AZUL), "correcao": ("EDIT_ROUNDED", t.AZUL)}


def abrir_detalhe(app, emprestimo_id: int) -> None:
    """Cronograma + linha do tempo, com desfazer a última ação."""
    con, p = app.con, app.p
    e = em.obter(con, emprestimo_id)
    hoje = hoje_iso()
    linhas = []
    for pa in em.parcelas(con, emprestimo_id):
        sit = em.situacao_parcela(pa, hoje)
        cor = {"Paga": t.VERDE, "Antecipada": t.VERDE, "Atrasada": t.VERMELHO, "Vence hoje": t.AMARELO,
               "Parcial": t.AMARELO}.get(sit, "#64748b")
        linhas.append(ft.Row([
            ft.Text(f"{pa.numero}/{pa.total_parcelas}", size=12.5, color=p.texto_2, width=44),
            ft.Text(br(pa.vencimento), size=13, color=p.texto, width=96),
            ft.Text(brl(pa.valor), size=13, weight=ft.FontWeight.W_700, color=p.texto, width=100,
                    text_align=ft.TextAlign.RIGHT),
            ft.Text(f"juros {brl(pa.juros)}", size=11.5, color=p.texto_2, width=110, text_align=ft.TextAlign.RIGHT),
            ft.Container(t.pilula(sit, cor, tamanho=10.5), width=110, alignment=ft.Alignment.CENTER_RIGHT)],
            spacing=8))
    tempo = []
    for ev in em.eventos(con, emprestimo_id):
        nome_icone, cor = ICONES_EVENTO.get(ev["tipo"], ("HISTORY_ROUNDED", "#64748b"))
        tempo.append(ft.Row([
            t.selo_icone(nome_icone, "#64748b" if ev["desfeito"] else cor, 28, 9),
            ft.Column([ft.Text(ev["descricao"], size=12.5, color=p.texto_3 if ev["desfeito"] else p.texto,
                               weight=ft.FontWeight.W_600),
                       ft.Text(br(ev["criado_em"][:10] if ev["tipo"] == "correcao" else ev["data"]) + (" · desfeito" if ev["desfeito"] else ""), size=11,
                               color=p.texto_2)], spacing=0, expand=True)], spacing=10))
    ultimo = em.ultimo_evento(con, emprestimo_id)

    def desfazer(ev):
        try:
            desc = em.desfazer_ultimo(con, emprestimo_id)
        except ValueError as ex:
            t.aviso(app.page, str(ex), erro=True)
            return
        app.page.pop_dialog()
        t.aviso(app.page, f"Desfeito: {desc}")
        app.recarregar()

    acoes = [ft.TextButton("Fechar", on_click=lambda ev: app.page.pop_dialog()),
             t.botao_secundario(p, "Copiar cronograma", lambda ev: copiar(app, em.texto_acordo(con, emprestimo_id, marcar_novo=False)),
                                "CONTENT_COPY_ROUNDED")]
    if e.situacao == "ativo":
        def corrigir(ev):
            app.page.pop_dialog()
            abrir_corrigir_valor(app, emprestimo_id)
        acoes.insert(1, t.botao_secundario(p, "Corrigir valor", corrigir, "EDIT_ROUNDED"))
    if ultimo:
        acoes.insert(1, t.botao_secundario(p, "Desfazer última ação", desfazer, "UNDO_ROUNDED"))
    situacao = {"ativo": "Em aberto", "quitado": "Quitado", "renegociado": "Renegociado",
                "perdoado": "Perdoado"}[e.situacao]
    app.page.show_dialog(t.dialogo(p, f"{e.codigo} · {e.pessoa}", ft.Column([
        ft.Text(f"{situacao} · emprestou {brl(e.valor)} em {br(e.data)} a {em.taxa_texto(e.taxa)} ao mês · "
                f"atraso {em.taxa_texto(e.taxa_atraso)} · falta {brl(em.saldo_emprestimo(con, emprestimo_id))}"
                + f"\nForma: {e.forma_texto or 'não informada (preencha em Editar)'}"
                + (f"\n{e.obs}" if e.obs else ""), size=13, color=p.texto_2),
        ft.Text("Parcelas", size=14, weight=ft.FontWeight.W_800, color=p.texto),
        ft.Column(linhas, spacing=4),
        ft.Text("Linha do tempo", size=14, weight=ft.FontWeight.W_800, color=p.texto),
        ft.Column(tempo, spacing=8)], spacing=12, scroll=ft.ScrollMode.AUTO,
        height=min(480, 150 + 30 * len(linhas) + 46 * len(tempo))), acoes, largura=600))
