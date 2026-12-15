# Licenças e procedência

O repositório preserva os arquivos fornecidos para o projeto acadêmico. Não foi aplicada uma licença genérica MIT/Apache ao conjunto, pois ela não poderia liberar direitos de fontes, pesos, imagens ou fontes tipográficas de terceiros.

- `base_rag/`: fontes e curadoria nos manifestos e JSONs originais. Os arquivos foram preservados byte a byte.
- `base_doencas/`: fontes, sínteses, verificações e limites em `fontes_utilizadas.json` e `licencas.json`. Acesso público a uma página não equivale a licença aberta para redistribuir seus textos e fotos. A revisão agronômica e a liberação de distribuição pública continuam pendentes.
- `modelo/folha_boa_ruim_v4.1.keras`: o notebook e os módulos originais informam uso acadêmico/não comercial, em razão de material Tipburn CC BY-NC. Os detalhes completos do dataset de treinamento não estavam disponíveis.
- `web/fonts/` e `relatorio_arquivos/`: fontes e logo exatamente como embutidos no Colab. Foram acrescentadas as licenças OFL obtidas dos repositórios oficiais das famílias tipográficas quando verificadas. A autoria/licença do logo deve ser confirmada pelo grupo antes de uma distribuição pública.
  Licenças preservadas: [Fraunces](licencas/Fraunces-OFL.txt), obtida de [google/fonts](https://github.com/google/fonts/blob/main/ofl/fraunces/OFL.txt), e [Nunito](licencas/Nunito-OFL.txt), obtida de [google/fonts](https://github.com/google/fonts/blob/main/ofl/nunito/OFL.txt).
- Dados Open-Meteo têm atribuição CC BY 4.0. O serviço gratuito é destinado ao uso não comercial. [Planos](https://open-meteo.com/en/pricing)
- Dados Visual Crossing exibem a atribuição «Weather Data Provided by Visual Crossing». O PDF credita a consulta e remete à visualização no AquaVita quando a fonte é Visual Crossing. A distribuição pública por download de dados brutos tem restrições. [Planos e direitos](https://www.visualcrossing.com/weather-data-editions/)
- `aquavita/dados/sedes_ibge_2022.csv` contém código, município, UF e coordenadas da sede arredondadas para 0,1°. Derivado do arquivo público do IBGE `Localidades_Brasil_gpkg.zip`, SHA-256 `1d96d5f0b379972a506d4b18c3696af974fbe59f8f6680557cb3a6dd38a0eb57`. Seleção de 5.571 códigos com `CD_LOCALIDADE = CD_MUN` e `CT_LOCALIDADE` de cidade ou distrito estadual de Fernando de Noronha, com prioridade para a categoria capital nos códigos repetidos. Mantida a atribuição ao IBGE. A edição é uma fotografia da base e pode omitir alterações territoriais posteriores. [IBGE · Localidades do Brasil](https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/localidades/Localidades_do_Brasil/2022/)
- Dependências Python: possuem suas próprias licenças, que não substituem as restrições dos dados do projeto.

O envio autorizado foi para o repositório privado indicado pelo usuário. Torná-lo público é uma decisão posterior que exige revisar os itens sem autorização de distribuição identificada.
