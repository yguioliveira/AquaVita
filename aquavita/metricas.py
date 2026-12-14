"""Métricas operacionais sem texto, imagens, identificadores ou localização."""
import json
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LOGGER = logging.getLogger("aquavita.metricas")


def configurar_metricas():
    destino = os.getenv("AQUAVITA_ARQUIVO_METRICAS")
    _LOGGER.setLevel(logging.INFO)
    if destino and not _LOGGER.handlers:
        try:
            caminho = Path(destino).expanduser()
            caminho.parent.mkdir(parents=True, exist_ok=True)
            _LOGGER.addHandler(RotatingFileHandler(caminho, maxBytes=1_000_000, backupCount=2, encoding="utf-8"))
        except OSError as erro:
            _LOGGER.warning("metricas etapa=abrir_arquivo erro=%s", type(erro).__name__)


def registrar_metricas(componente, status, metricas):
    dados = {chave: valor for chave, valor in metricas.items() if type(valor) in (int, float)}
    _LOGGER.info("%s", json.dumps({"componente": componente, "status": status, **dados}))
