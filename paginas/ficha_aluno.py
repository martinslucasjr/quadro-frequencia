"""Ficha do aluno: graduação, frequência, histórico de graduações e edição dos dados."""
from datetime import date

import pandas as pd
import streamlit as st

import banco as db
import regras as r
from estilo import avisar, cabecalho, md, mostrar_faixa

cabecalho("Ficha do aluno")

alunos = db.obter_alunos(so_ativos=False)
if alunos.empty:
    st.info("Nenhum aluno cadastrado ainda. Cadastre na tela Alunos.", icon=":material/person_add:")
    st.stop()

ids = alunos["id"].astype(int).tolist()
nomes = {int(i): (n if a else f"{n} (inativo)") for i, n, a in zip(alunos["id"], alunos["nome"], alunos["ativo"])}
escolhido = st.session_state.get("aluno_escolhido")
indice = ids.index(escolhido) if escolhido in ids else 0
aluno_id = st.selectbox("Aluno", ids, index=indice, format_func=nomes.get)
st.session_state["aluno_escolhido"] = aluno_id
aluno = alunos[alunos["id"] == aluno_id].iloc[0]

mostrar_faixa(aluno["faixa"], aluno["graus"])
st.caption(f"Última graduação: {r.data_br(aluno['ultima_graduacao'])}  ·  Turmas: {aluno['turmas'] or 'nenhuma'}")

presencas = db.presencas_do_aluno(aluno_id)
datas = presencas["data"].tolist()
hoje = r.hoje()
inicio_mes = date(hoje.year, hoje.month, 1).isoformat()
c1, c2, c3 = st.columns(3)
c1.metric("Desde a última graduação", r.aulas_desde(datas, aluno["ultima_graduacao"]),
          help="Aulas desde a data da última graduação. Sem data, conta todas.")
c2.metric("Neste mês", r.aulas_desde(datas, inicio_mes))
c3.metric("Última aula", r.data_br(datas[0])[:5] if datas else "—")

if datas:
    st.subheader("Aulas por mês")
    meses = pd.Series([d[:7] for d in datas]).value_counts().sort_index().tail(12)
    grafico = pd.DataFrame({"Aulas": meses.values},
                           index=[f"{r.MESES[int(m[5:]) - 1][:3]}/{m[2:4]}" for m in meses.index])
    st.bar_chart(grafico, color="#CC2227", height=220, sort=False)
    with st.expander(f"Últimas presenças ({min(len(presencas), 30)})"):
        st.dataframe(pd.DataFrame({"Dia": [r.data_br(d) for d in presencas["data"].head(30)],
                                   "Turma": presencas["turma"].head(30)}), hide_index=True, width="stretch")
else:
    st.info("Nenhuma presença registrada ainda.", icon=":material/info:")

st.subheader("Graduações")
with st.expander("Registrar nova graduação", icon=":material/military_tech:"):
    with st.form(f"graduacao_{aluno_id}"):
        c1, c2 = st.columns([1.6, 1])
        faixas = r.FAIXAS
        atual = faixas.index(aluno["faixa"]) if aluno["faixa"] in faixas else 0
        faixa = c1.selectbox("Faixa", faixas, index=atual)
        graus = c2.selectbox("Graus", range(0, 7), index=min(int(aluno["graus"] or 0) + 1, r.max_graus(faixa)))
        dia = st.date_input("Data", value=hoje, max_value=hoje, format="DD/MM/YYYY")
        anot = st.text_input("Anotação (opcional)", placeholder="Ex.: exame de faixa de dezembro")
        if st.form_submit_button("Registrar graduação", type="primary", width="stretch"):
            try:
                db.registrar_graduacao(aluno_id, dia, faixa, graus, anot)
                avisar(f"Graduação registrada: {r.graduacao_texto(faixa, graus)}.", ":material/military_tech:")
                st.rerun()
            except db.ErroDeDados as erro:
                st.error(str(erro), icon=":material/error:")

historico = db.obter_graduacoes(aluno_id)
if not historico.empty:
    tabela = pd.DataFrame({
        "Data": [r.data_br(d) for d in historico["data"]],
        "Graduação": [r.graduacao_texto(f, g) for f, g in zip(historico["faixa"], historico["graus"])],
        "Anotação": historico["anotacoes"],
    })
    evento = st.dataframe(tabela, hide_index=True, width="stretch", on_select="rerun",
                          selection_mode="single-row", key=f"hist_{aluno_id}")
    linhas = evento.selection.rows if evento else []
    if linhas:
        grad = historico.iloc[linhas[0]]
        if st.button(f"Apagar a graduação de {r.data_br(grad['data'])}", icon=":material/delete:"):
            try:
                db.apagar_graduacao(int(grad["id"]))
                avisar("Graduação apagada.", ":material/delete:")
                st.rerun()
            except db.ErroDeDados as erro:
                st.error(str(erro), icon=":material/error:")
    else:
        st.caption("Para apagar uma graduação lançada errada, toque nela na lista.")

st.subheader("Dados do aluno")
turmas = db.obter_turmas()
rotulos = {int(i): (t if a else f"{t} (inativa)") for i, t, a in zip(turmas["id"], turmas["rotulo"], turmas["ativa"])}
with st.expander("Editar nome, turmas e situação", icon=":material/edit:"):
    with st.form(f"editar_{aluno_id}"):
        nome = st.text_input("Nome", value=aluno["nome"], max_chars=80)
        escolhidas = st.multiselect("Turmas", list(rotulos), default=[t for t in aluno["turma_ids"] if t in rotulos],
                                    format_func=rotulos.get)
        ativo = st.toggle("Aluno ativo", value=bool(aluno["ativo"]),
                          help="Aluno inativo some da chamada, mas o histórico continua guardado.")
        obs = st.text_area("Observações", value=aluno["observacoes"] or "", height=80)
        if st.form_submit_button("Salvar dados", type="primary", width="stretch"):
            try:
                db.salvar_aluno(aluno_id, nome, escolhidas, ativo, obs)
                avisar("Dados salvos.")
                st.rerun()
            except db.ErroDeDados as erro:
                st.error(str(erro), icon=":material/error:")

with st.expander("Apagar aluno", icon=":material/delete:"):
    st.write(f"Apaga **{md(aluno['nome'])}** junto com todas as presenças e graduações dele. Não tem volta. "
             "Se ele só parou de treinar, prefira deixar inativo.")
    certeza = st.checkbox("Sim, quero apagar este aluno e o histórico dele", key=f"certeza_{aluno_id}")
    if st.button("Apagar aluno", type="primary", disabled=not certeza, icon=":material/delete_forever:"):
        db.apagar_aluno(aluno_id)
        st.session_state.pop("aluno_escolhido", None)
        avisar("Aluno apagado.", ":material/delete:")
        st.rerun()
