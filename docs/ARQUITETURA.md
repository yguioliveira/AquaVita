# Arquitetura da versão local

## Componentes

O navegador acessa a interface e o Flask no mesmo endereço. O Flask escolhe os fluxos por rotas e regras Python. O agente de texto usa `langchain.agents.create_agent` com ferramentas de RAG e clima; a migração não introduziu um novo grafo nem substituiu o orquestrador Flask por outro framework.

```mermaid
flowchart TD
    UI[Interface no navegador] --> API[Flask local]
    API -->|pergunta| CULT[Cultivo v1.5.1]
    CULT --> RAG[73 trechos gerais + 21 especializados]
    CULT --> LLM[Gemini e embeddings de consulta]
    CULT --> TEMPO[Cache climático · Open-Meteo · Visual Crossing]
    API --> TEMPO
    API -->|foto| CNN[CNN v4.1 e regra v4.3]
    CNN --> CAM[Grad-CAM + OpenCV]
    CAM --> HIP[Hipóteses na base especializada]
    API --> OP[Checagem e segunda opinião Gemini]
    API --> LOC[ViaCEP · geocodificação · catálogo IBGE]
    API --> PDF[ReportLab: relatório para agrônomo]
```

## Rotas

| Método e caminho | Entrada | Resultado |
| --- | --- | --- |
| `GET /` | — | Interface HTML |
| `GET /saude` | — | Disponibilidade do modelo, agente e hipóteses |
| `GET /prontidao` | — | 200 com backend preparado e capacidade disponível, 503 durante preparação ou indisponibilidade |
| `POST /perguntar` | JSON com `texto`, `local` e `nome` opcionais | Resposta, fontes e clima quando disponíveis |
| `POST /analisar` | Multipart `foto`; `local` como JSON e `nome` opcionais | Classe, mapa, hipóteses e link do PDF quando aplicável |
| `POST /clima` | JSON com `cep`, `cidade` ou `lat`/`lon` | Condições, previsão e alertas regionais |
| `GET /relatorio/<id>` | ID de um caso e cookie da sessão proprietária | PDF, ou 404 por expiração, reinício ou outra sessão |
| `POST /agronomos/buscar` | JSON com cidade ou cidade e UF | Contatos publicados, estado do provedor e link de busca externa |
| `GET /agronomos/<id>` | ID de caso e cookie da sessão proprietária | Busca opcional pela cidade do caso |

Uploads acima de 25 MiB de requisição retornam 413. A decodificação aceita somente formatos suportados e fotos estáticas de até 20 megapixels. Um arquivo com extensão incompatível retorna 400, uma foto inválida retorna 422, uma falha de inferência retorna 500 e um modelo indisponível retorna 503. As rotas JSON têm limite de 16 KiB.

A memória de usuário usa um cookie assinado e a conversa pode ter um identificador por aba. O servidor associa cada aba à sessão proprietária e ignora históricos ou laudos enviados pelo navegador como autoridades. Casos visuais e relatórios têm expiração de 30 minutos. O Cultivo usa um histórico de até seis entradas recentes do produtor. A memória fica em um processo Waitress, que limita conexões, uploads e concorrência dos fluxos caros. A implantação em múltiplas réplicas exigiria rever como o estado da sessão é armazenado e roteado.

## RAG

As matrizes originais têm 73 × 768 e 21 × 768, float32 e normalização L2. `cultivo_v151.carregar_indices` valida contrato, IDs, conteúdo ordenado e dimensões. A busca visual combina ranking lexical com embedding de consulta quando Gemini está disponível; sem ele, informa/usa a busca lexical. Não foram gerados vetores substitutos na migração.

Os textos, pesos e matrizes extraídos são conferidos pelo manifesto [origem-colab.json](origem-colab.json). O conteúdo das bases do app completo pode diferir de versões anteriores do pacote expandido; foi preservada a versão efetivamente embutida no notebook completo.

## Inicialização e rastreabilidade

O Waitress abre a porta com uma entrada WSGI que responde 503 durante a preparação. A publicação do Flask é atômica e acontece após a CNN, os recursos locais e a configuração dos clientes habilitados. Chamadas aos provedores são feitas sob demanda. O watchdog registra a pilha após 90 segundos e encerra o estado de preparação com 503 terminal. O monitor de memória opera após a preparação e arma a recuperação quando registra capacidade disponível.

Observações de foto, hipóteses documentadas e causas confirmadas têm contratos próprios. O resumo volátil de uma análise guarda os IDs dos trechos usados na sugestão. O Cultivo resolve esses IDs no índice especializado e os vincula a observações da foto selecionada. As fontes produzidas pelo ReAct continuam sujeitas aos validadores de citações.
