"""Atualiza megasena.json com os resultados da Mega-Sena (roda sozinho no GitHub depois de cada sorteio).

Igual ao atualizar_concursos.py da Lotofácil: pergunta a três fontes e junta tudo; se duas tiverem o
mesmo concurso, vale a de maior prioridade:
  1. API oficial da Caixa (costuma recusar servidores fora do Brasil, mas tentamos);
  2. API pública loteriascaixa-api (Heroku), que também traz os prêmios;
  3. histórico aberto do ValorFinal (licença CC BY 4.0; fonte primária: Caixa Econômica Federal - Loterias),
     que só traz as dezenas.
Os prêmios (ganhadores e valor de sena, quina e quadra) já gravados não se perdem quando uma fonte
nova vem sem eles.

Com --conferir, termina com erro se o concurso mais novo tiver mais de 3 dias (hoje os sorteios são
terça, quinta e domingo, então nunca passam 3 dias sem sorteio): assim o GitHub marca a tarefa como
falha e abre um aviso. Os dias da Mega já mudaram antes, por isso a conta não depende do dia da semana.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ARQUIVO = Path(__file__).with_name("megasena.json")
URL_CAIXA = "https://servicebus2.caixa.gov.br/portaldeloterias/api/megasena"
URL_HEROKU = "https://loteriascaixa-api.herokuapp.com/api/megasena"
URL_VALORFINAL = "https://valorfinal.com.br/data/megasena-historico.json"
FUSO_BRASILIA = timezone(timedelta(hours=-3))
MAIOR_INTERVALO = 3  # dias: quinta -> domingo

sessao = requests.Session()
sessao.headers["User-Agent"] = "Mozilla/5.0 (trunfo-lotofacil-dados)"


def data_br(texto):
    """'2026-12-05' -> '05/12/2026'; o que já estiver em dd/mm/aaaa fica igual."""
    t = str(texto or "")
    if len(t) >= 10 and t[4] == "-" and t[7] == "-":
        return f"{t[8:10]}/{t[5:7]}/{t[:4]}"
    return t[:10]


def numero_real(valor):
    """128180747.88, '128.180.747,88' ou 'R$ 816,75' -> float (None se não der para ler)."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    texto = str(valor).replace("R$", "").strip()
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def ler_rateio(faixas):
    """Lista de faixas da Caixa ou do Heroku -> {"6": [ganhadores, valor], "5": [...], "4": [...]} ou None."""
    rateio = {}
    for faixa in faixas or []:
        if not isinstance(faixa, dict):
            continue
        pontos = {1: 6, 2: 5, 3: 4}.get(faixa.get("faixa"))
        if pontos is None:
            desc = str(faixa.get("descricao") or faixa.get("descricaoFaixa") or "").lower()
            if "sena" in desc or "6 acertos" in desc:
                pontos = 6
            elif "quina" in desc or "5 acertos" in desc:
                pontos = 5
            elif "quadra" in desc or "4 acertos" in desc:
                pontos = 4
        if pontos:
            ganhadores = faixa.get("ganhadores", faixa.get("numeroDeGanhadores"))
            try:
                ganhadores = int(ganhadores) if ganhadores is not None else None
            except (TypeError, ValueError):
                ganhadores = None
            rateio[str(pontos)] = [ganhadores, numero_real(faixa.get("valorPremio"))]
    return rateio or None


def normalizar(numero, data, dezenas, rateio=None):
    try:
        dez = sorted({int(str(d).strip()) for d in dezenas if str(d).strip()})
        numero = int(numero)
    except (TypeError, ValueError):
        return None
    if numero > 0 and len(dez) == 6 and all(1 <= d <= 60 for d in dez):
        return [numero, data_br(data), dez, rateio]
    return None


def de_payload(p):
    if not isinstance(p, dict):
        return None
    return normalizar(
        p.get("concurso") or p.get("numero"),
        p.get("data") or p.get("dataApuracao"),
        p.get("dezenas") or p.get("listaDezenas") or [],
        ler_rateio(p.get("premiacoes") or p.get("listaRateioPremio")),
    )


def pegar_json(url, timeout=60):
    try:
        resp = sessao.get(url, timeout=timeout)
        if resp.status_code != 200:
            print(f"  {url}: HTTP {resp.status_code}")
            return None
        return resp.json()
    except Exception as erro:  # fonte fora do ar ou recusando a conexão
        print(f"  {url}: {type(erro).__name__}")
        return None


def fonte_caixa(conhecidos):
    ultimo = de_payload(pegar_json(URL_CAIXA, timeout=20))
    if not ultimo:
        return []
    faltando = [n for n in range(max(1, ultimo[0] - 15), ultimo[0]) if n not in conhecidos]
    with ThreadPoolExecutor(max_workers=8) as pool:
        outros = pool.map(lambda n: de_payload(pegar_json(f"{URL_CAIXA}/{n}", timeout=20)), faltando)
    return [ultimo] + [r for r in outros if r]


def fonte_heroku(_):
    dados = pegar_json(URL_HEROKU)
    dados = [dados] if isinstance(dados, dict) else (dados or [])
    return [r for r in (de_payload(p) for p in dados) if r]


def fonte_valorfinal(_):
    dados = pegar_json(URL_VALORFINAL)
    lista = dados.get("concursos", []) if isinstance(dados, dict) else (dados if isinstance(dados, list) else [])
    out = []
    for item in lista:
        if isinstance(item, (list, tuple)) and len(item) >= 3:
            r = normalizar(item[0], item[1], item[2])
            if r:
                out.append(r)
    return out


def para_data(texto):
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def juntar(atual, resultados_por_prioridade):
    """atual: {numero: registro}. resultados_por_prioridade: listas de registros, da fonte mais confiável
    para a menos confiável. Vale a dezena da fonte mais confiável; o rateio vem de quem tiver."""
    juntos = {n: list(r) for n, r in atual.items()}
    for regs in reversed(resultados_por_prioridade):  # o último a escrever é o mais confiável
        for r in regs:
            antigo = juntos.get(r[0])
            novo = list(r)
            if not novo[3] and antigo and antigo[3]:
                novo[3] = antigo[3]
            juntos[r[0]] = novo
    return juntos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conferir", action="store_true", help="falha se o último sorteio esperado não apareceu")
    args = ap.parse_args()

    atual = {}
    if ARQUIVO.exists():
        for item in json.loads(ARQUIVO.read_text(encoding="utf-8")).get("concursos", []):
            n, d, dez = item[:3]
            atual[int(n)] = [int(n), d, list(dez), item[3] if len(item) > 3 else None]
    conhecidos = {n for n, r in atual.items() if r[3]}  # sem prêmio ainda = vale perguntar de novo

    fontes = [("Caixa", fonte_caixa), ("Heroku", fonte_heroku), ("ValorFinal", fonte_valorfinal)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        resultados = list(pool.map(lambda f: f[1](conhecidos), fontes))
    for (nome, _), regs in zip(fontes, resultados):
        print(f"{nome}: último concurso = {max((r[0] for r in regs), default=None)}")

    juntos = juntar(atual, resultados)
    if not juntos:
        print("Nenhuma fonte respondeu e não há histórico salvo.")
        sys.exit(1)

    numeros = sorted(juntos)
    novos = [n for n in numeros if atual.get(n) != juntos[n]]
    ultimo = juntos[numeros[-1]]
    print(f"Último concurso no arquivo: {ultimo[0]} ({ultimo[1]}). Novos/corrigidos: {novos[-10:] or 'nenhum'}")
    if novos:
        saida = {
            "fonte": "Caixa Econômica Federal - Loterias (via API da Caixa, loteriascaixa-api e ValorFinal CC BY 4.0)",
            "atualizado_em": datetime.now(FUSO_BRASILIA).strftime("%d/%m/%Y %H:%M"),
            "ultimo": ultimo[0],
            "concursos": [juntos[n] for n in numeros],
        }
        ARQUIVO.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    if args.conferir:
        hoje = datetime.now(FUSO_BRASILIA).date()
        data_ultimo = para_data(ultimo[1])
        if data_ultimo is None or (hoje - data_ultimo).days > MAIOR_INTERVALO:
            print(
                f"ATENÇÃO: o último concurso encontrado é o {ultimo[0]} ({ultimo[1]}), de mais de {MAIOR_INTERVALO} dias atrás. "
                "Nenhuma fonte trouxe o sorteio mais novo ainda (ou não houve sorteio, como depois da Mega da Virada)."
            )
            sys.exit(2)


if __name__ == "__main__":
    main()
