"""Janelas dos módulos Dívidas e Patrimônio: cadastro, pagar, amortizar, corrigir saldo, histórico, bens e meta."""

import flet as ft

from lastro import dividas as dv
from lastro import patrimonio as pt
from lastro.datas import br, hoje_iso, mes_extenso, para_iso
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import tema as t
from lastro.ui.formularios import _dropdown, _pilulas, opcoes_contas
from lastro.ui.formularios_cartao import _coluna, _erro, _falhou, _mostrar
from lastro.ui.formularios_emprestimo import _centavos_ou_none, _conta_padrao, _iso_ou_none, _montado

LARANJA = "#f97316"


def _int(texto, padrao: int = 0) -> int:
    try:
        return int((texto or "").strip())
    except ValueError:
        return padrao


def _taxa_campo(d: dv.Divida | None) -> str:
    if not d or not d.taxa:
        return ""
    return f"{d.taxa / dv.MILHAO * 100:.4f}".rstrip("0").rstrip(".").replace(".", ",")


# ---------------------------------------------------------------- cadastro

def abrir_divida(app, divida_id: int | None = None) -> None:
    con, p = app.con, app.p
    d = dv.obter(con, divida_id) if divida_id else None
    tem_mov = bool(d and dv.movimentos(con, d.id))
    nome = t.campo(p, "Nome (ex.: Financiamento da casa)", d.nome if d else "", expand=True, autofocus=not d)
    credor = t.campo(p, "Credor (banco ou pessoa)", d.credor if d else "", expand=True)
    original = t.campo(p, "Valor financiado original", para_texto_campo(d.valor_original) if d and d.valor_original
                       else "", expand=True, prefix=ft.Text("R$ "))
    saldo = t.campo(p, "Saldo devedor hoje", para_texto_campo(d.saldo_inicial) if d else "", expand=True,
                    prefix=ft.Text("R$ "), disabled=tem_mov)
    data_saldo = t.campo_data(p, "Data desse saldo", br(d.data_saldo) if d else br(hoje_iso()), "dd/mm/aaaa",
                         expand=True, disabled=tem_mov)
    taxa = t.campo(p, "Taxa de juros (%)", _taxa_campo(d), "ex.: 0,9", expand=True)
    pil_taxa, est_taxa, _ = _pilulas(p, [("mes", "ao mês"), ("ano", "ao ano")], "mes", lambda v: atualizar())
    totais = t.campo(p, "Parcelas no total", str(d.parcelas_totais) if d and d.parcelas_totais else "", expand=True)
    pagas = t.campo(p, "Já pagas antes do app", str(d.parcelas_pagas) if d and d.parcelas_pagas else "", expand=True)
    parcela = t.campo(p, "Valor da parcela", para_texto_campo(d.valor_parcela) if d and d.valor_parcela else "",
                      expand=True, prefix=ft.Text("R$ "))
    dia = t.campo(p, "Dia do vencimento", str(d.dia) if d else "10", width=150)
    encargos = t.campo(p, "Seguros e taxas da parcela", para_texto_campo(d.encargos) if d and d.encargos else "",
                       "não abatem a dívida", expand=True, prefix=ft.Text("R$ "))
    carta = t.campo(p, "Valor da carta", para_texto_campo(d.carta) if d and d.carta else "", expand=True,
                    prefix=ft.Text("R$ "))
    ja_pago = t.campo(p, "Quanto já pagou", para_texto_campo(d.ja_pago) if d and d.ja_pago else "", expand=True,
                      prefix=ft.Text("R$ "))
    contemplado = ft.Switch(label="Já fui contemplado (o bem entra no patrimônio)", value=bool(d and d.contemplado),
                            active_color=t.AZUL)
    pil_sis, est_sis, _ = _pilulas(p, [("price", "Price (parcela igual)"), ("sac", "SAC (parcela cai)")],
                                   d.sistema if d else "price", lambda v: atualizar())
    balanco = ft.Switch(label="Entra no balanço do mês", value=d.entra_balanco if d else True, active_color=t.AZUL)
    conta = _dropdown(p, "Paga pela conta", d.conta_id if d and d.conta_id else _conta_padrao(con),
                      opcoes_contas(con), expand=True)
    obs = t.campo(p, "Observação (opcional)", d.obs if d else "")
    previa = ft.Text("", size=13, color=p.texto)
    dica = ft.Text("", size=12.5, color=p.texto_2)
    erro = _erro()

    def ler_taxa() -> int:
        return dv.para_taxa(taxa.value or "0", anual=est_taxa["v"] == "ano")

    def montar_divida() -> dv.Divida:
        tipo = est_tipo["v"]
        nova = dv.Divida(
            d.id if d else None, nome.value or "", tipo,
            para_centavos(saldo.value) if (saldo.value or "").strip() else 0,
            para_iso(data_saldo.value or ""), (credor.value or "").strip(), est_sis["v"],
            _centavos_ou_none(original.value) or 0, d.data_inicio if d else None, ler_taxa(),
            _int(totais.value), _int(pagas.value), _centavos_ou_none(parcela.value) or 0, _int(dia.value, 10),
            _centavos_ou_none(encargos.value) or 0, bool(balanco.value), int(conta.value) if conta.value else None,
            _centavos_ou_none(carta.value) or 0, _centavos_ou_none(ja_pago.value) or 0, bool(contemplado.value),
            d.ativa if d else True, obs.value or "")
        if tipo == "financiamento" or tipo == "emprestimo":
            nova.valor_parcela = 0
        if tipo == "consorcio":
            nova.taxa, nova.encargos = 0, 0
        if tipo == "familia":
            nova.parcelas_totais = nova.parcelas_pagas = 0
        return nova

    def atualizar(ev=None):
        tipo = est_tipo["v"]
        fin = tipo in ("financiamento", "emprestimo")
        cons = tipo == "consorcio"
        fam = tipo == "familia"
        original.visible = tipo == "financiamento"
        linha_sis.visible = fin
        encargos.visible = fin or tipo == "outro"
        linha_taxa.visible = not cons
        parcela.visible = not fin
        parcela.label = "Quanto costuma pagar (opcional)" if fam else "Valor da parcela"
        linha_parc.visible = not fam
        linha_cons.visible = cons
        contemplado.visible = cons
        saldo.visible = data_saldo.visible = not cons
        balanco.visible = not fam
        if fam:
            dica.value = ("Família: você paga quando pode. Os juros correm por dia sobre o saldo e cada pagamento "
                          "abate primeiro os juros. Esses pagamentos saem da conta, mas não entram no balanço do mês.")
        elif cons:
            dica.value = "Consórcio não tem juros: o saldo é o que falta pagar. O que você já pagou entra no patrimônio."
        else:
            dica.value = ("Informe o saldo devedor do extrato. O app calcula a parcela pela tabela; compare com "
                          "o boleto. Se não bater, depois é só usar \"Corrigir saldo\".")
        try:
            nova = montar_divida()
            if fin and nova.saldo_inicial and nova.parcelas_totais - nova.parcelas_pagas > 0:
                n = nova.parcelas_totais - nova.parcelas_pagas
                pa = dv._parcela_tabela(nova.saldo_inicial, nova.taxa / dv.MILHAO, n, nova.sistema, nova.encargos)
                previa.value = (f"Parcela calculada: {brl(pa.valor)} = juros {brl(pa.juros)} + amortização "
                                f"{brl(pa.amortizacao)}" + (f" + seguros {brl(pa.encargos)}" if pa.encargos else "")
                                + f" · faltam {n} parcelas · {dv.taxa_texto(nova.taxa)}")
            elif cons and nova.valor_parcela and nova.parcelas_totais:
                falta = max(0, nova.parcelas_totais - nova.parcelas_pagas)
                previa.value = f"Faltam {falta} parcelas de {brl(nova.valor_parcela)} = {brl(falta * nova.valor_parcela)}"
            elif fam and nova.saldo_inicial and nova.taxa:
                previa.value = (f"Juros por mês hoje: cerca de {brl(round(nova.saldo_inicial * nova.taxa / dv.MILHAO))}"
                                f" ({dv.taxa_texto(nova.taxa)})")
            else:
                previa.value = ""
            previa.color = p.texto
        except ValueError as ex:
            previa.value, previa.color = str(ex), t.VERMELHO
        if _montado(previa):
            corpo.update()

    pil_tipo, est_tipo, _ = _pilulas(p, [("financiamento", "Financiamento"), ("consorcio", "Consórcio"),
                                         ("familia", "Família"), ("emprestimo", "Empréstimo"), ("outro", "Outra")],
                                     d.tipo if d else "financiamento", lambda v: atualizar())
    linha_taxa = ft.Row([taxa, pil_taxa], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    linha_sis = ft.Row([pil_sis])
    linha_parc = ft.Row([totais, pagas], spacing=12)
    linha_cons = ft.Row([carta, ja_pago], spacing=12)
    for c in (saldo, taxa, totais, pagas, parcela, encargos, original):
        c.on_blur = atualizar
    corpo = _coluna(
        ft.Row([pil_tipo]), dica, ft.Row([nome, credor], spacing=12), original, ft.Row([saldo, data_saldo], spacing=12),
        linha_taxa, linha_sis, linha_parc, linha_cons, ft.Row([parcela, encargos], spacing=12),
        ft.Row([dia, conta], spacing=12), contemplado, balanco, obs, previa, erro)
    if tem_mov:
        corpo.controls.insert(2, ft.Text("O saldo já tem pagamentos: para mudar, use \"Corrigir saldo\".",
                                         size=12, color=p.texto_2))
    atualizar()

    def salvar(ev):
        try:
            nova = montar_divida()
            dv.salvar(con, nova)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Dívida salva.")
        app.recarregar()

    _mostrar(app, "Editar dívida" if d else "Nova dívida",
             ft.Column([corpo], scroll=ft.ScrollMode.AUTO, height=560), "Salvar", salvar, "SAVE_ROUNDED", largura=620)


# ---------------------------------------------------------------- pagar

def abrir_pagar(app, divida_id: int) -> None:
    con, p = app.con, app.p
    d = dv.obter(con, divida_id)
    hoje = hoje_iso()
    prox = dv.proxima_parcela(con, d, hoje)
    valor = t.campo(p, "Valor pago (R$)", para_texto_campo(prox.valor) if prox.valor else "", expand=True,
                    prefix=ft.Text("R$ "), autofocus=True)
    data = t.campo_data(p, "Data", br(hoje), "dd/mm/aaaa", expand=True)
    conta = _dropdown(p, "Saiu da conta", d.conta_id or _conta_padrao(con), opcoes_contas(con), expand=True)
    obs = t.campo(p, "Observação (opcional)", "")
    resumo = ft.Text("", size=12.5, color=p.texto_2)
    erro = _erro()
    s = dv.saldo(con, d)

    def atualizar(ev=None):
        dt = _iso_ou_none(data.value) or hoje
        v = _centavos_ou_none(valor.value) or 0
        if d.tipo == "familia":
            j = dv.juros_familia(con, d, dt)
            enc = 0
        elif d.tipo == "consorcio":
            j, enc = 0, 0
        else:
            j, enc = round(s * d.taxa / dv.MILHAO), d.encargos
        j, enc = min(v, j), min(max(0, v - j), enc)
        amort = min(s, max(0, v - j - enc))
        partes = [f"Juros {brl(j)}"] if d.tipo != "consorcio" else []
        if enc:
            partes.append(f"seguros/taxas {brl(enc)}")
        partes.append(f"abate da dívida {brl(amort)}")
        partes.append(f"saldo fica {brl(s - amort)}")
        resumo.value = " · ".join(partes) + (
            "\nNão entra no balanço do mês (só sai da conta)." if not d.entra_balanco else "")
        if _montado(resumo):
            resumo.update()
    valor.on_change = atualizar
    data.on_blur = atualizar
    atualizar()

    def salvar(ev):
        try:
            dv.pagar(con, divida_id, para_centavos(valor.value or ""), para_iso(data.value or ""),
                     int(conta.value) if conta.value else None, obs.value or "")
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Pagamento registrado.")
        app.recarregar()

    if d.tipo == "familia":
        cab = f"Saldo {brl(s)} · juros que já correram: {brl(dv.juros_familia(con, d, hoje))}"
    else:
        cab = (f"Parcela {dv.parcelas_pagas_total(con, d) + 1}" + (f" de {d.parcelas_totais}" if d.parcelas_totais
                                                                   else "") + f" · saldo {brl(s)}")
    _mostrar(app, f"Pagar · {d.nome}", _coluna(ft.Text(cab, size=13, color=p.texto_2),
                                               ft.Row([valor, data], spacing=12), conta, obs, resumo, erro),
             "Pagar", salvar, "CHECK_ROUNDED", cor=t.VERDE)


# ---------------------------------------------------------------- amortização extra

def abrir_amortizar(app, divida_id: int, valor_inicial: int | None = None, modo_inicial: str = "prazo") -> None:
    con, p = app.con, app.p
    d = dv.obter(con, divida_id)
    valor = t.campo(p, "Valor extra (R$)", para_texto_campo(valor_inicial) if valor_inicial else "", expand=True,
                    prefix=ft.Text("R$ "), autofocus=True)
    data = t.campo_data(p, "Data", br(hoje_iso()), "dd/mm/aaaa", expand=True)
    conta = _dropdown(p, "Saiu da conta", d.conta_id or _conta_padrao(con), opcoes_contas(con), expand=True)
    resumo = ft.Text("", size=13, color=p.texto)
    erro = _erro()
    pil, est, _ = _pilulas(p, [("prazo", "Diminuir o prazo"), ("parcela", "Diminuir a parcela")], modo_inicial,
                           lambda v: atualizar())

    def atualizar(ev=None):
        v = _centavos_ou_none(valor.value) or 0
        if not v:
            resumo.value = "Digite um valor para ver quanto você economiza."
        else:
            sim = dv.simular_extra(con, d, v, est["v"])
            resumo.value = _texto_simulacao(sim)
        if _montado(resumo):
            resumo.update()
    valor.on_blur = atualizar
    valor.on_submit = atualizar
    atualizar()

    def salvar(ev):
        try:
            dv.amortizar(con, divida_id, para_centavos(valor.value or ""), para_iso(data.value or ""),
                         int(conta.value) if conta.value else None, est["v"])
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Amortização registrada.")
        app.recarregar()

    itens = [ft.Text(f"Saldo hoje {brl(dv.saldo(con, d))}. Todo o valor abate a dívida (sem juros).", size=13,
                     color=p.texto_2)]
    if d.calculada:
        itens.append(ft.Row([pil]))
    _mostrar(app, f"Amortização extra · {d.nome}", _coluna(*itens, ft.Row([valor, data], spacing=12), conta,
                                                          resumo, erro), "Registrar", salvar, "SAVINGS_ROUNDED",
             cor=t.VERDE)


def _texto_simulacao(sim: dv.Simulacao) -> str:
    if not sim.quitacao_antes:
        return "Sem projeção para esta dívida (falta taxa, parcela ou prazo)."
    partes = []
    if sim.quitacao_depois != sim.quitacao_antes and sim.quitacao_depois:
        partes.append(f"Termina em {mes_extenso(sim.quitacao_depois)} em vez de {mes_extenso(sim.quitacao_antes)}")
    if sim.parcela_depois != sim.parcela_antes:
        partes.append(f"parcela cai de {brl(sim.parcela_antes)} para {brl(sim.parcela_depois)}")
    partes.append(f"você deixa de pagar {brl(max(0, sim.economia))} de juros")
    return ". ".join(x[0].upper() + x[1:] for x in [" · ".join(partes)]) + "."


# ---------------------------------------------------------------- corrigir saldo

def abrir_corrigir(app, divida_id: int) -> None:
    con, p = app.con, app.p
    d = dv.obter(con, divida_id)
    novo = t.campo(p, "Saldo devedor do extrato (R$)", para_texto_campo(dv.saldo(con, d)), expand=True,
                   prefix=ft.Text("R$ "), autofocus=True)
    data = t.campo_data(p, "Data do extrato", br(hoje_iso()), "dd/mm/aaaa", expand=True)
    restantes = t.campo(p, "Parcelas que faltam (opcional)", str(dv.parcelas_restantes(con, d) or ""), expand=True,
                        visible=bool(d.parcelas_totais))
    erro = _erro()

    def salvar(ev):
        try:
            dv.corrigir_saldo(con, divida_id, para_centavos(novo.value or ""), para_iso(data.value or ""),
                              _int(restantes.value, -1) if (restantes.value or "").strip() else None)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Saldo corrigido pelo extrato.")
        app.recarregar()

    _mostrar(app, f"Corrigir saldo · {d.nome}", _coluna(
        ft.Text("Use quando o saldo do banco for diferente do calculado (correção pela TR, arredondamentos). "
                "Não mexe nas suas contas: só passa a valer o número do banco.", size=13, color=p.texto_2),
        ft.Row([novo, data], spacing=12), restantes, erro), "Corrigir", salvar, "TUNE_ROUNDED")


# ---------------------------------------------------------------- histórico

def abrir_historico(app, divida_id: int) -> None:
    con, p = app.con, app.p
    d = dv.obter(con, divida_id)
    nomes = {"pagamento": ("Pagamento", "CHECK_CIRCLE_ROUNDED", t.VERDE),
             "extra": ("Amortização extra", "SAVINGS_ROUNDED", t.AZUL),
             "correcao": ("Saldo corrigido pelo extrato", "TUNE_ROUNDED", "#64748b")}
    linhas = []
    for m in reversed(dv.movimentos(con, divida_id)):
        rot, icone, cor = nomes.get(m["tipo"], (m["tipo"], "HISTORY_ROUNDED", "#64748b"))
        det = []
        if m["tipo"] != "correcao":
            det.append(f"pagou {brl(m['valor'])}")
        if m["juros"]:
            det.append(f"juros {brl(m['juros'])}")
        if m["encargos"]:
            det.append(f"seguros {brl(m['encargos'])}")
        if m["amortizacao"]:
            det.append(f"abateu {brl(m['amortizacao'])}")
        det.append(f"saldo {brl(m['saldo'])}")
        linhas.append(ft.Row([
            t.selo_icone(icone, cor, 28, 9),
            ft.Column([ft.Text(f"{rot} · {br(m['data'])}", size=13, weight=ft.FontWeight.W_700, color=p.texto),
                       ft.Text(" · ".join(det), size=12, color=p.texto_2)], spacing=0, expand=True)], spacing=10))
    if not linhas:
        linhas.append(ft.Text("Nenhum pagamento ainda.", size=13, color=p.texto_2))

    def desfazer(ev):
        try:
            dv.desfazer_ultimo(con, divida_id)
        except ValueError as ex:
            t.aviso(app.page, str(ex), erro=True)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Última ação desfeita.")
        app.recarregar()

    acoes = [ft.TextButton("Fechar", on_click=lambda ev: app.page.pop_dialog())]
    if dv.movimentos(con, divida_id):
        acoes.insert(0, t.botao_secundario(p, "Desfazer a última", desfazer, "UNDO_ROUNDED"))
    q, juros_rest = dv.quitacao(con, d)
    cab = f"{dv.TIPOS[d.tipo]}" + (f" · {d.credor}" if d.credor else "") + f" · saldo {brl(dv.saldo(con, d))}"
    if d.taxa:
        cab += f" · {dv.taxa_texto(d.taxa)}"
    if q:
        cab += f"\nTermina em {mes_extenso(q)} · ainda vai pagar {brl(juros_rest)} de juros"
    app.page.show_dialog(t.dialogo(p, f"Histórico · {d.nome}", ft.Column(
        [ft.Text(cab, size=13, color=p.texto_2)] + linhas, spacing=10, scroll=ft.ScrollMode.AUTO,
        height=min(460, 90 + 50 * len(linhas))), acoes, largura=560))


# ---------------------------------------------------------------- bens e meta (Patrimônio)

def abrir_bem(app, bem_id: int | None = None) -> None:
    con, p = app.con, app.p
    b = pt.obter_bem(con, bem_id) if bem_id else None
    nome = t.campo(p, "Nome (ex.: Apartamento, Carro, FGTS)", b.nome if b else "", expand=True, autofocus=not b)
    valor = t.campo(p, "Valor (R$)", para_texto_campo(b.valor) if b else "", expand=True, prefix=ft.Text("R$ "))
    data = t.campo_data(p, "Data da avaliação", br(b.data_avaliacao) if b else br(hoje_iso()), "dd/mm/aaaa", expand=True)
    dep = t.campo(p, "Perde por ano (%)", f"{b.depreciacao / 100:g}".replace(".", ",") if b and b.depreciacao else "",
                  "ex.: 10", expand=True)
    ligadas = [(x.id, x.nome) for x in dv.listar(con) if x.tipo in ("financiamento", "consorcio", "emprestimo", "outro")]
    divida = _dropdown(p, "Dívida ligada a este bem (opcional)", b.divida_id if b else None,
                       [(0, "Nenhuma")] + ligadas, expand=True)
    obs = t.campo(p, "Observação (opcional)", b.obs if b else "")
    erro = _erro()

    def mudou_tipo(v):
        if not (dep.value or "").strip() and v in pt.DEPRECIACAO_PADRAO:
            dep.value = f"{pt.DEPRECIACAO_PADRAO[v] / 100:g}"
            dep.update()
    pil, est, _ = _pilulas(p, list(pt.TIPOS_BEM.items()), b.tipo if b else "imovel", mudou_tipo)

    def salvar(ev):
        try:
            txt = (dep.value or "0").replace(",", ".").replace("%", "").strip() or "0"
            novo = pt.Bem(b.id if b else None, nome.value or "", est["v"], para_centavos(valor.value or ""),
                          para_iso(data.value or ""), round(float(txt) * 100),
                          int(divida.value) if divida.value and divida.value != "0" else None,
                          True, obs.value or "")
            pt.salvar_bem(con, novo)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Bem salvo.")
        app.recarregar()

    itens = [ft.Container(pil, alignment=ft.Alignment.CENTER_LEFT),
             ft.Text("Veículos perdem valor com o tempo: informe quanto por ano e o app desconta sozinho. "
                     "FGTS e investimentos: atualize o valor quando quiser.", size=12.5, color=p.texto_2),
             nome, ft.Row([valor, data], spacing=12), ft.Row([dep, divida], spacing=12), obs, erro]
    acoes = [ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog()),
             t.botao_primario("Salvar", salvar, "SAVE_ROUNDED")]
    if b:
        def excluir(ev):
            pt.excluir_bem(con, b.id)
            app.page.pop_dialog()
            t.aviso(app.page, "Bem excluído.")
            app.recarregar()
        acoes.insert(0, ft.TextButton("Excluir", on_click=excluir, style=ft.ButtonStyle(color=t.VERMELHO)))
    app.page.show_dialog(t.dialogo(p, "Editar bem" if b else "Novo bem", ft.Column(
        [ft.Row([pil], scroll=ft.ScrollMode.AUTO)] + itens[1:], spacing=12, tight=True,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH), acoes, largura=640))


def abrir_meta(app) -> None:
    con, p = app.con, app.p
    atual = pt.meta(con)
    valor = t.campo(p, "Meta de patrimônio (R$)", para_texto_campo(atual) if atual else "", prefix=ft.Text("R$ "),
                    autofocus=True)
    erro = _erro()

    def salvar(ev):
        try:
            pt.gravar_meta(con, para_centavos(valor.value) if (valor.value or "").strip() else 0)
        except ValueError as ex:
            _falhou(erro, ex)
            return
        app.page.pop_dialog()
        t.aviso(app.page, "Meta salva.")
        app.recarregar()

    _mostrar(app, "Meta de patrimônio", _coluna(
        ft.Text("Quanto você quer ter de patrimônio líquido (tudo o que tem menos tudo o que deve)? "
                "Deixe vazio para tirar a meta.", size=13, color=p.texto_2), valor, erro),
        "Salvar", salvar, "FLAG_ROUNDED", largura=460)
