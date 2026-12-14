# AquaVita 🍓

**Inteligência artificial aplicada à triagem visual e ao apoio ao cultivo de morangos.**

Projeto acadêmico desenvolvido em equipe no Challenge 2 da Residência Tecnológica em IA — Instituto Eldorado e PUC-Campinas. O protótipo combina visão computacional, agentes com ferramentas, recuperação de conhecimento (RAG) e dados meteorológicos para apoiar decisões do produtor.

> Protótipo acadêmico de apoio à decisão, não um diagnóstico agronômico ou serviço de produção.

![Interface do AquaVita em execução local](docs/validacao-local.jpg)

## Funcionalidades

- Triagem de folhas saudáveis e não saudáveis com CNN treinada pela equipe (v4.1).
- Explicabilidade visual com Grad-CAM e características extraídas com OpenCV.
- Hipóteses de problemas a partir da base especializada, sem confirmação diagnóstica.
- Agente de Cultivo v1.5.1 com LangChain, Gemini, ferramentas de RAG e clima.
- Previsão regional via Open-Meteo e localização via ViaCEP.
- Memória de conversas durante a sessão do servidor e continuidade de casos fotográficos.
- Busca de contatos públicos de agrônomos por cidade, sem recomendação ou verificação profissional.
- Relatórios PDF para apoiar o encaminhamento ao agrônomo.

## Arquitetura

```mermaid
flowchart TD
    UI[Interface web] --> API[Flask]
    API -->|Pergunta| AG[Agente de Cultivo]
    AG --> RAG[RAG: 73 trechos gerais e 21 especializados]
    AG --> GEM[Gemini]
    AG --> CLI[Open-Meteo]
    API -->|Foto| CNN[CNN v4.1]
    CNN --> CAM[Grad-CAM e OpenCV]
    CAM --> HIP[Hipóteses]
    API --> VIS[Checagem visual Gemini]
    AG --> MEM[Memória de conversa]
    API --> AGR[Busca de agrônomos]
    API --> PDF[Relatório PDF]
```

**Stack:** Python, Flask, TensorFlow, Keras, OpenCV, NumPy, LangChain, Gemini, HTML, CSS, JavaScript e ReportLab.

## Evidências técnicas

A migração local de 26/11/2026 registrou **15 testes offline aprovados, 1 ignorado e 1 teste real de serviços públicos aprovado**. Os pesos treinados e os embeddings foram preservados, sem retreinamento. Esses resultados não medem acurácia diagnóstica nem representam uma nova execução da suíte.

- [Arquitetura e API](docs/ARQUITETURA.md)
- [Validação e evidências](docs/VALIDACAO.md)
- [Limitações conhecidas](docs/LIMITACOES.md)
- [Procedência e licenças](docs/LICENCAS_E_DADOS.md)

## Início rápido (Windows)

Instale Git e Python 3.12 de 64 bits. Com acesso ao repositório, execute:

```powershell
git clone https://github.com/yguioliveira/AquaVita.git
cd AquaVita
.\instalar.bat
```

O instalador cria o ambiente virtual, instala as versões registradas no lockfile e cria `.env` sem sobrescrever um arquivo existente. Para habilitar o chat, edite `.env` e informe sua própria `GEMINI_API_KEY`. Depois execute `iniciar.bat` e abra http://localhost:8000. Sem chave, as funções locais continuam disponíveis conforme as limitações abaixo.

## Rodar no Windows (instalação manual)

Recomendado: **Python 3.12 de 64 bits**, Git e conexão para instalar dependências. A instalação do TensorFlow é grande; não precisa de GPU, Colab, Node ou túnel público.

```powershell
git clone https://github.com/yguioliveira/AquaVita.git
cd AquaVita
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe app.py
```

O navegador abre em <http://localhost:8000>. Para parar, pressione **Ctrl+C** na janela do servidor. Nas próximas vezes, basta executar `iniciar.bat` ou o último comando acima. Se já tiver um `.env`, preserve-o em vez de copiá-lo novamente.

Também existem `instalar.ps1` e `iniciar.ps1`; os comandos Python acima funcionam sem ativar o ambiente nem mudar a política de execução do PowerShell.

No Linux/macOS com Python 3.12: `python3.12 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `cp .env.example .env`, `.venv/bin/python app.py`. Essa plataforma não foi validada nesta migração.

## Configuração do Gemini

Edite **somente o arquivo local `.env`**, preenchendo `GEMINI_API_KEY`. Não coloque a chave no notebook, na interface, no chat ou no GitHub. O `.gitignore` protege `.env` e o arquivo legado `chave_gemini.txt`.

Sem chave, a rede neural, o mapa de calor, a busca lexical de hipóteses, o clima e o PDF podem funcionar. O chat informa que o agente está desligado. **A checagem de espécie e a segunda opinião Gemini ficam indisponíveis**: não trate o resultado da CNN, sozinha, como confirmação de que uma foto é de morango. Com chave, as perguntas e as imagens que acionam a checagem são enviadas ao Google Gemini. As APIs meteorológicas e ViaCEP precisam de internet, mas não de chave.

`AQUAVITA_GEMINI_MODEL` e `AQUAVITA_GEMINI_MODELOS_VISUAIS` permitem escolher modelos disponíveis na sua conta. Os padrões foram preservados do Colab; a disponibilidade depende do provedor. Alterar o modelo de **embedding** exige reconstruir os índices compatíveis, não apenas mudar o nome.

```powershell
# Porta diferente, sem abrir navegador automaticamente
.\.venv\Scripts\python.exe app.py --porta 8001 --sem-navegador
# Desativar a segunda opinião explicitamente
.\.venv\Scripts\python.exe app.py --sem-segunda-opiniao
```

O servidor escuta somente `127.0.0.1` por padrão. Não há autenticação ou configuração de produção. `--host` existe para um ambiente de demonstração controlado; esta migração não publica um servidor na internet.

## Acesso público opcional

Para demonstrações temporárias, existe integração opcional com ngrok. Consulte [o guia de configuração e segurança](docs/TUNEL_NGROK.md). Não é necessário para executar localmente.

## Estrutura

| Caminho | Conteúdo |
| --- | --- |
| `app.py` | Backend Flask e rotas de texto, foto, clima, saúde e PDF |
| `analise_folha.py`, `modelo/` | CNN treinada, regras e Grad-CAM |
| `segunda_opiniao.py` | Checagem visual com Gemini |
| `cultivo_v151.py`, `cultivo_agente.py` | Agente de Cultivo e adaptação para a interface |
| `rag_heatmap.py` | Características visuais e ranking híbrido ou lexical |
| `base_rag/` | 73 trechos gerais e embeddings reais de 768 dimensões |
| `base_doencas/` | 21 sínteses especializadas e embeddings reais de 768 dimensões |
| `clima.py`, `aquavita/servicos/clima.py` | Localização, previsão e histórico modelado |
| `web/` | HTML, CSS, JavaScript e fontes locais |
| `relatorio.py`, `relatorio_arquivos/` | PDF, logo e fontes |
| `notebooks/` | Notebook completo original e geradores disponíveis |
| `tests/` | Testes offline e consulta real opcional aos serviços públicos |
| `agronomos.py` | Busca de contatos públicos de profissionais |
| `mlops/` | Scripts de avaliação, monitoramento e retreinamento |
| `resultados/` | Comparações experimentais da equipe |
| `.devcontainer/` | Ambiente Python 3.12 para Codespaces |
| `docs/` | Arquitetura, migração, origem dos arquivos e validação |

## Testar

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

A suíte padrão não usa credenciais e bloqueia conexões externas. Carrega a rede e as bases reais; as imagens sintéticas verificam processamento e contratos, **não acurácia agronômica**. Serviços externos são substituídos por fixtures claramente identificadas. A verificação real de ViaCEP/Open-Meteo é opcional:

```powershell
$env:RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -q -m live
Remove-Item Env:RUN_LIVE_TESTS
```

`requirements-windows-py312.lock.txt` registra todas as versões efetivamente instaladas e testadas no Windows/Python 3.12. Para reproduzir esse ambiente exato, instale esse arquivo em uma nova `.venv`; ele também inclui as dependências de teste.

Consulte [a validação da migração](docs/VALIDACAO.md) para os resultados efetivamente executados e [as limitações conhecidas](docs/LIMITACOES.md) para os achados da auditoria de interface. Testes passando não significam que esses achados foram corrigidos.

## Créditos e contexto acadêmico

Desenvolvimento coletivo da equipe AquaVita durante a Residência Tecnológica em IA. Guilherme Lima de Oliveira contribuiu com o agente de Cultivo, recuperação de conhecimento e integração de ferramentas. A rede visual e os demais componentes são resultados do trabalho da equipe. O repositório preserva a implementação e a documentação técnica do projeto.

## Dados, licenças e limites de uso

Este repositório reúne materiais de origens diferentes; **não concede uma licença aberta única para todo o conteúdo**. A rede contém restrições de uso não comercial identificadas no Colab. A base especializada e as fontes exigem revisão de permissões para redistribuição pública. Veja [LICENCAS_E_DADOS.md](docs/LICENCAS_E_DADOS.md) e os metadados das bases. A configuração gratuita do Open-Meteo e seus termos precisam ser respeitados.

O aplicativo faz triagem e levanta hipóteses; não confirma doenças nem substitui um agrônomo. Relatórios e imagens de casos ficam somente na memória do processo, limitada aos 30 casos mais recentes. Reiniciar o servidor invalida seus links. Os modelos e bases entram no Git porque são pequenos; não há imagens de usuários nem credenciais versionadas.

Os pesos de inferência estão incluídos. Os notebooks de treinamento e materiais experimentais adicionais estão no repositório coletivo vinculado abaixo. Os conjuntos de imagens não são distribuídos nesta versão.

## Repositório coletivo e experimentos

O [repositório oficial da equipe](https://github.com/belkiss-lino/aquavita) preserva o histórico acadêmico, os notebooks de treinamento e a documentação da banca. Esta versão de portfólio mantém a execução local e inclui scripts históricos de MLOps em `mlops/` e comparações experimentais em `resultados/`. Esses scripts ainda precisam de validação integrada e dos dados de teste autorizados.

### Avaliação experimental da rede

A equipe manteve a regra v4.3 com os pesos v4.1 após comparar alternativas. Os resultados históricos, incluindo os compromissos entre respostas inconclusivas e falsos negativos, estão documentados nas comparações [v4.4](resultados/resultados_v4_4/comparacao_v4_3_x_v4_4.md), [v4.5](resultados/resultados_v4_5/comparacao_v4_5.md) e [v5](resultados/resultados_v5/comparacao_v5_v4_3.md). Não constituem validação independente nem garantia de desempenho em campo.

### Estado da versão

A sincronização de dezembro incorporou memória conversacional, continuidade de casos e busca de agrônomos. A validação de ponta a ponta dessas alterações, a integração completa do MLOps e a revisão de permissões para publicação permanecem pendentes. Os resultados de novembro acima não devem ser interpretados como testes da versão atual. A release final será definida após essa validação.

### Codespaces

Crie um novo Codespace para usar a configuração Python 3.12. Após a instalação automática, configure a chave Gemini em `.env` e execute `.venv/bin/python app.py --sem-navegador --host 0.0.0.0 --porta 8000`. Abra a porta 8000 pela aba Ports, mantendo-a privada.
