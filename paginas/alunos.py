"""Alunos: a lista com busca, o cadastro de um aluno e o cadastro em massa
(lista colada ou planilha), do mesmo jeito da Lista de SKUs do Makk Parts."""
import pandas as pd
import streamlit as st

import banco as db
import importacao
import regras as r
from estilo import avisar, cabecalho, md

MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

st.session_state.setdefault("n_form_massa", 0)
st.session_state.setdefault("n_importacao", 0)

cabecalho("Alunos", "Toque num aluno da lista para abrir a ficha dele.")

turmas = db.obter_turmas(so_ativas=True)
rotulos = dict(zip(turmas["id"].astype(int), turmas["rotulo"]))


def contar(n, singular, plural):
    """contar(1, "aluno", "alunos") -> "1 aluno"; contar(3, ...) -> "3 alunos"."""
    return f"{n} {singular if n == 1 else plural}"


@st.cache_data(max_entries=4, show_spinner="Lendo a planilha…")
def abas_da_planilha(conteudo):
    """Guardado pelo conteúdo do arquivo: a planilha não é relida a cada toque na tela."""
    return importacao.abas_da_planilha(conteudo)


@st.cache_data(max_entries=2, show_spinner=False)
def modelo_excel(rotulos_turmas):
    """Guardado pela lista de turmas: o modelo só é montado de novo quando as turmas mudam."""
    return importacao.modelo_excel(pd.DataFrame({"rotulo": list(rotulos_turmas)}))


def nomes_cadastrados():
    """Nome simplificado -> nome como está no app, de todos os alunos (ativos e inativos)."""
    todos = db.obter_alunos(so_ativos=False)
    if todos.empty:
        return {}
    return {importacao.chave_nome(n): n for n in todos["nome"].astype(str)}


def cadastrar_varios(registros, mensagem_extra=""):
    """Grava os alunos, avisa o resultado e limpa os campos."""
    try:
        entraram = db.criar_alunos_lote(registros)
    except db.ErroDeDados as erro:
        st.error(str(erro), icon=":material/error:")
        return False
    avisar(f"{contar(entraram, 'aluno cadastrado', 'alunos cadastrados')}.{mensagem_extra}",
           ":material/group_add:")
    st.session_state["n_form_massa"] += 1  # chaves novas = campos limpos
    return True


@st.dialog("Alguns nomes já estão cadastrados")
def confirmar_repetidos(novos, repetidos, comum):
    """Pergunta o que fazer com os nomes que já existem. Pode ser a mesma pessoa ou alguém com o mesmo nome."""
    st.markdown(f"{'Este nome já está' if len(repetidos) == 1 else f'Estes {len(repetidos)} nomes já estão'} "
                "no app:")
    st.dataframe(pd.DataFrame({"Aluno": repetidos}), hide_index=True, width="stretch",
                 height=min(38 + 35 * len(repetidos), 250))
    st.caption("Se for a mesma pessoa, cadastre só os novos. Cadastre todos só se forem outras pessoas "
               "com o mesmo nome.")
    c1, c2 = st.columns(2)
    if c1.button(f"Só os novos ({len(novos)})", type="primary", width="stretch", disabled=not novos):
        qtd = len(repetidos)
        sobra = (f" {qtd} já {'estava' if qtd == 1 else 'estavam'} no app e não "
                 f"{'entrou' if qtd == 1 else 'entraram'} de novo.")
        if cadastrar_varios([{**comum, "nome": n} for n in novos], sobra):
            st.rerun()
    if c2.button(f"Todos ({len(novos) + len(repetidos)})", width="stretch"):
        if cadastrar_varios([{**comum, "nome": n} for n in novos + repetidos]):
            st.rerun()
    if st.button("Cancelar", width="stretch"):
        st.rerun()


lista, novo, varios, planilha = st.tabs([":material/list: Lista", ":material/person_add: Novo aluno",
                                         ":material/group_add: Vários", ":material/upload_file: Planilha"])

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
        st.info("Nenhum aluno encontrado. Cadastre um na aba Novo aluno, ou vários de uma vez nas abas Vários e "
                "Planilha.", icon=":material/info:")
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

# ---------------------------------------------------------------- vários de uma vez: lista colada
with varios:
    versao = st.session_state["n_form_massa"]
    st.markdown("Cole uma **lista de nomes**, um por linha, do jeito que vem de uma coluna do Excel ou de uma "
                "lista do WhatsApp. Vírgula, ponto e vírgula e tabulação também separam.")
    texto = st.text_area("Nomes dos alunos", key=f"nomes_colados_{versao}", height=180,
                         placeholder="Ana Souza\nBruno Lima\nCarla Mendes")
    turmas_massa = st.multiselect("Turmas", list(rotulos), format_func=rotulos.get, key=f"turmas_massa_{versao}",
                                  placeholder="Escolha uma ou mais", help="Vale para todos os alunos desta vez.")
    c1, c2 = st.columns([1.6, 1])
    faixa_massa = c1.selectbox("Faixa atual", r.FAIXAS, key=f"faixa_massa_{versao}",
                               help="Vale para todos. Quem tiver outra faixa, corrija depois na ficha do aluno.")
    graus_massa = c2.selectbox("Graus", range(0, r.max_graus(faixa_massa) + 1), key=f"graus_massa_{versao}")
    data_massa = st.date_input("Data da última graduação", value=None, format="DD/MM/YYYY", max_value=r.hoje(),
                               key=f"data_massa_{versao}", help="Deixe em branco se não souber.")

    colagem = importacao.nomes_do_texto(texto)
    existentes = nomes_cadastrados()
    novos = [n for n in colagem["nomes"] if importacao.chave_nome(n) not in existentes]
    # Já estão no app: ao tocar em Cadastrar, a janela pergunta se entram de novo.
    repetidos = [n for n in colagem["nomes"] if importacao.chave_nome(n) in existentes]
    if colagem["nomes"]:
        partes = [f"**{contar(len(colagem['nomes']), 'nome reconhecido', 'nomes reconhecidos')}**: "
                  f"{contar(len(novos), 'novo', 'novos')}"]
        if repetidos:
            partes.append(f"{len(repetidos)} já {'está' if len(repetidos) == 1 else 'estão'} no app "
                          "(o app pergunta se entra de novo)")
        if colagem["repetidos"]:
            partes.append(f"{contar(colagem['repetidos'], 'repetido', 'repetidos')} na colagem, contado uma vez só")
        st.markdown(", ".join(partes) + ".")
        if colagem["titulo"]:
            st.caption(f"A primeira linha (“{colagem['titulo']}”) parece o título da coluna e foi ignorada.")
        if colagem["curtos"]:
            st.caption(f"{contar(len(colagem['curtos']), 'nome tem', 'nomes têm')} uma palavra só, como "
                       f"“{colagem['curtos'][0]}”. Dá para completar depois na ficha do aluno.")
        with st.expander("Ver os nomes reconhecidos"):
            st.dataframe(
                pd.DataFrame({"Aluno": colagem["nomes"],
                              "No app?": ["Já existe" if importacao.chave_nome(n) in existentes else "Novo"
                                          for n in colagem["nomes"]]}),
                hide_index=True, width="stretch", height=min(38 + 35 * len(colagem["nomes"]), 300),
            )
    if not turmas_massa and colagem["nomes"]:
        st.caption("Sem turma, os alunos não aparecem na chamada. Dá para escolher a turma depois na ficha.")
    rotulo_botao = f"Cadastrar {contar(len(colagem['nomes']), 'aluno', 'alunos')}" if colagem["nomes"] \
        else "Cadastrar alunos"
    if st.button(rotulo_botao, type="primary", icon=":material/group_add:", width="stretch"):
        comum = {"turma_ids": turmas_massa, "faixa": faixa_massa, "graus": graus_massa,
                 "data_graduacao": data_massa, "observacoes": ""}
        if not colagem["nomes"]:
            st.error("Cole pelo menos um nome.", icon=":material/error:")
        elif repetidos:
            confirmar_repetidos(novos, repetidos, comum)
        elif cadastrar_varios([{**comum, "nome": n} for n in novos]):
            st.rerun()

# ---------------------------------------------------------------- importação de planilha
with planilha:
    st.markdown(
        "Envie uma planilha **.xlsx** com um aluno por linha. O app acha as colunas pelo título: **Nome** "
        "(obrigatória), **Turma**, **Faixa** ou **Graduação**, **Graus** e **Data da última graduação**."
    )
    st.download_button(
        "Baixar modelo", data=modelo_excel(tuple(turmas["rotulo"].astype(str))), file_name="modelo_alunos_templum.xlsx",
        mime=MIME_XLSX, icon=":material/download:", on_click="ignore", width="stretch",
    )
    st.caption("A ficha de papel passada para o Excel, com uma aba por turma, também funciona.")

    versao_importacao = st.session_state["n_importacao"]
    arquivo = st.file_uploader("Planilha .xlsx", type=["xlsx"], key=f"importar_alunos_{versao_importacao}")
    if arquivo is not None:
        conteudo = arquivo.getvalue()
        try:
            abas = abas_da_planilha(conteudo)
            aba = abas[0]
            if len(abas) > 1:
                aba = st.selectbox("Aba da planilha", abas, index=importacao.aba_sugerida(abas),
                                   key=f"aba_importacao_{versao_importacao}")
            padrao = st.multiselect(
                "Turma de quem está sem turma na planilha", list(rotulos), format_func=rotulos.get,
                key=f"turma_padrao_{versao_importacao}", placeholder="Nenhuma",
                help="Útil quando cada aba é uma turma: escolha a turma desta aba.")
            resultado = importacao.ler_planilha(conteudo, aba, turmas, padrao)
        except importacao.ErroPlanilha as erro:
            st.error(str(erro), icon=":material/error:")
        except Exception as erro:  # arquivo corrompido ou formato inesperado
            st.error(f"Não foi possível ler a planilha ({erro}). Tente o modelo, que tem o formato certo.",
                     icon=":material/error:")
        else:
            registros = resultado["registros"]
            existentes = nomes_cadastrados()
            ja_tem = [reg for reg in registros if importacao.chave_nome(reg["nome"]) in existentes]
            m1, m2, m3 = st.columns(3)
            m1.metric("Na planilha", len(registros), border=True)
            m2.metric("Novos", len(registros) - len(ja_tem), border=True)
            m3.metric("Já no app", len(ja_tem), border=True,
                      help="Quem já está no app fica como está: nada é apagado nem mudado.")
            for aviso in resultado["avisos"]:
                st.warning(aviso, icon=":material/warning:")

            if not registros:
                st.info("A planilha não tem nenhum aluno preenchido.", icon=":material/inbox:")
            else:
                previa = pd.DataFrame({
                    "Aluno": [reg["nome"] for reg in registros],
                    "No app?": ["Já existe" if importacao.chave_nome(reg["nome"]) in existentes else "Novo"
                                for reg in registros],
                    "Graduação": [r.graduacao_texto(reg["faixa"], reg["graus"]) for reg in registros],
                    "Última graduação": [r.data_br(reg["data_graduacao"].isoformat()) if reg["data_graduacao"]
                                         else "" for reg in registros],
                    "Turmas": [", ".join(rotulos.get(t, "?") for t in reg["turma_ids"]) for reg in registros],
                })
                st.dataframe(previa, hide_index=True, width="stretch", placeholder="—",
                             height=min(38 + 35 * len(previa), 360))
                sem_turma = sum(1 for reg in registros if not reg["turma_ids"])
                if sem_turma:
                    st.caption(f"{contar(sem_turma, 'aluno está', 'alunos estão')} sem turma e não "
                               f"{'aparece' if sem_turma == 1 else 'aparecem'} na chamada. Escolha a turma acima "
                               "ou depois, na ficha.")
                incluir_iguais = False
                if ja_tem:
                    incluir_iguais = st.checkbox(
                        f"Cadastrar também {'o nome' if len(ja_tem) == 1 else f'os {len(ja_tem)} nomes'} que já "
                        f"{'existe' if len(ja_tem) == 1 else 'existem'} (são outras pessoas)",
                        key=f"incluir_iguais_{versao_importacao}")
                entram = registros if incluir_iguais else \
                    [reg for reg in registros if importacao.chave_nome(reg["nome"]) not in existentes]
                if st.button(f"Cadastrar {contar(len(entram), 'aluno', 'alunos')}", type="primary",
                             icon=":material/upload:", width="stretch", disabled=not entram):
                    ficaram = len(registros) - len(entram)
                    extra = f" {ficaram} já {'estava' if ficaram == 1 else 'estavam'} no app." if ficaram else ""
                    if cadastrar_varios(entram, extra):
                        st.session_state["n_importacao"] += 1
                        st.rerun()
