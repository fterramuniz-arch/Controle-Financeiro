import pytest

from lastro import categorias as cat
from lastro import contas
from lastro.banco import conectar, ler_config, gravar_config


def nova_conta(**kw):
    base = dict(id=None, nome="Corrente", tipo="corrente", banco="Banco X", cor="#2563eb",
                saldo_inicial=150000, data_saldo_inicial="2026-12-01")
    base.update(kw)
    return contas.Conta(**base)


def test_migracao_idempotente(tmp_path):
    caminho = tmp_path / "a.db"
    c1 = conectar(caminho)
    n = c1.execute("SELECT count(*) FROM categorias").fetchone()[0]
    c1.close()
    c2 = conectar(caminho)
    assert c2.execute("SELECT count(*) FROM categorias").fetchone()[0] == n
    assert c2.execute("PRAGMA user_version").fetchone()[0] >= 1


def test_config(con):
    assert ler_config(con, "tema", "sistema") == "sistema"
    gravar_config(con, "tema", "escuro")
    gravar_config(con, "tema", "claro")
    assert ler_config(con, "tema") == "claro"


def test_conta_salvar_resumo(con):
    a = contas.salvar(con, nova_conta())
    contas.salvar(con, nova_conta(nome="Reserva", tipo="digital", saldo_inicial=50000, no_disponivel=False))
    r = contas.resumo(con)
    assert r["disponivel"] == 150000 and r["fora"] == 50000 and r["total"] == 200000
    c = contas.obter(con, a)
    c.nome = "Conta principal"
    contas.salvar(con, c)
    assert contas.obter(con, a).nome == "Conta principal"


def test_conta_validacao(con):
    with pytest.raises(ValueError):
        contas.salvar(con, nova_conta(nome="  "))
    with pytest.raises(ValueError):
        contas.salvar(con, nova_conta(tipo="xpto"))


def test_desativar_exige_saldo_zero(con):
    a = contas.salvar(con, nova_conta())
    with pytest.raises(ValueError):
        contas.desativar(con, a)
    z = contas.salvar(con, nova_conta(nome="Vazia", saldo_inicial=0))
    contas.desativar(con, z)
    assert [c.nome for c in contas.listar(con)] == ["Corrente"]
    assert len(contas.listar(con, incluir_inativas=True)) == 2
    contas.reativar(con, z)
    assert len(contas.listar(con)) == 2


def test_categorias_iniciais(con):
    desp = cat.arvore(con, "despesa")
    moradia = next(c for c in desp if c.nome == "Moradia")
    assert "Energia" in [f.nome for f in moradia.filhas]
    chaves = {r[0] for r in con.execute("SELECT chave_sistema FROM categorias WHERE chave_sistema IS NOT NULL")}
    assert {"rendimentos", "tarifas_bancarias", "encargos_cartao", "juros_dividas",
            "ajuda_familia", "ajuste_saldo", "juros_investimentos"} <= chaves


def test_subcategoria_herda_tipo_e_max_2_niveis(con):
    pai = cat.salvar(con, cat.Categoria(None, "Hobbies", "despesa"))
    filho = cat.salvar(con, cat.Categoria(None, "Fotografia", "receita", pai_id=pai))
    assert cat.obter(con, filho).tipo == "despesa"
    with pytest.raises(ValueError):
        cat.salvar(con, cat.Categoria(None, "Lentes", "despesa", pai_id=filho))
    p = cat.obter(con, pai)
    p.pai_id = next(c.id for c in cat.arvore(con, "despesa") if c.nome == "Moradia")
    with pytest.raises(ValueError):
        cat.salvar(con, p)


def test_nome_duplicado(con):
    with pytest.raises(ValueError):
        cat.salvar(con, cat.Categoria(None, "mercado", "despesa"))
    cat.salvar(con, cat.Categoria(None, "Mercado", "receita"))  # outro tipo pode


def test_arquivar(con):
    moradia = next(c for c in cat.arvore(con, "despesa") if c.nome == "Moradia")
    cat.arquivar(con, moradia.id)
    assert "Moradia" not in [c.nome for c in cat.arvore(con, "despesa")]
    arq = cat.arvore(con, "despesa", arquivadas=True)
    assert "Moradia" in [c.nome for c in arq]
    cat.desarquivar(con, moradia.id)
    m = next(c for c in cat.arvore(con, "despesa") if c.nome == "Moradia")
    assert len(m.filhas) == 6


def test_sistema_protegida(con):
    cid = con.execute("SELECT id FROM categorias WHERE chave_sistema='rendimentos'").fetchone()[0]
    with pytest.raises(ValueError):
        cat.arquivar(con, cid)
    c = cat.obter(con, cid)
    c.nome = "Rendimentos da poupança"
    cat.salvar(con, c)
    c.tipo = "despesa"
    with pytest.raises(ValueError):
        cat.salvar(con, c)
