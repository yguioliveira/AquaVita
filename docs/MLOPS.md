# MLOps do AquaVita

Execute os comandos a partir da raiz, com o Python 3.12 do ambiente virtual. Instale primeiro o lockfile da plataforma e, para monitoramento analítico ou MLflow, o arquivo opcional `mlops/requirements.txt`. O serviço web pode funcionar sem o MLflow e sem os datasets de experimentos.

## Avaliação

```sh
python mlops/avaliar_fotos.py --fotos /caminho/das/fotos-originais --modelo modelo/folha_boa_ruim_v4.1.keras --saida saida/avaliacao
```

O comando usa por padrão os 21 rótulos de `mlops/rotulos_fotos.csv` e a referência histórica em `mlops/referencia_v4_3.json`. Um lote ausente, incompleto ou com nomes duplicados impede a comparação. O CLI aceita um CSV autorizado em `--rotulos`. O GitHub Actions roda regressões com o artefato de inferência real. Testes de contrato com imagens sintéticas ficam fora da avaliação experimental.

## Monitoramento e MLflow

Ative `AQUAVITA_MONITOR=1` para gravar métricas visuais em `saida/monitor_aquavita.csv`. `AQUAVITA_MONITOR_ARQUIVO` permite indicar outro arquivo. O processamento HTTP registra indicadores numéricos sem persistir fotografias por meio do monitor.

```sh
python mlops/relatorio_monitor.py saida/monitor_aquavita.csv --saida saida/relatorio_monitor
```

Os limites semanais só se aplicam com amostra suficiente. As referências históricas continuam servindo de comparação, sem substituir acompanhamento agronômico.

```python
from mlops import mlflow_aquavita as mfa

mfa.conectar(pasta="saida/AquaVita_mlops", usar_drive=False)
# Use mfa.novo_treino(...) na avaliação ou no treinamento autorizado.
# mfa.abrir_painel() inicia a interface apenas em loopback.
# mfa.salvar() exporta o banco SQLite e os artefatos registrados.
```

`AQUAVITA_MLFLOW_DIR` permite configurar o diretório padrão. Para usar o ZIP original sem Colab, chame `mfa.fotos_de_teste(arquivo_zip=".../fotomorangos.zip")`. Mantenha fotos e datasets fora dos artefatos registrados no MLflow e do Git. Os serviços gratuitos do Render usam disco efêmero. Defina um local autorizado de retenção antes de depender desses arquivos em hospedagem.

## Ajuste fino

`mlops/retreinar.py` aceita fotos confirmadas organizadas em `folha_boa/` e `folha_ruim/`. Passe também a pasta de teste original em `montar_dados`. O módulo remove correspondências por conteúdo, separa validação por fotografia e exige as duas classes no conjunto de treino. `ajuste_fino` devolve um candidato em memória. `ganhou` compara métricas com a referência. Salve qualquer candidato aprovado em caminho separado e preserve `modelo/folha_boa_ruim_v4.1.keras`.

O conjunto original de avaliação completo, os dados completos de treino e os rótulos confirmados de novos casos permanecem pendentes. O teste local do MLflow usou apenas um registro técnico temporário. Nenhum ajuste fino ou novo experimento agronômico foi executado.
