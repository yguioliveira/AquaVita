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
    def rss():
        for linha in _ler(proc / "self/status").splitlines():
            if linha.startswith("VmRSS:"):
                return int(linha.split()[1]) * 1024, None, "rss"
        return None, None, "indisponivel"

    if candidatos:
        limite, arquivo = min(candidatos, key=lambda item: item[0])

        def ler():
            return _numero(arquivo), limite, "cgroup"

        def detalhes():
            total = _numero(arquivo)
            estat = {}
            for linha in _ler(arquivo.parent / "memory.stat").splitlines():
                campos = linha.split()
                if len(campos) == 2 and campos[1].isdecimal():
                    estat[campos[0]] = int(campos[1])
            v2 = arquivo.name == "memory.current"
            chave = "inactive_file" if v2 else "total_inactive_file"
            # Somente cache de arquivo inativo: não descontar anon, slab ou cache ativo.
            cache = min(total, estat.get(chave, 0)) if total is not None else 0
            return {"total": total, "cache_inativo": cache,
                    "anon": estat.get("anon" if v2 else "total_rss"),
                    "arquivo": estat.get("file" if v2 else "total_cache"),
                    "trabalho": total - cache if total is not None else None,
                    "rss": rss()[0], "limite": limite}

        ler.detalhes = detalhes
        return ler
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
        self.pressao_desde = None
        self.livre_desde = None
        self.ultima_limpeza = float("-inf")
        self.inicio = relogio()

    def _medicao(self):
        detalhes = self.leitor.detalhes() if hasattr(self.leitor, "detalhes") else {}
        if detalhes:
            usados, limite, fonte = detalhes["trabalho"], detalhes["limite"], "cgroup"
        else:
            usados, limite, fonte = self.leitor()
        limites = self.limites if not limite else tuple(
            min(config, int(limite * fracao)) for config, fracao in zip(self.limites, (.78, .88, .94)))
        return usados, limites, fonte, detalhes

    def _amostra(self):
        usados, limites, fonte, _ = self._medicao()
        return usados, limites, fonte

    def pronto(self, reserva=14 * MB):
        # Uma operação em curso não torna o serviço indisponível para o health check.
        return not self.drenando and self.cabe(reserva, admissao=True)

    def cabe(self, reserva=0, *, admissao=False):
        if not self.ativo:
            return True
        usados, limites, _ = self._amostra()
        return usados is None or (not admissao or usados < limites[1]) and usados + reserva < limites[2]

    def medida(self):
        if not self.ativo:
            return {}
        usados, _, fonte, detalhes = self._medicao()
        if usados is None:
            return {}
        if detalhes:
            return {f"memoria_{nome}_mb": round(valor / MB, 1)
                    for nome, valor in (("cgroup", detalhes["total"]),
                                        ("trabalho", usados),
                                        ("cache_inativo", detalhes["cache_inativo"]),
                                        ("anon", detalhes.get("anon")),
                                        ("arquivo", detalhes.get("arquivo")),
                                        ("rss", detalhes["rss"]))
                    if valor is not None}
        return {f"memoria_{fonte}_mb": round(usados / MB, 1)}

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
            # Uma operação bem-sucedida também pode armar a recuperação.
            self.armado |= sucesso and self.cabe(0, admissao=True)
        self.verificar()

    def verificar(self):
        if not self.ativo:
            return
        agora = self.relogio()
        usados, limites, fonte, detalhes = self._medicao()
        with self.trava:
            # Uma amostra saudável após a inicialização basta para armar a recuperação.
            # Não depender de o primeiro pedido ser concluído.
            if usados is not None and usados < limites[1]:
                self.armado = True
            limpar = agora - self.ultima_limpeza >= (4 if usados is not None and usados >= limites[1] else 20)
            if limpar:
                self.ultima_limpeza = agora
        if limpar:
            self.limpar()
            if usados is not None and usados >= limites[0]:
                antes = usados
                total_antes = detalhes.get("total", usados)
                liberar_heap()
                usados, limites, fonte, detalhes = self._medicao()
                LOG.info("memoria evento=limpeza fonte=%s antes_bytes=%s depois_bytes=%s "
                         "trabalho_antes_bytes=%s trabalho_depois_bytes=%s cache_inativo_bytes=%s rss_bytes=%s",
                         fonte, total_antes, detalhes.get("total", usados), antes, usados,
                         detalhes.get("cache_inativo"), detalhes.get("rss"))
        if usados is None:
            return
        alerta, elevada, critica = limites
        nivel = "critica" if usados >= critica else "elevada" if usados >= elevada else "alerta" if usados >= alerta else "normal"
        with self.trava:
            if nivel != self.nivel:
                LOG.warning("memoria nivel=%s fonte=%s uso_mb=%.1f limite_critico_mb=%.1f",
                            nivel, fonte, usados / MB, critica / MB)
                self.nivel = nivel
            if usados < elevada:
                self.critico_desde = self.pressao_desde = None
                self.drenando = False
                return
            if self.pressao_desde is None:
                self.pressao_desde = agora
            if nivel == "critica":
                if self.critico_desde is None:
                    self.critico_desde = agora
                duracao = agora - self.critico_desde
                persistente = duracao >= 8
            else:
                self.critico_desde = None
                duracao = agora - self.pressao_desde
                persistente = duracao >= 60 and not self.ocupado
                if not persistente:
                    self.drenando = False
            if not self.reiniciar or not self.armado or agora - self.inicio < 60 or not persistente:
                return
            if not self.drenando:
                LOG.warning("memoria evento=drenagem uso_mb=%.1f operacao_ativa=%s", usados / MB, self.ocupado)
                self.drenando = True
            em_transito = self.livre_desde is not None and agora - self.livre_desde < 2
            if self.solicitada or (em_transito or self.ocupado) and (nivel != "critica" or duracao < 30):
                return
            self.solicitada = True
        LOG.error("memoria evento=recuperacao_controlada uso_mb=%.1f fonte=%s", usados / MB, fonte)
        self.recuperar()

    def iniciar(self):
        if self.ativo:
            usados, limites, fonte, detalhes = self._medicao()
            LOG.info("memoria evento=inicio fonte=%s uso_bytes=%s trabalho_bytes=%s cache_inativo_bytes=%s "
                     "rss_bytes=%s limite_cgroup_bytes=%s limites_bytes=%s reinicio=%s",
                     fonte, detalhes.get("total", usados), usados, detalhes.get("cache_inativo"),
                     detalhes.get("rss"), detalhes.get("limite"), limites, self.reiniciar)
            with self.trava:
                self.armado |= usados is not None and usados < limites[1]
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
