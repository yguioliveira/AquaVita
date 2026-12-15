"""Admissão de trabalho pesado e recuperação por pressão de memória."""
import gc
import logging
import os
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic

LOG = logging.getLogger(__name__)
MB = 1_000_000


def _ler(path):
    try:
        return path.read_text(encoding="ascii").strip()
    except OSError:
        return ""


def _numero(path):
    valor = _ler(path)
    return int(valor) if valor.isdecimal() else None


def leitor_linux(proc=Path("/proc"), cgroup=Path("/sys/fs/cgroup")):
    """Usa a hierarquia limitada mais restritiva e a sua memória total, incluindo cache."""
    candidatos = []
    for linha in _ler(proc / "self/cgroup").splitlines():
        _, controladores, caminho = linha.split(":", 2)
        if controladores and "memory" not in controladores.split(","):
            continue
        arvore = cgroup / "memory" if controladores else cgroup
        atual, maximo = ("memory.usage_in_bytes", "memory.limit_in_bytes") if controladores else ("memory.current", "memory.max")
        partes = [p for p in caminho.split("/") if p and p not in (".", "..")]
        for n in range(len(partes), -1, -1):
            pasta = arvore.joinpath(*partes[:n])
            limite = _numero(pasta / maximo)
            if limite and limite < 1 << 60 and (pasta / atual).is_file():
                candidatos.append((limite, pasta / atual))
        if controladores:
            limite = _numero(cgroup / maximo)
            if limite and limite < 1 << 60 and (cgroup / atual).is_file():
                candidatos.append((limite, cgroup / atual))
    if candidatos:
        limite, arquivo = min(candidatos, key=lambda item: item[0])
        return lambda: (_numero(arquivo), limite, "cgroup")

    def rss():
        for linha in _ler(proc / "self/status").splitlines():
            if linha.startswith("VmRSS:"):
                return int(linha.split()[1]) * 1024, None, "rss"
        return None, None, "indisponivel"
    return rss


def liberar_heap():
    gc.collect()
    if os.name == "posix":
        import ctypes
        trim = getattr(ctypes.CDLL(None), "malloc_trim", None)
        if trim is not None:
            trim(0)


class ControleMemoria:
    def __init__(self, leitor, limites=(400, 450, 480), *, ativo=True, reiniciar=False,
                 limpar=lambda: None, recuperar=lambda: None, relogio=monotonic):
        if not 0 < limites[0] < limites[1] < limites[2]:
            raise ValueError("Limites de memória devem ser positivos e crescentes.")
        self.ativo, self.reiniciar = ativo, reiniciar
        self.leitor, self.limpar, self.recuperar, self.relogio = leitor, limpar, recuperar, relogio
        self.limites = tuple(mb * MB for mb in limites)
        self.trava, self.stop = Lock(), Event()
        self.ocupado = False
        self.nivel = "normal"
        self.armado = False
        self.drenando = False
        self.solicitada = False
        self.critico_desde = None
        self.livre_desde = None
        self.ultima_limpeza = float("-inf")
        self.inicio = relogio()

    def _amostra(self):
        usados, limite, fonte = self.leitor()
        limites = self.limites if not limite else tuple(
            min(config, int(limite * fracao)) for config, fracao in zip(self.limites, (.78, .88, .94)))
        return usados, limites, fonte

    def cabe(self, reserva=0, *, admissao=False):
        if not self.ativo:
            return True
        usados, limites, _ = self._amostra()
        return usados is None or (not admissao or usados < limites[1]) and usados + reserva < limites[2]

    def medida(self):
        if not self.ativo:
            return {}
        usados, _, fonte = self._amostra()
        return {f"memoria_{fonte}_mb": round(usados / MB, 1)} if usados is not None else {}

    def entrar(self, reserva):
        if not self.ativo:
            return True
        self.verificar()
        with self.trava:
            if self.ocupado or self.drenando or not self.cabe(reserva, admissao=True):
                return False
            self.ocupado = True
            return True

    def sair(self, sucesso):
        if not self.ativo:
            return
        with self.trava:
            self.ocupado = False
            self.livre_desde = self.relogio()
            # Um processo novo precisa terminar uma operação sem pressão crítica antes de poder reiniciar.
            self.armado |= sucesso and self.cabe(0, admissao=True)
        self.verificar()

    def verificar(self):
        if not self.ativo:
            return
        agora = self.relogio()
        usados, limites, fonte = self._amostra()
        with self.trava:
            limpar = agora - self.ultima_limpeza >= (4 if usados is not None and usados >= limites[1] else 20)
            if limpar:
                self.ultima_limpeza = agora
        if limpar:
            self.limpar()
            if usados is not None and usados >= limites[0]:
                antes = usados
                liberar_heap()
                usados, limites, fonte = self._amostra()
                LOG.info("memoria evento=limpeza fonte=%s antes_bytes=%s depois_bytes=%s", fonte, antes, usados)
        if usados is None:
            return
        alerta, elevada, critica = limites
        nivel = "critica" if usados >= critica else "elevada" if usados >= elevada else "alerta" if usados >= alerta else "normal"
        with self.trava:
            if nivel != self.nivel:
                LOG.warning("memoria nivel=%s fonte=%s uso_mb=%.1f limite_critico_mb=%.1f",
                            nivel, fonte, usados / MB, critica / MB)
                self.nivel = nivel
            if nivel != "critica":
                self.critico_desde = None
                self.drenando = False
                return
            if self.critico_desde is None:
                self.critico_desde = agora
            duracao = agora - self.critico_desde
            if not self.reiniciar or not self.armado or agora - self.inicio < 60 or duracao < 8:
                return
            if not self.drenando:
                LOG.warning("memoria evento=drenagem uso_mb=%.1f operacao_ativa=%s", usados / MB, self.ocupado)
                self.drenando = True
            em_transito = self.livre_desde is not None and agora - self.livre_desde < 2
            if self.solicitada or ((self.ocupado or em_transito) and duracao < 30):
                return
            self.solicitada = True
        LOG.error("memoria evento=recuperacao_controlada uso_mb=%.1f fonte=%s", usados / MB, fonte)
        self.recuperar()

    def iniciar(self):
        if self.ativo:
            usados, limites, fonte = self._amostra()
            LOG.info("memoria evento=inicio fonte=%s uso_bytes=%s limites_bytes=%s reinicio=%s",
                     fonte, usados, limites, self.reiniciar)
            Thread(target=self._monitorar, name="aquavita-memoria", daemon=True).start()

    def _monitorar(self):
        while not self.stop.wait(1):
            self.verificar()


def configurar(limpar, recuperar):
    ligado = os.environ.get("AQUAVITA_MEMORIA", "1" if os.environ.get("RENDER") == "true" else "0") == "1"
    reiniciar = ligado and os.environ.get("AQUAVITA_MEM_REINICIAR", "1" if os.environ.get("RENDER") == "true" else "0") == "1"
    limites = tuple(int(os.environ.get(f"AQUAVITA_MEM_{k}_MB", padrao))
                    for k, padrao in (("ALERTA", 400), ("PRESSAO", 450), ("CRITICA", 480)))
    return ControleMemoria(leitor_linux(), limites, ativo=ligado, reiniciar=reiniciar,
                           limpar=limpar, recuperar=recuperar)
