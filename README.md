# RescueNet — v0.1 | RCM, Grupo 2

Protótipo académico de mensagens de emergência entre duas zonas. Comunicação HTTP local, SQLite independente por gateway, monitorização e failover para LoRa **simulado**. O Asterisk/Linphone é um serviço separado e não é iniciado por esta aplicação.

## 1. Demonstração no Windows (sem Raspberry Pi)

Requisitos: Python 3.10+ e navegador. Não é necessário instalar Flask para o modo de demonstração local.

1. Extrair o ZIP e abrir a pasta `RescueNet` no VS Code.
2. Abrir Terminal > New Terminal, confirmar que se está na pasta com `start_demo.py`.
3. Executar `py start_demo.py` (ou `python start_demo.py`).
4. Abrir http://127.0.0.1:5000 (Zona A) e http://127.0.0.1:5001 (Zona B), caso o navegador não abra automaticamente.
5. Para parar ambos os gateways, premir Ctrl+C no terminal. Os dados ficam em `runtime/`.

O modo de demonstração utiliza um servidor HTTP da biblioteca padrão de Python, restrito a localhost. A API e o motor são os mesmos usados pela opção Flask.

## 2. Ensaios de demonstração

| Ensaio | Procedimento | Resultado esperado |
|---|---|---|
| IP | Aguardar modo operacional em ambas as zonas e enviar de A para B | B recebe; A apresenta Entregue · ACK |
| Failover | Na zona A, desligar Ligação Mesh; aguardar três heartbeats falhados | Ambas as zonas mudam para LoRa simulado |
| LoRa | Enviar mensagem de B para A | Entrega por LoRa (sim.) com ACK |
| Blackout | Com Mesh desligada, desligar Canal LoRa em ambos os painéis; aguardar estado sem ligação | Nova mensagem permanece pendente localmente |
| Recuperação | Voltar a ligar a Mesh na zona A | Após dois heartbeats positivos, mensagens pendentes regressam ao canal IP |
| Retransmissão | Em caso de envio sem ACK, aguardar tentativas; clicar Reenviar fila depois de recuperar o canal | A fila retoma o envio, com os mesmos IDs |

As alterações dos controlos de simulação são locais ao gateway. Desligar a Mesh numa zona interrompe o HTTP entre ambas as zonas. O canal LoRa é emulado por ficheiros numa pasta partilhada localmente, não por ondas de rádio nem por um protocolo físico. Um ACK confirma persistência na base de dados de destino, não leitura humana. O limite de 120 bytes refere-se ao texto UTF-8, não ao tamanho total do futuro pacote rádio. Os limites físicos terão de ser revistos durante a integração.

Parâmetros iniciais: heartbeat a cada ~2 s (mais tempo de processamento), timeout HTTP de 1 s, 3 falhas para comutar e 2 sucessos para recuperar; 3 tentativas por ciclo, espaçadas de 4 s; depois fila persistente. O regresso a um canal disponível reativa a fila; se apenas o rádio remoto recuperar sem mudança de modo local, utilizar Reenviar fila. O RTT apresentado é o do HTTP heartbeat, não o RTT ICMP ou latência de voz. O estado LoRa não garante que o destino está acessível.

## 3. Testes automatizados

Na pasta raiz:

```powershell
py tests/test_integration.py
```

Ou `python3 tests/test_integration.py` em Linux. O teste utiliza as portas 18500 e 18501 e bases de dados temporárias. Não altera o histórico da demonstração.

## 4. Implementação com Flask em dois Raspberry Pi 4B

Esta etapa requer os IPs fixos e a comunicação Ethernet através da Mesh já validados. Copiar a pasta de projeto para cada Pi, com SCP ou outro método. Não copiar `runtime/` entre zonas. Com Internet temporária para instalar dependências:

```bash
cd ~/RescueNet
python3 -m venv .venv
source .venv/bin/activate
pip install -r application/requirements.txt
```

No Pi A:

```bash
python application/app.py --zone A --host 192.168.50.11 --port 5000 --peer http://192.168.50.12:5000
```

No Pi B:

```bash
python application/app.py --zone B --host 192.168.50.12 --port 5000 --peer http://192.168.50.11:5000
```

Usar o navegador no Wi-Fi RescueNet-A ou RescueNet-B para abrir o respetivo gateway (`http://192.168.50.11:5000` ou `http://192.168.50.12:5000`). Os dispositivos devem estar na sub-rede `192.168.50.0/24`. Se existir firewall, permitir TCP 5000 apenas na rede de teste. A opção Flask não foi executada no ambiente de criação porque a dependência não estava disponível; validar no Raspberry Pi antes da demonstração. No modo físico, LoRa está explicitamente indisponível e não há simulação. A próxima versão integrará PySerial e o firmware adequado ao modelo LILYGO. O servidor de desenvolvimento é para laboratório isolado; não expor à Internet. Não existe autenticação de operadores nem cifragem aplicacional nesta versão. Não usar em emergências reais.

## 5. Código e responsabilidades

- `application/core.py`: classe `Node`, estado da rede, heartbeat, filas, mensagens, SQLite, transporte HTTP e rádio emulado, ACK e API partilhada.
- `application/app.py`: argumentos de configuração e servidores Flask/preview. Cada processo corresponde a uma zona.
- `application/static/index.html`: estrutura e formulários da interface.
- `application/static/style.css`: identidade visual e layout responsivo.
- `application/static/script.js`: pedidos à API, renderização segura de texto e atualização a cada segundo.
- `start_demo.py`: arranca dois processos isolados, nas portas 5000 e 5001.
- `tests/test_integration.py`: ensaio automático de comunicação normal, duplicados, failover, blackout, recuperação e persistência.

### Fluxo do envio

`submit()` guarda a mensagem com ID UUID. `worker()` verifica a rede, recebe mensagens rádio e chama `process_queue()`. `process_queue()` escolhe SOS antes de mensagens normais, incrementa o contador de tentativas e envia pelo canal ativo. `receive()` valida a mensagem e usa o ID como chave primária: apenas uma cópia é guardada. Só após o commit devolve ACK. `acknowledge()` atualiza a origem para entregue. `heartbeat()` determina a mudança de modo e reativa mensagens não confirmadas quando aparece um caminho alternativo.

## 6. Trabalho a seguir

1. Validar Flask e HTTP nos dois Pi físicos.
2. Identificar exatamente a versão LILYGO LoRa32, chip rádio e pinout.
3. Implementar firmware e PySerial, substituindo o transporte simulado por frames reais.
4. Rever tamanho dos frames, parâmetros rádio autorizados e tempos de retransmissão.
5. Validar as chamadas SIP/VoIP separadamente; medir resultados reais de falhas, entrega e recuperação.
