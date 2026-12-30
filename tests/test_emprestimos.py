import pytest

from lastro import contas, lancamentos as lanc
from lastro import emprestimos as em
from lastro import pessoas as ps


@pytest.fixture
def conta(con):
    return contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 500000, "2026-12-01"))


@pytest.fixture
def bia(con):
    return ps.criar_rapido(con, "Bia")


def test_regras_do_calculo():
    # exemplos do Felipe: R$ 1.000 a 5% em 10/12/2026
    um_mes = em.calcular(100000, "2026-12-10", ["2027-01-10"], 500)
    assert [x.valor for x in um_mes] == [105000]                      # 1 mês = 5% redondo
    dois_meses = em.calcular(100000, "2026-12-10", ["2027-02-10"], 500)
    assert [x.valor for x in dois_meses] == [111600]                  # tabela de cheque
    tres = em.calcular(100000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500)
    assert [x.valor for x in tres] == [37200] * 3
    assert sum(x.capital for x in tres) == 100000 and sum(x.juros for x in tres) == 11600
    combinada = em.calcular(100000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500, 38000)
    assert sum(x.juros for x in combinada) == 14000
    with pytest.raises(ValueError):
        em.calcular(100000, "2026-12-10", ["2026-12-01"], 500)
    assert em.vencimentos_sugeridos("2027-01-31", 3) == ["2027-01-31", "2027-02-28", "2027-03-31"]
    assert em.para_taxa("5,5%") == 550 and em.taxa_texto(550) == "5,5%"


def test_criar_receber_em_dia_e_numeros(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500, conta)
    e = em.obter(con, eid)
    assert e.codigo == "EMP-2026-001"
    assert contas.saldo(con, conta) == 400000                    # saiu da conta
    assert em.juros_contratados(con, "2026-12") == 11600
    assert em.carteira(con) == 111600
    p1 = em.parcelas(con, eid)[0]
    em.receber(con, p1.id, 37200, "2027-01-10", conta)
    assert em.juros_recebidos(con, "2027-01") == p1.juros
    assert em.recebido_no_mes(con, "2027-01") == 37200
    assert em.carteira(con) == 74400
    assert contas.saldo(con, conta) == 437200
    # só os juros entram no balanço do mês
    t = lanc.totais(lanc.itens_do_mes(con, "2027-01"))
    assert t.receitas_efetivadas == p1.juros
    assert em.pontualidade(con, bia).em_dia == 1


def test_atraso_parcial_e_a_mais(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)   # 1.050 em 10/01
    p = em.parcelas(con, eid)[0]
    # 10 dias de atraso: 1.050 × 5%/30 × 10 = 17,50 -> devido arredonda para 1.068
    assert em.devido(con, p.id, "2027-01-20") == 106800
    em.receber(con, p.id, 50000, "2027-01-20", conta)                 # parcial
    p = em.parcelas(con, eid)[0]
    assert p.saldo == 106800 - 50000 and p.desde == "2027-01-20"
    assert em.juros_contratados(con, "2027-01") == 1800               # o atraso vira contratado no recebimento
    # o atraso volta a correr só sobre o saldo, a partir do pagamento
    assert em.devido(con, p.id, "2027-01-30") == em.para_cima_real(56800 + 56800 * 5 * 10 / 3000)
    devido = em.devido(con, p.id, "2027-01-30")
    em.receber(con, p.id, devido + 1000, "2027-01-30", conta)          # pagou 10 a mais = juros extra
    e = em.obter(con, eid)
    assert e.situacao == "quitado"
    assert em.carteira(con) == 0
    total_recebido = 50000 + devido + 1000
    assert em.juros_recebidos(con, "2027-01") == total_recebido - 100000
    assert em.juros_contratados(con, "2026-12", "2027-01") == total_recebido - 100000


def test_antecipar_prorrogar_perdoar_e_desfazer(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500, conta)
    ps_ = em.parcelas(con, eid)
    # prorroga a 1ª um mês com juros agora: 5% de 372 = 18,60 -> 19
    em.prorrogar(con, ps_[0].id, "2027-02-10", "agora", "2027-01-10", conta)
    assert em.juros_recebidos(con, "2027-01") == 1900 and em.juros_contratados(con, "2027-01") == 1900
    assert em.parcelas(con, eid)[0].vencimento == "2027-02-10"
    # desfazer volta tudo, inclusive o dinheiro na conta
    em.desfazer_ultimo(con, eid)
    assert em.juros_recebidos(con, "2027-01") == 0 and em.parcelas(con, eid)[0].vencimento == "2027-01-10"
    assert contas.saldo(con, conta) == 400000
    # antecipa as 2 próximas em 10/01 a 3%
    escolhidas, valor, renuncia = em.calcular_antecipacao(con, eid, 2, 300, "2027-01-10")
    assert [p.numero for p in escolhidas] == [2, 3] and valor + renuncia == 74400
    em.antecipar(con, eid, 2, 300, "2027-01-10", conta)
    assert em.juros_contratados(con, "2027-01") == -renuncia
    assert em.carteira(con) == 37200
    # perdoa o resto
    em.perdoar(con, eid, "2027-02-01")
    assert em.carteira(con) == 0 and em.obter(con, eid).situacao == "perdoado"
    em.desfazer_ultimo(con, eid)
    assert em.carteira(con) == 37200 and em.obter(con, eid).situacao == "ativo"


def test_renegociar(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    saldo, atr, capital = em.saldo_para_renegociar(con, eid, "2027-02-10")
    assert saldo == 105000 and capital == 100000 and atr > 0
    novo = em.renegociar(con, eid, "2027-02-10", ["2027-03-10", "2027-04-10"], 500)
    assert em.obter(con, eid).situacao == "renegociado"
    total = sum(p.valor for p in em.parcelas(con, novo))
    assert em.carteira(con) == total
    # contratado na data = atraso + acréscimo
    assert em.juros_contratados(con, "2027-02") == total - saldo
    # juros primeiro: a 1ª parcela nova é toda juros enquanto houver juros
    p1 = em.parcelas(con, novo)[0]
    assert p1.juros == min(p1.valor, total - capital)
    with pytest.raises(ValueError):
        em.excluir(con, novo)
    em.desfazer_ultimo(con, eid)
    assert em.obter(con, eid).situacao == "ativo" and em.carteira(con) == 105000
    assert len(em.listar(con)) == 1


def test_texto_e_pontualidade(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10", "2027-02-10"], 500, conta)
    eid2 = em.criar(con, bia, 25000, "2026-12-16", ["2027-01-05"], 500, conta)
    txt = em.texto_acordo(con, eid2, hoje="2026-12-16")
    linhas = txt.split("\n")
    assert linhas[0] == "Então ficamos assim:" and "EMP-" not in txt and "Total" not in txt
    assert linhas[1].startswith("05/01/2027 - R$") and linhas[1].endswith(" Novo")
    assert linhas[2].startswith("10/01/2027 - R$") and "Novo" not in linhas[2] and len(linhas) == 4
    em.excluir(con, eid2)
    p = em.parcelas(con, eid)[0]
    em.receber(con, p.id, em.devido(con, p.id, "2027-01-15"), "2027-01-15", conta)
    pt = em.pontualidade(con, bia, "2027-03-01")
    assert pt.pagas == 1 and pt.em_dia == 0 and pt.em_atraso_agora == 1
    assert em.deve_total(con, bia) == em.parcelas(con, eid)[1].valor


def test_receber_encerrando_sem_saldo(con, conta, bia):
    # cheque de R$ 1.050 que venceu dia 10 e compensou dia 12: o atraso de 2 dias é dispensado
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    pa = em.parcelas(con, eid)[0]
    assert em.devido(con, pa.id, "2027-01-12") > 105000
    em.receber(con, pa.id, 105000, "2027-01-12", conta, encerrar=True)
    pa = em.obter_parcela(con, pa.id)
    assert pa.situacao == "paga" and pa.saldo == 0 and pa.juros == 5000
    assert em.obter(con, eid).situacao == "quitado"
    assert em.juros_contratados(con, "2027-01") == 0 and em.juros_recebidos(con, "2027-01") == 5000
    assert em.carteira(con) == 0 and em.carteira_no_fim_do_mes(con, "2027-01") == 0
    # desfazer volta tudo
    em.desfazer_ultimo(con, eid)
    assert em.obter_parcela(con, pa.id).aberta and em.juros_recebidos(con, "2027-01") == 0


def test_receber_encerrando_com_desconto(con, conta, bia):
    # recebeu R$ 1.020 de uma parcela de R$ 1.050 e encerrou: R$ 30 de juros saem do Contratado
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    pa = em.parcelas(con, eid)[0]
    em.receber(con, pa.id, 102000, "2027-01-10", conta, encerrar=True)
    assert em.obter_parcela(con, pa.id).situacao == "paga"
    assert em.juros_contratados(con, "2026-12", "2027-01") == 2000
    assert em.juros_recebidos(con, "2027-01") == 2000
    assert em.carteira_no_fim_do_mes(con, "2027-01") == 0
    # sem marcar "encerrar", o mesmo valor deixa a parcela parcial
    eid2 = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    p2 = em.parcelas(con, eid2)[0]
    em.receber(con, p2.id, 102000, "2027-01-10", conta)
    assert em.obter_parcela(con, p2.id).saldo == 3000


def test_forma_do_emprestimo(con, conta, bia):
    with pytest.raises(ValueError):
        em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta, forma="cheque")
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta, forma="cheque",
                   cheque_titular=" João ", cheque_banco="Itaú")
    e = em.obter(con, eid)
    assert e.forma_texto == "Cheque de João (Itaú)"
    em.editar(con, eid, 500, "", conta)                       # sem forma: mantém
    assert em.obter(con, eid).cheque_titular == "João"
    em.editar(con, eid, 500, "", conta, "promissoria", "x", "y")
    e = em.obter(con, eid)
    assert e.forma_texto == "Nota promissória" and e.cheque_titular == ""
    with pytest.raises(ValueError):
        em.editar(con, eid, 500, "", conta, "boleto")


def test_resumo_do_mes(con, conta, bia):
    mes = "2027-01"
    a = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)       # 1.050
    b = em.criar(con, bia, 200000, "2026-12-10", ["2027-01-10"], 500, conta)       # 2.100
    c = em.criar(con, bia, 100000, "2026-12-15", ["2027-01-15"], 500, conta)       # 1.050
    em.criar(con, bia, 50000, "2027-01-05", ["2027-02-05"], 500, conta)
    em.criar(con, bia, 100000, "2026-12-20", ["2027-01-20"], 500, conta)           # fica em aberto
    em.receber(con, em.parcelas(con, a)[0].id, 102000, "2027-01-10", conta, encerrar=True)
    em.prorrogar(con, em.parcelas(con, b)[0].id, "2027-02-10", "agora", "2027-01-10", conta)
    em.perdoar(con, c, "2027-01-15")
    r = em.resumo_mes(con, mes)
    assert [x.valor for x in r.emprestados] == [50000] and r.emprestados[0].juros == 2500
    assert [(x.valor, x.juros) for x in r.recebidos] == [(102000, 2000)]
    assert [(x.valor, x.juros) for x in r.prorrogados] == [(210000, 10500)]
    assert [x.valor for x in r.descontos] == [3000, 105000]
    # previsto = recebido + falta, para o total e para os juros
    assert em.recebido_no_mes(con, mes) == 102000 + 10500 and em.falta_no_mes(con, mes) == 105000
    assert em.previsto_no_mes(con, mes) == 217500
    assert em.juros_recebidos(con, mes) == 12500 and em.juros_recebido_planejado(con, mes) == 17500
    # ação desfeita sai do resumo
    em.desfazer_ultimo(con, b)
    assert em.resumo_mes(con, mes).prorrogados == []


def test_emprestado_ignora_saldo_antigo_importado(con):
    from lastro.importar_inicial import importar_emprestimos
    importar_emprestimos(con, {"emprestimos": [
        {"pessoa": "Ana", "data": "2026-12-16", "parcelas": [{"vencimento": "2027-01-10", "capital": 900000, "juros": 0}]},
        {"pessoa": "Leo", "data": "2026-12-08", "parcelas": [{"vencimento": "2027-01-08", "capital": 100000, "juros": 5000}]}]})
    assert em.emprestado_no_mes(con, "2026-12") == 100000


def test_ligar_cheque_a_outra_pessoa(con, conta):
    firma, adamo = ps.criar_rapido(con, "Ardomaq"), ps.criar_rapido(con, "Adamo")
    a = em.criar(con, firma, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    b = em.criar(con, firma, 200000, "2026-12-11", ["2027-01-11"], 500, conta, forma="cheque", cheque_titular="Outro")
    c = em.criar(con, firma, 300000, "2026-12-12", ["2027-01-12"], 500, conta, forma="promissoria")
    em.receber(con, em.parcelas(con, a)[0].id, 50000, "2027-01-10", conta)
    total, mes = em.carteira(con), em.resumo_mes(con, "2027-01")
    saldo_conta = contas.saldo(con, conta)

    assert em.trocar_pessoa(con, [a, b], adamo, " Ardomaq ") == 2
    assert em.obter(con, a).forma_texto == "Cheque de Ardomaq"      # não tinha forma: ganha o nome do cheque
    assert em.obter(con, b).cheque_titular == "Outro"               # já tinha: não muda
    assert em.obter(con, c).pessoa == "Ardomaq"
    assert em.deve_total(con, adamo) == 55000 + 210000 and em.deve_total(con, firma) == 315000
    assert em.carteira(con) == total and len(em.resumo_mes(con, "2027-01").recebidos) == len(mes.recebidos)
    assert contas.saldo(con, conta) == saldo_conta
    descricoes = [r[0] for r in con.execute("SELECT descricao FROM lancamentos WHERE descricao LIKE ?",
                                            (f"%{em.obter(con, a).codigo}%",))]
    assert len(descricoes) >= 2 and all("Adamo" in d and "Ardomaq" not in d for d in descricoes)
    assert em.eventos(con, a)[0]["descricao"] == "Passou de Ardomaq para Adamo"

    # desfazer continua valendo para o recebimento, e a pessoa fica
    assert "ecebeu" in em.desfazer_ultimo(con, a)
    assert em.deve_total(con, adamo) == 105000 + 210000
    em.excluir(con, b)                                              # trocar a pessoa não impede excluir
    with pytest.raises(ValueError):
        em.trocar_pessoa(con, [a], adamo)
    with pytest.raises(ValueError):
        em.trocar_pessoa(con, [], adamo)


def test_ligar_leva_a_renegociacao_junto(con, conta, bia):
    adamo = ps.criar_rapido(con, "Adamo")
    velho = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    novo = em.renegociar(con, velho, "2027-01-10", ["2027-02-10"], 500)
    assert em.trocar_pessoa(con, [novo], adamo) == 2
    assert em.obter(con, velho).pessoa_id == adamo and em.obter(con, novo).forma == ""
    em.desfazer_ultimo(con, velho)
    assert em.deve_total(con, adamo) == 105000 and em.deve_total(con, bia) == 0


def test_corrigir_valor_da_parcela(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500, conta)
    p1, p2, p3 = em.parcelas(con, eid)
    em.receber(con, p1.id, 37200, "2027-01-10", conta)
    em.corrigir_valor(con, eid, {p2.id: 40000})                       # só uma
    assert [p.valor for p in em.parcelas(con, eid)] == [37200, 40000, 37200]
    # a diferença são juros, contados desde o dia do empréstimo; recebimentos e conta não mudam
    assert em.juros_contratados(con, "2026-12") == 11600 + 2800
    assert em.carteira(con) == 77200 == em.carteira_no_fim_do_mes(con, "2027-01")
    assert em.resumo_mes(con, "2026-12").emprestados[0].juros == 14400
    assert contas.saldo(con, conta) == 437200
    em.corrigir_valor(con, eid, {p2.id: 38000, p3.id: 38000})         # todas em aberto
    assert em.carteira(con) == 76000 and em.juros_contratados(con, "2026-12") == 13200
    with pytest.raises(ValueError, match="fechada"):
        em.corrigir_valor(con, eid, {p1.id: 38000})
    with pytest.raises(ValueError, match="Nenhum valor"):
        em.corrigir_valor(con, eid, {p2.id: 38000})
    with pytest.raises(ValueError, match="Perdoar"):
        em.corrigir_valor(con, eid, {p2.id: 1000, p3.id: 1000})
    em.desfazer_ultimo(con, eid)
    em.desfazer_ultimo(con, eid)
    assert [p.valor for p in em.parcelas(con, eid)] == [37200] * 3
    assert em.juros_contratados(con, "2026-12") == 11600 and em.carteira(con) == 74400
    em.desfazer_ultimo(con, eid)                                      # o recebimento de antes continua desfazível
    assert em.carteira(con) == 111600 and contas.saldo(con, conta) == 400000


def test_corrigir_valor_emprestado(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500, conta)
    nova = em.parcela_pela_regra(con, eid, 200000)
    assert nova == em.calcular(200000, "2026-12-10", ["2027-01-10", "2027-02-10", "2027-03-10"], 500)[0].valor
    ids = [p.id for p in em.parcelas(con, eid)]
    em.corrigir_valor(con, eid, dict.fromkeys(ids, nova), 200000)
    ps_ = em.parcelas(con, eid)
    assert sum(p.capital for p in ps_) == 200000 and all(p.juros > 0 for p in ps_)
    assert contas.saldo(con, conta) == 300000 and em.emprestado_no_mes(con, "2026-12") == 200000
    assert em.juros_contratados(con, "2026-12") == nova * 3 - 200000
    em.desfazer_ultimo(con, eid)
    assert contas.saldo(con, conta) == 400000 and em.obter(con, eid).valor == 100000
    em.corrigir_valor(con, eid, {ids[0]: 40000})
    assert em.parcela_pela_regra(con, eid, 200000) is None            # parcela combinada: não recalcula sozinho
    em.excluir(con, eid)                                              # corrigir não impede excluir
    assert contas.saldo(con, conta) == 500000


def test_corrigir_parcela_parcial_e_renegociada(con, conta, bia):
    eid = em.criar(con, bia, 100000, "2026-12-10", ["2027-01-10"], 500, conta)
    p = em.parcelas(con, eid)[0]
    em.receber(con, p.id, 50000, "2027-01-10", conta)                 # 50 de juros + 450 de capital
    with pytest.raises(ValueError, match="já foi recebido"):
        em.corrigir_valor(con, eid, {p.id: 50000})
    with pytest.raises(ValueError, match="já devolveu"):
        em.corrigir_valor(con, eid, {p.id: 105000}, 40000)
    em.corrigir_valor(con, eid, {p.id: 110000})
    assert em.obter_parcela(con, p.id).saldo == 60000 and em.parcela_pela_regra(con, eid, 200000) is None
    novo = em.renegociar(con, eid, "2027-01-10", ["2027-02-10"], 500)
    q = em.parcelas(con, novo)[0]
    with pytest.raises(ValueError, match="renegociação"):
        em.corrigir_valor(con, novo, {}, 90000)
    em.corrigir_valor(con, novo, {q.id: q.valor + 1000})
    assert em.carteira(con) == q.valor + 1000 == em.carteira_no_fim_do_mes(con, "2027-01")
    with pytest.raises(ValueError, match="Desfaça"):
        em.desfazer_ultimo(con, eid)
