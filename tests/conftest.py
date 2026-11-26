"""Testes locais não usam chave real nem permitem chamadas externas."""
import socket
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def sem_credenciais_e_rede(monkeypatch, request, tmp_path):
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")

    def impedir(*args, **kwargs):
        raise AssertionError("Teste offline tentou acessar a rede")

    monkeypatch.setattr(socket.socket, "connect", impedir)
    import cultivo_agente
    monkeypatch.setattr(cultivo_agente, "ARQUIVO_CHAVE", tmp_path / "ausente.txt")


@pytest.fixture(scope="session")
def modelo_real():
    import analise_folha
    return analise_folha.carregar_modelo()


@pytest.fixture
def servidor(monkeypatch, modelo_real):
    import app as backend
    monkeypatch.setattr(backend, "MODELO", modelo_real)
    monkeypatch.setattr(backend, "AGENTE", None)
    monkeypatch.setattr(backend, "MOTIVO_SEM_AGENTE", "sem_chave")
    monkeypatch.setattr(backend, "HIPOTESES_MOTIVO", "desligadas para este teste")
    monkeypatch.setattr(backend.segunda_opiniao, "_cliente", None)
    backend.CASOS.clear()
    backend.app.config["TESTING"] = True
    with backend.app.test_client() as client:
        yield client, backend
    backend.CASOS.clear()
