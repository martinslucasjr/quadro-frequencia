# Quadro de Frequência · Templum Fight

App em Streamlit para o professor fazer a chamada dos alunos de jiu-jitsu pelo celular,
por turma, e ver a ficha de presença do mês. Mesmo modelo do Norte e do Makk Parts:
Streamlit + Supabase (PostgreSQL), senha única do professor.

## Telas

- **Chamada:** escolhe o dia e a turma, toca no nome de quem veio e salva. Dá para incluir
  aluno de outra turma (reposição ou aula experimental).
- **Ficha da turma:** o mês inteiro, alunos nas linhas e dias de aula nas colunas, com a
  graduação, a data da última graduação e o total. Corrige qualquer dia e baixa em Excel.
- **Alunos:** lista com busca e filtro por turma, o cadastro de um aluno e o cadastro em massa,
  do mesmo jeito da Lista de SKUs do Makk Parts:
  - **Vários:** cole uma lista de nomes (um por linha, como vem de uma coluna do Excel ou do
    WhatsApp) e escolha turma, faixa e graus que valem para todos. Nome que já está no app:
    o app pergunta se entra de novo (pode ser outra pessoa com o mesmo nome).
  - **Planilha:** envie um .xlsx com um aluno por linha (há um modelo para baixar). O app acha
    as colunas pelo título (Nome, Turma, Faixa ou Graduação, Graus, Data da última graduação),
    mostra uma prévia com avisos e só grava quando você confirma. A ficha de papel passada
    para o Excel, com uma aba por turma, também funciona. Ninguém que já está no app é mudado.
- **Ficha do aluno:** faixa e graus, aulas desde a última graduação, aulas por mês,
  histórico de graduações e edição dos dados.
- **Turmas:** horário e dias da semana de cada turma, mais a turma particular.
- **Ajustes:** nome da academia e do professor, troca de senha e cópia dos dados em Excel.

## Rodar no computador

```bash
pip install -r requirements.txt
streamlit run app.py
```

Sem configurar nada, os dados ficam no arquivo `frequencia.db`, na pasta do projeto.

## Publicar no Streamlit Cloud

1. Suba este código para um repositório no GitHub (pode ser privado).
2. No Streamlit Cloud: **Create app**, escolha o repositório e o arquivo `app.py`.
3. Em **Settings → Secrets**, cole o conteúdo de `.streamlit/secrets.toml.exemplo` com os
   dados certos. Pode usar o mesmo projeto do Supabase do Norte: com
   `esquema = "frequencia"`, as tabelas do quadro ficam numa pasta própria dentro do banco
   e não se misturam com as do Norte.
4. Abra o app. Na primeira vez ele cria as 6 tabelas sozinho (com RLS ligado) e pede o nome
   do professor, o código de instalação e uma senha.

No celular, abra o endereço do app e use **Adicionar à tela inicial**: ele fica com ícone,
como um aplicativo.

## Tabelas (esquema `frequencia`)

| Tabela | O que guarda |
|---|---|
| `turmas` | nome, horário, dias da semana (`0,1,2,3,4` = seg a sex), particular, ativa |
| `alunos` | nome, ativo, observações |
| `aluno_turma` | em quais turmas cada aluno está (pode ser mais de uma) |
| `graduacoes` | histórico de faixa e graus com a data; a atual é a mais recente |
| `presencas` | aluno, turma e dia (uma presença por aluno, turma e dia) |
| `config` | nome da academia, do professor e a senha (só o hash) |

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

Para testar também no PostgreSQL, aponte `FREQ_TESTE_POSTGRES` para um servidor de teste.

## Esqueceu a senha?

No SQL Editor do Supabase:

```sql
UPDATE frequencia.config SET valor = '' WHERE chave = 'senha_hash';
```

Depois abra o app e crie outra (ele pede o código de instalação dos Secrets).
