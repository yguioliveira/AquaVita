# Incidente de memória no Render — 15/12/2026

O deploy 1532103 respondeu à prontidão, mas adiou perguntas. Logs da instância
mostraram memória total do cgroup entre 533872640 e 534654976 bytes e limpezas
sem redução relevante. A composição (anon, cache inativo, RSS) ainda não foi
medida nesse ambiente. Não é possível concluir que seja vazamento.

A revisão preserva a leitura total e registra também RSS e memória de trabalho
estimada (total menos apenas inactive_file do cgroup v2 ou total_inactive_file
do v1). Na ausência da estatística, mantém a leitura total conservadora. A
estimativa não garante disponibilidade de memória: o kernel continua impondo
o limite real. Mantém reservas, limites decimais 400/450/480, serialização e
limpeza. A prontidão retorna 503 se não houver margem para uma pergunta, mas
não falha simplesmente por uma operação ativa. A recuperação se arma após uma
amostra saudável, sem depender da primeira operação bem-sucedida. Uma instância
que nasce sob pressão permanente não se reinicia em loop pelo monitor; o health
check informa indisponibilidade ao supervisor.

Retestar no Render antes de release. Conferir composição da memória inicial e
em uso, SHA, resultado da prontidão, cultivo, clima, imagem e recuperação.
Se a memória de trabalho permanecer elevada, investigar alocações reais
(TensorFlow, índices, clientes e histórico), não aumentar os limites.
Os testes simulados não comprovam a composição real nem o relançamento no Render.
