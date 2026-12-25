import pytest

from lastro import analise, analise_cartao as ac, cartoes as ct, pessoas as ps
from lastro.importar_inicial import OBS_SEM_DATA

FECHADA = "2027-02-20"     # as faturas de janeiro e fevereiro já fecharam


def comprar(con, cartao, desc, data, valor, parcelas=1, **kw):
    return ct.salvar_compra(con, ct.Compra(None, cartao.id, desc, data, valor, parcelas, **kw))


@pytest.fixture
def cartao(con):
    # fecha dia 10, vence dia 17: a fatura de fevereiro vai de 10/01 a 09/02
    return ct.obter_cartao(con, ct.salvar_cartao(con, ct.Cartao(None, "Azul", 10, 17, 900000)))


def confere(con, a, mes):
    """As contas têm que fechar com a tela de Faturas e entre si."""
    f = a.falta_parceladas
    assert f.atual == f.anterior - a.parcela_mes.anterior + a.total_novas - a.canceladas
    na_fatura = a.parcela_mes.atual + a.dia_a_dia.atual + a.assinaturas.atual + a.ajustes.atual
    assert na_fatura == ct.resumo_mes(con, mes)["parte_felipe"]
    assert a.saldo.atual == na_fatura + f.atual - a.parcela_mes.atual


def test_parceladas_novas_e_terminadas(con, cartao):
    comprar(con, cartao, "Geladeira", "2026-12-15", 120000, 12)     # 100 por mês, desde janeiro
    comprar(con, cartao, "Tênis", "2026-11-15", 30000, 2)           # dez e jan: termina em janeiro
    comprar(con, cartao, "Sofá", "2027-01-15", 60000, 6)            # nova em fevereiro
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert (a.falta_parceladas.anterior, a.falta_parceladas.atual) == (135000, 170000)
    assert (a.parcela_mes.anterior, a.parcela_mes.atual) == (25000, 20000)
    assert [(i.descricao, i.total, i.por_mes) for i in a.novas] == [("Sofá", 60000, 10000)]
    assert [(i.descricao, i.por_mes) for i in a.terminaram] == [("Tênis", 15000)]
    assert a.canceladas == 0 and a.antecipado == 0
    assert [(x.mes, x.quantas, x.por_mes) for x in a.alivios] == [("2027-07", 1, 10000), ("2027-12", 1, 10000)]
    confere(con, a, "2027-02")


def test_so_a_parte_do_felipe(con, cartao):
    ana = ps.criar_rapido(con, "Ana")
    comprar(con, cartao, "TV", "2027-01-15", 60000, 6, donos=[(None, 24000), (ana, 36000)])
    comprar(con, cartao, "Loja", "2027-01-15", 9900, donos=[(ana, 9900)])
    comprar(con, cartao, "Padaria", "2026-12-15", 1000)
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert a.falta_parceladas.atual == 24000 and a.dia_a_dia.atual == 0 and a.qtd_compras.atual == 0
    confere(con, a, "2027-02")


def test_dia_a_dia_fatura_aberta_compara_ate_o_mesmo_ponto(con, cartao):
    comprar(con, cartao, "iFood", "2026-12-12", 5000)
    comprar(con, cartao, "iFood", "2027-01-08", 7000)      # depois do mesmo ponto
    comprar(con, cartao, "ifood", "2027-01-12", 9000)
    a = ac.analisar(con, "2027-02", hoje="2027-01-20")     # faltam 21 dias: corta em 20/12
    assert a.aberta and (a.dia_a_dia.anterior, a.dia_a_dia.atual) == (5000, 9000)
    assert [(n, p.diferenca) for n, p in a.lugares] == [("iFood", 4000)]
    assert "até este ponto" in a.frases[-1].texto and "iFood" in a.frases[-1].texto
    a = ac.analisar(con, "2027-02", hoje=FECHADA)          # fechada: compara tudo
    assert not a.aberta and (a.dia_a_dia.anterior, a.dia_a_dia.atual) == (12000, 9000)
    assert (a.qtd_compras.anterior, a.qtd_compras.atual) == (2, 1)
    assert (a.valor_medio.anterior, a.valor_medio.atual) == (6000, 9000)


def test_sem_data_nao_corta_nem_comemora(con, cartao):
    comprar(con, cartao, "Mercado", "2027-01-01", 50000, mes_primeira="2027-01", obs=OBS_SEM_DATA)
    comprar(con, cartao, "Mercado", "2027-01-12", 9000)
    a = ac.analisar(con, "2027-02", hoje="2027-01-20")
    assert a.passado_inteiro and a.dia_a_dia.anterior == 50000
    assert not any(f.tipo == "bom" for f in a.frases) and ac.frase_resumo(a) is None


def test_cartao_sem_mes_passado_fica_fora(con, cartao):
    comprar(con, cartao, "Padaria", "2026-12-15", 1000)
    comprar(con, cartao, "Padaria", "2027-01-15", 1500)
    novo = ct.obter_cartao(con, ct.salvar_cartao(con, ct.Cartao(None, "Roxo", 6, 13, 0)))
    ct.compra_em_andamento(con, ct.Compra(None, novo.id, "Celular", "2026-10-01", 100000, 10), 4, "2027-02")
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert a.comparavel and a.sem_base == [("Roxo", "2027-02")] and a.saldo.atual == 1500
    assert "Roxo (desde fevereiro de 2027)" in ac.aviso_sem_base(a)
    so = ac.analisar(con, "2027-02", novo.id, hoje=FECHADA)
    assert not so.comparavel and so.falta_parceladas.anterior is None and so.falta_parceladas.atual == 70000
    assert so.frases == [] and ac.frase_resumo(so) is None and so.novas == []
    # em março já existe o mês anterior
    marco = ac.analisar(con, "2027-03", novo.id, hoje="2027-03-20")
    assert (marco.falta_parceladas.anterior, marco.falta_parceladas.atual) == (70000, 60000)


def test_compra_antiga_que_entrou_depois_nao_parece_divida_nova(con, cartao):
    comprar(con, cartao, "Padaria", "2026-12-15", 1000)
    ct.compra_em_andamento(con, ct.Compra(None, cartao.id, "Curso", "2026-11-20", 50000, 5), 3, "2027-02")
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert a.novas == [] and (a.falta_parceladas.anterior, a.falta_parceladas.atual) == (40000, 30000)


def test_estorno_total_e_antecipacao(con, cartao):
    tv = comprar(con, cartao, "TV", "2026-12-15", 100000, 10)
    som = comprar(con, cartao, "Som", "2026-12-15", 50000, 5)
    ct.estornar(con, tv, "2027-01-20")
    ct.antecipar(con, som, 2, 1000, "2027-01-20")
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert a.falta_parceladas.anterior == 150000 and a.canceladas == 90000 and a.antecipado == 20000
    assert a.falta_parceladas.atual == 40000
    assert a.ajustes.atual == -11000                        # devolve a parcela já cobrada + desconto
    assert a.terminaram == []
    confere(con, a, "2027-02")


def test_estorno_do_dia_a_dia_abate_no_mesmo_lugar(con, cartao):
    comprar(con, cartao, "Loja", "2026-12-15", 1000)
    roupa = comprar(con, cartao, "Roupa", "2027-01-15", 20000)
    ct.estornar(con, roupa, "2027-01-20", 5000)
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert a.dia_a_dia.atual == 15000 and a.qtd_compras.atual == 1
    assert dict(a.lugares)["Roupa"].atual == 15000
    confere(con, a, "2027-02")


def test_assinaturas(con, cartao):
    comprar(con, cartao, "Música", "2026-12-15", 2000, 0)
    filme = comprar(con, cartao, "Filmes", "2026-12-15", 4000, 0)
    jogo = comprar(con, cartao, "Jogos", "2026-12-15", 3000, 0)
    comprar(con, cartao, "Nuvem", "2027-01-15", 1000, 0)
    ct.reajustar_fixo(con, filme, "2027-02", 5500)
    ct.encerrar_fixo(con, jogo, "2027-01")
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert [(x.descricao, x.situacao) for x in a.mudancas_assinaturas] == [
        ("Jogos", "parou"), ("Filmes", "mais cara"), ("Nuvem", "nova")]
    assert (a.assinaturas.anterior, a.assinaturas.atual) == (9000, 8500)
    confere(con, a, "2027-02")


def test_pagamento_nao_muda_a_comparacao_e_sobra_vira_credito(con, cartao):
    from lastro import contas
    conta = contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 100000, "2026-12-01"))
    comprar(con, cartao, "Loja", "2026-12-15", 10000)
    comprar(con, cartao, "Loja", "2027-01-15", 10000)
    ct.pagar(con, cartao.id, "2027-01", [ct.LinhaPagamento(10500, conta_id=conta)], "2027-01-17")
    ct.pagar(con, cartao.id, "2027-02", [ct.LinhaPagamento(9500, conta_id=conta)], "2027-02-17")
    a = ac.analisar(con, "2027-02", hoje=FECHADA)
    assert (a.saldo.anterior, a.saldo.atual, a.ja_pago) == (10000, 9500, 9500)
    confere(con, a, "2027-02")


def test_frase_no_menu_analise(con, cartao):
    comprar(con, cartao, "Loja", "2025-12-15", 10000)       # datas passadas: fatura fechada em qualquer dia
    comprar(con, cartao, "Loja", "2026-01-15", 12500)
    alertas = analise.analisar(con, "2026-02").alertas
    assert any("Cartões: sua dívida está R$ 25,00 maior" in f.texto for f in alertas)


def test_sem_nada(con, cartao):
    a = ac.analisar(con, "2027-02")
    assert not a.tem_dados and ac.frase_resumo(a) is None and ac.aviso_sem_base(a) == ""
