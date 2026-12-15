# Ajustes após a homologação de `11493de`

## Evidência da rodada no Render Free

A equipe testou o commit `11493de` com Gemini real e leitura de cgroup. O modelo ficou pronto em 15,70 s, com 337,3 MB registrados após a inicialização.

| Foto | Tempo | Memória registrada | HTTP |
| --- | ---: | ---: | ---: |
| Saudável | 10,90 s | 385,5 MB | 200 |
| Micosferela | 8,87 s | 358,9 MB | 200 |
| Diplocarpon | 7,09 s | 427,1 MB | 200 |
| Bordas queimadas | 8,21 s | 390,3 MB | 200 |
| Tomateiro | 4,57 s | 389,9 MB | 200 |
| Sintomática | 3,48 s | 420,2 MB | 200 |

Foram observadas limpezas de 403,1 para 351,6 MB, de 422,1 para 356,6 MB e de 419,8 para 380,5 MB. A rodada terminou sem OOM, respostas 503, pressão crítica ou reinício. A imagem de tomateiro foi reconhecida como fora do escopo. 427,1 MB foi a maior leitura registrada nessa rodada. As fotos e a amostragem servem à homologação funcional. A precisão da CNN exigiria referências independentes e uma avaliação própria.

## Causas e correções

| Ajuste | Causa | Correção |
| --- | --- | --- |
| AJ-01 · Período da previsão | A ferramenta de clima, o adaptador e o cartão usavam sete dias fixos. | A mesma janela alimenta ferramenta, totais, resposta e cartão. O padrão continua em sete dias. Pedidos acima dos dados disponíveis informam a cobertura. |
| AJ-02 · Clima nas orientações | Os dados chegavam à ferramenta, mas o texto podia ignorar os valores. | A resposta relaciona temperatura, precipitação e diferenças entre as datas, com verificações condicionais em campo. |
| AJ-03 · Linguagem | Uma instrução do prompt podia aparecer literalmente ao produtor. | A orientação equivalente foi escrita em linguagem direta e a expressão observada é normalizada na saída. |
| AJ-04 · Markdown | O formatador escapava o conteúdo sem reconhecer itálico e podia processar links e referências em sequência incompatível. | Itálico, negrito, listas, referências, tabelas, espaçamentos, acentos e entidades passam pelo formatador com escape de HTML e links HTTPS. |
| AJ-05 · Metadados | O cartão interpolava o objeto `localizador` como texto. | O cartão lê o valor do localizador e monta instituição, data e referência a partir dos campos presentes. |
| AJ-06 · Memória textual | Uma pergunta factual composta caía nas regras de cobertura de dúvidas técnicas. | A consulta de fatos passa pela memória da sessão antes da regra técnica. As perguntas técnicas mantêm a exigência de fontes. |
| AJ-07 · Escopo das fontes | Uma passagem sobre recirculação era recuperada sem explicitar as condições da publicação. | Fatos do cultivo acompanham a busca. A resposta e o cartão indicam quando a fonte trata de recirculação, sistema fechado, fertirrigação ou outra configuração específica. |
| AJ-08 · Segunda opinião | A descrição livre permitia sugerir uma causa provável com base na aparência. | A resposta visual usa rótulos de triagem, checagem de espécie e um catálogo de alterações observáveis. A recuperação especializada fundamenta hipóteses a investigar. |
| AJ-09 · Semelhança | A normalização fazia a hipótese mais bem colocada parecer ter 100% de certeza. | Cartão e PDF apresentam ordem qualitativa, sinais correspondentes e referência. O ranking de busca foi preservado e os resultados exigem evidência visual compartilhada. |
| AJ-10 · Clima na análise visual | Alertas regionais eram usados para recomendar sombra ou irrigação sem verificação local. | As orientações pedem que o produtor confira molhamento, temperatura, drenagem e umidade no cultivo antes de ajustar o manejo. |
| AJ-11 · Fotografia | A interface pedia uma ou duas folhas e a moldura pedia uma. | Captura, upload e nova foto pedem uma folha nítida por imagem. A moldura é apresentada como auxílio opcional. |
| AJ-12 · Memória visual | A conversa recebia apenas o último contexto genérico da aba. O botão não identificava a análise selecionada. | Cada análise tem um identificador opaco. Seleção, descrição e comparação usam resumos vinculados à conversa e sinalizam quando as fotos pertencem a casos diferentes. |
| AJ-13 · Fidelidade semântica | Fatos em linguagem livre podiam ser confundidos na interpretação do histórico. | A sessão distingue nome da plantação, espécie, cultivar, sistema, irrigação, local e condições informadas. Atualizações explícitas substituem o valor anterior. |
| AJ-14 · Pipeline e Top 3 | O código podia descartar a evidência da CNN inconclusiva e ignorar a busca se o Gemini decidisse. | A evidência fica disponível para consolidação. A rota chama a recuperação especializada quando a classe final da folha elegível é não saudável. O Top 3 exige três hipóteses com sinais compatíveis e o cartão explicita lacunas. |
| AJ-15 · Sistema visual | Ações estáticas e dinâmicas tinham estilos por funcionalidade. | As ações usam variantes primária, secundária e terciária e compartilham alinhamento, tipografia, foco visível e estados de carregamento e desabilitado. |

## Pipeline visual

1. Validar arquivo, tamanho e margem de memória. Decodificar e preparar a região da folha.
2. Executar a CNN v4.1 e a regra externa v4.3. Gerar Grad-CAM quando a imagem fornece uma região aplicável. O mapa mostra a atenção da CNN.
3. Consultar a segunda opinião quando a foto for elegível e o provedor estiver configurado. A etapa usa uma imagem reduzida e mantém o tratamento existente de indisponibilidade e tentativas entre modelos configurados.
4. Consolidar a triagem. O modo público exige confirmação de morangueiro. A falha da CNN encerra a análise antes do Gemini. Uma espécie rejeitada ou indeterminada em modo público fica sem hipóteses de morangueiro.
5. Para uma folha elegível com alteração, usar sinais observados na região do Grad-CAM e na segunda opinião para a busca lexical ou híbrida. Apresentar até três hipóteses com justificativa, forma de investigar, limite e referência.
6. Registrar observações compactas vinculadas à análise e à conversa. Imagens reduzidas para PDF seguem os limites e a expiração próprios dos relatórios.

Os logs agrupam `validacao_preparo`, `preprocessamento`, `cnn`, `gradcam`, `gemini`, `consolidacao_escopo` e `rag_especializado` pelo campo `fluxo`. As etapas informam duração em milissegundos, estado e, com o monitor habilitado, a medição de memória disponível. A busca também registra a contagem retornada. O identificador do log é específico da requisição. Nome da foto, texto, chaves e identificadores de conversa ficam fora desse log.

A base existente tem entradas para excesso de sais e deficiência de potássio. A ocorrência de necrose marginal também pode aparecer em outra hipótese recuperada. Essas possibilidades exigem verificações adicionais, como histórico de adubação e rega e, quando aplicável, condutividade elétrica. A orientação de confirmação depende da referência e a revisão agronômica independente da cobertura continua pendente. [Excesso de sais · Embrapa](https://www.cnpuv.embrapa.br/uzum/morango/sal.html) · [Queima foliar · NC State Extension](https://content.ces.ncsu.edu/leaf-scorch-of-strawberry)

## Ensaios locais e regressões

| Teste | Resultado e alcance |
| --- | --- |
| Python 3.12, Windows, `python -m pytest -q -rs` | 78 aprovados e 2 testes externos ignorados. Cobertura de memória factual e visual, RAG, escopo das fontes, período de previsão, ordem das etapas, Top 3, espécie, falhas de provedor, expiração, concorrência, PDF e busca de agrônomos com fallback. |
| Serviços públicos, `RUN_LIVE_TESTS=1` e `pytest -q -m live` | 2 aprovados. ViaCEP, IBGE e Open-Meteo com consultas de Campinas, São Paulo e coordenadas. |
| Edge automatizado, `tests/navegador.cjs` | Aprovado com respostas simuladas. Verifica localidades, envio único, HTTP inválido, PDF, fontes, seleção de foto, renderização segura de Markdown, foco por teclado e disposições desktop e celular. |
| Waitress local, `python tests/recuperacao_wsgi.py` | Sob pressão simulada, o processo saiu com código 75. O testador iniciou outro processo, confirmou a prontidão e verificou que o histórico volátil havia expirado com o reinício. |
| Dependências instaladas, `python -m pip check` | Sem conflitos. |

As regressões reproduzidas incluíram a pergunta composta que retornava `sem_cobertura`, a recuperação visual da aba sem seleção específica, o período de sete dias em um pedido de três, `[object Object]` nas fontes e a triagem não saudável sem hipóteses quando o Gemini decidia. A revisão também verificou espécie fora do escopo e não confirmada por respostas simuladas. O ensaio anterior no Render é a evidência com Gemini real para a foto de tomateiro.

### Carga de 25 requisições em cada execução

CPU local no Windows, processo novo por execução, cliente HTTP de teste do Flask e cinco entradas repetidas na mesma ordem. O conjunto tinha uma folha manchada, uma saudável, um PNG reduzido, bordas queimadas e uma variante redimensionada para 4.000 px para testar o custo de decodificação. Foram verificados Grad-CAM e quatro downloads PDF por execução. A latência inclui a geração do PDF nas quatro iterações correspondentes. A memória em MiB é o conjunto de trabalho do processo segundo a API do Windows.

| Execução | RSS inicial | Pico de RSS | RSS final | Latência mínima, mediana e máxima |
| --- | ---: | ---: | ---: | --- |
| `11493de`, CNN real e busca lexical | 272,7 MiB | 419,2 MiB | 347,9 MiB | 200, 294 e 1.180 ms |
| Revisão corrigida, CNN real e busca lexical | 273,8 MiB | 405,1 MiB | 347,9 MiB | 236, 370 e 1.240 ms |
| Revisão corrigida, CNN real, Gemini simulado e busca lexical | 273,1 MiB | 408,9 MiB | 351,9 MiB | 211, 344 e 1.067 ms |

| Pico acumulado | Foto 5 | Foto 10 | Foto 15 | Foto 20 | Foto 25 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `11493de`, sem Gemini | 412,3 | 414,6 | 416,9 | 418,5 | 419,2 |
| Revisão, sem Gemini | 398,4 | 400,4 | 401,7 | 405,1 | 405,1 |
| Revisão, Gemini simulado | 401,6 | 403,9 | 405,9 | 408,8 | 408,9 |

Com CNN e base reais, a segunda opinião simulada forneceu sinais visuais controlados. As 15 classificações não saudáveis decididas pela CNN e as cinco decididas após uma CNN inconclusiva apresentaram três hipóteses fundamentadas nos sinais fornecidos ao buscador. As cinco saudáveis ficaram sem hipóteses. No ensaio sem segunda opinião, as 15 folhas não saudáveis retornaram duas hipóteses compatíveis e a lacuna ficou explícita. As cinco fotos de bordas queimadas permaneceram inconclusivas nesse modo. Os testes de ordem verificaram CNN → Grad-CAM → Gemini → consolidação → RAG, uma execução lógica por etapa aplicável.

O pico baixou 14,1 MiB no par de ensaios sem Gemini e a mediana subiu 76 ms. Cada linha representa uma execução de carga. Essas amostras dependem do conjunto de imagens, da máquina e da instrumentação. RSS local e memória total de cgroup são medidas distintas. A série com Gemini simulado não mede latência de rede nem confirma que o Gemini real extraia os mesmos sinais.

## Implantação, memória e privacidade

O `render.yaml` mantém `AQUAVITA_MEMORIA=1`, `AQUAVITA_MEM_ALERTA_MB=400`, `AQUAVITA_MEM_PRESSAO_MB=450`, `AQUAVITA_MEM_CRITICA_MB=480`, `AQUAVITA_MEM_REINICIAR=1` e `AQUAVITA_EXIGIR_ESPECIE=1`. Esses limiares usam MB decimais. Configure `GEMINI_API_KEY` como segredo do serviço. `GOOGLE_MAPS_API_KEY` é opcional para a busca integrada. A segunda opinião real e o relançamento pelo Render da revisão atual requerem homologação no ambiente hospedado.

O monitor usa cgroup quando disponível e limita a admissão de operações pesadas. Sob alerta limpa dados expirados. Uma pressão crítica persistente aciona drenagem e saída 75 quando as condições permitem. A reinicialização pode apagar conversas, casos e PDFs em memória. O resumo visual tem expiração de 30 minutos, até seis análises por conversa e cem no processo. Expiração e limpeza também se aplicam aos casos e relatórios, com retenção própria. [Auditoria do monitor](VALIDACAO_FINAL.md#monitor-e-recuperação)

A revisão preserva os pesos da CNN e as duas bases RAG. A interface escapa conteúdo antes de montar a marcação, restringe endereços externos a HTTPS e verifica sessão nas rotas de memória e PDF. A segunda opinião recebe uma miniatura da foto conforme o fluxo existente. Capturas locais usam respostas controladas e uma foto de referência de Michal Maňas, CC BY 2.5, e são entregues separadamente do Git. A publicação de pesos, fotos, textos ou outros materiais segue as permissões específicas de cada ativo. [Foto de referência](https://commons.wikimedia.org/wiki/File:Mycosphaerella_fragariae.jpg) · [Licenças e procedência](LICENCAS_E_DADOS.md)

## Última homologação no Render Free

1. Após implantar o novo SHA em homologação, abra `/prontidao` e confirme a inicialização e a memória de cgroup. Envie fotos autorizadas de morangueiro saudável, folhas com manchas e bordas queimadas, e folha de tomateiro. Confira espécie, Grad-CAM, logs na ordem esperada, hipóteses fundamentadas ou lacuna explícita. Prolongue a sequência até 20 análises dentro da cota, sem induzir pressão crítica no serviço público.
2. Na mesma conversa, declare nome da plantação, substrato e gotejamento. Pergunte pelos três fatos, abra uma foto anterior, compare com outra e baixe o PDF. Confira links e escopo das fontes com uma pergunta técnica. Em outra sessão, verifique o isolamento. No celular, capture uma folha pela câmera e confira o foco e a disposição dos controles.
3. Peça previsão de três dias para Campinas e verifique se texto, cartão e orientações usam o mesmo período. Se Places estiver configurado, confira o provedor real com uma busca e uma localidade sem retorno. Teste o relançamento após saída 75 apenas em ambiente isolado que possa ser reiniciado.

Os ensaios locais sustentam o envio da branch para homologação. A decisão de release depende do reteste hospedado, da avaliação de longa duração e das permissões de distribuição.
