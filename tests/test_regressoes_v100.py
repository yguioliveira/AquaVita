from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from threading import Event
from zoneinfo import ZoneInfo

from google.genai.errors import ClientError, ServerError
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
import pytest
import requests
from werkzeug.test import Client
from werkzeug.wrappers import Response

import clima
from aquavita.servicos import gemini
from test_validacao_final import arquivo_foto, resultado_duvida


@pytest.fixture
def clima_isolado(monkeypatch):
    for nome in ("_cache", "_bloqueados", "_cotas", "_em_consulta"):
        monkeypatch.setattr(clima, nome, {})
    monkeypatch.setattr(clima, "_geocodificacao_pausa", 0)
    monkeypatch.delenv("AQUAVITA_CLIMA_PRIMARIO", raising=False)


def resposta_http(status, corpo, retry_after=None):
    resposta = requests.Response()
    resposta.status_code = status
    resposta.headers["Content-Type"] = "application/json"
    if retry_after:
        resposta.headers["Retry-After"] = retry_after
    resposta._content = json.dumps(corpo).encode()
    return resposta


def timeline(*, excluir=(), campos=True):
    agora = datetime.now(ZoneInfo("America/Sao_Paulo"))
    dias = [{"datetime": (agora.date() + timedelta(days=i)).isoformat(),
             "tempmin": 18, "tempmax": 26, "precip": None, "icon": "rain"}
            for i in range(-7, 7) if i not in excluir]
    return {"timezone": str(agora.tzinfo), "queryCost": 9,
            "days": dias if campos else [{}],
            "currentConditions": {"datetimeEpoch": int(agora.timestamp()), "temp": 23}}


def test_http_429_visual_retry_after_e_cota(monkeypatch, caplog, clima_isolado):
    monkeypatch.setenv("VISUAL_CROSSING_API_KEY", "credencial-fixture")
    chamadas = []
    limite = datetime.now(timezone.utc) + timedelta(minutes=30)

    def http(url, *, params, timeout):
        chamadas.append(url)
        if url == clima.URL_PREVISAO:
            return resposta_http(429, {}, limite.strftime("%a, %d %b %Y %H:%M:%S GMT"))
        assert params["unitGroup"] == "metric" and params["include"] == "days,current"
        assert "-22.9,-47.1" in url and "datetimeEpoch" in params["elements"]
        return resposta_http(200, timeline())

    monkeypatch.setattr(clima.requests, "get", http)
    with caplog.at_level("INFO"):
        dados = clima.buscar_clima(-22.92, -47.13)
    assert len(chamadas) == 2
    assert dados["fonte"] == clima.FONTE_VISUAL and dados["agora"]["temperatura"] == 23
    assert len(dados["dias"]) == 3 and len(dados["historico"]) == len(dados["previsao_7_dias"]) == 7
    assert dados["dias"][0]["chuva_mm"] is None
    assert clima._cotas["visual_crossing"][1] == 9
    assert clima._bloqueados["open_meteo"] - clima.time.monotonic() > 1700
    assert "credencial-fixture" not in caplog.text


def test_cache_contingencia_omite_agora_expira_e_registra_chave_ausente(monkeypatch, caplog, clima_isolado):
    monkeypatch.setenv("VISUAL_CROSSING_API_KEY", "fixture")
    monkeypatch.setenv("AQUAVITA_CLIMA_PRIMARIO", "visual_crossing")
    respostas = iter([resposta_http(200, timeline()), resposta_http(503, {}), resposta_http(503, {})])
    monkeypatch.setattr(clima.requests, "get", lambda *a, **kw: next(respostas))
    atual = clima.buscar_clima(-22.9, -47.1)
    assert clima.buscar_clima(-22.9, -47.1) is atual
    chave = (-22.9, -47.1)
    clima._cache[chave] = (clima.time.monotonic() - 1900, atual)
    contingencia = clima.buscar_clima(*chave)
    assert contingencia["desatualizado"] and not (contingencia["agora"] or contingencia["alertas"])
    assert contingencia["consultado_em"] == atual["consultado_em"]
    clima._cache[chave] = (clima.time.monotonic() - 7201, atual)
    monkeypatch.delenv("VISUAL_CROSSING_API_KEY")
    with caplog.at_level("INFO"), pytest.raises(clima.FalhaClima):
        clima.buscar_clima(*chave)
    assert "motivo=sem_chave" in caplog.text


def test_janela_parcial_respeita_datas_e_nao_inventa_medidas(monkeypatch, clima_isolado):
    from cultivo_v151 import janela_clima

    monkeypatch.setenv("AQUAVITA_CLIMA_PRIMARIO", "visual_crossing")
    monkeypatch.setenv("VISUAL_CROSSING_API_KEY", "fixture")
    respostas = iter([resposta_http(200, timeline(excluir=(-1, 1))), resposta_http(200, {"daily": {}})])
    monkeypatch.setattr(clima.requests, "get", lambda *a, **kw: next(respostas))
    dados = clima.buscar_clima(-22.9, -47.1)
    assert dados["cobertura_incompleta"]
    janela = janela_clima("Qual a previsão de chuva amanhã?", clima.para_cultivo(dados, "Campinas, SP"))
    assert janela["incompleta"] and janela["dias"] == []
    assert dados["dias"][0]["chuva_mm"] is None


def test_vis_crossing_malformada_falha_de_forma_controlada(monkeypatch, clima_isolado):
    monkeypatch.setenv("VISUAL_CROSSING_API_KEY", "fixture")
    respostas = iter([resposta_http(200, {"daily": []}), resposta_http(200, timeline(campos=False))])
    monkeypatch.setattr(clima.requests, "get", lambda *a, **kw: next(respostas))
    with pytest.raises(clima.FalhaClima) as erro:
        clima.buscar_clima(-22.9, -47.1)
    assert erro.value.categoria == "estrutura_previsao"


def test_consultas_iguais_compartilham_chamada_e_outra_posicao_progride(monkeypatch, clima_isolado):
    iniciou, liberar = Event(), Event()
    chamadas = []

    def provedor(chave):
        chamadas.append(chave)
        if chave == (-22.9, -47.1):
            iniciou.set()
            assert liberar.wait(timeout=3)
        return clima._formatar({"timezone": "America/Sao_Paulo", "daily": {
            "time": [datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()],
            "temperature_2m_min": [15],
        }}, hoje=datetime.now(ZoneInfo("America/Sao_Paulo")).date())

    monkeypatch.setattr(clima, "_open_meteo", provedor)
    with ThreadPoolExecutor(max_workers=3) as executor:
        primeira = executor.submit(clima.buscar_clima, -22.9, -47.1)
        assert iniciou.wait(timeout=3)
        repetida = executor.submit(clima.buscar_clima, -22.91, -47.09)
        outra = executor.submit(clima.buscar_clima, -23, -47.1)
        assert outra.result(timeout=2)["dias"]
        liberar.set()
        assert primeira.result(timeout=2) == repetida.result(timeout=2)
    assert sorted(chamadas) == [(-23, -47.1), (-22.9, -47.1)]


def test_cadastro_ibge_preserva_homonimos_e_resolve_cep_sem_geocoder(monkeypatch, clima_isolado):
    chamadas = []

    def provedor(url, _):
        chamadas.append(url)
        if url == clima.URL_CIDADE:
            raise clima.FalhaClima("geocodificacao", "timeout_conexao")
        return {"localidade": "Campinas", "uf": "SP", "logradouro": "Dado a ignorar"}

    monkeypatch.setattr(clima, "_get", provedor)
    with pytest.raises(clima.LocalAmbiguo) as erro:
        clima.buscar_cidade("Bom Jesus")
    assert {opcao["uf"] for opcao in erro.value.opcoes} >= {"PI", "RS"}
    assert clima.buscar_cep("13010-000") == (-22.9, -47.1, "Campinas, SP")
    assert sum(url == clima.URL_CIDADE for url in chamadas) == 1


class ModeloComTools(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, **kwargs):
        resposta = self.responses[self.i]
        if isinstance(resposta, AIMessage) and resposta.content == "simular-503":
            raise ServerError(503, {"error": {"status": "UNAVAILABLE"}})
        if isinstance(resposta, AIMessage) and resposta.content == "simular-429":
            raise ClientError(429, {"error": {"status": "RESOURCE_EXHAUSTED", "details": [
                {"violations": [{"quotaId": "GenerateRequestsPerDayPerProject"}]}]}})
        return super()._generate(messages, **kwargs)


@pytest.mark.parametrize("motivo,estado,tentativas,chamadas", [
    ("sucesso", "respondido", 3, 2),
    ("todos", "ia_indisponivel", 3, 1),
    ("compartilhada", "limite_ia", 2, 1),
    ("referencia", "sem_cobertura", 3, 2),
])
def test_fallback_react_preserva_evidencias_metricas_e_cotas(monkeypatch, motivo, estado, tentativas, chamadas):
    import cultivo_v151 as motor

    monkeypatch.setattr(gemini, "_pausas", {})
    doc = motor.INDICES_RAG["geral"]["chunks"][0]
    uso = {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}
    tool = AIMessage(content="", usage_metadata=uso, tool_calls=[
        {"name": "consultar_rag", "args": {"consulta": "vasos para cultivo"}, "id": "rag-1"}])
    falha = AIMessage(content="simular-429" if motivo == "compartilhada" else "simular-503")
    monkeypatch.setattr(motor, "llm", ModeloComTools(responses=[tool, falha]))
    monkeypatch.setattr(motor, "_chave_llm", "fixture")
    monkeypatch.setattr(motor, "MODELOS_FALLBACK", ("modelo-alternativo",))
    cid = "id-invalido" if motivo == "referencia" else doc["id"]
    resposta = AIMessage(content=f"Consulte a publicação [FONTE: {cid}].", usage_metadata=uso)
    alternativa = ModeloComTools(responses=[falha if motivo == "todos" else resposta])
    monkeypatch.setattr(motor, "_modelo_alternativo", lambda _: alternativa)

    class Embeddings:
        def embed_query(self, *_args, **_kwargs):
            return motor.INDICES_RAG["geral"]["embeddings"][0].copy()

    monkeypatch.setattr(motor, "embeddings_langchain", Embeddings())
    resultado = motor.AgenteCultivoTools().responder_json({"pergunta": "Como escolher o vaso para morangos?"})
    assert resultado["status"] == estado
    metricas = resultado["metricas"]
    assert (metricas["tentativas_llm"], metricas["chamadas_llm"]) == (tentativas, chamadas)
    assert metricas["chamadas_embedding"] == 1 and metricas["tokens_entrada"] == 4 * chamadas
    assert bool(resultado["fontes"]) is (motivo == "sucesso")
    if motivo == "compartilhada":
        assert gemini.bloqueado("modelo-alternativo") == "cota"


def test_explica_foto_com_trechos_reais_sem_reexecutar_modelos(servidor, monkeypatch):
    cliente, app = servidor
    base = app.rag_heatmap.BaseDoencas(app.PASTA_BASE_DOENCAS)
    monkeypatch.setattr(app, "BASE_DOENCAS", base)
    monkeypatch.setattr(app, "HIPOTESES_MOTIVO", None)
    monkeypatch.setattr(app.analise_folha, "analisar", lambda *a, **kw: dict(
        resultado_duvida(), classe="folha_ruim", observacao="5 quadrado(s) com sinal de doença", pedir_nova_foto=False))
    monkeypatch.setattr(app.segunda_opiniao, "ligado", lambda: True)
    monkeypatch.setattr(app.segunda_opiniao, "opinar", lambda _: {
        "classe": "folha_ruim", "e_morango": "sim", "sinais": ["manchas púrpuras", "manchas pardas"],
    })
    conversa = "validacao-visual-v100"
    analise = cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg"), "conversa": conversa}).json
    rotulos = [h["doenca_ou_fator"] for h in analise["hipoteses"]["top3"]]
    assert len(rotulos) == 3
    for modulo, metodo in ((app.analise_folha, "analisar"), (app.segunda_opiniao, "opinar"),
                           (app.cultivo_agente, "responder_para_app")):
        monkeypatch.setattr(modulo, metodo, lambda *_a, **_kw: pytest.fail("Reexecutou um modelo"))
    pedido = {"conversa": conversa, "analise_id": analise["analise_id"],
              "texto": "Quais alterações você identificou nessa folha e por que essas três doenças foram sugeridas?"}
    explicacao = cliente.post("/perguntar", json=pedido).json
    assert explicacao["status"] == "hipoteses_visuais"
    assert len(explicacao["fontes"]) == 3
    assert all(rotulo in explicacao["resposta"] for rotulo in rotulos)
    assert "5 quadrado" in explicacao["resposta"] and "avaliação agronômica" in explicacao["resposta"]
    chave = next(iter(app.VISUAIS))
    criado, resumo = app.VISUAIS[chave]
    resumo["ids_hipoteses"] = ("fonte-inexistente", resumo["ids_hipoteses"][0])
    parcial = cliente.post("/perguntar", json=pedido).json
    assert len(parcial["fontes"]) == 1 and "evidência documental suficiente" in parcial["resposta"]
    resumo["observacoes"] = ["Imagem sem sinal específico"]
    sem_evidencia = cliente.post("/perguntar", json=pedido).json
    assert not sem_evidencia["fontes"] and "Imagem sem sinal específico" in sem_evidencia["resposta"]
    assert app.app.test_client().post("/perguntar", json=pedido).json["status"] == "sem_analise"
    assert cliente.post("/perguntar", json={**pedido, "conversa": "outra-conversa-v100"}).json["status"] == "sem_analise"
    monkeypatch.setattr(app, "_agora", lambda: criado + app.VALIDADE_CASO_FOTO + 1)
    app.limpar_expirados()
    assert cliente.post("/perguntar", json=pedido).json["status"] == "sem_analise"


def test_porta_em_preparacao_e_falha_terminal():
    from servidor import EntradaWSGI

    entrada = EntradaWSGI()
    cliente = Client(entrada, Response)
    chamada = lambda _e, iniciar: (iniciar("200 OK", []), [b"ok"])[1]
    assert cliente.get("/prontidao").json == {"ok": False, "estado": "inicializando"}
    assert cliente.post("/analisar").status_code == 503
    assert entrada.falhar("inicio_expirado")
    assert not entrada.publicar(chamada)
    assert cliente.get("/prontidao").json["estado"] == "inicio_expirado"
    entrada_nova = EntradaWSGI()
    assert entrada_nova.publicar(chamada)
    assert Client(entrada_nova, Response).get("/prontidao").status_code == 200


@pytest.mark.parametrize("codigo,motivo,alternar", [(404, "modelo", True), (401, "credenciais", False),
                                                   (403, "credenciais", False), (400, "requisicao", False)])
def test_gemini_classifica_modelo_inexistente_e_erros_permanentes(monkeypatch, codigo, motivo, alternar):
    monkeypatch.setattr(gemini, "_pausas", {})
    assert gemini.classificar(ClientError(codigo, {}), "modelo-teste") == (motivo, alternar)
    assert gemini.classificar(TimeoutError(), "modelo-teste") == ("temporario", True)


def test_gemini_visual_alterna_um_modelo_e_mantem_multimodal(monkeypatch):
    from types import SimpleNamespace
    from google.genai import types
    from PIL import Image
    import segunda_opiniao as visual

    monkeypatch.setattr(gemini, "_pausas", {})
    chamadas = []

    def gerar(*, model, contents, config):
        chamadas.append(model)
        assert contents[0].inline_data.mime_type == "image/jpeg"
        assert config.http_options.retry_options.attempts == 1
        if len(chamadas) == 1:
            raise ServerError(503, {})
        return SimpleNamespace(text=json.dumps({
            "e_folha_de_morango": "sim", "resposta": "doente", "sinais": ["manchas_pardas"],
        }))

    monkeypatch.setattr(visual, "_cliente", SimpleNamespace(models=SimpleNamespace(generate_content=gerar)))
    monkeypatch.setattr(visual, "_tipos", types)
    with Image.new("RGB", (8, 8), "green") as foto:
        resultado = visual.opinar(foto)
    assert chamadas == list(visual.MODELOS[:2])
    assert resultado["modelo"] == chamadas[1] and resultado["classe"] == "folha_ruim"


def test_local_confirmado_continua_disponivel_quando_previsao_falha(servidor, monkeypatch, clima_isolado):
    cliente, app = servidor
    monkeypatch.setattr(clima, "buscar_cidade", lambda *_: (-22.9, -47.1, "Campinas, SP"))

    def falhar(*_):
        raise clima.FalhaClima("previsao", "provedores_indisponiveis")

    monkeypatch.setattr(clima, "buscar_clima", falhar)
    r = cliente.post("/clima", json={"cidade": "Campinas, SP"})
    assert r.status_code == 502 and r.json["local"] == "Campinas, SP"
    assert "agora" not in r.json and "dias" not in r.json
    monkeypatch.setattr(app, "AGENTE", object())
    def responder(_, texto, **dados):
        assert dados["clima_indisponivel"] and dados["dados_clima"] is None
        return {"pronto": True, "status": "respondido", "resposta": "Consulte a referência de drenagem."}
    monkeypatch.setattr(app.cultivo_agente, "responder_para_app", responder)
    r = cliente.post("/perguntar", json={"texto": "Como melhorar a drenagem do morango se chover amanhã?",
                                       "local": {"lat": -22.9, "lon": -47.1, "nome": "Campinas, SP"}})
    assert r.json["status"] == "respondido"
    foto = cliente.post("/analisar", data={"foto": (arquivo_foto(), "folha.jpg"),
                                          "local": json.dumps({"lat": -22.9, "lon": -47.1})})
    assert foto.status_code == 200
