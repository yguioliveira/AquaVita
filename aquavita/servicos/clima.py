"""AquaVita — serviço compartilhado de clima, v1.5.1.

Independente de LangChain / Gemini. Uso pelo backend, Agente de Cultivo e
Agente Visual. Entrada: 'Cidade, UF' (Brasil); saída: dicionário JSON.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import copy
import math
import socket
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests

UF_ESTADOS = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas",
    "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal", "ES": "Espírito Santo",
    "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará",
    "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí",
    "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RS": "Rio Grande do Sul",
    "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina",
    "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins",
}
DIAS_SEMANA_PT = (
    "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
    "sexta-feira", "sábado", "domingo",
)

_tentativas = ContextVar("tentativas_clima", default=None)


@contextmanager
def medir_http_clima():
    eventos = []
    token = _tentativas.set(eventos)
    try:
        yield eventos
    finally:
        _tentativas.reset(token)


def registrar_http_clima(etapa):
    eventos = _tentativas.get()
    if eventos is not None:
        eventos.append(etapa)


class ErroClima(Exception):
    """Erro controlado de validação, geocodificação ou previsão meteorológica."""


def normalizar(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(texto).lower())
                   if not unicodedata.combining(c))


def dia_semana_pt(data_iso: str) -> str:
    return DIAS_SEMANA_PT[date.fromisoformat(data_iso).weekday()]


def identificar_localizacao(localizacao: str) -> tuple[str, str]:
    """Exige 'Cidade, UF'. Não aceita CEP nem nome sem UF."""
    valor = str(localizacao or "").strip()
    if re.fullmatch(r"\d{5}-?\d{3}", valor):
        raise ErroClima("CEP não é aceito nesta versão. Informe cidade e UF (ex.: Campinas, SP).")
    if "," not in valor:
        raise ErroClima("Informe cidade e UF, por exemplo 'Campinas, SP'.")
    cidade, uf = [x.strip() for x in valor.rsplit(",", 1)]
    uf = uf.upper()
    if (not 2 <= len(cidade) <= 100 or uf not in UF_ESTADOS
            or not re.search(r"[A-Za-zÀ-ÿ]", cidade)
            or re.search(r"[\d<>\[\]{}|\\]", cidade)):
        raise ErroClima("Localização inválida. Use 'Cidade, UF' com uma sigla estadual brasileira.")
    return cidade, uf


def calcular_acumulado_previsao(previsao: list[dict]) -> Optional[float]:
    if len(previsao) != 7:
        return None
    valores = []
    for dia in previsao:
        mm = dia.get("precipitacao_mm")
        if isinstance(mm, bool) or not isinstance(mm, (int, float)) or not math.isfinite(mm) or mm < 0:
            return None
        valores.append(float(mm))
    return round(sum(valores), 1)


# Os timeouts são separados: (conexão, leitura). Duas tentativas limitam
# o atraso em caso de instabilidade sem insistir por quase um minuto.
TIMEOUT_HTTP = (3, 6)
MAX_TENTATIVAS_HTTP = 2


def categoria_http(exc):
    if isinstance(exc, requests.exceptions.SSLError):
        return "tls"
    if isinstance(exc, requests.ConnectTimeout):
        return "timeout_conexao"
    if isinstance(exc, requests.ReadTimeout):
        return "timeout_leitura"
    pendentes, vistos = [exc], set()
    while pendentes:
        erro = pendentes.pop()
        if id(erro) in vistos:
            continue
        vistos.add(id(erro))
        if isinstance(erro, socket.gaierror) or type(erro).__name__ == "NameResolutionError":
            return "dns"
        causas = (erro.__cause__, erro.__context__, getattr(erro, "reason", None), *erro.args)
        pendentes.extend(e for e in causas if isinstance(e, BaseException))
    if isinstance(exc, requests.Timeout):
        return "timeout"
    if isinstance(exc, requests.ConnectionError):
        return "conexao"
    return "http" if isinstance(exc, requests.HTTPError) else "transporte"

def _get_com_retry(url: str, *, http_get=None, params=None,
                   timeout=TIMEOUT_HTTP,
                   sleep_fn: Callable[[float], Any] = time.sleep,
                   etapa: str = "http",
                   on_http_attempt: Optional[Callable[[dict], Any]] = None,
                   tentativas=MAX_TENTATIVAS_HTTP):
    """Repetição limitada em falhas temporárias. Telemetria por tentativa real.

    Callback recebe etapa, tentativa, duração, status ou erro, sem dados privados.
    """
    buscar = http_get if http_get is not None else requests.get
    for tentativa in range(1, tentativas + 1):
        inicio = time.perf_counter()
        evento = {"etapa": etapa, "tentativa": tentativa}
        espera = min(0.5 * tentativa, 2)
        try:
            resposta = buscar(url, params=params, timeout=timeout)
            resposta.raise_for_status()
            evento.update({"resultado": "ok", "http_status": getattr(resposta, "status_code", 200)})
            return resposta
        except requests.HTTPError as exc:
            codigo = exc.response.status_code if exc.response is not None else None
            evento.update({"resultado": "erro_http", "http_status": codigo})
            if codigo not in {429, 500, 502, 503, 504} or tentativa == tentativas:
                raise
            retry_after = exc.response.headers.get("Retry-After", "")
            if retry_after:
                if not retry_after.isascii() or not retry_after.isdecimal() or len(retry_after) > 1 or int(retry_after) > 2:
                    raise
                espera = max(espera, int(retry_after))
            elif codigo == 429:
                raise
        except requests.RequestException as exc:
            categoria = categoria_http(exc)
            evento.update({"resultado": "erro_rede", "tipo_erro": categoria})
            if categoria in {"tls", "transporte"} or tentativa == tentativas:
                raise
        finally:
            evento["duracao_ms"] = round((time.perf_counter()-inicio)*1000, 1)
            if on_http_attempt is not None:
                on_http_attempt(evento)
        # Espera curta entre tentativas; não repete todo o agente nem o Gemini.
        sleep_fn(espera)
    raise AssertionError("Fluxo de tentativas inesperado")


def consultar_clima_compartilhado(localizacao: str) -> dict:
    """Usa o mesmo cache, geocodificação e provedores da aplicação e do PDF."""
    import clima
    try:
        dados, nome = clima.clima_do_pedido({"cidade": localizacao})
    except (clima.FalhaClima, clima.LocalAmbiguo, ValueError):
        raise ErroClima("Serviço climático indisponível para esta localização.") from None
    if not dados:
        raise ErroClima("Localização não confirmada.")
    return clima.para_cultivo(dados, nome)


def validar_clima_compartilhado(clima: dict, localizacao: str,
                               agora: Optional[date] = None) -> dict:
    """Valida clima que o backend repassa ao agente; não chama a API.

    Deve ser chamado apenas com dados de fonte confiável do backend.
    Previsões antigas e cidades diferentes são rejeitadas.
    """
    if not isinstance(clima, dict) or clima.get("consultado") is not True:
        raise ErroClima("Clima compartilhado inválido: esperado objeto com consultado=true.")
    tipo = clima.get("tipo_localizacao")
    if clima.get("fonte") not in {"Open-Meteo", "Visual Crossing Weather"} or tipo not in {"cidade_uf", "regiao"}:
        raise ErroClima("Clima compartilhado com fonte ou tipo de localização incompatíveis.")
    if tipo == "cidade_uf":
        cidade, uf = identificar_localizacao(localizacao)
        nome_esperado = f"{cidade}, {UF_ESTADOS[uf]}, Brasil"
    else:
        nome_esperado = localizacao or "Sua região"
    if normalizar(str(clima.get("localizacao", ""))) != normalizar(nome_esperado):
        raise ErroClima("O clima compartilhado não pertence à cidade/UF informada.")
    anteriores, futuros = clima.get("ultimos_7_dias"), clima.get("previsao_7_dias")
    if not isinstance(anteriores, list) or not isinstance(futuros, list) or max(len(anteriores), len(futuros)) > 7:
        raise ErroClima("Clima compartilhado com séries inválidas.")
    try:
        timezone = clima.get("fuso_horario") or "America/Sao_Paulo"
        hoje = agora if agora is not None else datetime.now(ZoneInfo(timezone)).date()
        if clima.get("data_grade", hoje.isoformat()) != hoje.isoformat():
            raise ErroClima("Clima compartilhado de outra data.")
        for serie, direcao in ((anteriores, range(-7, 0)), (futuros, range(0, 7))):
            datas = [date.fromisoformat(r["data"]) for r in serie]
            esperadas = {hoje + timedelta(days=i) for i in direcao}
            if datas != sorted(set(datas)) or not set(datas) <= esperadas:
                raise ErroClima("Clima pré-carregado desatualizado; consulte novamente o serviço meteorológico.")
        if clima.get("desatualizado"):
            consulta = datetime.fromisoformat(clima["consultado_em"])
            if consulta.tzinfo is None or not 0 <= (datetime.now(consulta.tzinfo) - consulta).total_seconds() < 7200:
                raise ErroClima("Cache de contingência expirado.")
        if not (anteriores or futuros or clima.get("condicoes_atuais")):
            raise ErroClima("Clima pré-carregado desatualizado; consulte novamente o serviço meteorológico.")
        for reg in anteriores + futuros:
            if reg.get("dia_semana") != dia_semana_pt(reg["data"]):
                raise ErroClima("Dia da semana incompatível no clima compartilhado.")
        resultado = copy.deepcopy(clima)
        if resultado.get("desatualizado"):
            resultado["condicoes_atuais"] = {}
        resultado["precipitacao_prevista_7_dias_mm"] = calcular_acumulado_previsao(futuros)
        return resultado
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError) as exc:
        raise ErroClima("Dados estruturados do clima compartilhado são inválidos.") from exc
