import json

from lastro import emprestimos as em
from lastro import importar_inicial as imp


def test_importa_uma_vez_so_e_sem_mexer_nas_contas(con, tmp_path):
    dados = {"versao": 1, "emprestimos": [
        {"pessoa": "Pessoa A", "data": "2026-06-15", "parcelas": [
            {"vencimento": "2026-12-07", "capital": 126792, "juros": 52208},
            {"vencimento": "2027-01-07", "capital": 117543, "juros": 61457}]},
        {"pessoa": "Pessoa A", "data": None, "obs": "Acordo",
         "parcelas": [{"vencimento": "2026-12-31", "capital": 261230, "juros": 0}]},
    ]}
    arq = tmp_path / imp.ARQUIVO
    arq.write_text(json.dumps(dados), encoding="utf-8")
    assert imp.verificar(con, tmp_path).startswith("2 empréstimo")
    assert not arq.exists() and (tmp_path / "importar_emprestimos.importado").exists()
    assert con.execute("SELECT count(*) FROM pessoas").fetchone()[0] == 1
    assert con.execute("SELECT count(*) FROM emprestimo_parcelas").fetchone()[0] == 3
    assert con.execute("SELECT count(*) FROM lancamentos").fetchone()[0] == 0          # nenhuma conta mexida
    assert em.juros_contratados(con, "2026-06") == 52208 + 61457
    assert em.carteira(con) == 179000 + 179000 + 261230
    # o mesmo arquivo de novo não duplica
    arq.write_text(json.dumps(dados), encoding="utf-8")
    assert imp.verificar(con, tmp_path) is None
    assert con.execute("SELECT count(*) FROM emprestimos").fetchone()[0] == 2
    assert imp.verificar(con, tmp_path) is None                                         # sem arquivo: nada


def test_vencimento_ultimo_dia_usa_dia_util_e_cancelamento_tira_parcelas(con, tmp_path):
    from lastro import cartoes as ct
    from lastro.datas import ultimo_dia_util
    assert ultimo_dia_util("2026-12") == "2026-12-30"   # 31/12 sem expediente bancário
    assert ultimo_dia_util("2027-01") == "2027-01-29"   # 31/01/2027 é domingo
    assert ultimo_dia_util("2027-02") == "2027-02-26"   # 28/02/2027 é domingo
    base = {"nome": "Cartão X", "fechamento": 27, "vencimento": 31, "limite": 1000000, "mes_fatura": "2026-12"}
    dados = {"cartoes": [dict(base, compras=[
        {"descricao": "LOJA", "valor_parcela": 10000, "parcela": 1, "parcelas": 12}])]}
    (tmp_path / "importar_a.json").write_text(json.dumps(dados), encoding="utf-8")
    imp.verificar(con, tmp_path)
    cid = ct.listar_cartoes(con)[0].id
    assert ct.fatura(con, cid, "2026-12").vencimento == "2026-12-30"
    assert ct.fatura(con, cid, "2027-03").vencimento == "2027-03-31"
    assert ct.fatura(con, cid, "2027-01").total == 10000
    cancelar = {"cartoes": [dict(base, compras=[], cancelar=[
        {"descricao": "LOJA", "valor": 120000, "mes_primeira": "2026-12", "a_partir": "2027-01"}])]}
    (tmp_path / "importar_b.json").write_text(json.dumps(cancelar), encoding="utf-8")
    assert "ajustada" in imp.verificar(con, tmp_path)
    assert ct.fatura(con, cid, "2026-12").total == 10000
    assert ct.fatura(con, cid, "2027-01").total == 0
    assert ct.proxima_fatura(con, cid, "2027-01") is None
    assert ct.proxima_fatura(con, cid, "2026-11").mes == "2026-12"


def test_importa_receitas_fixas(con, tmp_path):
    from lastro import lancamentos as lanc
    dados = {"receitas": [{"descricao": "Salário", "valor": 500000, "dia": 30, "mes_inicio": "2026-12",
                           "categoria": "Salário"}],
             "despesas": [{"descricao": "Internet", "valor": 9990, "dia": 15, "mes_inicio": "2026-12",
                           "categoria": "Internet"}]}
    (tmp_path / "importar_r.json").write_text(json.dumps(dados), encoding="utf-8")
    assert imp.verificar(con, tmp_path).startswith("2 lançamento")
    for mes, dia in (("2026-12", "30"), ("2027-02", "28")):
        itens = [i for i in lanc.itens_do_mes(con, mes) if i.descricao == "Salário"]
        assert len(itens) == 1 and itens[0].valor == 500000 and itens[0].data[8:] == dia
    net = [i for i in lanc.itens_do_mes(con, "2027-01") if i.descricao == "Internet"]
    assert net[0].tipo == "despesa" and net[0].categoria_id is not None


def test_importa_divida_com_bem(con, tmp_path):
    from lastro import dividas as dv
    from lastro import patrimonio as pt
    dados = {"dividas": [{"nome": "Casa", "tipo": "financiamento", "saldo_inicial": 39200000, "data_saldo": "2026-12-16",
                          "sistema": "sac", "taxa": 7890, "parcelas_totais": 420, "parcelas_pagas": 28, "dia": 5,
                          "encargos": 7108,
                          "bem": {"nome": "Casa", "tipo": "imovel", "valor": 50000000, "data_avaliacao": "2026-12-16"}}]}
    (tmp_path / "importar_d.json").write_text(json.dumps(dados), encoding="utf-8")
    assert imp.verificar(con, tmp_path).startswith("1 dívida")
    d = dv.listar(con)[0]
    p = dv.proxima_parcela(con, d)
    assert p.amortizacao == 100000 and p.juros == round(39200000 * 0.00789) and p.encargos == 7108
    assert pt.listar_bens(con)[0].divida_id == d.id


def test_importa_conta_e_consorcio_debitado_nela(con, tmp_path):
    from lastro import contas as cs
    from lastro import dividas as dv
    dados = {"contas": [{"nome": "Banco X", "saldo_inicial": 17129, "data_saldo_inicial": "2026-12-16"}],
             "dividas": [{"nome": "Consórcio", "tipo": "consorcio", "saldo_inicial": 0, "data_saldo": "2026-12-16",
                          "valor_parcela": 25227, "parcelas_totais": 59, "parcelas_pagas": 24, "dia": 10,
                          "carta": 2445500, "contemplado": True, "conta": "Banco X",
                          "saldo_banco": 883026}]}
    (tmp_path / "importar_c.json").write_text(json.dumps(dados), encoding="utf-8")
    assert "1 conta(s) criada(s)" in imp.verificar(con, tmp_path)
    acerto = {"contas": [{"nome": "Banco X", "saldo_hoje": 20000, "data": "2026-12-16"}]}
    (tmp_path / "importar_c2.json").write_text(json.dumps(acerto), encoding="utf-8")
    imp.verificar(con, tmp_path)
    conta = [c for c in cs.listar(con) if c.nome == "Banco X"][0]
    d = dv.listar(con)[0]
    assert d.conta_id == conta.id and dv.saldo(con, d) == 883026 and cs.saldo(con, conta.id) == 20000


def test_arquivo_com_chave_desconhecida_fica_esperando(con, tmp_path):
    arq = tmp_path / "importar_z.json"
    arq.write_text(json.dumps({"coisa_nova": []}), encoding="utf-8")
    assert "versão mais nova" in imp.verificar(con, tmp_path)
    assert arq.exists()


def test_refaz_cartao_e_registra_pagamento(con, tmp_path):
    from lastro import cartoes as ct
    base = {"nome": "Cartão Y", "fechamento": 27, "vencimento": 31, "limite": 1000000, "mes_fatura": "2026-12"}
    (tmp_path / "importar_a.json").write_text(json.dumps({"cartoes": [dict(base, compras=[
        {"descricao": "VELHA", "valor_parcela": 50000, "parcela": 1, "parcelas": 10}])]}), encoding="utf-8")
    imp.verificar(con, tmp_path)
    novo = {"contas": [{"nome": "Conta Y", "saldo_inicial": 0, "data_saldo_inicial": "2026-12-27"}],
            "cartoes": [dict(base, zerar=True, compras=[
                {"descricao": "NOVA", "valor_parcela": 10000, "parcela": 1, "parcelas": 1}],
                pagamentos=[{"mes": "2026-12", "data": "2026-12-18", "valor": 30000, "conta": "Conta Y"}])]}
    (tmp_path / "importar_b.json").write_text(json.dumps(novo), encoding="utf-8")
    imp.verificar(con, tmp_path)
    cid = ct.listar_cartoes(con)[0].id
    assert [c.descricao for c in ct.listar_compras(con, cid)] == ["NOVA"]
    assert ct.fatura(con, cid, "2026-12").situacao() == "Paga"
    assert ct.fatura(con, cid, "2027-01").credito_anterior == 20000


def test_divida_desconta_credito_de_pagamento_a_mais(con, tmp_path):
    from lastro import cartoes as ct
    base = {"nome": "Cartão W", "fechamento": 27, "vencimento": 31, "limite": 1000000}
    dados = {"contas": [{"nome": "Conta W", "saldo_inicial": 0, "data_saldo_inicial": "2026-12-27"}],
             "cartoes": [dict(base, mes_fatura="2026-12", compras=[
                 {"descricao": "A", "valor_parcela": 10000, "parcela": 1, "parcelas": 2}],
                 pagamentos=[{"mes": "2026-12", "data": "2026-12-18", "valor": 15000, "conta": "Conta W"}])]}
    (tmp_path / "importar_w.json").write_text(json.dumps(dados), encoding="utf-8")
    imp.verificar(con, tmp_path)
    assert ct.divida_felipe(con, "2026-12") == 10000 - 5000


def test_saldos_sem_movimentacao(con, tmp_path):
    from lastro import contas as cs
    dados = {"contas": [{"nome": "Banco Z", "saldo_inicial": 5000, "data_saldo_inicial": "2026-12-16"}],
             "saldos": [{"conta": "banco z", "saldo": 65379}]}
    (tmp_path / "importar_s.json").write_text(json.dumps(dados), encoding="utf-8")
    assert "1 saldo(s) de conta alterado(s)" in imp.verificar(con, tmp_path)
    assert cs.saldo(con, cs.listar(con)[0].id) == 65379
    assert con.execute("SELECT count(*) FROM lancamentos").fetchone()[0] == 0
    ruim = {"saldos": [{"conta": "Banco Z", "saldo": 1}, {"conta": "Não existe", "saldo": 2}]}
    (tmp_path / "importar_t.json").write_text(json.dumps(ruim), encoding="utf-8")
    assert "Não consegui" in imp.verificar(con, tmp_path)
    assert cs.saldo(con, cs.listar(con)[0].id) == 65379
