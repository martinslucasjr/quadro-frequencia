"""Regras do Quadro de Frequência: datas, faixas, dias de aula e contas da ficha.

Nada aqui fala com o banco nem desenha tela. São funções "puras", testadas
pelo pytest (pasta testes/), no mesmo esquema do Norte.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")


def agora():
    """Data e hora de Brasília em texto (o servidor do Streamlit Cloud roda em outro fuso)."""
    return datetime.now(FUSO).isoformat(timespec="seconds")


def hoje():
    return datetime.now(FUSO).date()


# ---------------------------------------------------------------------------
# Faixas (IBJJF): as infantis até 15 anos, depois as adultas
# ---------------------------------------------------------------------------
FAIXAS_INFANTIS = [
    "Branca",
    "Cinza e branca", "Cinza", "Cinza e preta",
    "Amarela e branca", "Amarela", "Amarela e preta",
    "Laranja e branca", "Laranja", "Laranja e preta",
    "Verde e branca", "Verde", "Verde e preta",
]
FAIXAS_ADULTAS = ["Azul", "Roxa", "Marrom", "Preta"]
FAIXAS = FAIXAS_INFANTIS + FAIXAS_ADULTAS  # em ordem de graduação
MAX_GRAUS = {"Preta": 6}                     # as outras vão até 4 graus

COR = {
    "Branca": "#F3F2EE", "Cinza": "#8C8F94", "Amarela": "#F2C230", "Laranja": "#EE7D22",
    "Verde": "#2E8B47", "Azul": "#1D4E9E", "Roxa": "#5B2D83", "Marrom": "#6B4228", "Preta": "#17171B",
}
COR_LISTRA = {"branca": "#FFFFFF", "preta": "#17171B"}


def cores_da_faixa(faixa):
    """'Cinza e preta' -> ('#8C8F94', '#17171B'). Faixa de uma cor só: listra None."""
    partes = str(faixa or "Branca").split(" e ")
    principal = COR.get(partes[0], COR["Branca"])
    listra = COR_LISTRA.get(partes[1]) if len(partes) > 1 else None
    return principal, listra


def max_graus(faixa):
    return MAX_GRAUS.get(faixa, 4)


def graduacao_texto(faixa, graus):
    """('Azul', 2) -> 'Azul, 2 graus'. Sem faixa: '—'."""
    if not faixa:
        return "—"
    graus = int(graus or 0)
    if graus == 0:
        return faixa
    return f"{faixa}, {graus} grau" if graus == 1 else f"{faixa}, {graus} graus"


# ---------------------------------------------------------------------------
# Dias da semana (0 = segunda ... 6 = domingo, como no Python)
# ---------------------------------------------------------------------------
DIAS_SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
DIAS_SEMANA_LONGOS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
         "Outubro", "Novembro", "Dezembro"]
SEG_A_SEX = [0, 1, 2, 3, 4]


def dias_de_texto(texto):
    """'0,2,4' -> [0, 2, 4]. Ignora o que não for dia válido."""
    dias = set()
    for parte in str(texto or "").split(","):
        parte = parte.strip()
        if parte.isdigit() and 0 <= int(parte) <= 6:
            dias.add(int(parte))
    return sorted(dias)


def dias_para_texto(dias):
    return ",".join(str(d) for d in sorted({int(d) for d in dias if 0 <= int(d) <= 6}))


def dias_legiveis(dias):
    """[0,1,2,3,4] -> 'Seg a Sex'; [1,3] -> 'Ter, Qui'; [] -> 'Sem dia fixo'."""
    dias = sorted(set(dias))
    if not dias:
        return "Sem dia fixo"
    if len(dias) >= 3 and dias == list(range(dias[0], dias[-1] + 1)):
        return f"{DIAS_SEMANA[dias[0]]} a {DIAS_SEMANA[dias[-1]]}"
    return ", ".join(DIAS_SEMANA[d] for d in dias)


def horario_valido(texto):
    """'7:30' -> '07:30'. Vazio continua vazio (turma particular). Inválido -> None."""
    texto = str(texto or "").strip().replace("h", ":").replace(".", ":")
    if not texto:
        return ""
    m = re.fullmatch(r"(\d{1,2}):?(\d{2})?", texto)
    if not m:
        return None
    hora, minuto = int(m.group(1)), int(m.group(2) or 0)
    if hora > 23 or minuto > 59:
        return None
    return f"{hora:02d}:{minuto:02d}"


def nome_da_turma(nome, horario):
    """('Mista', '07:30') -> '07:30 Mista'. Particular, sem horário: só o nome."""
    return f"{horario} {nome}".strip()


# ---------------------------------------------------------------------------
# Datas da ficha
# ---------------------------------------------------------------------------
def dias_do_mes(ano, mes):
    """Todas as datas do mês."""
    return [date(ano, mes, d) for d in range(1, calendar.monthrange(ano, mes)[1] + 1)]


def dias_de_aula(ano, mes, dias_semana):
    """Datas do mês em que a turma tem aula. Sem dia fixo (particular): o mês inteiro."""
    todos = dias_do_mes(ano, mes)
    if not dias_semana:
        return todos
    return [d for d in todos if d.weekday() in dias_semana]


def coluna_do_dia(dia):
    """date(2026,12,3) -> '03 Qui' (o cabeçalho da coluna na ficha)."""
    return f"{dia.day:02d} {DIAS_SEMANA[dia.weekday()]}"


def data_br(texto):
    """'2026-12-03' -> '03/12/2026'. Vazio -> '—'."""
    if not texto:
        return "—"
    try:
        return date.fromisoformat(str(texto)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(texto)


def aulas_desde(datas_presenca, desde):
    """Quantas presenças em `desde` ou depois (datas em texto AAAA-MM-DD). Sem data: todas."""
    if not desde:
        return len(datas_presenca)
    return sum(1 for d in datas_presenca if str(d) >= str(desde))
