# Manutenção do AquaVita

Este repositório é a migração do app Flask completo do Colab, não o kit antigo de especificação de um novo MVP. Preserve a compatibilidade das rotas e dos ativos existentes.

- Leia README e docs/MIGRACAO.md. Use Python 3.12 em ambiente isolado.
- Não versione .env, chaves, fotos de usuários, uploads ou logs privados.
- Não substitua pesos, chunks ou embeddings por dados sintéticos. Confirme integridade com docs/origem-colab.json.
- Execute `python -m pytest -q` sem rede/chaves. Testes reais exigem `RUN_LIVE_TESTS=1`.
- Documente integrações reais não executadas e limitações. Não apresente inferência ou hipótese como diagnóstico.
- Notebooks preservam a origem; o backend local é o código Python na raiz.
