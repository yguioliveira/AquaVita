"""Ponto de entrada WSGI para Render, Codespaces e execução local."""
import logging
import os
from time import perf_counter

from waitress import serve

from app import app, preparar_app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    inicio = perf_counter()
    preparar_app()
    app.logger.info("inicio etapa=modelo_pronto segundos=%.2f", perf_counter() - inicio)
    serve(app, host=os.getenv("AQUAVITA_HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")),
          threads=4, channel_timeout=120, max_request_body_size=app.config["MAX_CONTENT_LENGTH"],
          max_request_header_size=32 * 1024, connection_limit=64, expose_tracebacks=False)


if __name__ == "__main__":
    main()
