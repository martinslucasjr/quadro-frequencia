"""Quadro de Frequência — presença dos alunos por turma, para o professor da Templum Fight.

É este arquivo que o Streamlit executa (streamlit run app.py). Ele prepara o
visual, confere o banco, pede a senha e monta o menu. Cada tela fica num
arquivo da pasta paginas/ (a mesma organização do Norte e do Makk Parts).
"""
import streamlit as st

import banco as db
import login
from estilo import ASSETS, NOME_APP, aplicar_estilo, mostrar_avisos, mostrar_logo

st.set_page_config(page_title=NOME_APP, page_icon=str(ASSETS / "favicon.png"), layout="centered")
aplicar_estilo()

# Telas do menu: (seção, arquivo, endereço, título, ícone).
TELAS = [
    ("Aulas", "paginas/ficha_turma.py", "ficha", "Ficha da turma", ":material/calendar_month:"),
    ("Alunos", "paginas/alunos.py", "alunos", "Alunos", ":material/groups:"),
    ("Alunos", "paginas/ficha_aluno.py", "aluno", "Ficha do aluno", ":material/badge:"),
    ("Academia", "paginas/turmas.py", "turmas", "Turmas", ":material/schedule:"),
    ("Academia", "paginas/ajustes.py", "ajustes", "Ajustes", ":material/settings:"),
]


def avisar_sem_banco():
    st.error(
        "Não foi possível conectar ao banco de dados. Tente de novo em alguns minutos. Se continuar, "
        "confira no Supabase se o projeto está ativo (projetos gratuitos são pausados depois de uma "
        "semana sem uso; é só clicar em Restore).",
        icon=":material/cloud_off:",
    )


try:
    db.garantir_banco()                                   # cria o que faltar (1x por servidor)
    cfg = login.exigir_login([t[2] for t in TELAS] + ["chamada"])
except db.ERROS_DE_CONEXAO:
    avisar_sem_banco()
    st.stop()
mostrar_logo()

paginas = {"Aulas": [st.Page("paginas/chamada.py", title="Chamada", icon=":material/how_to_reg:",
                             url_path="chamada", default=True)]}
for secao, arquivo, endereco, titulo, icone in TELAS:
    paginas.setdefault(secao, []).append(st.Page(arquivo, title=titulo, icon=icone, url_path=endereco))

pagina = st.navigation(paginas)
login.barra_lateral(cfg)

# Online sem Supabase, os dados ficam num arquivo que o Streamlit Cloud apaga ao reiniciar.
if not db.usando_supabase() and not login.no_computador():
    st.warning("Os dados estão num arquivo temporário: o Streamlit Cloud apaga tudo quando o app reinicia. "
               "Configure o Supabase nos Secrets (passo a passo no README) antes de usar para valer.",
               icon=":material/warning:")

mostrar_avisos()
try:
    pagina.run()
except db.ERROS_DE_CONEXAO:
    avisar_sem_banco()
