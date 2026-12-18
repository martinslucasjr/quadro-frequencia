"""Abre cada tela de verdade (streamlit.testing.AppTest) e confere que nada quebra,
com o banco vazio e com dados de exemplo."""
from datetime import timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import regras as r

APP = str(Path(__file__).resolve().parent.parent / "app.py")
TELAS = ["paginas/chamada.py", "paginas/ficha_turma.py", "paginas/alunos.py", "paginas/ficha_aluno.py",
         "paginas/turmas.py", "paginas/ajustes.py"]


def _logado(banco):
    import login
    carimbo = banco.definir_senha(login.gerar_hash("senha-de-teste"), nome="Professor")
    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["freq_logado"] = True
    at.session_state["freq_senha_em"] = carimbo
    return at


def _dados(banco):
    hoje = r.hoje()
    turmas = banco.obter_turmas()["id"].tolist()
    ids = [banco.criar_aluno(f"Aluno {i}", [turmas[i % 3]], r.FAIXAS[i % len(r.FAIXAS)], i % 3,
                             hoje - timedelta(days=100 + i)) for i in range(8)]
    for d in range(0, 40, 2):
        dia = hoje - timedelta(days=d)
        for t in turmas[:3]:
            banco.salvar_chamada(t, dia, ids[: 3 + d % 4])
    return ids


def test_tela_de_entrada_sem_senha(banco):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert any("Primeiro acesso" in s.value for s in at.subheader)


@pytest.mark.parametrize("com_dados", [False, True])
@pytest.mark.parametrize("tela", TELAS)
def test_telas_abrem(banco, tela, com_dados):
    if com_dados:
        _dados(banco)
    at = _logado(banco)
    at.run()
    assert not at.exception, at.exception
    at.switch_page(tela).run()
    assert not at.exception, [e.value for e in at.exception]


def test_salvar_chamada_pela_tela(banco):
    turma = int(banco.obter_turmas()["id"].iloc[0])
    a = banco.criar_aluno("Ana", [turma], "Branca", 0)
    at = _logado(banco)
    at.run()
    at.switch_page("paginas/chamada.py").run()
    # Escolhe um dia de semana com a primeira turma (07:30 Mista)
    dia = r.hoje()
    while dia.weekday() > 4:
        dia -= timedelta(days=1)
    at.date_input[0].set_value(dia).run()
    at.selectbox[0].set_value(turma).run()
    at.checkbox[0].check()  # dentro do formulário: marca e salva no mesmo envio
    next(b for b in at.button if b.label == "Salvar chamada").click().run()
    assert not at.exception
    assert banco.presentes_no_dia(turma, dia) == {a}
