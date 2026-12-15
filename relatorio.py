"""
AquaVita · relatório em PDF para o agrônomo (26/11/2026, modelo aprovado pelo Matheus).

Gerado na hora em que o produtor clica em "Baixar relatório" (nada fica salvo em disco).
Partes: dados do caso · resultado da triagem (foto com pedaços + mapa de calor) · o que foi medido na área quente
· 3 hipóteses do rag_heatmap · clima dos últimos 7 dias (Open-Meteo) · campos para o agrônomo · aviso e licenças.
Fontes: Nunito e Fraunces (SIL Open Font License), as mesmas da tela. ReportLab: BSD.
"""
import base64, io, os
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "relatorio_arquivos")
pdfmetrics.registerFont(TTFont("AVTexto", os.path.join(PASTA, "Nunito-400.ttf")))
pdfmetrics.registerFont(TTFont("AVTextoB", os.path.join(PASTA, "Nunito-700.ttf")))
pdfmetrics.registerFont(TTFont("AVTitulo", os.path.join(PASTA, "Fraunces-600.ttf")))
pdfmetrics.registerFontFamily("AVTexto", normal="AVTexto", bold="AVTextoB", italic="AVTexto", boldItalic="AVTextoB")

VERDE, VINHO, CINZA, TINTA = (colors.HexColor(c) for c in ("#3f6b3a", "#b0504a", "#857a6c", "#3d3a35"))
EST = {
    "t": ParagraphStyle("t", fontName="AVTitulo", fontSize=16, leading=20, textColor=VERDE),
    "s": ParagraphStyle("s", fontName="AVTexto", fontSize=9, textColor=CINZA),
    "h": ParagraphStyle("h", fontName="AVTitulo", fontSize=12.5, textColor=VERDE, spaceBefore=9, spaceAfter=4),
    "p": ParagraphStyle("p", fontName="AVTexto", fontSize=9.8, leading=13.5, textColor=TINTA),
    "pb": ParagraphStyle("pb", fontName="AVTitulo", fontSize=11, leading=14, textColor=VINHO),
    "m": ParagraphStyle("m", fontName="AVTexto", fontSize=8, leading=10.5, textColor=CINZA),
}
TABELA = TableStyle([("FONT", (0, 0), (-1, -1), "AVTexto", 8.5), ("FONT", (0, 0), (-1, 0), "AVTextoB", 8.5),
                     ("TEXTCOLOR", (0, 0), (-1, -1), TINTA), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3e6")),
                     ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9cfbd")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                     ("LEFTPADDING", (0, 0), (-1, -1), 4)])
AVISO_FINAL = "Triagem automática por imagem; não substitui a avaliação de um agrônomo."
LICENCAS = ("Licenças: rede v4.1 e base de doenças só para uso acadêmico/não comercial. "
            "Dados meteorológicos: conforme fonte indicada na seção de clima.")


def _p(texto, estilo="p"):
    return Paragraph(texto, EST[estilo])


def _e(t):
    return escape(str(t if t is not None else "-"))


def _img(b64, largura):
    dados = b64 if isinstance(b64, bytes) else base64.b64decode(b64.split(",", 1)[1])
    with Image.open(io.BytesIO(dados)) as imagem:
        w, h = imagem.size
    largura = min(largura, 105 * mm * w / h)
    return RLImage(io.BytesIO(dados), width=largura, height=largura * h / w)


def _num(v, casas=0):
    return "-" if not isinstance(v, (int, float)) or isinstance(v, bool) else f"{v:.{casas}f}".replace(".", ",")


def gerar_pdf(caso):
    """caso: {"id", "criado", "nome", "local", "foto", "resultado", "hipoteses", "clima_passado"} -> bytes do PDF."""
    r, h = caso["resultado"], caso.get("hipoteses") or {}
    saida = io.BytesIO()
    doc = SimpleDocTemplate(saida, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title="AquaVita · relatório para o agrônomo", author="AquaVita")
    E = []
    logo = RLImage(os.path.join(PASTA, "logo.png"), width=42 * mm, height=42 * mm * 200 / 836)
    cab = Table([[logo, _p("Relatório para o agrônomo", "t")]], colWidths=[48 * mm, 130 * mm])
    cab.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#e3d8c4")), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    fuso = ZoneInfo("America/Sao_Paulo")
    criado = caso.get("criado") or datetime.now(fuso)
    criado = criado.astimezone(fuso) if criado.tzinfo else criado.replace(tzinfo=fuso)
    E += [cab, Spacer(1, 4), _p(f"Triagem em {criado.strftime('%d/%m/%Y às %H:%M (UTC%z)')} · Caso nº {_e(caso['id'])}", "s"), Spacer(1, 6)]
    dados = [["Produtor", caso.get("nome") or "não informado"], ["Local", caso.get("local") or "não informado"],
             ["Foto", caso.get("foto") or "-"]]
    t = Table([[_p(f"<font color='#857a6c'>{_e(a)}</font>"), _p(_e(b))] for a, b in dados], colWidths=[38 * mm, 140 * mm])
    t.setStyle(TableStyle([("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("TOPPADDING", (0, 0), (-1, -1), 1), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    E.append(t)

    # 1. triagem
    rec = r.get("recorte") or {}
    E += [_p("1. Resultado da triagem por imagem", "h"),
          _p(f"<b>{_e(r.get('titulo') or 'Folha com sinal de alteração')}</b> · decisão: {_e(r.get('decidiu') or 'rede neural')}. "
             f"Rede {_e(r.get('modelo_versao'))}, regra {_e(r.get('regra'))}. "
             f"{_e(rec.get('doentes', '-'))} de {_e(rec.get('quadrados', '-'))} recortes com sinal pela rede."),
          _p(_e(r.get("texto") or ""))]
    so = r.get("segunda_opiniao")
    if so:
        E.append(_p(f"Segunda opinião Gemini: {_e(so.get('motivo'))}", "m"))
    if not r.get("folha_conferida"):
        E.append(_p("Espécie da folha sem confirmação visual.", "m"))
    im = r.get("imagens") or {}
    if im.get("foto_com_quadrados") and im.get("foto_com_mapa"):
        fig = Table([[_img(im["foto_com_quadrados"], 85 * mm), _img(im["foto_com_mapa"], 85 * mm)],
                     [_p("Foto com os pedaços avaliados (vermelho = sinal de doença)", "m"),
                      _p("Mapa de calor: onde a rede olhou (moldura = pedaço que decidiu)", "m")]], colWidths=[89 * mm, 89 * mm])
        fig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        E += [Spacer(1, 4), fig]

    # 2. medidas
    c = h.get("caracteristicas") or {}
    E.append(_p("2. O que foi medido na área quente do mapa de calor", "h"))
    if h.get("ha_sinal_visual"):
        E.append(_p(_e(h.get("descricao_consulta", "").replace("Folha de morangueiro. ", ""))))
    else:
        E.append(_p("A área destacada pelo mapa de calor não mostrou alteração visual clara. Vale olhar a planta no local "
                    "ou pedir outra foto, mais de perto e com boa luz."))
    if c:
        cor = max(c.get("cor_lesao") or {"-": 0}, key=(c.get("cor_lesao") or {"-": 0}).get) if c.get("n_lesoes") else "-"
        med = [["Medida", "Valor"], ["Área quente do pedaço", f"{c.get('area_quente', 0):.0%}"],
               ["Lesões na área quente", str(c.get("n_lesoes", "-"))], ["Parte da folha afetada", f"{c.get('prop_afetada', 0):.1%}"],
               ["Lesões na borda da folha", "-" if c.get("frac_lesao_na_borda") is None else f"{c['frac_lesao_na_borda']:.0%}"],
               ["Cor principal das lesões", cor]]
        t = Table(med, colWidths=[70 * mm, 40 * mm]); t.setStyle(TABELA); E += [Spacer(1, 3), t]

    # 3. hipóteses
    E.append(_p("3. Hipóteses para investigar (top 3)", "h"))
    if h.get("top3"):
        E += [_p("Diferenciais da base especializada, em ordem de correspondência com os sinais observados. A causa exige confirmação.", "m"),
              Spacer(1, 3)]
        for x in h["top3"]:
            E.append(KeepTogether([
                _p(f"{x['posicao']}. {_e(x['doenca_ou_fator'])}", "pb"),
                _p(_e(x.get("justificativa") or "")),
                _p(f"<b>Como investigar:</b> {_e(x.get('como_confirmar'))}"),
                _p(f"<b>Limite:</b> {_e(x.get('limite'))}"),
                _p(f"Fonte: {_e(x.get('referencia') or '')} · {_e(x.get('fonte'))}", "m"),
                *([_p(f"Fonte do diferencial: {_e(x['fonte_diferencial'])}", "m")] if x.get("fonte_diferencial") else []),
                Spacer(1, 5)]))
    if not h.get("top3") or h.get("cobertura_insuficiente"):
        E.append(_p(_e(h.get("mensagem") or r.get("hipoteses_erro") or "Nenhuma hipótese sustentada nesta análise.")))
    if r.get("dicas"):
        E.append(_p("Orientações apresentadas no aplicativo", "h"))
        E.extend(_p(f"• {_e(dica)}") for dica in r["dicas"])

    # 4. clima
    fonte = (caso.get("fonte_clima") or {}).get("nome", "Open-Meteo.com")
    E.append(_p("4. Clima dos últimos 7 dias (regional)", "h"))
    if caso.get("clima_passado"):
        credito = ("Weather Data Provided by Visual Crossing · https://www.visualcrossing.com/"
                   if fonte == "Visual Crossing Weather" else "Open-Meteo.com · https://open-meteo.com/ (CC BY 4.0)")
        link_clima = "https://www.visualcrossing.com/" if fonte == "Visual Crossing Weather" else "https://open-meteo.com/"
        E.append(_p(f'<link href="{link_clima}">{_e(credito)}</link>', "m"))
        if caso.get("clima_desatualizado"):
            E.append(_p("Dados de contingência. Última atualização: " + _e(caso.get("clima_consultado_em")), "m"))
    dias = caso.get("clima_passado") or []
    if dias and fonte == "Visual Crossing Weather":
        E.append(_p("Histórico regional consultado para a triagem. Consulte os valores diários na interface do AquaVita."))
    elif dias:
        linhas = [[""] + [datetime.fromisoformat(d["data"]).strftime("%d/%m") for d in dias],
                  ["Mín/máx (°C)"] + [f"{_num(d.get('temperatura_min_c'))}/{_num(d.get('temperatura_max_c'))}" for d in dias],
                  ["Chuva (mm)"] + [_num(d.get("precipitacao_mm"), 1) for d in dias]]
        t = Table(linhas, colWidths=[26 * mm] + [152 * mm / len(dias)] * len(dias)); t.setStyle(TABELA)
        E += [t, _p("Histórico regional para a localização informada. A tabela não mede as condições da propriedade.", "m")]
    else:
        E.append(_p("Clima não disponível (cidade não informada ou serviço fora do ar)."))

    # 5. campos
    E.append(_p("5. Para o agrônomo preencher", "h"))
    camp = [["Doença / problema confirmado:", ""], ["Como foi confirmado (visual, lupa, laboratório):", ""],
            ["Recomendação:", ""], ["Nome e registro (CREA):", ""]]
    t = Table(camp, colWidths=[72 * mm, 106 * mm], rowHeights=[11 * mm] * 4)
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "AVTexto", 9), ("TEXTCOLOR", (0, 0), (-1, -1), TINTA),
                           ("LINEBELOW", (1, 0), (1, -1), 0.5, CINZA), ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    E.append(t)
    E += [Spacer(1, 10), _p(f"<b>Aviso:</b> {_e(h.get('aviso') or '')} {AVISO_FINAL}", "m"), _p(LICENCAS, "m")]
    doc.build(E)
    return saida.getvalue()
