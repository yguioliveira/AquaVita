# AquaVita v1.0.0 · Homologação final

**Parecer.** A revisão está apta a um deploy manual de homologação. A release e a redistribuição pública ficam pendentes da validação credenciada no Render, da medição de memória em funcionamento prolongado e das liberações de direitos e revisão agronômica.

## Revisões e escopo

- Branch `fix/validacao-final`. O remoto foi sincronizado com `9304aed72005894f2d53dd09e868b3c86a34cd4f`, que também serviu de base para os ensaios comparativos.
- Código e regressões em [`180cb110d9b222362cf7d924099753df27c3ef95`](https://github.com/yguioliveira/AquaVita/commit/180cb110d9b222362cf7d924099753df27c3ef95). O commit deste relatório contém a mesma revisão executável. Use o SHA completo da ponta da branch homologada no GitHub Actions para o deploy manual. [Execuções da branch](https://github.com/yguioliveira/AquaVita/actions/workflows/testes.yml?query=branch%3Afix%2Fvalidacao-final)
- A revisão preserva os pesos, os arquivos dos dois índices RAG, a regra visual v4.3 e as versões fixadas no lockfile. A verificação de integridade dos ativos da migração passou. O repositório permanece privado.

## Defeitos, causas e mudanças

| Problema | Evidência e causa confirmada | Correção e limites |
| --- | --- | --- |
| Porta 10000 fechada e timeout de `/prontidao` | No código original, Waitress era iniciado somente após imports, TensorFlow, CNN, OpenCV, RAG e construção dos clientes. Os logs eram configurados depois de importar o backend. O evento do deploy `dep-dcgm2vqjnfac739ei1o0`, descrito pelo proprietário, não identifica a etapa bloqueada. | Bind antecipado em `0.0.0.0:$PORT` com uma entrada WSGI leve. As sondagens recebem 503 até publicar o backend completo. As etapas registram duração, métricas de memória e tipo/local da falha, em logging síncrono. Após 90 s, há stack dump e estado terminal `inicio_expirado`. Resultado tardio é descartado. O aplicativo inicia um único worker de preparação. O monitor pode solicitar saída controlada após funcionamento saudável. O Render administra novas instâncias. |
| Open-Meteo 429 sem tentativa Visual Crossing registrada | A revisão inicial omitia silenciosamente Visual Crossing se a chave não estivesse carregada. O código mantinha uma trava global enquanto aguardava HTTP. O cultivo ainda podia usar uma implementação paralela. | Camada compartilhada, contador por provedor, concorrência limitada por provedor e atualização única por coordenadas arredondadas. Pausa do circuito por 429, falha transitória, timeout ou resposta inválida. `Retry-After` numérico ou data HTTP estende a pausa. Uma sondagem por provedor testa a reabertura. A configuração registra apenas a presença da chave. |
| Localização dependente do geocoder primário | Nome exato e UF passavam pelo Open-Meteo. Uma falha do geocoder também impedia resolver a cidade devolvida pelo ViaCEP. | Contingência com as sedes municipais do IBGE, arredondadas para 0,1°. O catálogo também detecta homônimos antes da consulta remota. A seleção fica com o usuário. CEP vai somente ao ViaCEP e coordenadas arredondadas vão à previsão. A interface conserva a localização confirmada se a previsão falhar. |
| Dados ausentes, janela parcial e contingência | A janela anterior exigia 14 datas. O cache de emergência ainda devolvia o campo de condição atual. | Até sete dias anteriores e sete dias de previsão separados por data local. O cartão inicial renderiza os três dias disponíveis entre hoje e depois de amanhã. A janela do Cultivo filtra pelo período e informa lacunas. Dados ausentes ficam nulos. A contingência dura até duas horas desde a consulta, limita-se à data da grade, inclui a data da atualização e omite condições atuais e alertas. |
| Fallback e métricas Gemini | Na versão fixada de `langchain-google-genai`, `max_retries=0` delega ao SDK. A contagem antiga lia mensagens apenas ao final de um grafo bem-sucedido. Um erro após a primeira chamada podia registrar `chamadas_llm=0`. | Uma tentativa HTTP por chamada de geração. O prazo do ReAct é de 45 s, com até 10 s por chamada e margem reservada para embeddings. A visão tem prazo de 25 s e até 15 s por chamada. A troca é limitada aos modelos configurados compatíveis e às falhas classificadas. O grafo preserva evidências recuperadas na pergunta e reaproveita os resultados sem transferir assinaturas internas do outro modelo. Contadores são incrementados durante a execução, inclusive se a resposta final falhar. |
| A conversa lembrava a foto, mas rejeitava a explicação | A triagem guardava só os títulos das hipóteses. O Cultivo omitia os títulos do prompt e validava as citações contra uma busca posterior, sujeita a recuperar trechos diferentes. Não foi possível recuperar os IDs rejeitados na execução de produção. | O resumo da foto guarda os IDs selecionados pelo RAG visual. A explicação consulta o trecho exato e verifica se há sobreposição entre sinais documentados e observações salvas. A resposta recupera a hipótese anterior e as verificações complementares, preserva a parte útil quando faltam fontes e mantém a validação das citações geradas pelo Cultivo. CNN e Gemini visual não são chamados nessa explicação. |
| Recuperação sob pressão de memória | Memória total, RSS e memória de trabalho estimada representam medidas diferentes. O monitor rejeitava trabalho sob pressão prolongada abaixo do limiar crítico, que podia persistir mesmo ocioso. | Mantidos limiares de 400/450/480 MB decimais e reservas iniciais de 22/16/14 MB para foto/PDF/texto. O log distingue total, anônimo, arquivos, inativo e RSS. Após amostra saudável, pressão elevada ociosa sustentada por 60 s também permite recuperação controlada. A pressão já presente na subida mantém a contenção sem armar uma nova saída preventiva. |

A falha do segundo deploy coincide com o cadastro de `VISUAL_CROSSING_API_KEY`. O status público de `/prontidao` devolveu 200 durante esta rodada. O endpoint da versão anterior não devolveu um SHA, e o painel privado e os logs dos dois deploys não estavam disponíveis no ambiente de execução. Continuam em aberto a identidade da instância ativa no teste anterior, o motivo de sua segunda inicialização e a hipótese de ela ter subido antes do cadastro. Os 19 minutos e a ausência de traceback/OOM são evidências fornecidas pelo proprietário.

### Contratos externos conferidos

- **Visual Crossing Timeline.** Posição `lat,lon`, limites de data no caminho `YYYY-MM-DD`, formato JSON, `unitGroup=metric` e `include=days,current`. Temperatura em °C, precipitação em mm e umidade/probabilidade em porcentagem. Usa `timezone` IANA para determinar a data local e `datetimeEpoch` quando presente para marcar a leitura atual. A consulta inclui margem nas datas delimitadas em UTC e recorta para a data da posição consultada. A previsão futura é estimada. O histórico regional pode combinar estações e outros dados do provedor. `queryCost` corrige a reserva conservadora de 16 registros por consulta com janela histórica. [Timeline](https://www.visualcrossing.com/resources/documentation/weather-api/timeline-weather-api/) · [Como se conta um registro](https://visualcrossing.com/resources/documentation/weather-data/what-exactly-is-a-weather-record) · [Plano gratuito](https://visualcrossing.com/resources/documentation/visual-crossing-weather-free-plan-free-weather-data-for-analysts-and-api-developers)
- **Cache, cotas e licenças.** Prioridade padrão Open-Meteo, configurável para Visual Crossing. Validade de 30 minutos e contingência até duas horas. O orçamento local diário é de 9.000 consultas de previsão Open-Meteo e 1.000 registros estimados Visual Crossing por processo em UTC. Reinícios e uso de outra aplicação na mesma conta/IP afetam a comparação com a cota real. Consulte o uso no provedor. A API gratuita Open-Meteo é para uso não comercial e os dados têm atribuição CC BY 4.0. A Visual Crossing exige a atribuição visível e restringe download público de dados brutos. O PDF credita a consulta Visual Crossing e remete à visualização dos valores diários na interface. [Open-Meteo](https://open-meteo.com/en/pricing) · [Licença Visual Crossing](https://www.visualcrossing.com/weather-data-editions/)
- **Gemini.** O catálogo oficial e as páginas individuais listam `gemini-3.5-flash-lite` e `gemini-3.1-flash-lite`, com imagens como entrada, function calling e geração padrão no Free Tier. O identificador `gemini-3.5-flash` da configuração anterior não consta no catálogo consultado e saiu dos padrões. A documentação descreve limites aplicados ao projeto e limites que variam por modelo. Uma cota diária, compartilhada ou de escopo indeterminado interrompe a alternância. Só uma limitação explicitamente restrita ao modelo e sem prazo de retry autoriza a alternativa. 400/401/403, falhas de ferramentas e erros de programação não disparam troca. 404 pausa o modelo, e falhas temporárias e timeouts podem usar alternativa. As métricas distinguem tentativas, falhas, respostas, tokens recebidos e modelo final. A listagem autenticada da conta Render ainda é pendente. Embeddings permanecem em `gemini-embedding-001`, 768 dimensões e `RETRIEVAL_QUERY`. [Catálogo](https://ai.google.dev/gemini-api/docs/models) · [3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite) · [3.1 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite) · [Preços](https://ai.google.dev/gemini-api/docs/pricing) · [Limites](https://ai.google.dev/gemini-api/docs/rate-limits) · [Listagem](https://ai.google.dev/api/models#method:-models.list)

### Arquivos modificados

| Área | Arquivos |
| --- | --- |
| Inicialização, inferência e memória | `servidor.py`, `app.py`, `analise_folha.py`, `aquavita/inicializacao.py`, `aquavita/memoria.py` |
| Clima, localização e interface | `clima.py`, `aquavita/servicos/clima.py`, `aquavita/dados/sedes_ibge_2022.csv`, `web/index.html`, `relatorio.py` |
| Gemini e evidências visuais | `aquavita/servicos/gemini.py`, `cultivo_agente.py`, `cultivo_v151.py`, `segunda_opiniao.py`, `rag_heatmap.py` |
| Testes e configuração | `tests/conftest.py`, `tests/navegador.cjs`, `tests/recuperacao_wsgi.py`, `tests/test_memoria.py`, `tests/test_regressoes_v100.py`, `render.yaml`, `.env.example` |
| Documentação | `README.md`, `CHANGELOG.md`, `docs/ARQUITETURA.md`, `docs/LICENCAS_E_DADOS.md`, este relatório |

## Resultados dos testes

- Python 3.12.14 e lock Linux, com 90 dependências consistentes. Baseline offline de 83 aprovados e dois testes reais ignorados. Revisão offline de **102 aprovados**. Com os testes públicos habilitados, a suíte completa registrou **104 aprovados**.
- `RUN_LIVE_TESTS=1 python -m pytest -q -m live` passou em dois cenários reais públicos de CEP, geocodificação/seleção de cidade e previsão. Visual Crossing e Gemini credenciados ficaram fora dessa execução.
- Uma consulta real à variante pública Timeline, sem credenciais e para coordenadas municipais de Campinas, retornou HTTP 200, JSON, fuso `America/Sao_Paulo`, 16 datas e `queryCost=9`. O normalizador da aplicação processou a resposta capturada em sete dias históricos, sete de previsão, três no cartão e uma condição atual com instante. Isso confirma o contrato de dados nesse endpoint. O fallback com a chave e os limites do projeto Render segue pendente. [Timeline público](https://www.visualcrossing.com/resources/documentation/weather-api/free-weather-api-no-key/)
- O texto extraído de um PDF real com dados de contingência simulados confirmou a atribuição Visual Crossing, a data da atualização e a indicação para consultar os valores diários na interface.
- `python tests/recuperacao_wsgi.py` executou Waitress, simulou pressão crítica de 490 MB, observou saída 75 e confirmou a prontidão de um novo processo e a expiração do histórico volátil. Pressão elevada ociosa e inicialização sob pressão também têm testes unitários.
- `node tests/navegador.cjs` com Playwright 1.66.0 e Chromium verificou viewports de 320 e 1.366 px, seleção de município, contingência atribuída sem leitura atual, retomada de erros, envio único, download simulado, navegação por fontes, foco e renderização segura.
- As regressões novas injetaram Open-Meteo 429 e Visual Crossing 200, indisponibilidade dos dois, chave ausente, respostas malformadas/incompletas, esperas concorrentes, Gemini 503 seguido de sucesso, todos os modelos indisponíveis, 429 compartilhado, 404, 401/403, timeout, referência inexistente, validade do cache, pressão de memória e inicialização incompleta.
- GitHub Actions. A execução [da base `9304aed`](https://github.com/yguioliveira/AquaVita/actions/runs/49576515955) estava verde. O workflow do commit de entrega roda Linux, Windows e Chromium. [Status da branch](https://github.com/yguioliveira/AquaVita/actions/workflows/testes.yml?query=branch%3Afix%2Fvalidacao-final)

### Matriz de homologação

A classificação refere-se a esta revisão. Provas de funcionamento relatadas para versões anteriores permanecem evidência histórica.

| Nº | Cenário | Classificação | Evidência ou pendência |
| ---: | --- | --- | --- |
| 1 | Inicialização e prontidão | Aprovado com ressalvas | 503 → 200 em HTTP local. Deploy Render pendente. |
| 2 | Recuperação após reinicialização | Aprovado com ressalvas | Saída 75, novo processo e memória de sessão reiniciada em ensaio isolado. Supervisor Render a confirmar. |
| 3 | Cidade e UF | Aprovado | Campinas, SP em serviços reais. |
| 4 | CEP | Aprovado | Campinas e São Paulo por ViaCEP real. |
| 5 | Municípios homônimos | Aprovado | Catálogo IBGE e seleção simulada ponta a ponta no navegador. |
| 6 | Previsão Open-Meteo | Aprovado | Duas consultas reais com a janela completa no teste de serviços públicos. |
| 7 | Fallback Visual Crossing | Aprovado com ressalvas | HTTP 429 → 200 simulado. Contrato confirmado com resposta Timeline pública real. Chave e plano ativos pendentes. |
| 8 | Ambos os provedores indisponíveis | Aprovado | Falhas injetadas, resposta controlada e localização retida. |
| 9 | Cache meteorológico | Aprovado | Cache novo, deduplicação e concorrência entre posições simulados. |
| 10 | Cache de contingência | Aprovado | Idade, expiração, atribuição e ausência de leitura atual. |
| 11 | Circuit breaker | Aprovado | Retry-After HTTP, janela de pausa e fallback simulados. |
| 12 | Cultivo com referências | Aprovado com ressalvas | RAG real, geração e embeddings de consulta simulados. Gemini credenciado pendente. |
| 13 | Perguntas sobre clima | Aprovado com ressalvas | Suíte de período e reaproveitamento de clima, chamada Gemini simulada. |
| 14 | Fallback Gemini | Aprovado com ressalvas | SDK e ReAct simulados para 503, indisponibilidade, timeout e cota compartilhada. Conta Render pendente. |
| 15 | Declaração e recuperação de memória textual | Aprovado | Declaração, correção e recuperação de fatos no Flask. |
| 16 | Folha saudável | Aprovado com ressalvas | CNN real sobre imagens sintéticas, com espécie simulada, e evidência histórica de produção. |
| 17 | Folha com alteração | Aprovado com ressalvas | CNN/RAG/Grad-CAM locais, foto sintética e segunda opinião simulada. |
| 18 | Imagens inconclusivas | Aprovado com ressalvas | Rotas de dúvida, divergência e nova foto sob teste determinístico. Amostras reais na nova revisão pendentes. |
| 19 | Outras espécies | Aprovado com ressalvas | Segunda opinião simulada confirma rejeição. Teste real nesta revisão pendente. |
| 20 | Grad-CAM | Aprovado com ressalvas | CNN original e 25 mapas por revisão em carga isolada. Imagens sintéticas. |
| 21 | RAG especializado | Aprovado com ressalvas | Base real e busca lexical. Embedding remoto credenciado nesta revisão pendente. |
| 22 | Explicação das hipóteses pela memória visual | Aprovado com ressalvas | Regressão usa três trechos reais, sinais controlados, fontes inválidas e evidência insuficiente. Repetição da foto real no Render pendente. |
| 23 | Comparação e seleção de análise anterior | Aprovado | Comparação de duas folhas, escolha por ID, aba, sessão e expiração verificadas. |
| 24 | Geração e download PDF | Aprovado | Cinco PDFs reais por execução de carga e download automatizado no navegador com API simulada. |
| 25 | Busca de agrônomos | Aprovado com ressalvas | Fallback público e provedor integrado simulado. Places credenciado não executado. |
| 26 | Isolamento entre sessões | Aprovado | Memórias, casos e PDFs testados com cookies de sessões diferentes. |
| 27 | Desktop e mobile | Aprovado com ressalvas | Chromium em dois viewports com API simulada. Revisão manual no Render pendente. |
| 28 | Falhas externas | Aprovado com ressalvas | Falhas HTTP e de rede simuladas, com testes públicos seletivos. Incidente do Render não reproduzido. |
| 29 | Consumo de memória em operações sucessivas | Aprovado com ressalvas | Comparação de 25 operações locais. Medição prolongada no cgroup de 512 MiB pendente. |
| 30 | Referências e segurança | Aprovado com ressalvas | IDs inválidos rejeitados, acesso cruzado negado, arquivos privados e XSS cobertos. Revisão agronômica pendente. |

### Memória e desempenho

Ambiente isolado Linux/Python 3.12, duas CPUs de cgroup e limite compartilhado de 8 GiB. Configuração nativa de TensorFlow/BLAS de uma thread, `MALLOC_ARENA_MAX=2`. Foram feitos dois tipos de ensaio.

| Medida | `9304aed` | Revisão |
| --- | ---: | ---: |
| Primeira resposta HTTP de `/prontidao`, modo Render e porta dinâmica | 200 aos 2,675 s | 503 aos 0,034 s |
| Prontidão no mesmo ensaio WSGI | 2,675 s | 2,507 s |
| RSS anônimo no momento da prontidão | 280,0 MB | 280,1 MB |
| RSS inicial do processo de carga | 586,4 MB | 587,6 MB |
| Pico de RSS durante a carga | 700,7 MB | 709,0 MB |
| RSS ao fim da carga | 636,9 MB | 633,3 MB |
| RSS anônimo ao fim da carga | 261,1 MB | 258,2 MB |
| Latência mínima, mediana e máxima da operação | 119, 202 e 393 ms | 120, 194 e 449 ms |

A sondagem de startup usou valores de teste para construir os clientes sem chamada real. Na revisão, a importação do TensorFlow durou 1,226 s, a CNN/Grad-CAM 0,093 s, o carregamento dos índices 0,006 s e os clientes de cultivo 0,024 s. Os valores são uma amostra local, sensível ao cache do sistema e ao agendamento. O cgroup compartilhado da máquina registrou 1.582,2 MB totais e 1.152,4 MB de trabalho estimado ao final da preparação. Esses números incluem outros processos e cache e não estimam o consumo de uma instância Render.

A carga usou 25 uploads com fotos sintéticas de 320 a 2.500 px, segunda opinião controlada, CNN e RAG reais, cinco downloads PDF e sondagem concorrente de prontidão. Cada revisão obteve 15 folhas classificadas como saudáveis, 10 com alteração, 25 mapas e 10 conjuntos de hipóteses. A revisão chegou ao pico na décima operação e o RSS amostrado ficou em 633,2–633,3 MB nas operações 15 a 25. O RSS em arquivos foi de 375,1 MB ao final. O cgroup da carga foi compartilhado. A admissão pelo limite de produção foi avaliada por simulação, sem usar os valores do cgroup compartilhado para restringir o ensaio.

A alta do pico RSS e as variações da mediana/máxima em uma única execução não sustentam alteração das reservas. Os 534,4 MB de cgroup da instância anteriormente bloqueada e os 365 MB totais/323,4 MB de trabalho no boot posterior são observações de produção informadas anteriormente. O teste não mede vazamentos de longo prazo, latência a 0,1 CPU nem margem para os clientes reais e PDFs com fotos de produtores.

## Ambiente do Render

| Variável | Classificação e valor recomendado |
| --- | --- |
| `AQUAVITA_EXIGIR_ESPECIE` | Manter `1` no serviço público. Padrão sob Render. A confirmação da espécie protege o fluxo de hipóteses. |
| `AQUAVITA_HOST` | Redundante no Render, onde o bind é sempre `0.0.0.0`. Pode ser removida do painel pelo proprietário. Em execução local é opcional e o padrão é `127.0.0.1`. |
| `AQUAVITA_LOG_MEMORIA` | Obsoleta para esta revisão. A busca no código de execução e nas dependências usadas para monitoramento não encontrou leitor dessa variável. Pode ser removida do painel pelo proprietário. A instrumentação do boot usa logging próprio. |
| `AQUAVITA_MEM_ALERTA_MB` | Manter `400`. Padrão em MB decimais. |
| `AQUAVITA_MEM_CRITICA_MB` | Manter `480`. Padrão em MB decimais. |
| `AQUAVITA_MEM_PRESSAO_MB` | Manter `450`. Padrão em MB decimais. O cgroup pode reduzir os limiares efetivos conforme seu menor limite. |
| `AQUAVITA_MEM_REINICIAR` | Manter `1` no Render. Padrão da hospedagem para saída preventiva, condicionada a uma amostra saudável. |
| `AQUAVITA_MEMORIA` | Manter `1` no Render. Padrão da hospedagem para admissão, limpeza e monitoramento. |
| `AQUAVITA_SECRET_KEY` | Obrigatória operacionalmente para sessões consistentes após reinício. Manter o segredo persistente existente. Em execução de desenvolvimento o código pode usar um segredo aleatório por processo. |
| `GEMINI_API_KEY` | Obrigatória para cultivo generativo e confirmação visual por Gemini. Boot pode operar degradado sem ela. Manter o segredo do projeto gratuito. |
| `LANGCHAIN_TRACING_V2` | Opcional. A versão fixada do LangSmith ainda consulta `TRACING_V2` antes de `TRACING`. Manter `false` ou remover se o padrão local estiver em vigor e não houver outro override. |
| `LANGSMITH_TRACING` | Opcional. Alias moderno consultado como fallback. Manter `false` ou remover sob as mesmas condições, com rastreamento externo desativado. |
| `MALLOC_ARENA_MAX` | Opcional, consumida pelo alocador glibc no início do processo. Manter `2` no Render até teste comparativo com o mesmo conjunto de imagens. |
| `PYTHON_VERSION` | Manter `3.12.14`, usada pelo runtime do Render na instalação. |
| `TF_CPP_MIN_LOG_LEVEL` | Opcional, lida pelo TensorFlow antes do import. O código usa `2` se ausente. Pode ser removida para adotar esse padrão ou ajustada temporariamente durante uma investigação. |
| `VISUAL_CROSSING_API_KEY` | Necessária para habilitar o provedor configurado com chave. Manter o segredo existente. Em sua ausência, o serviço registra `motivo=sem_chave` quando precisaria usar essa alternativa. |
| `AQUAVITA_CLIMA_PRIMARIO` | Opcional. Padrão `open_meteo`. Use `visual_crossing` em uma janela controlada de homologação credenciada e depois restaure a prioridade desejada. |
| `AQUAVITA_GEMINI_MODEL` | Opcional. Padrão `gemini-3.5-flash-lite`. |
| `AQUAVITA_GEMINI_MODELOS_FALLBACK` | Opcional. Lista separada por vírgulas. Padrão alternativo `gemini-3.1-flash-lite` para o principal padrão. |
| `AQUAVITA_GEMINI_MODELOS_VISUAIS` | Opcional. Padrão `gemini-3.5-flash-lite,gemini-3.1-flash-lite`. Verificar overrides antigos. |
| `PORT`, `RENDER`, `RENDER_GIT_COMMIT` | Variáveis da plataforma. Porta default 10000 no Render. O SHA fornecido pela plataforma aparece em `/saude` quando disponível. |

Opcionalmente, `GOOGLE_MAPS_API_KEY` ativa o provedor de busca de agrônomos, sujeito às condições da conta. A busca externa continua disponível sem chave. A tabela documenta a configuração recomendada. Nenhuma variável foi alterada no serviço ativo.

## Deploy e rollback

1. Manter o serviço no plano Free e o deploy automático desativado. Verificar que o GitHub Actions da ponta de `fix/validacao-final` concluiu com êxito. Selecionar esse SHA no deploy manual do Render. [Deploy do Render](https://render.com/docs/deploys)
2. Usar o build `python -m pip install -r requirements-linux-py312.lock.txt`, start `python -u servidor.py` e health check `/prontidao`. Conferir as variáveis do painel sem copiar os valores secretos.
3. Conferir `evento=porta_aberta`, fases de import e preparação, `evento=backend_publicado` e `capacidade=True`. Verificar 200 em `/prontidao` e o SHA e os componentes em `/saude`. Em caso de falha, salvar os eventos sanitizados da etapa, o aviso de timeout e as métricas de memória. [Health checks](https://render.com/docs/health-checks)
4. Confirmar Visual Crossing com uma consulta controlada na instância de homologação, pela prioridade configurável ou por indisponibilidade natural do primário. Conferir fonte, dias, `queryCost` implícito no consumo ajustado e ausência de dados atuais em contingência. Confirmar os modelos disponíveis e cotas no projeto Gemini e repetir cultivo com fontes, imagem saudável, alterada, inconclusiva e de outra espécie em desktop e celular. Repetir a pergunta registrada sobre as três hipóteses e baixar o PDF. Usar fotos autorizadas e volume leve na instância gratuita.
5. Acompanhar RSS, memória total, anônima, cache de arquivos e trabalho estimado durante uso habitual. Se a revisão ficar indisponível, usar o rollback para o deploy estável anterior `dep-dcglrcsipgvc73821o9g` após confirmar o SHA e os eventos no painel. Verificar `/prontidao` e `/saude` e, se preciso, aponte novamente para a configuração indicada pelo último deploy saudável. Casos, conversas e PDFs em memória expiram com a troca do processo. [Rollback do Render](https://render.com/docs/rollbacks)

## Riscos residuais e pendências do proprietário

- Executar o deploy de homologação e confirmar clientes e cotas reais. O ambiente de trabalho não tinha as credenciais da conta Render e não reproduz a franquia de memória/CPU do plano Free. Desempenho frio, disponibilidade de modelos por projeto e comportamento prolongado sob 512 MiB continuam em aberto.
- Confirmar com os provedores a modalidade da conta, limites, retenção e condições de uso público antes da release. O Free Tier Gemini informa que pode utilizar conteúdo para melhoria de produtos. O envio de dados e fotos depende da política de privacidade, comunicação ao produtor e autorização aplicável.
- Revisar textos, imagens, fontes, modelo e logo quanto à redistribuição e ao escopo acadêmico. Consolidar autoria e permissões com os responsáveis. Submeter a base especializada, as verificações de campo e as orientações climáticas a revisão agronômica independente. [Licenças e dados](LICENCAS_E_DADOS.md)
