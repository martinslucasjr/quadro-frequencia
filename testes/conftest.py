"""Cada teste usa um banco novo e vazio.

- SQLite: um arquivo numa pasta temporária (sempre roda).
- PostgreSQL: só se FREQ_TESTE_POSTGRES apontar para um servidor de teste, por exemplo
  "host=localhost port=5432 user=postgres sslmode=disable". Cada teste cria um banco
  com nome aleatório, usa o esquema "frequencia" (como no Supabase) e apaga no fim.

FREQ_FORCAR_SQLITE=1 garante que nenhum teste grave no Supabase de verdade.
"""
import logging
import os
import uuid

import pytest

os.environ["FREQ_FORCAR_SQLITE"] = "1"
logging.getLogger("streamlit").setLevel(logging.ERROR)

POSTGRES = os.environ.get("FREQ_TESTE_POSTGRES", "")
BANCOS = ["sqlite"] + (["postgres"] if POSTGRES else [])


def _admin_pg():
    import psycopg2
    conn = psycopg2.connect(POSTGRES)
    conn.autocommit = True
    return conn


@pytest.fixture(params=BANCOS)
def banco(request, tmp_path, monkeypatch):
    import psycopg2.extensions

    import banco as db
    nome_pg = None
    if request.param == "sqlite":
        monkeypatch.setenv("FREQ_DB", str(tmp_path / "teste.db"))
    else:
        nome_pg = f"freq_teste_{uuid.uuid4().hex[:10]}"
        admin = _admin_pg()
        with admin.cursor() as cur:
            cur.execute(f"CREATE DATABASE {nome_pg}")
        admin.close()
        dsn = psycopg2.extensions.parse_dsn(POSTGRES)
        cfg = {"host": dsn.get("host", "localhost"), "port": int(dsn.get("port", 5432)), "dbname": nome_pg,
               "user": dsn.get("user", "postgres"), "password": dsn.get("password", ""),
               "sslmode": dsn.get("sslmode", "disable"), "esquema": "frequencia"}
        monkeypatch.setattr(db, "_config_supabase", lambda: dict(cfg))
    db.limpar_cache()
    db.garantir_banco()
    yield db
    db.limpar_cache()
    if nome_pg:
        db.fechar_conexoes()
        admin = _admin_pg()
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {nome_pg} WITH (FORCE)")
        admin.close()
