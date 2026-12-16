from lastro import analise as an
from lastro import contas
from lastro import emprestimos as em
from lastro import lancamentos as lanc
from lastro import painel as pn
from lastro import pessoas as ps
from lastro.datas import data_no_mes, hoje_iso, mes_atual, somar_meses


def test_balanco_quatro_colunas_e_saldo_por_mes(con):
    mes = mes_atual()
    conta = contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 1000000, "2020-01-01"))
    lanc.salvar(con, lanc.Item(None, "receita", "Salário", 500000, data_no_mes(mes, 1), True, conta))
    lanc.salvar(con, lanc.Item(None, "despesa", "Aluguel", 200000, data_no_mes(mes, 1), True, conta))
    lanc.salvar(con, lanc.Item(None, "despesa", "Luz", 30000, data_no_mes(mes, 28), False, conta))
    bia = ps.criar_rapido(con, "Bia")
    hoje = hoje_iso()
    em.criar(con, bia, 100000, hoje, [data_no_mes(somar_meses(mes, 1), 10)], 500, conta)   # contrata R$ 50 de juros
    b = pn.balanco(con, mes)
    cols = b.colunas()
    assert cols[0]["balanco"] == 500000 - 230000                       # planejado, juros recebidos (nenhum vence)
    assert cols[1]["balanco"] == 500000 - 230000 + 5000                # planejado, juros contratados
    assert cols[2]["balanco"] == 500000 - 200000                       # realizado
    assert cols[3]["balanco"] == 500000 - 200000 + 5000
    linhas = pn.saldo_por_mes(con, int(mes[:4]))
    atual = next(l for l in linhas if l.mes == mes)
    assert atual.previsto and atual.balanco_recebido == 270000 and atual.balanco_contratado == 275000
    s = pn.saude(con, mes)
    assert [i.chave for i in s.indicadores] == ["sobra", "reserva", "dividas", "patrimonio"]
    assert s.indicadores[0].texto == "54%"                              # 270 de 500
    assert s.nota != "—"


def test_analise_fala_do_mes(con):
    mes = mes_atual()
    conta = contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 0, "2020-01-01"))
    lanc.salvar(con, lanc.Item(None, "receita", "Salário", 100000, data_no_mes(mes, 1), True, conta))
    lanc.salvar(con, lanc.Item(None, "despesa", "Mercado grande", 250000, data_no_mes(mes, 1), True, conta))
    a = an.analisar(con, mes)
    assert a.veredito == "Aperte os cintos" and a.cor == "vermelho"
    assert any("faltam R$ 1.500,00" in f.texto for f in a.principais)
    assert any("negativa" in f.texto for f in a.alertas)
    assert a.maiores[0][0] == "Mercado grande"
    assert len(a.comparacoes) == 4


def test_serie_de_meses_passado_realizado_atual_e_futuro_planejado(con):
    mes = mes_atual()
    antes, depois = somar_meses(mes, -1), somar_meses(mes, 1)
    conta = contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 0, "2020-01-01"))
    for m in (antes, mes, depois):
        lanc.salvar(con, lanc.Item(None, "receita", "Salário", 500000, data_no_mes(m, 5), m == antes, conta))
        lanc.salvar(con, lanc.Item(None, "despesa", "Aluguel", 200000, data_no_mes(m, 10), m == antes, conta))
        lanc.salvar(con, lanc.Item(None, "despesa", "Esquecida", 30000, data_no_mes(m, 20), False, conta))
    s = pn.serie_meses(con, antes, 3)
    assert [x.fase for x in s] == ["passado", "atual", "futuro"]
    # mês que passou: só o que foi efetivado (como fechou); a "Esquecida" não pagou e não entra
    assert s[0].despesas == 200000 and s[0].balanco_recebido == 300000
    # mês atual e futuro: planejado (tudo o que foi lançado)
    assert s[1].despesas == 230000 and s[2].despesas == 230000
    assert s[1].balanco_recebido == 270000
    # média de 3 meses ignora meses zerados (antes de começar a usar o app)
    assert pn.media_3m([s[0], s[0], s[0], s[1]], 3, lambda x: x.saidas) == 200000
    vazio = pn.PontoMes("2000-01", "passado", 0, 0, 0, 0, 0)
    assert pn.media_3m([vazio, vazio, s[0], s[1]], 3, lambda x: x.saidas) == 200000
    assert pn.media_3m([vazio, vazio, vazio, s[1]], 3, lambda x: x.saidas) is None
    assert pn.janela_hoje("2026-12") == "2026-06"


def test_receitas_por_categoria(con):
    mes = mes_atual()
    conta = contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 0, "2020-01-01"))
    lanc.salvar(con, lanc.Item(None, "receita", "Salário", 500000, data_no_mes(mes, 5), False, conta))
    lanc.salvar(con, lanc.Item(None, "receita", "Bico", 20000, data_no_mes(mes, 6), True, conta))
    r = an.receitas_por_categoria(con, mes)
    assert len(r) == 1 and r[0].atual == 520000 and r[0].id == an.OUTROS     # sem categoria: "Outros"
