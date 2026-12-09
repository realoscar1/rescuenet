# RescueNet Radio — firmware

`RescueNet_Radio/RescueNet_Radio.ino` é uma referência do firmware próprio para LILYGO T3 V3.0 TCXO (SX1276), com a mesma interface série do firmware v0.2 que comunicou no laboratório. Esta revisão v0.2.1 ainda não foi compilada nem carregada nos módulos. Não é necessário reprogramar os módulos para testar a aplicação v0.2: o adaptador Python é compatível com as linhas já testadas.

Arduino IDE: ESP32 Dev Module; RadioLib com `ConfigLoRa_t`, Adafruit GFX e Adafruit SSD1306. Selecionar `NODE_ID` A ou B antes do upload, usar antena adequada e a mesma configuração de rádio nos dois. Série: 115200 baud, LF. O firmware mostra texto manual no OLED; os frames estruturados RCP são apresentados como eventos, e a mensagem completa aparece no dashboard.

Configuração: 868,3 MHz, BW 125 kHz, SF7, CR 4/5, preâmbulo 8, potência 5 dBm, sync word 0x12. O firmware de referência aguarda 35 s após boot e após cada transmissão, incluindo DATA/ACK. O adaptador Python aplica também uma guarda de 35 s, mesmo se o firmware antigo usa 20 s. Não reduzir este limite sem verificar o tempo no ar, a configuração efetiva, a potência radiada e as regras aplicáveis. Não reiniciar os módulos para contornar a guarda. O modo manual e a aplicação não devem utilizar a mesma porta em simultâneo.

A transmissão local TX não é uma confirmação de entrega. O ACK de aplicação é produzido pelo Raspberry Pi remoto após gravação SQLite. Sem cifragem/autenticação aplicacional: protótipo académico isolado, não utilizar para emergências reais.
