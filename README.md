# AquaVita 🍓

**Inteligência artificial aplicada à triagem visual e ao apoio ao cultivo de morangos.**

Projeto acadêmico desenvolvido em equipe no Challenge 2 da Residência Tecnológica em IA — Instituto Eldorado e PUC-Campinas. O protótipo combina visão computacional, agentes com ferramentas, recuperação de conhecimento (RAG) e dados meteorológicos para apoiar decisões do produtor.

> Protótipo acadêmico de apoio à decisão, não um diagnóstico agronômico ou serviço de produção.

![Interface do AquaVita em execução local](docs/validacao-local.jpg)

## Funcionalidades

- Triagem de folhas saudáveis e não saudáveis com CNN treinada pela equipe (v4.1).
- Explicabilidade visual com Grad-CAM e características extraídas com OpenCV.
- Até três hipóteses visuais fundamentadas na base especializada, com sinais em comum, referência e formas de investigar. A interface sinaliza quando a cobertura é parcial.
- Agente de Cultivo v1.5.1 com LangChain, Gemini, ferramentas de RAG e clima.
- Previsão e histórico modelado regional via Open-Meteo, com localização por cidade, CEP ou coordenadas e período ajustado ao pedido.
- Fatos declarados pelo produtor e resumos das análises fotográficas recentes, vinculados à conversa. É possível retomar uma foto específica ou comparar observações de fotos anteriores.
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
    CAM --> VIS[Segunda opinião visual Gemini]
    VIS --> TRI[Triagem consolidada e checagem de espécie]
    TRI -->|Alteração e espécie elegível| HIP[Hipóteses da base especializada]
    TRI --> MEM
    AG --> MEM[Memória de conversa]
    API --> AGR[Busca de agrônomos]
    API --> PDF[Relatório PDF]
```

**Stack:** Python, Flask, TensorFlow, Keras, OpenCV, NumPy, LangChain, Gemini, HTML, CSS, JavaScript e ReportLab.

## Evidências técnicas

A migração local de 26/11/2026 registrou **15 testes offline aprovados, 1 ignorado e 1 teste real de serviços públicos aprovado**. Os pesos treinados e os embeddings foram preservados, sem retreinamento. Esses resultados não medem acurácia diagnóstica nem representam uma nova execução da suíte.

- [Arquitetura e API](docs/ARQUITETURA.md)
- [Validação e evidências](docs/VALIDACAO.md)
- [Auditoria da revisão de dezembro e checklist de homologação](docs/VALIDACAO_FINAL.md)
- [Ajustes após a homologação no Render e teste de carga local](docs/HOMOLOGACAO_AJUSTES.md)
- [Homologação final v1.0.0, variáveis, deploy e rollback](docs/HOMOLOGACAO_FINAL_V100.md)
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
.\.venv\Scripts\python.exe -m pip install -r requirements-windows-py312.lock.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe app.py
```

O navegador abre em <http://localhost:8000>. Para parar, pressione **Ctrl+C** na janela do servidor. Nas próximas vezes, basta executar `iniciar.bat` ou o último comando acima. Se já tiver um `.env`, preserve-o em vez de copiá-lo novamente.

Também existem `instalar.ps1` e `iniciar.ps1`; os comandos Python acima funcionam sem ativar o ambiente nem mudar a política de execução do PowerShell.

## Linux e Codespaces

Em Linux x86-64 com Python 3.12, execute a partir do clone.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-linux-py312.lock.txt
test -f .env || cp .env.example .env
.venv/bin/python servidor.py
```

No Codespaces, o Dev Container instala o lockfile automaticamente. Configure as credenciais no ambiente e execute `AQUAVITA_HOST=0.0.0.0 .venv/bin/python servidor.py`. Abra a porta 8000 na aba **Ports** com visibilidade privada. O estado dos testes por plataforma está no [relatório da revisão](docs/VALIDACAO_FINAL.md).

## Configuração do Gemini

Preencha `GEMINI_API_KEY` no `.env` ignorado pelo Git ou no gerenciador de segredos da hospedagem. Variáveis do processo têm precedência sobre o arquivo local.

Sem chave, o modo local conserva a rede neural, o mapa de calor, a busca lexical de hipóteses, o clima e o PDF. No modo público padrão do Render, quando a espécie não é confirmada, a triagem fica inconclusiva e o aplicativo retém as hipóteses específicas. Com Gemini ativo, as perguntas e as imagens que acionam a checagem são enviadas ao provedor. ViaCEP e Open-Meteo funcionam com conexão externa e sem chave. O catálogo IBGE atende à resolução de sedes municipais quando a geocodificação remota falha. Configure `VISUAL_CROSSING_API_KEY` como segredo para a contingência meteorológica. O cache vale 30 minutos e pode ser usado por até duas horas em contingência, com carimbo de atualização e sem condições atuais.

`AQUAVITA_GEMINI_MODEL` e `AQUAVITA_GEMINI_MODELOS_VISUAIS` permitem escolher modelos disponíveis na sua conta. Os padrões foram preservados do Colab; a disponibilidade depende do provedor. Alterar o modelo de **embedding** exige reconstruir os índices compatíveis, não apenas mudar o nome.

```powershell
# Porta diferente, sem abrir navegador automaticamente
.\.venv\Scripts\python.exe app.py --porta 8001 --sem-navegador
# Desativar a segunda opinião explicitamente
.\.venv\Scripts\python.exe app.py --sem-segunda-opiniao
```

## Render

Para validar em um serviço existente, selecione a branch de correção e mantenha o deploy manual. Use `python -m pip install -r requirements-linux-py312.lock.txt` no build e `python -u servidor.py` no start. Configure `PYTHON_VERSION=3.12.14` e `/prontidao` como health check. O Waitress abre `0.0.0.0` com a porta `PORT` fornecida pelo Render antes de preparar o backend. O [Blueprint](render.yaml) registra esses parâmetros para o plano gratuito. A implantação permanece uma etapa de homologação. [Configuração de serviços web](https://render.com/docs/web-services) · [Versão do Python](https://render.com/docs/python-version)

Configure `AQUAVITA_SECRET_KEY` como segredo aleatório persistente do serviço e mantenha uma instância enquanto usar memória de sessão e casos no processo. `/saude` informa quais componentes foram carregados. `/prontidao` retorna 503 durante a preparação e confirma a capacidade de atendimento após a inicialização. A disponibilidade remota de Gemini e clima é verificada nas consultas. A aplicação usa cookies de sessão e limites locais de uso. A exposição pública de chaves com cota requer também limites no provedor e controle de acesso no perímetro.

Para a homologação no plano gratuito, habilite `AQUAVITA_MEMORIA=1`, `AQUAVITA_MEM_REINICIAR=1`, `AQUAVITA_EXIGIR_ESPECIE=1` e `MALLOC_ARENA_MAX=2` no painel do serviço existente. Os limites iniciais `AQUAVITA_MEM_ALERTA_MB=400`, `AQUAVITA_MEM_PRESSAO_MB=450` e `AQUAVITA_MEM_CRITICA_MB=480` usam MB decimais e podem baixar conforme o limite efetivo do cgroup. O monitor libera dados expirados, limita o trabalho concorrente e pode solicitar uma saída controlada. Sessões e casos em memória expiram após uma reinicialização. `AQUAVITA_MEM_REINICIAR=0` mantém a contenção e desativa a saída automática. [Configuração, medidas e roteiro](docs/VALIDACAO_FINAL.md)

## Busca de agrônomos

A busca integrada é opcional. Configure `GOOGLE_MAPS_API_KEY` somente se o projeto já tiver Places API (New) habilitada com faturamento autorizado. Use uma chave separada, restrita à API. Quando o provedor estiver indisponível ou sem configuração, a interface oferece uma busca direta no Maps, acionada pelo usuário. Os resultados são contatos publicados no Maps. O registro profissional deve ser conferido no CREA. [Configuração e cobrança do Google Places](https://developers.google.com/maps/documentation/places/web-service/usage-and-billing/)

## Acesso público opcional

Para demonstrações temporárias, existe integração opcional com ngrok. Consulte [o guia de configuração e segurança](docs/TUNEL_NGROK.md). Não é necessário para executar localmente.

## Estrutura

| Caminho | Conteúdo |
| --- | --- |
| `app.py`, `servidor.py` | Backend Flask, rotas e inicialização WSGI |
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
.\.venv\Scripts\python.exe -m pytest -q
```

A suíte padrão não usa credenciais e bloqueia conexões externas. Carrega a rede e as bases reais; as imagens sintéticas verificam processamento e contratos, **não acurácia agronômica**. Serviços externos são substituídos por fixtures claramente identificadas. A verificação real de ViaCEP/Open-Meteo é opcional:

```powershell
$env:RUN_LIVE_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -q -m live
Remove-Item Env:RUN_LIVE_TESTS
```

Os dois lockfiles para Python 3.12 incluem as dependências de teste. O GitHub Actions usa o lockfile da plataforma e executa a suíte offline em Windows e Linux quando a revisão chega ao GitHub.

Consulte [os testes desta revisão](docs/VALIDACAO_FINAL.md), [a validação histórica da migração](docs/VALIDACAO.md) e [as limitações da auditoria anterior](docs/LIMITACOES.md).

## Créditos e contexto acadêmico

Desenvolvimento coletivo da equipe AquaVita durante a Residência Tecnológica em IA. Guilherme Lima de Oliveira contribuiu com o agente de Cultivo, recuperação de conhecimento e integração de ferramentas. A rede visual e os demais componentes são resultados do trabalho da equipe. Este repositório consolida a implementação e a documentação técnica para execução independente do Colab.

## Dados, licenças e limites de uso

Este repositório reúne materiais de origens diferentes; **não concede uma licença aberta única para todo o conteúdo**. A rede contém restrições de uso não comercial identificadas no Colab. A base especializada e as fontes exigem revisão de permissões para redistribuição pública. Veja [LICENCAS_E_DADOS.md](docs/LICENCAS_E_DADOS.md) e os metadados das bases. A configuração gratuita do Open-Meteo e seus termos precisam ser respeitados.

O aplicativo faz triagem e levanta hipóteses para avaliação agronômica. Relatórios e imagens processadas ficam em memória por até 30 minutos, com limite de 30 casos, 12 MiB de imagens codificadas e acesso restrito à sessão que os criou. A camada HTTP pode usar arquivos temporários durante uploads maiores. Reiniciar o servidor encerra os casos e o histórico. Com Gemini ativo, o provedor recebe perguntas, contexto recente e, na checagem visual, uma cópia reduzida da imagem sem EXIF. As métricas operacionais guardam contagens e tempos.

Os pesos de inferência e as bases necessárias à execução estão incluídos. Os conjuntos de imagens de treinamento não são distribuídos nesta versão; a reprodução integral do treinamento depende dos materiais e permissões dos autores.

## MLOps e experimentos

Os scripts de `mlops/` executam avaliação com os rótulos originais, monitoramento opcional e ajuste fino com dados externos autorizados. Consulte [o guia MLOps](docs/MLOPS.md) para instalação, caminhos, execução e procedimentos que dependem dos datasets.

### Avaliação experimental da rede

A equipe manteve a regra v4.3 com os pesos v4.1 após comparar alternativas. Os resultados históricos, incluindo os compromissos entre respostas inconclusivas e falsos negativos, estão documentados nas comparações [v4.4](resultados/resultados_v4_4/comparacao_v4_3_x_v4_4.md), [v4.5](resultados/resultados_v4_5/comparacao_v4_5.md) e [v5](resultados/resultados_v5/comparacao_v5_v4_3.md). Não constituem validação independente nem garantia de desempenho em campo.

### Estado da versão

A branch de homologação contém instrumentação de inicialização, contingência meteorológica, fallback Gemini e explicação documental das hipóteses da foto selecionada. Os testes locais e públicos executados, a auditoria de variáveis e as validações credenciadas pendentes estão no [relatório final](docs/HOMOLOGACAO_FINAL_V100.md).
