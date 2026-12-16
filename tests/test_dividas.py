import pytest

from lastro import cartoes as ct
from lastro import contas
from lastro import dividas as dv
from lastro import lancamentos as lanc
from lastro.datas import data_no_mes, hoje_iso, mes_atual, somar_meses


@pytest.fixture
def conta(con):
    return contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 5000000, "2026-01-01"))


def _fin(con, conta, sistema="price"):
    return dv.salvar(con, dv.Divida(None, "Casa", "financiamento", 10000000, "2026-01-01", "Banco", sistema,
                                    taxa=10000, parcelas_totais=12, parcelas_pagas=0, dia=10, encargos=5000,
                                    conta_id=conta))


def test_taxa():
    assert dv.para_taxa("1") == 10000
    assert dv.para_taxa("12,68", anual=True) == pytest.approx(10000, abs=5)
    assert dv.taxa_texto(10000) == "1% ao mês"
    with pytest.raises(ValueError):
        dv.para_taxa("90")


def test_price_pagar_desfazer(con, conta):
    did = _fin(con, conta)
    d = dv.obter(con, did)
    p = dv.proxima_parcela(con, d)
    assert (p.juros, p.amortizacao, p.encargos) == (100000, 788488, 5000)    # PMT 8.884,88 + seguro 50
    dv.pagar(con, did, p.valor, "2026-02-10", conta)
    assert dv.saldo(con, d) == 10000000 - 788488
    assert dv.parcelas_restantes(con, d) == 11
    assert contas.saldo(con, conta) == 5000000 - p.valor
    # juros vão para a categoria de juros de dívidas e entram no balanço
    itens = lanc.itens_do_mes(con, "2026-02")
    assert lanc.totais(itens).despesas_efetivadas == p.valor
    assert dv.juros_pagos(con, "2026-02") == 100000 and dv.pago_no_mes(con, "2026-02") == p.valor
    # a parcela seguinte (Price) é a mesma
    assert dv.proxima_parcela(con, d).valor == p.valor
    proj = dv.projecao(con, d)
    assert len(proj) == 11 and proj[-1].saldo == 0
    dv.desfazer_ultimo(con, did)
    assert dv.saldo(con, d) == 10000000 and contas.saldo(con, conta) == 5000000


def test_sac(con, conta):
    did = _fin(con, conta, "sac")
    d = dv.obter(con, did)
    p = dv.proxima_parcela(con, d)
    assert p.amortizacao == 833333 and p.juros == 100000
    proj = dv.projecao(con, d)
    assert proj[0].parcela > proj[-1].parcela and proj[-1].saldo == 0


def test_amortizacao_extra_e_simulador(con, conta):
    did = _fin(con, conta)
    d = dv.obter(con, did)
    sim = dv.simular_extra(con, d, 3000000)
    assert sim.economia > 0 and sim.quitacao_depois < sim.quitacao_antes
    sim2 = dv.simular_extra(con, d, 3000000, "parcela")
    assert sim2.parcela_depois < sim2.parcela_antes and sim2.quitacao_depois == sim2.quitacao_antes
    dv.amortizar(con, did, 3000000, "2026-02-15", conta, "prazo")
    d = dv.obter(con, did)
    assert dv.saldo(con, d) == 7000000 and d.parcelas_totais < 12
    dv.desfazer_ultimo(con, did)
    assert dv.obter(con, did).parcelas_totais == 12


def test_corrigir_saldo(con, conta):
    did = _fin(con, conta)
    d = dv.obter(con, did)
    dv.corrigir_saldo(con, did, 9500000, "2026-03-01", restantes=10)
    assert dv.saldo(con, d) == 9500000
    assert dv.parcelas_restantes(con, dv.obter(con, did)) == 10
    dv.desfazer_ultimo(con, did)
    assert dv.saldo(con, d) == 10000000 and dv.parcelas_restantes(con, dv.obter(con, did)) == 12


def test_familia_fora_do_balanco(con, conta):
    did = dv.salvar(con, dv.Divida(None, "Mãe", "familia", 1000000, "2026-01-01", taxa=10000, conta_id=conta,
                                   entra_balanco=True))
    d = dv.obter(con, did)
    assert d.entra_balanco is False
    assert dv.juros_familia(con, d, "2026-01-31") == 10000            # 30 dias a 1% = 100
    dv.pagar(con, did, 50000, "2026-01-31", conta)
    assert dv.saldo(con, d) == 1000000 - 40000                        # juros primeiro
    assert lanc.totais(lanc.itens_do_mes(con, "2026-01")).despesas_efetivadas == 0
    assert contas.saldo(con, conta) == 5000000 - 50000
    assert "juros já correram" in dv.aviso_familia(con, d, "2026-04-01")


def test_consorcio_e_previstos(con, conta):
    mes = mes_atual()
    did = dv.salvar(con, dv.Divida(None, "Carro", "consorcio", 0, f"{mes}-01", "Adm", valor_parcela=100000,
                                   parcelas_totais=50, parcelas_pagas=10, carta=4000000, ja_pago=1000000,
                                   dia=28, conta_id=conta))
    d = dv.obter(con, did)
    assert dv.saldo(con, d) == 4000000
    prev = [i for i in ct.itens_do_mes_com_cartoes(con, mes) if i.origem == "divida_prevista"]
    assert len(prev) == 1 and prev[0].valor == 100000 and not prev[0].efetivado
    assert len(dv.itens_previstos(con, somar_meses(mes, 3))) == 1
    dv.pagar(con, did, 100000, hoje_iso(), conta)
    assert dv.itens_previstos(con, mes) == []
    assert dv.parcelas_restantes(con, d) == 39
    assert dv.quitacao(con, d)[0] == somar_meses(mes, 39)
