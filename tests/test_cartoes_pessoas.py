import pytest

from lastro import cartoes as ct
from lastro import contas, lancamentos as lanc, pessoas as ps


@pytest.fixture
def cartao(con):
    # fecha dia 3, vence dia 10 (mesmo mês)
    return ct.obter_cartao(con, ct.salvar_cartao(con, ct.Cartao(None, "Cartão A", 3, 10, 500000)))


@pytest.fixture
def conta(con):
    return contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 100000, "2026-12-01"))


def test_ciclo_da_fatura(con, cartao):
    assert ct.mes_da_fatura(cartao, "2026-12-02") == "2026-12"   # antes do fechamento
    assert ct.mes_da_fatura(cartao, "2026-12-03") == "2027-01"   # no dia do fechamento já vai para a próxima
    # fecha 28, vence 5: vencimento no mês seguinte ao fechamento
    c2 = ct.Cartao(1, "B", 28, 5)
    assert ct.mes_da_fatura(c2, "2026-12-27") == "2027-01"
    assert ct.mes_da_fatura(c2, "2026-12-28") == "2027-02"
    assert ct.data_fechamento(c2, "2027-01") == "2026-12-28"
    # fechamento 31 em fevereiro vira o último dia
    c3 = ct.Cartao(1, "C", 31, 8)
    assert ct.mes_da_fatura(c3, "2027-02-27") == "2027-03"
    assert ct.mes_da_fatura(c3, "2027-02-28") == "2027-04"


def test_parcelado_centavos_e_meses(con, cartao):
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "TV", "2026-12-01", 100000, 3))
    ps_ = ct.parcelas(con, "2026-01", "2027-12", cartao.id)
    assert [(p.mes, p.valor, p.rotulo) for p in ps_] == [
        ("2026-12", 33334, "1/3"), ("2027-01", 33333, "2/3"), ("2027-02", 33333, "3/3")]


def test_divisao_com_pessoa(con, cartao):
    ana = ps.criar_rapido(con, "Ana")
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "Mercado", "2026-12-01", 30001, 1,
                                    donos=[(None, 10001), (ana, 20000)]))
    f = ct.fatura(con, cartao.id, "2026-12")
    assert f.total == 30001 and f.parte_felipe == 10001 and f.por_pessoa == {ana: 20000}
    with pytest.raises(ValueError):
        ct.salvar_compra(con, ct.Compra(None, cartao.id, "X", "2026-12-01", 100, 1, donos=[(None, 50), (ana, 40)]))


def test_fixo_com_reajuste_e_fim(con, cartao):
    cid = ct.salvar_compra(con, ct.Compra(None, cartao.id, "Streaming", "2026-12-01", 3990, 0))
    ct.reajustar_fixo(con, cid, "2027-02", 4490)
    ct.encerrar_fixo(con, cid, "2027-03")
    meses = [(p.mes, p.valor) for p in ct.parcelas(con, "2026-12", "2027-06", cartao.id)]
    assert meses == [("2026-12", 3990), ("2027-01", 3990), ("2027-02", 4490), ("2027-03", 4490)]


def test_compra_em_andamento(con, cartao):
    ct.compra_em_andamento(con, ct.Compra(None, cartao.id, "Geladeira", "2026-09-01", 70000, 7), 4, "2026-12")
    lista = ct.parcelas(con, "2026-01", "2027-12", cartao.id)
    assert [p.numero for p in lista] == [4, 5, 6, 7]
    assert lista[0].mes == "2026-12"


def test_pagamento_misto_e_sobra(con, cartao, conta):
    ana = ps.criar_rapido(con, "Ana")
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "Loja", "2026-12-01", 30000, 1,
                                    donos=[(None, 10000), (ana, 20000)]))
    ct.pagar(con, cartao.id, "2026-12", [ct.LinhaPagamento(15000, conta_id=conta),
                                         ct.LinhaPagamento(20000, pessoa_id=ana)], "2026-12-10")
    f = ct.fatura(con, cartao.id, "2026-12")
    assert f.situacao("2026-12-10") == "Paga"
    # Felipe pagou 150 da conta; a pessoa pagou 200 direto no cartão: a conta só perde 150
    assert contas.saldo(con, conta) == 100000 - 15000
    # pagou 50 a mais: vira crédito na próxima fatura
    assert ct.fatura(con, cartao.id, "2027-01").credito_anterior == 5000
    # a pessoa pagou direto no cartão: abate o extrato dela
    assert ps.saldo(con, ana, "2026-12") == 0
    # o movimento da conta não entra no balanço
    assert lanc.totais(lanc.itens_do_mes(con, "2026-12")).despesas_previstas == 0


def test_balanco_usa_so_a_sua_parte(con, cartao, conta):
    ana = ps.criar_rapido(con, "Ana")
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "Loja", "2026-12-01", 30000, 1,
                                    donos=[(None, 10000), (ana, 20000)]))
    itens = ct.itens_balanco(con, "2026-12")
    assert [(i.valor, i.efetivado) for i in itens] == [(10000, False)]
    ct.pagar(con, cartao.id, "2026-12", [ct.LinhaPagamento(15000, conta_id=conta)], "2026-12-10")
    itens = ct.itens_balanco(con, "2026-12")
    assert sorted((i.valor, i.efetivado) for i in itens) == [(5000, False), (5000, True)]


def test_estorno_total_parcelado(con, cartao):
    cid = ct.salvar_compra(con, ct.Compra(None, cartao.id, "Curso", "2026-12-01", 60000, 6))
    ct.estornar(con, cid, "2027-02-01")  # na fatura de fev/27; dez e jan já foram cobradas
    lista = ct.parcelas(con, "2026-01", "2027-12", cartao.id)
    compras = [p for p in lista if p.tipo == "compra"]
    assert [p.mes for p in compras] == ["2026-12", "2027-01"]
    estorno = [p for p in lista if p.tipo == "estorno"]
    assert [(p.mes, p.valor) for p in estorno] == [("2027-02", -20000)]


def test_antecipacao_mantem_cronograma_da_pessoa(con, cartao):
    ana = ps.criar_rapido(con, "Ana")
    cid = ct.salvar_compra(con, ct.Compra(None, cartao.id, "Celular", "2026-12-01", 60000, 6, donos=[(ana, 60000)]))
    ct.antecipar(con, cid, 2, 1500, data="2026-12-02")
    lista = [p for p in ct.parcelas(con, "2026-01", "2027-12", cartao.id) if p.tipo == "compra"]
    assert [p.mes for p in lista if p.numero >= 5] == ["2026-12", "2026-12"]
    assert [p.mes_pessoa for p in lista if p.numero >= 5] == ["2027-04", "2027-05"]
    desconto = [p for p in ct.parcelas(con, "2026-12", "2026-12", cartao.id) if p.tipo == "desconto"]
    assert desconto[0].valor == -1500 and desconto[0].pessoa_id is None


def test_limite_disponivel(con, cartao, conta):
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "TV", "2026-12-01", 120000, 4))
    assert ct.limite_disponivel(con, cartao, "2026-12-01") == 500000 - 120000
    ct.pagar(con, cartao.id, "2026-12", [ct.LinhaPagamento(30000, conta_id=conta)], "2026-12-10")
    assert ct.limite_disponivel(con, cartao, "2026-12-11") == 500000 - 90000
    ct.corrigir_limite(con, cartao.id, 400000)
    c = ct.obter_cartao(con, cartao.id)
    assert ct.limite_disponivel(con, c, "2026-12-11") == 400000


def test_desfazer_pagamento_devolve_a_conta(con, cartao, conta):
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "TV", "2026-12-01", 10000, 1))
    pid = ct.pagar(con, cartao.id, "2026-12", [ct.LinhaPagamento(10000, conta_id=conta)], "2026-12-10")[0]
    ct.desfazer_pagamento(con, pid)
    assert contas.saldo(con, conta) == 100000
    assert ct.fatura(con, cartao.id, "2026-12").pago == 0


def test_extrato_da_pessoa(con, cartao, conta):
    ana = ps.criar_rapido(con, "Ana")
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "Sapato", "2026-11-01", 30000, 3, donos=[(ana, 30000)]))
    ps.emprestar(con, ana, 5000, "2026-12-05", conta)
    ps.receber(con, ana, 8000, "2026-12-12", conta)
    e = ps.extrato(con, ana, "2026-12")
    assert e.saldo_anterior == 10000          # parcela 1 (nov)
    assert e.do_mes == 10000 + 5000           # parcela 2 + empréstimo
    assert e.pagamentos == 8000
    assert e.saldo == 17000
    # empréstimo e pagamento mexem na conta, mas não no balanço
    assert contas.saldo(con, conta) == 100000 - 5000 + 8000
    assert lanc.totais(lanc.itens_do_mes(con, "2026-12")).balanco_planejado == 0
    texto = ps.texto_whatsapp(con, ana, "2026-12")
    assert "Sapato (2/3)" in texto and "Saldo: R$ 170,00" in texto


def test_perdao_vira_despesa_ajuda(con, cartao):
    ana = ps.criar_rapido(con, "Ana")
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "Sapato", "2026-12-01", 10000, 1, donos=[(ana, 10000)]))
    ps.perdoar(con, ana, 10000, "2026-12-20")
    assert ps.saldo(con, ana, "2026-12") == 0
    t = lanc.totais(lanc.itens_do_mes(con, "2026-12"))
    assert t.despesas_previstas == 10000 and t.despesas_efetivadas == 10000


def test_saldo_inicial_da_pessoa(con):
    pid = ps.salvar(con, ps.Pessoa(None, "Bia", saldo_inicial=25000, data_saldo_inicial="2026-12-01"))
    assert ps.saldo(con, pid, "2026-12") == 25000


def test_campo_pessoa_vale_o_nome_a_vista(con):
    """Digitar por cima de alguém já escolhido não pode gravar na pessoa anterior."""
    import flet as ft

    from lastro.ui.formularios_cartao import _ler_pessoa, _pessoa_escolhida
    a = ps.criar_rapido(con, "Vitor Exemplo")
    b = ps.salvar(con, ps.Pessoa(None, "Maria de Souza", apelido="Mari"))

    def campo(valor, texto):
        return ft.Dropdown(value=valor, text=texto)

    assert _ler_pessoa(con, campo(str(a), None)) == (a, "Vitor Exemplo")
    assert _ler_pessoa(con, campo(str(a), "Vitor Exemplo"))[0] == a
    assert _ler_pessoa(con, campo(str(a), "mari"))[0] == b
    assert _ler_pessoa(con, campo(None, "Maria de Souza"))[0] == b
    assert _ler_pessoa(con, campo(str(a), "Viviane Nova")) == (None, "Viviane Nova")
    assert _ler_pessoa(con, campo(str(a), "")) == (None, "")
    nova = _pessoa_escolhida(con, campo(str(a), " Viviane Nova "))
    assert nova not in (a, b) and ps.obter(con, nova).nome == "Viviane Nova"
    with pytest.raises(ValueError):
        _pessoa_escolhida(con, campo(None, ""))
