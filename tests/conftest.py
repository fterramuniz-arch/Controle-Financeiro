import pytest

from lastro.banco import conectar


@pytest.fixture
def con(tmp_path):
    c = conectar(tmp_path / "teste.db")
    yield c
    c.close()
