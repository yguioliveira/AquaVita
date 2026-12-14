# Limitações observadas no AquaVita

Registro histórico da auditoria de novembro. O [relatório da revisão final](VALIDACAO_FINAL.md) identifica os itens corrigidos e os retestes ainda pendentes.

Auditoria da aplicação hospedada em 26/11/2026: 12 perguntas, oito fotos públicas, testes de interface e inspeção do PDF. O relatório completo está em `docs/auditoria-interface/`. Esta migração preserva o comportamento do notebook e não constitui correção desses achados.

1. **Alta:** foto da Embrapa com bordas queimadas por sais recebeu mensagem de folha saudável.
2. **Alta:** características típicas de uma hipótese, como pecíolo necrótico, apareceram como sinais constatados sem sustentação demonstrada pela análise.
3. **Média:** legenda diz que a melhor hipótese vale 100%, mas o ranking observado começou em 92%.
4. **Média:** orientação de confirmação de Diplocarpon não esclarece o diferencial com micélio branco de oídio.
5. **Média:** consulta de histórico climático recebeu previsão futura.
6. **Média:** pergunta de continuidade não recuperou o contexto previamente informado no chat.
7. **Média:** tabelas e marcadores Markdown aparecem literalmente em algumas respostas.
8. **Média:** interface tem cortes em largura de 320 px.
9. **Baixa:** cabeçalho do PDF não identifica o fuso horário.

O teste de desfoque foi feito com chá e não isola qualidade de imagem em morangueiro. A amostra não mede acurácia, sensibilidade ou especificidade. Não foram validadas individualmente as chamadas internas entre todos os agentes/provedores. Sem chave Gemini, a rede sozinha não faz a checagem multimodal de espécie; clima e serviços públicos ainda precisam de internet.
