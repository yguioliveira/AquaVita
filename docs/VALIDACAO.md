# Validação da migração

Este é o registro histórico de novembro. Consulte o [relatório de validação final](VALIDACAO_FINAL.md) para os resultados da revisão de dezembro.

Executada em 26/11/2026, no Windows com Python 3.12.14, CPU, TensorFlow 2.21.0 e Keras 3.15.1. As demais versões estão no lockfile da raiz. Não equivale a aprovação agronômica ou correção dos achados de produto em `LIMITACOES.md`.

## Testes offline

`python -m pytest -q`: **15 aprovados, 1 ignorado** (teste real opt-in), em 7,14 segundos na execução final após os ajustes dos testes. `pip check`: nenhuma incompatibilidade de dependências declaradas.

Cobertura: pesos reais e inferência, integridade dos 25 ativos extraídos, carregamento dos dois índices (73/21 registros e 768 dimensões), ranking lexical, precedência do ambiente, saúde e interface, arquivo de configuração inacessível por HTTP, pergunta vazia/sem chave, upload incompatível/corrompido/ausente, imagem sintética no fluxo completo, clima simulado com erro controlado, CEP com uso somente de cidade e PDF real com expiração.

Keras emitiu um aviso de estrutura de entrada na inferência/Grad-CAM; a execução retornou normalmente. A entrada usada pelo modelo é 128 × 128 RGB. O aviso não foi ocultado nem tratado como métrica de qualidade.

## Serviços públicos reais

`RUN_LIVE_TESTS=1 python -m pytest -q -m live`: **1 aprovado**, 15 desmarcados, em 1,92 segundos. CEP público 01001-000 resolveu São Paulo, SP e retornou condições atuais e três dias de previsão. Nenhuma chave foi necessária.

## Servidor HTTP e interface locais

Inicialização real com `python app.py --porta 8765 --sem-navegador`: modelo v4.1 carregado por `load_model`, regra v4.3 e 21 resumos especializados disponíveis. `/saude` confirmou CNN e hipóteses ativas; Cultivo e segunda opinião desligados por ausência de chave.

Chamadas HTTP ao processo local, com duas fotos públicas da auditoria anterior:

- `Mycosphaerella_fragariae.jpg`: classe `folha_ruim`, três hipóteses e PDF de 419.461 bytes baixado. Foi renderizado e inspecionado visualmente.
- `sal_1.jpg`: classe `folha_boa`. **Reproduz a limitação conhecida para dano abiótico; não foi apresentada como corrigida pela migração.**

Ver [registro JSON](validacao-local.json). O primeiro teste de conexão não alcançou o servidor no ambiente com rede restrita; o mesmo backend foi reiniciado no ambiente autorizado e então ficou acessível por HTTP e pelo navegador integrado. Não houve mudança de lógica de negócio para resolver o acesso.

No navegador integrado: página local abriu, foi possível pular nome/localização e enviar a foto de manchas. Resultado com mapa, características, três hipóteses lexicais e link de relatório apareceu. O console não registrou avisos/erros de JavaScript nessa verificação. Evidências: [captura](validacao-local.jpg) e [conteúdo da interface](validacao-interface-local.txt).

O ranking local foi lexical, pois não havia chave: micosferela, Diplocarpon e gnomonia. Pode diferir do ranking híbrido observado no Colab sem indicar alteração dos vetores originais.

## Integrações não reexecutadas

Gemini de texto, segunda opinião visual e embedding de consulta reais **não foram reexecutados localmente**, por ausência de credencial. Os módulos estão incluídos com suas dependências, mas esses fluxos exigem a configuração local do `.env`. Nenhuma credencial foi solicitada ao usuário, copiada ou publicada.

Não foram realizados novos treinamento, benchmark diagnóstico, teste de carga, teste Linux/macOS ou implantação de produção. A auditoria anterior permanece disponível em `auditoria-interface/` com seus próprios limites.
