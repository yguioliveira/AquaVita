# Acesso público opcional com ngrok

Este projeto **já roda diretamente em Python**, sem Colab. O túnel ngrok é opcional, destinado a demonstrações temporárias; **não é implantação de produção**.

## Pré-requisitos

1. Siga o README principal e execute o AquaVita localmente: `python app.py`.
2. Verifique `http://127.0.0.1:8000/saude`. Deve retornar JSON com `"ok":true`.
3. Crie uma conta no ngrok e obtenha seu authtoken. **Nunca inclua o token no Git, no notebook, em capturas de tela ou na interface.** Se já foi exposto, revogue-o e emita outro.
4. Instale a dependência opcional: `python -m pip install -r requirements-tunel.txt`.

## Abrir o túnel

Em **outro terminal**, com o servidor ainda ativo:

**PowerShell**
```powershell
$env:NGROK_AUTHTOKEN = "TOKEN_OBTIDO_NO_NGROK"
python scripts/tunel.py
```

**Linux/macOS**
```bash
export NGROK_AUTHTOKEN="TOKEN_OBTIDO_NO_NGROK"
python scripts/tunel.py
```

O script verifica `/saude` local e publicamente e imprime o link, que costuma ter o formato `https://...ngrok-free.dev/`. Mantenha o segundo terminal aberto durante o teste e encerre com Ctrl+C.

O uso do ngrok tem restrições conforme o plano. A primeira visita de um navegador pode exibir uma página de aviso; isso é diferente da interface do AquaVita.

## Cuidados

- O aplicativo **não possui autenticação de visitantes**. Um link público expõe sua interface e seus endpoints a qualquer pessoa que tiver o endereço.
- Serviços de proxy/túnel podem ser bloqueados por firewalls institucionais, como FortiGate. Respeite as políticas da rede; não tente contorná-las.
- A URL é temporária e depende do servidor e do túnel permanecerem rodando.
- A implantação permanente exige revisão de autenticação, limites de requisição, privacidade, LGPD, segurança e termos/licenças dos dados e do modelo.

## Diagnóstico

- Local `/saude` retorna 200, mas o túnel falha: verifique conta/token e restrições do provedor.
- `/saude` pelo endereço público retorna JSON 200, mas navegador fica em branco: cheque Console/Network e políticas da rede ou do navegador.
- Se a rede bloqueia o domínio/protocolo, teste somente em rede **na qual o serviço seja permitido**, ou peça liberação à TI.
