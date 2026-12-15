from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
import clima


@pytest.fixture(autouse=True)
def limpar(monkeypatch):
    monkeypatch.setattr(clima, "_cache", {})
    monkeypatch.setattr(clima, "_bloqueados", {})
    monkeypatch.setenv("VISUAL_CROSSING_API_KEY", "fixture")
    monkeypatch.delenv("AQUAVITA_CLIMA_PRIMARIO", raising=False)


def dados(fonte):
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()
    return {"agora": {}, "dias": [], "fonte": fonte, "fuso_horario": "America/Sao_Paulo",
            "previsao_7_dias": [{"data": hoje}]}


def test_fallback_cache_e_circuito(monkeypatch):
    chamadas = []
    def falha(_):
        chamadas.append("open")
        raise clima.FalhaClima("previsao", "http", 429)
    def alternativa(_):
        chamadas.append("visual")
        return dados(clima.FONTE_VISUAL)
    monkeypatch.setattr(clima, "_open_meteo", falha)
    monkeypatch.setattr(clima, "_visual_crossing", alternativa)
    monkeypatch.setattr(clima, "avaliar_riscos", lambda _: [])
    assert clima.buscar_clima(-22.9, -47.1)["fonte"] == clima.FONTE_VISUAL
    clima.buscar_clima(-22.9, -47.1)
    clima.buscar_clima(-23.0, -47.1)
    assert chamadas == ["open", "visual", "visual"]


def test_visual_normaliza_janela(monkeypatch):
    fuso = "America/Sao_Paulo"
    hoje = datetime.now(ZoneInfo(fuso)).date()
    dias = [{"datetime": (hoje + timedelta(days=i)).isoformat(), "tempmin": 18, "tempmax": 28,
             "humidity": 70, "precip": 2, "precipprob": 60, "icon": "rain"} for i in range(-7,7)]
    class R:
        status_code = 200
        def json(self):
            return {"timezone": fuso, "days": dias, "currentConditions": {"temp": 23, "humidity": 70, "icon": "rain"}}
    monkeypatch.setattr(clima.requests, "get", lambda *a, **kw: R())
    r = clima._visual_crossing((-22.9, -47.1))
    assert len(r["historico"]) == len(r["previsao_7_dias"]) == 7
    assert r["agora"]["temperatura"] == 23 and r["fonte"] == clima.FONTE_VISUAL
