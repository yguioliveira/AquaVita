"""Fatos declarados pelo produtor. A extração deliberadamente prefere omitir a inferir."""
import re

ROTULOS = {
    "propriedade": "Nome da propriedade ou plantação", "especie": "Cultura",
    "cultivar": "Cultivar", "sistema": "Sistema de cultivo",
    "irrigacao": "Sistema de irrigação", "localizacao": "Localização",
    "ambiente": "Ambiente de cultivo",
}
PADROES = {
    "propriedade": r"\b(?:planta[çc][ãa]o|propriedade|fazenda|s[íi]tio|talh[ãa]o)\s+(?:agora\s+)?(?:se chama|chama-se|passou a se chamar|é|e)\s+([^,.;!?\n]+)",
    "especie": r"\b(?:cultiv[oa]|plant[oa]|produzo|cultivamos|plantamos)\s+(morangos?|morangueiros?)\b",
    "cultivar": r"\b(?:cultivar|variedade)\s*(?:é\s+|e\s+|passou a ser\s+|agora\s+(?:é\s+|e\s+)?)?([^,.;!?\n]+)",
    "sistema": r"\b(?:cultiv\w*|plant\w*|sistema de cultivo)\s+(?:morangos?\s+|morangueiros?\s+)?(?:é\s+|e\s+)?(?:agora\s+)?(?:em|no|na|num|numa)?\s*(substrato|solo|vasos?|canteiros?|semi[- ]hidrop[oô]ni(?:a|co)|hidroponia)\b",
    "irrigacao": r"\b(?:(?:irriga[çc][ãa]o|rega)\s*(?:agora\s+)?(?:é\s+|e\s+|passou a ser\s+)?(?:por\s+|com\s+)?|(?:uso|utilizo|adotei|troquei para|passei a usar)\s+)(gotejamento|aspers[ãa]o|microaspers[ãa]o|rega manual|regador)\b",
    "localizacao": r"\b(?:cultivo em|planta[çc][ãa]o (?:fica|é) em|propriedade (?:fica|é) em|estou em)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .'-]{1,55},\s*[A-Z]{2})\b",
    "ambiente": r"\b(?:cultiv[oa]|cultivamos)\s+(?:morangos?\s+)?(?:em|na|no)\s+(estufa|campo aberto|t[úu]nel)\b",
}


def extrair_fatos(texto):
    if "?" in texto or re.match(r"\s*(quais?|como|quando|onde|o que)\b", texto, re.I):
        return {}
    fatos = {}
    for chave, padrao in PADROES.items():
        for m in re.finditer(padrao, texto, re.I):
            prefixo = re.split(r"[,;.!?\n]", texto[:m.start()])[-1].strip()
            if re.search(r"\b(?:não|nao|talvez|se)\b", prefixo, re.I) or (chave == "cultivar" and
                    not re.search(r"\b(?:minha|meu|cultivo|uso|utilizo|agora|correção|corrigindo|verdade|a cultivar|a variedade)\b", texto, re.I)):
                continue
            valor = re.split(r"\s+e\s+(?=(?:cultiv|us|utiliz|adot|reg|irrig|a\s|o\s))", m[1], maxsplit=1, flags=re.I)[0].strip()
            if 1 <= len(valor) <= 90:
                fatos[chave] = valor
    return fatos


def pedido_memoria(pergunta):
    direto = re.search(r"\b(?:mencionei|informei|eu (?:disse|falei)|lembra(?:-se)?|"
                       r"nome d[oa] (?:meu|minha)\b|(?:qual|que) (?:sistema|cultivar|variedade).{0,35}\b(?:uso|utilizo|cultivo))\b", pergunta)
    tecnico = re.search(r"\b(?:devo|devemos|melhor|recomend\w*|trato|tratar|corrig\w*|controlo|controlar|quanto|quantas)\b", pergunta)
    return bool(direto and not tecnico)


def chaves_pedidas(pergunta):
    return {chave for chave, termo in {
        "propriedade": r"nome", "especie": r"especie|cultura",
        "cultivar": r"cultivar|variedade", "sistema": r"sistema de cultivo|como cultivo",
        "irrigacao": r"irrigacao|gotejamento|rega", "localizacao": r"localizacao|cidade|onde",
        "ambiente": r"ambiente|estufa",
    }.items() if re.search(rf"\b(?:{termo})\b", pergunta)}
