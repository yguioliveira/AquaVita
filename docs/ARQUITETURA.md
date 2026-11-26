# Arquitetura da versão local

## Componentes

O navegador acessa a interface e o Flask no mesmo endereço. O Flask escolhe os fluxos por rotas e regras Python. O agente de texto usa `langchain.agents.create_agent` com ferramentas de RAG e clima; a migração não introduziu um novo grafo nem substituiu o orquestrador Flask por outro framework.

```mermaid
flowchart TD
    UI[Interface no navegador] --> API[Flask local]
    API -->|pergunta| CULT[Cultivo v1.5.1]
    CULT --> RAG[73 trechos gerais + 21 especializados]
    CULT --> LLM[Gemini e embeddings de consulta]
    CULT --> TEMPO[Open-Meteo]
    API -->|foto| CNN[CNN v4.1 e regra v4.3]
    CNN --> CAM[Grad-CAM + OpenCV]
    CAM --> HIP[Hipóteses na base especializada]
    API --> OP[Checagem e segunda opinião Gemini]
    API --> LOC[ViaCEP e geocodificação]
    API --> PDF[ReportLab: relatório para agrônomo]
```

## Rotas

| Método e caminho | Entrada | Resultado |
| --- | --- | --- |
| `GET /` | — | Interface HTML |
| `GET /saude` | — | Disponibilidade do modelo, agente e hipóteses |
| `POST /perguntar` | JSON com `texto`, `local` e `nome` opcionais | Resposta, fontes e clima quando disponíveis |
| `POST /analisar` | Multipart `foto`; `local` como JSON e `nome` opcionais | Classe, mapa, hipóteses e link do PDF quando aplicável |
| `POST /clima` | JSON com `cep`, `cidade` ou `lat`/`lon` | Condições, previsão e alertas regionais |
| `GET /relatorio/<id>` | ID de um caso em memória | PDF, ou 404 após expiração/reinício |

Uploads acima de 25 MB retornam 413. Formato não aceito retorna 400; imagem que não abre retorna 422. Não há persistência dos casos em banco. Existem travas para processamento visual/textual e cache meteorológico em memória. Este é um servidor local de demonstração, sem garantias de disponibilidade, concorrência de produção ou isolamento multiusuário.

## RAG

As matrizes originais têm 73 × 768 e 21 × 768, float32 e normalização L2. `cultivo_v151.carregar_indices` valida contrato, IDs, conteúdo ordenado e dimensões. A busca visual combina ranking lexical com embedding de consulta quando Gemini está disponível; sem ele, informa/usa a busca lexical. Não foram gerados vetores substitutos na migração.

Os textos, pesos e matrizes extraídos são conferidos pelo manifesto [origem-colab.json](origem-colab.json). O conteúdo das bases do app completo pode diferir de versões anteriores do pacote expandido; foi preservada a versão efetivamente embutida no notebook completo.
