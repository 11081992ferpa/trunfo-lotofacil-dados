# trunfo-lotofacil-dados
dados em branco

## Concursos (atualização automática)

`concursos.json` tem todos os resultados da Lotofácil e é atualizado sozinho pelo GitHub
(`.github/workflows/atualizar.yml`): várias vezes por noite (21:45, 23:30, 02:15 e 05:00) e às 08:00, horário de Brasília, porque o GitHub às vezes atrasa ou pula uma tarefa agendada. O site do
Trunfo lê esse arquivo. Se o sorteio do dia anterior não aparecer em nenhuma fonte, a tarefa
das 08:00 falha e abre um aviso em **Issues**.

Fontes: API da Caixa, histórico aberto do [ValorFinal](https://valorfinal.com.br/dados/loteria-lotofacil)
(CC BY 4.0) e loteriascaixa-api. Fonte primária: Caixa Econômica Federal - Loterias.

## Mega-Sena (atualização automática)

`megasena.json` tem todos os resultados da Mega-Sena, com ganhadores e prêmios de sena, quina e quadra
(`[numero, "dd/mm/aaaa", [6 dezenas], {"6": [ganhadores, prêmio], "5": [...], "4": [...]}]`). É atualizado
sozinho por `.github/workflows/atualizar_megasena.yml` (`atualizar_megasena.py`) às 22:15, 00:15, 03:00 e
08:30, horário de Brasília. Se passar de 3 dias sem concurso novo, a tarefa das 08:30 abre um aviso em **Issues**.

Fontes: API da Caixa, loteriascaixa-api e o histórico aberto do
[ValorFinal](https://valorfinal.com.br/dados/loteria-megasena) (CC BY 4.0). Fonte primária: Caixa Econômica Federal - Loterias.

As cartas prontas da Mega-Sena ficam na Release `mega-universo-1` (não é a Release "mais recente" de
propósito: o site da Lotofácil baixa sempre a mais recente).
