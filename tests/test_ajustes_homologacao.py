import io
from datetime import date, timedelta

import pytest
from PIL import Image

from test_validacao_final import arquivo_foto, resultado_duvida


DECLARACAO = ("Minha plantação se chama Aurora, cultivo morangos em substrato e utilizo irrigação por gotejamento. "
              "Considere essas informações nas próximas orientações.")
RECORDA = "Qual é o nome da minha plantação, qual sistema de cultivo utilizo e como faço a irrigação?"


def test_memoria_composta_e_correcao_de_fatos(servidor, monkeypatch):
    import cultivo_v151 as cv
    cliente, app = servidor
    engine = cv.AgenteCultivoTools()
    monkeypatch.setattr(app, "AGENTE", engine)
    monkeypatch.setattr(cv, "create_agent", lambda **_: pytest.fail("Pergunta factual não precisa de LLM ou RAG."))
    conversa = {"conversa": "fatos-da-plantacao"}
    assert cliente.post("/perguntar", json={**conversa, "texto": DECLARACAO}).json["status"] == "respondido"
    r = cliente.post("/perguntar", json={**conversa, "texto": RECORDA}).json
    assert all(f"{s[0]} — {s[1]}" in r["resposta"] for s in (
        ("Nome da propriedade ou plantação", "Aurora"), ("Sistema de cultivo", "substrato"),
        ("Sistema de irrigação", "gotejamento")))
    assert engine.ultimo_resultado["metricas"]["buscas_rag"] == 0
    cliente.post("/perguntar", json={**conversa, "texto": "Minha plantação agora se chama Lagoa, passei a usar aspersão."})
    r = cliente.post("/perguntar", json={**conversa, "texto": "Você se lembra do que eu falei sobre a minha plantação?"}).json
    assert "Lagoa" in r["resposta"] and "aspersão" in r["resposta"]
    assert all(termo not in r["resposta"] for termo in ("Aurora", "gotejamento", "Cultivar — Lagoa"))
    outro = app.app.test_client().post("/perguntar", json={**conversa, "texto": RECORDA}).json
    assert outro["status"] == "sem_historico"


def test_contexto_tipado_presente_na_busca_tecnica(monkeypatch):
    import cultivo_v151 as cv
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage

    class Fake(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    classe = cv.INDICES_RAG["geral"]
    doc = classe["chunks"][0]
    mock = Fake(responses=[
        AIMessage(content="", tool_calls=[{"name": "consultar_rag", "args": {"consulta": "drenagem do morango"}, "id": "rag"}]),
        AIMessage(content=f"Veja a referência [FONTE: {doc['id']}]."),
    ])
    class Embeddings:
        def embed_query(self, tema, **kwargs):
            assert "substrato, gotejamento" in tema
            assert "Aurora" not in tema
            return classe["embeddings"][0].copy()
    monkeypatch.setattr(cv, "llm", mock)
    monkeypatch.setattr(cv, "embeddings_langchain", Embeddings())
    engine = cv.AgenteCultivoTools()
    engine.responder_json({"pergunta": DECLARACAO}, conversa="fatos")
    from cultivo_agente import responder_para_app
    resposta = responder_para_app(engine, "Como devo melhorar a drenagem do morango?", conversa="fatos")
    assert resposta["pronto"] and "[[1]]" in resposta["resposta"]
    assert "recirculação" in resposta["fontes"][0]["escopo"] and "mesma configuração" in resposta["resposta"]


@pytest.mark.parametrize("pergunta,n,deslocamento,incompleta", [
    ("Previsão para os próximos três dias", 3, 1, False),
    ("Previsão para hoje e os próximos dois dias", 3, 0, False),
    ("Qual a previsão para amanhã?", 1, 1, False),
    ("Previsão para os próximos 14 dias", 6, 1, True),
    ("Histórico de chuva dos últimos três dias", 3, -3, False),
    ("Qual a previsão?", 7, 0, False),
])
def test_horizonte_usado_no_card_e_adapter(pergunta, n, deslocamento, incompleta):
    from cultivo_agente import _resposta_com_clima, _orientacao_climatica
    from cultivo_v151 import janela_clima
    hoje = date(2026, 12, 14)
    def dia(i):
        return {"data": str(hoje + timedelta(days=i)), "temperatura_max_c": 20 + i, "precipitacao_mm": abs(i)}
    clima = {"previsao_7_dias": [dia(i) for i in range(7)], "ultimos_7_dias": [dia(i) for i in range(-7, 0)]}
    texto, previsao = _resposta_com_clima("Dados regionais.", clima, "aviso", pergunta)
    janela = janela_clima(pergunta, clima)
    assert n == len(previsao["dias"]) == len(janela["dias"])
    assert previsao["dias"][0]["data"] == str(hoje + timedelta(days=deslocamento))
    assert incompleta == previsao["cobertura_incompleta"] == ("forneceu" in texto)
    assert "°C" in _orientacao_climatica(previsao["dias"])


@pytest.mark.parametrize("rede,gemini,especie,final,rags", [
    ("folha_boa", "folha_boa", "sim", "folha_boa", 0),
    ("folha_ruim", "folha_ruim", "sim", "folha_ruim", 1),
    ("incerto", "folha_ruim", "sim", "folha_ruim", 1),
    ("incerto", "folha_boa", "sim", "folha_boa", 0),
    ("folha_boa", "folha_ruim", "sim", "incerto", 0),
    ("folha_ruim", "folha_boa", "sim", "folha_ruim", 1),
    ("folha_ruim", "incerto", "nao", "incerto", 0),
    ("folha_ruim", "incerto", "incerto", "incerto", 0),
    ("folha_ruim", None, None, "incerto", 0),
])
def test_ordem_uma_cnn_um_gemini_rag_pela_classe_final(
        servidor, monkeypatch, caplog, rede, gemini, especie, final, rags):
    cliente, app = servidor
    monkeypatch.setattr(app, "HIPOTESES_MOTIVO", None)
    monkeypatch.setattr(app, "BASE_DOENCAS", app.rag_heatmap.BaseDoencas(app.PASTA_BASE_DOENCAS))
    ordem = []
    sinais = ["manchas pardas", "manchas em V", "centro branco", "bordas queimadas", "necrose marginal"]
    def cnn(*args, **kwargs):
        ordem.append("cnn")
        return dict(resultado_duvida(), classe=rede, pedir_nova_foto=rede == "incerto",
                    imagens={"foto_com_mapa": "data:image/jpeg;base64,WA=="})
    def opinar(_):
        ordem.append("gemini")
        return {"classe": gemini, "e_morango": especie, "sinais": sinais} if gemini else None
    recuperar = app.hipoteses_da_folha
    def rag(*args):
        ordem.append("rag")
        return recuperar(*args)
    monkeypatch.setattr(app.analise_folha, "analisar", cnn)
    monkeypatch.setattr(app.segunda_opiniao, "ligado", lambda: True)
    monkeypatch.setattr(app.segunda_opiniao, "opinar", opinar)
    monkeypatch.setattr(app, "hipoteses_da_folha", rag)
    with caplog.at_level("INFO", logger="app"):
        r = cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg")})
    assert r.status_code == 200 and r.json["classe"] == final
    assert ordem == ["cnn", "gemini"] + ["rag"] * rags
    assert caplog.text.index("etapa=cnn") < caplog.text.index("etapa=gradcam") < caplog.text.index("etapa=gemini")
    if rags:
        assert caplog.text.index("etapa=gemini") < caplog.text.index("etapa=rag_especializado")
        assert len(r.json["hipoteses"]["top3"]) == 3
        assert all(x["justificativa"] and x["fonte"] for x in r.json["hipoteses"]["top3"])
    else:
        assert "hipoteses" not in r.json


def test_validacao_cnn_and_cobertura_incompleta(servidor, monkeypatch):
    cliente, app = servidor
    monkeypatch.setattr(app.segunda_opiniao, "ligado", lambda: True)
    monkeypatch.setattr(app.segunda_opiniao, "opinar", lambda _: pytest.fail("Não deve pular CNN."))
    def falhar(*a, **kw):
        raise RuntimeError("simulado")
    monkeypatch.setattr(app.analise_folha, "analisar", falhar)
    assert cliente.post("/analisar", data={"foto": (arquivo_foto(), "erro.jpg")}).status_code == 500
    maior = io.BytesIO()
    Image.new("1", (6000, 6000)).save(maior, format="PNG")
    maior.seek(0)
    assert cliente.post("/analisar", data={"foto": (maior, "grande.png")}).status_code == 422
    base = app.rag_heatmap.BaseDoencas(app.PASTA_BASE_DOENCAS)
    h = app.rag_heatmap.analisar_folha_ruim(None, None, app.PASTA_BASE_DOENCAS, base=base,
                                            sinais_visual=["bordas queimadas (necrose marginal)"])
    assert len(h["top3"]) == 3 and not h["cobertura_insuficiente"]
    assert {x["id"] for x in h["top3"]} >= {"avd_potassio_s01", "avd_salinidade_s01"}
    sem_sinal = app.rag_heatmap.analisar_folha_ruim(None, None, app.PASTA_BASE_DOENCAS, base=base,
                                                    sinais_visual=["furos"])
    assert not sem_sinal["top3"] and sem_sinal["cobertura_insuficiente"] and "hipóteses" in sem_sinal["mensagem"]


def test_selecao_visual_comparacao_e_isolamento(servidor, monkeypatch):
    cliente, app = servidor
    ordem = iter(["marcas nas bordas do folíolo", "manchas pequenas pardas no limbo"])
    def cnn(*args, **kwargs):
        return dict(resultado_duvida(), classe="folha_boa", observacao=next(ordem), pedir_nova_foto=False)
    monkeypatch.setattr(app.analise_folha, "analisar", cnn)
    conversa = "memoria-visual-aj12"
    ids = [cliente.post("/analisar", data={"foto": (arquivo_foto(), "teste.jpg"), "conversa": conversa}).json["analise_id"]
           for _ in range(2)]
    assert ids[0] != ids[1]
    dados = {"texto": "O que você observou nesta foto?", "conversa": conversa, "analise_id": ids[0]}
    assert "marcas nas bordas" in cliente.post("/perguntar", json=dados).json["resposta"]
    assert app.app.test_client().post("/perguntar", json=dados).json["status"] == "sem_analise"
    pergunta = "Essa última folha apresenta os mesmos sintomas da folha anterior?"
    r = cliente.post("/perguntar", json={"texto": pergunta, "conversa": conversa}).json
    assert r["status"] == "comparacao_visual" and all(s in r["resposta"] for s in ("casos distintos", "limbo", "bordas"))
    pendente = "Quais alterações você identificou na última folha que enviei e o que devo observar na minha plantação?"
    monkeypatch.setattr(app, "AGENTE", object())
    def chamar(_, texto, **kwargs):
        assert kwargs["analise_visual"]["observacoes"] == ["manchas pequenas pardas no limbo"]
        return {"resposta": "Consulte os trechos de manejo."}
    monkeypatch.setattr(app.cultivo_agente, "responder_para_app", chamar)
    assert "manchas pequenas" in cliente.post("/perguntar", json={"texto": pendente, "conversa": conversa}).json["resposta"]
