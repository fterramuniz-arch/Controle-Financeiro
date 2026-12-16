import pytest

from lastro import cartoes as ct
from lastro import importacao as imp
from lastro import pessoas as ps


@pytest.fixture
def cartao(con):
    # fecha dia 3, vence dia 10
    return ct.obter_cartao(con, ct.salvar_cartao(con, ct.Cartao(None, "Cartão A", 3, 10, 500000, final="1234")))


CSV_NUBANK = """date,title,amount
2026-11-05,Mercado Bom Preco,152.30
2026-11-07,Loja de Roupas - Parcela 2/5,100.00
2026-11-09,Uber *Trip,23.50
2026-11-09,Uber *Trip,23.50
2026-11-10,Pagamento recebido,-500.00
2026-11-12,Estorno Uber *Trip,-23.50
2026-11-15,NETFLIX.COM,39.90
"""

CSV_BR = """Data;Lançamento;Categoria;Tipo;Valor
05/11/2026;PADARIA CENTRAL;Alimentação;Compra à vista;R$ 18,90
06/11/2026;CELULAR LOJA 01/10;Eletrônicos;Parcelado;R$ 240,00
"""

OFX = """OFXHEADER:100
<OFX><CREDITCARDMSGSRSV1><CCSTMTTRNRS><CCSTMTRS><BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261105120000[-3:BRT]<TRNAMT>-152.30<FITID>1<MEMO>Mercado Bom Preco
</STMTTRN>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261110<TRNAMT>500.00<FITID>2<MEMO>Pagamento recebido
</STMTTRN>
</BANKTRANLIST></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>
"""

TEXTO_PDF = """Cartão final 1234
Vencimento: 10/12/2026
Total desta fatura R$ 1.234,56
05/11 MERCADO BOM PRECO 152,30
07 NOV LOJA DE ROUPAS 02/05 100,00
12/11 ESTORNO UBER TRIP -23,50
Total de compras 228,80
"""


def test_valores_datas_e_parcelas():
    assert imp._valor("1.234,56") == 123456
    assert imp._valor("R$ -12,30") == -1230
    assert imp._valor("12,30-") == -1230
    assert imp._valor("1234.5") == 123450
    assert imp._data("05/11", "2026-12") == "2026-11-05"
    assert imp._data("20/12", "2027-01") == "2026-12-20"     # dezembro numa fatura de janeiro: ano anterior
    assert imp._data("07 NOV", "2026-12") == "2026-11-07"
    assert imp.separar_parcela("LOJA X 03/10") == ("LOJA X", 3, 10)
    assert imp.separar_parcela("Loja - Parcela 2/5") == ("Loja", 2, 5)
    assert imp.separar_parcela("PADARIA 24/7") == ("PADARIA 24/7", 0, 0)   # 24 de 7 não é parcela


def test_csv_ofx_e_texto_de_pdf():
    linhas = imp.ler_csv(CSV_NUBANK, "a.csv")
    assert [(ln.descricao, ln.valor, ln.parcela, ln.tipo) for ln in linhas][:3] == [
        ("Mercado Bom Preco", 15230, 0, "compra"), ("Loja de Roupas", 10000, 2, "compra"),
        ("Uber *Trip", 2350, 0, "compra")]
    assert linhas[4].tipo == "pagamento" and linhas[5].tipo == "estorno"
    br = imp.ler_csv(CSV_BR, "b.csv")
    assert [(ln.data, ln.descricao, ln.valor, ln.parcela, ln.total_parcelas) for ln in br] == [
        ("2026-11-05", "PADARIA CENTRAL", 1890, 0, 0), ("2026-11-06", "CELULAR LOJA", 24000, 1, 10)]
    o = imp.ler_ofx(OFX, "c.ofx")
    assert [(ln.data, ln.valor, ln.tipo) for ln in o] == [("2026-11-05", 15230, "compra"),
                                                          ("2026-11-10", -50000, "pagamento")]
    t = imp.ler_texto_fatura(TEXTO_PDF, "d.pdf", "2026-12")
    assert [(ln.data, ln.descricao, ln.valor, ln.parcela) for ln in t] == [
        ("2026-11-05", "MERCADO BOM PRECO", 15230, 0), ("2026-11-07", "LOJA DE ROUPAS", 10000, 2),
        ("2026-11-12", "ESTORNO UBER TRIP", -2350, 0)]
    le = imp.Leitura("d.pdf", "h", "pdf")
    imp._detalhes_texto(TEXTO_PDF, le)
    assert le.vencimento == "2026-12-10" and le.total_banco == 123456 and le.final_cartao == "1234"


def test_pdf_de_verdade():
    pytest.importorskip("fpdf")
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for linha in TEXTO_PDF.splitlines():
        pdf.cell(0, 8, linha, new_x="LMARGIN", new_y="NEXT")
    le = imp.ler_arquivo("fatura.pdf", bytes(pdf.output()))
    assert not le.erro
    assert le.vencimento == "2026-12-10" and len(le.linhas) == 3


def test_varias_versoes_sem_duplicar():
    v1 = imp.Leitura("v1.csv", "1", "csv", imp.ler_csv(CSV_NUBANK.split("2026-11-10")[0], "v1.csv"))
    v2 = imp.Leitura("v2.csv", "2", "csv", imp.ler_csv(CSV_NUBANK, "v2.csv"))
    juntas = imp.juntar([v1, v2])
    # as duas corridas iguais continuam duas (aparecem 2x no mesmo arquivo), o resto não duplica
    assert sum(1 for ln in juntas if ln.descricao == "Uber *Trip") == 2
    assert len(juntas) == len(v2.linhas)


def test_conferir_aplicar_aprender_e_desfazer(con, cartao):
    ana = ps.criar_rapido(con, "Ana")
    # já cadastrada à mão: a parcela 2/5 da loja (compra feita em outubro)
    loja = ct.Compra(None, cartao.id, "Roupas", "2026-10-07", 50000, 5, descricao_banco="Loja de Roupas")
    ct.compra_em_andamento(con, loja, 2, "2026-12")
    linhas = imp.juntar([imp.Leitura("a.csv", "h1", "csv", imp.ler_csv(CSV_NUBANK, "a.csv"))])
    itens = imp.conferir(con, cartao.id, "2026-12", linhas)
    grupos = {it.linha.descricao + str(i): it.grupo for i, it in enumerate(itens)}
    assert sorted(grupos.values()) == ["creditos", "ja", "novas", "novas", "novas", "novas", "pagamentos"]
    netflix = next(it for it in itens if "NETFLIX" in it.linha.descricao)
    assert netflix.fixo
    mercado = next(it for it in itens if it.linha.descricao.startswith("Mercado"))
    mercado.dono = ana
    mercado.descricao = "Mercado"
    n = imp.aplicar(con, cartao.id, "2026-12", itens, [imp.Leitura("a.csv", "h1", "csv")], 23700)
    f = ct.fatura(con, cartao.id, "2026-12")
    # loja 100 + mercado 152,30 + 2 ubers 47 + netflix 39,90 − estorno 23,50
    assert f.total == 10000 + 15230 + 4700 + 3990 - 2350
    assert f.por_pessoa == {ana: 15230}
    assert imp.ja_importado(con, "h1")
    # aprendeu: próxima fatura já sugere Ana e a descrição limpa
    linhas2 = [imp.LinhaBanco("2027-01-02", "Mercado Bom Preco", 9000)]
    it2 = imp.conferir(con, cartao.id, "2027-01", linhas2)[0]
    assert it2.dono == ana and it2.descricao == "Mercado"
    # importar de novo a mesma fatura: tudo cai em "já no app"
    de_novo = imp.conferir(con, cartao.id, "2026-12", linhas)
    assert {it.grupo for it in de_novo} <= {"ja", "pagamentos"}
    # desfazer apaga só o que a importação criou
    assert imp.desfazer(con, n) == 5
    assert ct.fatura(con, cartao.id, "2026-12").total == 10000
    assert not imp.ja_importado(con, "h1")


def test_parcelada_em_andamento_cria_so_o_que_falta(con, cartao):
    linhas = imp.ler_csv(CSV_BR, "b.csv", "2026-12")
    itens = imp.conferir(con, cartao.id, "2026-12", linhas)
    imp.aplicar(con, cartao.id, "2026-12", itens, [imp.Leitura("b.csv", "h2", "csv")])
    cel = [p for p in ct.parcelas(con, "2026-01", "2028-12", cartao.id) if p.descricao == "Celular Loja"]
    assert [p.mes for p in cel][0] == "2026-12" and len(cel) == 10 and all(p.valor == 24000 for p in cel)
    # assinatura que mudou de valor
    ct.salvar_compra(con, ct.Compra(None, cartao.id, "Netflix", "2026-10-15", 3990, 0, mes_primeira="2026-10",
                                    descricao_banco="NETFLIX.COM"))
    itens = imp.conferir(con, cartao.id, "2027-01", [imp.LinhaBanco("2026-12-15", "NETFLIX.COM", 4490)])
    assert itens[0].grupo == "ja" and itens[0].novo_valor_fixo == 4490
    imp.aplicar(con, cartao.id, "2027-01", itens, [])
    assert ct.fatura(con, cartao.id, "2027-01").total == 24000 + 4490
