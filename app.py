"""
AquaVita · app de fotos (servidor).

Rodar:   python app.py            -> abre http://localhost:8000
Opções:  python app.py --modelo outra_rede.keras --porta 8000 --sem-navegador

Rotas:
  GET  /             a tela (pasta web/)
  GET  /saude        diz se o modelo está carregado e qual versão
  POST /analisar     recebe a foto (campo "foto": jpg, png ou webp) e devolve a análise em JSON
  POST /perguntar    pergunta de texto -> agente de Cultivo (Gemini + RAG, com fontes)
  POST /clima        {"lat","lon"} | {"cep"} | {"cidade"} -> clima da região + alertas (Open-Meteo, CC BY 4.0)
  POST /agronomos/buscar {"cidade"} -> contatos públicos de agrônomos da cidade
  GET  /relatorio/<id>   relatório PDF da triagem, guardado temporariamente na sessão
                     A posição é arredondada (~10 km) e não é salva. Vai em POST para não aparecer no log.

Hipóteses pelo mapa de calor (26/11/2026, rag_heatmap.py do Matheus): quando a v4.3 marca "folha_ruim", o app pega
o quadrado que decidiu + o Grad-CAM dele + a máscara de folha, mede as lesões na zona quente (cor, forma, borda),
escreve uma frase de sintomas e busca na base de doenças em texto (base_doencas/, só leitura): top 3 hipóteses com
pontuação relativa (não é probabilidade). O agente de Diagnóstico antigo (rede de doenças, perguntas, PDF) saiu.
Base de doenças: sem licença aberta, só uso acadêmico/não comercial.

Agente 1 (Cultivo) v1.5.1 (26/11/2026, cultivo_v151.py): LangChain + Gemini, tools consultar_rag e consultar_clima,
contrato JSON 1.0. Folha saudável: mensagem de aprovação + 2 perguntas prontas para o agente 1 + "analisar outra folha".
Rede v4.1: só uso NÃO comercial (Tipburn CC BY-NC). Open-Meteo grátis: só NÃO comercial.

Chave do Gemini (perguntas de texto + segunda opinião das fotos): variável GEMINI_API_KEY.
Sem chave, a CNN e a busca lexical continuam disponíveis.

Regra das fotos: a v4.3 roda primeiro. O Gemini, quando configurado, confere a espécie e pode oferecer
uma segunda opinião. Para desligar: python app.py --sem-segunda-opiniao
"""
import io, os, re, json, secrets, argparse, threading, webbrowser, base64
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import OrderedDict
from importlib.util import find_spec
import time

from aquavita.inicializacao import etapa
from configuracao_local import carregar_ambiente
carregar_ambiente()

from flask import Flask, g, jsonify, request, send_file, send_from_directory, session
from aquavita.metricas import configurar_metricas, registrar_metricas

with etapa("importar_analise_folha"):
    import analise_folha
    import numpy as np

with etapa("importar_cultivo_clima_visao"):
    import cultivo_agente
    import clima
    import segunda_opiniao
PDF_DISPONIVEL = find_spec("reportlab") is not None
try:
    import agronomos                         # 09/12: agrônomos da região para o PDF (só precisa do requests)
except Exception:
    agronomos = None
try:
    with etapa("importar_rag_visual_opencv"):
        import rag_heatmap
except Exception as _erro:                   # sem opencv: o app segue sem as hipóteses
    rag_heatmap, _ERRO_RAG = None, f"{type(_erro).__name__}: {_erro}"

PASTA_WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TIPOS_ACEITOS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".heic", ".heif", ".bmp"}

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024          # fotos até 25 MB
app.config.update(SECRET_KEY=os.getenv("AQUAVITA_SECRET_KEY") or secrets.token_hex(32),
                  SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  SESSION_COOKIE_SECURE=os.getenv("RENDER") == "true" or os.getenv("AQUAVITA_COOKIE_SEGURO") == "1",
                  MAX_FORM_MEMORY_SIZE=512 * 1024, MAX_FORM_PARTS=12)
MAX_JSON = 16 * 1024
FUSO = ZoneInfo("America/Sao_Paulo")
VISUAIS, TRAVA_VISUAIS = OrderedDict(), threading.Lock()
LIMITES, TRAVA_LIMITES = OrderedDict(), threading.Lock()
MODELO = None                                                 # carregado uma vez no início
AGENTE, MOTIVO_SEM_AGENTE = None, "nao_iniciado"              # agente de Cultivo
TRAVA_FOTO, TRAVA_TEXTO = threading.Lock(), threading.Lock()  # um pedido de cada tipo por vez
CHECAR_FOLHA = True                                           # Gemini olha toda foto: não é folha de morango -> pede outra (--sem-checar-folha)
MOSTRAR_MAPA = True                                           # mapa de calor no cartão da foto (--sem-mapa desliga)
PASTA_BASE_DOENCAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "base_doencas")
BASE_DOENCAS, HIPOTESES_MOTIVO = None, "nao_iniciado"         # base de doenças do rag_heatmap (lida uma vez)
# relatório para o agrônomo: cada folha doente vira um "caso" guardado só na memória (os 30 últimos), sem salvar em disco
CASOS, MAX_CASOS, TRAVA_CASOS = OrderedDict(), 30, threading.Lock()
MAX_BYTES_CASOS = 12 * 1024 * 1024
MEMORIA = None
EXIGIR_ESPECIE = os.getenv("AQUAVITA_EXIGIR_ESPECIE", "1" if os.getenv("RENDER") == "true" else "0") == "1"


# ----------------------------------------------------------------------
# 04/12: memória das fotos ("caso"). Quando a rede fica em dúvida e pede outra foto, o app guarda um RESUMO da
# foto (sem a imagem) por até 30 minutos. A foto seguinte enviada pelo botão "Enviar outra foto" chega com o id
# do caso, e a decisão passa a olhar as fotos juntas. Sem id de caso, tudo funciona exatamente como antes.
# ----------------------------------------------------------------------
CASOS_FOTO, TRAVA_CASOS_FOTO = OrderedDict(), threading.Lock()
VALIDADE_CASO_FOTO = 30 * 60      # segundos
MAX_CASOS_FOTO = 100              # casos abertos ao mesmo tempo (os mais velhos saem)
MAX_FOTOS_POR_CASO = 3            # na 3ª foto ainda em dúvida, o app para de pedir foto


def _agora():
    return time.monotonic()


def _sessao():
    if "ident" not in session:
        session["ident"] = secrets.token_urlsafe(24)
    return session["ident"]


def _conversa(valor):
    aba = valor if isinstance(valor, str) and re.fullmatch(r"[a-zA-Z0-9_-]{12,64}", valor) else ""
    return f"{_sessao()}/{aba}"


def limpar_expirados():
    agora = _agora()
    colecoes = ((CASOS, TRAVA_CASOS, lambda caso: caso["expira"]),
                (CASOS_FOTO, TRAVA_CASOS_FOTO, lambda caso: caso["criado"] + VALIDADE_CASO_FOTO),
                (VISUAIS, TRAVA_VISUAIS, lambda item: item[0] + VALIDADE_CASO_FOTO),
                (LIMITES, TRAVA_LIMITES, lambda item: (item[0] + 1) * 60))
    for cache, trava, expira in colecoes:
        with trava:
            for chave in [k for k, v in cache.items() if expira(v) <= agora]:
                del cache[chave]
    if AGENTE is not None:
        AGENTE.limpar_expirados(agora)
    clima.limpar_expirados()


@app.before_request
def proteger_requisicao():
    if request.method == "POST":
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return jsonify(erro="Envie a consulta pela página do AquaVita."), 403
        if request.endpoint != "analisar":
            request.max_content_length = MAX_JSON
    caro = request.method == "POST" or request.endpoint == "listar_agronomos"
    if not caro or app.testing:
        return None
    if request.endpoint in {"perguntar", "analisar", "buscar_agronomos_cidade", "clima"}:
        _sessao()
    agora = int(_agora() // 60)
    with TRAVA_LIMITES:
        for chave, (minuto, _) in list(LIMITES.items()):
            if minuto != agora:
                del LIMITES[chave]
        chaves = (("global", 120), (_sessao(), 12))
        if any(LIMITES.get(chave, (agora, 0))[1] >= maximo for chave, maximo in chaves):
            return jsonify(erro="Muitas solicitações. Aguarde um minuto e tente novamente."), 429
        for chave, _ in chaves:
            LIMITES[chave] = (agora, LIMITES.get(chave, (agora, 0))[1] + 1)


@app.before_request
def admitir_operacao():
    reservas = {"analisar": 22_000_000, "baixar_relatorio": 16_000_000, "perguntar": 14_000_000}
    reserva = reservas.get(request.endpoint)
    if MEMORIA is None or not MEMORIA.ativo or reserva is None:
        return None
    if not MEMORIA.entrar(reserva):
        app.logger.info("memoria evento=operacao_adiada etapa=%s reserva_bytes=%s medidas=%s",
                        request.endpoint, reserva, MEMORIA.medida())
        return resposta_ocupada()
    g.operacao_ativa = True


def resposta_ocupada():
    return (jsonify(erro="O servidor está com capacidade reduzida. Aguarde alguns instantes e tente de novo.",
                    codigo="capacidade_temporaria"), 503, {"Retry-After": "5"})


@app.teardown_request
def encerrar_operacao(erro):
    if g.pop("operacao_ativa", False):
        MEMORIA.sair(erro is None and g.get("operacao_concluida", False))


@app.after_request
def proteger_resposta(resposta):
    g.operacao_concluida = 200 <= resposta.status_code < 300
    resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
    resposta.headers.setdefault("Referrer-Policy", "no-referrer")
    resposta.headers.setdefault("X-Frame-Options", "DENY")
    if request.endpoint not in {"tela", "arquivos", "saude"}:
        resposta.headers["Cache-Control"] = "no-store"
    return resposta


def _ler_caso_foto(ident):
    """Devolve (id limpo, lista de resumos das fotos anteriores) ou (id, None) se não existe ou venceu."""
    ident = re.sub(r"[^\w-]", "", str(ident or ""))[:40]
    if not ident:
        return None, None
    with TRAVA_CASOS_FOTO:
        caso = CASOS_FOTO.get(ident)
        if caso and _agora() - caso["criado"] > VALIDADE_CASO_FOTO:
            CASOS_FOTO.pop(ident, None)
            caso = None
        if caso and caso["dono"] != _sessao():
            caso = None
        return ident, (list(caso["fotos"]) if caso else None)


def _guardar_caso_foto(ident, fotos):
    ident = ident or "F-" + secrets.token_urlsafe(18)
    with TRAVA_CASOS_FOTO:
        CASOS_FOTO[ident] = {"criado": _agora(), "fotos": fotos, "dono": _sessao()}
        CASOS_FOTO.move_to_end(ident)
        while len(CASOS_FOTO) > MAX_CASOS_FOTO:
            CASOS_FOTO.popitem(last=False)
    return ident


def _apagar_caso_foto(ident):
    with TRAVA_CASOS_FOTO:
        CASOS_FOTO.pop(ident, None)


def _resumo_foto(r, classe_rede):
    """O que fica guardado de cada foto: números da rede e a opinião do Gemini, nunca a imagem."""
    rec = r.get("recorte") or {}
    n = int(rec.get("quadrados") or 0)
    fortes = int(rec.get("doentes") or 0)              # quadrados com chance de doença >= 85%
    # mesma regra da v4.2: com até 3 quadrados, a foto inteira também vota
    if 0 < n <= analise_folha.POUCOS_QUADRADOS and (rec.get("chance_doenca_foto_inteira") or 0) >= analise_folha.LIMIAR_RUIM_QUADRADO:
        fortes += 1
    so = r.get("segunda_opiniao") or {}
    return {"classe_rede": classe_rede, "classe": r.get("classe"), "fortes": fortes,
            "maior_chance_doenca": rec.get("maior_chance_doenca"), "gemini": so.get("classe"),
            "observacao": r.get("observacao", "")}


def _juntar_fotos(r, anteriores, atual):
    """Regra combinada (só roda quando há fotos anteriores do mesmo caso):
    - a foto atual ainda em dúvida, com 1+ quadrado doente, e somando as fotos dá 2+ quadrados doentes
      (o mesmo mínimo da regra v4.3) ou o Gemini já tinha visto doença antes -> folha_ruim;
    - ainda em dúvida na 3ª foto -> para de pedir foto (limite_fotos);
    - folha_boa ou folha_ruim na foto atual -> mantém a decisão desta foto (o texto lembra a anterior)."""
    fortes_antes = sum(p["fortes"] for p in anteriores)
    gemini_doente_antes = any(p.get("gemini") == "folha_ruim" for p in anteriores)
    r["fotos_juntas"] = len(anteriores) + 1
    r["fortes_antes"] = fortes_antes
    if r["classe"] != "incerto":
        return
    if atual["fortes"] >= 1 and (fortes_antes + atual["fortes"] >= analise_folha.MIN_QUADRADOS_RUINS or gemini_doente_antes):
        r.update(classe="folha_ruim", pedir_nova_foto=False, decidiu="rede v4.3 (juntando as fotos)",
                 confianca=atual.get("maior_chance_doenca") or r.get("confianca"),
                 observacao=(f"sinal de doença em {r['fotos_juntas']} fotos da mesma folha "
                             f"({fortes_antes + atual['fortes']} quadrado(s) doentes somando as fotos)"))
    elif r["fotos_juntas"] >= MAX_FOTOS_POR_CASO:
        r["pedir_nova_foto"] = False
        r["limite_fotos"] = True


def _texto_com_fotos_anteriores(r):
    n = r["fotos_juntas"]
    if r.get("limite_fotos"):
        r["titulo"] = "Não consegui decidir"
        r["texto"] = (f"Já olhei {n} fotos desta folha e, mesmo juntando todas, não consegui decidir com segurança. "
                      "Para não ficar pedindo foto sem fim: mostre a planta a um agrônomo, ou me conte aqui no chat "
                      "o que você está vendo (cor das manchas, onde aparecem, se são pontinhos brancos).")
        r["dicas_titulo"] = "O que fazer agora"
        r["dicas"] = ["Mostre a planta a um agrônomo ou técnico da sua região.",
                      "Se quiser tentar de novo, use outra folha, de perto e com luz do dia.",
                      "Descreva no chat o que está vendo nas folhas."]
    elif r.get("decidiu") == "rede v4.3 (juntando as fotos)":
        r["texto"] = ("Obrigado pela nova foto. Na foto anterior eu tinha visto uma possível mancha, "
                      "e nesta ela apareceu de novo. " + r["texto"])
    elif r["classe"] == "folha_boa" and r.get("fortes_antes"):
        r["texto"] += (" Na foto anterior eu tinha visto uma possível mancha, mas nesta a folha parece saudável. "
                       "Se a mancha continuar aparecendo, mande outra foto dela bem de perto.")
    elif r["classe"] == "incerto":
        r["texto"] = "Ainda não consegui decidir, mesmo juntando com a foto anterior. " + r["texto"]
    else:
        r["texto"] = "Obrigado pela nova foto. " + r["texto"]


# ----------------------------------------------------------------------
# Textos da resposta. Quando o agente de Cultivo entrar, as "dicas" podem vir dele.
# ----------------------------------------------------------------------
DICAS_FOTO = [
    "Chegue mais perto: enquadre uma folha ocupando quase toda a foto, com as bordas visíveis.",
    "Use boa luz, de preferência luz do dia, sem sombra forte em cima da folha.",
    "Deixe a folha em foco (toque na tela do celular em cima dela antes de tirar).",
    "Evite morangos, flores e muita terra no fundo.",
    "Se houver uma moldura na captura, enquadre uma folha inteira, sem dedos ou outras plantas à frente.",
]


def montar_mensagem(r):
    so = r.get("segunda_opiniao")
    if r.get("nao_e_folha"):
        r["titulo"] = "Isso não parece folha de morango"
        r["texto"] = ("Pedi para o Gemini conferir a foto, e ela não parece mostrar folha de morango"
                      + (f" ({so['motivo'].rstrip('.')})" if so and so.get("motivo") else "")
                      + ". Pode me mandar uma foto de uma folha de morango, de perto?")
        r["dicas_titulo"] = "Como tirar uma foto melhor"
        r["dicas"] = DICAS_FOTO
        r["fonte_dicas"] = "dicas gerais"
        return r
    if r.get("especie_indeterminada"):
        r.update(titulo="Espécie inconclusiva", texto="Ainda não consegui confirmar se a foto mostra um morangueiro. "
                 "Se for morango, envie outra foto mostrando os folíolos e o pecíolo.",
                 dicas_titulo="Como tirar uma foto melhor", dicas=DICAS_FOTO, fonte_dicas="dicas gerais")
        return r
    if r["classe"] == "folha_ruim":
        r["titulo"] = "Folha com sinal de alteração"
        r["texto"] = "A triagem encontrou uma alteração na folha. A causa precisa ser investigada no cultivo."
        r["dicas_titulo"] = "O que observar no cultivo"
        r["dicas"] = ["Observe as duas faces da folha e veja se o padrão se repete em plantas próximas.",
                      "Confira a umidade do substrato e registre mudanças recentes no ambiente ou no manejo.",
                      "Mostre a planta a um agrônomo se os sintomas persistirem ou avançarem."]
    elif r["classe"] == "folha_boa":
        r["titulo"] = "Sem sinais claros na triagem"
        r["texto"] = ("A triagem não encontrou sinais claros nesta foto. Observe a folha no cultivo, "
                      "especialmente bordas queimadas, manchas pequenas ou sintomas que persistem.")
        r["perguntas_saudavel"] = ["Quer saber como estará o clima nos próximos dias?",
                                   "Quer dicas para manter sua planta saudável?"]
        r["dicas_titulo"] = "Para continuar assim"
        r["dicas"] = [
            "Olhe as folhas uma vez por semana, também por baixo.",
            "Se aparecer alguma mancha nova, mande outra foto.",
        ]
    else:
        r["titulo"] = "Não tenho certeza"
        if not r["achou_folha"]:
            r["texto"] = "Não achei folha nesta foto. Pode me mandar outra, mais de perto?"
        elif r.get("observacao", "").startswith("pouca folha dentro da moldura"):   # 11/12
            r["titulo"] = "Enquadre uma folha"
            r["texto"] = ("Dentro da moldura quase não tem folha: aparecem mais dedos, talos, flores ou terra. "
                          "Assim eu posso errar. Pode mandar de novo, ajustando a moldura para UMA folha encher o quadrado?")
        elif r.get("observacao", "").startswith("mancha de outra cor"):     # 10/12: mancha pequena não passa
            r["texto"] = ("A folha parece quase toda saudável, mas vi uma mancha de outra cor nela (marquei no mapa). "
                          "Como deixar uma doença passar é pior que um alarme à toa, não vou dizer que está saudável. "
                          "Pode tirar uma foto bem de perto dessa mancha?")
        elif r.get("observacao", "").startswith("possível mancha"):
            r["texto"] = ("Vi uma possível mancha em um lugar só da foto e não quero dar alarme à toa. "
                          "Pode tirar uma foto de perto dessa folha?")
        elif "sinal intermediário" in r.get("observacao", "") or r["decidiu"] == "rede e Gemini divergiram":
            r["texto"] = "A triagem ficou inconclusiva. Envie uma foto de perto da área que chamou sua atenção."
        elif r["recorte"].get("fracao_borrada", 0) >= 0.3:          # v4.2: foto borrada
            r["texto"] = ("Parte da foto está borrada (fora de foco), e assim eu não consigo ver bem a folha. "
                          "Pode tirar outra, com a folha em foco?")
        else:
            r["texto"] = "Não consegui decidir se a folha está saudável ou doente. Pode me mandar outra foto?"
        r["dicas_titulo"] = "Como tirar uma foto melhor"
        r["dicas"] = DICAS_FOTO
    if so and r["classe"] == "incerto" and r.get("decidiu") == "rede e Gemini em dúvida":
        r["texto"] += (" Pedi também uma segunda análise (Gemini), e ela também ficou em dúvida"
                       + (f": {so['motivo'].rstrip('.')}." if so.get("motivo") else "."))
    if so and r["decidiu"].startswith("Gemini"):
        r["texto"] = ("A rede de imagens ficou em dúvida, então pedi uma segunda análise (Gemini). " + r["texto"]
                      + (f" Motivo: {so['motivo'].rstrip('.')}." if so.get("motivo") else ""))
    r["fonte_dicas"] = "dicas gerais"         # depois: "agente de Cultivo" com as fontes das apostilas
    return r


def orientar_alteracao(r):
    if r.get("nao_e_folha") or r.get("especie_indeterminada") or not r.get("achou_folha"):
        return
    h = r.get("hipoteses") or {}
    motivo = (r.get("segunda_opiniao") or {}).get("motivo", "")
    descricao = " ".join((motivo, h.get("descricao_consulta", ""))).lower()
    margem = (h.get("caracteristicas") or {}).get("frac_lesao_na_borda") or 0
    bordas = margem >= 0.6 or (re.search(r"\bbord[ao]s?\b", descricao) and re.search(r"queim|necros|sec[ao]", descricao))
    if bordas and r["classe"] in {"incerto", "folha_ruim"}:
        r["dicas_titulo"] = "O que conferir em bordas queimadas"
        r["dicas"] = [
            "Confira se o substrato alterna entre secura e excesso de água e se a drenagem está funcionando.",
            "Revise mudanças na rega, adubação e exposição ao calor. Se houver suspeita de sais, peça ajuda para medir a condutividade da água ou do substrato.",
            "Compare plantas afetadas e sadias. Registre manchas, pó ou outros sinais para discutir com um agrônomo.",
        ]
    elif r["classe"] == "incerto" and "sinal intermediário" in r.get("observacao", ""):
        r["dicas"] = [*r["dicas"], "Se a alteração estiver nas bordas, confira a rega, a drenagem e mudanças recentes na adubação."]


AVISOS_SEM_AGENTE = {
    "sem_chave": "O agente de Cultivo está desligado porque falta a chave do Gemini (GEMINI_API_KEY). "
                 "Veja o LEIA-ME para colocar a chave. As fotos continuam funcionando. 📷",
    "sem_base": "O agente de Cultivo está desligado porque a base de documentos (pasta base_rag) não foi encontrada.",
    "sem_biblioteca": "O agente de Cultivo está desligado porque falta a biblioteca google-genai. "
                      "Rode o arquivo de iniciar de novo para instalar.",
}


def clima_seguro(local):
    """Clima da região ou None. Nunca derruba a foto nem a pergunta se a Open-Meteo falhar."""
    if not local:
        return None, None
    try:
        return clima.clima_do_pedido(local)
    except clima.FalhaClima as erro:
        app.logger.warning("clima etapa=%s categoria=%s http=%s", erro.etapa, erro.categoria, erro.http_status or "-")
        return None, None
    except (ValueError, TypeError, clima.LocalAmbiguo):
        return None, None


def limpar_nome(nome):
    """Só letras, espaço, hífen e apóstrofo; até 40 caracteres. O nome não é salvo, só vai para esta resposta."""
    return re.sub(r"[^\w\s'-]|\d|_", "", str(nome or ""))[:40].strip()


def _resumos_visuais(conversa):
    with TRAVA_VISUAIS:
        return [(ident, resumo) for (dono, ident), (criado, resumo) in reversed(VISUAIS.items())
                if dono == conversa and _agora() - criado <= VALIDADE_CASO_FOTO]


def _contexto_visual(texto, conversa, analise_id):
    consulta = cultivo_agente.sem_acentos(texto.lower())
    pedido_visual = re.search(r"\b(fotos?|image[mn]s?|triagem|(?:ultima|anterior|essa|esta) folha|folha (?:anterior|que enviei))\b", consulta)
    if not pedido_visual and not analise_id:
        return None, None
    resumos = _resumos_visuais(conversa)
    analise = next((resumo for ident, resumo in resumos if ident == analise_id), None) if analise_id else None
    compara = bool(re.search(r"\b(compar\w*|mesm[oa]s?|diferenc\w*|semelh\w*)\b", consulta)
                   and re.search(r"\b(anterior|duas|entre|outra)\b", consulta))
    if analise is None and not analise_id and resumos:
        pos = 1 if not compara and "anterior" in consulta and "ultima" not in consulta else 0
        analise = resumos[pos][1] if len(resumos) > pos else None
    if analise is None:
        if analise_id or re.search(r"\b(ultima|anterior|enviei|observou|essa|esta)\b", consulta):
            return None, {"pronto": True, "status": "sem_analise",
                          "resposta": "Essa análise não está disponível nesta conversa. Envie uma foto para começar."}
        return None, None
    if compara:
        posicao = next(i for i, (_, resumo) in enumerate(resumos) if resumo is analise)
        if posicao + 1 >= len(resumos):
            return None, {"pronto": True, "status": "sem_analise", "resposta": "Não há uma análise anterior disponível para comparar."}
        anterior = resumos[posicao + 1][1]
        comuns = sorted(set(analise["sinais"]) & set(anterior["sinais"]))
        aviso = ("São fotos de casos distintos. A comparação descreve os registros, sem presumir a mesma planta."
                 if analise["caso"] != anterior["caso"] else
                 "As fotos estão no mesmo caso. A comparação descreve os sinais registrados, sem confirmar uma causa.")
        texto = "\n\n".join((
            aviso,
            "Análise selecionada — " + " ".join(analise["observacoes"]),
            "Análise anterior — " + " ".join(anterior["observacoes"]),
            "Sinais registrados nas duas — " + ", ".join(comuns) + "." if comuns else "Os registros não mostram sinais descritivos em comum.",
        ))
        return None, {"pronto": True, "status": "comparacao_visual", "resposta": texto}
    return analise, None


def explicar_hipoteses(analise, observacoes):
    """Reúne evidências da triagem selecionada sem nova inferência ou novas citações."""
    fontes, blocos = [], []
    registros = analise.get("ids_hipoteses", ())
    documentos = BASE_DOENCAS.por_id if BASE_DOENCAS is not None else {}
    for ident in registros:
        doc = documentos.get(ident)
        if not doc or not str(doc.get("pagina_oficial", "")).startswith("https://"):
            continue
        comuns = rag_heatmap.sinais_em_comum(doc.get("sinais", []), " ".join(analise["observacoes"]))
        if not comuns:
            continue
        numero = len(fontes) + 1
        fontes.append(cultivo_agente.formatar_fonte(
            numero, {**doc, "url": doc["pagina_oficial"], "pagina_pdf": doc.get("pagina")}, doc))
        detalhes = [f"- **{doc['titulo']}** [[{numero}]]. A publicação descreve sinais compatíveis com o registro: "
                    + ", ".join(comuns) + "."]
        outros = [s for s in doc.get("sinais", []) if s not in comuns]
        if outros:
            detalhes.append("Para diferenciar, confira se aparecem outros sinais descritos nessa publicação: "
                            + ", ".join(outros) + ".")
        if doc.get("verificacoes_complementares"):
            detalhes.append("O que observar: " + doc["verificacoes_complementares"])
        blocos.append(" ".join(detalhes))
    resposta = [observacoes]
    if blocos:
        resposta.extend(["Hipóteses registradas nesta análise e apoiadas pelos trechos consultados:", "\n".join(blocos)])
    if not blocos or len(fontes) < len(analise["hipoteses"]):
        resposta.append("O registro não contém evidência documental suficiente para explicar todas as hipóteses. "
                        "Compare as duas faces das folhas e anote a progressão das alterações no cultivo.")
    resposta.append("Manchas semelhantes podem ocorrer em causas diferentes. As observações da imagem orientam a investigação. "
                    "A confirmação da causa depende de avaliação agronômica, com inspeção ou exame complementar quando indicado.")
    return {"pronto": True, "status": "hipoteses_visuais" if fontes else "observacoes_visuais",
            "resposta": "\n\n".join(resposta), "fontes": fontes}


def responder_pergunta(texto, local=None, nome="", conversa=None, analise_id=None):
    if not texto:
        return {"pronto": False, "resposta": "Escreva sua dúvida sobre o cultivo de morangos."}
    if not TRAVA_TEXTO.acquire(blocking=False):
        return {"pronto": False, "aviso": True, "resposta": "O agente está atendendo outra consulta. Tente novamente em instantes."}
    analise, observacoes = None, ""
    try:
        analise, resposta_visual = _contexto_visual(texto, conversa, analise_id)
        if resposta_visual:
            return resposta_visual
        observacoes = ("A triagem da foto registrou:\n\n" +
                       "\n".join(f"- {item}" for item in analise["observacoes"])) if analise else ""
        consulta = cultivo_agente.sem_acentos(texto.lower())
        if analise and re.search(r"\b(?:hipoteses?|sugeri\w*|diferenciar|por que|expliqu\w*)\b", consulta):
            return explicar_hipoteses(analise, observacoes)
        if analise and not re.search(r"\b(como (?:cuid\w*|control\w*|trat\w*)|tratar|causas?|doencas?|manejo|devo|orient\w*|recomend\w*)\b", consulta):
            return {"pronto": True, "status": "observacoes_visuais", "resposta": observacoes}
        if AGENTE is None:
            if analise:
                return explicar_hipoteses(analise, observacoes) if analise["hipoteses"] else {
                    "pronto": True, "status": "observacoes_visuais", "resposta": observacoes}
            return {"pronto": False, "aviso": True, "resposta": AVISOS_SEM_AGENTE.get(
                MOTIVO_SEM_AGENTE, "O agente de Cultivo está indisponível. Tente novamente mais tarde.")}
        from cultivo_v151 import requer_clima
        usa_clima = requer_clima(texto)
        dados_clima, nome_local = clima_seguro(local) if usa_clima and local else (None, None)
        contexto = ({k: analise[k] for k in ("observacoes", "hipoteses", "diagnostico_confirmado")}
                    if analise else None)
        resposta = cultivo_agente.responder_para_app(
            AGENTE, texto, localizacao=nome_local, dados_clima=dados_clima,
            conversa=conversa, analise_visual=contexto,
            clima_indisponivel=bool(local and usa_clima and dados_clima is None),
        )
        if analise:
            if resposta.get("status") != "respondido":
                return explicar_hipoteses(analise, observacoes)
            resposta["resposta"] = observacoes + "\n\n" + resposta["resposta"]
        return resposta
    except Exception as erro:
        app.logger.warning("cultivo etapa=resposta erro=%s", type(erro).__name__)
        if analise:
            return explicar_hipoteses(analise, observacoes)
        msg = str(erro)
        if "429" in msg:
            texto_erro = "O Gemini está no limite de uso agora (erro 429). Espere um minuto e tente de novo."
        elif any(c in msg for c in ("401", "403", "API key", "API_KEY")):
            texto_erro = "O Gemini recusou a chave. Confira se a GEMINI_API_KEY está certa."
        else:
            texto_erro = "Não consegui falar com o Gemini agora. Confira a internet e tente de novo."
        return {"pronto": False, "aviso": True, "resposta": texto_erro}
    finally:
        TRAVA_TEXTO.release()


# ----------------------------------------------------------------------
# Hipóteses pelo mapa de calor (rag_heatmap.py), só para folha_ruim
# ----------------------------------------------------------------------
def hipoteses_da_folha(evidencia, imagem, sinais_visual):
    """Recorte que decidiu + Grad-CAM + máscara -> rag_heatmap.analisar_folha_ruim (top 3 na base de doenças)."""
    recorte = None
    if evidencia:
        with imagem.crop(evidencia["caixa"]) as recorte_im:
            recorte_im.thumbnail((768, 768))
            recorte = np.asarray(recorte_im)
    return rag_heatmap.analisar_folha_ruim(recorte, (evidencia or {}).get("cam"), PASTA_BASE_DOENCAS,
                                          mascara_folha=(evidencia or {}).get("mascara"), base=BASE_DOENCAS,
                                          chave_api=cultivo_agente.ler_chave() or None, sinais_visual=sinais_visual)


# ----------------------------------------------------------------------
# Rotas
# ----------------------------------------------------------------------
@app.get("/")
def tela():
    _sessao()
    return send_from_directory(PASTA_WEB, "index.html")


@app.get("/<path:arquivo>")
def arquivos(arquivo):
    return send_from_directory(PASTA_WEB, arquivo)


@app.get("/saude")
def saude():
    revisao = os.getenv("RENDER_GIT_COMMIT", "")
    return jsonify(revisao=revisao if re.fullmatch(r"[a-f0-9]{40}", revisao) else None, ok=MODELO is not None, modelo_versao=MODELO and MODELO["versao"],
                   modelo_arquivo=MODELO and MODELO["arquivo"], regra=analise_folha.REGRA, cultivo_ligado=AGENTE is not None,
                   cultivo_motivo=MOTIVO_SEM_AGENTE, segunda_opiniao_ligada=segunda_opiniao.ligado(),
                   segunda_opiniao_motivo=segunda_opiniao.MOTIVO_DESLIGADO,
                   hipoteses_ligadas=HIPOTESES_MOTIVO is None, hipoteses_motivo=HIPOTESES_MOTIVO,
                   checar_folha_ligado=bool(CHECAR_FOLHA and segunda_opiniao.ligado()))


@app.get("/prontidao")
def prontidao():
    pronto = MODELO is not None and (MEMORIA is None or MEMORIA.pronto())
    return jsonify(ok=pronto), 200 if pronto else 503


def _caixa_moldura(texto):
    """11/12 (v2.2): caixa da moldura dentro da foto enviada, em frações [x0, y0, x1, y1]. None = a foto toda."""
    try:
        valores = json.loads(texto or "null")
        if not isinstance(valores, list) or not all(type(v) in (int, float) and -1 <= v <= 2 for v in valores):
            return None
        x0, y0, x1, y1 = [min(1.0, max(0.0, v)) for v in valores]
    except (TypeError, ValueError):
        return None
    if x1 - x0 < 0.05 or y1 - y0 < 0.05 or (x0 < 0.01 and y0 < 0.01 and x1 > 0.99 and y1 > 0.99):
        return None
    return (x0, y0, x1, y1)


@app.post("/analisar")
def analisar():
    if not TRAVA_FOTO.acquire(blocking=False):
        return jsonify(erro="Outra foto está em análise. Aguarde um instante e tente novamente."), 503
    try:
        inicio = time.perf_counter()
        resposta = _analisar_foto()
        codigo = resposta[1] if isinstance(resposta, tuple) else resposta.status_code
        registrar_metricas("visual", str(codigo), {"tempo_total_ms": round((time.perf_counter() - inicio) * 1000, 1),
                                                   **(MEMORIA.medida() if MEMORIA else {})})
        return resposta
    finally:
        TRAVA_FOTO.release()


def _analisar_foto():
    foto = request.files.get("foto")
    if foto is None or not foto.filename:
        return jsonify(erro="Nenhuma foto recebida. Envie no campo 'foto'."), 400
    ext = os.path.splitext(foto.filename.lower())[1]
    if ext and ext not in TIPOS_ACEITOS:
        return jsonify(erro="Tipo de arquivo não aceito. Use JPG, PNG ou WebP."), 400
    if MODELO is None:
        return jsonify(erro="O modelo visual está indisponível. Tente novamente em instantes.", codigo="modelo_indisponivel"), 503
    trace = secrets.token_hex(6)

    def registrar(etapa, inicio, estado, quantidade=None, *, ms=None):
        app.logger.info("visual fluxo=%s etapa=%s estado=%s ms=%.1f hipoteses=%s memoria=%s",
                        trace, etapa, estado, ms if ms is not None else (time.perf_counter() - inicio) * 1000,
                        quantidade if quantidade is not None else "-", MEMORIA.medida() if MEMORIA else {})

    inicio_cnn = time.perf_counter()
    try:
        imagem = analise_folha.abrir_foto(foto.stream, cabe=MEMORIA.cabe if MEMORIA else None)
    except analise_folha.FotoSemMargem:
        registrar("validacao_preparo", inicio_cnn, "sem_margem")
        return (jsonify(erro="Esta foto precisa de mais espaço para ser analisada agora. Tente uma versão menor.",
                        codigo="capacidade_foto"), 503, {"Retry-After": "5"})
    except analise_folha.FotoInvalida as erro:
        registrar("validacao_preparo", inicio_cnn, "invalida")
        return jsonify(erro=str(erro), codigo="foto_invalida"), 422
    finally:
        foto.close()
    moldura = request.form.get("moldura") == "1"
    caixa = _caixa_moldura(request.form.get("moldura_caixa")) if moldura else None
    if caixa:
        recorte = imagem.crop(tuple(round(v * lado) for v, lado in zip(caixa, imagem.size * 2)))
        imagem.close()
        imagem = recorte
    registrar("validacao_preparo", inicio_cnn, "ok")
    inicio_cnn = time.perf_counter()
    try:
        resultado = analise_folha.analisar(MODELO, imagem, com_imagens=MOSTRAR_MAPA,
                                           com_evidencia=HIPOTESES_MOTIVO is None, da_moldura=moldura)
    except Exception as erro:
        imagem.close()
        registrar("cnn", inicio_cnn, f"falha_{type(erro).__name__}")
        return jsonify(erro="A foto abriu, mas a análise não pôde ser concluída. Tente novamente.",
                       codigo="falha_inferencia"), 500
    resultado["decidiu"] = "rede v4.3"
    classe_rede_foto = resultado["classe"]          # 04/12: para a memória das fotos
    resultado["classe_rede"] = classe_rede_foto
    tempos = resultado.pop("_tempos", {})
    registrar("preprocessamento", inicio_cnn, "ok", ms=tempos.get("preprocessamento"))
    registrar("cnn", inicio_cnn, classe_rede_foto, ms=tempos.get("cnn"))
    registrar("gradcam", inicio_cnn, "ok" if resultado.get("imagens") or tempos.get("gradcam") else "nao_aplicavel",
              ms=tempos.get("gradcam", 0))
    rede_incerta = resultado["classe"] == "incerto"
    # Uma etapa de segunda opinião para toda foto elegível após a CNN.
    elegivel = resultado.get("achou_folha") and not resultado["observacao"].startswith("pouca folha")
    inicio_gemini = time.perf_counter()
    if elegivel and segunda_opiniao.ligado():
        try:
            so = segunda_opiniao.opinar(imagem)
        except Exception as erro:
            app.logger.warning("visual fluxo=%s etapa=gemini erro=%s", trace, type(erro).__name__)
            so = None
        if so:
            resultado["segunda_opiniao"] = so
            if so.get("e_morango") == "nao":
                resultado.update(classe="incerto", pedir_nova_foto=True, nao_e_folha=True, imagens=None,
                                 decidiu="Gemini (não é folha de morango)")
            elif resultado["classe"] == "folha_boa" and so["classe"] == "folha_ruim":
                resultado.update(classe="incerto", pedir_nova_foto=True,
                                 decidiu="rede e Gemini divergiram",
                                 observacao="a rede e a segunda opinião divergem sobre a presença de alterações")
            elif rede_incerta and so["classe"] != "incerto":
                resultado["classe"] = so["classe"]
                resultado["pedir_nova_foto"] = False
                resultado["decidiu"] = "Gemini (rede em dúvida)"
            elif rede_incerta:
                resultado["decidiu"] = "rede e Gemini em dúvida"
        else:
            resultado["segunda_opiniao_indisponivel"] = True
    elif elegivel and EXIGIR_ESPECIE:
        resultado["segunda_opiniao_indisponivel"] = True
    registrar("gemini", inicio_gemini, "ok" if resultado.get("segunda_opiniao") else
              "indisponivel" if resultado.get("segunda_opiniao_indisponivel") else "nao_aplicavel")
    inicio_consolidacao = time.perf_counter()
    # 27/11: a rede sozinha NÃO sabe se é folha de morango (qualquer folha verde passa). Só o Gemini confere,
    # e só com chave. Quando a conferência não aconteceu, a tela avisa.
    resultado["folha_conferida"] = (resultado.get("segunda_opiniao") or {}).get("e_morango") == "sim"
    if (CHECAR_FOLHA and (EXIGIR_ESPECIE or segunda_opiniao.ligado()) and not resultado["folha_conferida"]
            and resultado.get("achou_folha") and not resultado.get("nao_e_folha")):
        resultado.update(classe="incerto", pedir_nova_foto=True, especie_indeterminada=True)
    # 04/12: memória das fotos. Junta com as fotos anteriores do mesmo caso e guarda esta se ainda houver dúvida.
    caso_id, anteriores = _ler_caso_foto(request.form.get("caso"))
    resumo_foto, novo_caso = _resumo_foto(resultado, classe_rede_foto), None
    if (resultado.get("nao_e_folha") or resultado.get("especie_indeterminada") or not resultado.get("achou_folha")
            or resultado["observacao"].startswith("pouca folha")):
        novo_caso = caso_id if anteriores else None     # foto que não é de morango não conta; o caso continua aberto
    else:
        if anteriores:
            _juntar_fotos(resultado, anteriores, resumo_foto)
        if resultado["classe"] == "incerto" and resultado.get("pedir_nova_foto"):
            novo_caso = _guardar_caso_foto(caso_id if anteriores else None, (anteriores or []) + [resumo_foto])
        elif anteriores:
            _apagar_caso_foto(caso_id)
    if novo_caso:
        resultado["caso"] = novo_caso
    registrar("consolidacao_escopo", inicio_consolidacao, resultado["classe"])
    resultado = montar_mensagem(resultado)
    try:
        local = json.loads(request.form.get("local") or "null")
    except ValueError:
        local = None
    if not isinstance(local, dict):
        local = None
    evidencia = resultado.pop("_evidencia", None)
    sinais_visual = (resultado.get("segunda_opiniao") or {}).get("sinais") or []
    if resultado["classe"] == "folha_ruim" and elegivel and not resultado.get("nao_e_folha"):
        inicio_rag = time.perf_counter()
        estado_rag, quantidade = "indisponivel", 0
        try:
            if HIPOTESES_MOTIVO is not None:
                resultado["hipoteses_erro"] = "A base especializada está indisponível nesta análise."
            else:
                resultado["hipoteses"] = h = hipoteses_da_folha(evidencia, imagem, sinais_visual)
                quantidade = len(h.get("top3", []))
                estado_rag = "cobertura_insuficiente" if quantidade < 3 else "ok"
        except Exception as erro:
            app.logger.warning("visual fluxo=%s etapa=rag_especializado erro=%s", trace, type(erro).__name__)
            resultado["hipoteses_erro"] = "Não consegui montar as hipóteses nesta foto."
        registrar("rag_especializado", inicio_rag, estado_rag, quantidade)
    del evidencia
    orientar_alteracao(resultado)
    if resultado.get("fotos_juntas"):                # 04/12: o texto lembra a foto anterior
        _texto_com_fotos_anteriores(resultado)
    resultado.pop("quadrados_doentes", None)
    if os.getenv("AQUAVITA_MONITOR") == "1":
        from mlops.monitor import registrar
        registrar(resultado, imagem)
    imagem.close()
    dados_clima, nome_local = clima_seguro(local)
    if dados_clima:
        resultado["alertas_clima"] = dados_clima["alertas"]
        resultado["fonte_clima"] = dados_clima.get("fonte", clima.FONTE)
    dono = _sessao()
    conversa = _conversa(request.form.get("conversa"))
    with TRAVA_VISUAIS:
        if (resultado.get("achou_folha") and not resultado.get("nao_e_folha") and not resultado.get("especie_indeterminada")
                and not resultado["observacao"].startswith("pouca folha")):
            h = resultado.get("hipoteses") or {}
            observacoes = [resultado["observacao"], *h.get("observacoes", [])]
            if sinais_visual and not h.get("observacoes"):
                observacoes.append("Segunda opinião, sinais visíveis: " + ", ".join(sinais_visual) + ".")
            ident_visual = secrets.token_urlsafe(18)
            sinais = [*sinais_visual, *(s for x in h.get("top3", []) for s in x.get("sinais_que_batem", []))]
            VISUAIS[conversa, ident_visual] = (_agora(), {"observacoes": [r[:350] for r in observacoes],
                                       "caso": novo_caso or (caso_id if anteriores else ident_visual),
                                       "sinais": list(dict.fromkeys(sinais))[:12],
                                       "hipoteses": [x["doenca_ou_fator"] for x in h.get("top3", [])],
                                       "ids_hipoteses": tuple(x["id"] for x in h.get("top3", []) if x.get("id")),
                                       "diagnostico_confirmado": False})
            resultado["analise_id"] = ident_visual
            do_dono = [k for k in VISUAIS if k[0] == conversa]
            for chave in do_dono[:-6]:
                del VISUAIS[chave]
        while len(VISUAIS) > 100:
            VISUAIS.popitem(last=False)
    if PDF_DISPONIVEL and resultado["classe"] == "folha_ruim" and not resultado.get("nao_e_folha"):
        agora = datetime.now(FUSO)
        ident = "AV-" + agora.strftime("%Y%m%d") + "-" + secrets.token_urlsafe(18)
        imagens_pdf = {k: base64.b64decode(v.split(",", 1)[1]) for k, v in (resultado.get("imagens") or {}).items()
                       if k in ("foto_com_quadrados", "foto_com_mapa")}
        imagens_bytes = sum(map(len, imagens_pdf.values()))
        with TRAVA_CASOS:
            for chave in [k for k, v in CASOS.items() if v["expira"] <= _agora()]:
                del CASOS[chave]
            CASOS[ident] = {"id": ident, "criado": agora, "expira": _agora() + VALIDADE_CASO_FOTO, "dono": dono,
                            "imagens_bytes": imagens_bytes,
                            "nome": limpar_nome(request.form.get("nome")), "local": nome_local or "",
                            "clima_passado": (dados_clima or {}).get("historico"),
                            "fonte_clima": (dados_clima or {}).get("fonte"),
                            "clima_desatualizado": (dados_clima or {}).get("desatualizado", False),
                            "clima_consultado_em": (dados_clima or {}).get("consultado_em"),
                            "foto": foto.filename.replace("\\", "/").rsplit("/", 1)[-1][:80],
                            "resultado": {**resultado, "imagens": imagens_pdf}, "hipoteses": resultado.get("hipoteses")}
            while len(CASOS) > MAX_CASOS or sum(v.get("imagens_bytes", 0) for v in CASOS.values()) > MAX_BYTES_CASOS:
                CASOS.popitem(last=False)
        resultado["relatorio"] = f"/relatorio/{ident}"
    return jsonify(resultado)


def _caso_da_sessao(ident):
    with TRAVA_CASOS:
        caso = CASOS.get(ident)
        if caso is None:
            return None
        if caso["expira"] <= _agora():
            del CASOS[ident]
            return None
        return caso if caso["dono"] == _sessao() else None


def _contatos(cidade):
    if agronomos is None:
        return jsonify(erro="A busca de agrônomos está indisponível neste momento."), 503
    dados = agronomos.buscar(cidade)
    if dados["status"] == "indisponivel":
        app.logger.warning("agronomos etapa=provedor erro=indisponivel")
    return jsonify(cidade=cidade, **dados)


@app.post("/agronomos/buscar")
def buscar_agronomos_cidade():
    """Busca contatos públicos de agrônomos a partir da cidade informada, mesmo sem uma folha doente."""
    dados = request.get_json(silent=True)
    cidade = dados.get("cidade") if isinstance(dados, dict) else None
    cidade = re.sub(r"[^\w\s,.'’-]", "", cidade).strip()[:100] if isinstance(cidade, str) else ""
    if len(cidade) < 2:
        return jsonify(erro="Informe uma cidade para procurar agrônomos."), 400
    return _contatos(cidade)


@app.get("/agronomos/<ident>")
def listar_agronomos(ident):
    """09/12: lista de agrônomos da cidade do caso, para a tela mostrar no cartão da folha doente."""
    caso = _caso_da_sessao(ident)
    if caso is None:
        return jsonify(erro="Caso não encontrado."), 404
    return _contatos(caso["local"])


@app.get("/relatorio/<ident>")
def baixar_relatorio(ident):
    caso = _caso_da_sessao(ident)
    if caso is None:
        return jsonify(erro="Esse relatório expirou (o servidor reiniciou ou já passaram muitas fotos). Mande a foto de novo."), 404
    if not PDF_DISPONIVEL:
        return jsonify(erro="O PDF está temporariamente indisponível."), 503
    from relatorio import gerar_pdf
    inicio = time.perf_counter()
    pdf = gerar_pdf(caso)
    registrar_metricas("pdf", "ok", {"tempo_total_ms": round((time.perf_counter() - inicio) * 1000, 1),
                                    **(MEMORIA.medida() if MEMORIA else {})})
    return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True,
                     download_name=f"relatorio_agronomo_{ident}.pdf")


@app.post("/perguntar")
def perguntar():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict) or not isinstance(dados.get("texto"), str) or len(dados["texto"]) > 1500:
        return jsonify(erro="Envie uma pergunta com até 1.500 caracteres."), 400
    texto = dados["texto"].strip()
    if re.search(r"\b(buscar|procuro|procurar|encontrar|contato|onde acho)\b.*\bagr[oô]nom[oa]s?\b", texto, re.I):
        return jsonify(pronto=True, buscar_agronomos=True, resposta="Informe a cidade e a UF para buscar contatos públicos.")
    ident = dados.get("analise_id")
    if ident is not None and (not isinstance(ident, str) or not re.fullmatch(r"[\w-]{24}", ident, re.ASCII)):
        return jsonify(erro="Identificador de análise inválido."), 400
    return jsonify(responder_pergunta(texto, dados.get("local"), dados.get("nome"),
                                      _conversa(dados.get("conversa")), ident))


@app.post("/clima")
def rota_clima():
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        return jsonify(ok=False, erro="Informe uma localização em JSON."), 400
    try:
        info, nome = clima.clima_do_pedido(dados)
    except clima.LocalAmbiguo as erro:
        return jsonify(ok=False, codigo="local_ambiguo", erro="Encontrei mais de um município. Escolha a localização.", opcoes=erro.opcoes), 409
    except (ValueError, TypeError):
        return jsonify(ok=False, codigo="local_invalido", erro="Confira o município, a UF ou as coordenadas."), 400
    except clima.FalhaClima as erro:
        app.logger.warning("clima etapa=%s categoria=%s http=%s", erro.etapa, erro.categoria, erro.http_status or "-")
        mensagens = {"cep": "A consulta ao ViaCEP está indisponível. Tente informar cidade e UF.",
                     "geocodificacao": "A busca de cidades está indisponível. Tente usar coordenadas ou volte mais tarde.",
                     "previsao": "Os serviços de previsão estão indisponíveis. Tente novamente mais tarde."}
        return jsonify(ok=False, codigo=erro.etapa, erro=mensagens[erro.etapa], **erro.localizacao), 502
    except (TimeoutError, OSError):
        app.logger.warning("clima etapa=consulta erro=rede")
        return jsonify(ok=False, erro="O serviço de clima está indisponível. Tente novamente."), 502
    if not info:
        return jsonify(ok=False, erro="Não achei esse lugar. Confira o CEP ou o nome da cidade."), 404
    return jsonify(ok=True, local=nome, **dict(info, fonte=info.get("fonte", clima.FONTE)))


@app.errorhandler(413)
def grande_demais(_):
    return jsonify(erro="A foto é grande demais (máximo 25 MB)." if request.endpoint == "analisar"
                   else "A consulta excede o limite de 16 KB."), 413


@app.errorhandler(Exception)
def erro_inesperado(erro):
    """11/12: qualquer erro vira JSON com mensagem em português (antes saía página HTML e o cartão quebrava)."""
    from werkzeug.exceptions import HTTPException
    if isinstance(erro, HTTPException):
        return jsonify(erro=erro.description or erro.name), erro.code
    app.logger.error("requisicao etapa=%s erro=%s", request.endpoint, type(erro).__name__)
    return jsonify(erro="Algo deu errado no servidor. Tente novamente."), 500


def ligar_hipoteses():
    """Lê a base de doenças em texto uma vez (só leitura) para o rag_heatmap."""
    global BASE_DOENCAS, HIPOTESES_MOTIVO
    if rag_heatmap is None:
        HIPOTESES_MOTIVO = f"sem o rag_heatmap/opencv ({_ERRO_RAG})"
    else:
        try:
            BASE_DOENCAS = rag_heatmap.BaseDoencas(PASTA_BASE_DOENCAS)
            HIPOTESES_MOTIVO = None
        except Exception as erro:
            HIPOTESES_MOTIVO = f"{type(erro).__name__}: {erro}"
    if HIPOTESES_MOTIVO is None:
        print(f"✅ Hipóteses pelo mapa de calor ligadas: folha doente -> top 3 na base de doenças ({len(BASE_DOENCAS.chunks)} resumos)")
    else:
        print(f"⚠️  Hipóteses pelo mapa de calor desligadas: {HIPOTESES_MOTIVO}")


def preparar_app(modelo=None, com_segunda_opiniao=True, com_hipoteses=True):
    global MODELO, AGENTE, MOTIVO_SEM_AGENTE, HIPOTESES_MOTIVO
    with etapa("configurar_metricas"):
        configurar_metricas()
    with etapa("carregar_cnn_gradcam"):
        modelo_pronto = analise_folha.carregar_modelo(modelo)
    render = os.getenv("RENDER") == "true"
    if com_hipoteses:
        with etapa("carregar_rag_visual"):
            ligar_hipoteses()
            if render and HIPOTESES_MOTIVO is not None:
                raise RuntimeError("Base especializada indisponível.")
    else:
        HIPOTESES_MOTIVO = "desligadas (--sem-hipoteses)"
    try:
        with etapa("preparar_cliente_gemini_visual"):
            segunda_opiniao.ligar(cultivo_agente.ler_chave() if com_segunda_opiniao else None)
        if not com_segunda_opiniao:
            segunda_opiniao.MOTIVO_DESLIGADO = "desligada"
    except Exception:
        segunda_opiniao.MOTIVO_DESLIGADO = "erro"
    try:
        AGENTE, MOTIVO_SEM_AGENTE = cultivo_agente.criar_agente()
    except Exception as erro:
        AGENTE, MOTIVO_SEM_AGENTE = None, "erro"
        app.logger.warning("cultivo etapa=inicializacao erro=%s", type(erro).__name__)
    if render and (AGENTE is None and MOTIVO_SEM_AGENTE != "sem_chave" or
                   segunda_opiniao.MOTIVO_DESLIGADO in {"erro", "sem_biblioteca"}):
        raise RuntimeError("Inicialização local dos componentes Gemini falhou.")
    MODELO = modelo_pronto
    if AGENTE is None and MOTIVO_SEM_AGENTE in AVISOS_SEM_AGENTE:
        print("⚠️  " + AVISOS_SEM_AGENTE[MOTIVO_SEM_AGENTE].replace(" 📷", ""))
    return app


def iniciar(modelo=None, porta=8000, abrir_navegador=True, host="127.0.0.1", com_segunda_opiniao=True, com_hipoteses=True):
    preparar_app(modelo, com_segunda_opiniao, com_hipoteses)
    if abrir_navegador:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{porta}")).start()
    print(f"\n🍓 AquaVita rodando em  http://localhost:{porta}   (para parar: Ctrl+C)\n")
    app.run(host=host, port=porta, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="AquaVita · app (fotos + agente de Cultivo)")
    p.add_argument("--modelo", help="caminho do .keras (padrão: o mais novo da pasta modelo/)")
    p.add_argument("--porta", type=int, default=int(os.environ.get("PORT", 8000)))
    p.add_argument("--host", default=os.environ.get("AQUAVITA_HOST", "127.0.0.1"))
    p.add_argument("--sem-navegador", action="store_true", help="não abrir o navegador sozinho")
    p.add_argument("--sem-checar-folha", action="store_true", help="Gemini só nas fotos em dúvida (não confere se é folha)")
    p.add_argument("--sem-mapa", action="store_true", help="não mostrar o mapa de calor (resposta mais leve)")
    p.add_argument("--sem-segunda-opiniao", action="store_true", help="fotos só com a rede v4.3 (sem Gemini)")
    p.add_argument("--sem-hipoteses", action="store_true", help="folha doente sem as 3 hipóteses pelo mapa de calor")
    a = p.parse_args()
    MOSTRAR_MAPA = not a.sem_mapa
    CHECAR_FOLHA = not a.sem_checar_folha
    iniciar(a.modelo, a.porta, not a.sem_navegador, host=a.host, com_segunda_opiniao=not a.sem_segunda_opiniao, com_hipoteses=not a.sem_hipoteses)
