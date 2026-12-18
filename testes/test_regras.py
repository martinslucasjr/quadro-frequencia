from datetime import date

import regras as r


def test_faixas_em_ordem_e_cores():
    assert r.FAIXAS[0] == "Branca" and r.FAIXAS[-1] == "Preta"
    assert r.FAIXAS.index("Verde e preta") < r.FAIXAS.index("Azul")
    assert r.cores_da_faixa("Cinza e preta") == (r.COR["Cinza"], r.COR_LISTRA["preta"])
    assert r.cores_da_faixa("Azul") == (r.COR["Azul"], None)
    assert r.max_graus("Preta") == 6 and r.max_graus("Azul") == 4


def test_graduacao_texto():
    assert r.graduacao_texto("Azul", 0) == "Azul"
    assert r.graduacao_texto("Azul", 1) == "Azul, 1 grau"
    assert r.graduacao_texto("Roxa", 3) == "Roxa, 3 graus"
    assert r.graduacao_texto("", 2) == "—"


def test_dias_da_semana():
    assert r.dias_de_texto("0, 2,4,9,x") == [0, 2, 4]
    assert r.dias_para_texto([4, 0, 2, 2]) == "0,2,4"
    assert r.dias_legiveis([0, 1, 2, 3, 4]) == "Seg a Sex"
    assert r.dias_legiveis([1, 3]) == "Ter, Qui"
    assert r.dias_legiveis([]) == "Sem dia fixo"


def test_horario():
    assert r.horario_valido("7:30") == "07:30"
    assert r.horario_valido("18h") == "18:00"
    assert r.horario_valido("") == ""
    assert r.horario_valido("25:00") is None
    assert r.horario_valido("abc") is None


def test_dias_de_aula_do_mes():
    dezembro = r.dias_de_aula(2026, 12, [1, 3])  # terças e quintas
    assert all(d.weekday() in (1, 3) for d in dezembro)
    assert date(2026, 12, 1) in dezembro and len(dezembro) == 10
    assert len(r.dias_de_aula(2026, 2, [])) == 28  # particular: o mês todo
    assert r.coluna_do_dia(date(2026, 12, 3)) == "03 Qui"


def test_aulas_desde():
    datas = ["2026-12-18", "2026-12-10", "2026-11-30"]
    assert r.aulas_desde(datas, "2026-12-10") == 2
    assert r.aulas_desde(datas, "") == 3
    assert r.data_br("2026-12-03") == "03/12/2026" and r.data_br("") == "—"
