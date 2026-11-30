# ADR 0012: correção do `bootstrap_vector_ext` no `docker-compose.yml`

- **Status:** Aceito (2026-11-30)

## Contexto

O `docker-compose.yml` do repositório base tem um serviço `bootstrap_vector_ext` que deveria rodar `CREATE EXTENSION IF NOT EXISTS vector` depois que o Postgres fica saudável. Ele usava `entrypoint: ["/bin/sh", "-c"]` e `command: >` com o comando em várias linhas.

O Compose divide um `command` em texto em palavras. O `sh -c` recebia só `PGPASSWORD=postgres` como script, e o resto virava `$0`, `$1` etc. O shell fazia a atribuição e saía com código 0 **sem executar o `psql`**. O `\dx` no banco não mostrava a extensão `vector`. Para conferir: `docker inspect <container> --format "{{json .Config.Cmd}}"`.

Na prática, nada quebrava: o `PGVector` do `langchain-postgres` roda `CREATE EXTENSION IF NOT EXISTS vector` ao ser criado, e o usuário `postgres` é superusuário. Mas o serviço do compose não fazia o que prometia.

## Decisão

Trocar o `command` por uma **lista com um único item**, para que o `sh -c` receba o comando inteiro como uma string só:

```yaml
command:
  - >-
    PGPASSWORD=postgres
    psql "postgresql://postgres@postgres:5432/rag" -v ON_ERROR_STOP=1
    -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

O `container_name` (`postgres_rag`), a porta (5432), o banco, o usuário e o volume não mudam.

## Alternativas consideradas

- **Só documentar.** Deixaria no repositório um serviço que sai com sucesso sem fazer nada.
- **Remover o serviço e confiar no `PGVector`.** Funcionaria, mas muda a estrutura fornecida pelo enunciado.
- **Script de init em `/docker-entrypoint-initdb.d`.** Só roda com o volume vazio e exigiria mais um arquivo.

## Consequências

- Depois de `docker compose up -d`, o `bootstrap_vector_ext` sai com código 0 e `docker exec postgres_rag psql -U postgres -d rag -c "\dx"` mostra `vector` (0.8.7 na imagem `pgvector/pgvector:pg17`).
- O `ON_ERROR_STOP=1` faz o serviço sair com erro se o `CREATE EXTENSION` falhar, em vez de esconder o problema.
