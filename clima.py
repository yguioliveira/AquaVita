"""
AquaVita · clima regional compartilhado entre interface, agentes e PDF.

- Previsão:  https://api.open-meteo.com/v1/forecast      (sem chave)
- Cidade:    https://geocoding-api.open-meteo.com/v1/search
- CEP:       https://viacep.com.br (grátis, sem chave; CEP -> cidade/UF, depois a cidade vira coordenadas)
- Licença dos dados: CC BY 4.0, a fonte precisa ser citada na tela ("Open-Meteo.com").
  A API grátis é para uso NÃO comercial. Uso comercial exige plano pago da Open-Meteo.

Privacidade: a posição é arredondada para 0,1 grau (uns 10 km, nível de cidade) antes de sair do
servidor e não é salva em lugar nenhum. O cache guarda só o clima por posição arredondada, na memória.
As regras de risco são orientações gerais, não diagnóstico.
"""
import csv
import math, re, time, threading, os
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import logging
import requests
from aquavita.servicos.clima import (
    UF_ESTADOS as UF, _get_com_retry, calcular_acumulado_previsao, categoria_http,
    dia_semana_pt, normalizar, registrar_http_clima,
)

_LOG = logging.getLogger(__name__)

URL_PREVISAO = "https://api.open-meteo.com/v1/forecast"
URL_CIDADE = "https://geocoding-api.open-meteo.com/v1/search"
FONTE = {"nome": "Open-Meteo.com", "link": "https://open-meteo.com/", "licenca": "CC BY 4.0"}
CACHE_MIN = 30
CACHE_CONTINGENCIA_MIN = 120
FONTE_VISUAL = {"nome": "Visual Crossing Weather", "link": "https://www.visualcrossing.com/", "licenca": ""}
_cache, _trava = {}, threading.Lock()
_bloqueados = {}
_em_consulta = {}
_ativos = {"open_meteo": 0, "visual_crossing": 0}
_cotas = {}
_geocodificacao_pausa = 0
CATALOGO_IBGE = Path(__file__).resolve().parent / "aquavita" / "dados" / "sedes_ibge_2022.csv"
MAX_CONSULTAS = 2
COTA_OPEN_METEO = 9_000
COTA_VISUAL_CROSSING = 1_000
CUSTO_VISUAL_ESTIMADO = 16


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


def _retry_after(valor):
    if not valor:
        return 0
    try:
        if valor.isascii() and valor.isdecimal():
            return max(0, int(valor))
        return max(0, (parsedate_to_datetime(valor) - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


def _get(url, params, *, tentativas=None):
    etapa = ("geocodificacao" if url == URL_CIDADE else "previsao" if url == URL_PREVISAO else "cep")
    provedor = {"geocodificacao": "geocoding-api.open-meteo.com", "previsao": "api.open-meteo.com",
                "cep": "viacep.com.br"}[etapa]

    def registrar(evento):
        registrar_http_clima(etapa)
        _LOG.info("clima host=%s etapa=%s tentativa=%d resultado=%s http=%s rede=%s ms=%.1f",
                  provedor, etapa, evento["tentativa"], evento["resultado"], evento.get("http_status", "-"),
                  evento.get("tipo_erro", "-"), evento["duracao_ms"])

    try:
        resposta = _get_com_retry(url, params=params, timeout=(3, 5) if etapa == "previsao" else (2, 4),
                                 etapa=etapa, on_http_attempt=registrar,
                                 tentativas=tentativas or (3 if etapa == "previsao" else 2))
    except requests.HTTPError as erro:
        resposta = erro.response
        raise FalhaClima(etapa, "http", resposta.status_code if resposta is not None else None,
                        _retry_after(resposta.headers.get("Retry-After")) if resposta is not None else 0) from None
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
    def __init__(self, etapa, categoria, http_status=None, retry_after=0):
        self.etapa = etapa
        self.categoria = categoria
        self.http_status = http_status
        self.retry_after = retry_after
        self.localizacao = {}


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


SIGLA = {v: k for k, v in UF.items()}


def _candidatos_ibge(nome, uf):
    """Consulta a edição local de sedes municipais, sem transmitir localização."""
    with CATALOGO_IBGE.open(encoding="utf-8", newline="") as arquivo:
        return [{"municipio": linha["municipio"], "uf": linha["uf"],
                 "lat": float(linha["lat"]), "lon": float(linha["lon"])}
                for linha in csv.DictReader(arquivo)
                if (not uf or linha["uf"] == uf) and normalizar(linha["municipio"]) == nome]


def _resolver_candidatos(candidatos):
    if not candidatos:
        return None
    if len(candidatos) > 1:
        raise LocalAmbiguo(candidatos[:8])
    item = candidatos[0]
    return item["lat"], item["lon"], f"{item['municipio']}, {item['uf']}"


def _municipios_open_meteo(nome):
    global _geocodificacao_pausa
    with _trava:
        pausado = _geocodificacao_pausa > time.monotonic()
    if pausado:
        raise FalhaClima("geocodificacao", "circuito_aberto")
    try:
        return _get(URL_CIDADE, {"name": nome, "count": 100, "language": "pt", "countryCode": "BR"})
    except FalhaClima as erro:
        with _trava:
            pausa = max(erro.retry_after, 900 if erro.http_status == 429 else 30)
            _geocodificacao_pausa = max(_geocodificacao_pausa, time.monotonic() + pausa)
        raise


def buscar_cidade(nome, uf=None):
    """Busca cidades brasileiras por nome e filtra a UF após a geocodificação."""
    if not isinstance(nome, str) or (uf is not None and not isinstance(uf, str)):
        raise ValueError("Município inválido.")
    nome = nome.strip()[:100]
    if "," in nome and not uf:
        nome, uf = [x.strip() for x in nome.rsplit(",", 1)]
    uf = (uf or "").strip().upper()
    estado = UF.get(uf, "")
    if len(nome) < 2 or (uf and not estado):
        raise ValueError("Informe o município e uma UF brasileira válida.")
    chave = normalizar(nome)
    oficiais = _candidatos_ibge(chave, uf)
    if len(oficiais) > 1:
        return _resolver_candidatos(oficiais)
    try:
        dados = _municipios_open_meteo(nome)
        resultados = dados.get("results") or []
        if not isinstance(resultados, list):
            raise FalhaClima("geocodificacao", "estrutura_resultados", 200)
    except FalhaClima as erro:
        _LOG.info("clima etapa=geocodificacao alternativa=ibge categoria=%s candidatos=%d",
                  erro.categoria, len(oficiais))
        if oficiais:
            return _resolver_candidatos(oficiais)
        raise
    res = [r for r in resultados if isinstance(r, dict) and r.get("country_code") == "BR"
           and isinstance(r.get("name"), str) and isinstance(r.get("admin1"), str)
           and r.get("admin1") in SIGLA and normalizar(r["name"]) == chave
           and (not estado or normalizar(r["admin1"]) == normalizar(estado))]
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
    if len(cidades) > 1:
        return _resolver_candidatos(list(cidades.values()))
    if oficiais:
        # A sede oficial prevalece sobre distritos, bairros ou retornos fora da UF.
        item = oficiais[0]
        localizado = cidades.get(f"{item['municipio']}, {item['uf']}")
        if localizado and abs(localizado["lat"] - item["lat"]) <= .2 and abs(localizado["lon"] - item["lon"]) <= .2:
            return _resolver_candidatos([localizado])
        _LOG.info("clima etapa=geocodificacao alternativa=ibge categoria=sem_sede_validada")
        return _resolver_candidatos(oficiais)
    if res and not cidades:
        raise FalhaClima("geocodificacao", "coordenadas_invalidas", 200)
    return _resolver_candidatos(list(cidades.values()))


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
    hoje = datetime.now(timezone.utc).date()
    # UTC pode estar um dia à frente ou atrás da data da posição consultada.
    # A margem é descartada após identificar o fuso real da resposta.
    url = ("https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"
           f"{chave[0]},{chave[1]}/{hoje-timedelta(days=8)}/{hoje+timedelta(days=7)}")
    try:
        registrar_http_clima("previsao")
        r = requests.get(url, params={"key": api_key, "unitGroup": "metric", "include": "days,current",
                                     "contentType": "json",
                                     "elements": "datetime,datetimeEpoch,temp,tempmin,tempmax,humidity,precip,precipprob,icon"},
                         timeout=(3, 8))
        _LOG.info("clima provedor=visual_crossing http=%s", r.status_code)
        if r.status_code != 200:
            raise FalhaClima("previsao", "http", r.status_code,
                            _retry_after(r.headers.get("Retry-After")))
        payload = r.json()
        fuso = payload["timezone"]
        atual = datetime.now(ZoneInfo(fuso)).date()
        datas = [(atual + timedelta(days=i)).isoformat() for i in range(-7, 7)]
        linhas = {date.fromisoformat(d["datetime"]).isoformat(): d for d in payload["days"]}
        datas = [d for d in datas if d in linhas]
        custo = payload.get("queryCost")
        if type(custo) is int and custo >= 0:
            _registrar_cota("visual_crossing", custo - CUSTO_VISUAL_ESTIMADO)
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
        cc = payload.get("currentConditions") or {}
        instante = cc.get("datetimeEpoch")
        observado_em = (datetime.fromtimestamp(instante, ZoneInfo(fuso)).isoformat()
                        if type(instante) is int else None)
        atual_cond = {"time": observado_em or atual.isoformat(), "temperature_2m": cc.get("temp"),
             "relative_humidity_2m": cc.get("humidity"), "precipitation": cc.get("precip"),
             "weather_code": codigos.get(cc.get("icon"))}
        resultado = _formatar({"current": atual_cond, "daily": dia, "timezone": fuso}, hoje=atual)
        resultado["agora"]["observado_em"] = observado_em
        resultado["fonte"] = FONTE_VISUAL
        return resultado
    except FalhaClima:
        raise
    except requests.RequestException as erro:
        raise FalhaClima("previsao", categoria_http(erro)) from None
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
        raise FalhaClima("previsao", "estrutura_previsao", 200) from None


def _open_meteo(chave):
    d = _get(URL_PREVISAO, {
        "latitude": chave[0], "longitude": chave[1], "timezone": "auto", "forecast_days": 7, "past_days": 7,
        "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,relative_humidity_2m_mean",
    }, tentativas=1)
    try:
        clima = _formatar(d, hoje=datetime.now(ZoneInfo(d["timezone"])).date())
    except FalhaClima:
        raise
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise FalhaClima("previsao", "estrutura_previsao", 200) from None
    clima["fonte"] = FONTE
    return clima


def _dia_cota():
    return datetime.now(timezone.utc).date()


def _registrar_cota(nome, delta):
    with _trava:
        data, anterior = _cotas.get(nome, (_dia_cota(), 0))
        hoje = _dia_cota()
        consumo = max(0, (anterior if data == hoje else 0) + delta)
        _cotas[nome] = (hoje, consumo)
    _LOG.info("clima provedor=%s consumo_estimado=%d data_utc=%s", nome, consumo, hoje)


def _reservar_provedor(nome):
    agora = time.monotonic()
    with _trava:
        reabre = _bloqueados.get(nome)
        if reabre is not None and (agora < reabre or _ativos[nome]):
            return "circuito_aberto"
        if _ativos[nome] >= MAX_CONSULTAS:
            return "concorrencia"
        hoje = _dia_cota()
        data, anterior = _cotas.get(nome, (hoje, 0))
        custo, limite = ((CUSTO_VISUAL_ESTIMADO, COTA_VISUAL_CROSSING) if nome == "visual_crossing"
                         else (1, COTA_OPEN_METEO))
        consumo = (anterior if data == hoje else 0) + custo
        if consumo > limite:
            return "limite_local"
        _ativos[nome] += 1
        _cotas[nome] = (hoje, consumo)
    _LOG.info("clima provedor=%s consumo_estimado=%d data_utc=%s", nome, consumo, hoje)
    return None


def _contingencia(item):
    if not item or time.monotonic() - item[0] >= CACHE_CONTINGENCIA_MIN * 60:
        return None
    anterior = item[1]
    hoje = datetime.now(ZoneInfo(anterior["fuso_horario"])).date().isoformat()
    if anterior["data_grade"] != hoje:
        return None
    return dict(anterior, desatualizado=True, agora={}, alertas=[])


def _atualizar_clima(chave, item):
    provedores = [("open_meteo", _open_meteo), ("visual_crossing", _visual_crossing)]
    if os.getenv("AQUAVITA_CLIMA_PRIMARIO") == "visual_crossing":
        provedores.reverse()
    ultima = FalhaClima("previsao", "provedores_indisponiveis")
    parcial = None
    for nome, consultar in provedores:
        motivo = ("sem_chave" if nome == "visual_crossing" and not os.getenv("VISUAL_CROSSING_API_KEY", "").strip()
                  else _reservar_provedor(nome))
        if motivo:
            _LOG.info("clima provedor=%s resultado=ignorado motivo=%s", nome, motivo)
            continue
        inicio = time.monotonic()
        try:
            info = consultar(chave)
        except FalhaClima as erro:
            ultima = erro
            pausa = max(erro.retry_after, 900 if erro.http_status == 429 else 60)
            with _trava:
                ate = time.monotonic() + pausa
                _bloqueados[nome] = max(_bloqueados.get(nome, 0), ate)
            _LOG.warning("clima provedor=%s resultado=fallback categoria=%s http=%s pausa_s=%.1f",
                         nome, erro.categoria, erro.http_status, pausa)
        else:
            with _trava:
                if _bloqueados.get(nome, 0) <= inicio:
                    _bloqueados.pop(nome, None)
            if not info.get("cobertura_incompleta"):
                parcial = info
                break
            if parcial is None or len(info["previsao_7_dias"]) > len(parcial["previsao_7_dias"]):
                parcial = info
            _LOG.info("clima provedor=%s resultado=janela_parcial", nome)
        finally:
            with _trava:
                _ativos[nome] -= 1
            _LOG.info("clima provedor=%s segundos=%.3f", nome, time.monotonic() - inicio)

    if parcial is None:
        anterior = _contingencia(item)
        if anterior:
            _LOG.info("clima resultado=cache_contingencia")
            return anterior
        raise ultima
    agora = datetime.now(ZoneInfo(parcial["fuso_horario"]))
    parcial.setdefault("data_grade", agora.date().isoformat())
    parcial.update(alertas=avaliar_riscos(parcial), consultado_em=agora.isoformat(timespec="seconds"),
                   desatualizado=False)
    with _trava:
        if len(_cache) >= 128 and chave not in _cache:
            _cache.pop(next(iter(_cache)))
        _cache[chave] = (time.monotonic(), parcial)
    return parcial


def buscar_clima(lat, lon):
    """Uma atualização por posição, com concorrência limitada entre posições."""
    chave = arredondar(lat, lon)
    with _trava:
        item = _cache.get(chave)
        if item and item[1]["data_grade"] == datetime.now(ZoneInfo(item[1]["fuso_horario"])).date().isoformat():
            if time.monotonic() - item[0] < CACHE_MIN * 60:
                return item[1]
        voo = _em_consulta.get(chave)
        lider = voo is None
        if lider:
            voo = {"fim": threading.Event()}
            _em_consulta[chave] = voo
    if not lider:
        voo["fim"].wait(timeout=16)
        if "resultado" in voo:
            return voo["resultado"]
        anterior = _contingencia(item)
        if anterior:
            return anterior
        raise FalhaClima("previsao", "consulta_em_andamento")
    try:
        voo["resultado"] = _atualizar_clima(chave, item)
        return voo["resultado"]
    finally:
        with _trava:
            _em_consulta.pop(chave, None)
            voo["fim"].set()


def _medida(v, minimo=None, maximo=None):
    if type(v) not in (float, int) or not math.isfinite(v):
        return None
    if (minimo is not None and v < minimo) or (maximo is not None and v > maximo):
        return None
    return v


def _formatar(d, *, hoje=None):
    c, dia = d.get("current") or {}, d["daily"]
    fuso = ZoneInfo(d["timezone"])
    data_atual = hoje or date.fromisoformat(str(c["time"])[:10])
    datas = dia["time"]
    if not isinstance(datas, list) or len(datas) > 16 or len(datas) != len(set(datas)):
        raise FalhaClima("previsao", "estrutura_previsao", 200)
    esperadas = {(data_atual + timedelta(days=i)).isoformat() for i in range(-7, 7)}
    medidas = {
        "min": ("temperature_2m_min", -90, 60), "max": ("temperature_2m_max", -90, 60),
        "chuva_mm": ("precipitation_sum", 0, None), "chance_chuva": ("precipitation_probability_max", 0, 100),
        "umidade": ("relative_humidity_2m_mean", 0, 100), "codigo": ("weather_code", 0, 99),
    }
    id_data = data_atual.isoformat()
    historico, previsao, cartao = [], [], []
    for i, data in sorted(enumerate(datas), key=lambda item: item[1]):
        if data not in esperadas:
            continue
        valores = {}
        for campo, (origem, minimo, maximo) in medidas.items():
            serie = dia.get(origem)
            valores[campo] = _medida(serie[i], minimo, maximo) if isinstance(serie, list) and i < len(serie) else None
        if all(v is None for v in valores.values()):
            continue
        codigo = valores["codigo"]
        linha = {"data": data, "dia_semana": dia_semana_pt(data),
                 "temperatura_min_c": valores["min"], "temperatura_max_c": valores["max"],
                 "precipitacao_mm": valores["chuva_mm"],
                 "probabilidade_chuva_pct": valores["chance_chuva"] if data >= id_data else None}
        if data < id_data:
            historico.append(linha)
        else:
            previsao.append(linha)
            if date.fromisoformat(data) < data_atual + timedelta(days=3):
                cartao.append({"data": data, **valores, "icone": _icone(codigo) if codigo is not None else "—",
                               "descricao": DESCRICAO.get(codigo, "")})
    instante = c.get("time")
    if instante and str(instante)[:10] in {id_data, (data_atual - timedelta(days=1)).isoformat()}:
        quando = datetime.fromisoformat(instante)
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=fuso)
        codigo = _medida(c.get("weather_code"), 0, 99)
        atual = {"temperatura": _medida(c.get("temperature_2m"), -90, 60),
                "umidade": _medida(c.get("relative_humidity_2m"), 0, 100),
                "chuva_mm": _medida(c.get("precipitation"), 0), "codigo": codigo}
        if any(v is not None for v in atual.values()):
            atual.update(observado_em=quando.isoformat(), descricao=DESCRICAO.get(codigo, ""),
                         icone=_icone(codigo) if codigo is not None else "—")
    else:
        atual = {}
    if not (historico or previsao or atual):
        raise FalhaClima("previsao", "sem_dados", 200)
    return {"agora": atual, "dias": cartao, "historico": historico, "previsao_7_dias": previsao,
            "fuso_horario": d["timezone"], "data_grade": id_data,
            "cobertura_incompleta": len(historico) + len(previsao) < 14}


def para_cultivo(dados, nome):
    """Adapta a mesma janela já obtida no Flask ao contrato da ferramenta."""
    if not dados:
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
        "condicoes_atuais": dados.get("agora") or {}, "data_grade": dados.get("data_grade"),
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
    umid = [u for u in [a.get("umidade")] + [x["umidade"] for x in dias] if u is not None]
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
        achou = buscar_cidade(local["cidade"], local.get("uf"))
        if not achou:
            return None, None
        lat, lon, nome = achou
    else:
        return None, None
    lat, lon = arredondar(lat, lon)
    try:
        return dict(buscar_clima(lat, lon), lat=lat, lon=lon), nome
    except FalhaClima as erro:
        erro.localizacao = {"local": nome, "lat": lat, "lon": lon}
        raise
