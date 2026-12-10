"""Atualiza quina.json, lotomania.json e duplasena.json (roda sozinho no GitHub depois dos sorteios).

Uso:  python atualizar_loterias.py quina        (ou lotomania, duplasena)
      python atualizar_loterias.py quina --conferir

Mesma ideia do atualizar_megasena.py: pergunta às fontes e junta tudo. Se duas tiverem o mesmo
concurso, vale a de maior prioridade:
  1. API oficial da Caixa (costuma recusar servidores fora do Brasil, mas tentamos);
  2. API pública loteriascaixa-api (Heroku), que também traz os prêmios;
  3. histórico aberto do ValorFinal (licença CC BY 4.0; fonte primária: Caixa Econômica Federal - Loterias),
     só para Quina e Lotomania, e só as dezenas.

Formato de cada concurso: [numero, "dd/mm/aaaa", [dezenas], {"faixa": [ganhadores, valor], ...} ou null]
- Quina: 5 dezenas de 1 a 80; faixas "5", "4", "3", "2".
- Lotomania: 20 dezenas de 1 a 100 (o "00" do volante é gravado como 100); faixas "20" a "15" e "0".
- Dupla Sena: 12 dezenas de 1 a 50 (as 6 do 1º sorteio e depois as 6 do 2º); faixas "6", "5", "4", "3"
  do 1º sorteio e "6b", "5b", "4b", "3b" do 2º.

Com --conferir, termina com erro se o concurso mais novo for velho demais (o GitHub abre um aviso).
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

PASTA = Path(__file__).parent
FUSO_BRASILIA = timezone(timedelta(hours=-3))

LOTERIAS = {
    # chave: (nome, dezenas por sorteio, sorteios por concurso, maior dezena, faixas premiadas, dias sem sorteio aceitos)
    "quina": ("Quina", 5, 1, 80, (5, 4, 3, 2), 3),
    "lotomania": ("Lotomania", 20, 1, 100, (20, 19, 18, 17, 16, 15, 0), 4),
    "duplasena": ("Dupla Sena", 6, 2, 50, (6, 5, 4, 3), 4),
}
VALORFINAL = {
    "quina": "https://valorfinal.com.br/data/quina-historico.json",
    "lotomania": "https://valorfinal.com.br/data/lotomania-historico.json",
}

sessao = requests.Session()
sessao.headers["User-Agent"] = "Mozilla/5.0 (trunfo-lotofacil-dados)"


def data_br(texto):
    """'2026-12-05' -> '05/12/2026'; o que já estiver em dd/mm/aaaa fica igual."""
    t = str(texto or "")
    if len(t) >= 10 and t[4] == "-" and t[7] == "-":
        return f"{t[8:10]}/{t[5:7]}/{t[:4]}"
    return t[:10]


def numero_real(valor):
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


class Loteria:
    def __init__(self, chave):
        self.chave = chave
        self.nome, self.por_sorteio, self.sorteios, self.maior, self.faixas, self.max_dias = LOTERIAS[chave]
        self.arquivo = PASTA / f"{chave}.json"
        self.url_caixa = f"https://servicebus2.caixa.gov.br/portaldeloterias/api/{chave}"
        self.url_heroku = f"https://loteriascaixa-api.herokuapp.com/api/{chave}"

    # ---------------- leitura das dezenas ----------------
    def _dezena(self, d):
        n = int(str(d).strip())
        if self.chave == "lotomania" and n == 0:
            return 100  # o "00" do volante
        return n

    def _um_sorteio(self, lista):
        try:
            dez = sorted({self._dezena(d) for d in lista if str(d).strip()})
        except (TypeError, ValueError):
            return None
        if len(dez) == self.por_sorteio and all(1 <= d <= self.maior for d in dez):
            return dez
        return None

    def normalizar(self, numero, data, dezenas, rateio=None, segundo=None):
        """Devolve [numero, data, dezenas, rateio] ou None. Na Dupla Sena, `dezenas` pode trazer as 12
        (6 + 6) ou só as 6 do 1º sorteio com `segundo` trazendo as outras 6."""
        try:
            numero = int(numero)
        except (TypeError, ValueError):
            return None
        bruto = list(dezenas or [])
        if self.sorteios == 2:
            if segundo:
                partes = [bruto, list(segundo)]
            elif len(bruto) == 2 * self.por_sorteio:
                partes = [bruto[: self.por_sorteio], bruto[self.por_sorteio:]]
            else:
                return None
            s1, s2 = self._um_sorteio(partes[0]), self._um_sorteio(partes[1])
            if not s1 or not s2:
                return None
            dez = s1 + s2
        else:
            dez = self._um_sorteio(bruto)
            if not dez:
                return None
        return [numero, data_br(data), dez, rateio] if numero > 0 else None

    def ler_rateio(self, faixas):
        rateio = {}
        for faixa in faixas or []:
            if not isinstance(faixa, dict):
                continue
            numero_faixa = faixa.get("faixa")
            desc = str(faixa.get("descricao") or faixa.get("descricaoFaixa") or "").lower()
            pontos = None
            try:
                pontos = int(desc.split("acerto")[0].strip().split()[-1])
            except (ValueError, IndexError):
                pass
            chave = None
            if self.sorteios == 2:
                # Dupla Sena: faixas 1-4 = 1º sorteio (6, 5, 4, 3), 5-8 = 2º sorteio.
                try:
                    f = int(numero_faixa)
                except (TypeError, ValueError):
                    f = None
                if f and 1 <= f <= 8:
                    pts = self.faixas[(f - 1) % 4]
                    chave = f"{pts}" if f <= 4 else f"{pts}b"
            elif pontos is not None and pontos in self.faixas:
                chave = str(pontos)
            elif numero_faixa is not None:
                try:
                    chave = str(self.faixas[int(numero_faixa) - 1])
                except (ValueError, IndexError):
                    chave = None
            if not chave:
                continue
            ganhadores = faixa.get("ganhadores", faixa.get("numeroDeGanhadores"))
            try:
                ganhadores = int(ganhadores) if ganhadores is not None else None
            except (TypeError, ValueError):
                ganhadores = None
            rateio[chave] = [ganhadores, numero_real(faixa.get("valorPremio"))]
        return rateio or None

    def de_payload(self, p):
        if not isinstance(p, dict):
            return None
        return self.normalizar(
            p.get("concurso") or p.get("numero"),
            p.get("data") or p.get("dataApuracao"),
            p.get("dezenas") or p.get("listaDezenas") or [],
            self.ler_rateio(p.get("premiacoes") or p.get("listaRateioPremio")),
            segundo=p.get("listaDezenasSegundoSorteio"),
        )

    # ---------------- fontes ----------------
    def fonte_caixa(self, conhecidos):
        ultimo = self.de_payload(pegar_json(self.url_caixa, timeout=20))
        if not ultimo:
            return []
        faltando = [n for n in range(max(1, ultimo[0] - 15), ultimo[0]) if n not in conhecidos]
        with ThreadPoolExecutor(max_workers=8) as pool:
            outros = pool.map(lambda n: self.de_payload(pegar_json(f"{self.url_caixa}/{n}", timeout=20)), faltando)
        return [ultimo] + [r for r in outros if r]

    def fonte_heroku(self, _):
        dados = pegar_json(self.url_heroku)
        dados = [dados] if isinstance(dados, dict) else (dados or [])
        return [r for r in (self.de_payload(p) for p in dados) if r]

    def fonte_valorfinal(self, _):
        url = VALORFINAL.get(self.chave)
        if not url:
            return []
        dados = pegar_json(url)
        lista = dados.get("concursos", []) if isinstance(dados, dict) else (dados if isinstance(dados, list) else [])
        out = []
        for item in lista:
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                r = self.normalizar(item[0], item[1], item[2])
                if r:
                    out.append(r)
        return out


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


def para_data(texto):
    try:
        return datetime.strptime(texto, "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def juntar(atual, resultados_por_prioridade):
    """Vale a dezena da fonte mais confiável; o rateio vem de quem tiver."""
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
    ap.add_argument("loteria", choices=sorted(LOTERIAS))
    ap.add_argument("--conferir", action="store_true", help="falha se o último sorteio esperado não apareceu")
    args = ap.parse_args()
    lot = Loteria(args.loteria)

    atual = {}
    if lot.arquivo.exists():
        for item in json.loads(lot.arquivo.read_text(encoding="utf-8")).get("concursos", []):
            n, d, dez = item[:3]
            atual[int(n)] = [int(n), d, list(dez), item[3] if len(item) > 3 else None]
    conhecidos = {n for n, r in atual.items() if r[3]}

    fontes = [("Caixa", lot.fonte_caixa), ("Heroku", lot.fonte_heroku), ("ValorFinal", lot.fonte_valorfinal)]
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
    print(f"{lot.nome}: último concurso no arquivo: {ultimo[0]} ({ultimo[1]}). Novos/corrigidos: {novos[-10:] or 'nenhum'}")
    if novos:
        saida = {
            "fonte": "Caixa Econômica Federal - Loterias (via API da Caixa, loteriascaixa-api e ValorFinal CC BY 4.0)",
            "loteria": lot.chave,
            "atualizado_em": datetime.now(FUSO_BRASILIA).strftime("%d/%m/%Y %H:%M"),
            "ultimo": ultimo[0],
            "concursos": [juntos[n] for n in numeros],
        }
        lot.arquivo.write_text(json.dumps(saida, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    if args.conferir:
        hoje = datetime.now(FUSO_BRASILIA).date()
        data_ultimo = para_data(ultimo[1])
        if data_ultimo is None or (hoje - data_ultimo).days > lot.max_dias:
            print(f"ATENÇÃO: o último concurso da {lot.nome} é o {ultimo[0]} ({ultimo[1]}), de mais de {lot.max_dias} dias atrás.")
            sys.exit(2)


if __name__ == "__main__":
    main()
