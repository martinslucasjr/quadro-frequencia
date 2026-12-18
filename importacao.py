"""Cadastro de alunos em massa, do mesmo jeito da Lista de SKUs do Makk Parts.

Dois caminhos:

1. Lista colada: um nome por linha, do jeito que vem de uma coluna do Excel ou de
   uma lista do WhatsApp (nomes_do_texto). Turma, faixa e graus valem para todos.
2. Planilha .xlsx: uma linha por aluno, com títulos na primeira linha (ou numa das
   10 primeiras). O app acha as colunas pelo título: Nome (obrigatória), Turma,
   Faixa (ou Graduação), Graus e Data da última graduação. Dá para usar a ficha
   de papel passada para o Excel, com uma aba por turma.

As funções daqui só leem e conferem. Quem grava no banco é o banco.py.
"""
import re
import unicodedata
from datetime import date, datetime
from io import BytesIO

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

import regras as r

LIMITE_LINHAS = 2000


class ErroPlanilha(Exception):
    """Problema na planilha, com uma mensagem pronta para mostrar na tela."""


def simplificar(texto):
    """'  Graduação ATUAL ' -> 'graduacao atual': sem acento, minúsculo, espaços simples."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().casefold()


def vazio(valor):
    """True para célula vazia (None, NaN, texto em branco)."""
    try:
        if pd.isna(valor):
            return True
    except (TypeError, ValueError):
        pass
    texto = str(valor).strip()
    return not texto or texto.lower() == "nan"


def chave_nome(nome):
    """Para comparar nomes: 'joão  SILVA' e 'Joao Silva' são o mesmo."""
    return simplificar(nome)


def limpar_nome(texto):
    """Tira espaços sobrando e a numeração da frente ('1. ', '2) ', '3 - ')."""
    nome = re.sub(r"\s+", " ", str(texto or "")).strip()
    nome = re.sub(r"^\d{1,4}\s*[.)\-–ºª°]\s*", "", nome)
    return nome.strip(" .-–")


# ---------------------------------------------------------------------------
# Lista colada
# ---------------------------------------------------------------------------
# Quebra de linha (uma coluna copiada do Excel), tabulação, vírgula ou ponto e vírgula.
SEPARADORES_COLAGEM = re.compile(r"[\r\n\t,;]+")
TITULOS_COLAGEM = {"nome", "nomes", "aluno", "alunos", "aluna", "alunas", "nome do aluno", "nome da aluna",
                   "nome completo", "nomes dos alunos", "lista de alunos"}


def nomes_do_texto(texto):
    """Lê uma lista de nomes colada num campo de texto.

    Devolve um dicionário com:
    - nomes: na ordem em que vieram, sem repetir (maiúsculas e acentos não contam);
    - repetidos: quantos apareceram mais de uma vez na colagem;
    - titulo: o título ignorado na primeira linha ('Nome', por exemplo), ou '';
    - curtos: nomes de uma palavra só, que podem estar incompletos.
    """
    partes = [limpar_nome(p) for p in SEPARADORES_COLAGEM.split(str(texto or ""))]
    partes = [p for p in partes if p and any(c.isalpha() for c in p)]
    titulo = partes.pop(0) if partes and simplificar(partes[0]) in TITULOS_COLAGEM else ""
    nomes, vistos = [], set()
    for nome in partes:
        if chave_nome(nome) not in vistos:
            vistos.add(chave_nome(nome))
            nomes.append(nome)
    return {
        "nomes": nomes,
        "repetidos": len(partes) - len(nomes),
        "titulo": titulo,
        "curtos": [n for n in nomes if " " not in n],
    }


# ---------------------------------------------------------------------------
# Reconhecer faixa, graus, data e turma escritos de jeitos diferentes
# ---------------------------------------------------------------------------
_FAIXAS_SIMPLES = {simplificar(f): f for f in r.FAIXAS}


def reconhecer_faixa(texto):
    """'faixa azul 2 graus' -> ('Azul', 2); 'cinza/branca' -> ('Cinza e branca', None).

    Devolve (faixa, graus). faixa None quando não reconhece; graus None quando não veio número.
    """
    t = simplificar(texto)
    if not t:
        return None, None
    numeros = re.findall(r"\d+", t)
    graus = int(numeros[0]) if numeros else None
    t = re.sub(r"\d+", " ", t)
    t = re.sub(r"\b(faixa|graus?|gr)\b", " ", t.replace("°", " "))
    t = re.sub(r"[/\-–_+,.]", " e ", t)
    palavras = [p for p in t.split() if p not in {"e", "o", "a", "de", "da", "com"}]
    if not palavras:
        return None, graus
    candidato = " e ".join(palavras[:2])
    faixa = _FAIXAS_SIMPLES.get(candidato) or _FAIXAS_SIMPLES.get(palavras[0])
    return faixa, graus


def reconhecer_data(valor):
    """Data da última graduação: data do Excel, '15/03/2024', '03/2024', 'mar/2024' ou '2024'.

    Mês e ano viram o dia 1º; só o ano vira 1º de janeiro. Devolve (date ou None, ok).
    ok False quando a célula tinha algo que não deu para ler.
    """
    if vazio(valor):
        return None, True
    if isinstance(valor, datetime):
        return valor.date(), True
    if isinstance(valor, date):
        return valor, True
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        numero = int(valor)
        if 1900 <= numero <= 2100:
            return date(numero, 1, 1), True
        if 20000 <= numero <= 80000:  # número de série de data do Excel
            return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=numero)).date(), True
        return None, False
    t = simplificar(valor)
    for padrao in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(t[:10], padrao).date(), True
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[/\-.](\d{4})", t)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1), True
    meses = [simplificar(n)[:3] for n in r.MESES]
    m = re.fullmatch(r"([a-z]{3})[a-z]*[/\- ]*(de )?(\d{4})", t)
    if m and m.group(1) in meses:
        return date(int(m.group(3)), meses.index(m.group(1)) + 1, 1), True
    if re.fullmatch(r"\d{4}", t) and 1900 <= int(t) <= 2100:
        return date(int(t), 1, 1), True
    return None, False


def _sem_hora(texto):
    return simplificar(re.sub(r"\b\d{1,2}\s*[:h]\s*\d{0,2}\b", " ", str(texto or "")))


def _horario(texto):
    m = re.search(r"\b(\d{1,2})\s*[:h]\s*(\d{2})?\b", str(texto or ""))
    return f"{int(m.group(1)):02d}:{m.group(2) or '00'}" if m else ""


def reconhecer_turmas(texto, turmas):
    """'20:00 Iniciantes; Kids' -> ([ids], [partes não reconhecidas]).

    turmas: o DataFrame de banco.obter_turmas() (colunas id, nome, horario, rotulo).
    Várias turmas na mesma célula vão separadas por ponto e vírgula, vírgula ou quebra de linha.
    Só o nome serve quando só uma turma tem esse nome (Kids, Feminino); quando há mais de uma
    (Iniciantes às 16h e às 20h), o horário desempata.
    """
    if vazio(texto) or turmas is None or turmas.empty:
        return [], ([] if vazio(texto) else [str(texto).strip()])
    lista = [(int(i), simplificar(rot), _sem_hora(n), str(h or ""))
             for i, rot, n, h in zip(turmas["id"], turmas["rotulo"], turmas["nome"], turmas["horario"])]
    ids, erradas = [], []
    for parte in re.split(r"[;,\n]+", str(texto)):
        parte = parte.strip()
        if not parte:
            continue
        alvo, nome, hora = simplificar(parte), _sem_hora(parte), _horario(parte)
        achou = [i for i, rot, _, _ in lista if rot == alvo]
        if not achou and nome:
            achou = [i for i, _, n, h in lista if n == nome and (not hora or h == hora)]
        if not achou and nome:  # 'intermediarios' acha 'Intermediários/avançados'
            achou = [i for i, _, n, h in lista if nome in n and (not hora or h == hora)]
        if len(achou) == 1:
            if achou[0] not in ids:
                ids.append(achou[0])
        else:
            erradas.append(parte)
    return ids, erradas


# ---------------------------------------------------------------------------
# Planilha
# ---------------------------------------------------------------------------
def papel_da_coluna(titulo):
    """Diz o que uma coluna guarda olhando só o título dela."""
    t = simplificar(titulo)
    if not t or any(p in t for p in ("nasc", "telefone", "celular", "respons", "mail", "whats", "cpf",
                                         "idade", "endere", "contato")):
        return None
    if t.startswith("obs") or "observ" in t:
        return "observacoes"
    if "ultima" in t or "data" in t or "desde" in t:
        return "data_graduacao"
    if t in {"grau", "graus", "grau atual", "graus atuais", "n de graus", "no de graus", "qtd de graus"}:
        return "graus"
    if "faixa" in t or "gradua" in t:
        return "faixa"
    if "turma" in t or "horario" in t:
        return "turma"
    if "nome" in t or "aluno" in t or "aluna" in t or t == "atleta":
        return "nome"
    return None


def abas_da_planilha(conteudo):
    try:
        return pd.ExcelFile(BytesIO(conteudo)).sheet_names
    except Exception as erro:
        raise ErroPlanilha(
            "Não consegui abrir o arquivo. Confira se é uma planilha .xlsx "
            "(no Google Sheets: Arquivo → Fazer download → Microsoft Excel)."
        ) from erro


def aba_sugerida(abas):
    """A aba Alunos do modelo, se existir; senão, a primeira."""
    for indice, nome in enumerate(abas):
        if simplificar(nome) == "alunos":
            return indice
    return 0


def _achar_titulos(bruto):
    """Procura, nas 10 primeiras linhas, a linha de títulos que tem uma coluna de nome."""
    for i in range(min(10, len(bruto))):
        papeis = {}
        for j, valor in enumerate(bruto.iloc[i].tolist()):
            papel = papel_da_coluna(valor)
            if papel and papel not in papeis:
                papeis[papel] = j
        if "nome" in papeis:
            return i, papeis
    return None, {}


def _contar(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def ler_planilha(conteudo, aba, turmas, turmas_padrao=()):
    """Lê a aba escolhida e devolve {"registros", "avisos", "colunas"}.

    registros: um dicionário por aluno, pronto para banco.criar_alunos_lote:
    nome, turma_ids, faixa, graus, data_graduacao (date ou None), observacoes.
    turmas_padrao: turmas de quem não tem turma na planilha (ex.: uma aba por turma).
    """
    try:
        bruto = pd.read_excel(BytesIO(conteudo), sheet_name=aba, header=None, dtype=object)
    except Exception as erro:
        raise ErroPlanilha(f"Não consegui ler a aba “{aba}”.") from erro
    if bruto.empty:
        raise ErroPlanilha(f"A aba “{aba}” está vazia.")
    linha_titulos, colunas = _achar_titulos(bruto)
    if linha_titulos is None:
        raise ErroPlanilha(
            f"Não achei a coluna de nome na aba “{aba}”. Uma das primeiras linhas precisa ter os títulos "
            "das colunas, e um deles com a palavra Nome ou Aluno (como no modelo)."
        )
    corpo = bruto.iloc[linha_titulos + 1:].dropna(how="all")  # linhas só formatadas, sem nada escrito
    if len(corpo) > LIMITE_LINHAS:
        raise ErroPlanilha(f"A aba tem mais de {LIMITE_LINHAS} linhas. Divida a planilha em partes menores.")

    def celula(valores, papel):
        j = colunas.get(papel)
        return valores[j] if j is not None and j < len(valores) else None

    registros, vistos = [], set()
    repetidos, faixas_erradas, graus_errados, datas_erradas, datas_futuras = [], [], [], [], []
    turmas_erradas, sem_nome = set(), 0
    hoje = r.hoje()
    for _, linha in corpo.iterrows():
        valores = linha.tolist()
        nome = limpar_nome(celula(valores, "nome")) if not vazio(celula(valores, "nome")) else ""
        if not nome or not any(c.isalpha() for c in nome):
            if any(not vazio(v) for v in valores):
                sem_nome += 1
            continue
        if chave_nome(nome) in vistos:
            repetidos.append(nome)
            continue
        vistos.add(chave_nome(nome))

        faixa, graus = "Branca", 0
        escrita = celula(valores, "faixa")
        if not vazio(escrita):
            achada, graus_na_faixa = reconhecer_faixa(escrita)
            if achada:
                faixa, graus = achada, graus_na_faixa or 0
            else:
                faixas_erradas.append(f"{nome} (“{str(escrita).strip()}”)")
        escrita_graus = celula(valores, "graus")
        if not vazio(escrita_graus):
            numeros = re.findall(r"\d+", str(escrita_graus))
            if numeros:
                graus = int(numeros[0])
        if graus > r.max_graus(faixa):
            graus_errados.append(f"{nome} ({faixa} com {graus})")
            graus = 0

        data_grad, ok = reconhecer_data(celula(valores, "data_graduacao"))
        if not ok:
            datas_erradas.append(f"{nome} (“{str(celula(valores, 'data_graduacao')).strip()}”)")
        elif data_grad and data_grad > hoje:
            datas_futuras.append(nome)
            data_grad = None

        turma_ids, erradas = reconhecer_turmas(celula(valores, "turma"), turmas)
        turmas_erradas.update(erradas)
        if not turma_ids:
            turma_ids = list(turmas_padrao)

        obs = celula(valores, "observacoes")
        registros.append({
            "nome": nome, "turma_ids": turma_ids, "faixa": faixa, "graus": graus,
            "data_graduacao": data_grad, "observacoes": "" if vazio(obs) else str(obs).strip(),
        })

    avisos = []
    if repetidos:
        inicio = "1 nome aparece" if len(repetidos) == 1 else f"{len(repetidos)} nomes aparecem"
        avisos.append(f"{inicio} mais de uma vez na planilha e entra uma vez só: {', '.join(repetidos)}.")
    if faixas_erradas:
        avisos.append("Faixa não reconhecida, vai entrar como Branca: " + ", ".join(faixas_erradas)
                      + ". Corrija depois na ficha do aluno.")
    if graus_errados:
        avisos.append("Graus acima do máximo da faixa, vão entrar como 0: " + ", ".join(graus_errados) + ".")
    if datas_erradas:
        avisos.append("Data da última graduação não reconhecida, vai ficar em branco: "
                      + ", ".join(datas_erradas) + ". Use 15/03/2024, 03/2024 ou só o ano.")
    if datas_futuras:
        avisos.append("Data da última graduação no futuro, vai ficar em branco: " + ", ".join(datas_futuras) + ".")
    if turmas_erradas:
        avisos.append("Turma não reconhecida: " + ", ".join(sorted(turmas_erradas))
                      + ". Escreva como na tela Turmas, por exemplo “20:00 Iniciantes”.")
    if sem_nome:
        avisos.append(f"{_contar(sem_nome, 'linha sem nome foi ignorada', 'linhas sem nome foram ignoradas')}.")
    return {"registros": registros, "avisos": avisos, "colunas": sorted(colunas)}


def modelo_excel(turmas):
    """Planilha modelo vazia, com listas de escolha em Turma, Faixa e Graus."""
    livro = Workbook()
    aba = livro.active
    aba.title = "Alunos"
    titulos = ["Nome do aluno", "Turma", "Faixa", "Graus", "Data da última graduação", "Observações"]
    aba.append(titulos)
    for celula in aba[1]:
        celula.font = Font(bold=True, color="FFFFFF")
        celula.fill = PatternFill("solid", fgColor="CC2227")
    for coluna, largura in zip("ABCDEF", (34, 28, 18, 8, 24, 36)):
        aba.column_dimensions[coluna].width = largura
    aba.freeze_panes = "A2"
    for linha in range(2, LIMITE_LINHAS + 2):
        aba.cell(row=linha, column=5).number_format = "DD/MM/YYYY"

    # As listas ficam numa aba escondida: a lista de turmas passa do limite de 255 letras.
    listas = livro.create_sheet("Listas")
    rotulos = [] if turmas is None or turmas.empty else turmas["rotulo"].astype(str).tolist()
    for i, rotulo in enumerate(rotulos, start=1):
        listas.cell(row=i, column=1, value=rotulo)
    for i, faixa in enumerate(r.FAIXAS, start=1):
        listas.cell(row=i, column=2, value=faixa)
    listas.sheet_state = "hidden"

    ultima = LIMITE_LINHAS + 1
    if rotulos:
        # A lista ajuda, mas aceita várias turmas digitadas com ponto e vírgula.
        v_turma = DataValidation(type="list", formula1=f"=Listas!$A$1:$A${len(rotulos)}",
                                 allow_blank=True, showErrorMessage=False)
        aba.add_data_validation(v_turma)
        v_turma.add(f"B2:B{ultima}")
    v_faixa = DataValidation(type="list", formula1=f"=Listas!$B$1:$B${len(r.FAIXAS)}", allow_blank=True,
                             showErrorMessage=True, errorTitle="Faixa", error="Escolha uma faixa da lista.")
    v_graus = DataValidation(type="whole", operator="between", formula1="0", formula2="6", allow_blank=True,
                             showErrorMessage=True, errorTitle="Graus", error="Graus vão de 0 a 6.")
    aba.add_data_validation(v_faixa)
    aba.add_data_validation(v_graus)
    v_faixa.add(f"C2:C{ultima}")
    v_graus.add(f"D2:D{ultima}")

    ajuda = livro.create_sheet("Como preencher", 1)
    linhas = [
        "Como preencher",
        "1. Um aluno por linha, na aba Alunos. Não mude os títulos da primeira linha.",
        "2. Turma: escolha da lista. Aluno em mais de uma turma: separe com ponto e vírgula, "
        "por exemplo “19:00 Kids; 18:00 Infantil”. Em branco: o app pergunta a turma na hora de importar.",
        "3. Faixa: escolha da lista (em branco = Branca). Graus de 0 a 4 (a preta vai até 6).",
        "4. Data da última graduação: pode ser a data completa, só o mês e o ano (03/2024) ou só o ano.",
        "5. Observações é opcional.",
        "6. No app: Alunos → Importar planilha.",
        "Aluno com o mesmo nome de alguém já cadastrado não entra de novo, a não ser que você marque "
        "que são outras pessoas. Nada é apagado nem mudado em quem já está no app.",
        "Também funciona a sua ficha de papel passada para o Excel, com uma aba por turma: o app acha "
        "as colunas pelo título (Nome, Graduação atual, Última graduação).",
    ]
    for texto in linhas:
        ajuda.append([texto])
    ajuda["A1"].font = Font(bold=True, size=13)
    ajuda.column_dimensions["A"].width = 100
    for linha in ajuda.iter_rows():
        linha[0].alignment = Alignment(wrap_text=True)

    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()
