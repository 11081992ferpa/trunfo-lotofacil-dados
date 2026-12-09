# trunfo-lotofacil-dados
dados em branco

## Concursos (atualização automática)

`concursos.json` tem todos os resultados da Lotofácil e é atualizado sozinho pelo GitHub
(`.github/workflows/atualizar.yml`): às 23:30 e às 08:00 (horário de Brasília). O site do
Trunfo lê esse arquivo. Se o sorteio do dia anterior não aparecer em nenhuma fonte, a tarefa
das 08:00 falha e abre um aviso em **Issues**.

Fontes: API da Caixa, histórico aberto do [ValorFinal](https://valorfinal.com.br/dados/loteria-lotofacil)
(CC BY 4.0) e loteriascaixa-api. Fonte primária: Caixa Econômica Federal - Loterias.
