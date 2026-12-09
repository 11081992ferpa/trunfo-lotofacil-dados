# trunfo-lotofacil-dados
dados em branco

## Concursos (atualização automática)

`concursos.json` tem todos os resultados da Lotofácil e é atualizado sozinho pelo GitHub
(`.github/workflows/atualizar.yml`): várias vezes por noite (21:45, 23:30, 02:15 e 05:00) e às 08:00, horário de Brasília, porque o GitHub às vezes atrasa ou pula uma tarefa agendada. O site do
Trunfo lê esse arquivo. Se o sorteio do dia anterior não aparecer em nenhuma fonte, a tarefa
das 08:00 falha e abre um aviso em **Issues**.

Fontes: API da Caixa, histórico aberto do [ValorFinal](https://valorfinal.com.br/dados/loteria-lotofacil)
(CC BY 4.0) e loteriascaixa-api. Fonte primária: Caixa Econômica Federal - Loterias.
