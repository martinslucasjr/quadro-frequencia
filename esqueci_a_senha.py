"""Esqueceu a senha? Na pasta do projeto, rode: python esqueci_a_senha.py

Apaga só a senha; os dados continuam. Depois, abra o app: o quadro de primeiro
acesso aparece para criar uma senha nova (online, ele pede o código de
instalação dos Secrets).

Para o app que está no Streamlit Cloud, rode no SQL Editor do Supabase:
    UPDATE frequencia.config SET valor = '' WHERE chave = 'senha_hash';
"""
import banco as db

db.garantir_banco()
db.salvar_config(senha_hash="", senha_criada_em="", tentativas=0, bloqueado_ate="")
print(f"Senha apagada ({db.onde_ficam_os_dados()}). Abra o app para criar outra.")
