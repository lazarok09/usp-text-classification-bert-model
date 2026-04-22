# -*- coding: utf-8 -*-
"""
Gera frases com assertividade BAIXA (vaga, evasiva, excessivamente passiva)
em registro recifense, com aleatoriedade reprodutível.

Uso:
  python generate_low_assertiveness_phrases.py
  # escreve ../data/frases_assertividade_baixa_seed42.csv

Não substitui curadoria: revise rótulos de empathy/tone antes de unir ao baseline.
"""

from __future__ import annotations

import csv
from pathlib import Path
from random import Random

RNG = Random(42)

# Tokens e variações (inclui os que você sugeriu)
OPENERS = [
    "Ahn",
    "Oxe",
    "Boy",
    "Meu comparsa",
    "Dale boy",
    "Tá ligado",
    "Chegue meu bebê",
    "Meu amorzinho",
]
HEDGES = [
    "sei lá",
    "num sei não",
    "tô meio por fora",
    "ficou meio em cima do muro",
    "tá meio nebuloso isso aí",
    "num tô afim de cravar não",
]
EVASIVE = [
    "deixa quieto",
    "depois a gente vê",
    "faz como der",
    "vê se tu acha melhor",
    "eu num quero ser o chato não",
    "num quero tomar partido não",
    "melhor num falar muito não",
]
SLANG_TAIL = [
    "tá ligado?",
    "visse?",
    "comparsa.",
    "… num é, rata?",
    "— tô de tiração já.",
    "quer me tirar é?",
    "te amo comparcinha, mas num sei o que fazer não.",
    "bixa boa do carai, num enche não.",
    "estouro de cansaço já.",
]
PASSIVE_END = [
    "Faz o que tu achar.",
    "Eu só tô aqui de enfeite mesmo.",
    "Se der, dá; se num der, num dá.",
    "Ah, deixa fluir.",
    "Num vou ficar nesse rato de cobrar não.",
    "Tô meio ratao de medo de falar besteira.",
]

# (frase, empathy, tone) — assertiveness sempre Baixo
TEMPLATES: list[tuple[str, str, str]] = [
    (
        "{opener}, {hedge}… {evasive}, {tail}",
        "Médio",
        "Neutro",
    ),
    (
        "{opener}, {hedge}. {passive}",
        "Baixo",
        "Neutro",
    ),
    (
        "Num tô certo de nada não, {hedge}, {evasive} {tail}",
        "Médio",
        "Amigável",
    ),
    (
        "{opener}, se pá num é nem comigo isso, {hedge} {tail}",
        "Baixo",
        "Neutro",
    ),
    (
        "Vai te fude carai, num é por mal não, mas eu num consigo nem dizer o que eu quero direito {tail}",
        "Médio",
        "Neutro",
    ),
    (
        "Dale boy, {hedge}, tô só no modo observador, {passive}",
        "Médio",
        "Amigável",
    ),
    (
        "{opener}, {evasive} — num quero passar por grosso não, {tail}",
        "Alto",
        "Amigável",
    ),
    (
        "Tá de tiração essa situação toda e eu num sei nem por onde começo, {hedge} {tail}",
        "Médio",
        "Neutro",
    ),
    (
        "Chegue meu bebê, num quero briga não, {hedge}, {evasive}",
        "Alto",
        "Amigável",
    ),
    (
        "{opener}, {hedge}; se tu topar, tu topa; se num, relaxa {tail}",
        "Médio",
        "Neutro",
    ),
]


def _clean_phrase(s: str) -> str:
    s = " ".join(s.split())
    s = s.replace(", ,", ",").replace(" ,", ",").replace(",,", ",")
    s = s.replace(" não ,", " não,").replace(" relaxa ,", " relaxa,")
    return s.strip()


def one_phrase() -> tuple[str, str, str]:
    tpl, emp, tone = RNG.choice(TEMPLATES)
    tail = RNG.choice(SLANG_TAIL)
    # vírgula só se o trecho anterior não termina em pontuação forte
    tail_part = tail if tail.startswith("…") or tail.startswith("—") else f", {tail}"
    phrase = tpl.format(
        opener=RNG.choice(OPENERS),
        hedge=RNG.choice(HEDGES),
        evasive=RNG.choice(EVASIVE),
        tail=tail_part,
        passive=RNG.choice(PASSIVE_END),
    )
    return _clean_phrase(phrase), emp, tone


# Frases fixas (curadoria): assertividade baixa + gírias/tokens pedidos (revisar empathy/tone no app).
FIXED_LOW_ASSERT: list[tuple[str, str, str]] = [
    (
        "Boy, num tô nesse rato de cobrar não, deixa o povo fazer do jeito deles, tá ligado?",
        "Médio",
        "Neutro",
    ),
    (
        "Dale boy, eu tô num estouro de cansaço, num vou nem cravar posição não, depois a gente vê.",
        "Médio",
        "Neutro",
    ),
    (
        "Meu comparsa, num é por mal não, mas eu fico meio ratao de falar e passar vergonha, visse?",
        "Alto",
        "Amigável",
    ),
    (
        "Tá de tiração já essa conversa e eu num sei nem se vale a pena insistir, quer me tirar é?",
        "Médio",
        "Neutro",
    ),
    (
        "Te amo comparcinha, mas num vou brigar por causa disso não — faz o que tu achar melhor.",
        "Alto",
        "Amigável",
    ),
]


def main() -> None:
    out_dir = Path(__file__).resolve().parent.parent / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "frases_assertividade_baixa_seed42.csv"
    n = 23
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    while len(rows) < n:
        frase, emp, tone = one_phrase()
        if frase in seen:
            continue
        seen.add(frase)
        rows.append(
            {
                "frase": frase,
                "empathy": emp,
                "assertiveness": "Baixo",
                "tone": tone,
            }
        )

    for frase, emp, tone in FIXED_LOW_ASSERT:
        if frase not in seen:
            seen.add(frase)
            rows.append(
                {
                    "frase": frase,
                    "empathy": emp,
                    "assertiveness": "Baixo",
                    "tone": tone,
                }
            )

    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["frase", "empathy", "assertiveness", "tone"])
        w.writeheader()
        w.writerows(rows)

    print(f"Escrito: {path} ({len(rows)} frases = 23 aleatórias seed 42 + {len(FIXED_LOW_ASSERT)} fixas)")


if __name__ == "__main__":
    main()
