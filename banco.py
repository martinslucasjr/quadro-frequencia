"""Banco de dados do Quadro de Frequência.

Tudo o que conversa com o banco fica neste arquivo: a conexão, a criação das
tabelas e as funções de leitura e gravação usadas pelas telas. As páginas não
escrevem SQL; elas só chamam estas funções (a mesma regra do Norte e do Makk Parts).

Onde os dados ficam
- No computador, sem configurar nada: num arquivo SQLite (frequencia.db, na
  pasta do projeto). Bom para testar.
- Online (Streamlit Cloud): no PostgreSQL do Supabase, configurado em
  Settings → Secrets, seção [connections.supabase]. Com `esquema = "frequencia"`
  nos Secrets, as tabelas ficam numa "pasta" própria dentro do banco, então dá
  para usar um projeto do Supabase que já tem as tabelas de outro app.

As consultas são escritas no SQL do SQLite, com "?" nos parâmetros. Para o
PostgreSQL, _traduzir_sql troca o que muda (a mesma ideia do Norte).

Convenções: datas em texto AAAA-MM-DD; sim/não como 0 ou 1; dias da semana
como "0,1,2,3,4" (0 = segunda).
"""
import itertools
import os
import re
import sqlite3
import threading
import uuid
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
import psycopg2.extensions
import psycopg2.extras
import streamlit as st

import regras as r
from regras import agora

PASTA = Path(__file__).resolve().parent
ERROS_DE_CONEXAO = (psycopg2.OperationalError, psycopg2.InterfaceError)
ERROS_DE_INTEGRIDADE = (sqlite3.IntegrityError, psycopg2.IntegrityError)


class ErroDeDados(ValueError):
    """Problema nos dados digitados. A mensagem já vem pronta para mostrar na tela."""


# ---------------------------------------------------------------------------
# Para onde vão os dados
# ---------------------------------------------------------------------------
def _config_supabase():
    """Credenciais do Supabase nos Secrets do Streamlit, ou None para usar o SQLite.

    FREQ_FORCAR_SQLITE=1 (usado nos testes) ignora os Secrets: assim um teste
    nunca grava no banco de verdade.
    """
    if os.environ.get("FREQ_FORCAR_SQLITE") == "1":
        return None
    try:
        cfg = st.secrets["connections"]["supabase"]
        esquema = str(cfg.get("esquema", "") or "").strip()
        if esquema and not re.fullmatch(r"[a-z_][a-z0-9_]{0,40}", esquema):
            esquema = ""  # nome estranho: ignora em vez de montar SQL com ele
        return {
            "host": str(cfg["host"]),
            "port": int(cfg.get("port", 5432)),
            "dbname": str(cfg.get("database", "postgres")),
            "user": str(cfg["username"]),
            "password": str(cfg["password"]),
            # O Supabase exige conexão criptografada. Só mude para testar com um PostgreSQL local.
            "sslmode": str(cfg.get("sslmode", "require")),
            "esquema": esquema,
        }
    except Exception:
        return None


def caminho_sqlite():
    return Path(os.environ.get("FREQ_DB") or (PASTA / "frequencia.db"))


def usando_supabase():
    return _config_supabase() is not None


def onde_ficam_os_dados():
    """Texto curto para a tela de Ajustes."""
    cfg = _config_supabase()
    if cfg:
        pasta = f", esquema {cfg['esquema']}" if cfg["esquema"] else ""
        return f"Supabase (PostgreSQL), servidor {cfg['host']}{pasta}"
    return f"Arquivo SQLite neste computador: {caminho_sqlite().name}"


def _alvo():
    """Identifica o banco em uso. Entra na chave do cache e no controle de "banco conferido"."""
    cfg = _config_supabase()
    if cfg:
        return f"pg:{cfg['host']}:{cfg['port']}/{cfg['dbname']}:{cfg['user']}:{cfg['esquema']}"
    return f"sqlite:{caminho_sqlite()}"


# ---------------------------------------------------------------------------
# Conexão com o SQLite (no computador)
# ---------------------------------------------------------------------------
class _ConexaoSQLite:
    """Use com `with conectar() as conn:`. Ao sair do bloco, grava tudo (commit)
    ou desfaz tudo (rollback) se houve erro."""

    def __init__(self, caminho, leitura):
        self._bruta = sqlite3.connect(caminho, timeout=30)
        self._bruta.row_factory = sqlite3.Row
        self._bruta.execute("PRAGMA foreign_keys = ON")
        self._leitura = leitura

    def execute(self, sql, params=None):
        return self._bruta.execute(sql, params or ())

    def inserir(self, sql, params=None):
        """INSERT que devolve o id da linha criada."""
        return self._bruta.execute(sql, params or ()).lastrowid

    def executar_lote(self, sql, lista_params):
        self._bruta.executemany(sql, list(lista_params))

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, tb):
        try:
            if tipo is None and not self._leitura:
                self._bruta.commit()
            else:
                self._bruta.rollback()
        finally:
            self._bruta.close()
        return False




# ---------------------------------------------------------------------------
# Conexão com o PostgreSQL (Supabase), com as conexões reaproveitadas
# (o mesmo esquema do Makk Parts, que já roda em produção)
# ---------------------------------------------------------------------------
psycopg2.extensions.register_adapter(np.int64, lambda v: psycopg2.extensions.AsIs(int(v)))
psycopg2.extensions.register_adapter(np.int32, lambda v: psycopg2.extensions.AsIs(int(v)))
MAX_CONEXOES = 4  # app do professor: 4 conexões abertas são de sobra


def _traduzir_sql(sql, params):
    """SQL do SQLite -> SQL do PostgreSQL ("?" vira "%s", AUTOINCREMENT vira SERIAL...)."""
    texto = sql.strip().rstrip(";")
    m = re.match(r"(?is)^PRAGMA\s+table_info\(\s*(\w+)\s*\)$", texto)
    if m:  # lista de colunas (o nome fica na posição 1, como no SQLite)
        return (
            "SELECT ordinal_position - 1, column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = %s ORDER BY ordinal_position",
            (m.group(1),),
        )
    if re.match(r"(?is)^CREATE\s+TABLE", texto):
        texto = re.sub(r"(?i)INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT", "SERIAL PRIMARY KEY", texto)
    if params is not None:
        texto = texto.replace("%", "%%")
    return texto.replace("?", "%s"), params


def _fechar(bruta):
    try:
        bruta.close()
    except Exception:
        pass


class _Pool:
    """Conexões abertas guardadas para reaproveitar. Abrir uma conexão nova com o
    Supabase leva uns 0,2 s; reaproveitar uma aberta não custa nada."""

    def __init__(self, parametros, esquema=""):
        self._parametros = parametros
        self._esquema = esquema
        self._livres = []
        self._trava = threading.Lock()
        self.vagas = threading.BoundedSemaphore(MAX_CONEXOES)

    def nova(self):
        bruta = psycopg2.connect(**self._parametros)
        if self._esquema:
            # As tabelas do quadro ficam num esquema próprio (uma "pasta" dentro do banco),
            # separadas das de outro app que use o mesmo projeto do Supabase.
            with bruta.cursor() as cur:
                cur.execute(f'SET search_path TO "{self._esquema}"')
            bruta.commit()
        return bruta

    def pegar(self):
        with self._trava:
            while self._livres:
                bruta = self._livres.pop()
                if not bruta.closed:
                    return bruta
        return self.nova()

    def devolver(self, bruta):
        parada = (not bruta.closed and
                  bruta.info.transaction_status == psycopg2.extensions.TRANSACTION_STATUS_IDLE)
        if parada:
            with self._trava:
                self._livres.append(bruta)
        else:
            _fechar(bruta)

    def fechar_todas(self):
        with self._trava:
            livres, self._livres = self._livres, []
        for bruta in livres:
            _fechar(bruta)


class _ConexaoPG:
    """Mesmo jeito de usar da _ConexaoSQLite. Com leitura=True roda sem transação
    (autocommit), o que poupa duas idas ao banco por consulta."""

    def __init__(self, pool, leitura):
        self._pool = pool
        self._leitura = leitura
        self._bruta = pool.pegar()
        self._bruta.autocommit = leitura
        self._primeiro_comando = True

    def _rodar(self, acao):
        """Uma conexão parada pode ter sido fechada pelo servidor. Se isso aparece logo
        no primeiro comando do bloco, nada ficou pela metade: troca e tenta de novo."""
        try:
            return acao(self._bruta)
        except ERROS_DE_CONEXAO:
            if not (self._primeiro_comando and self._bruta.closed):
                raise
            _fechar(self._bruta)
            self._bruta = self._pool.nova()
            self._bruta.autocommit = self._leitura
            return acao(self._bruta)
        finally:
            self._primeiro_comando = False

    def execute(self, sql, params=None):
        sql_pg, params_pg = _traduzir_sql(sql, params)

        def acao(bruta):
            cur = bruta.cursor(cursor_factory=psycopg2.extras.DictCursor)
            cur.execute(sql_pg, params_pg)
            return cur

        return self._rodar(acao)

    def inserir(self, sql, params=None):
        return self.execute(sql.strip().rstrip(";") + " RETURNING id", params).fetchone()[0]

    def executar_lote(self, sql, lista_params):
        sql_pg, _ = _traduzir_sql(sql, ())

        def acao(bruta):
            with bruta.cursor() as cur:
                psycopg2.extras.execute_batch(cur, sql_pg, list(lista_params), page_size=200)

        self._rodar(acao)

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, tb):
        try:
            if not self._leitura:
                if tipo is None:
                    self._bruta.commit()
                else:
                    try:
                        self._bruta.rollback()
                    except psycopg2.Error:
                        pass  # a conexão já caiu; o erro que importa é o original
        finally:
            self._pool.devolver(self._bruta)
            self._pool.vagas.release()
        return False


_POOLS = {}
_TRAVA_POOLS = threading.Lock()


def fechar_conexoes():
    """Fecha as conexões guardadas (usado nos testes)."""
    with _TRAVA_POOLS:
        for pool in _POOLS.values():
            pool.fechar_todas()
        _POOLS.clear()


def _obter_pool(cfg):
    cfg = {"sslmode": "require", **cfg}
    esquema = cfg.pop("esquema", "")
    chave = tuple(sorted(cfg.items())) + (("esquema", esquema),)
    with _TRAVA_POOLS:
        if chave not in _POOLS:
            for antigo in _POOLS.values():  # senha trocada nos Secrets: fecha as antigas
                antigo.fechar_todas()
            _POOLS.clear()
            _POOLS[chave] = _Pool(dict(
                cfg, connect_timeout=10,
                # Sinal de vida a cada 30 s: a rede não derruba a conexão parada.
                keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=5,
            ), esquema)
        return _POOLS[chave]


def conectar(leitura=False):
    """Conexão para usar com `with`. leitura=True: só consultas."""
    cfg = _config_supabase()
    if cfg is None:
        return _ConexaoSQLite(caminho_sqlite(), leitura)
    pool = _obter_pool(cfg)
    if not pool.vagas.acquire(timeout=30):
        raise psycopg2.OperationalError("Muitos acessos ao mesmo tempo. Tente de novo em instantes.")
    try:
        return _ConexaoPG(pool, leitura)
    except BaseException:
        pool.vagas.release()
        raise


def ler_df(sql, conn, params=None):
    """Executa um SELECT e devolve um DataFrame do pandas."""
    cur = conn.execute(sql, params)
    colunas = [d[0] for d in cur.description]
    linhas = [tuple(linha) for linha in cur.fetchall()]
    cur.close()
    return pd.DataFrame(linhas, columns=colunas)


# ---------------------------------------------------------------------------
# Leituras guardadas por 60 s (cache) e gravações que limpam o cache
# ---------------------------------------------------------------------------
SEGUNDOS_CACHE = 60
_LEITURAS = {}
_CONTADOR_GRAVACOES = itertools.count(1)
_geracao = 0
# Identifica esta cópia do banco.py na memória do servidor. Depois de um deploy,
# o Streamlit recarrega o arquivo sem reiniciar; com uma identificação nova, nada
# do que a versão anterior guardou é reaproveitado.
_CARGA = uuid.uuid4().hex


@st.cache_data(ttl=SEGUNDOS_CACHE, show_spinner=False)
def _ler_guardado(nome, carga, geracao, alvo, args, kwargs):
    return _LEITURAS[nome](*args, **kwargs)


def leitura_em_cache(funcao):
    """Decorador: guarda por 60 s o resultado de uma leitura usada pelas telas.

    Cada clique no Streamlit roda a tela inteira de novo; sem isto, cada clique
    voltaria ao banco. Toda gravação feita pelo app apaga as cópias na hora
    (veja @gravacao), então depois de salvar a tela já mostra o dado novo.
    """
    _LEITURAS[funcao.__name__] = funcao

    @wraps(funcao)
    def ler(*args, **kwargs):
        return _ler_guardado(funcao.__name__, _CARGA, _geracao, _alvo(), args, kwargs)

    return ler


def limpar_cache():
    global _geracao
    _geracao = next(_CONTADOR_GRAVACOES)
    _ler_guardado.clear()


def gravacao(funcao):
    """Decorador das funções que gravam: no fim, esquece as leituras guardadas."""

    @wraps(funcao)
    def gravar(*args, **kwargs):
        try:
            return funcao(*args, **kwargs)
        finally:
            limpar_cache()

    return gravar




# ---------------------------------------------------------------------------
# Criação das tabelas
# ---------------------------------------------------------------------------
TABELAS = ["config", "turmas", "alunos", "aluno_turma", "graduacoes", "presencas"]

# As turmas da academia na primeira vez: (horário, nome). Tudo muda na tela Turmas.
# Os dias começam de segunda a sexta; o professor acerta os de cada turma.
TURMAS_INICIAIS = [
    ("07:30", "Mista"),
    ("13:30", "Competição"),
    ("16:00", "Iniciantes"),
    ("18:00", "Infantil"),
    ("18:00", "Baby 1"),
    ("18:00", "Baby 2"),
    ("19:00", "Juvenil"),
    ("19:00", "Kids"),
    ("20:00", "Intermediários e avançados"),
    ("20:00", "Iniciantes"),
    ("20:00", "Feminino"),
]
CONFIG_INICIAL = {"academia": "Templum Fight"}


def iniciar_banco():
    """Cria as tabelas que faltarem, sem apagar nada. Na primeira vez, cadastra as turmas."""
    cfg = _config_supabase()
    if cfg and cfg["esquema"]:
        with conectar() as conn:
            conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{cfg["esquema"]}"')
    with conectar() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS config (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL DEFAULT ''
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS turmas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                horario TEXT NOT NULL DEFAULT '',
                dias TEXT NOT NULL DEFAULT '0,1,2,3,4',
                particular INTEGER NOT NULL DEFAULT 0,
                ativa INTEGER NOT NULL DEFAULT 1,
                ordem INTEGER NOT NULL DEFAULT 0,
                UNIQUE (nome, horario)
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alunos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                ativo INTEGER NOT NULL DEFAULT 1,
                observacoes TEXT NOT NULL DEFAULT '',
                criado_em TEXT NOT NULL
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS aluno_turma (
                aluno_id INTEGER NOT NULL REFERENCES alunos(id) ON DELETE CASCADE,
                turma_id INTEGER NOT NULL REFERENCES turmas(id) ON DELETE CASCADE,
                PRIMARY KEY (aluno_id, turma_id)
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS graduacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aluno_id INTEGER NOT NULL REFERENCES alunos(id) ON DELETE CASCADE,
                data TEXT NOT NULL DEFAULT '',
                faixa TEXT NOT NULL,
                graus INTEGER NOT NULL DEFAULT 0,
                anotacoes TEXT NOT NULL DEFAULT '',
                criado_em TEXT NOT NULL
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS presencas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                aluno_id INTEGER NOT NULL REFERENCES alunos(id) ON DELETE CASCADE,
                turma_id INTEGER NOT NULL REFERENCES turmas(id) ON DELETE CASCADE,
                data TEXT NOT NULL,
                criado_em TEXT NOT NULL,
                UNIQUE (aluno_id, turma_id, data)
            )""")
        indices = {
            "presencas_turma_data_idx": "presencas (turma_id, data)",
            "presencas_aluno_idx": "presencas (aluno_id, data)",
            "graduacoes_aluno_idx": "graduacoes (aluno_id)",
            "aluno_turma_turma_idx": "aluno_turma (turma_id)",
        }
        for nome, alvo in indices.items():
            conn.execute(f"CREATE INDEX IF NOT EXISTS {nome} ON {alvo}")

        if usando_supabase():
            # Com RLS ligado e nenhuma política, a API pública do Supabase não lê
            # nenhuma destas tabelas. O app entra pela conexão direta (dona delas).
            for tabela in TABELAS:
                conn.execute(f"ALTER TABLE {tabela} ENABLE ROW LEVEL SECURITY")
        else:
            conn.execute("PRAGMA journal_mode = WAL")

        if _config_conn(conn).get("cadastro_inicial") != "1":
            _cadastro_inicial(conn)


def _cadastro_inicial(conn):
    """Roda uma vez só. Se o professor apagar uma turma depois, ela não volta sozinha."""
    if conn.execute("SELECT COUNT(*) FROM turmas").fetchone()[0] == 0:
        linhas = [(nome, horario, r.dias_para_texto(r.SEG_A_SEX), 0, i)
                  for i, (horario, nome) in enumerate(TURMAS_INICIAIS)]
        linhas.append(("Turma particular", "", "", 1, len(linhas)))
        conn.executar_lote(
            "INSERT INTO turmas (nome, horario, dias, particular, ordem) VALUES (?, ?, ?, ?, ?)", linhas)
    for chave, valor in {**CONFIG_INICIAL, "cadastro_inicial": "1"}.items():
        _gravar_config(conn, chave, valor, so_se_faltar=True)


# Conferir o banco uma vez por servidor (e por banco), não a cada clique.
_BANCOS_CONFERIDOS = set()
_TRAVA_BANCO = threading.Lock()


def garantir_banco():
    alvo = (_CARGA, _alvo())
    if alvo not in _BANCOS_CONFERIDOS:
        with _TRAVA_BANCO:
            if alvo not in _BANCOS_CONFERIDOS:
                iniciar_banco()
                _BANCOS_CONFERIDOS.add(alvo)
    return True


# ---------------------------------------------------------------------------
# Ajudantes
# ---------------------------------------------------------------------------
def _vazio(valor):
    if valor is None:
        return True
    try:
        return bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def _texto(valor):
    return "" if _vazio(valor) else str(valor).strip()


def _data_iso(valor, obrigatoria=False, rotulo="a data"):
    if _vazio(valor) or valor == "":
        if obrigatoria:
            raise ErroDeDados(f"Preencha {rotulo}.")
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    try:
        return date.fromisoformat(str(valor)[:10]).isoformat()
    except ValueError:
        raise ErroDeDados(f"Data inválida: {valor}.") from None


def _lista_ids(ids):
    ids = [int(i) for i in ids]
    return ids, ",".join("?" * len(ids))


def _config_conn(conn):
    return {linha["chave"]: linha["valor"] for linha in conn.execute("SELECT chave, valor FROM config").fetchall()}


def _gravar_config(conn, chave, valor, so_se_faltar=False):
    acao = "DO NOTHING" if so_se_faltar else "DO UPDATE SET valor = excluded.valor"
    conn.execute(f"INSERT INTO config (chave, valor) VALUES (?, ?) ON CONFLICT (chave) {acao}",
                 (chave, "" if valor is None else str(valor)))


def _conferir_faixa(faixa, graus):
    if faixa not in r.FAIXAS:
        raise ErroDeDados("Escolha a faixa na lista.")
    graus = int(graus or 0)
    if not 0 <= graus <= r.max_graus(faixa):
        raise ErroDeDados(f"A faixa {faixa} vai de 0 a {r.max_graus(faixa)} graus.")
    return graus


# ---------------------------------------------------------------------------
# Configuração e login (o mesmo esquema do Norte)
# ---------------------------------------------------------------------------
@leitura_em_cache
def ler_config():
    with conectar(leitura=True) as conn:
        return _config_conn(conn)


def ler_config_sem_cache():
    """Para o login: as tentativas e o bloqueio precisam do valor de agora."""
    with conectar(leitura=True) as conn:
        return _config_conn(conn)


@gravacao
def salvar_config(**valores):
    with conectar() as conn:
        for chave, valor in valores.items():
            _gravar_config(conn, chave, valor)


@gravacao
def registrar_falha_login(limite, minutos):
    """Conta uma senha errada. Na `limite`-ésima seguida, bloqueia por `minutos`.
    Devolve True se bloqueou agora."""
    with conectar() as conn:
        cfg = _config_conn(conn)
        try:
            tentativas = int(cfg.get("tentativas") or 0) + 1
        except ValueError:
            tentativas = 1
        bloqueou = tentativas >= limite
        if bloqueou:
            ate = datetime.now(r.FUSO) + timedelta(minutes=minutos)
            _gravar_config(conn, "bloqueado_ate", ate.isoformat(timespec="seconds"))
            tentativas = 0
        _gravar_config(conn, "tentativas", tentativas)
    return bloqueou


@gravacao
def registrar_login():
    with conectar() as conn:
        _gravar_config(conn, "tentativas", 0)
        _gravar_config(conn, "bloqueado_ate", "")
        _gravar_config(conn, "ultimo_acesso", agora())


@gravacao
def definir_senha(senha_hash, nome=None, so_se_nao_existir=False):
    """Grava o hash da senha. Devolve o carimbo da senha (ou None se já existia uma)."""
    with conectar() as conn:
        if so_se_nao_existir and _config_conn(conn).get("senha_hash"):
            return None
        carimbo = agora()
        _gravar_config(conn, "senha_hash", senha_hash)
        _gravar_config(conn, "senha_criada_em", carimbo)
        _gravar_config(conn, "tentativas", 0)
        _gravar_config(conn, "bloqueado_ate", "")
        if nome is not None:
            _gravar_config(conn, "nome", nome)
    return carimbo


def no_futuro(texto):
    try:
        momento = datetime.fromisoformat(str(texto))
    except ValueError:
        return False
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=r.FUSO)
    return momento > datetime.now(r.FUSO)


# ---------------------------------------------------------------------------
# Turmas
# ---------------------------------------------------------------------------
@leitura_em_cache
def obter_turmas(so_ativas=False):
    """Turmas em ordem de horário (a particular, sem horário, fica no fim)."""
    filtro = "WHERE ativa = 1" if so_ativas else ""
    with conectar(leitura=True) as conn:
        df = ler_df(f"SELECT id, nome, horario, dias, particular, ativa, ordem FROM turmas {filtro} "
                    "ORDER BY particular, horario, ordem, nome", conn)
    df["rotulo"] = [r.nome_da_turma(n, h) for n, h in zip(df["nome"], df["horario"])]
    return df


def turmas_do_dia(dia):
    """Turmas ativas com aula no dia da semana de `dia`, mais as particulares."""
    df = obter_turmas(so_ativas=True)
    if df.empty:
        return df
    semana = dia.weekday()
    manter = [bool(p) or semana in r.dias_de_texto(d) or not r.dias_de_texto(d)
              for p, d in zip(df["particular"], df["dias"])]
    return df[manter].reset_index(drop=True)


def _dados_turma(nome, horario, dias, particular):
    nome = _texto(nome)
    if not nome:
        raise ErroDeDados("Escreva o nome da turma.")
    horario_ok = r.horario_valido(horario)
    if horario_ok is None:
        raise ErroDeDados("Horário inválido. Use o formato 18:00.")
    if not particular and not horario_ok:
        raise ErroDeDados("Turma fixa precisa de horário. Se não tiver, marque como particular.")
    return nome, horario_ok, r.dias_para_texto(dias)


@gravacao
def criar_turma(nome, horario, dias, particular=False):
    nome, horario, dias = _dados_turma(nome, horario, dias, particular)
    with conectar() as conn:
        if conn.execute("SELECT 1 FROM turmas WHERE nome = ? AND horario = ?", (nome, horario)).fetchone():
            raise ErroDeDados("Já existe uma turma com esse nome nesse horário.")
        ordem = conn.execute("SELECT COALESCE(MAX(ordem), 0) + 1 FROM turmas").fetchone()[0]
        return conn.inserir(
            "INSERT INTO turmas (nome, horario, dias, particular, ordem) VALUES (?, ?, ?, ?, ?)",
            (nome, horario, dias, int(bool(particular)), ordem))


@gravacao
def salvar_turma(turma_id, nome, horario, dias, particular, ativa):
    nome, horario, dias = _dados_turma(nome, horario, dias, particular)
    with conectar() as conn:
        repetida = conn.execute("SELECT 1 FROM turmas WHERE nome = ? AND horario = ? AND id <> ?",
                                (nome, horario, int(turma_id))).fetchone()
        if repetida:
            raise ErroDeDados("Já existe outra turma com esse nome nesse horário.")
        conn.execute("UPDATE turmas SET nome = ?, horario = ?, dias = ?, particular = ?, ativa = ? WHERE id = ?",
                     (nome, horario, dias, int(bool(particular)), int(bool(ativa)), int(turma_id)))


@gravacao
def apagar_turma(turma_id):
    """Apaga a turma se ela não tem presença. Com histórico, só desativa. Devolve 'apagada' ou 'desativada'."""
    with conectar() as conn:
        tem = conn.execute("SELECT 1 FROM presencas WHERE turma_id = ? LIMIT 1", (int(turma_id),)).fetchone()
        if tem:
            conn.execute("UPDATE turmas SET ativa = 0 WHERE id = ?", (int(turma_id),))
            return "desativada"
        conn.execute("DELETE FROM turmas WHERE id = ?", (int(turma_id),))
        return "apagada"


# ---------------------------------------------------------------------------
# Alunos e graduações
# ---------------------------------------------------------------------------
@leitura_em_cache
def obter_alunos(so_ativos=True):
    """Um aluno por linha, com a graduação atual, a data da última graduação e as turmas."""
    filtro = "WHERE ativo = 1" if so_ativos else ""
    with conectar(leitura=True) as conn:
        alunos = ler_df(f"SELECT id, nome, ativo, observacoes FROM alunos {filtro} ORDER BY nome", conn)
        grads = ler_df("SELECT aluno_id, data, faixa, graus, id FROM graduacoes", conn)
        vinculos = ler_df("SELECT aluno_id, turma_id FROM aluno_turma", conn)
    turmas = obter_turmas()
    rotulos = dict(zip(turmas["id"], turmas["rotulo"]))
    ordem_turma = {tid: i for i, tid in enumerate(turmas["id"])}

    atual = {}
    if not grads.empty:
        # A mais recente: maior data; no mesmo dia (ou sem data), a cadastrada por último.
        grads = grads.sort_values(["aluno_id", "data", "id"])
        for linha in grads.itertuples():
            atual[linha.aluno_id] = (linha.faixa, int(linha.graus), linha.data)
    por_aluno = {}
    for linha in vinculos.itertuples():
        por_aluno.setdefault(linha.aluno_id, []).append(linha.turma_id)

    alunos["faixa"] = [atual.get(a, ("", 0, ""))[0] for a in alunos["id"]]
    alunos["graus"] = [atual.get(a, ("", 0, ""))[1] for a in alunos["id"]]
    alunos["ultima_graduacao"] = [atual.get(a, ("", 0, ""))[2] for a in alunos["id"]]
    alunos["turma_ids"] = [sorted(por_aluno.get(a, []), key=lambda t: ordem_turma.get(t, 999))
                           for a in alunos["id"]]
    alunos["turmas"] = [", ".join(rotulos.get(t, "?") for t in ids) for ids in alunos["turma_ids"]]
    return alunos


def _nome_aluno(nome):
    nome = re.sub(r"\s+", " ", _texto(nome))
    if not nome:
        raise ErroDeDados("Escreva o nome do aluno.")
    return nome


def _gravar_turmas_do_aluno(conn, aluno_id, turma_ids):
    conn.execute("DELETE FROM aluno_turma WHERE aluno_id = ?", (aluno_id,))
    conn.executar_lote("INSERT INTO aluno_turma (aluno_id, turma_id) VALUES (?, ?)",
                       [(aluno_id, int(t)) for t in sorted(set(turma_ids))])


@gravacao
def criar_aluno(nome, turma_ids, faixa, graus=0, data_graduacao=None, observacoes=""):
    """Cadastra o aluno com a graduação que ele tem hoje. Devolve o id."""
    nome = _nome_aluno(nome)
    graus = _conferir_faixa(faixa, graus)
    data_grad = _data_iso(data_graduacao)
    momento = agora()
    with conectar() as conn:
        aluno_id = conn.inserir("INSERT INTO alunos (nome, observacoes, criado_em) VALUES (?, ?, ?)",
                                (nome, _texto(observacoes), momento))
        _gravar_turmas_do_aluno(conn, aluno_id, turma_ids)
        conn.execute("INSERT INTO graduacoes (aluno_id, data, faixa, graus, anotacoes, criado_em) "
                     "VALUES (?, ?, ?, ?, ?, ?)", (aluno_id, data_grad, faixa, graus, "Cadastro", momento))
    return aluno_id


@gravacao
def criar_alunos_lote(registros):
    """Cadastra vários alunos numa ida só ao banco (lista colada ou planilha). Devolve quantos entraram.

    registros: dicionários com nome, turma_ids, faixa, graus, data_graduacao e observacoes.
    Tudo é conferido antes de gravar: se um aluno tiver problema, nenhum entra.
    """
    prontos = []
    for reg in registros:
        nome = _nome_aluno(reg.get("nome"))
        try:
            graus = _conferir_faixa(reg.get("faixa") or "Branca", reg.get("graus") or 0)
        except ErroDeDados as erro:
            raise ErroDeDados(f"{nome}: {erro}") from None
        prontos.append((nome, sorted({int(t) for t in reg.get("turma_ids") or []}), reg.get("faixa") or "Branca",
                        graus, _data_iso(reg.get("data_graduacao")), _texto(reg.get("observacoes"))))
    if not prontos:
        return 0
    momento = agora()
    with conectar() as conn:
        turmas_validas = {int(linha["id"]) for linha in conn.execute("SELECT id FROM turmas").fetchall()}
        for nome, turma_ids, faixa, graus, data_grad, obs in prontos:
            aluno_id = conn.inserir("INSERT INTO alunos (nome, observacoes, criado_em) VALUES (?, ?, ?)",
                                    (nome, obs, momento))
            _gravar_turmas_do_aluno(conn, aluno_id, [t for t in turma_ids if t in turmas_validas])
            conn.execute("INSERT INTO graduacoes (aluno_id, data, faixa, graus, anotacoes, criado_em) "
                         "VALUES (?, ?, ?, ?, ?, ?)", (aluno_id, data_grad, faixa, graus, "Cadastro", momento))
    return len(prontos)


def nome_repetido(nome, ignorar_id=None):
    """True se já existe aluno com o mesmo nome (sem diferenciar maiúsculas)."""
    nome = re.sub(r"\s+", " ", _texto(nome)).lower()
    with conectar(leitura=True) as conn:
        for linha in conn.execute("SELECT id, nome FROM alunos").fetchall():
            if linha["nome"].lower() == nome and linha["id"] != ignorar_id:
                return True
    return False


@gravacao
def salvar_aluno(aluno_id, nome, turma_ids, ativo=True, observacoes=""):
    nome = _nome_aluno(nome)
    with conectar() as conn:
        conn.execute("UPDATE alunos SET nome = ?, ativo = ?, observacoes = ? WHERE id = ?",
                     (nome, int(bool(ativo)), _texto(observacoes), int(aluno_id)))
        _gravar_turmas_do_aluno(conn, int(aluno_id), turma_ids)


@gravacao
def apagar_aluno(aluno_id):
    """Apaga o aluno com as presenças e graduações dele. Não tem volta."""
    with conectar() as conn:
        aluno_id = int(aluno_id)
        # Apaga as filhas primeiro: não depende do ON DELETE CASCADE estar ligado.
        for tabela in ("presencas", "graduacoes", "aluno_turma"):
            conn.execute(f"DELETE FROM {tabela} WHERE aluno_id = ?", (aluno_id,))
        conn.execute("DELETE FROM alunos WHERE id = ?", (aluno_id,))


@leitura_em_cache
def obter_graduacoes(aluno_id):
    with conectar(leitura=True) as conn:
        return ler_df("SELECT id, data, faixa, graus, anotacoes FROM graduacoes WHERE aluno_id = ? "
                      "ORDER BY data DESC, id DESC", conn, (int(aluno_id),))


@gravacao
def registrar_graduacao(aluno_id, data, faixa, graus=0, anotacoes=""):
    graus = _conferir_faixa(faixa, graus)
    data = _data_iso(data, obrigatoria=True, rotulo="a data da graduação")
    with conectar() as conn:
        return conn.inserir("INSERT INTO graduacoes (aluno_id, data, faixa, graus, anotacoes, criado_em) "
                            "VALUES (?, ?, ?, ?, ?, ?)",
                            (int(aluno_id), data, faixa, graus, _texto(anotacoes), agora()))


@gravacao
def apagar_graduacao(graduacao_id):
    with conectar() as conn:
        aluno = conn.execute("SELECT aluno_id FROM graduacoes WHERE id = ?", (int(graduacao_id),)).fetchone()
        if not aluno:
            return
        total = conn.execute("SELECT COUNT(*) FROM graduacoes WHERE aluno_id = ?", (aluno["aluno_id"],)).fetchone()[0]
        if total <= 1:
            raise ErroDeDados("Essa é a única graduação do aluno. Registre a certa antes de apagar esta.")
        conn.execute("DELETE FROM graduacoes WHERE id = ?", (int(graduacao_id),))


# ---------------------------------------------------------------------------
# Presenças
# ---------------------------------------------------------------------------
def alunos_da_turma(turma_id, so_ativos=True):
    df = obter_alunos(so_ativos=so_ativos)
    if df.empty:
        return df
    return df[[int(turma_id) in ids for ids in df["turma_ids"]]].reset_index(drop=True)


@leitura_em_cache
def presencas_periodo(turma_id, inicio, fim):
    """Presenças de uma turma entre duas datas (texto AAAA-MM-DD, inclusive)."""
    with conectar(leitura=True) as conn:
        return ler_df("SELECT aluno_id, data FROM presencas WHERE turma_id = ? AND data BETWEEN ? AND ? "
                      "ORDER BY data", conn, (int(turma_id), str(inicio), str(fim)))


def presentes_no_dia(turma_id, dia):
    df = presencas_periodo(turma_id, dia.isoformat(), dia.isoformat())
    return {int(a) for a in df["aluno_id"]}


@gravacao
def salvar_chamada(turma_id, dia, aluno_ids):
    """Deixa a chamada do dia igual à lista `aluno_ids`. Devolve (marcadas, desmarcadas)."""
    return _sincronizar_presencas(int(turma_id), {(int(a), dia.isoformat()) for a in aluno_ids},
                                  datas=[dia.isoformat()])


@gravacao
def salvar_ficha(turma_id, datas, aluno_ids, marcadas):
    """Grava a ficha do mês. Só mexe nas `datas` e nos `aluno_ids` que estavam na tela.

    marcadas: conjunto de (aluno_id, 'AAAA-MM-DD'). Devolve (marcadas, desmarcadas)."""
    marcadas = {(int(a), str(d)) for a, d in marcadas}
    return _sincronizar_presencas(int(turma_id), marcadas, datas=[str(d) for d in datas],
                                  alunos=[int(a) for a in aluno_ids])


def _sincronizar_presencas(turma_id, desejadas, datas, alunos=None):
    if not datas:
        return 0, 0
    with conectar() as conn:
        _, marcas = _lista_ids(range(len(datas)))
        atuais = {(int(l["aluno_id"]), l["data"]) for l in conn.execute(
            f"SELECT aluno_id, data FROM presencas WHERE turma_id = ? AND data IN ({marcas})",
            (turma_id, *datas)).fetchall()}
        if alunos is not None:
            alunos = set(alunos)
            atuais = {p for p in atuais if p[0] in alunos}
            desejadas = {p for p in desejadas if p[0] in alunos}
        novas = desejadas - atuais
        tirar = atuais - desejadas
        momento = agora()
        conn.executar_lote(
            "INSERT INTO presencas (aluno_id, turma_id, data, criado_em) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (aluno_id, turma_id, data) DO NOTHING",
            [(a, turma_id, d, momento) for a, d in sorted(novas)])
        conn.executar_lote("DELETE FROM presencas WHERE aluno_id = ? AND turma_id = ? AND data = ?",
                           [(a, turma_id, d) for a, d in sorted(tirar)])
    return len(novas), len(tirar)


@leitura_em_cache
def presencas_do_aluno(aluno_id):
    """Todas as presenças do aluno, da mais nova para a mais antiga."""
    with conectar(leitura=True) as conn:
        df = ler_df("SELECT data, turma_id FROM presencas WHERE aluno_id = ? ORDER BY data DESC",
                    conn, (int(aluno_id),))
    rotulos = dict(zip(obter_turmas()["id"], obter_turmas()["rotulo"]))
    df["turma"] = [rotulos.get(t, "?") for t in df["turma_id"]]
    return df


@leitura_em_cache
def resumo_do_dia(dia_iso):
    """Números da tela inicial: alunos ativos e presenças do dia."""
    with conectar(leitura=True) as conn:
        ativos = conn.execute("SELECT COUNT(*) FROM alunos WHERE ativo = 1").fetchone()[0]
        hoje_total = conn.execute("SELECT COUNT(*) FROM presencas WHERE data = ?", (dia_iso,)).fetchone()[0]
        por_turma = ler_df("SELECT turma_id, COUNT(*) AS presentes FROM presencas WHERE data = ? "
                           "GROUP BY turma_id", conn, (dia_iso,))
    return {"ativos": int(ativos), "presencas_hoje": int(hoje_total),
            "por_turma": dict(zip(por_turma["turma_id"].astype(int), por_turma["presentes"].astype(int)))}


@leitura_em_cache
def dados_para_copia():
    """Todas as tabelas (menos a config, que tem a senha) para a cópia em Excel dos Ajustes."""
    with conectar(leitura=True) as conn:
        return {
            "Alunos": ler_df("SELECT id, nome, ativo, observacoes, criado_em FROM alunos ORDER BY nome", conn),
            "Turmas": ler_df("SELECT id, horario, nome, dias, particular, ativa FROM turmas ORDER BY horario, nome",
                             conn),
            "Alunos por turma": ler_df("SELECT aluno_id, turma_id FROM aluno_turma ORDER BY aluno_id", conn),
            "Graduações": ler_df("SELECT id, aluno_id, data, faixa, graus, anotacoes FROM graduacoes "
                                 "ORDER BY aluno_id, data", conn),
            "Presenças": ler_df("SELECT aluno_id, turma_id, data FROM presencas ORDER BY data, turma_id", conn),
        }
