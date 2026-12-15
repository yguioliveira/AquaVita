"""Ensaio local opt-in de reinício Waitress com pressão simulada e HTTP real."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

RAIZ = Path(__file__).resolve().parents[1]


def trabalhador(pressao):
    sys.path.insert(0, str(RAIZ))
    import servidor
    from aquavita.memoria import ControleMemoria
    from cultivo_v151 import AgenteCultivoTools

    backend = servidor.carregar_backend()
    preparar = backend.preparar_app

    def preparar_offline():
        preparar()
        backend.AGENTE = AgenteCultivoTools()

    def configurar(limpar, recuperar):
        return ControleMemoria(lambda: (int(pressao.read_text()), 512_000_000, "simulado"),
                               reiniciar=True, limpar=limpar, recuperar=recuperar,
                               relogio=lambda: time.monotonic() * 15)

    backend.preparar_app = preparar_offline
    servidor.carregar_backend = lambda: backend
    servidor.configurar = configurar
    servidor.main()


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    base = f"http://127.0.0.1:{porta}"
    env = {**os.environ, "PORT": str(porta), "AQUAVITA_HOST": "127.0.0.1", "GEMINI_API_KEY": "",
           "GOOGLE_MAPS_API_KEY": "", "PYTHON_DOTENV_DISABLED": "1", "PYTHONUTF8": "1",
           "RENDER": "false", "AQUAVITA_COOKIE_SEGURO": "0", "AQUAVITA_SECRET_KEY": "fixture-local"}

    def aguardar(processo):
        prazo = time.monotonic() + 30
        while time.monotonic() < prazo and processo.poll() is None:
            try:
                with urlopen(base + "/prontidao", timeout=1) as r:
                    if json.load(r)["ok"]:
                        return
            except (URLError, TimeoutError):
                time.sleep(.2)
        raise AssertionError("O servidor de teste não ficou pronto.")

    def perguntar(texto, cookie=""):
        dados = json.dumps({"texto": texto, "conversa": "teste-recuperacao"}).encode()
        r = Request(base + "/perguntar", data=dados, headers={"Content-Type": "application/json", "Cookie": cookie})
        with urlopen(r, timeout=5) as resposta:
            return json.load(resposta), resposta.headers.get("Set-Cookie", "").split(";", 1)[0]

    def gravar_uso(path, bytes_usados):
        novo = path.with_suffix(".new")
        novo.write_text(str(bytes_usados), encoding="ascii")
        novo.replace(path)

    with tempfile.TemporaryDirectory() as tmp:
        arquivo = Path(tmp) / "pressao"
        processos = []

        def iniciar():
            processo = subprocess.Popen([sys.executable, str(__file__), "--worker", str(arquivo)],
                                        cwd=RAIZ, env=env)
            processos.append(processo)
            aguardar(processo)
            return processo

        try:
            gravar_uso(arquivo, 350_000_000)
            primeiro = iniciar()
            mensagem, cookie = perguntar("Minha plantação se chama Aurora e cultivo em substrato.")
            assert mensagem["status"] == "respondido" and cookie
            pergunta = "Qual é o nome da minha plantação que informei?"
            assert "Aurora" in perguntar(pergunta, cookie)[0]["resposta"]
            gravar_uso(arquivo, 490_000_000)
            assert primeiro.wait(timeout=18) == 75
            gravar_uso(arquivo, 350_000_000)
            iniciar()
            assert perguntar(pergunta, cookie)[0]["status"] == "sem_historico"
            print("Waitress: saída 75, nova prontidão e histórico reiniciado confirmados localmente.")
        finally:
            for processo in processos:
                if processo.poll() is None:
                    processo.terminate()
                processo.wait(timeout=8)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        trabalhador(Path(sys.argv[2]))
    else:
        main()
