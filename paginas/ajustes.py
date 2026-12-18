"""Ajustes: nome da academia e do professor, troca de senha e cópia dos dados."""
import streamlit as st

import banco as db
import login
import regras as r
from estilo import avisar, cabecalho
from exportacao import copia_excel

cabecalho("Ajustes")
cfg = db.ler_config()

st.subheader("Academia")
with st.form("academia"):
    academia = st.text_input("Nome da academia", value=cfg.get("academia") or "Templum Fight", max_chars=60)
    nome = st.text_input("Nome do professor", value=cfg.get("nome") or "", max_chars=40)
    if st.form_submit_button("Salvar", type="primary"):
        db.salvar_config(academia=academia.strip() or "Templum Fight", nome=nome.strip())
        avisar("Salvo.")
        st.rerun()

st.subheader("Trocar a senha")
with st.form("senha", clear_on_submit=True):
    atual = st.text_input("Senha atual", type="password", autocomplete="current-password")
    nova = st.text_input("Senha nova", type="password", autocomplete="new-password",
                         help=f"Pelo menos {login.TAMANHO_MINIMO_SENHA} caracteres.")
    confirmacao = st.text_input("Repita a senha nova", type="password", autocomplete="new-password")
    if st.form_submit_button("Trocar senha"):
        erro = login.trocar_senha(atual, nova, confirmacao)
        if erro:
            st.error(erro, icon=":material/error:")
        else:
            avisar("Senha trocada. Outros aparelhos vão pedir a senha nova.", ":material/lock:")
            st.rerun()

st.subheader("Cópia dos dados")
st.caption("Um arquivo Excel com alunos, turmas, graduações e presenças. Bom para guardar de vez em quando.")
st.download_button("Baixar cópia em Excel", copia_excel(db.dados_para_copia()),
                   file_name=f"frequencia_copia_{r.hoje().isoformat()}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   icon=":material/download:")

st.subheader("Onde ficam os dados")
st.caption(db.onde_ficam_os_dados())
