"""Classificação e pausas de falhas Gemini compartilhadas por cultivo e visão."""
from datetime import datetime, time, timedelta
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

import httpx
import requests

MODELOS_PADRAO = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
_trava = Lock()
_pausas = {}


def modelos_configurados(valor):
    return tuple(dict.fromkeys(m.strip() for m in valor.split(",") if m.strip()))


def bloqueado(modelo):
    with _trava:
        agora = monotonic()
        for chave, (fim, _) in list(_pausas.items()):
            if fim <= agora:
                del _pausas[chave]
        return "cota" if None in _pausas else _pausas.get(modelo, (0, None))[1]


def _pausar(modelo, segundos, motivo):
    with _trava:
        fim = monotonic() + segundos
        if fim > _pausas.get(modelo, (0, ""))[0]:
            _pausas[modelo] = (fim, motivo)


def pausar_cota_compartilhada(segundos=60):
    _pausar(None, max(60, segundos), "cota")


def classificar(erro, modelo):
    """Devolve motivo e autorização para mudar de modelo, sem propagar payloads do provedor."""
    causa = erro
    while causa is not None:
        codigo = getattr(causa, "code", None)
        if codigo == 429:
            detalhes = getattr(causa, "details", {}) or {}
            dados = detalhes.get("error", detalhes) if isinstance(detalhes, dict) else {}
            violacoes, espera = [], 0
            for item in dados.get("details") or []:
                if not isinstance(item, dict):
                    continue
                violacoes.extend(v for v in (item.get("violations") or []) if isinstance(v, dict))
                atraso = str(item.get("retryDelay", ""))
                if atraso.endswith("s"):
                    try:
                        espera = max(espera, float(atraso[:-1]))
                    except ValueError:
                        pass
            headers = getattr(getattr(causa, "response", None), "headers", {}) or {}
            retry_after = headers.get("Retry-After", "")
            if retry_after.isascii() and retry_after.isdecimal():
                espera = max(espera, int(retry_after))
            diaria = any("perday" in v.get("quotaId", "").lower().replace("_", "") for v in violacoes)
            por_modelo = bool(violacoes) and all(
                str((v.get("quotaDimensions") or {}).get("model", "")).removeprefix("models/") == modelo
                and "project" not in str(v.get("quotaMetric", "")).split("/")[-1].lower()
                and ("perproject" not in str(v.get("quotaId", "")).lower()
                     or "permodel" in str(v.get("quotaId", "")).lower())
                for v in violacoes
            )
            if diaria:
                agora = datetime.now(ZoneInfo("America/Los_Angeles"))
                virada = datetime.combine(agora.date() + timedelta(days=1), time.min, agora.tzinfo)
                espera = max(espera, (virada - agora).total_seconds())
            _pausar(modelo if por_modelo else None, max(60, espera), "cota")
            return "cota", por_modelo and not diaria and not espera
        if codigo == 404:
            _pausar(modelo, 600, "modelo")
            return "modelo", True
        if codigo in (408, 500, 502, 503, 504) or isinstance(causa, (TimeoutError, httpx.TimeoutException, requests.Timeout)):
            return "temporario", True
        if codigo in (400, 401, 403):
            return "credenciais" if codigo in (401, 403) else "requisicao", False
        causa = causa.__cause__
    return "inesperado", False
