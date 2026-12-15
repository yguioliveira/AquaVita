"""
AquaVita · clima da região do cliente (Open-Meteo).

- Previsão:  https://api.open-meteo.com/v1/forecast      (sem chave)
- Cidade:    https://geocoding-api.open-meteo.com/v1/search
- CEP:       https://viacep.com.br (grátis, sem chave; CEP -> cidade/UF, depois a cidade vira coordenadas)
- Licença dos dados: CC BY 4.0, a fonte precisa ser citada na tela ("Open-Meteo.com").
  A API grátis é para uso NÃO comercial. Uso comercial exige plano pago da Open-Meteo.

Privacidade: a posição é arredondada para 0,1 grau (uns 10 km, nível de cidade) antes de sair do
servidor e não é salva em lugar nenhum. O cache guarda só o clima por posição arredondada, na memória.
As regras de risco são orientações gerais, não diagnóstico.
"""
import math, re, time, threading, os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import logging
import requests
from aquavita.servicos.clima import _get_com_retry, calcular_acumulado_previsao, categoria_http, dia_semana_pt, normalizar

_LOG = logging.getLogger(__name__)

URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
URL_CIDADE = "https://geocoding-api.open-meteo.com/v1/search"
FONTE = {"nome": "Open-Meteo.com", "link": "https://open-meteo.com/", "licenca": "CC BY 4.0"}
CACHE_MIN = 30
CACHE_CONTINGENCIA_MIN = 120
FONTE_VISUAL = {"nome": "Visual Crossing Weather", "link": "https://www.visualcrossing.com/", "licenca": ""}
_cache, _trava = {}, threading.Lock()
_bloqueados = {}
_trava_consulta = threading.Lock()


def limpar_expirados():
    limite = time.monotonic() - CACHE_CONTINGENCIA_MIN * 60
    with _trava:
        for chave in [k for k, (instante, _) in _cache.items() if instante <= limite]:
            del _cache[chave]

DESCRICAO = {0: "céu limpo", 1: "quase limpo", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
             51: "garoa fraca", 53: "garoa", 55: "garoa forte", 56: "garoa gelada", 57: "garoa gelada",
             61: "chuva fraca", 63: "chuva", 65: "chuva forte", 66: "chuva gelada", 67: "chuva gelada",
             71: "neve", 73: "neve", 75: "neve", 77: "neve", 80: "pancadas de chuva", 81: "pancadas de chuva",
             82: "pancadas fortes", 85: "neve", 86: "neve", 95: "trovoada", 96: "trovoada com granizo",
             99: "trovoada com granizo"}
ICONE = {0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️", 45: "🌫️", 48: "🌫️"}


def _icone(cod):
    if cod in ICONE: return ICONE[cod]
    if cod >= 95: return "⛈️"
    if cod >= 71 and cod not in (80, 81, 82): return "❄️"
    return "🌧️"


def _get(url, params):
    etapa = ("geocodificacao" if url == URL_CIDADE else "previsao" if url == URL_PREVISAO else "cep")
    provedor = {"geocodificacao": "geocoding-api.open-meteo.com", "previsao": "api.open-meteo.com",
                "cep": "viacep.com.br"}[etapa]

    def registrar(evento):
        _LOG.info("clima host=%s etapa=%s tentativa=%d resultado=%s http=%s rede=%s ms=%.1f",
                  provedor, etapa, evento["tentativa"], evento["resultado"], evento.get("http_status", "-"),
                  evento.get("tipo_erro", "-"), evento["duracao_ms"])

    try:
        resposta = _get_com_retry(url, params=params, timeout=(3, 5) if etapa == "previsao" else (2, 4),
                                 etapa=etapa, on_http_attempt=registrar,
                                 tentativas=3 if etapa == "previsao" else 2)
    except requests.HTTPError as erro:
        raise FalhaClima(etapa, "http", erro.response.status_code if erro.response is not None else None) from erro
    except requests.RequestException as erro:
        raise FalhaClima(etapa, categoria_http(erro)) from erro
    tipo = resposta.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    if tipo != "application/json" and not tipo.endswith("+json"):
        raise FalhaClima(etapa, "tipo_resposta", resposta.status_code)
    try:
        dados = resposta.json()
    except ValueError as erro:
        raise FalhaClima(etapa, "json_invalido", resposta.status_code) from erro
    if not isinstance(dados, dict) or dados.get("error"):
        raise FalhaClima(etapa, "resposta_invalida", resposta.status_code)
    return dados


class FalhaClima(Exception):
    def __init__(self, etapa, categoria, http_status=None):
        self.etapa = etapa
        self.categoria = categoria
        self.http_status = http_status


class LocalAmbiguo(Exception):
    def __init__(self, opcoes):
        self.opcoes = opcoes


def arredondar(lat, lon):
    if isinstance(lat, bool) or isinstance(lon, bool):
        raise ValueError("posição inválida")
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("posição inválida")
    return round(lat, 1), round(lon, 1)


UF = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará",
      "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
      "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
      "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
      "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
      "SE": "Sergipe", "TO": "Tocantins"}
SIGLA = {v: k for k, v in UF.items()}


def buscar_cidade(nome, uf=None):
    """Busca cidades brasileiras por nome e filtra a UF após a geocodificação."""
    if not isinstance(nome, str):
        raise ValueError("Município inválido.")
    nome = nome.strip()[:100]
    if "," in nome and not uf:
        nome, uf = [x.strip() for x in nome.rsplit(",", 1)]
    uf = (uf or "").strip().upper()
    estado = UF.get(uf, "")
    if len(nome) < 2 or (uf and not estado):
        raise ValueError("Informe o município e uma UF brasileira válida.")
    dados = _get(URL_CIDADE, {"name": nome, "count": 100, "language": "pt", "countryCode": "BR"})
    resultados = dados.get("results") or []
    if not isinstance(resultados, list):
        raise FalhaClima("geocodificacao", "estrutura_resultados", 200)
    res = [r for r in resultados if isinstance(r, dict) and r.get("country_code") == "BR"
           and isinstance(r.get("name"), str) and isinstance(r.get("admin1"), str)
           and r.get("admin1") in SIGLA and normalizar(r.get("name", "")) == normalizar(nome)
           and (not estado or normalizar(r.get("admin1", "")) == normalizar(estado))]
    if not res:
        return None
    # Agrupa variantes de um mesmo município e prioriza sua sede/capital.
    cidades = {}
    def prioridade(item):
        pop = item.get("population")
        return str(item.get("feature_code", "")).startswith(("PPLA", "PPLC")), pop if type(pop) is int else 0

    for r in sorted(res, key=prioridade, reverse=True):
        try:
            lat, lon = arredondar(r["latitude"], r["longitude"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        sigla = SIGLA[r["admin1"]]
        local = f"{r['name']}, {sigla}"
        cidades.setdefault(local, {"municipio": r["name"], "uf": sigla, "lat": lat, "lon": lon})
    if not cidades:
        raise FalhaClima("geocodificacao", "coordenadas_invalidas", 200)
    if len(cidades) > 1:
        raise LocalAmbiguo(list(cidades.values())[:8])
    local, item = next(iter(cidades.items()))
    return item["lat"], item["lon"], local


def buscar_cep(cep):
    """CEP (8 números) -> (lat, lon, 'Cidade, UF'), pelo ViaCEP + geocoding da Open-Meteo. Só a cidade é usada."""
    if not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", str(cep).strip()):
        return None
    cep = str(cep).strip().replace("-", "")
    d = _get(f"https://viacep.com.br/ws/{cep}/json/", {})
    if d.get("erro") or not d.get("localidade"):
        return None
    return buscar_cidade(d["localidade"], d.get("uf"))


def _visual_crossing(chave):
    """Timeline em unidades métricas; não inclui a chave em logs ou respostas."""
    api_key = os.getenv("VISUAL_CROSSING_API_KEY", "").strip()
    if not api_key:
        raise FalhaClima("previsao", "sem_chave")
    hoje = datetime.now(ZoneInfo("UTC")).date()
    url = ("https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"
           f"{chave[0]},{chave[1]}/{hoje-timedelta(days=8)}/{hoje+timedelta(days=7)}")
    try:
        r = requests.get(url, params={"key": api_key, "unitGroup": "metric", "include": "days,current",
                                     "contentType": "json",
                                     "elements": "datetime,temp,tempmin,tempmax,humidity,precip,precipprob,icon"},
                         timeout=(3, 8))
        _LOG.info("clima provedor=visual_crossing http=%s", r.status_code)
        if r.status_code != 200:
            raise FalhaClima("previsao", "http", r.status_code)
        payload = r.json()
        fuso = payload["timezone"]
        atual = datetime.now(ZoneInfo(fuso)).date()
        datas = [(atual + timedelta(days=i)).isoformat() for i in range(-7, 7)]
        linhas = {d["datetime"]: d for d in payload["days"]}
        if any(d not in linhas for d in datas):
            raise FalhaClima("previsao", "janela_incompleta", 200)
        codigos = {"clear-day": 0, "clear-night": 0, "partly-cloudy-day": 2,
                   "partly-cloudy-night": 2, "cloudy": 3, "fog": 45, "rain": 61,
                   "showers-day": 80, "showers-night": 80, "snow": 71,
                   "thunder-rain": 95, "thunder-showers-day": 95, "thunder-showers-night": 95}
        mapa = {"temperature_2m_max": "tempmax", "temperature_2m_min": "tempmin",
                "precipitation_sum": "precip", "precipitation_probability_max": "precipprob",
                "relative_humidity_2m_mean": "humidity"}
        dia = {k: [linhas[d].get(v) for d in datas] for k,v in mapa.items()}
        dia["time"] = datas
        dia["weather_code"] = [codigos.get(linhas[d].get("icon")) for d in datas]
        cc = payload["currentConditions"]
        atual_cond = {"time": atual.isoformat(), "temperature_2m": cc.get("temp"),
             "relative_humidity_2m": cc.get("humidity"), "precipitation": cc.get("precip"),
             "weather_code": codigos.get(cc.get("icon"))}
        resultado = _formatar({"current": atual_cond, "daily": dia, "timezone": fuso})
        resultado["fonte"] = FONTE_VISUAL
        return resultado
    except FalhaClima:
        raise
    except (requests.RequestException, ValueError, KeyError, TypeError, ZoneInfoNotFoundError):
        raise FalhaClima("previsao", "visual_crossing_indisponivel") from None


def _open_meteo(chave):
    d = _get(URL_PREVISAO, {
        "latitude": chave[0], "longitude": chave[1], "timezone": "auto", "forecast_days": 7, "past_days": 7,
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,relative_humidity_2m_mean",
    })
    try:
        clima = _formatar(d)
    except FalhaClima:
        raise
    except (KeyError, IndexError, TypeError, ValueError, ZoneInfoNotFoundError) as erro:
        raise FalhaClima("previsao", "estrutura_previsao", 200) from erro
    clima["fonte"] = FONTE
    return clima


def buscar_clima(lat, lon):
    """Cache compartilhado, fallback e pausa temporária dos provedores."""
    chave = arredondar(lat, lon)
    with _trava_consulta:
        with _trava:
            item = _cache.get(chave)
        agora = time.monotonic()
        if item and agora - item[0] < CACHE_MIN * 60:
            return item[1]
        provedores = [("open_meteo", _open_meteo)]
        if os.getenv("VISUAL_CROSSING_API_KEY", "").strip():
            provedores.append(("visual_crossing", _visual_crossing))
        if os.getenv("AQUAVITA_CLIMA_PRIMARIO") == "visual_crossing":
            provedores.reverse()
        ultima = FalhaClima("previsao", "provedores_indisponiveis")
        for nome, consultar in provedores:
            if _bloqueados.get(nome, 0) > time.monotonic():
                continue
            try:
                clima = consultar(chave)
                clima["alertas"] = avaliar_riscos(clima)
                clima["consultado_em"] = datetime.now(ZoneInfo(clima["fuso_horario"])).isoformat(timespec="seconds")
                clima["desatualizado"] = False
                with _trava:
                    if len(_cache) >= 128:
                        _cache.pop(next(iter(_cache)))
                    _cache[chave] = (time.monotonic(), clima)
                _LOG.info("clima provedor=%s resultado=ok", nome)
                return clima
            except FalhaClima as erro:
                ultima = erro
                _bloqueados[nome] = time.monotonic() + (900 if erro.http_status == 429 else 60)
                _LOG.warning("clima provedor=%s resultado=fallback categoria=%s http=%s", nome, erro.categoria, erro.http_status)
        if item and agora - item[0] <= CACHE_CONTINGENCIA_MIN * 60:
            anterior = item[1]
            hoje = datetime.now(ZoneInfo(anterior["fuso_horario"])).date().isoformat()
            if anterior["previsao_7_dias"][0]["data"] == hoje:
                return dict(anterior, desatualizado=True, alertas=[])
        raise ultima


def _formatar(d):
    c, dia = d["current"], d["daily"]
    datas = dia["time"]
    dia_atual = date.fromisoformat(str(c["time"])[:10])
    if len(datas) == 14:
        data_grade = date.fromisoformat(datas[7])
        # Na virada, as condições atuais podem anteceder a grade diária.
        if data_grade == datetime.now(ZoneInfo(d["timezone"])).date() and dia_atual == data_grade - timedelta(days=1):
            dia_atual = data_grade
    esperadas = [(dia_atual + timedelta(days=i)).isoformat() for i in range(-7, 7)]
    if datas != esperadas:
        raise FalhaClima("previsao", "janela_incompleta", 200)
    corte = 7

    def valor(campo, i):
        serie = dia.get(campo) or []
        v = serie[i] if i < len(serie) else None
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None

    serie = [{"data": data, "dia_semana": dia_semana_pt(data),
              "temperatura_min_c": valor("temperature_2m_min", i), "temperatura_max_c": valor("temperature_2m_max", i),
              "precipitacao_mm": valor("precipitation_sum", i), "probabilidade_chuva_pct": valor("precipitation_probability_max", i)}
             for i, data in enumerate(datas)]
    clima = {
        "agora": {"temperatura": c.get("temperature_2m"), "umidade": c.get("relative_humidity_2m"),
                  "chuva_mm": c.get("precipitation"), "codigo": c.get("weather_code"),
                  "descricao": DESCRICAO.get(c.get("weather_code"), ""), "icone": _icone(c["weather_code"]) if type(c.get("weather_code")) is int else "—"},
        "dias": [{"data": dia["time"][i],
                  "max": valor("temperature_2m_max", i), "min": valor("temperature_2m_min", i),
                  "chuva_mm": valor("precipitation_sum", i), "chance_chuva": valor("precipitation_probability_max", i),
                  "umidade": valor("relative_humidity_2m_mean", i), "codigo": valor("weather_code", i),
                  "icone": _icone(codigo) if (codigo := valor("weather_code", i)) is not None else "—",
                  "descricao": DESCRICAO.get(codigo, "")}
                 for i in range(corte, corte + 3)],
        "historico": serie[:corte], "previsao_7_dias": serie[corte:],
        "fuso_horario": d["timezone"],
    }
    return clima


def para_cultivo(dados, nome):
    """Adapta a mesma janela já obtida no Flask ao contrato da ferramenta."""
    if not dados or not dados.get("previsao_7_dias"):
        return None
    fuso = dados["fuso_horario"]
    return {
        "consultado": True, "localizacao": nome or "Sua região",
        "tipo_localizacao": "regiao", "precisao_localizacao": "coordenadas_arredondadas",
        "aviso_localizacao": "Dados regionais com posição aproximada.",
        "aviso": ("Última previsão disponível; dados desatualizados, não usar como observação atual."
                  if dados.get("desatualizado") else "Estimativas regionais, sujeitas a mudanças."),
        "natureza_dados_passados": "Histórico regional, sem medição na propriedade.",
        "fonte": "Visual Crossing Weather" if dados.get("fonte") == FONTE_VISUAL else "Open-Meteo",
        "url_fonte": dados.get("fonte", FONTE)["link"], "fuso_horario": fuso,
        "consultado_em": dados.get("consultado_em") or datetime.now(ZoneInfo(fuso)).isoformat(timespec="seconds"),
        "desatualizado": bool(dados.get("desatualizado")),
        "ultimos_7_dias": dados["historico"], "previsao_7_dias": dados["previsao_7_dias"],
        "precipitacao_prevista_7_dias_mm": calcular_acumulado_previsao(dados["previsao_7_dias"]),
    }


def avaliar_riscos(clima):
    """Regras simples e gerais para morango. Cada alerta: {tipo, titulo, texto}."""
    a, dias = clima["agora"], clima["dias"]
    alertas = []
    mins = [x["min"] for x in dias if x["min"] is not None]
    maxs = [x["max"] for x in dias if x["max"] is not None]
    if mins and min(mins) <= 3:
        alertas.append({"tipo": "geada", "titulo": "Risco de geada",
                        "texto": f"A mínima prevista é {min(mins):.0f} °C. Cubra o canteiro à noite (manta ou túnel) e retire de manhã."})
    chuva = [x["chuva_mm"] for x in dias]
    chuva_total = sum(chuva) if chuva and all(v is not None for v in chuva) else None
    chance = max((x["chance_chuva"] for x in dias if x["chance_chuva"] is not None), default=0)
    if (chuva_total is not None and chuva_total >= 5) or chance >= 70:
        resumo = f"Cerca de {chuva_total:.0f} mm nos próximos 3 dias." if chuva_total is not None else "Há chance de chuva nos próximos dias."
        alertas.append({"tipo": "chuva", "titulo": "Chuva prevista",
                        "texto": f"{resumo} Se o cultivo estiver exposto, verifique se a chuva chegou ao local e se as folhas "
                                 "ficaram molhadas. A previsão regional não mede a umidade do substrato."})
    umid = [u for u in [a["umidade"]] + [x["umidade"] for x in dias] if u is not None]
    temp_media = [(x["max"] + x["min"]) / 2 for x in dias if x["max"] is not None and x["min"] is not None]
    if (chuva_total is not None and umid and temp_media and max(umid) >= 60
            and any(15 <= t <= 27 for t in temp_media) and chuva_total < 15):
        alertas.append({"tipo": "oidio", "titulo": "Clima bom para o oídio",
                        "texto": "Temperatura amena com ar úmido favorece o oídio (pó branco nas folhas). "
                                 "Olhe as folhas, também por baixo, nos próximos dias."})
    if maxs and max(maxs) >= 32:
        alertas.append({"tipo": "calor", "titulo": "Calor forte",
                        "texto": f"Máxima prevista de {max(maxs):.0f} °C. Observe a umidade e a exposição ao sol. "
                                 "Se houver calor persistente ou murcha, avalie ventilação e proteção conforme o ambiente de cultivo."})
    return alertas


def resumo_para_agente(clima, local=""):
    """Texto curto que vai como 'detalhes' para o agente de Cultivo."""
    a, d = clima["agora"], clima["dias"]
    partes = [f"Clima atual na região do cliente{(' (' + local + ')') if local else ''}: "
              f"{a['temperatura']:.0f} °C, umidade {a['umidade']:.0f}%, {a['descricao']}."]
    if d:
        partes.append("Próximos dias: mínima " + f"{min(x['min'] for x in d):.0f} °C, máxima {max(x['max'] for x in d):.0f} °C, "
                      f"chuva total {sum(x['chuva_mm'] or 0 for x in d):.0f} mm.")
    if clima["alertas"]:
        partes.append("Alertas: " + "; ".join(x["titulo"] for x in clima["alertas"]) + ".")
    return " ".join(partes)


def clima_do_pedido(local):
    """local = {"lat":.., "lon":..}, {"cep": ".."} ou {"cidade": ".."} vindo da tela. Devolve (clima, nome_do_local) ou (None, None)."""
    if not isinstance(local, dict):
        return None, None
    nome = ""
    if (local.get("lat") is None) != (local.get("lon") is None):
        raise ValueError("Informe latitude e longitude juntas.")
    if local.get("lat") is not None and local.get("lon") is not None:
        lat, lon = arredondar(local["lat"], local["lon"])
        nome = str(local.get("nome") or "")[:80]
    elif local.get("cep"):
        achou = buscar_cep(local["cep"])
        if not achou:
            return None, None
        lat, lon, nome = achou
    elif local.get("cidade"):
        achou = buscar_cidade(local["cidade"])
        if not achou:
            return None, None
        lat, lon, nome = achou
    else:
        return None, None
    lat, lon = arredondar(lat, lon)
    return dict(buscar_clima(lat, lon), lat=lat, lon=lon), nome
