"""Ficha da turma: o mês inteiro, com os alunos nas linhas e os dias nas colunas (como a de papel)."""
from datetime import date

import pandas as pd
import streamlit as st

import banco as db
import regras as r
from estilo import avisar, cabecalho, seletor_mes
from exportacao import ficha_excel

cabecalho("Ficha da turma", "A ficha de presença do mês. Dá para marcar ou corrigir qualquer dia e salvar.")

turmas = db.obter_turmas(so_ativas=True)
if turmas.empty:
    st.info("Nenhuma turma ativa. Cadastre na tela Turmas.", icon=":material/info:")
    st.stop()
rotulos = dict(zip(turmas["id"].astype(int), turmas["rotulo"]))
turma_id = int(st.selectbox("Turma", list(rotulos), format_func=rotulos.get))
turma = turmas[turmas["id"] == turma_id].iloc[0]
ano, mes = seletor_mes("ficha")

inicio = date(ano, mes, 1)
fim = r.dias_do_mes(ano, mes)[-1]
presencas = db.presencas_periodo(turma_id, inicio.isoformat(), fim.isoformat())
marcadas = {(int(a), d) for a, d in zip(presencas["aluno_id"], presencas["data"])}

# Colunas: os dias de aula da turma, mais qualquer dia que já tenha presença (ex.: um sábado extra).
dias = set(r.dias_de_aula(ano, mes, r.dias_de_texto(turma["dias"])))
dias |= {date.fromisoformat(d) for d in presencas["data"]}
dias = sorted(dias)

# Linhas: os alunos ativos da turma, mais quem teve presença no mês (inativos ou de outra turma).
todos = db.obter_alunos(so_ativos=False)
com_presenca = {a for a, _ in marcadas}
linhas = todos[[(int(i) in com_presenca) or (bool(at) and turma_id in ids)
                for i, at, ids in zip(todos["id"], todos["ativo"], todos["turma_ids"])]] if not todos.empty else todos

if linhas.empty:
    st.info("Nenhum aluno nesta turma ainda. Cadastre na tela Alunos.", icon=":material/person_add:")
    st.stop()

colunas_dias = [r.coluna_do_dia(d) for d in dias]
tabela = pd.DataFrame({
    "Aluno": linhas["nome"].tolist(),
    "Graduação": [r.graduacao_texto(f, g) for f, g in zip(linhas["faixa"], linhas["graus"])],
    "Última graduação": [r.data_br(d) for d in linhas["ultima_graduacao"]],
}, index=linhas["id"].astype(int).tolist())
for d, coluna in zip(dias, colunas_dias):
    tabela[coluna] = [(int(a), d.isoformat()) in marcadas for a in tabela.index]
tabela["Total"] = tabela[colunas_dias].sum(axis=1).astype(int) if colunas_dias else 0

st.caption(f"{rotulos[turma_id]} · {r.MESES[mes - 1]} de {ano} · {len(tabela)} alunos · "
           f"{int(tabela['Total'].sum())} presenças")

config = {
    "Aluno": st.column_config.TextColumn("Aluno", pinned=True, width="medium"),
    "Graduação": st.column_config.TextColumn("Graduação", width="small"),
    "Última graduação": st.column_config.TextColumn("Última graduação", width="small"),
    "Total": st.column_config.NumberColumn("Total", width="small"),
}
for coluna in colunas_dias:
    config[coluna] = st.column_config.CheckboxColumn(coluna, width="small")

editada = st.data_editor(
    tabela, column_config=config, hide_index=True, width="stretch",
    disabled=["Aluno", "Graduação", "Última graduação", "Total"],
    key=f"ficha_{turma_id}_{ano}_{mes}",
)

c1, c2 = st.columns(2)
if c1.button("Salvar ficha", type="primary", icon=":material/save:", width="stretch"):
    novas = {(int(a), d.isoformat()) for d, coluna in zip(dias, colunas_dias)
             for a, marcado in zip(editada.index, editada[coluna]) if bool(marcado)}
    entrou, saiu = db.salvar_ficha(turma_id, [d.isoformat() for d in dias], editada.index.tolist(), novas)
    if entrou or saiu:
        avisar(f"Ficha salva: {entrou} presença(s) marcada(s) e {saiu} desmarcada(s).")
    else:
        avisar("Nada mudou na ficha.", ":material/info:")
    st.rerun()

linhas_excel = [[row["Aluno"], row["Graduação"], row["Última graduação"],
                 *[bool(row[c]) for c in colunas_dias], int(row["Total"])] for _, row in tabela.iterrows()]
academia = db.ler_config().get("academia") or "Templum Fight"
arquivo = ficha_excel(f"{academia} · Ficha de presença", f"{rotulos[turma_id]} · {r.MESES[mes - 1]} de {ano}",
                      ["Aluno", "Graduação", "Última graduação"], colunas_dias, linhas_excel)
c2.download_button("Baixar em Excel", arquivo, file_name=f"ficha_{rotulos[turma_id]}_{ano}-{mes:02d}.xlsx"
                   .replace(" ", "_").replace(":", "h"),
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   icon=":material/download:", width="stretch")
st.caption("O Excel sai com o que está salvo. Se marcou algo agora, salve antes de baixar.")
