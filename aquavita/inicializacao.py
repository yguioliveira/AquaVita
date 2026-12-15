"""Medições de inicialização sem carregar o backend nem dependências pesadas."""
from contextlib import contextmanager
import logging
import traceback
from time import perf_counter

from aquavita.memoria import ControleMemoria, leitor_linux

LOG = logging.getLogger("aquavita.inicio")
_MEDIDOR = ControleMemoria(leitor_linux())


@contextmanager
def etapa(nome):
    inicio = perf_counter()
    LOG.info("inicio etapa=%s evento=iniciar memoria=%s", nome, _MEDIDOR.medida())
    try:
        yield
    except Exception as erro:
        locais = " > ".join(f"{f.lineno}@{f.name}"
                            for f in traceback.extract_tb(erro.__traceback__)[-6:])
        LOG.error("inicio etapa=%s evento=falha erro=%s pilha=%s segundos=%.3f memoria=%s",
                  nome, type(erro).__name__, locais, perf_counter() - inicio, _MEDIDOR.medida())
        raise
    else:
        LOG.info("inicio etapa=%s evento=concluir segundos=%.3f memoria=%s",
                 nome, perf_counter() - inicio, _MEDIDOR.medida())
