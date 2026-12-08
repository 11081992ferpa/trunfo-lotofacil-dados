"""Atualiza concursos.json com os resultados da Lotofácil (roda sozinho no GitHub todo dia).

Pergunta a três fontes e junta tudo; se duas tiverem o mesmo concurso, vale a de maior prioridade:
  1. API oficial da Caixa (costuma recusar servidores fora do Brasil, mas tentamos);
  2. histórico aberto do ValorFinal (licença CC BY 4.0; fonte primária: Caixa Econômica Federal - Loterias);
  3. API pública loteriascaixa-api (Heroku).

Com --conferir, termina com erro se o último sorteio esperado (segunda a sábado) ainda não apareceu:
assim o GitHub marca a tarefa como falha e abre um aviso.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

ARQUIVO = Path(__file__).with_name("concursos.json")
URL_CAIXA = "https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil"
URL_VALORFINAL = "https://valorfinal.com.br/data/lotofacil-historico.json"
URL_HEROKU = "https://loteriascaixa-api.herokuapp.com/api/lotofacil"
FUSO_BRASILIA = timezone(timedelta(hours=-3))

sessao = requests.Session()
sessao.headers["User-Agent"] = "Mozilla/5.0 (trunfo-lotofacil-dados)"


def data_br(texto):
    """'2026-12-05' -> '05/12/2026'; o que já estiver em dd/mm/aaaa fica igual."""
    t = str(texto or "")
    if len(t) >= 10 and t[4] == "-" and t[7] == "-":
        return f"{t[8:10]}/{t[5:7]}/{t[:4]}"
    return t[:10]


def normalizar(numero, data, dezenas):
    try:
        dez = sorted({int(str(d).strip()) for d in dezenas if str(d).strip()})
        numero = int(numero)
    except (TypeError, ValueError):
        return None
    if numero > 0 and len(dez) == 15 and all(1 <= d <= 25 for d in dez):
        return numero, data_br(data), dez
    return None


def de_payload(p):
    if not isinstance(p, dict):
        return None
    return normalizar(
        p.get("concurso") or p.get("numero"),
        p.get("data") or p.get("dataApuracao"),
        p.get("dezenas") or p.get("listaDezenas") or [],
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
    faltando = [n for n in range(max(1, ultimo[0] - 30), ultimo[0]) if n not in conhecidos]
    with ThreadPoolExecutor(max_workers=8) as pool:
        outros = pool.map(lambda n: de_payload(pegar_json(f"{URL_CAIXA}/{n}", timeout=20)), faltando)
    return [ultimo] + [r for r in outros if r]


def fonte_valorfinal(_):
    dados = pegar_json(URL_VALORFINAL)
    lista = dados.get("concursos", []) if isinstance(dados, dict) else []
    out = []
    for item in lista:
        if isinstance(item, (list, tuple)) and len(item) >= 3:
            r = normalizar(item[0], item[1], item[2])
            if r:
                out.append(r)
    return out


def fonte_heroku(_):
    dados = pegar_json(URL_HEROKU)
    dados = [dados] if isinstance(dados, dict) else (dados or [])
    return [r for r in (de_payload(p) for p in dados) if r]


def ultimo_sorteio_esperado(hoje: date) -> date:
    """Lotofácil sorteia de segunda a sábado: o último dia de sorteio antes de hoje."""
    dia = hoje - timedelta(days=1)
    while dia.weekday() == 6:  # domingo
        dia -= timedelta(days=1)
    return dia


def para_data(texto):
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conferir", action="store_true", help="falha se o último sorteio esperado não apareceu")
    args = ap.parse_args()

    atual = {}
    if ARQUIVO.exists():
        for n, d, dez in json.loads(ARQUIVO.read_text(encoding="utf-8")).get("concursos", []):
            atual[int(n)] = (int(n), d, list(dez))
    conhecidos = set(atual)

    fontes = [("Caixa", fonte_caixa), ("ValorFinal", fonte_valorfinal), ("Heroku", fonte_heroku)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        resultados = list(pool.map(lambda f: f[1](conhecidos), fontes))

    juntos = dict(atual)
    vistos = {}
    # Do menos confiável para o mais confiável: o último a escrever é o que vale.
    for (nome, _), regs in reversed(list(zip(fontes, resultados))):
        vistos[nome] = max((r[0] for r in regs), default=None)
        for r in regs:
            juntos[r[0]] = r
    for nome, _ in fontes:
        print(f"{nome}: último concurso = {vistos[nome]}")

    if not juntos:
        print("Nenhuma fonte respondeu e não há histórico salvo.")
        sys.exit(1)

    numeros = sorted(juntos)
    novos = [n for n in numeros if n not in atual or atual[n] != juntos[n]]
    ultimo = juntos[numeros[-1]]
    print(f"Último concurso no arquivo: {ultimo[0]} ({ultimo[1]}). Novos/corrigidos: {novos[-10:] or 'nenhum'}")
    if novos:
        saida = {
            "fonte": "Caixa Econômica Federal - Loterias (via API da Caixa, ValorFinal CC BY 4.0 e loteriascaixa-api)",
            "atualizado_em": datetime.now(FUSO_BRASILIA).strftime("%d/%m/%Y %H:%M"),
            "ultimo": ultimo[0],
            "concursos": [list(juntos[n]) for n in numeros],
        }
        ARQUIVO.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    if args.conferir:
        esperado = ultimo_sorteio_esperado(datetime.now(FUSO_BRASILIA).date())
        data_ultimo = para_data(ultimo[1])
        if data_ultimo is None or data_ultimo < esperado:
            print(
                f"ATENÇÃO: o último concurso encontrado é o {ultimo[0]} ({ultimo[1]}), mas era esperado um sorteio em "
                f"{esperado:%d/%m/%Y}. Nenhuma fonte trouxe esse resultado ainda (ou foi feriado sem sorteio)."
            )
            sys.exit(2)


if __name__ == "__main__":
    main()
