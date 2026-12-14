"""Opt-in sem Gemini: executa consultas reais aos serviços públicos."""
import os

import pytest


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("RUN_LIVE_TESTS") != "1", reason="Acesso real exige RUN_LIVE_TESTS=1")
def test_viacep_e_previsao_reais():
    import clima
    dados, nome = clima.clima_do_pedido({"cep": "01001-000"})
    assert nome == "São Paulo, SP"
    assert isinstance(dados["agora"]["temperatura"], (int, float))
    assert len(dados["dias"]) == 3
    assert len(dados["historico"]) == len(dados["previsao_7_dias"]) == 7
    assert dados["historico"][-1]["data"] < dados["previsao_7_dias"][0]["data"]


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("RUN_LIVE_TESTS") != "1", reason="Acesso real exige RUN_LIVE_TESTS=1")
def test_campinas_e_coordenadas_reais():
    import clima
    por_cidade, nome = clima.clima_do_pedido({"cidade": "Campinas, SP"})
    assert nome == "Campinas, SP"
    por_cep, nome_cep = clima.clima_do_pedido({"cep": "13010-000"})
    assert nome_cep == nome
    por_posicao, _ = clima.clima_do_pedido({"lat": por_cidade["lat"], "lon": por_cidade["lon"]})
    assert por_cidade["historico"] == por_cep["historico"] == por_posicao["historico"]
