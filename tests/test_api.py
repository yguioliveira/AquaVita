import io
from datetime import datetime

import pytest
from PIL import Image, ImageDraw


def test_saude_e_frontend(servidor):
    client, _ = servidor
    r = client.get("/saude")
    assert r.status_code == 200
    assert r.json["ok"] is True
    assert r.json["modelo_versao"] == "v4.1"
    assert not r.json["cultivo_ligado"]
    assert b"AquaVita" in client.get("/").data
    assert client.get("/fonts.css").status_code == 200


def test_configuracao_nao_e_servida(servidor):
    client, _ = servidor
    assert client.get("/.env").status_code == 404
    assert client.get("/../app.py").status_code == 404


def test_pergunta_vazia_e_sem_chave(servidor):
    client, _ = servidor
    assert not client.post("/perguntar", json={"texto": "  "}).json["pronto"]
    r = client.post("/perguntar", json={"texto": "Como regar o morango?"})
    assert r.status_code == 200
    assert r.json["aviso"]
    assert "desligado" in r.json["resposta"]


@pytest.mark.parametrize("nome,conteudo,codigo", [("x.txt", b"teste", 400), ("x.jpg", b"JPEG corrompido", 422)])
def test_foto_invalida(servidor, nome, conteudo, codigo):
    client, _ = servidor
    r = client.post("/analisar", data={"foto": (io.BytesIO(conteudo), nome)})
    assert r.status_code == codigo
    assert r.json["erro"]


def test_foto_ausente(servidor):
    client, _ = servidor
    assert client.post("/analisar", data={}).status_code == 400


def test_imagem_sintetica_percorre_rede_e_resposta(servidor):
    client, _ = servidor
    im = Image.new("RGB", (320, 320), "white")
    ImageDraw.Draw(im).ellipse((50, 25, 270, 295), fill=(45, 135, 45))
    arquivo = io.BytesIO(); im.save(arquivo, format="PNG"); arquivo.seek(0)
    r = client.post("/analisar", data={"foto": (arquivo, "folha-sintetica-teste.png")})
    assert r.status_code == 200
    assert r.json["classe"] in {"folha_boa", "folha_ruim", "incerto"}
    assert "_evidencia" not in r.json
    assert r.json["titulo"]


def test_clima_resposta_e_falha_controladas(servidor, monkeypatch):
    client, backend = servidor
    # Fixture explícita; não é evidência de consulta real ao Open-Meteo.
    monkeypatch.setattr(backend.clima, "clima_do_pedido", lambda dados: ({"alertas": [], "agora": {"temperatura": 20}}, "Cidade Teste, SP"))
    r = client.post("/clima", json={"cep": "01001000"})
    assert r.json["ok"] and r.json["local"] == "Cidade Teste, SP"
    monkeypatch.setattr(backend.clima, "clima_do_pedido", lambda dados: (None, None))
    assert client.post("/clima", json={"cep": "00000000"}).status_code == 404

    def indisponivel(dados):
        raise TimeoutError("Falha simulada")

    monkeypatch.setattr(backend.clima, "clima_do_pedido", indisponivel)
    assert client.post("/clima", json={"cidade": "Cidade Teste"}).status_code == 502


def test_cep_repassa_somente_cidade( monkeypatch):
    import clima
    chamadas = []
    monkeypatch.setattr(clima, "_get", lambda url, params: {"localidade": "São Paulo", "uf": "SP", "logradouro": "não usar"})
    monkeypatch.setattr(clima, "buscar_cidade", lambda cidade, uf: chamadas.append((cidade, uf)) or (0, 0, "São Paulo, SP"))
    assert clima.buscar_cep("01001-000")[-1] == "São Paulo, SP"
    assert chamadas == [("São Paulo", "SP")]
    assert clima.buscar_cep("123") is None


def test_pdf_real_e_expiracao(servidor):
    client, backend = servidor
    client.get("/")
    with client.session_transaction() as sessao:
        dono = sessao["ident"]
    backend.CASOS["AV-TESTE"] = {
        "id": "AV-TESTE", "criado": datetime(2026, 11, 26, 12), "nome": "Teste sintético",
        "dono": dono, "expira": backend._agora() + 30,
        "local": "", "foto": "fixture.png", "clima_passado": None,
        "resultado": {"modelo_versao": "v4.1", "regra": "v4.3", "confianca": 0.9,
                      "recorte": {"doentes": 2, "quadrados": 3}}, "hipoteses": None,
    }
    r = client.get("/relatorio/AV-TESTE")
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data.startswith(b"%PDF-") and len(r.data) > 10_000
    with backend.app.test_client() as outro:
        assert outro.get("/relatorio/AV-TESTE").status_code == 404
        assert outro.get("/agronomos/AV-TESTE").status_code == 404
    backend.CASOS["AV-TESTE"]["expira"] = backend._agora() - 1
    assert client.get("/relatorio/AV-TESTE").status_code == 404
    assert client.get("/relatorio/inexistente").status_code == 404
