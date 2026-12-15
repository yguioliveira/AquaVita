import logging
import socket

import pytest
import requests

from test_validacao_final import arquivo_foto, resultado_duvida


@pytest.mark.parametrize("pergunta,esperado", [
    ("Minha plantação se chama Aurora, cultivo morangos em substrato e utilizo irrigação por gotejamento. "
     "Considere essas informações nas próximas orientações.", False),
    ("Qual a temperatura ideal de cultivo do morango?", False),
    ("Como ajustar o gotejamento dos morangos em substrato?", False),
    ("Como a chuva afeta morangos em geral?", False),
    ("Como ajustar a irrigação hoje e nos próximos seis dias?", True),
    ("Vai chover amanhã?", True),
    ("Clima em Campinas", True),
    ("Como foi a chuva na última semana?", True),
])
def test_intencao_meteorologica(pergunta, esperado):
    from cultivo_v151 import requer_clima
    assert requer_clima(pergunta) is esperado


def test_declaracao_do_produtor_e_recuperacao_sem_implantar_clima(servidor, monkeypatch):
    import cultivo_v151
    cliente, app = servidor
    monkeypatch.setattr(app, "AGENTE", cultivo_v151.AgenteCultivoTools())
    monkeypatch.setattr(app, "clima_seguro", lambda *_: pytest.fail("Chamou clima sem pedido"))
    dados = {"conversa": "teste-cenario-render", "local": {"cidade": "Campinas, SP"}}
    declaracao = ("Minha plantação se chama Aurora, cultivo morangos em substrato e utilizo irrigação por gotejamento. "
                  "Considere essas informações nas próximas orientações.")
    r = cliente.post("/perguntar", json={**dados, "texto": declaracao})
    assert r.json["status"] == "respondido" and "considerar" in r.json["resposta"]
    pergunta = "Qual é o nome da minha plantação, o sistema de cultivo e que irrigação informei?"
    lembranca = cliente.post("/perguntar", json={**dados, "texto": pergunta}).json["resposta"]
    assert all(termo in lembranca for termo in ("Aurora", "substrato", "gotejamento"))
    assert "semi-hidropônico" not in lembranca
    assert cliente.post("/perguntar", json={"texto": "Vai chover amanhã?"}).json["status"] == "precisa_localizacao"


def test_homonimos_selecao_e_descarta_candidato_invalido(servidor, monkeypatch):
    cliente, app = servidor
    sp = {"name": "Campinas", "admin1": "São Paulo", "country_code": "BR", "latitude": -22.91,
          "longitude": -47.05, "feature_code": "PPLA2", "population": 1_000_000}
    minas = {**sp, "admin1": "Minas Gerais", "latitude": -15.16, "longitude": -45.6, "population": 5000}
    monkeypatch.setattr(app.clima, "_get", lambda *_: {"results": [None, {**sp, "latitude": 111}, sp, minas]})
    consulta = cliente.post("/clima", json={"cidade": "Campinas"})
    assert consulta.status_code == 409
    assert consulta.json["opcoes"] == [
        {"municipio": "Campinas", "uf": "SP", "lat": -22.9, "lon": -47.0},
        {"municipio": "Campinas", "uf": "MG", "lat": -15.2, "lon": -45.6},
    ]
    segunda = consulta.json["opcoes"][1]
    chamadas = []
    monkeypatch.setattr(app.clima, "buscar_clima", lambda *coord: chamadas.append(coord) or {"agora": {}, "dias": []})
    r = cliente.post("/clima", json={"lat": segunda["lat"], "lon": segunda["lon"], "nome": "Campinas, MG"})
    assert r.json["local"] == "Campinas, MG" and chamadas == [(-15.2, -45.6)]


def http(status, corpo=b'{}', tipo="application/json", retry_after=None):
    r = requests.Response()
    r.status_code, r._content = status, corpo
    r.url = "https://api.open-meteo.com/v1/forecast?dados=privado"
    r.headers["Content-Type"] = tipo
    if retry_after:
        r.headers["Retry-After"] = retry_after
    return r


@pytest.mark.parametrize("respostas,categoria,status,total", [
    ([http(400, b'{"reason":"diagnostico privado"}')], "http", 400, 1),
    ([http(429, retry_after="90")], "http", 429, 1),
    ([http(502), http(503), http(200, b'{"daily":{}}')], None, None, 3),
    ([http(200, b"<!DOCTYPE html>", "text/html")], "tipo_resposta", 200, 1),
    ([http(200, b"")], "json_invalido", 200, 1),
    ([requests.ConnectionError(socket.gaierror("host privado"))] * 3, "dns", None, 3),
    ([requests.ReadTimeout("leitura privada")] * 3, "timeout_leitura", None, 3),
    ([requests.exceptions.SSLError("certificado privado")], "tls", None, 1),
])
def test_telemetria_e_retry_open_meteo(monkeypatch, caplog, respostas, categoria, status, total):
    import clima
    from aquavita.servicos.clima import _get_com_retry
    chamadas = []
    def confirmar(url, *, params, timeout):
        chamadas.append((url, params, timeout))
        resposta = respostas[len(chamadas) - 1]
        if isinstance(resposta, BaseException):
            raise resposta
        return resposta
    monkeypatch.setattr(clima, "_get_com_retry", lambda *a, **kw: _get_com_retry(*a, **kw,
                         http_get=confirmar, sleep_fn=lambda _: None))
    with caplog.at_level(logging.INFO, logger="clima"):
        if categoria is None:
            assert clima._get(clima.URL_PREVISAO, {"latitude": -22.9}) == {"daily": {}}
        else:
            with pytest.raises(clima.FalhaClima) as erro:
                clima._get(clima.URL_PREVISAO, {"latitude": -22.9})
            assert (erro.value.categoria, erro.value.http_status) == (categoria, status)
    assert len(chamadas) == total
    assert "host=api.open-meteo.com" in caplog.text
    assert "privad" not in caplog.text and "-22.9" not in caplog.text


@pytest.mark.parametrize("especie", ["nao", "incerto", None])
def test_modo_publico_nao_expoe_hipoteses_sem_especie(servidor, monkeypatch, especie):
    cliente, app = servidor
    resultado = resultado_duvida()
    resultado.update(classe="folha_ruim", pedir_nova_foto=False, _evidencia={"sinal": "teste"})
    monkeypatch.setattr(app, "EXIGIR_ESPECIE", True)
    monkeypatch.setattr(app.analise_folha, "analisar", lambda *a, **k: dict(resultado))
    monkeypatch.setattr(app.segunda_opiniao, "ligado", lambda: especie is not None)
    monkeypatch.setattr(app.segunda_opiniao, "opinar", lambda _: {"e_morango": especie, "classe": "incerto",
                                                                "motivo": "espécie fora de escopo (fixture)"})
    monkeypatch.setattr(app, "hipoteses_da_folha", lambda _: pytest.fail("Hipótese por espécie não confirmada"))
    r = cliente.post("/analisar", data={"foto": (arquivo_foto(), "outra.jpg")}).json
    assert r["classe"] == "incerto"
    assert r.get("nao_e_folha") or r.get("especie_indeterminada")
    assert "hipoteses" not in r and "relatorio" not in r and not app.VISUAIS


def test_bordas_queimadas_orientam_manejo_sem_remocao(servidor):
    _, app = servidor
    r = resultado_duvida()
    r["classe"] = "folha_ruim"
    r["segunda_opiniao"] = {"motivo": "Bordas queimadas na folha."}
    app.montar_mensagem(r)
    app.orientar_alteracao(r)
    texto = " ".join(r["dicas"]).lower()
    assert ("condutividade" in texto and "drenagem" in texto
            and all(x not in texto for x in ("separe", "retire", "isolamento")))


def test_resize_limitado_preserva_amostras():
    import numpy as np
    import analise_folha as af
    from PIL import Image
    matriz = np.random.default_rng(82).integers(256, size=(520, 545, 3), dtype=np.uint8)
    referencia = af.tf.image.resize(matriz.astype(np.float32), af.TAMANHO, antialias=True).numpy()
    np.testing.assert_allclose(af.preparar(Image.fromarray(matriz)), referencia, rtol=1e-6, atol=1e-4)
