from aquavita import memoria


def test_cgroup_total_e_menor_limite_de_ancestrais(tmp_path):
    proc, cg = tmp_path / "proc", tmp_path / "cgroup"
    (proc / "self").mkdir(parents=True)
    (proc / "self/cgroup").write_text("0::/unidade/worker\n", encoding="ascii")
    unidade, worker = cg / "unidade", cg / "unidade/worker"
    worker.mkdir(parents=True)
    for pasta, limite, usado in ((cg, "max", "510000001"), (unidade, "512000000", "421000000"),
                                (worker, "800000000", "380000000")):
        (pasta / "memory.max").write_text(limite, encoding="ascii")
        (pasta / "memory.current").write_text(usado, encoding="ascii")
    assert memoria.leitor_linux(proc, cg)() == (421_000_000, 512_000_000, "cgroup")


def test_cgroup_v1_e_fallback_rss(tmp_path):
    proc, cg = tmp_path / "proc", tmp_path / "cgroup"
    (proc / "self").mkdir(parents=True)
    (proc / "self/cgroup").write_text("5:memory:/servico\n", encoding="ascii")
    pasta = cg / "memory/servico"
    pasta.mkdir(parents=True)
    (pasta / "memory.usage_in_bytes").write_text("400000000", encoding="ascii")
    (pasta / "memory.limit_in_bytes").write_text("512000000", encoding="ascii")
    assert memoria.leitor_linux(proc, cg)() == (400_000_000, 512_000_000, "cgroup")
    (proc / "self/status").write_text("VmRSS:\t12345 kB\n", encoding="ascii")
    assert memoria.leitor_linux(proc, tmp_path / "ausente")() == (12345 * 1024, None, "rss")


def test_admissao_drenagem_e_uma_recuperacao(monkeypatch):
    tempo, uso, eventos = [0], [350 * memoria.MB], []
    monkeypatch.setattr(memoria, "liberar_heap", lambda: eventos.append("heap"))
    controle = memoria.ControleMemoria(lambda: (uso[0], None, "simulado"), reiniciar=True,
        limpar=lambda: eventos.append("limpeza"), recuperar=lambda: eventos.append("recuperacao"),
        relogio=lambda: tempo[0])
    assert controle.entrar(20 * memoria.MB) and not controle.entrar(20 * memoria.MB)
    controle.sair(True)
    uso[0] = 406 * memoria.MB
    tempo[0] = 25
    controle.verificar()
    assert controle.nivel == "alerta" and "heap" in eventos
    uso[0] = 463 * memoria.MB
    assert not controle.entrar(5 * memoria.MB)
    uso[0], tempo[0] = 350 * memoria.MB, 61
    assert controle.entrar(20 * memoria.MB)
    uso[0], tempo[0] = 483 * memoria.MB, 65
    controle.verificar()
    tempo[0] = 74
    controle.verificar()
    assert controle.drenando and "recuperacao" not in eventos
    controle.sair(True)
    assert "recuperacao" not in eventos
    tempo[0] = 77
    controle.verificar()
    controle.verificar()
    assert eventos.count("recuperacao") == 1


def test_memoria_alta_ao_subir_nao_cria_ciclo(monkeypatch):
    tempo, eventos = [0], []
    monkeypatch.setattr(memoria, "liberar_heap", lambda: None)
    controle = memoria.ControleMemoria(lambda: (490 * memoria.MB, None, "simulado"), reiniciar=True,
        recuperar=lambda: eventos.append("reinicio"), relogio=lambda: tempo[0])
    for instante in (0, 30, 90, 120):
        tempo[0] = instante
        assert not controle.entrar(5 * memoria.MB)
    assert not eventos and not controle.drenando


def test_remocao_de_estado_expirado_e_protecao_de_operacao(servidor, monkeypatch):
    from cultivo_v151 import AgenteCultivoTools
    from test_validacao_final import arquivo_foto
    cliente, app = servidor
    agente = AgenteCultivoTools()
    monkeypatch.setattr(app, "AGENTE", agente)
    agora = app._agora()
    antigo = agora - 2000
    app.CASOS["expirado"] = {"expira": agora - 5}
    app.CASOS["vigente"] = {"expira": agora + 5}
    app.CASOS_FOTO["expirado"] = {"criado": antigo}
    app.VISUAIS["expirado"] = (antigo, {})
    agente._conversas["expirada"] = (antigo, ["dados"])
    app.limpar_expirados()
    assert list(app.CASOS) == ["vigente"]
    assert not app.VISUAIS and not app.CASOS_FOTO and not agente._conversas
    controle = memoria.ControleMemoria(lambda: (350 * memoria.MB, None, "simulado"))
    monkeypatch.setattr(app, "MEMORIA", controle)
    assert controle.entrar(1)
    r = cliente.post("/analisar", data={"foto": (arquivo_foto(), "foto.jpg")})
    assert r.status_code == 503 and r.json["codigo"] == "capacidade_temporaria" and "Retry-After" in r.headers
    assert cliente.get("/prontidao").status_code == 200
    controle.sair(True)
    r = cliente.post("/analisar", data={"foto": (arquivo_foto(), "foto.jpg")})
    assert r.status_code == 200 and not controle.ocupado


def test_cache_inativo_cgroup_nao_confundido_com_memoria_de_trabalho(tmp_path):
    proc, cg = tmp_path / "proc", tmp_path / "cgroup"
    (proc / "self").mkdir(parents=True)
    (proc / "self/cgroup").write_text("0::/\n", encoding="ascii")
    (proc / "self/status").write_text("VmRSS:\t300000 kB\n", encoding="ascii")
    cg.mkdir()
    (cg / "memory.max").write_text("536870912", encoding="ascii")
    (cg / "memory.current").write_text("534421504", encoding="ascii")
    stat = cg / "memory.stat"
    stat.write_text("inactive_file 150000000\nactive_file 30000000\nanon 310000000\n", encoding="ascii")
    leitor = memoria.leitor_linux(proc, cg)
    assert leitor() == (534421504, 536870912, "cgroup")
    controle = memoria.ControleMemoria(leitor)
    assert controle.pronto()
    assert controle.cabe(22 * memoria.MB, admissao=True)
    assert controle.medida() == {"memoria_cgroup_mb": 534.4, "memoria_trabalho_mb": 384.4,
                                 "memoria_cache_inativo_mb": 150.0, "memoria_rss_mb": 307.2, "memoria_anon_mb": 310.0}
    # Não descontar cache ativo, nem presumir cache quando a estatística não existe.
    stat.write_text("active_file 150000000\n", encoding="ascii")
    assert not controle.pronto()
    assert not controle.cabe(14 * memoria.MB, admissao=True)


def test_recuperacao_armada_antes_da_primeira_operacao(monkeypatch):
    tempo, uso, eventos = [0], [350 * memoria.MB], []
    monkeypatch.setattr(memoria, "liberar_heap", lambda: None)
    controle = memoria.ControleMemoria(lambda: (uso[0], None, "simulado"), reiniciar=True,
        recuperar=lambda: eventos.append("reinicio"), relogio=lambda: tempo[0])
    controle.verificar()
    assert controle.armado and controle.pronto()
    uso[0], tempo[0] = 490 * memoria.MB, 61
    controle.verificar()
    assert not controle.pronto()
    tempo[0] = 70
    controle.verificar()
    controle.verificar()
    assert eventos == ["reinicio"]


def test_prontidao_reflete_bloqueio_de_memoria(servidor, monkeypatch):
    cliente, app = servidor
    uso = [490 * memoria.MB]
    controle = memoria.ControleMemoria(lambda: (uso[0], None, "simulado"))
    monkeypatch.setattr(app, "MEMORIA", controle)
    r = cliente.get("/prontidao")
    assert r.status_code == 503 and r.json == {"ok": False}
    uso[0] = 350 * memoria.MB
    r = cliente.get("/prontidao")
    assert r.status_code == 200 and r.json == {"ok": True}


def test_pressao_persistente_ociosa_recupera_so_depois_de_estar_saudavel(monkeypatch):
    from aquavita import memoria
    uso, agora, recuperacoes = [460_000_000], [0], []
    monkeypatch.setattr(memoria, "liberar_heap", lambda: None)
    controle = memoria.ControleMemoria(lambda: (uso[0], None, "simulado"), reiniciar=True,
                                       relogio=lambda: agora[0], recuperar=lambda: recuperacoes.append(True))
    controle.verificar()
    agora[0] = 70
    controle.verificar()
    assert not recuperacoes and not controle.pronto()
    uso[0] = 350_000_000
    controle.verificar()
    assert controle.pronto()
    uso[0] = 460_000_000
    controle.verificar()
    agora[0] = 129
    controle.verificar()
    assert not recuperacoes
    agora[0] = 130
    controle.verificar()
    controle.verificar()
    assert recuperacoes == [True]
