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
