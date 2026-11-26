# Migração do Colab para execução local

Origem: `AquaVita_Tudo_Colab.ipynb`, localizado nos arquivos do usuário, com data de 26/11/2026 no próprio caderno. A identificação SHA-256 e os hashes dos arquivos extraídos estão em `origem-colab.json`.

Foram extraídos 12 arquivos escritos por células `%%writefile` e 25 ativos binários/de dados do ZIP embutido: pesos, bases, fontes e logo. A extração leu as células e o literal base64, sem executar os comandos de instalação, exclusão de processos ou publicação de túnel do notebook. O notebook original foi preservado sem alterar células ou saídas.

## Alterações para rodar localmente

- `.env` carregado antes de importar os componentes; variáveis já definidas no processo têm precedência.
- Inicialização em loopback por padrão, com porta e host configuráveis.
- Scripts de instalação/inicialização no Windows e instruções de execução direta.
- Dependências declaradas, ambiente isolado, testes e verificação de integridade dos ativos.
- Caminhos legados de exportação de métricas/trilha substituídos por `saida/`, com criação da pasta.
- Modelos de geração/segunda opinião configuráveis, mantendo os padrões do Colab.
- Chamadas de rastreamento LangSmith desativadas por padrão, sem substituir escolhas explícitas do ambiente.

Não são necessários `/content`, `google.colab`, `userdata`, upload manual de ZIP ou `cloudflared` na execução do backend local. Essas referências continuam apenas nos notebooks históricos. `chave_gemini.txt` continua como compatibilidade, ignorado no Git; o método recomendado é `.env`.

Não houve novo treinamento, correção de rótulos, recomputação de embeddings ou mudança deliberada da lógica de triagem/ranking. Os bugs de produto da auditoria foram documentados, não declarados resolvidos pela migração. A geração do PDF usa o relógio local do computador, como o código original; o cabeçalho ainda não identifica o fuso.

## Materiais disponíveis e ausentes

Incluídos: aplicação integral, modelo treinado de inferência, índices em uso, notebook completo, notebook original de geração da base geral, gerador da expansão e relatório de testes da aplicação disponível neste chat.

Não localizados: notebook original de treinamento da CNN, dataset de treino, divisão dos dados e relatórios experimentais completos. Não foram inventados resultados ou substituídos esses materiais por testes sintéticos. As métricas citadas nos comentários históricos pertencem aos autores e não foram revalidadas como experimento de treinamento nesta entrega.
