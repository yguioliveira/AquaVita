# Changelog

## Não publicado — homologação final

- A lista de localidades mostra município e UF e usa as coordenadas da opção selecionada. O cliente também aceita o formato textual anterior durante a transição.
- As consultas climáticas registram a etapa, o código HTTP e a categoria de falha com tentativas limitadas. A intenção de clima exige uma consulta meteorológica ou um pedido de irrigação ligado a um período, sem presumir que cultivo em substrato seja semi-hidropônico.
- A inferência usa lotes menores, redimensiona antes das sobreposições e guarda só as imagens JPEG usadas pelo PDF. O modo público limita operações pesadas e pode drenar o processo quando o cgroup permanece sob pressão crítica.
- A interface apresenta erros recuperáveis em português para corpo vazio, HTML, indisponibilidade e timeout. Repetir uma solicitação exige uma ação do usuário.
- A checagem pública mantém a triagem inconclusiva quando a espécie não é confirmada. Orientações sobre bordas queimadas priorizam rega, drenagem, adubação e possível salinidade.

### Migração e recuperação anteriores

- Restabelecidos uploads, inferência da CNN v4.1, Grad-CAM, hipóteses e download de PDF. Imagens inválidas e falhas internas têm respostas distintas.
- Um recorte intermediário ou uma divergência entre a CNN e a segunda opinião pode manter a triagem inconclusiva. Pesos, índices RAG e resultados históricos foram preservados.
- Conversa, casos de múltiplas fotos e acesso a relatórios vinculados à sessão, com limites de retenção. O chat pode recuperar fatos declarados e observações visuais da última análise.
- Clima por CEP, coordenadas ou município e UF, com seleção em caso de ambiguidade, separação do histórico da previsão e reuso dos dados no Cultivo.
- Interface volta a exibir hipóteses, segunda opinião, fontes numeradas com link de página quando disponível, busca de agrônomos e estados de erro. PDF inclui fuso e orientações.
- Places API passou a ser consultada sob demanda. A interface oferece busca externa quando o serviço integrado não está configurado ou disponível.
- Inicialização WSGI, endpoint de prontidão, lockfile Linux, Dev Container e GitHub Actions para Python 3.12. Métricas operacionais sem texto, fotos ou identificadores de sessão.
- MLOps com MLflow local, caminhos configuráveis, verificação de dados de avaliação e regressões automatizadas. A homologação com datasets e serviços credenciados segue pendente.

## 1.0.0 — versão candidata ao congelamento (14/12/2026)

- Execução local independente do Colab, com Flask e interface web.
- CNN v4.1, regra visual v4.3, Grad-CAM e hipóteses especializadas.
- Agente de Cultivo v1.5.1, RAG, Gemini e serviços meteorológicos.
- Relatórios PDF e ativos de inferência incluídos.
- Instalador Windows, ambiente virtual e configuração de credenciais local.
- Documentação técnica, testes e túnel ngrok opcional.

### Validação e limites

A migração de 26/11 registrou 15 testes offline aprovados, um ignorado e um teste real de serviços públicos aprovado. A revisão posterior e a procedência do notebook estão descritas em [VALIDACAO_FINAL.md](docs/VALIDACAO_FINAL.md). A distribuição pública depende das permissões descritas em [LICENCAS_E_DADOS.md](docs/LICENCAS_E_DADOS.md).
