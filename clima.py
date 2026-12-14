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
import math, re, time, threading
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from aquavita.servicos.clima import _get_com_retry, calcular_acumulado_previsao, dia_semana_pt, normalizar

URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
URL_CIDADE = "https://geocoding-api.open-meteo.com/v1/search"
FONTE = {"nome": "Open-Meteo.com", "link": "https://open-meteo.com/", "licenca": "CC BY 4.0"}
CACHE_MIN = 30
_cache, _trava = {}, threading.Lock()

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


def _get(url, params, timeout=8):
    etapa = ("geocodificacao" if url == URL_CIDADE else "previsao" if url == URL_PREVISAO else "cep")
    try:
        dados = _get_com_retry(url, params=params, timeout=(3, timeout)).json()
        if not isinstance(dados, dict) or dados.get("error"):
            raise ValueError("Resposta inválida")
        return dados
    except (requests.RequestException, ValueError) as erro:
        raise FalhaClima(etapa, type(erro).__name__) from erro


class FalhaClima(Exception):
    def __init__(self, etapa, categoria):
        self.etapa = etapa
        self.categoria = categoria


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
    res = [r for r in (dados.get("results") or []) if r.get("country_code") == "BR"
           and r.get("admin1") in SIGLA and normalizar(r.get("name", "")) == normalizar(nome)
           and (not estado or normalizar(r.get("admin1", "")) == normalizar(estado))]
    if not res:
        return None
    # Agrupa variantes de um mesmo município e prioriza sua sede/capital.
    cidades = {}
    for r in sorted(res, key=lambda x: (str(x.get("feature_code", "")).startswith("PPLA"),
                                        int(x.get("population") or 0)), reverse=True):
        local = f"{r['name']}, {SIGLA[r['admin1']]}"
        cidades.setdefault(local, (r["latitude"], r["longitude"], local))
    if len(cidades) > 1:
        raise LocalAmbiguo(list(cidades)[:8])
    return next(iter(cidades.values()))


def buscar_cep(cep):
    """CEP (8 números) -> (lat, lon, 'Cidade, UF'), pelo ViaCEP + geocoding da Open-Meteo. Só a cidade é usada."""
    if not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", str(cep).strip()):
        return None
    cep = str(cep).strip().replace("-", "")
    d = _get(f"https://viacep.com.br/ws/{cep}/json/", {})
    if d.get("erro") or not d.get("localidade"):
        return None
    return buscar_cidade(d["localidade"], d.get("uf"))


def buscar_clima(lat, lon):
    """Clima de agora + 3 dias para a posição (já arredondada). Usa cache de 30 min."""
    chave = arredondar(lat, lon)
    with _trava:
        item = _cache.get(chave)
        if item and time.time() - item[0] < CACHE_MIN * 60:
            return item[1]
    d = _get(URL_PREVISAO, {
        "latitude": chave[0], "longitude": chave[1], "timezone": "auto", "forecast_days": 7, "past_days": 7,
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,relative_humidity_2m_mean",
    })
    try:
        clima = _formatar(d)
    except (KeyError, IndexError, TypeError, ValueError) as erro:
        raise FalhaClima("previsao", "resposta_incompleta") from erro
    clima["alertas"] = avaliar_riscos(clima)
    with _trava:
        if len(_cache) >= 128:
            _cache.pop(next(iter(_cache)))
        _cache[chave] = (time.time(), clima)
    return clima


def _formatar(d):
    c, dia = d["current"], d["daily"]
    datas = dia["time"]
    hoje = str(c["time"])[:10]
    corte = datas.index(hoje)
    if corte != 7 or len(datas) != 14:
        raise ValueError("Janela climática incompleta")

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
                  "descricao": DESCRICAO.get(c.get("weather_code"), ""), "icone": _icone(c.get("weather_code") or 0)},
        "dias": [{"data": dia["time"][i],
                  "max": valor("temperature_2m_max", i), "min": valor("temperature_2m_min", i),
                  "chuva_mm": valor("precipitation_sum", i), "chance_chuva": valor("precipitation_probability_max", i),
                  "umidade": valor("relative_humidity_2m_mean", i), "codigo": valor("weather_code", i),
                  "icone": _icone(valor("weather_code", i) or 0), "descricao": DESCRICAO.get(valor("weather_code", i), "")}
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
        "aviso": "Estimativas regionais, sujeitas a mudanças.",
        "natureza_dados_passados": "Histórico modelado, sem medição na propriedade.",
        "fonte": "Open-Meteo", "fuso_horario": fuso,
        "consultado_em": datetime.now(ZoneInfo(fuso)).isoformat(timespec="seconds"),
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
    chuva_total = sum(x["chuva_mm"] or 0 for x in dias)
    chance = max([x["chance_chuva"] or 0 for x in dias] or [0])
    if chuva_total >= 5 or chance >= 70:
        alertas.append({"tipo": "chuva", "titulo": "Chuva prevista",
                        "texto": f"Cerca de {chuva_total:.0f} mm nos próximos 3 dias. Folha e fruto molhados favorecem "
                                 "fungos como o mofo-cinzento: proteja do respingo e deixe o ar circular."})
    umid = [u for u in [a["umidade"]] + [x["umidade"] for x in dias] if u is not None]
    temp_media = [(x["max"] + x["min"]) / 2 for x in dias if x["max"] is not None and x["min"] is not None]
    if umid and temp_media and max(umid) >= 60 and any(15 <= t <= 27 for t in temp_media) and chuva_total < 15:
        alertas.append({"tipo": "oidio", "titulo": "Clima bom para o oídio",
                        "texto": "Temperatura amena com ar úmido favorece o oídio (pó branco nas folhas). "
                                 "Olhe as folhas, também por baixo, nos próximos dias."})
    if maxs and max(maxs) >= 32:
        alertas.append({"tipo": "calor", "titulo": "Calor forte",
                        "texto": f"Máxima de {max(maxs):.0f} °C. Regue cedo, no substrato, e use sombrite nas horas mais quentes."})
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
