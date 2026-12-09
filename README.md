# RescueNet — v0.2 | RCM, Grupo 2

Protótipo académico de mensagens de emergência entre duas zonas. Comunicação HTTP local, SQLite independente por gateway, monitorização e failover para LoRa físico por USB/Serial ou simulado no modo de demonstração. O Asterisk/Linphone é um serviço separado e não é iniciado por esta aplicação.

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

Parâmetros iniciais: heartbeat a cada ~2 s (mais tempo de processamento), timeout HTTP de 1 s, 3 falhas para comutar e 2 sucessos para recuperar; 3 tentativas por ciclo, espaçadas de 4 s no transporte IP/simulado; no rádio físico, o timeout de ACK é de 240 s (mais 7 s na zona B); depois fila persistente. O regresso a um canal disponível reativa a fila; se apenas o rádio remoto recuperar sem mudança de modo local, utilizar Reenviar fila. O RTT apresentado é o do HTTP heartbeat, não o RTT ICMP ou latência de voz. O estado LoRa não garante que o destino está acessível.

## 3. Testes automatizados

Na pasta raiz:

```powershell
py tests/test_integration.py
```

Ou `python3 tests/test_integration.py` em Linux. O teste utiliza as portas 18500 e 18501 e bases de dados temporárias. Não altera o histórico da demonstração.

## 4. Implementação com Flask em dois Raspberry Pi 4B

Esta etapa requer os IPs fixos e a comunicação Ethernet através da Mesh já validados. Clonar o repositório público ou atualizar a cópia existente com `git pull`. Também é possível copiar a pasta via SCP. Não copiar `runtime/` entre zonas. Com Internet temporária para instalar dependências:

```bash
cd ~/rescuenet
python3 -m venv .venv
source .venv/bin/activate
pip install -r application/requirements.txt
```

No Pi A:

```bash
python application/app.py --zone A --host 192.168.50.11 --port 5000 --peer http://192.168.50.12:5000 --radio-port auto
```

No Pi B:

```bash
python application/app.py --zone B --host 192.168.50.12 --port 5000 --peer http://192.168.50.11:5000 --radio-port auto
```

Usar o navegador no Wi-Fi RescueNet-A ou RescueNet-B para abrir o respetivo gateway (`http://192.168.50.11:5000` ou `http://192.168.50.12:5000`). Os dispositivos devem estar na sub-rede `192.168.50.0/24`. Se existir firewall, permitir TCP 5000 apenas na rede de teste. O Flask e a integração USB física ainda precisam de ser validados nos Raspberry Pis. No modo físico não há simulação: LoRa só está disponível localmente quando a porta série abre sem erro de firmware conhecido. Isso não comprova alcance remoto. O servidor de desenvolvimento é para laboratório isolado; não expor à Internet. Não existe autenticação de operadores nem cifragem aplicacional nesta versão. Não usar em emergências reais.

## 5. Código e responsabilidades

- `application/core.py`: classe `Node`, estado da rede, heartbeat, filas, mensagens, SQLite, transporte HTTP, ACK, seleção do canal e API partilhada.
- `application/lora.py`: transporte físico, protocolo RCP, reassemblagem, ligação série e cooldown.
- `firmware/`: código Arduino de referência e instruções.
- `application/app.py`: argumentos de configuração e servidores Flask/preview. Cada processo corresponde a uma zona.
- `application/static/index.html`: estrutura e formulários da interface.
- `application/static/style.css`: identidade visual e layout responsivo.
- `application/static/script.js`: pedidos à API, renderização segura de texto e atualização a cada segundo.
- `start_demo.py`: arranca dois processos isolados, nas portas 5000 e 5001.
- `tests/test_integration.py`: ensaio automático de comunicação normal, duplicados, failover, blackout, recuperação e persistência.

### Fluxo do envio

`submit()` guarda a mensagem com ID UUID. `worker()` verifica a rede, recebe mensagens rádio e chama `process_queue()`. `process_queue()` escolhe SOS antes de mensagens normais, incrementa o contador de tentativas e envia pelo canal ativo. `receive()` valida a mensagem e usa o ID como chave primária: apenas uma cópia é guardada. Só após o commit devolve ACK. `acknowledge()` atualiza a origem para entregue. `heartbeat()` determina a mudança de modo e reativa mensagens não confirmadas quando aparece um caminho alternativo.

## 6. LoRa físico — instalação e testes no laboratório

O adaptador é compatível com o firmware v0.2 testado nos dois LILYGO (linhas `TX|RN|A|...`, `RX|RN|B|...`, `RSSI|...`, `SNR|...`). Não é necessário reprogramar os módulos para o primeiro teste. O firmware de referência v0.2.1 está em `firmware/` e ainda precisa de compilação/validação no Arduino IDE.

Em ambos os Pi, com Internet temporária e dentro da pasta do projeto:

```bash
cd ~/rescuenet
git pull --ff-only
source .venv/bin/activate
pip install -r application/requirements.txt
python -c "import serial; print(serial.__version__)"
```

Ligar o LILYGO A ao Pi A e B ao Pi B, com antenas adequadas, através de cabos USB de dados. Confirmar:

```bash
lsusb
python -m serial.tools.list_ports -v
ls -l /dev/serial/by-id/
```

Se houver erro de permissões, `sudo usermod -aG dialout $USER`, terminar a sessão e voltar a entrar. Se quiseres confirmar a transmissão manual, usa `python -m serial.tools.miniterm /dev/ttyUSB0 115200 --eol LF` substituindo pela porta real; sair com Ctrl+] antes de iniciar Flask. Não usar Arduino Serial Monitor/miniterm em simultâneo com Flask. Para seleção automática, apenas uma porta USB série deve estar disponível; se houver várias, usar `--radio-port /dev/serial/by-id/...` (ou a porta identificada). `--radio-port off` desativa o rádio físico. É possível iniciar a aplicação sem cabos: a deteção é repetida a cada 5 s; o dashboard mostrará USB indisponível até abrir a porta.

Arrancar os gateways com os comandos da secção 4. Verificar os dois dashboards. Primeiro enviar uma mensagem por Mesh e confirmar ACK. Depois interromper ambos os caminhos WDS entre as zonas mantendo os routers de acesso, Pis e telemóveis ligados. Confirmar que não existe um caminho IP alternativo (incluindo Wi-Fi de administração). O heartbeat deteta três falhas consecutivas. Se o rádio local estiver disponível, o modo muda para LoRa. Enviar uma mensagem curta, observar a receção no dashboard remoto e aguardar ACK no dashboard de origem. Testar no sentido inverso. Restaurar a Mesh e confirmar que o modo regressa após dois heartbeats positivos.

### RCP e tempo de transmissão

Cada frame USB tem no máximo 120 bytes, aos quais o firmware acrescenta `RN|A|` ou `RN|B|`. Dados: `D|id|prioridade|índice|total|timestamp_hex|base64`. Confirmação: `K|id`. O UUID mantém-se em todas as tentativas e em ambos os transportes; o destino reagrupa até três fragmentos UTF-8/base64, guarda a mensagem SQLite e só depois envia ACK. Base64 é codificação, não cifragem. Os fragmentos incompletos têm retenção em RAM limitada; a mensagem de origem e mensagens completas no destino persistem em SQLite. Perder o ACK não implica perder a mensagem: o reenvio com o mesmo ID não cria duplicados.

O adaptador Python aguarda pelo menos 35 s após cada emissão e após abertura da porta USB, incluindo ACK e retransmissões. É uma escolha conservadora para os parâmetros de rádio atuais, não uma certificação regulamentar; a versão de firmware de referência aplica a mesma guarda, mas os módulos de laboratório podem ainda ter 20 s no firmware. Não enviar manualmente em paralelo com o gateway. Um texto de 120 bytes UTF-8 pode ocupar três transmissões e levar mais de um minuto; usar mensagens curtas no primeiro ensaio. A fila não conta novas tentativas enquanto os fragmentos ainda estão pendentes. ACK físico tem timeout inicial de 240 s (zona B: 247 s) e até três ciclos de envio; mensagens sem confirmação ficam guardadas e podem ser reenviadas com o botão Reenviar fila. O retorno à Mesh reativa a fila automaticamente.

A topologia no dashboard é conceptual; o modo LoRa indica a disponibilidade da porta local, não uma prova de conectividade remota. RSSI e SNR correspondem ao último pacote recebido, e a idade dessa medição é apresentada no painel. O firmware mostra texto manual no OLED; os frames RCP estruturados podem aparecer codificados no firmware antigo, sendo o texto completo apresentado na interface web.

## 7. Validação e limites

```bash
python tests/test_radio.py
python tests/test_integration.py
```

O primeiro ensaio utiliza portas série virtuais e um relógio simulado: fragmentação, UTF-8, ACK após armazenamento, perda de ACK, retransmissão, deduplicação, cooldown, deteção de zona errada e reconexão. O segundo preserva a simulação original e verifica HTTP, failover, fila e recuperação. A execução física com LILYGO e Flask deve ser validada no laboratório; não há medições de RF reais nestes testes. O meio rádio não está autenticado/cifrado e o sistema não deve ser utilizado em emergências reais. Asterisk permanece independente.
