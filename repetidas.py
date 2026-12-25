"""Promoção repetida: decide se uma oferta já saiu no canal nas últimas horas.

Os canais de origem republicam a mesma oferta várias vezes por dia (medido de
18 a 25/12/2026: mais da metade dos posts repetia um título das 24 h
anteriores), e a trava antiga só lembrava dos últimos 5 minutos.

A oferta é reconhecida pelo título e pelo produto do link (a chave do
historico_precos). Ela volta a sair dentro da janela se o preço CAIR. Post de
cupom é reconhecido pelos códigos: "NOVO CUPOM MERCADO LIVRE" é sempre o mesmo
título, mas cada post traz um código diferente.

Lógica pura, sem Telethon nem disco: quem guarda os registros é o observable.
"""
import hashlib
import re
from typing import NamedTuple, Optional

import historico_precos

QUEDA_MINIMA = 0.01       # preço pelo menos 1% menor: é oferta nova
MESMO_PRECO = 0.03        # até 3% acima ainda conta como o mesmo preço

_INVISIVEIS = re.compile('[\u200b-\u200f\u2060\ufeff]')      # o Poison escreve "R<U+200B>$"
_CUPOM = re.compile(r'\b(cupom|cupons)\b', re.IGNORECASE)
_CODIGO = re.compile(r':\s*([A-Z0-9]{4,20})\b')


class Oferta(NamedTuple):
    titulo: Optional[str]           # normalizado; None em cupom ou título genérico
    chave: Optional[str]            # produto do link (historico_precos)
    centavos: Optional[int]
    codigos: tuple = ()             # só em post de cupom
    corpo: Optional[str] = None     # impressão do texto, quando não há título nem código


def _linhas(texto: str) -> list:
    """Linhas do post sem links nem caracteres invisíveis, até o "(ANUNCIO)"."""
    texto = _INVISIVEIS.sub('', texto or '')
    return [l.strip() for l in historico_precos._linhas_do_post(texto) if l.strip()]


def _normalizar(texto: str) -> str:
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', '', texto)).lower().strip()


def e_post_de_cupom(texto: str) -> bool:
    """O post anuncia um cupom, e não um produto? Decide pela 1ª linha: post de
    produto também tem linha de cupom, mas embaixo do nome."""
    linhas = _linhas(texto)
    return bool(linhas) and bool(_CUPOM.search(linhas[0]))


def identificar(texto: str, chave: str = None) -> Oferta:
    linhas = _linhas(texto)
    if e_post_de_cupom(texto):
        codigos = tuple(sorted({c for l in linhas for c in _CODIGO.findall(l)}))
        if codigos:
            return Oferta(None, None, None, codigos)
    else:
        limpo = '\n'.join(linhas)
        titulo = _normalizar(historico_precos.titulo_do_post(limpo) or '')
        if len(titulo.split()) >= 2:       # "ATENÇÃO" sozinho não identifica nada
            preco, _ = historico_precos.analisar_preco(limpo)
            return Oferta(titulo, chave, preco.centavos if preco else None)
    corpo = _normalizar(' '.join(linhas))
    return Oferta(None, None, None, (), hashlib.md5(corpo.encode()).hexdigest() if corpo else None)


def _mesma_oferta(nova: Oferta, antiga: Oferta) -> bool:
    if nova.corpo or antiga.corpo:
        return nova.corpo == antiga.corpo
    mesmo_titulo = bool(nova.titulo) and nova.titulo == antiga.titulo
    mesma_chave = bool(nova.chave) and nova.chave == antiga.chave
    if not (mesmo_titulo or mesma_chave):
        return False
    if not nova.centavos or not antiga.centavos:
        return True
    if nova.centavos < antiga.centavos * (1 - QUEDA_MINIMA):
        return False                       # baixou: vale postar de novo
    if nova.centavos <= antiga.centavos * (1 + MESMO_PRECO):
        return True
    # Mais cara: só é a mesma oferta se nada indicar outro anúncio (título igual
    # em outra loja) ou outra versão (mesmo anúncio, SSD de 512 GB e de 1 TB).
    return mesmo_titulo and (mesma_chave or not nova.chave or not antiga.chave)


def ja_saiu(nova: Oferta, anteriores) -> bool:
    """`anteriores`: as ofertas postadas dentro da janela."""
    anteriores = list(anteriores)
    if nova.codigos:
        # Todos os códigos já saíram? Um código novo no meio libera o post.
        return set(nova.codigos) <= {c for a in anteriores for c in a.codigos}
    return any(_mesma_oferta(nova, a) for a in anteriores)
