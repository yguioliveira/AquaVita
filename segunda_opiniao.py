"""
AquaVita · segunda opinião do Gemini (regra "v4.3 + Gemini", 23/11/2026).

A aplicação executa primeiro a CNN e a regra v4.3. Com o Gemini configurado, toda foto
elegível recebe checagem de espécie, triagem complementar e uma lista de sinais visuais.

Registro histórico do teste de 23/11 nas 21 fotos do zip, em que o Gemini era chamado
somente quando a regra v4.3 ficava incerta:
  v4.3 sozinha 15 certas / 6 incertas / 0 erradas  ->  v4.3 + Gemini 18 / 0 / 3 (3 alarmes falsos, 0 doença passou).

- Usa a mesma chave do agente de Cultivo (GEMINI_API_KEY). A rota mantém as regras de
  espécie e de incerteza mesmo quando o serviço está indisponível.
- A foto vai reduzida (lado maior até 1024 px, JPEG) para gastar menos e subir mais rápido.
- Falhas de rede, credenciais ou cota sem recuperação devolvem None à rota.
"""
import io
import json
import time
import os
import logging

from aquavita.servicos.gemini import MODELOS_PADRAO, bloqueado, classificar, modelos_configurados
from PIL import Image

_LOGGER = logging.getLogger(__name__)

SINAIS = {
    "bordas_queimadas": "bordas queimadas (necrose marginal)",
    "manchas_pardas": "manchas pardas",
    "manchas_escuras": "lesões castanho-escuras",
    "manchas_purpuras": "manchas púrpuras",
    "centro_claro": "centro claro",
    "borda_escura": "borda escura",
    "lesoes_angulares": "lesões angulares",
    "po_branco": "pó branco",
    "amarelecimento": "amarelecimento generalizado",
    "furos": "furos",
    "murcha": "murcha",
    "queima_apical": "queima apical",
    "bordas_enroladas": "bordas enroladas para cima",
    "manchas_em_v": "manchas em V",
    "estruturas_escuras": "estruturas escuras",
    "centro_branco": "centro branco",
}

PERGUNTA = """Você é um agrônomo olhando uma foto enviada para um app de folhas de morango.
1) Diga se a foto mostra folha de MORANGO (Fragaria). Se for outra coisa (carro, pessoa, objeto, outra planta,
falso-morango/Potentilla), "e_folha_de_morango" é "nao". Se não der para saber, "incerto".
2) Se for morango, avalie SOMENTE as folhas. Responda "doente" se houver qualquer sinal de doença ou problema na folha
(manchas, pó branco de oídio, bordas queimadas ou secas, amarelecimento anormal, lesões,
furos ou recortes de mordida de inseto/praga).
Responda "saudavel" se as folhas visíveis parecem sadias. Responda "incerto" se a foto não permite decidir
(folha muito pequena, borrada, escura ou sem folha). Deixar passar uma doença é pior que um alarme falso.
3) Liste até quatro sinais efetivamente visíveis, usando apenas as chaves do catálogo abaixo.
O campo motivo descreve qualidade da foto ou espécie. Causas, doenças e deficiências não devem ser inferidas da aparência.
Devolva só JSON: {"e_folha_de_morango": "sim" | "nao" | "incerto", "resposta": "saudavel" | "doente" | "incerto",
"motivo": "frase curta", "sinais": ["chave do catálogo"]}. Catálogo:
""" + json.dumps(SINAIS, ensure_ascii=False)

MODELOS = modelos_configurados(os.getenv("AQUAVITA_GEMINI_MODELOS_VISUAIS", ""))[:3] or MODELOS_PADRAO
PARA_CLASSE = {"saudavel": "folha_boa", "doente": "folha_ruim"}
LADO_MAXIMO = 1024
TEMPO_POR_CHAMADA = 15     # segundos; se o Gemini não responder, desiste
TEMPO_TOTAL = 25           # segundos somando os modelos; depois disso o app segue só com a rede

_cliente, _tipos, MOTIVO_DESLIGADO = None, None, "nao_iniciado"


def ligar(chave):
    """Prepara o cliente do Gemini. Devolve True se ficou ligado."""
    global _cliente, _tipos, MOTIVO_DESLIGADO
    _cliente, _tipos = None, None
    if not chave:
        MOTIVO_DESLIGADO = "sem_chave"
        return False
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        MOTIVO_DESLIGADO = "sem_biblioteca"
        return False
    opcoes = types.HttpOptions(timeout=TEMPO_POR_CHAMADA * 1000, retry_options=types.HttpRetryOptions(attempts=1))
    _cliente, _tipos, MOTIVO_DESLIGADO = genai.Client(api_key=chave, http_options=opcoes), types, None
    return True


def ligado():
    return _cliente is not None


def _foto_reduzida(imagem):
    """Recodifica a imagem validada sem repassar EXIF ou bytes originais."""
    im = imagem.copy()
    im.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.Resampling.LANCZOS)
    saida = io.BytesIO()
    im.save(saida, "JPEG", quality=90)
    return saida.getvalue()


def opinar(imagem, mime_original="image/jpeg"):
    """Devolve {"classe", "resposta", "e_morango", "motivo", "modelo"} ou None se não deu para perguntar."""
    if _cliente is None:
        return None
    if not isinstance(imagem, Image.Image):
        from analise_folha import FotoInvalida, abrir_foto
        try:
            imagem = abrir_foto(io.BytesIO(imagem))
        except FotoInvalida:
            return None
    parte = _tipos.Part.from_bytes(data=_foto_reduzida(imagem), mime_type="image/jpeg")
    inicio = time.monotonic()
    tentativas = chamadas = falhas = tokens_entrada = tokens_saida = 0
    modelo_respondeu = None
    for modelo in MODELOS:
        motivo_bloqueio = bloqueado(modelo)
        if motivo_bloqueio:
            _LOGGER.info("visual etapa=gemini modelo=%s evento=ignorado motivo=%s", modelo, motivo_bloqueio)
            continue
        restante = TEMPO_TOTAL - (time.monotonic() - inicio)
        if restante < 1:
            break
        config = _tipos.GenerateContentConfig(response_mime_type="application/json", temperature=0,
            http_options=_tipos.HttpOptions(timeout=int(min(restante, TEMPO_POR_CHAMADA) * 1000),
                                            retry_options=_tipos.HttpRetryOptions(attempts=1)))
        tentativas += 1
        _LOGGER.info("visual etapa=gemini modelo=%s tentativa=%d", modelo, tentativas)
        try:
            r = _cliente.models.generate_content(model=modelo, contents=[parte, PERGUNTA], config=config)
        except Exception as erro:
            falhas += 1
            motivo, alternar = classificar(erro, modelo)
            _LOGGER.warning("visual etapa=gemini modelo=%s erro=%s motivo=%s",
                            modelo, type(erro).__name__, motivo)
            if not alternar:
                break
            continue
        chamadas += 1
        uso = getattr(r, "usage_metadata", None)
        tokens_entrada += getattr(uso, "prompt_token_count", None) or 0
        tokens_saida += getattr(uso, "candidates_token_count", None) or 0
        try:
            j = json.loads(r.text or "")
            if not isinstance(j, dict):
                raise ValueError("Resposta visual incompatível")
            resposta = str(j.get("resposta", "")).strip().lower()
            e_morango = str(j.get("e_folha_de_morango", "")).strip().lower()
            if resposta not in {"saudavel", "doente", "incerto"} or e_morango not in {"sim", "nao", "incerto"}:
                raise ValueError("Resposta visual incompatível")
            if e_morango != "sim":
                resposta = "incerto"
            sinais = j.get("sinais")
            sinais = list(dict.fromkeys(s for s in sinais if isinstance(s, str) and s in SINAIS))[:4] if isinstance(sinais, list) else []
            sinais = [SINAIS[s] for s in sinais] if e_morango == "sim" else []
            motivo = ("Sinais observados: " + ", ".join(sinais) + ".") if sinais else {
                "sim": "A segunda leitura não registrou um sinal descritivo no catálogo.",
                "nao": "A imagem não parece mostrar uma folha de morangueiro.",
                "incerto": "A foto não permite confirmar a espécie.",
            }[e_morango]
            modelo_respondeu = modelo
        except ValueError:
            _LOGGER.warning("visual etapa=gemini modelo=%s motivo=resposta_invalida", modelo)
            continue
        break
    _LOGGER.info("visual etapa=gemini evento=resumo modelo_respondeu=%s chamadas_llm=%d tentativas_llm=%d "
                 "falhas_llm=%d tokens_entrada=%d tokens_saida=%d segundos=%.3f",
                 modelo_respondeu or "-", chamadas, tentativas, falhas, tokens_entrada, tokens_saida,
                 time.monotonic() - inicio)
    if modelo_respondeu is not None:
        return {"classe": PARA_CLASSE.get(resposta, "incerto"), "resposta": resposta, "e_morango": e_morango,
                "sinais": sinais, "motivo": motivo, "modelo": modelo_respondeu}
    return None
