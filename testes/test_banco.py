from datetime import date

import pytest


def test_turmas_iniciais(banco):
    turmas = banco.obter_turmas()
    assert len(turmas) == 12
    assert "07:30 Mista" in turmas["rotulo"].tolist()
    assert turmas["rotulo"].tolist()[-1] == "Turma particular"
    assert banco.ler_config()["academia"] == "Templum Fight"
    banco.limpar_cache()
    banco.iniciar_banco()  # rodar de novo não duplica nada
    assert len(banco.obter_turmas()) == 12


def test_aluno_graduacao_e_turmas(banco):
    t = banco.obter_turmas()["id"].tolist()
    a = banco.criar_aluno("  João   Silva ", [t[0], t[3]], "Azul", 2, "2026-06-10")
    aluno = banco.obter_alunos().iloc[0]
    assert aluno["nome"] == "João Silva" and aluno["faixa"] == "Azul" and aluno["graus"] == 2
    assert aluno["ultima_graduacao"] == "2026-06-10"
    assert aluno["turmas"] == "07:30 Mista, 18:00 Infantil"
    banco.registrar_graduacao(a, date(2026, 12, 18), "Azul", 3)
    assert banco.obter_alunos().iloc[0]["graus"] == 3
    assert banco.nome_repetido("joão silva") and not banco.nome_repetido("joão silva", ignorar_id=a)
    with pytest.raises(banco.ErroDeDados):
        banco.criar_aluno("", [], "Azul", 0)
    with pytest.raises(banco.ErroDeDados):
        banco.criar_aluno("Ana", [], "Azul", 5)  # azul vai até 4 graus
    with pytest.raises(banco.ErroDeDados):
        banco.registrar_graduacao(a, None, "Roxa", 0)


def test_chamada_e_ficha(banco):
    t = int(banco.obter_turmas()["id"].iloc[0])
    a = banco.criar_aluno("Ana", [t], "Branca", 0)
    b = banco.criar_aluno("Beto", [t], "Cinza", 1)
    dia = date(2026, 12, 17)
    assert banco.salvar_chamada(t, dia, [a, b]) == (2, 0)
    assert banco.presentes_no_dia(t, dia) == {a, b}
    assert banco.salvar_chamada(t, dia, [a]) == (0, 1)
    assert banco.salvar_chamada(t, dia, [a]) == (0, 0)
    # A ficha só mexe nos dias e alunos que estavam na tela
    banco.salvar_chamada(t, date(2026, 11, 30), [b])
    marcadas = {(a, "2026-12-17"), (b, "2026-12-18")}
    assert banco.salvar_ficha(t, ["2026-12-17", "2026-12-18"], [a, b], marcadas) == (1, 0)
    df = banco.presencas_periodo(t, "2026-11-01", "2026-12-31")
    assert sorted(zip(df["aluno_id"], df["data"])) == sorted([(b, "2026-11-30"), (a, "2026-12-17"),
                                                               (b, "2026-12-18")])
    assert banco.resumo_do_dia("2026-12-18")["presencas_hoje"] == 1


def test_turmas_do_dia_e_apagar(banco):
    sabado = date(2026, 12, 19)
    assert banco.turmas_do_dia(sabado)["rotulo"].tolist() == ["Turma particular"]
    nova = banco.criar_turma("Open mat", "10:00", [5])
    assert "10:00 Open mat" in banco.turmas_do_dia(sabado)["rotulo"].tolist()
    with pytest.raises(banco.ErroDeDados):
        banco.criar_turma("Open mat", "10:00", [5])
    with pytest.raises(banco.ErroDeDados):
        banco.criar_turma("Sem hora", "", [0])
    a = banco.criar_aluno("Caio", [nova], "Branca", 0)
    banco.salvar_chamada(nova, sabado, [a])
    assert banco.apagar_turma(nova) == "desativada"
    vazia = banco.criar_turma("Teste", "06:00", [0])
    assert banco.apagar_turma(vazia) == "apagada"


def test_apagar_aluno_e_graduacao(banco):
    t = int(banco.obter_turmas()["id"].iloc[0])
    a = banco.criar_aluno("Dani", [t], "Branca", 0)
    unica = int(banco.obter_graduacoes(a)["id"].iloc[0])
    with pytest.raises(banco.ErroDeDados):
        banco.apagar_graduacao(unica)
    banco.registrar_graduacao(a, date(2026, 12, 1), "Branca", 1)
    banco.apagar_graduacao(unica)
    assert len(banco.obter_graduacoes(a)) == 1
    banco.salvar_chamada(t, date(2026, 12, 1), [a])
    banco.apagar_aluno(a)
    assert banco.obter_alunos(so_ativos=False).empty
    assert banco.presencas_periodo(t, "2026-01-01", "2026-12-31").empty


def test_copia(banco):
    copia = banco.dados_para_copia()
    assert set(copia) == {"Alunos", "Turmas", "Alunos por turma", "Graduações", "Presenças"}
    assert len(copia["Turmas"]) == 12


def test_cadastro_em_massa(banco):
    t = banco.obter_turmas()["id"].tolist()
    regs = [
        {"nome": " Ana  Souza ", "turma_ids": [t[0], t[0], t[4]], "faixa": "Azul", "graus": 2,
         "data_graduacao": date(2025, 8, 1), "observacoes": "Joelho"},
        {"nome": "Bruno Lima", "turma_ids": [], "faixa": "Branca", "graus": 0, "data_graduacao": None},
        {"nome": "Carla", "turma_ids": [999999], "faixa": None, "graus": None},  # turma que não existe
    ]
    assert banco.criar_alunos_lote(regs) == 3
    alunos = banco.obter_alunos().set_index("nome")
    assert list(alunos.index) == ["Ana Souza", "Bruno Lima", "Carla"]
    assert alunos.loc["Ana Souza", "faixa"] == "Azul" and alunos.loc["Ana Souza", "graus"] == 2
    assert alunos.loc["Ana Souza", "ultima_graduacao"] == "2025-08-01"
    assert alunos.loc["Ana Souza", "turma_ids"] == sorted({t[0], t[4]}, key=t.index)
    assert alunos.loc["Carla", "faixa"] == "Branca" and alunos.loc["Carla", "turma_ids"] == []
    assert banco.criar_alunos_lote([]) == 0


def test_cadastro_em_massa_confere_tudo_antes(banco):
    with pytest.raises(banco.ErroDeDados, match="Davi"):
        banco.criar_alunos_lote([{"nome": "Elisa", "faixa": "Azul"}, {"nome": "Davi", "faixa": "Azul", "graus": 7}])
    with pytest.raises(banco.ErroDeDados):
        banco.criar_alunos_lote([{"nome": "  ", "faixa": "Azul"}])
    assert banco.obter_alunos().empty  # nenhum entrou
