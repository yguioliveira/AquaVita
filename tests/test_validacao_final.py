import io
from datetime import date, timedelta

import pytest
import requests
from PIL import Image, ImageDraw


def arquivo_foto(formato="JPEG", cor="white", tamanho=(320, 310)):
    imagem = Image.new("RGB", tamanho, cor)
    ImageDraw.Draw(imagem).ellipse((30, 20, 290, 295), fill=(45, 135, 45))
    dados = io.BytesIO()
    imagem.save(dados, formato)
    dados.seek(0)
    return dados


@pytest.mark.parametrize("formato,ext", [("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")])
def test_foto_valida_modelo_original_e_mapa(servidor, formato, ext):
    cliente, _ = servidor
    resposta = cliente.post("/analisar", data={"foto": (arquivo_foto(formato), f"teste.{ext}"),
                            "moldura": "1", "moldura_caixa": "[0.05,0.05,0.95,0.95]"})
    assert resposta.status_code == 200
    assert resposta.json["imagens"]["foto_com_mapa"].startswith("data:image/jpeg;base64,")
    assert not resposta.json["folha_conferida"]


def test_inferencia_e_modelo_indisponivel_nao_sao_erro_de_formato(servidor, monkeypatch):
    cliente, app = servidor
    def falhar(*args, **kwargs):
        raise RuntimeError("dado privado")
    monkeypatch.setattr(app.analise_folha, "analisar", falhar)
    resposta = cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg")})
    assert resposta.status_code == 500 and resposta.json["codigo"] == "falha_inferencia"
    assert b"dado privado" not in resposta.data
    monkeypatch.setattr(app, "MODELO", None)
    assert cliente.get("/prontidao").status_code == 503
    assert cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg")}).status_code == 503


def test_validacao_entrada(servidor, monkeypatch):
    cliente, app = servidor
    assert cliente.post("/perguntar", json=["x"]).status_code == 400
    assert cliente.post("/perguntar", json={"texto": 7}).status_code == 400
    assert cliente.post("/clima", json={"lat": 91, "lon": 0}).status_code == 400
    assert cliente.post("/clima", json={"lat": 0}).status_code == 400
    assert cliente.post("/perguntar", data=b"x" * 17000, content_type="application/json").status_code == 413
    assert cliente.post("/perguntar", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    monkeypatch.setattr(app.analise_folha, "MAX_PIXELS", 1000)
    resposta = cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg")})
    assert resposta.status_code == 422 and resposta.json["codigo"] == "foto_invalida"


def resultado_duvida():
    return {"classe": "incerto", "confianca": .9, "observacao": "possível mancha",
            "decidiu": "rede v4.3", "pedir_nova_foto": True, "achou_folha": True, "aviso": "triagem",
            "recorte": {"quadrados": 4, "doentes": 1, "maior_chance_doenca": .9}}


def test_caso_reune_duas_fotos_apenas_do_proprietario(servidor, monkeypatch):
    cliente, app = servidor
    monkeypatch.setattr(app.analise_folha, "analisar", lambda *args, **kwargs: resultado_duvida())
    def enviar(sessao, caso=None):
        data = {"foto": (arquivo_foto(), "teste.jpg")}
        if caso:
            data["caso"] = caso
        return sessao.post("/analisar", data=data).json
    caso = enviar(cliente)["caso"]
    resposta = enviar(app.app.test_client(), caso)
    assert resposta["caso"] != caso and resposta["classe"] == "incerto"
    final = enviar(cliente, caso)
    assert final["fotos_juntas"] == 2 and final["classe"] == "folha_ruim"
    assert cliente.get(final["relatorio"]).status_code == 200


def test_segunda_opiniao_indisponivel_continua_local(servidor, monkeypatch):
    cliente, app = servidor
    monkeypatch.setattr(app.analise_folha, "analisar", lambda *a, **k: resultado_duvida())
    monkeypatch.setattr(app.segunda_opiniao, "ligado", lambda: True)
    monkeypatch.setattr(app.segunda_opiniao, "opinar", lambda imagem: None)
    r = cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg")})
    assert r.status_code == 200 and r.json["segunda_opiniao_indisponivel"]
    assert r.json["pedir_nova_foto"] and not r.json["folha_conferida"]


def test_memoria_literal_da_sessao_sem_gemini(servidor, monkeypatch):
    import cultivo_v151
    cliente, app = servidor
    monkeypatch.setattr(app, "AGENTE", cultivo_v151.AgenteCultivoTools())
    aba = "teste-conversa-01"
    entrada = {"texto": "Meu talhão de morangos se chama Aurora e uso gotejamento.", "conversa": aba}
    assert cliente.post("/perguntar", json=entrada).json["pronto"]
    pergunta = {"texto": "Qual é o nome do meu talhão e qual sistema de irrigação mencionei?", "conversa": aba}
    resposta = cliente.post("/perguntar", json=pergunta).json["resposta"]
    assert "Aurora" in resposta and "gotejamento" in resposta
    assert app.app.test_client().post("/perguntar", json=pergunta).json["status"] == "sem_historico"
    assert cliente.post("/perguntar", json={**pergunta, "conversa": "outra-conversa-01"}).json["status"] == "sem_historico"


def test_contexto_visual_aceita_somente_resultado_do_servidor(servidor, monkeypatch):
    import cultivo_v151
    cliente, app = servidor
    monkeypatch.setattr(app, "AGENTE", cultivo_v151.AgenteCultivoTools())
    monkeypatch.setattr(app.analise_folha, "analisar", lambda *args, **kwargs: resultado_duvida())
    pergunta = {"texto": "O que você observou na última foto?", "conversa": "contexto-visual",
                "analise_visual": {"observacoes": ["conteúdo inventado no cliente"]}}
    assert cliente.post("/perguntar", json=pergunta).json["status"] == "sem_analise"
    cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg"), "conversa": "contexto-visual"})
    r = cliente.post("/perguntar", json=pergunta).json
    assert "possível mancha" in r["resposta"] and "inventado" not in r["resposta"]
    assert app.app.test_client().post("/perguntar", json=pergunta).json["status"] == "sem_analise"


@pytest.mark.parametrize("indice,pergunta", [("geral", "Como escolher o vaso para morangos?"),
                                             ("doencas", "Como investigar oídio na folha de morango?")])
def test_react_executa_rag_real_com_modelo_e_embedding_simulados(monkeypatch, indice, pergunta):
    import cultivo_v151 as agente
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage

    class ModeloComTools(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    doc = agente.INDICES_RAG[indice]["chunks"][0]
    modelo = ModeloComTools(responses=[
        AIMessage(content="", tool_calls=[{"name": "consultar_rag", "args": {"consulta": pergunta}, "id": "tool-rag"}]),
        AIMessage(content=f"Veja a referência [FONTE: {doc['id']}]."),
    ])
    class Embeddings:
        def embed_query(self, tema, **kwargs):
            assert kwargs["output_dimensionality"] == 768
            return agente.INDICES_RAG[indice]["embeddings"][0].copy()

    monkeypatch.setattr(agente, "llm", modelo)
    monkeypatch.setattr(agente, "embeddings_langchain", Embeddings())
    r = agente.AgenteCultivoTools().responder_json({"pergunta": pergunta})
    assert r["status"] == "respondido"
    assert r["fontes"][0]["indice_rag"] == indice
    assert r["metricas"]["chunks_recuperados"] == 5 and r["metricas"]["chamadas_embedding"] == 1


def test_geocodificacao_uf_ambiguo_e_falha_externa(servidor, monkeypatch):
    cliente, app = servidor
    respostas = [
        {"name": "Cidade Teste", "admin1": "São Paulo", "country_code": "BR", "latitude": 1, "longitude": 2},
        {"name": "Cidade Teste", "admin1": "Paraná", "country_code": "BR", "latitude": 3, "longitude": 4},
    ]
    monkeypatch.setattr(app.clima, "_get", lambda *_: {"results": respostas})
    r = cliente.post("/clima", json={"cidade": "Cidade Teste"})
    assert r.status_code == 409 and len(r.json["opcoes"]) == 2
    assert cliente.post("/clima", json={"cidade": "Cidade Teste, RJ"}).status_code == 404
    def falhar(*args, **kwargs):
        raise app.clima.FalhaClima("previsao", "Timeout")
    monkeypatch.setattr(app.clima, "buscar_clima", falhar)
    r = cliente.post("/clima", json={"cidade": "Cidade Teste, SP"})
    assert r.status_code == 502 and r.json["codigo"] == "previsao"


def test_clima_atual_historico_e_dados_ausentes():
    import clima
    hoje = date(2026, 12, 14)
    dias = [(hoje + timedelta(days=i)).isoformat() for i in range(-7, 7)]
    r = clima._formatar({"timezone": "America/Sao_Paulo", "current": {"time": f"{hoje}T12:00"},
                       "daily": {"time": dias, "temperature_2m_min": [20] * 14}})
    assert r["historico"][-1]["data"] == "2026-12-13" and r["previsao_7_dias"][0]["data"] == str(hoje)
    assert r["dias"][0]["chuva_mm"] is None


def test_react_clima_reutiliza_janela_e_mostra_historico(monkeypatch):
    import clima
    import cultivo_agente
    import cultivo_v151 as agente
    from datetime import datetime
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage
    from zoneinfo import ZoneInfo

    class ModeloComTools(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    datas = [(hoje + timedelta(days=i)).isoformat() for i in range(-7, 7)]
    dados = clima._formatar({"timezone": "America/Sao_Paulo", "current": {"time": f"{hoje}T12:00"},
                           "daily": {"time": datas, "precipitation_sum": [0.5] * 14}})
    monkeypatch.setattr(agente, "llm", ModeloComTools(responses=[
        AIMessage(content="", tool_calls=[{"name": "consultar_clima",
            "args": {"localizacao": "Sua região"}, "id": "tool-clima"}]),
        AIMessage(content="Segue o histórico regional."),
    ]))
    engine = agente.AgenteCultivoTools()
    r = cultivo_agente.responder_para_app(engine, "Como foi o clima nos últimos sete dias?", dados_clima=dados)
    assert r["previsao"]["periodo"] == "historico"
    assert len(r["previsao"]["dias"]) == 7 and r["previsao"]["dias"][-1]["data"] < str(hoje)
    assert engine.ultimo_resultado["metricas"]["consultas_http_clima"] == 0


def test_busca_opcional_e_provedor_simulado(servidor, monkeypatch):
    cliente, app = servidor
    r = cliente.post("/agronomos/buscar", json={"cidade": "Campinas, SP"})
    assert r.json["status"] == "nao_configurado" and not r.json["agronomos"]
    assert r.json["busca_externa"].startswith("https://www.google.com/maps/search/")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "valor-de-teste")
    class Resposta:
        def raise_for_status(self):
            pass
        def json(self):
            return {"places": [{"displayName": {"text": "Contato fictício"}, "websiteUri": "javascript:void(0)"}]}
    def consultar(url, **kwargs):
        assert url == app.agronomos.URL_PLACES and not kwargs["allow_redirects"]
        return Resposta()
    monkeypatch.setattr(app.agronomos.requests, "post", consultar)
    r = cliente.post("/agronomos/buscar", json={"cidade": "Campinas, SP"})
    assert r.json["status"] == "ok" and r.json["agronomos"][0]["site"] == ""
    def falhar(*args, **kwargs):
        raise requests.Timeout()
    monkeypatch.setattr(app.agronomos.requests, "post", falhar)
    assert cliente.post("/agronomos/buscar", json={"cidade": "Campinas, SP"}).json["status"] == "indisponivel"


def test_avaliacao_rejeita_dataset_incompleto(tmp_path, monkeypatch):
    import sys
    from mlops.avaliar_fotos import main
    monkeypatch.setattr(sys, "argv", ["avaliar_fotos.py", "--fotos", str(tmp_path)])
    with pytest.raises(SystemExit) as erro:
        main()
    assert erro.value.code == 2
