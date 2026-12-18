"""Identidade visual do app: as cores da Templum Fight, a faixa desenhada e os avisos.

As telas usam estas funções para ficarem com a mesma cara. Para mudar uma cor,
mude aqui e no .streamlit/config.toml.

As cores saem da logo: fundo preto, vermelho do hexágono (#CC2227) e branco.
"""
import html
from pathlib import Path

import streamlit as st

import regras as r

PASTA = Path(__file__).resolve().parent
ASSETS = PASTA / "assets"
NOME_APP = "Quadro de Frequência"

PRETO = "#0B0B0C"
CARVAO = "#17171A"
VERMELHO = "#CC2227"
VERMELHO_CLARO = "#F0565B"   # texto vermelho no fundo preto (contraste melhor)
BRANCO = "#F5F5F5"
CINZA_TEXTO = "#B8B8BE"

CSS = """
<style>
.freq-sub { color: #B8B8BE; font-size: 1.02rem; margin: -0.55rem 0 0.9rem; max-width: 68ch; }
img[data-testid="stSidebarLogo"] { height: 3rem; max-width: 100%; }

/* Tela de entrada: logo centralizada */
.st-key-entrada_logo { padding: 1.2rem 1rem 0.6rem; margin-top: 1rem; align-items: center; }
.st-key-entrada_logo [data-testid="stElementContainer"] { width: auto !important; }
.st-key-conta { padding-top: 0.4rem; gap: 0.35rem; }

/* Faixa pequena ao lado do nome do aluno */
.freq-faixa { display: inline-flex; align-items: center; gap: 0.5rem; }
.freq-faixa .desenho { position: relative; width: 74px; height: 16px; border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(255,255,255,0.18); overflow: hidden; flex: 0 0 auto; }
.freq-faixa .listra { position: absolute; left: 0; right: 0; top: 6px; height: 4px; }
.freq-faixa .ponteira { position: absolute; top: 0; bottom: 0; right: 8px; width: 26px; display: flex;
  justify-content: flex-end; gap: 2px; padding: 0 3px; box-sizing: border-box; }
.freq-faixa .grau { width: 3px; background: #FFFFFF; }
.freq-faixa .texto { color: #F5F5F5; }

/* Cartão de cada aluno na chamada: o nome grande para tocar fácil no celular */
.st-key-chamada label p { font-size: 1.08rem; }

/* Números da tela inicial */
[data-testid="stMetricValue"] { color: #F5F5F5; }
</style>
"""


def aplicar_estilo():
    st.html(CSS)


def mostrar_logo():
    st.logo(str(ASSETS / "logo_256.png"), size="large", icon_image=str(ASSETS / "favicon.png"))


def esc(valor):
    """Escapa texto digitado antes de colocá-lo dentro de HTML."""
    return html.escape(str(valor if valor is not None else ""))


def md(valor):
    """Texto digitado pronto para ir num st.markdown, sem virar negrito, link ou ícone."""
    texto = str(valor if valor is not None else "")
    for caractere in "\\`*_{}[]()<>#+-.!|~:$":
        texto = texto.replace(caractere, "\\" + caractere)
    return texto


def cabecalho(titulo, descricao=None):
    st.title(titulo)
    if descricao:
        st.html(f'<p class="freq-sub">{esc(descricao)}</p>')


def avisar(texto, icone=":material/check_circle:"):
    """Guarda um aviso para mostrar depois do st.rerun (ex.: 'Chamada salva')."""
    st.session_state.setdefault("_avisos", []).append((texto, icone))


def mostrar_avisos():
    for texto, icone in st.session_state.pop("_avisos", []):
        st.toast(texto, icon=icone, duration="long")


def faixa_html(faixa, graus, com_texto=True):
    """Desenho pequeno da faixa com os graus na ponteira, mais o nome."""
    if not faixa:
        return '<span class="freq-faixa"><span class="texto">Sem graduação</span></span>'
    principal, listra = cores_da(faixa)
    ponteira = "#B3202A" if faixa == "Preta" else "#17171B"
    graus = max(0, min(int(graus or 0), r.max_graus(faixa)))
    fitas = "".join('<span class="grau"></span>' for _ in range(graus))
    risco = f'<span class="listra" style="background:{listra}"></span>' if listra else ""
    texto = f'<span class="texto">{esc(r.graduacao_texto(faixa, graus))}</span>' if com_texto else ""
    return (f'<span class="freq-faixa"><span class="desenho" style="background:{principal}">{risco}'
            f'<span class="ponteira" style="background:{ponteira}">{fitas}</span></span>{texto}</span>')


def cores_da(faixa):
    return r.cores_da_faixa(faixa)


def mostrar_faixa(faixa, graus):
    st.html(faixa_html(faixa, graus))


def seletor_mes(chave, padrao=None):
    """Escolha de mês e ano lado a lado. Devolve (ano, mes)."""
    padrao = padrao or r.hoje()
    c1, c2 = st.columns([1.4, 1])
    mes = c1.selectbox("Mês", range(1, 13), index=padrao.month - 1, format_func=lambda m: r.MESES[m - 1],
                       key=f"{chave}_mes")
    anos = list(range(padrao.year - 3, padrao.year + 2))
    ano = c2.selectbox("Ano", anos, index=anos.index(padrao.year), key=f"{chave}_ano")
    return ano, mes
