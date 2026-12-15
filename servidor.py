"""Ponto de entrada WSGI para Render, Codespaces e execução local."""
import logging
import os
from _thread import interrupt_main
from time import perf_counter

from configuracao_local import carregar_ambiente

carregar_ambiente()
if os.getenv("RENDER") == "true":
    os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("TF_NUM_INTRAOP_THREADS", "1")
    os.environ.setdefault("TF_NUM_INTEROP_THREADS", "1")

from waitress import serve

import app as backend
from aquavita.memoria import configurar


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    inicio = perf_counter()
    controle = configurar(backend.limpar_expirados, interrupt_main)
    backend.MEMORIA = controle
    backend.preparar_app()
    backend.app.logger.info("inicio etapa=modelo_pronto segundos=%.2f", perf_counter() - inicio)
    controle.iniciar()
    try:
        serve(backend.app, host=os.getenv("AQUAVITA_HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")),
              threads=4, channel_timeout=120, max_request_body_size=backend.app.config["MAX_CONTENT_LENGTH"],
              max_request_header_size=32 * 1024, connection_limit=32, expose_tracebacks=False,
              inbuf_overflow=128 * 1024, outbuf_overflow=256 * 1024, asyncore_loop_timeout=1)
    finally:
        controle.stop.set()
        if controle.solicitada:
            raise SystemExit(75)


if __name__ == "__main__":
    main()
