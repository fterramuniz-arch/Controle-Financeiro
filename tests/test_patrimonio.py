from lastro import contas
from lastro import dividas as dv
from lastro import patrimonio as pt


def test_retrato_fotos_meta(con):
    conta = contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 1000000, "2026-01-01"))
    did = dv.salvar(con, dv.Divida(None, "Casa", "financiamento", 20000000, "2026-01-01", taxa=10000,
                                   parcelas_totais=100, conta_id=conta))
    pt.salvar_bem(con, pt.Bem(None, "Apartamento", "imovel", 30000000, "2026-01-01", divida_id=did))
    carro = pt.Bem(None, "Carro", "veiculo", 5000000, "2025-01-01", depreciacao=1000)
    assert 4490000 < pt.valor_atual(carro, "2026-01-01") < 4510000            # 10% em 1 ano
    dv.salvar(con, dv.Divida(None, "Moto", "consorcio", 0, "2026-01-01", valor_parcela=50000, parcelas_totais=40,
                             parcelas_pagas=10, ja_pago=500000, conta_id=conta))
    r = pt.retrato(con)
    assert r.total_ativos == 1000000 + 30000000 + 500000      # consórcio: só o já pago
    assert r.total_passivos == 20000000                        # consórcio não contemplado não é passivo
    assert r.liquido == 11500000
    pt.registrar_foto(con, r, "2026-03-01")
    pt.registrar_foto(con, r, "2026-03-20")
    linhas = con.execute("SELECT momento, data FROM patrimonio_fotos ORDER BY momento").fetchall()
    assert [tuple(x) for x in linhas] == [("fim", "2026-03-20"), ("inicio", "2026-03-01")]
    m = pt.ano(con, 2026)[2]
    assert m.inicio == m.fim == 11500000 and m.variacao == 0
    pt.gravar_meta(con, 50000000)
    assert pt.meta(con) == 50000000
