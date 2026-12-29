from datetime import date, timedelta

import pytest

from lastro import categorias as cat
from lastro import contas
from lastro import lancamentos as lanc
from lastro import orcamento as orc
from lastro.datas import mes_atual, somar_meses

HOJE = date.today().isoformat()
MES = mes_atual()


def conta(con, nome="Corrente", saldo=100000, disponivel=True):
    return contas.salvar(con, contas.Conta(None, nome, "corrente", "", "#2563eb", saldo, f"{MES}-01",
                                           no_disponivel=disponivel))


def cat_id(con, nome):
    return con.execute("SELECT id FROM categorias WHERE nome = ?", (nome,)).fetchone()[0]


def item(**kw):
    base = dict(id=None, tipo="despesa", descricao="Mercado", valor=10000, data=HOJE)
    base.update(kw)
    return lanc.Item(**base)


def test_efetivado_mexe_no_saldo_provisionado_nao(con):
    c = conta(con)
    lanc.salvar(con, item(efetivado=True, conta_id=c))
    lanc.salvar(con, item(descricao="Luz", valor=25000, data=f"{somar_meses(MES, 1)}-05", conta_id=c))
    assert contas.saldo(con, c) == 90000


def test_validacoes(con):
    with pytest.raises(ValueError):
        lanc.salvar(con, item(valor=0))
    with pytest.raises(ValueError):
        lanc.salvar(con, item(efetivado=True))  # sem conta
    amanha = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError):
        lanc.salvar(con, item(efetivado=True, conta_id=conta(con), data=amanha))


def test_efetivar_valor_real_substitui(con):
    c = conta(con)
    i = lanc.obter(con, lanc.salvar(con, item(descricao="Energia", valor=25000, conta_id=c)))
    lanc.efetivar(con, i, 23000, HOJE, c)
    e = lanc.obter(con, i.id)
    assert e.efetivado and e.valor == 23000
    assert contas.saldo(con, c) == 100000 - 23000
    t = lanc.totais(lanc.itens_do_mes(con, MES))
    assert t.despesas_previstas == 23000 and t.despesas_efetivadas == 23000


def test_pagamento_parcial_divide(con):
    c = conta(con)
    i = lanc.obter(con, lanc.salvar(con, item(valor=30000, conta_id=c)))
    lanc.efetivar(con, i, 10000, HOJE, c, parcial=True)
    itens = lanc.itens_do_mes(con, MES)
    assert sorted((x.valor, x.efetivado) for x in itens) == [(10000, True), (20000, False)]
    assert lanc.totais(itens).despesas_previstas == 30000
    with pytest.raises(ValueError):
        lanc.efetivar(con, lanc.obter(con, i.id), 25000, HOJE, c, parcial=True)


def test_repeticao_virtual_e_materializa(con):
    c = conta(con)
    lanc.criar_repeticao(con, item(descricao="Aluguel", valor=150000, data=f"{MES}-10", conta_id=c))
    assert con.execute("SELECT count(*) FROM lancamentos").fetchone()[0] == 0  # nada gravado
    for k in range(0, 5):
        m = somar_meses(MES, k)
        doms = [x for x in lanc.itens_do_mes(con, m) if x.descricao == "Aluguel"]
        assert len(doms) == 1 and doms[0].virtual and doms[0].data == f"{m}-10"
    prox = somar_meses(MES, 1)
    v = lanc.itens_do_mes(con, prox)[0]
    v.valor = 160000
    lanc.salvar(con, v)  # só este mês
    assert lanc.itens_do_mes(con, prox)[0].valor == 160000
    assert lanc.itens_do_mes(con, somar_meses(MES, 2))[0].valor == 150000
    assert len(lanc.itens_do_mes(con, prox)) == 1


def test_repeticao_deste_mes_em_diante(con):
    c = conta(con)
    rid = lanc.criar_repeticao(con, item(descricao="Internet", valor=10000, data=f"{MES}-05", conta_id=c))
    m3 = somar_meses(MES, 3)
    occ = lanc.itens_do_mes(con, m3)[0]
    novo = lanc.Item(None, "despesa", "Internet", 12000, occ.data, conta_id=c)
    lanc.alterar_proximos(con, occ, novo)
    assert lanc.itens_do_mes(con, somar_meses(MES, 2))[0].valor == 10000
    assert lanc.itens_do_mes(con, m3)[0].valor == 12000
    assert lanc.itens_do_mes(con, somar_meses(MES, 8))[0].valor == 12000
    assert lanc.obter_regra(con, rid).mes_fim == somar_meses(MES, 2)


def test_excluir_so_este_e_encerrar(con):
    c = conta(con)
    lanc.criar_repeticao(con, item(descricao="Academia", valor=9000, data=f"{MES}-15", conta_id=c))
    m1, m2 = somar_meses(MES, 1), somar_meses(MES, 2)
    lanc.excluir(con, lanc.itens_do_mes(con, m1)[0], "este")
    assert lanc.itens_do_mes(con, m1) == []
    assert len(lanc.itens_do_mes(con, m2)) == 1
    lanc.excluir(con, lanc.itens_do_mes(con, m2)[0], "proximos")
    assert lanc.itens_do_mes(con, m2) == [] and lanc.itens_do_mes(con, somar_meses(MES, 5)) == []
    assert len(lanc.itens_do_mes(con, MES)) == 1


def test_estimativa_media_3_meses(con):
    c = conta(con)
    inicio = somar_meses(MES, -3)
    rid = lanc.criar_repeticao(con, item(descricao="Água", valor=10000, data=f"{inicio}-10", conta_id=c),
                               estimar=True)
    for k, v in enumerate([9000, 12000, 15000]):
        occ = [x for x in lanc.itens_do_mes(con, somar_meses(inicio, k)) if x.regra_id == rid][0]
        lanc.efetivar(con, occ, v, f"{somar_meses(inicio, k)}-10", c)
    atual = [x for x in lanc.itens_do_mes(con, MES) if x.regra_id == rid][0]
    assert atual.valor == 12000


def test_parcelado_centavos_na_primeira(con):
    c = conta(con)
    ids = lanc.criar_parcelado(con, item(descricao="IPVA", valor=100000, data=f"{MES}-20", conta_id=c), 3)
    vals = [lanc.obter(con, i).valor for i in ids]
    assert vals == [33334, 33333, 33333]
    assert lanc.obter(con, ids[2]).data[:7] == somar_meses(MES, 2)
    assert lanc.obter(con, ids[1]).parcela == 2 and lanc.obter(con, ids[1]).parcelas == 3
    lanc.excluir(con, lanc.obter(con, ids[1]), "proximos")
    assert con.execute("SELECT count(*) FROM lancamentos").fetchone()[0] == 1


def test_dia_31_em_mes_curto(con):
    c = conta(con)
    lanc.criar_repeticao(con, item(descricao="Cartão", valor=100, data="2027-01-31", conta_id=c))
    assert lanc.itens_do_mes(con, "2027-02")[0].data == "2027-02-28"
    assert lanc.itens_do_mes(con, "2028-02")[0].data == "2028-02-29"


def test_duplicado_e_sugestoes(con):
    c = conta(con)
    mercado = cat_id(con, "Mercado")
    lanc.salvar(con, item(efetivado=True, conta_id=c, categoria_id=mercado, valor=20000))
    assert lanc.possivel_duplicado(con, item(valor=20000)) is not None
    assert lanc.possivel_duplicado(con, item(valor=20001)) is None
    s = lanc.sugestoes(con, "merc", "despesa")
    assert s[0].descricao == "Mercado" and s[0].categoria_id == mercado and s[0].conta_id == c
    assert s[0].valor_medio == 20000


def test_regra_por_palavra_e_juntar(con):
    transp = cat_id(con, "Transporte")
    cat.salvar_regra_palavra(con, "uber", transp)
    assert lanc.categoria_por_palavra(con, "UBER *TRIP 123") == transp
    lazer, presentes = cat_id(con, "Lazer"), cat_id(con, "Presentes")
    i = lanc.salvar(con, item(categoria_id=presentes))
    cat.juntar(con, presentes, lazer)
    assert lanc.obter(con, i).categoria_id == lazer
    assert cat.obter(con, presentes).arquivada


def test_transferencia_fora_do_balanco(con):
    a, b = conta(con, "A"), conta(con, "B", 0)
    contas.transferir(con, contas.Transferencia(None, a, b, 30000, HOJE))
    assert contas.saldo(con, a) == 70000 and contas.saldo(con, b) == 30000
    t = lanc.totais(lanc.itens_do_mes(con, MES))
    assert t.balanco_planejado == 0
    with pytest.raises(ValueError):
        contas.transferir(con, contas.Transferencia(None, a, a, 100, HOJE))
    assert contas.deixa_negativa(con, b, 30001)


def test_conferencia_ajuste_fora_do_balanco(con):
    a = conta(con)
    dif = contas.conferir(con, a, 95000, HOJE)
    assert dif == -5000 and contas.saldo(con, a) == 95000
    assert lanc.totais(lanc.itens_do_mes(con, MES)).balanco_realizado == 0
    dif = contas.conferir(con, a, 96000, HOJE, como="receita")
    assert dif == 1000 and lanc.totais(lanc.itens_do_mes(con, MES)).balanco_realizado == 1000
    assert contas.ultima_conferencia(con, a) == HOJE


def test_editar_saldo_nao_cria_movimentacao(con):
    a, b = conta(con, "A"), conta(con, "B", 0)
    lanc.salvar(con, item(efetivado=True, conta_id=a, valor=1000))
    contas.transferir(con, contas.Transferencia(None, a, b, 2000, HOJE))
    antes, ext_antes = lanc.itens_do_mes(con, MES), contas.extrato(con, a)
    n = con.execute("SELECT count(*) FROM lancamentos").fetchone()[0]
    for novo in (256636, 0, -500):
        contas.editar_saldo(con, a, novo)
        assert contas.saldo(con, a) == novo and contas.extrato(con, a)[0].saldo == novo
    assert lanc.itens_do_mes(con, MES) == antes
    assert con.execute("SELECT count(*) FROM lancamentos").fetchone()[0] == n
    assert [(l.descricao, l.tipo) for l in contas.extrato(con, a)] == [(l.descricao, l.tipo) for l in ext_antes]
    assert contas.saldo(con, b) == 2000 and contas.ultima_conferencia(con, a) == HOJE
    lanc.salvar(con, item(efetivado=True, conta_id=a, valor=300))   # o que vier depois continua contando
    assert contas.saldo(con, a) == -800


def test_extrato_saldo_linha_a_linha(con):
    a, b = conta(con, "A"), conta(con, "B", 0)
    lanc.salvar(con, item(efetivado=True, conta_id=a, valor=1000))
    contas.transferir(con, contas.Transferencia(None, a, b, 2000, HOJE))
    ext = contas.extrato(con, a)
    assert ext[0].saldo == 100000 - 1000 - 2000
    assert ext[-1].descricao == "Saldo inicial"


def test_resumo_previsto(con):
    a = conta(con)
    lanc.salvar(con, item(descricao="Salário", tipo="receita", valor=500000, data=f"{MES}-28", conta_id=a))
    lanc.salvar(con, item(descricao="Luz", valor=20000, data=f"{MES}-28", conta_id=a))
    r = contas.resumo(con)
    assert r["previsto_fim_mes"] == 100000 + 500000 - 20000
    assert contas.previsto_fim_mes(con, a) == 580000


def test_orcamento(con):
    moradia, energia = cat_id(con, "Moradia"), cat_id(con, "Energia")
    orc.definir_limite(con, moradia, MES, 100000)
    assert orc.limite(con, moradia, somar_meses(MES, 6)) == 100000  # repete
    orc.definir_limite(con, moradia, somar_meses(MES, 1), 50000, so_este_mes=True)
    assert orc.limite(con, moradia, somar_meses(MES, 1)) == 50000
    assert orc.limite(con, moradia, somar_meses(MES, 2)) == 100000
    c = conta(con)
    i = item(descricao="Energia", valor=85000, categoria_id=energia, conta_id=c, efetivado=True)
    lanc.salvar(con, i)
    assert orc.gasto(con, moradia, MES) == (85000, 0)
    assert "85%" in orc.alerta_ao_lancar(con, i)
    linha = next(l for l in orc.painel(con, MES) if l.categoria_id == moradia)
    assert linha.cor_barra == "amarelo"
    lanc.salvar(con, item(descricao="Água", valor=20000, categoria_id=moradia, data=f"{MES}-28"))
    linha = next(l for l in orc.painel(con, MES) if l.categoria_id == moradia)
    assert linha.cor_barra == "vermelho" and linha.provisionado == 20000


def test_orcamento_acumula(con):
    lazer = cat_id(con, "Lazer")
    ant = somar_meses(MES, -1)
    orc.definir_limite(con, lazer, ant, 50000)
    orc.definir_acumula(con, lazer, True)
    c = conta(con)
    lanc.salvar(con, item(descricao="Cinema", valor=20000, data=f"{ant}-10", categoria_id=lazer,
                          conta_id=c, efetivado=True))
    assert orc.sobra_anterior(con, lazer, MES) == 30000
    linha = next(l for l in orc.painel(con, MES) if l.categoria_id == lazer)
    assert linha.disponivel == 80000


def test_atrasado_de_mes_anterior(con):
    c = conta(con)
    ant = somar_meses(MES, -1)
    lanc.salvar(con, item(descricao="Boleto", data=f"{ant}-05", conta_id=c))
    atras = lanc.atrasados_anteriores(con, MES)
    assert len(atras) == 1 and atras[0].atrasado
