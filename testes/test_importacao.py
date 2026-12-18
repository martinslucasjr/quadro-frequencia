"""Cadastro em massa: lista colada e planilha (só leitura, sem banco)."""
from datetime import date, datetime
from io import BytesIO

import pandas as pd
from openpyxl import Workbook, load_workbook

import importacao as imp
import regras as r

TURMAS = pd.DataFrame({
    "id": [1, 2, 3, 4, 5, 6],
    "nome": ["Mista", "Iniciantes", "Kids", "Iniciantes", "Intermediários/avançados", "Turma particular"],
    "horario": ["07:30", "16:00", "19:00", "20:00", "20:00", ""],
    "rotulo": ["07:30 Mista", "16:00 Iniciantes", "19:00 Kids", "20:00 Iniciantes",
               "20:00 Intermediários/avançados", "Turma particular"],
})


def _xlsx(abas):
    """abas: {nome da aba: [linhas]} -> bytes de um .xlsx."""
    livro = Workbook()
    livro.remove(livro.active)
    for nome, linhas in abas.items():
        aba = livro.create_sheet(nome)
        for linha in linhas:
            aba.append(linha)
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


def test_nomes_colados():
    texto = "Nome\n1. Ana  Souza\nBruno Lima;Carla\n\nana souza\t Davi Rocha \n2) Érica Melo"
    c = imp.nomes_do_texto(texto)
    assert c["titulo"] == "Nome"
    assert c["nomes"] == ["Ana Souza", "Bruno Lima", "Carla", "Davi Rocha", "Érica Melo"]
    assert c["repetidos"] == 1
    assert c["curtos"] == ["Carla"]
    assert imp.nomes_do_texto("")["nomes"] == []
    assert imp.chave_nome("JOÃO  silva") == imp.chave_nome("Joao Silva")


def test_reconhecer_faixa():
    assert imp.reconhecer_faixa("Azul") == ("Azul", None)
    assert imp.reconhecer_faixa("faixa azul 2 graus") == ("Azul", 2)
    assert imp.reconhecer_faixa("Cinza/branca") == ("Cinza e branca", None)
    assert imp.reconhecer_faixa("amarela e preta 1º grau") == ("Amarela e preta", 1)
    assert imp.reconhecer_faixa("MARROM") == ("Marrom", None)
    assert imp.reconhecer_faixa("Preta 3°") == ("Preta", 3)
    assert imp.reconhecer_faixa("dourada") == (None, None)
    assert imp.reconhecer_faixa("") == (None, None)


def test_reconhecer_data():
    assert imp.reconhecer_data(datetime(2024, 3, 15)) == (date(2024, 3, 15), True)
    assert imp.reconhecer_data("15/03/2024") == (date(2024, 3, 15), True)
    assert imp.reconhecer_data("03/2024") == (date(2024, 3, 1), True)
    assert imp.reconhecer_data("mar/2024") == (date(2024, 3, 1), True)
    assert imp.reconhecer_data("2023") == (date(2023, 1, 1), True)
    assert imp.reconhecer_data(2023) == (date(2023, 1, 1), True)
    assert imp.reconhecer_data(None) == (None, True)
    assert imp.reconhecer_data("ontem") == (None, False)


def test_reconhecer_turmas():
    assert imp.reconhecer_turmas("20:00 Iniciantes", TURMAS) == ([4], [])
    assert imp.reconhecer_turmas("Kids; 07:30 mista", TURMAS) == ([3, 1], [])
    assert imp.reconhecer_turmas("Iniciantes 16h", TURMAS) == ([2], [])
    assert imp.reconhecer_turmas("intermediários", TURMAS) == ([5], [])
    assert imp.reconhecer_turmas("particular", TURMAS) == ([6], [])
    # Duas turmas de iniciantes: sem horário não dá para saber qual
    assert imp.reconhecer_turmas("Iniciantes", TURMAS) == ([], ["Iniciantes"])
    assert imp.reconhecer_turmas("Judô", TURMAS) == ([], ["Judô"])
    assert imp.reconhecer_turmas(None, TURMAS) == ([], [])


def test_titulos_das_colunas():
    assert imp.papel_da_coluna("Nome do aluno") == "nome"
    assert imp.papel_da_coluna("Graduação atual (faixa e grau)") == "faixa"
    assert imp.papel_da_coluna("Última graduação") == "data_graduacao"
    assert imp.papel_da_coluna("Graus") == "graus"
    assert imp.papel_da_coluna("Turma") == "turma"
    assert imp.papel_da_coluna("Data de nascimento") is None
    assert imp.papel_da_coluna("Telefone do responsável") is None
    assert imp.papel_da_coluna("Ano atual") is None


def test_planilha_do_modelo():
    linhas = [
        ["Nome do aluno", "Turma", "Faixa", "Graus", "Data da última graduação", "Observações"],
        ["Ana Souza", "20:00 Iniciantes", "Azul", 2, datetime(2025, 8, 1), "Joelho"],
        ["Bruno Lima", "Kids; 07:30 Mista", "Cinza e preta", None, "03/2024", None],
        ["Carla Mendes", "", "", "", "", ""],
        ["ana souza", "Kids", "Roxa", 1, None, None],  # repetida
        ["Davi", "Judô", "Dourada", 9, "ontem", None],
        [None, "Kids", "Azul", None, None, None],  # linha sem nome
    ]
    res = imp.ler_planilha(_xlsx({"Alunos": linhas}), "Alunos", TURMAS, turmas_padrao=[1])
    regs = {reg["nome"]: reg for reg in res["registros"]}
    assert list(regs) == ["Ana Souza", "Bruno Lima", "Carla Mendes", "Davi"]
    assert regs["Ana Souza"] == {"nome": "Ana Souza", "turma_ids": [4], "faixa": "Azul", "graus": 2,
                                 "data_graduacao": date(2025, 8, 1), "observacoes": "Joelho"}
    assert regs["Bruno Lima"]["turma_ids"] == [3, 1] and regs["Bruno Lima"]["faixa"] == "Cinza e preta"
    assert regs["Bruno Lima"]["data_graduacao"] == date(2024, 3, 1)
    # Sem faixa: Branca. Sem turma: a turma escolhida na tela.
    assert regs["Carla Mendes"]["faixa"] == "Branca" and regs["Carla Mendes"]["turma_ids"] == [1]
    assert regs["Davi"]["faixa"] == "Branca" and regs["Davi"]["graus"] == 0
    avisos = " ".join(res["avisos"])
    for trecho in ("ana souza", "Dourada", "ontem", "Judô", "1 linha sem nome"):
        assert trecho in avisos, trecho


def test_ficha_de_papel_com_titulo_e_graduacao_junta():
    """A ficha da academia passada para o Excel: título no alto e faixa com grau na mesma coluna."""
    linhas = [
        ["Templum Fight - Ficha de presença 20:00 Iniciantes"],
        [None],
        ["Nome do aluno", "Ano atual", "Graduação atual", "Última graduação", "Dez 01", "Dez 03"],
        ["Elisa Prado", 2026, "Azul 3 graus", "2025", "X", None],
        ["Fábio Reis", 2026, "Branca 4º grau", "11/2025", None, "X"],
    ]
    res = imp.ler_planilha(_xlsx({"20h Iniciantes": linhas}), "20h Iniciantes", TURMAS, turmas_padrao=[4])
    assert [(reg["nome"], reg["faixa"], reg["graus"], reg["data_graduacao"], reg["turma_ids"])
            for reg in res["registros"]] == [
        ("Elisa Prado", "Azul", 3, date(2025, 1, 1), [4]),
        ("Fábio Reis", "Branca", 4, date(2025, 11, 1), [4]),
    ]
    assert res["avisos"] == []


def test_planilha_sem_coluna_de_nome():
    try:
        imp.ler_planilha(_xlsx({"Aba": [["Faixa", "Turma"], ["Azul", "Kids"]]}), "Aba", TURMAS)
    except imp.ErroPlanilha as erro:
        assert "coluna de nome" in str(erro)
    else:
        raise AssertionError("devia recusar")
    try:
        imp.abas_da_planilha(b"isto nao e uma planilha")
    except imp.ErroPlanilha:
        pass
    else:
        raise AssertionError("devia recusar")


def test_modelo_abre_e_volta_vazio():
    conteudo = imp.modelo_excel(TURMAS)
    livro = load_workbook(BytesIO(conteudo))
    assert livro.sheetnames == ["Alunos", "Como preencher", "Listas"]
    assert livro["Listas"].sheet_state == "hidden"
    assert [c.value for c in livro["Alunos"][1]][:3] == ["Nome do aluno", "Turma", "Faixa"]
    assert livro["Listas"]["A6"].value == "Turma particular"
    abas = imp.abas_da_planilha(conteudo)
    assert imp.aba_sugerida(abas) == 0
    res = imp.ler_planilha(conteudo, "Alunos", TURMAS)
    assert res["registros"] == [] and res["avisos"] == []
    # Preenchido do jeito que o modelo pede, entra certo
    livro["Alunos"].append(["Gabi Torres", "19:00 Kids", "Laranja", 1, datetime(2026, 5, 2)])
    saida = BytesIO()
    livro.save(saida)
    reg = imp.ler_planilha(saida.getvalue(), "Alunos", TURMAS)["registros"][0]
    assert (reg["nome"], reg["turma_ids"], reg["faixa"], reg["graus"]) == ("Gabi Torres", [3], "Laranja", 1)


def test_todas_as_faixas_do_app_sao_reconhecidas():
    for faixa in r.FAIXAS:
        assert imp.reconhecer_faixa(faixa) == (faixa, None)
        assert imp.reconhecer_faixa(faixa.upper() + " 2 graus") == (faixa, 2)
