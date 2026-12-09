"""Visita o site do Trunfo para ele não "dormir".

O Streamlit Community Cloud grátis desliga o site depois de 12 horas sem visitas.
Um acesso simples (sem navegador) não conta como visita, por isso abrimos um navegador
de verdade (Playwright), e se o site já estiver dormindo clicamos no botão de acordar.
"""

import os
import sys

from playwright.sync_api import sync_playwright

URL = os.environ.get("URL_SITE", "https://trunfo-lotofacil.streamlit.app/")
BOTAO_ACORDAR = "get this app back up"
SINAL_DE_PRONTO = "Trunfo"


def main() -> int:
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page()
        pagina.goto(URL, wait_until="domcontentloaded", timeout=120_000)
        pagina.wait_for_timeout(15_000)

        botao = pagina.get_by_role("button", name=BOTAO_ACORDAR)
        if botao.count() > 0:
            print("O site estava dormindo. Clicando para acordar...")
            botao.first.click()
            pagina.wait_for_timeout(5_000)
        else:
            print("O site estava acordado.")

        # Quando o app termina de abrir, o título da aba vira "Trunfo da Lotofácil ...".
        for tentativa in range(30):  # até ~5 minutos (o site pode estar baixando o banco)
            titulo = pagina.title()
            if SINAL_DE_PRONTO in titulo:
                print(f"Site aberto e funcionando: {titulo}")
                navegador.close()
                return 0
            pagina.wait_for_timeout(10_000)

        print("Título da aba:", pagina.title())
        for quadro in pagina.frames:
            try:
                texto = quadro.inner_text("body", timeout=2_000)[:300].replace("\n", " | ")
            except Exception as erro:
                texto = f"(não li: {erro})"
            print("Quadro", quadro.url, "->", texto)
        pagina.screenshot(path="site_falhou.png", full_page=True)
        print("O site não terminou de abrir em 5 minutos.")
        navegador.close()
        return 1


if __name__ == "__main__":
    sys.exit(main())
