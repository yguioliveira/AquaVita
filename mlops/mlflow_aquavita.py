"""
AquaVita · MLOps parte 2: registrar experimentos no MLflow (funciona no Colab, sem servidor).

Onde fica tudo: numa pasta do Google Drive (padrão: MyDrive/AquaVita_mlops/):
  mlflow.db          -> o "caderno" com parâmetros e métricas de cada treino (banco SQLite)
  mlflow_artefatos/  -> arquivos de cada treino (modelo .keras, matriz de confusão, CSVs)
O banco é copiado para /content enquanto o notebook roda e volta para o Drive em salvar() (SQLite direto
no Drive pode travar). Sem Drive, fica em /content e o notebook baixa um .zip no fim.

Uso no notebook:
    import mlflow_aquavita as mfa
    mfa.conectar()                         # monta o Drive e liga o MLflow
    with mfa.novo_treino("v4.6 ajuste fino", tags={"tipo": "retreino"}):
        mfa.registrar_parametros({...})
        mfa.registrar_historico(hist.history)          # curvas época a época
        mfa.registrar_teste_fotos(met, linhas)         # 21 fotos: certas/incertas/erradas + matriz
        mfa.registrar_arquivo("folha_boa_ruim_v4.6.keras", "modelo")
    mfa.salvar()                           # devolve o banco para o Drive
    mfa.tabela()                           # todos os treinos lado a lado
    mfa.abrir_painel()                     # tela do MLflow dentro do Colab
"""
import os, shutil, json, subprocess, tempfile, sqlite3
from pathlib import Path
from contextlib import closing

import mlflow

EXPERIMENTO = "AquaVita folha boa ou ruim"
PASTA_DRIVE_PADRAO = "/content/drive/MyDrive/AquaVita_mlops"
_ESTADO = {"pasta": None, "db_local": None}


def conectar(pasta=None, usar_drive=True):
    """Liga o MLflow. Devolve a pasta onde os registros ficam guardados."""
    if usar_drive and pasta is None:
        try:
            from google.colab import drive
            drive.mount("/content/drive")
            pasta = PASTA_DRIVE_PADRAO
        except Exception as erro:
            print(f"ℹ️  Sem Google Drive ({type(erro).__name__}): os registros ficam só nesta sessão; baixe o .zip no fim.")
    pasta = Path(pasta or os.environ.get("AQUAVITA_MLFLOW_DIR") or "saida/AquaVita_mlops").expanduser().resolve()
    artefatos = pasta / "mlflow_artefatos"
    artefatos.mkdir(parents=True, exist_ok=True)
    db_drive = pasta / "mlflow.db"
    temporario = tempfile.TemporaryDirectory(prefix="aquavita-mlflow-") if pasta.is_relative_to("/content/drive") else None
    db_local = Path(temporario.name) / "mlflow.db" if temporario else db_drive
    if temporario and db_drive.exists():
        shutil.copy2(db_drive, db_local)
    uri = f"sqlite:///{db_local.as_posix()}"
    _ESTADO.update(pasta=str(pasta), db_local=db_local, db_drive=db_drive, uri=uri, temporario=temporario)
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(EXPERIMENTO) is None:
        mlflow.create_experiment(EXPERIMENTO, artifact_location=artefatos.as_uri())
    mlflow.set_experiment(EXPERIMENTO)
    print(f"✅ MLflow ligado. Registros em: {pasta}")
    return str(pasta)


def fotos_de_teste(destino=None, arquivo_zip=None):
    """As 21 fotos de teste: usa a cópia do Drive (AquaVita_mlops/fotomorangos.zip) ou pede o upload uma vez.
    Ficam só no SEU Drive (privado); nunca vão para o MLflow nem para o GitHub abertas."""
    import zipfile
    pasta = _ESTADO.get("pasta") or "."
    zip_drive = os.fspath(arquivo_zip or os.path.join(pasta, "fotomorangos.zip"))
    destino = Path(destino or Path(pasta) / "fotos_teste").resolve()
    if not os.path.exists(zip_drive):
        if arquivo_zip:
            raise FileNotFoundError(zip_drive)
        try:
            from google.colab import files
        except Exception:
            print(f"Coloque o fotomorangos.zip em {zip_drive}")
            return None
        print("📤 Escolha o fotomorangos.zip (as 21 fotos de teste). Só precisa fazer isso uma vez: fica no seu Drive.")
        enviados = files.upload()
        if not enviados:
            return None
        nome, conteudo = next(iter(enviados.items()))
        with open(zip_drive, "wb") as f:
            f.write(conteudo)
    with zipfile.ZipFile(zip_drive) as z:
        membros = z.infolist()
        if len(membros) > 1000 or sum(m.file_size for m in membros) > 250 * 1024 * 1024:
            raise ValueError("O ZIP de avaliação excede os limites de extração.")
        for membro in membros:
            nome = membro.filename.replace("\\", "/")
            caminho = Path(nome)
            if caminho.is_absolute() or ".." in caminho.parts or ":" in nome:
                raise ValueError("O ZIP de avaliação contém um caminho inválido.")
            if not (destino / caminho).resolve().is_relative_to(destino):
                raise ValueError("O caminho do arquivo sai do diretório de avaliação.")
        destino.mkdir(parents=True, exist_ok=True)
        z.extractall(destino)
    print(f"✅ Fotos de teste prontas em {destino}")
    return str(destino)


def novo_treino(nome, tags=None):
    """Abre um 'run' (um treino ou um teste). Use com 'with'."""
    return mlflow.start_run(run_name=nome, tags=tags or {})


def registrar_parametros(params):
    plano = {}
    for k, v in params.items():
        plano[k] = json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list, tuple)) else v
    mlflow.log_params(plano)


def registrar_historico(history):
    """history = hist.history do Keras: perda e acurácia de treino e validação a cada época."""
    for nome, valores in history.items():
        for epoca, v in enumerate(valores):
            mlflow.log_metric(nome, float(v), step=epoca)
    mlflow.log_metric("epocas_treinadas", len(next(iter(history.values()), [])))


def _figura_matriz(matriz, titulo):
    import matplotlib
    import matplotlib.pyplot as plt
    linhas = ["folha_boa", "folha_ruim"]
    colunas = ["folha_boa", "folha_ruim", "incerto"]
    dados = [[matriz[e][p] for p in colunas] for e in linhas]
    fig, ax = plt.subplots(figsize=(5, 3.2))
    ax.imshow(dados, cmap="Greens")
    for i in range(2):
        for j in range(3):
            cor = "red" if (i == 1 and j == 0 and dados[i][j]) else "black"
            ax.text(j, i, dados[i][j], ha="center", va="center", fontsize=14, color=cor, weight="bold")
    ax.set_xticks(range(3), colunas); ax.set_yticks(range(2), linhas)
    ax.set_xlabel("a rede disse"); ax.set_ylabel("esperado"); ax.set_title(titulo, fontsize=10)
    fig.tight_layout()
    return fig


def registrar_teste_fotos(met, linhas, prefixo="fotos21"):
    """Métricas do teste nas fotos do grupo (vem de avaliar_fotos.metricas) + matriz de confusão + CSV por foto."""
    import matplotlib.pyplot as plt
    for k, v in met.items():
        if isinstance(v, (int, float)):
            mlflow.log_metric(f"{prefixo}_{k}", float(v))
    fig = _figura_matriz(met["matriz_confusao"], f"{met['fotos']} fotos: {met['certas']} certas, {met['incertas']} incertas, {met['erradas']} erradas")
    mlflow.log_figure(fig, f"{prefixo}_matriz_confusao.png")
    plt.close(fig)
    mlflow.log_dict({"metricas": met, "por_foto": linhas}, f"{prefixo}_resultado.json")
    mlflow.set_tag("doenca_passou", "SIM" if met["doencas_passaram"] else "não")


def registrar_arquivo(caminho, pasta=None):
    mlflow.log_artifact(caminho, artifact_path=pasta)


def salvar():
    """Devolve o banco para o Drive (rode no fim). Sem Drive, baixa um .zip com tudo."""
    db_local, db_drive = _ESTADO.get("db_local"), _ESTADO.get("db_drive")
    if not db_local:
        print("Rode conectar() antes.")
        return
    if db_drive != db_local:
        with closing(sqlite3.connect(db_local)) as origem, closing(sqlite3.connect(db_drive)) as destino:
            origem.backup(destino)
    pasta = Path(_ESTADO["pasta"])
    if not pasta.is_relative_to("/content/drive"):
        from zipfile import ZipFile, ZIP_DEFLATED
        arq = str(pasta.with_name(pasta.name + ".zip"))
        with tempfile.TemporaryDirectory(prefix="aquavita-backup-") as temporario:
            copia = Path(temporario) / "mlflow.db"
            with closing(sqlite3.connect(db_local)) as origem, closing(sqlite3.connect(copia)) as destino:
                origem.backup(destino)
            with ZipFile(arq, "w", compression=ZIP_DEFLATED) as pacote:
                pacote.write(copia, "mlflow.db")
                for item in (pasta / "mlflow_artefatos").rglob("*"):
                    if item.is_file() and item.resolve().is_relative_to(pasta):
                        pacote.write(item, item.relative_to(pasta))
        try:
            from google.colab import files
            files.download(arq)
        except Exception:
            pass
        print(f"💾 Registros exportados para {arq}.")
        return arq
    else:
        print(f"💾 Registros salvos no Drive: {pasta}")


def tabela(colunas=None):
    """Todos os treinos lado a lado, do mais novo para o mais velho."""
    import pandas as pd
    df = mlflow.search_runs(experiment_names=[EXPERIMENTO], order_by=["attributes.start_time DESC"])
    if df.empty:
        print("Nenhum treino registrado ainda.")
        return df
    colunas = colunas or ["tags.mlflow.runName", "start_time", "tags.status", "tags.doenca_passou",
                          "metrics.fotos21_certas", "metrics.fotos21_incertas", "metrics.fotos21_erradas",
                          "metrics.fotos21_doencas_passaram", "metrics.fotos21_alarmes_falsos",
                          "metrics.teste_acuracia", "metrics.teste_recall_ruim", "params.versao"]
    colunas = [c for c in colunas if c in df.columns]
    t = df[colunas].copy()
    t.columns = [c.split(".", 1)[-1].replace("mlflow.runName", "treino") for c in colunas]
    return t


def abrir_painel(porta=5000):
    """Abre a tela do MLflow numa janela do Colab (gráficos, comparação, arquivos)."""
    if "uri" not in _ESTADO:
        raise RuntimeError("Rode conectar() antes de abrir o painel.")
    processo = subprocess.Popen(["mlflow", "ui", "--backend-store-uri", _ESTADO["uri"],
                                 "--port", str(porta), "--host", "127.0.0.1"])
    print(f"Abra http://127.0.0.1:{porta} quando o MLflow concluir a inicialização.")
    return processo
