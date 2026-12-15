"""Ponto de entrada WSGI para Render, Codespaces e execução local."""
import faulthandler
import logging
import os
from _thread import interrupt_main
from threading import Lock, Thread, Timer

from aquavita.inicializacao import etapa
from aquavita.memoria import configurar
from configuracao_local import carregar_ambiente

LOG = logging.getLogger("aquavita.inicio")
PRAZO_INICIO = 90
MAX_CORPO = 25 * 1024 * 1024


class EntradaWSGI:
    """Serve a sondagem durante a preparação e publica o backend de uma só vez."""

    def __init__(self):
        self.trava = Lock()
        self.backend = None
        self.estado = "inicializando"

    def falhar(self, motivo):
        with self.trava:
            if self.estado != "inicializando":
                return False
            self.estado = motivo
            return True

    def publicar(self, backend):
        with self.trava:
            if self.estado != "inicializando":
                return False
            self.backend = backend
            self.estado = "pronto"
            return True

    def __call__(self, environ, start_response):
        with self.trava:
            backend, estado = self.backend, self.estado
        if backend is not None:
            return backend(environ, start_response)
        corpo = f'{{"ok":false,"estado":"{estado}"}}\n'.encode("ascii")
        start_response("503 Service Unavailable", [
            ("Content-Type", "application/json"), ("Cache-Control", "no-store"),
            ("Content-Length", str(len(corpo))), ("Retry-After", "5"),
        ])
        return [corpo]


def carregar_backend():
    with etapa("importar_backend"):
        import app
    return app


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with etapa("configuracao"):
        carregar_ambiente()
        render = os.getenv("RENDER") == "true"
        if render:
            for nome, valor in {"TF_ENABLE_ONEDNN_OPTS": "0", "OPENBLAS_NUM_THREADS": "1",
                                "OMP_NUM_THREADS": "1", "TF_NUM_INTRAOP_THREADS": "1",
                                "TF_NUM_INTEROP_THREADS": "1"}.items():
                os.environ.setdefault(nome, valor)
        host = "0.0.0.0" if render else os.getenv("AQUAVITA_HOST", "127.0.0.1")
        porta = int(os.getenv("PORT", "10000" if render else "8000"))
        LOG.info("inicio clima_primario=%s visual_crossing_configurado=%s",
                 "visual_crossing" if os.getenv("AQUAVITA_CLIMA_PRIMARIO") == "visual_crossing" else "open_meteo",
                 bool(os.getenv("VISUAL_CROSSING_API_KEY", "").strip()))
    with etapa("importar_waitress"):
        from waitress import create_server

    entrada = EntradaWSGI()
    limpar = None

    def limpar_expirados():
        if limpar is not None:
            limpar()

    controle = configurar(limpar_expirados, interrupt_main)

    def expirar():
        if entrada.falhar("inicio_expirado"):
            LOG.error("inicio evento=tempo_esgotado prazo_s=%d memoria=%s", PRAZO_INICIO, controle.medida())
            faulthandler.dump_traceback()

    prazo = Timer(PRAZO_INICIO, expirar)
    prazo.daemon = True

    def preparar():
        nonlocal limpar
        try:
            backend = carregar_backend()
            backend.MEMORIA = controle
            with etapa("preparar_backend"):
                backend.preparar_app()
            limpar = backend.limpar_expirados
            controle.iniciar()
            if entrada.publicar(backend.app):
                LOG.info("inicio evento=backend_publicado capacidade=%s memoria=%s", controle.pronto(), controle.medida())
            else:
                controle.stop.set()
        except Exception as erro:
            entrada.falhar("falha_inicio")
            LOG.error("inicio evento=backend_indisponivel erro=%s", type(erro).__name__)
        finally:
            prazo.cancel()

    with etapa("abrir_porta"):
        servidor = create_server(
            entrada, host=host, port=porta, threads=4, channel_timeout=120,
            max_request_body_size=MAX_CORPO, max_request_header_size=32 * 1024,
            connection_limit=32, expose_tracebacks=False, inbuf_overflow=128 * 1024,
            outbuf_overflow=256 * 1024, asyncore_loop_timeout=1,
        )
    LOG.info("inicio evento=porta_aberta host=%s porta=%s", host, porta)
    prazo.start()
    Thread(target=preparar, name="aquavita-inicializacao", daemon=True).start()
    try:
        servidor.run()
    finally:
        prazo.cancel()
        controle.stop.set()
        if controle.solicitada:
            raise SystemExit(75)


if __name__ == "__main__":
    main()
