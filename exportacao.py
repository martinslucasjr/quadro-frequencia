"""Arquivos Excel para baixar: a ficha do mês (parecida com a de papel) e a cópia de todos os dados."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

VERMELHO = "CC2227"
FINA = Side(style="thin", color="BBBBBB")
BORDA = Border(left=FINA, right=FINA, top=FINA, bottom=FINA)


def ficha_excel(titulo, subtitulo, colunas_fixas, colunas_dias, linhas):
    """linhas: listas com os valores das colunas fixas, depois True/False por dia, depois o total."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Ficha"
    total_colunas = len(colunas_fixas) + len(colunas_dias) + 1
    ws.cell(row=1, column=1, value=titulo).font = Font(bold=True, size=14)
    ws.cell(row=2, column=1, value=subtitulo).font = Font(size=11, color="555555")
    cabecalho = list(colunas_fixas) + list(colunas_dias) + ["Total"]
    for c, texto in enumerate(cabecalho, start=1):
        cel = ws.cell(row=4, column=c, value=texto)
        cel.font = Font(bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor=VERMELHO)
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cel.border = BORDA
    for i, linha in enumerate(linhas, start=5):
        for c, valor in enumerate(linha, start=1):
            e_dia = len(colunas_fixas) < c <= len(colunas_fixas) + len(colunas_dias)
            cel = ws.cell(row=i, column=c, value=("X" if valor else "") if e_dia else valor)
            cel.border = BORDA
            if c > len(colunas_fixas):
                cel.alignment = Alignment(horizontal="center")
    larguras = [30, 22, 14] + [6] * len(colunas_dias) + [7]
    for c in range(1, total_colunas + 1):
        ws.column_dimensions[get_column_letter(c)].width = larguras[c - 1] if c <= len(larguras) else 6
    ws.row_dimensions[4].height = 30
    ws.freeze_panes = ws.cell(row=5, column=len(colunas_fixas) + 1)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def copia_excel(tabelas):
    """Um arquivo com uma aba por tabela (dict nome -> DataFrame)."""
    saida = BytesIO()
    import pandas as pd
    with pd.ExcelWriter(saida, engine="openpyxl") as escritor:
        for nome, df in tabelas.items():
            df.to_excel(escritor, sheet_name=nome[:31], index=False)
    return saida.getvalue()
