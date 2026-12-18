"""Chamada: escolhe a turma do dia, toca no nome de quem veio e salva."""
from datetime import datetime, timedelta

import streamlit as st

import banco as db
import regras as r
from estilo import avisar, cabecalho

cabecalho("Chamada", "Escolha a turma, marque quem veio e salve.")

dia = st.date_input("Dia", value=r.hoje(), max_value=r.hoje(), format="DD/MM/YYYY")
turmas = db.turmas_do_dia(dia)
if turmas.empty:
    st.info(f"Nenhuma turma tem aula na {r.DIAS_SEMANA_LONGOS[dia.weekday()]}. Os dias de cada turma "
            "ficam na tela Turmas.", icon=":material/event_busy:")
    st.stop()

contagem = db.resumo_do_dia(dia.isoformat())["por_turma"]


def turma_da_hora():
    """No dia de hoje, já abre na turma do horário mais próximo (até 30 min antes de começar)."""
    if dia != r.hoje():
        return 0
    limite = (datetime.now(r.FUSO) + timedelta(minutes=30)).strftime("%H:%M")
    escolhida = 0
    for i, (horario, particular) in enumerate(zip(turmas["horario"], turmas["particular"])):
        if not particular and horario and horario <= limite:
            escolhida = i
    return escolhida


rotulos = dict(zip(turmas["id"], turmas["rotulo"]))


def com_contagem(turma_id):
    n = contagem.get(int(turma_id), 0)
    return f"{rotulos[turma_id]}  ·  {n} presente{'s' if n != 1 else ''}" if n else rotulos[turma_id]


turma_id = st.selectbox("Turma", turmas["id"].tolist(), index=turma_da_hora(), format_func=com_contagem)
turma_id = int(turma_id)

alunos = db.alunos_da_turma(turma_id)
presentes = db.presentes_no_dia(turma_id, dia)
todos = db.obter_alunos()
da_turma = set(alunos["id"].astype(int)) if not alunos.empty else set()
outros = todos[~todos["id"].isin(da_turma)] if not todos.empty else todos
nomes_outros = dict(zip(outros["id"].astype(int), outros["nome"])) if not outros.empty else {}
visitantes_hoje = [a for a in presentes if a in nomes_outros]

chave = f"{turma_id}_{dia.isoformat()}"
with st.form(f"chamada_{chave}", border=False):
    with st.container(key="chamada"):
        if alunos.empty:
            st.info("Ninguém cadastrado nesta turma ainda. Cadastre os alunos na tela Alunos.",
                    icon=":material/person_add:")
        marcados = []
        for linha in alunos.itertuples():
            rotulo = f"{linha.nome}  ·  {r.graduacao_texto(linha.faixa, linha.graus)}"
            if st.checkbox(rotulo, value=int(linha.id) in presentes, key=f"p_{chave}_{linha.id}"):
                marcados.append(int(linha.id))
    extras = st.multiselect(
        "Aluno de outra turma (reposição ou aula experimental)", list(nomes_outros),
        default=visitantes_hoje, format_func=lambda a: nomes_outros[a], placeholder="Ninguém",
        key=f"extras_{chave}")
    salvar = st.form_submit_button("Salvar chamada", type="primary", icon=":material/save:", width="stretch")

if salvar:
    lista = set(marcados) | {int(a) for a in extras}
    novas, tiradas = db.salvar_chamada(turma_id, dia, lista)
    total = len(lista)
    texto = f"Chamada salva: {total} presente{'s' if total != 1 else ''} em {rotulos[turma_id]}."
    if tiradas:
        texto += f" {tiradas} desmarcado{'s' if tiradas != 1 else ''}."
    avisar(texto)
    st.rerun()

if not alunos.empty:
    st.caption(f"{len(presentes & da_turma)} de {len(da_turma)} alunos da turma com presença salva neste dia.")
