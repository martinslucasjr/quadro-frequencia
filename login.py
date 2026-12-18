"""Entrada no Quadro de Frequência. Só o professor usa o app, então é uma senha só (sem usuário).

Como funciona, em poucas linhas:
- A senha nunca é guardada. O banco guarda só um hash scrypt (a mesma receita do
  Makk Parts): dá para conferir a senha digitada, mas não dá para descobrir a
  senha a partir do hash.
- 5 senhas erradas seguidas bloqueiam a entrada por 15 minutos.
- O login vale enquanto a aba estiver aberta. Atualizar a página (F5) ou abrir
  outra aba pede a senha de novo. Trocar a senha encerra as outras sessões.
- Primeira vez: a tela pede o nome do professor e uma senha. Online, pede também
  o código de instalação guardado nos Secrets ([login] codigo_instalacao); assim
  ninguém que descubra o endereço do app cria a senha antes dele. No seu computador
  (localhost) o código não é pedido.
"""
import functools
import hashlib
import hmac
import secrets
from datetime import datetime
from urllib.parse import urlsplit

import streamlit as st

import banco as db
from estilo import ASSETS, NOME_APP, avisar, md

TAMANHO_MINIMO_SENHA = 8
MAX_TENTATIVAS = 5
MINUTOS_BLOQUEIO = 15
TAMANHO_MINIMO_CODIGO = 12
SENHAS_PROIBIDAS = {
    "12345678", "123456789", "1234567890", "87654321", "11111111", "00000000",
    "senha123", "senha1234", "password", "qwertyui", "abcdefgh", "templum123", "templum1234", "jiujitsu", "jiujitsu123",
}

# scrypt com N=2^14, r=8, p=5 (uma das configurações recomendadas pela OWASP):
# ~0,2 s por senha. Rápido para você, caro demais para quem tentasse adivinhar.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 5
MEMORIA_MAXIMA = 64 * 1024 * 1024


# ---------------------------------------------------------------------------
# Senhas
# ---------------------------------------------------------------------------
def gerar_hash(senha):
    """Senha -> 'scrypt$N$r$p$sal$hash'. O sal é aleatório a cada senha."""
    sal = secrets.token_bytes(16)
    chave = hashlib.scrypt(senha.encode("utf-8"), salt=sal, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                           maxmem=MEMORIA_MAXIMA, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${sal.hex()}${chave.hex()}"


def senha_confere(senha, guardado):
    """Refaz o hash da senha digitada com o mesmo sal e compara em tempo constante."""
    try:
        algoritmo, n, r_, p, sal, chave = str(guardado or "").split("$")
        if algoritmo != "scrypt":
            return False
        esperada = bytes.fromhex(chave)
        calculada = hashlib.scrypt(senha.encode("utf-8"), salt=bytes.fromhex(sal), n=int(n), r=int(r_),
                                   p=int(p), maxmem=MEMORIA_MAXIMA, dklen=len(esperada))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calculada, esperada)


@functools.cache
def _hash_falso():
    """Conferir contra um hash qualquer quando ainda não há senha faz a resposta demorar o mesmo tanto."""
    return gerar_hash(secrets.token_urlsafe(16))


def problemas_da_senha(senha, confirmacao):
    """Mensagem do primeiro problema da senha nova, ou None se ela pode ser usada."""
    if len(senha) < TAMANHO_MINIMO_SENHA:
        return f"A senha precisa ter pelo menos {TAMANHO_MINIMO_SENHA} caracteres."
    if senha != confirmacao:
        return "As duas senhas não são iguais. Digite de novo."
    if senha.lower() in SENHAS_PROIBIDAS:
        return "Essa senha é fácil demais de adivinhar. Escolha outra."
    return None


def _config_login():
    try:
        return dict(st.secrets.get("login", {}))
    except Exception:
        return {}


def no_computador():
    """True quando o app está aberto em localhost (rodando no seu PC)."""
    host = urlsplit(st.context.url or "").hostname or ""
    return host in {"", "localhost", "127.0.0.1", "0.0.0.0", "::1"}


def _hora(texto):
    try:
        return datetime.fromisoformat(str(texto)).strftime("%H:%M")
    except ValueError:
        return "alguns minutos"


# ---------------------------------------------------------------------------
# Sessão
# ---------------------------------------------------------------------------
def _abrir_sessao(carimbo):
    st.session_state["freq_logado"] = True
    st.session_state["freq_senha_em"] = carimbo


def sair(aviso=None):
    """Esquece tudo desta aba e volta para a tela de entrada."""
    st.session_state.clear()
    if aviso:
        st.session_state["_aviso_login"] = aviso


def _em_qualquer_endereco(tela, enderecos):
    """Mostra `tela` no lugar do app sem mexer na barra de endereço, e para.

    Sem isto, quem abrisse /estudos sem estar logado seria jogado para /.
    """
    paginas = [st.Page(tela, title=NOME_APP, default=True)]
    paginas += [st.Page(tela, title=NOME_APP, url_path=endereco) for endereco in enderecos]
    st.navigation(paginas, position="hidden").run()
    st.stop()


def exigir_login(enderecos):
    """Porteiro do app: devolve a configuração (nome, academia...) ou mostra a entrada e para."""
    cfg = db.ler_config()
    if st.session_state.get("freq_logado"):
        if cfg.get("senha_hash") and cfg.get("senha_criada_em") == st.session_state.get("freq_senha_em"):
            return cfg
        sair("Sua senha foi trocada. Entre de novo com a senha nova.")
    _em_qualquer_endereco(tela_entrar, enderecos)


# ---------------------------------------------------------------------------
# Telas
# ---------------------------------------------------------------------------
def _coluna_central():
    _, meio, _ = st.columns([1, 1.1, 1])
    with meio:
        with st.container(key="entrada_logo"):
            st.image(str(ASSETS / "logo_256.png"), width=180)
    return meio


def tela_entrar():
    cfg = db.ler_config_sem_cache()
    meio = _coluna_central()
    with meio:
        aviso = st.session_state.pop("_aviso_login", None)
        if aviso:
            st.info(aviso, icon=":material/info:")
        if not cfg.get("senha_hash"):
            _primeiro_acesso()
            return
        nome = cfg.get("nome") or ""
        with st.form("entrar"):
            st.subheader(f"Olá, {md(nome)}" if nome else "Entrar")
            senha = st.text_input("Senha", type="password", autocomplete="current-password")
            entrar = st.form_submit_button("Entrar", type="primary", icon=":material/login:", width="stretch")
        if entrar:
            cfg = db.ler_config_sem_cache()
            if db.no_futuro(cfg.get("bloqueado_ate")):
                st.error(f"Muitas senhas erradas seguidas. Tente de novo depois das {_hora(cfg['bloqueado_ate'])}.",
                         icon=":material/lock_clock:")
            elif senha_confere(senha, cfg.get("senha_hash")):
                db.registrar_login()
                _abrir_sessao(cfg.get("senha_criada_em"))
                st.rerun()
            elif db.registrar_falha_login(MAX_TENTATIVAS, MINUTOS_BLOQUEIO):
                st.error(f"Senha errada {MAX_TENTATIVAS} vezes seguidas. Por segurança, a entrada ficou "
                         f"bloqueada por {MINUTOS_BLOQUEIO} minutos.", icon=":material/lock_clock:")
            else:
                st.error("Senha incorreta.", icon=":material/error:")
        st.caption("Esqueceu a senha? O README explica como criar outra.")


def _primeiro_acesso():
    """Aparece só enquanto não existe senha (logo depois de instalar)."""
    codigo_certo = str(_config_login().get("codigo_instalacao", "") or "")
    pede_codigo = not no_computador()
    if pede_codigo and len(codigo_certo) < TAMANHO_MINIMO_CODIGO:
        st.subheader("Falta um passo")
        st.markdown("Para criar a senha pela internet, crie antes um **código de instalação** nos Secrets do "
                    "Streamlit (Settings → Secrets) e recarregue a página:")
        st.code('[login]\ncodigo_instalacao = "uma frase longa que só você sabe"', language="toml")
        st.caption(f"O código precisa ter pelo menos {TAMANHO_MINIMO_CODIGO} caracteres. Ele só serve para "
                   "criar a primeira senha.")
        return
    with st.form("primeiro_acesso"):
        st.subheader("Primeiro acesso")
        st.caption("Diga como quer ser chamado e crie a senha. Ela é pedida sempre que você abrir o app.")
        nome = st.text_input("Seu nome", max_chars=40, placeholder="Ex.: Professor João")
        codigo = st.text_input("Código de instalação", type="password", autocomplete="off") if pede_codigo else ""
        senha = st.text_input("Senha", type="password", autocomplete="new-password",
                              help=f"Pelo menos {TAMANHO_MINIMO_SENHA} caracteres.")
        confirmacao = st.text_input("Repita a senha", type="password", autocomplete="new-password")
        criar = st.form_submit_button("Criar senha e entrar", type="primary", width="stretch")
    if not criar:
        return
    cfg = db.ler_config_sem_cache()
    if db.no_futuro(cfg.get("bloqueado_ate")):
        st.error(f"Muitas tentativas erradas. Tente de novo depois das {_hora(cfg['bloqueado_ate'])}.",
                 icon=":material/lock_clock:")
    elif not nome.strip():
        st.error("Escreva seu nome.", icon=":material/error:")
    elif pede_codigo and not hmac.compare_digest(codigo.encode("utf-8"), codigo_certo.encode("utf-8")):
        db.registrar_falha_login(MAX_TENTATIVAS, MINUTOS_BLOQUEIO)
        st.error("Código de instalação incorreto.", icon=":material/error:")
    elif problema := problemas_da_senha(senha, confirmacao):
        st.error(problema, icon=":material/error:")
    else:
        carimbo = db.definir_senha(gerar_hash(senha), nome=nome.strip(), so_se_nao_existir=True)
        if carimbo is None:
            st.warning("A senha acabou de ser criada em outra aba. Recarregue a página e entre com ela.",
                       icon=":material/info:")
            return
        db.registrar_login()
        _abrir_sessao(carimbo)
        avisar(f"Tudo pronto, {md(nome.strip())}! Boas-vindas ao Quadro de Frequência.", ":material/waving_hand:")
        st.rerun()


def trocar_senha(atual, nova, confirmacao):
    """Usada em Ajustes. Devolve a mensagem de erro, ou None se trocou."""
    cfg = db.ler_config_sem_cache()
    if db.no_futuro(cfg.get("bloqueado_ate")):
        return f"Muitas tentativas erradas. Tente de novo depois das {_hora(cfg['bloqueado_ate'])}."
    if not senha_confere(atual, cfg.get("senha_hash") or _hash_falso()):
        db.registrar_falha_login(MAX_TENTATIVAS, MINUTOS_BLOQUEIO)
        return "A senha atual não confere."
    if problema := problemas_da_senha(nova, confirmacao):
        return problema
    carimbo = db.definir_senha(gerar_hash(nova))
    _abrir_sessao(carimbo)  # esta aba continua aberta; as outras pedem a senha nova
    return None


def barra_lateral(cfg):
    """Seu nome e o botão Sair, no pé do menu."""
    with st.sidebar.container(key="conta"):
        st.markdown(f":material/account_circle: **{md(cfg.get('nome') or 'Você')}**")
        if st.button("Sair", icon=":material/logout:", key="botao_sair"):
            sair("Você saiu. Até a próxima!")
            st.rerun()
