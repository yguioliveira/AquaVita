"""Contatos comerciais publicados pelo Google Maps e busca externa opcional."""
import os
import re
from threading import Lock
from urllib.parse import urlencode, urlsplit

import requests

URL_PLACES = "https://places.googleapis.com/v1/places:searchText"
CAMPOS = ("places.displayName,places.formattedAddress,places.nationalPhoneNumber,"
          "places.websiteUri,places.businessStatus,places.googleMapsUri")
_TRAVA_BUSCA = Lock()


def formatar_telefone(digitos):
    """'13991234567' -> '(13) 99123-4567'. Aceita com ou sem 55."""
    d = re.sub(r"\D", "", str(digitos or ""))
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return ""


def digitos_nacionais(texto):
    """Só os dígitos com DDD (10 ou 11), sem o 55. '' se não for um telefone brasileiro plausível."""
    d = re.sub(r"\D", "", str(texto or ""))
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) not in (10, 11) or d[0] == "0" or d[1] == "0":
        return ""
    if len(d) == 11 and d[2] != "9":
        return ""
    if len(d) == 10 and d[2] not in "2345":
        return ""
    return d


def _https(valor):
    try:
        url = urlsplit(valor or "")
        if url.scheme == "https" and url.hostname and not url.username and not url.password:
            return valor
    except ValueError:
        pass
    return ""


def buscar(cidade_uf, chave_google=None):
    """Uma busca explícita, com estados distintos para ausência, falha e falta de configuração."""
    busca = f"consultoria agronômica e agrônomo em {cidade_uf}, Brasil"
    resultado = {"agronomos": [], "status": "sem_localizacao",
                 "busca_externa": "https://www.google.com/maps/search/?" +
                 urlencode({"api": 1, "query": busca}) if cidade_uf else ""}
    if not cidade_uf:
        return resultado
    chave = chave_google or os.getenv("GOOGLE_MAPS_API_KEY")
    if not chave:
        return {**resultado, "status": "nao_configurado"}
    if not _TRAVA_BUSCA.acquire(blocking=False):
        return {**resultado, "status": "indisponivel"}
    try:
        resposta = requests.post(URL_PLACES,
            headers={"X-Goog-Api-Key": chave, "X-Goog-FieldMask": CAMPOS},
            json={"textQuery": busca, "regionCode": "BR", "languageCode": "pt-BR", "pageSize": 5},
            timeout=(3, 6), allow_redirects=False)
        resposta.raise_for_status()
        lugares = resposta.json().get("places", [])
        vistos = set()
        for item in lugares[:5]:
            nome = (item.get("displayName") or {}).get("text")
            mapa = _https(item.get("googleMapsUri"))
            endereco = item.get("formattedAddress") or ""
            identidade = (nome, endereco)
            if item.get("businessStatus") not in (None, "OPERATIONAL") or not nome or identidade in vistos:
                continue
            vistos.add(identidade)
            telefone = digitos_nacionais(item.get("nationalPhoneNumber"))
            resultado["agronomos"].append({"nome": nome, "endereco": endereco, "telefone": telefone,
                "telefone_fmt": formatar_telefone(telefone), "site": _https(item.get("websiteUri")),
                "mapa": mapa, "fonte": "Google Maps", "whatsapp": "", "whatsapp_link": "",
                "whatsapp_confirmado": False})
        return {**resultado, "status": "ok" if resultado["agronomos"] else "sem_resultados"}
    except (requests.RequestException, AttributeError, TypeError, ValueError):
        return {**resultado, "status": "indisponivel"}
    finally:
        _TRAVA_BUSCA.release()
