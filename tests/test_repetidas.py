"""Promoção repetida e cupom do Mercado Livre sem link de produto."""
import asyncio
from datetime import timedelta

import pytest

import observable
import repetidas
from test_robustez import _evento

MONITOR = "Monitor Gigabyte Gs24f14 23.8 Pol Full Hd Ips 144hz\n💰 R$ {}\nhttps://meli.la/a"
CUPOM = ("NOVO CUPOM MERCADO LIVRE\n\n✅ R$40 OFF acima de R$399\n🔴 CUPOM: {}\n\n"
         "✨ SALVE AQUI:\nhttps://mercadolivre.com/sec/1qrUweQ")


def saiu(novo, antigo, chave_nova=None, chave_antiga=None):
    return repetidas.ja_saiu(repetidas.identificar(novo, chave_nova),
                             [repetidas.identificar(antigo, chave_antiga)])


class TestMesmaOferta:
    def test_titulo_igual_com_emoji_e_caixa_diferentes(self):
        assert saiu(MONITOR.format(496), "🔥 " + MONITOR.format(496).upper().replace("HTTPS", "https"))

    def test_preco_menor_libera(self):
        assert not saiu(MONITOR.format(476), MONITOR.format(496))

    def test_preco_maior_e_repetida(self):
        assert saiu(MONITOR.format(520), MONITOR.format(496))

    def test_mesmo_produto_com_titulo_diferente(self):
        a, b = "Teclado Ajazz NK61 vermelho\nR$ 103", "Teclado mecânico Nacodex NK61 com fio\nR$ 103"
        assert saiu(b, a, "ali:1", "ali:1")
        assert not saiu(b, a, "ali:2", "ali:1")

    def test_mesmo_anuncio_outra_versao_passa(self):
        assert not saiu("SSD Yixin Gen3 1TB\nR$ 694", "SSD Yixin Gen3 512GB\nR$ 348", "ali:1", "ali:1")

    def test_titulo_igual_mais_caro_em_outra_loja_passa(self):
        assert not saiu(MONITOR.format(599), MONITOR.format(496), "kabum:1", "meli:p:MLB1")

    def test_parcelado_no_topo_nao_vira_titulo(self):
        assert not saiu("⭐PARCELADO\nMouse Logitech Lift\nR$ 300", "⭐PARCELADO\nSSD Kingston NV3 1TB\nR$ 700")

    def test_caractere_invisivel_no_preco(self):
        assert repetidas.identificar("Water Cooler Machenike\n💰 Por R\u200b$ 116,00").centavos == 11600


class TestCupom:
    def test_mesmo_titulo_com_codigo_novo_passa(self):
        assert not saiu(CUPOM.format("MELIWE"), CUPOM.format("MELI8J"))

    def test_mesmo_codigo_em_outro_texto_e_repetido(self):
        assert saiu("Cupom Mercado Livre\n🎟️ R$40 OFF EM R$ 399: OXMELI\nhttps://meli.la/x", CUPOM.format("OXMELI"))

    def test_cupom_sem_codigo_compara_o_texto(self):
        a, b = "Cupom Shopee\nR$15 OFF\nhttps://s.shopee.com.br/1", "Cupom Shopee\nR$30 OFF\nhttps://s.shopee.com.br/2"
        assert saiu(a, a) and not saiu(b, a)

    def test_produto_com_linha_de_cupom_nao_e_post_de_cupom(self):
        assert not repetidas.e_post_de_cupom("Mouse G305\n🎟 Cupom: MELI5L\nR$ 199")


@pytest.fixture
def canal(monkeypatch):
    """Handler de verdade, com a conversão e o envio falsos. Devolve os posts."""
    posts = []

    def converter(link):
        return "https://meli.la/MEU" if "meli.la" in link else None

    def publicar(texto, *resto):
        posts.append(texto)
        return len(posts)
    monkeypatch.setattr(observable, "converter_link", converter)
    monkeypatch.setattr(observable, "publicar", publicar)
    return posts


def chega(texto):
    asyncio.run(observable.processar_promocao(_evento(texto)))


class TestNoHandler:
    def test_repetida_nao_sai_e_a_mais_barata_sai(self, canal):
        for preco in (496, 496, 510, 470, 496):
            chega(MONITOR.format(preco))
        assert len(canal) == 2 and "470" in canal[1]

    def test_volta_a_sair_depois_da_janela(self, canal, monkeypatch):
        chega(MONITOR.format(496))
        monkeypatch.setattr(observable, "JANELA_REPETIDA", timedelta(0))
        chega(MONITOR.format(496))
        assert len(canal) == 2

    def test_post_que_falhou_no_envio_pode_vir_do_outro_canal(self, canal, monkeypatch):
        with monkeypatch.context() as m:
            m.setattr(observable, "publicar", lambda *a: None)
            chega(MONITOR.format(496))
        chega(MONITOR.format(496))
        assert len(canal) == 1

    def test_estado_corrompido_nao_segura_o_post(self, canal):
        observable._atualizar_estado(lambda e: e.__setitem__("ofertas_postadas", [{"t": 9e12}]))
        chega(MONITOR.format(496))
        assert len(canal) == 1

    def test_cupom_do_ml_sai_com_o_nosso_ultimo_link(self, canal):
        chega(MONITOR.format(496))
        chega(CUPOM.format("MELIWE"))
        assert "MELIWE" in canal[1] and "https://meli.la/MEU" in canal[1]
        assert "1qrUweQ" not in canal[1]

    def test_cupom_do_ml_sem_link_guardado_nao_sai(self, canal):
        chega(CUPOM.format("MELIWE"))
        assert canal == []

    def test_produto_do_ml_que_nao_converte_continua_de_fora(self, canal):
        chega(MONITOR.format(496))
        chega("Mouse Logitech G305\nR$ 199\nhttps://mercadolivre.com/sec/x")
        assert len(canal) == 1
