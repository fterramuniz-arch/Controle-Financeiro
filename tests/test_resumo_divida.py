from urllib.parse import unquote

import pytest

from lastro import cartoes as ct
from lastro import contas, emprestimos as em, pessoas as ps, resumo_divida as rd

HOJE = "2026-12-30"


@pytest.fixture
def conta(con):
    return contas.salvar(con, contas.Conta(None, "Conta", "corrente", "", "#2563eb", 1000000, "2026-01-01"))


@pytest.fixture
def ana(con):
    return ps.criar_rapido(con, "Ana Exemplo", telefone="(11) 98888-7777")


def test_junta_emprestimos_cartao_e_sem_juros(con, conta, ana):
    outra = ps.criar_rapido(con, "Outra")
    em.criar(con, ana, 100000, "2026-11-10", ["2026-12-10"], 500, conta, forma="cheque", cheque_titular="Firma X")
    em.criar(con, ana, 100000, "2026-12-15", ["2027-01-15", "2027-02-15"], 500, conta)
    em.criar(con, outra, 900000, "2026-12-15", ["2027-01-15"], 500, conta)
    cartao = ct.salvar_cartao(con, ct.Cartao(None, "Cartão A", 3, 10, 500000))
    ct.salvar_compra(con, ct.Compra(None, cartao, "Sapato", "2026-12-01", 30000, 3, donos=[(ana, 30000)]))
    ps.emprestar(con, ana, 5000, "2026-12-05", conta)
    ps.receber(con, ana, 2000, "2026-12-12", conta)
    r = rd.montar(con, ana, HOJE)
    venc = r.vencidas
    assert [(p.saldo, p.dias_atraso, p.cheque) for p in venc] == [(105000, 20, "Firma X")]
    assert r.atraso == venc[0].atraso == 3500                     # 5% / 30 x 20 dias
    assert r.saldo_pessoa == 10000 + 5000 - 2000
    assert r.proximos == [("2027-01", 10000), ("2027-02", 10000)]
    assert r.emprestimos == em.deve_total(con, ana)
    assert r.total() == r.emprestimos + 3500 + 33000
    assert r.total(com_atraso=False) == r.total() - 3500
    txt = rd.texto(r)
    assert "• 10/12/2026 (cheque de Firma X): R$ 1.085,00 (R$ 1.050,00 + R$ 35,00 de atraso)" in txt
    assert "15/01/2027 (1/2)" in txt and "• Janeiro 2027: R$ 100,00" in txt
    assert txt.endswith(f"*Total em aberto: {rd.brl(r.total())}*")
    sem = rd.texto(r, com_atraso=False)
    assert "de atraso" not in sem and "• 10/12/2026 (cheque de Firma X): R$ 1.050,00" in sem


def test_parcela_parcial_quitada_e_sem_divida(con, conta, ana):
    assert "Nada em aberto." in rd.texto(rd.montar(con, ana, HOJE))
    eid = em.criar(con, ana, 100000, "2026-12-15", ["2027-01-15"], 500, conta)
    pid = em.parcelas(con, eid)[0].id
    em.receber(con, pid, 40000, "2026-12-20", conta)
    assert rd.montar(con, ana, HOJE).total() == 65000
    em.receber(con, pid, 65000, "2026-12-28", conta)
    assert rd.montar(con, ana, HOJE).total() == 0


def test_credito_da_pessoa_abate_o_total(con, conta, ana):
    ps.receber(con, ana, 5000, "2026-12-12", conta)
    assert "Crédito a seu favor: R$ 50,00" in rd.texto(rd.montar(con, ana, HOJE))
    em.criar(con, ana, 100000, "2026-12-15", ["2027-01-15"], 500, conta)
    r = rd.montar(con, ana, HOJE)
    assert r.total() == 100000 and "Seu crédito: − R$ 50,00" in rd.texto(r)


def test_assinatura_dos_proximos_meses_fica_fora(con, ana):
    cartao = ct.salvar_cartao(con, ct.Cartao(None, "Cartão A", 3, 10, 500000))
    ct.salvar_compra(con, ct.Compra(None, cartao, "Streaming", "2026-12-01", 4000, 0, donos=[(ana, 4000)]))
    r = rd.montar(con, ana, HOJE)
    assert r.saldo_pessoa == 4000 and r.proximos == []


def test_telefone_e_link():
    assert rd.numero_whatsapp("(11) 98888-7777") == "5511988887777"
    assert rd.numero_whatsapp("+55 11 98888-7777") == "5511988887777"
    assert rd.numero_whatsapp("011 98888-7777") == "5511988887777"
    assert rd.numero_whatsapp("(55) 98888-7777") == "5555988887777"   # DDD 55
    assert rd.numero_whatsapp("98888-7777") == "" == rd.numero_whatsapp("")
    link = rd.link_whatsapp("11988887777", "*Olá* & você\n+ R$ 1,00")
    assert link.startswith("https://wa.me/5511988887777?text=")
    assert "\n" not in link and "&" not in link and unquote(link.split("text=")[1]) == "*Olá* & você\n+ R$ 1,00"
    assert rd.cabe_no_link("", "oi") and not rd.cabe_no_link("", "• 10/01/2027: R$ 100,00\n" * 60)
    assert rd.link_whatsapp("", "oi") == "https://wa.me/?text=oi"
