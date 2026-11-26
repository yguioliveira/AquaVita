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
