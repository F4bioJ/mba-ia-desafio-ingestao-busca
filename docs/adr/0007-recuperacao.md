# ADR 0007: recuperação com k=10, CONTEXTO só com texto e cabeçalho sem tratamento

- **Status:** Aceito (2026-11-30)

## Contexto

- O enunciado fixa chunks de 1000 caracteres com overlap de 150 e `similarity_search_with_score(query, k=10)`.
- O PDF é uma tabela de 34 páginas, com cerca de 1.000 linhas no formato `Nome da empresa  R$ faturamento  ano de fundação`. O cabeçalho das colunas (`Nome da empresa Faturamento Ano de fundação`) **só aparece na página 1**.
- O `RecursiveCharacterTextSplitter` divide cada página separadamente e corta em quebras de linha. O resultado são **67 chunks**, cerca de 2 por página, sempre com linhas inteiras.
- Sem o cabeçalho, havia o risco de o LLM confundir as colunas de faturamento e ano nos trechos das outras páginas.

## Decisão

- Busca com `k=10` e **sem filtro de score**. Os 10 trechos mais próximos sempre vão para o prompt.
- O CONTEXTO leva **só o `page_content`** de cada trecho, separado por uma linha em branco (`\n\n`). Score e metadados ficam de fora.
- **Nenhum tratamento para o cabeçalho.** A decisão era testar antes e só acrescentar uma linha de legenda ao CONTEXTO se o LLM confundisse as colunas.
- **Resultado do teste (2026-11-30):**
  - "Em que ano foi fundada a Aliança Esportes ME?" foi respondida com **2002**, o valor correto, com a OpenAI e com o Gemini. Esse caso não isola o problema, porque, por causa do overlap, a linha aparece também no primeiro chunk da página 1, que traz o cabeçalho.
  - Para isolar, foram feitas perguntas de ano de fundação sobre empresas de outras páginas (Grão Transporte S.A., Dourado Logística ME, Safira Automotiva Indústria e Zenith Gás ME). Foram **8 de 8 respostas corretas** nos dois provedores. Com a OpenAI, duas delas (Grão Transporte e Dourado Logística) foram respondidas certo **sem nenhum cabeçalho no contexto**. Com o Gemini, o chunk do cabeçalho apareceu entre os 10 em todas.
  - O formato `R$ ...` do faturamento e o ano de quatro dígitos bastam para o modelo separar as colunas. A legenda não foi necessária.

## Alternativas consideradas

- **Filtro de score.** Descartaria trechos úteis em perguntas genéricas e não muda o comportamento nas perguntas fora do contexto, que o prompt já trata.
- **Incluir página e score no CONTEXTO.** Acrescenta ruído e muda o conteúdo que o enunciado manda concatenar.
- **Legenda das colunas no CONTEXTO.** Fica como alternativa se outro modelo passar a confundir as colunas.
- **Busca híbrida (vetorial + palavra-chave) ou SQL sobre a tabela.** Resolveria parte das limitações abaixo, mas foge do que o enunciado pede.

## Consequências

- **Perguntas de agregação não funcionam bem.** Exemplo medido: "quais empresas foram fundadas em 1931?" tem 13 respostas no PDF, uma em cada página. A busca semântica não distingue o ano 1931 de outros números da tabela, e os 10 trechos recuperados trouxeram só 1 ou 2 dessas linhas, conforme a formulação da pergunta. O modelo respondeu com fidelidade ao que recebeu, mas a resposta ficou incompleta. O mesmo vale para "qual a maior empresa", "quantas empresas" e afins.
- Perguntas sobre uma empresa citada pelo nome funcionam bem, porque o nome aparece literalmente no trecho.
- O modo debug mostra os 10 trechos, com score e página, para conferir o que o modelo recebeu.
