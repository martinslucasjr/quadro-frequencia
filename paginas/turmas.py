"""Turmas: horários, dias da semana e a turma particular."""
import streamlit as st

import banco as db
import regras as r
from estilo import avisar, cabecalho

cabecalho("Turmas", "Os dias de cada turma decidem em que dias ela aparece na chamada e na ficha.")

TODOS_DIAS = list(range(7))


def formulario(chave, nome="", horario="", dias=None, particular=False, ativa=True, nova=False):
    with st.form(chave):
        c1, c2 = st.columns([2, 1])
        nome = c1.text_input("Nome", value=nome, max_chars=60, placeholder="Ex.: Iniciantes")
        horario = c2.text_input("Horário", value=horario, max_chars=5, placeholder="18:00")
        dias = st.pills("Dias da semana", TODOS_DIAS, default=dias if dias is not None else r.SEG_A_SEX,
                        selection_mode="multi", format_func=lambda d: r.DIAS_SEMANA[d])
        c3, c4 = st.columns(2)
        particular = c3.checkbox("Particular (sem horário fixo)", value=particular)
        ativa = True if nova else c4.checkbox("Ativa", value=ativa)
        enviar = st.form_submit_button("Criar turma" if nova else "Salvar", type="primary", width="stretch")
    return enviar, nome, horario, dias or [], particular, ativa


with st.expander("Nova turma", icon=":material/add:"):
    contador = st.session_state.get("n_form_turma", 0)
    enviar, nome, horario, dias, particular, _ = formulario(f"nova_turma_{contador}", nova=True)
    if enviar:
        try:
            db.criar_turma(nome, horario, dias, particular)
            st.session_state["n_form_turma"] = contador + 1
            avisar("Turma criada.")
            st.rerun()
        except db.ErroDeDados as erro:
            st.error(str(erro), icon=":material/error:")

turmas = db.obter_turmas()
for turma in turmas.itertuples():
    dias_turma = r.dias_de_texto(turma.dias)
    resumo = "Particular" if turma.particular else r.dias_legiveis(dias_turma)
    titulo = f"{turma.rotulo}  ·  {resumo}" + ("" if turma.ativa else "  ·  inativa")
    with st.expander(titulo):
        enviar, nome, horario, dias, particular, ativa = formulario(
            f"turma_{turma.id}", turma.nome, turma.horario, dias_turma, bool(turma.particular), bool(turma.ativa))
        if enviar:
            try:
                db.salvar_turma(turma.id, nome, horario, dias, particular, ativa)
                avisar("Turma salva.")
                st.rerun()
            except db.ErroDeDados as erro:
                st.error(str(erro), icon=":material/error:")
        if st.button("Apagar turma", key=f"apagar_{turma.id}", icon=":material/delete:"):
            resultado = db.apagar_turma(turma.id)
            if resultado == "desativada":
                avisar("A turma tem presenças guardadas, então foi só desativada.", ":material/info:")
            else:
                avisar("Turma apagada.", ":material/delete:")
            st.rerun()
