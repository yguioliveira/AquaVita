"""Abre túnel ngrok para uma instância local do AquaVita já iniciada.

Uso:
  pip install -r requirements-tunel.txt
  export NGROK_AUTHTOKEN=...     # Linux/macOS
  python scripts/tunel.py

O ngrok expõe o aplicativo sem autenticação própria. Use somente em redes
autorizadas e não compartilhe links contendo dados privados.
"""
import os
import time
import urllib.request

from pyngrok import ngrok

port = int(os.getenv("PORT", "8000"))
with urllib.request.urlopen(f"http://127.0.0.1:{port}/saude", timeout=10) as resposta:
    if resposta.status != 200:
        raise SystemExit("O servidor AquaVita não respondeu corretamente.")

token = os.getenv("NGROK_AUTHTOKEN")
if not token:
    raise SystemExit("Defina NGROK_AUTHTOKEN como variável de ambiente.")

ngrok.set_auth_token(token)
tunel = ngrok.connect(port, "http")
try:
    pedido = urllib.request.Request(
        tunel.public_url + "/saude",
        headers={"ngrok-skip-browser-warning": "true"},
    )
    with urllib.request.urlopen(pedido, timeout=20) as resposta:
        print("Saúde pública:", resposta.status)
    print("AquaVita público:", tunel.public_url)
    print("Pressione Ctrl+C para encerrar o túnel.")
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    ngrok.disconnect(tunel.public_url)
    ngrok.kill()
