import hashlib
import json
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]


def test_ativos_embutidos_preservados():
    origem = json.loads((RAIZ / "docs/origem-colab.json").read_text(encoding="utf-8"))
    ativos = {p: m for p, m in origem["arquivos"].items() if m["origem"] == "arquivo_embutido"}
    assert len(ativos) == 25
    for caminho, meta in ativos.items():
        assert hashlib.sha256((RAIZ / caminho).read_bytes()).hexdigest() == meta["sha256_original"], caminho


def test_dois_indices_com_contrato_original():
    from cultivo_v151 import carregar_indices
    indices = carregar_indices({"geral": RAIZ / "base_rag", "doencas": RAIZ / "base_doencas"})
    assert {k: len(v["chunks"]) for k, v in indices.items()} == {"geral": 73, "doencas": 21}
    assert all(v["embeddings"].shape[1] == 768 for v in indices.values())
    assert not indices["geral"]["embeddings"].flags.writeable


def test_modelo_real_executa_em_cpu(modelo_real):
    # Imagem sintética: confere execução, não acurácia de diagnóstico.
    resultado = modelo_real["modelo"](np.zeros((1, 128, 128, 3), dtype=np.float32), training=False).numpy()
    assert np.isfinite(resultado).all()
    assert ((resultado >= 0) & (resultado <= 1)).all()


def test_rag_lexical_sem_chave():
    from rag_heatmap import BaseDoencas, ranquear
    base = BaseDoencas(RAIZ / "base_doencas")
    top, metodo, aviso = ranquear(base, "Folha com pó branco, micélio pulverulento e margens enroladas para cima")
    assert metodo == "lexical"
    assert aviso is None
    assert len(top) == 3
    assert any("oídio" in h["doenca_ou_fator"].lower() for h in top)
    assert all(h["fonte"].startswith("https://") for h in top)


def test_dotenv_nao_sobrescreve_ambiente(tmp_path, monkeypatch):
    from configuracao_local import carregar_ambiente
    arquivo = tmp_path / ".env"
    arquivo.write_text("AQUAVITA_TESTE=arquivo\n", encoding="utf-8")
    monkeypatch.setenv("AQUAVITA_TESTE", "processo")
    carregar_ambiente(arquivo)
    import os
    assert os.environ["AQUAVITA_TESTE"] == "processo"
