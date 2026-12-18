"""Alunos: a lista com busca e o cadastro de aluno novo."""
import pandas as pd
import streamlit as st

import banco as db
import regras as r
from estilo import avisar, cabecalho, md

cabecalho("Alunos", "Toque num aluno da lista para abrir a ficha dele.")

turmas = db.obter_turmas(so_ativas=True)
rotulos = dict(zip(turmas["id"].astype(int), turmas["rotulo"]))

lista, novo = st.tabs([":material/list: Lista", ":material/person_add: Novo aluno"])

with lista:
    busca = st.text_input("Buscar pelo nome", placeholder="Digite parte do nome", key="busca_aluno")
    c1, c2 = st.columns([1.6, 1])
    filtro_turma = c1.selectbox("Turma", [0] + list(rotulos), format_func=lambda t: "Todas" if t == 0 else rotulos[t])
    inativos = c2.toggle("Mostrar inativos", key="ver_inativos")
    alunos = db.obter_alunos(so_ativos=not inativos)
    if busca.strip() and not alunos.empty:
        alunos = alunos[alunos["nome"].str.lower().str.contains(busca.strip().lower(), regex=False)]
    if filtro_turma and not alunos.empty:
        alunos = alunos[[filtro_turma in ids for ids in alunos["turma_ids"]]]
    if alunos.empty:
        st.info("Nenhum aluno encontrado. Cadastre na aba Novo aluno.", icon=":material/info:")
    else:
        alunos = alunos.reset_index(drop=True)
        tabela = pd.DataFrame({
            "Aluno": [n if a else f"{n} (inativo)" for n, a in zip(alunos["nome"], alunos["ativo"])],
            "Graduação": [r.graduacao_texto(f, g) for f, g in zip(alunos["faixa"], alunos["graus"])],
            "Última graduação": [r.data_br(d) for d in alunos["ultima_graduacao"]],
            "Turmas": alunos["turmas"],
        })
        evento = st.dataframe(tabela, hide_index=True, width="stretch", on_select="rerun",
                              selection_mode="single-row", key="tabela_alunos")
        st.caption(f"{len(tabela)} aluno{'s' if len(tabela) != 1 else ''}")
        escolhidas = evento.selection.rows if evento else []
        if escolhidas:
            st.session_state["aluno_escolhido"] = int(alunos.loc[escolhidas[0], "id"])
            st.switch_page("paginas/ficha_aluno.py")

with novo:
    with st.form(f"novo_aluno_{st.session_state.get('n_form_aluno', 0)}"):
        nome = st.text_input("Nome do aluno", max_chars=80)
        escolhidas = st.multiselect("Turmas", list(rotulos), format_func=rotulos.get, placeholder="Escolha uma ou mais")
        c1, c2 = st.columns([1.6, 1])
        faixa = c1.selectbox("Faixa atual", r.FAIXAS)
        graus = c2.selectbox("Graus", range(0, 7))
        data_grad = st.date_input("Data da última graduação", value=None, format="DD/MM/YYYY",
                                  max_value=r.hoje(), help="Deixe em branco se não souber.")
        obs = st.text_area("Observações (opcional)", height=80)
        mesmo_nome = st.checkbox("É outra pessoa com o mesmo nome de um aluno já cadastrado")
        cadastrar = st.form_submit_button("Cadastrar aluno", type="primary", icon=":material/person_add:",
                                          width="stretch")
    if cadastrar:
        try:
            if db.nome_repetido(nome) and not mesmo_nome:
                st.error("Já existe um aluno com esse nome. Se for outra pessoa, marque a caixa acima e "
                         "cadastre de novo.", icon=":material/error:")
            else:
                aluno_id = db.criar_aluno(nome, escolhidas, faixa, graus, data_grad, obs)
                st.session_state["n_form_aluno"] = st.session_state.get("n_form_aluno", 0) + 1  # form limpo
                avisar(f"{md(nome.strip())} cadastrado.")
                st.session_state["aluno_escolhido"] = aluno_id
                st.rerun()
        except db.ErroDeDados as erro:
            st.error(str(erro), icon=":material/error:")
