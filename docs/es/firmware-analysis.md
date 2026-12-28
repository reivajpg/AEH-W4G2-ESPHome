# Ingeniería inversa del firmware original del AEH-W4G2 (`S1798.6.03.08.CM`)

🌐 [English](../firmware-analysis.md) | **Español**

Este documento recoge los hallazgos técnicos extraídos directamente de la copia de seguridad de la memoria flash (**1 MiB**) y del **eFuse (256 B)** de un módulo **Hisense / Daitsu AEH-W4G2**.

> Todos los identificadores privados del dispositivo (MAC, `phone_id`, `serial_no`, `WID`, `PUB key` y credenciales Wi-Fi) han sido omitidos o anonimizados.

---

## 1. Mapa de la memoria Flash (1 MiB / `0x100000`)

El módulo integra un SoC **Realtek RTL8710BL** (`CHIPID = 0xF7` en eFuse `0xF8`, familia AmebaZ / `RTL8710B`) con una flash SPI de **1 MiB** (`JEDEC C8 40 14`, GigaDevice GD25Q80).

| Rango Flash | Tamaño | Contenido | Detalles verificados en el dump |
|---|---:|---|---|
| `0x000000 – 0x001FFF` | 8 KiB | **Bootloader (`IMG1`)** | Firma `99 99 96 96 3F CC 66 FC`, tamaño `0x0D3C`, XIP `0x08000020` |
| `0x009000 – 0x009FFF` | 4 KiB | **System Data** | `OTA2 ADDR = 0x08080000` (`0x009000`), `OTAx SELE = 0xFFFFFFFC` (`0x009004` → selecciona `OTA1`) |
| `0x00B000 – 0x078FFF` | 440 KiB | **Firmware activo (`OTA1` / `IMG2`)** | Firma `81958711`, XIP `0x0800B020`, segmento RAM `8544 B` en `0x076868 → 0x10005000` (`RTKWin`). Versión **`S1798.6.03.08.CM`** (compilada `Dec 8 2023`) |
| `0x07F000 – 0x07FFFF` | 4 KiB | **Datos Wi-Fi / calibración** | Sector auxiliar previo a `OTA2` |
| `0x080000 – 0x0D6FFF` | 348 KiB | **Firmware secundario (`OTA2` / `IMG2`)** | Firma `81958711`, XIP `0x08080020`, imagen anterior de fábrica (~2020) |
| `0x0F5000 – 0x0F7FFF` | 12 KiB | **NVRAM Hisense** | `phone_id`, `serial_no`, servidor cloud (`ac-eu-link.hijuconn.com:443`), `WID`, `PUB key`, credenciales Wi-Fi |

### Estructura del eFuse (256 B)

- `0x00 – 0x0F`: Configuración de RF/chip y MAC base Realtek (`00:E0:4C:...`).
- `0x12 – 0x17`: Dirección MAC activa del módulo (OUI `50:BA:02:...`).
- `0x18 – 0x2A`: Tablas de calibración de potencia TX Wi-Fi.
- `0xF8`: `0xF7` → **`CHIPID = 0x000000F7` (`RTL8710BL`)**.

> **Conclusión para ESPHome:** la partición OTA útil es de **468 KiB (`479.232 B`)**. Debe usarse siempre `board: generic-rtl8710bn-2mb-468k` (nunca perfiles de `788k`) y mantener el binario por debajo de 468 KiB para conservar actualizaciones OTA.

---

## 2. Pines UART y control RS-485 verificados en código máquina

Del desensamblado ARM Thumb-2 de `OTA1` (`0x067FAC – 0x06803C` y `0x06652C – 0x06662E`) se confirman **exactamente** los pines y parámetros que utiliza el firmware oficial del fabricante:

### 2.1. Inicialización UART (`Flash 0x067FE4`)

```c
// Reconstrucción exacta de 0x067FF6..0x06801C (PinNames AmebaZ: PORT_A = 0x00 + pin)
serial_init(&uart_ctx.sobj, PA_23 /* 0x17 */, PA_18 /* 0x12 */);
serial_baud(&uart_ctx.sobj, 9600);           // 0x2580 = 9600 baudios
serial_format(&uart_ctx.sobj, 8, ParityNone, 1); // 8N1
```

### 2.2. Inicialización RS-485 half-duplex (`Flash 0x067FAC` — `set_device_rs485`)

```c
// Reconstrucción exacta de 0x067FAC..0x067FDC
gpio_init(&uart_ctx.rs485_gpio, PA_14 /* 0x0E */);
gpio_dir(&uart_ctx.rs485_gpio, PIN_OUTPUT);
gpio_mode(&uart_ctx.rs485_gpio, PullNone);
gpio_write(&uart_ctx.rs485_gpio, 0);         // LOW = Modo recepción (RX)
uart_ctx.is_rs485 = 1;
```

### 2.3. Secuencia de transmisión (`Flash 0x06652C` `uart_send_buf` y `0x0665A0` `uart_send_buffer`)

Cuando `uart_ctx.is_rs485 == 1`:
1. Pone **`PA14 = HIGH (1)`** (habilita driver TX del transceptor RS-485).
2. Espera **`5 ms`** (`vTaskDelay(5)`).
3. Envía todos los bytes de la trama por `PA23` a `9600 8N1`.
4. Espera **`5 ms`** (`vTaskDelay(5)`).
5. Devuelve **`PA14 = LOW (0)`** (vuelve a modo escucha RX).

Además, en `0x0695D0 – 0x069678`, el firmware envía primero `DevTypeCMD` sin RS-485 y, si tras **7 intentos** no obtiene respuesta del split, imprime `.....set_device_rs485....` y activa `PA14` como pin de dirección RS-485 (comportamiento exacto observado en el log original capturado en banco).

| Señal | Pin RTL8710BL | Notación LibreTiny / ESPHome | Función |
|---|---|---|---|
| **UART TX** | `PA_23` (`0x17`) | `PA23` / `GPIO23` | Salida serie hacia el transceptor RS-485 (`DI`) |
| **UART RX** | `PA_18` (`0x12`) | `PA18` / `GPIO18` | Entrada serie desde el transceptor RS-485 (`RO`) |
| **RS-485 DE/RE** | `PA_14` (`0x0E`) | `PA14` / `GPIO14` | `flow_control_pin` (`HIGH` = TX, `LOW` = RX) |
| **Velocidad** | `9600 8N1` | `baud_rate: 9600` | 8 bits de datos, sin paridad, 1 bit de parada |

---

## 3. Formato de trama del protocolo Hisense / Daitsu

Todas las tramas intercambiadas con la unidad interior utilizan la misma envolvente:

```text
F4 F5 | 00 40 <LEN> <hdr[5..12]> | <CMD_TYPE> <CMD_SUB> <PAYLOAD...> | <CRC_HI> <CRC_LO> | F4 FB
```

| Offset | Campo | Descripción |
|---:|---|---|
| `0 – 1` | `F4 F5` | Cabecera de inicio (*start tag*) |
| `2` | `0x00` | Reservado / flags |
| `3` | `0x40` | Dirección / capa de red (`0x40` módulo Wi-Fi → AC) |
| `4` | `LEN` | Longitud declarada; tamaño total sin stuffing = `LEN + 9` bytes |
| `5 – 8` | `00 00 00 00` ó `00 00 01 01` | Cabecera de enlace / dirección origen |
| `9 – 10` | `FE 01` | Dirección destino (unidad interior) |
| `11 – 12` | `00 00` | Reservado |
| `13` | `CMD_TYPE` | Tipo de comando (`0x0A`, `0x07`, `0x66`, `0x65`, `0x1E`) |
| `14` | `CMD_SUB` | Subcomando (`0x04`, `0x01`, `0x00`, `0x03`, `0x40`) |
| `15 … LEN+4` | `PAYLOAD` | Datos del comando (el byte `15` es el inicio `offset 0` de la tabla) |
| `LEN+5 … LEN+6` | `CRC16` | Suma simple de 16 bits (**big-endian**) de todos los bytes desde el índice `2` hasta `LEN+4` |
| `LEN+7 … LEN+8` | `F4 FB` | Cola de fin (*end tag*) |

### Verificación con tramas reales

1. **`DevTypeCMD` capturado del log real del AEH-W4G2:**
   ```text
   F4 F5 00 40 0B 00 00 00 00 FE 01 00 00 0A 04 00 01 58 F4 FB
   ```
   - `LEN = 0x0B (11)` → longitud total `11 + 9 = 20` bytes.
   - `CMD_TYPE = 0x0A (10)`, `CMD_SUB = 0x04 (4)`.
   - Suma `bytes[2..15]` = `0x00 + 0x40 + 0x0B + 0xFE + 0x01 + 0x0A + 0x04 = 0x0158` ✓.

2. **`StatusCmd` (consulta periódica de estado):**
   ```text
   F4 F5 00 40 0C 00 00 01 01 FE 01 00 00 66 00 00 00 01 B3 F4 FB
   ```
   - `LEN = 0x0C (12)` → longitud total `12 + 9 = 21` bytes.
   - `CMD_TYPE = 0x66 (102)`, `CMD_SUB = 0x00 (0)`.
   - Suma `bytes[2..16]` = `0x01B3` ✓.

---

## 4. Comandos de comunicación encontrados en el firmware

| Comando | `CMD_TYPE` | `CMD_SUB` | Dirección Flash | Función |
|---|---:|---:|---|---|
| **`DevTypeCMD`** | `0x0A` (10) | `0x04` (4) | `0x063B5E` | Descubre el tipo de aparato (AC vs deshumidificador `0x15`) y dispara el cambio a RS-485 (`PA14`) si no hay respuesta |
| **`VerCMD`** | `0x07` (7) | `0x01` (1) | `0x062D4E` | Consulta versión de firmware y versión de protocolo del split (`VerResp: softver %d protocol: %d`) |
| **`ProductType` (`102_64`)** | `0x66` (102) | `0x40` (64) | `0x062D84` | Consulta capacidades del equipo (`ac_cool_heat`, `ac_ai`, `ac_power_save`, `ac_fan_mute`, `ac_swing_direction_8`, `ac_swing_follow`, `ac_power_display`, `ac_8heat`, `ac_purify`, etc.) |
| **`StatusCmd` (`102_0`)** | `0x66` (102) | `0x00` (0) | `0x063BA6` | Solicita estado completo (temperaturas, modos, velocidad, swing, LED, consumos y flags de error) |
| **`ControlCmd` (`101_0`)** | `0x65` (101) | `0x00` (0) | `0x063CE6` | Envía órdenes de control al aire acondicionado (payload de 33 ó 51 bytes según campos activos) |
| **`ControlCmd Ext` (`101_3`)** | `0x65` (101) | `0x03` (3) | `0x063CF2` | Variante de control extendido (`101_3`) para funciones adicionales |
| **`send_num30_cmd`** | `0x1E` (30) | — | `0x069118` | Notificación de estado Wi-Fi / reloj al split |

---

## 5. Tabla completa de campos del protocolo AC (`Flash 0x06A342`)

El firmware original contiene una tabla estática de **55 registros** de 12 bytes en `0x06A342` que mapea cada parámetro (`t_*` = control/estado, `f_*` = solo lectura/telemetría/errores) a su posición exacta en las tramas **`101_0` (TX control)** y **`102_0` (RX estado)**:

- **En TX (`0x65 0x00`):** el byte de la trama es `15 + tx_byte`. Cada campo modificable coloca su valor empezando en el bit `tx_bit` y activa el **bit de validación/cambio en `tx_bit - 1`** (por eso todos los `tx_bit` de control son impares: `1, 3, 5, 7`).
- **En RX (`0x66 0x00`):** el byte de la trama es `15 + rx_byte`. El byte `rx_spec` de la tabla codifica `ancho_bits = rx_spec >> 3` y `bit_inicio = rx_spec & 0x07`.

### 5.1. Parámetros de control y estado (`t_*` y sensores principales)

| # | Campo | TX `101_0` (`byte`, `bit`) | Frame TX (`15+b`) | RX `102_0` (`byte`, `bit`, `bits`) | Frame RX (`15+b`) | Descripción |
|---:|---|---|---:|---|---:|---|
| 0 | `t_work_mode` | `b=3`, bit `5` (en:4) | `18` | `b=3`, bit `4`, 3 bits | `18` | Modo (`0`=Fan, `1`=Heat, `2`=Cool, `3`=Dry, `4`=Auto/Smart) |
| 1 | `t_power` | `b=3`, bit `3` (en:2) | `18` | `b=3`, bit `3`, 1 bit | `18` | Encendido (`1`=ON, `0`=OFF) |
| 2 | `t_temp` | `b=4`, bit `1` (en:0) | `19` | `b=4`, bit `0`, 7 bits | `19` | Temperatura consigna (°C, 16–30) |
| 3 | `t_temp_type` | `b=8`, bit `1` (en:0) | `23` | `b=11`, bit `1`, 1 bit | `26` | Unidad temperatura (`0`=°C, `1`=°F) |
| 4 | `t_fan_speed` | `b=1`, bit `1` (en:0) | `16` | `b=1`, bit `1`, 7 bits | `16` | Velocidad ventilador (Auto/Quiet/Low/Med/High) |
| 5 | `t_fan_speed_s` | `b=1`, bit `1` | `16` | `b=0`, bit `0`, 7 bits | `15` | Velocidad ventilador (variante) |
| 6 | `t_fanspeedCV` | `b=25`, bit `1` (en:0) | `40` | `b=59`, bit `0`, 7 bits | `74` | Velocidad continua / porcentaje |
| 7 | `t_swing_angle` | `b=16`, bit `1` (en:0) | `31` | `b=19`, bit `1`, 3 bits | `34` | Ángulo de lama vertical |
| 8 | `t_swing_direction` | `b=32`, bit `1` (en:0) | `47` | `b=69`, bit `0`, 3 bits | `84` | Dirección swing (8 posiciones) |
| 9 | `t_swing_follow` | `b=26`, bit `2` | `41` | `b=65`, bit `4`, 2 bits | `80` | Seguimiento de aire (follow/avoid) |
| 10 | `t_tms` | `b=32`, bit `5` | `47` | `b=69`, bit `6`, 1 bit | `84` | Modo TMS / AI |
| 11 | `t_temp_compensate` | `b=8`, bit `4` | `23` | `b=11`, bit `4`, 4 bits | `26` | Compensación de temperatura |
| 12 | `t_up_down` | `b=17`, bit `7` (en:6) | `32` | `b=20`, bit `7`, 1 bit | `35` | Oscilación vertical (Up/Down) |
| 13 | `t_left_right` | `b=17`, bit `5` (en:4) | `32` | `b=20`, bit `6`, 1 bit | `35` | Oscilación horizontal (Left/Right) |
| 14 | `t_sleep` | `b=2`, bit `1` (en:0) | `17` | `b=2`, bit `1`, 7 bits | `17` | Programa Sleep (`0`=Off, `1..4`=curvas) |
| 16 | `f_votage` | — | — | `b=35`, bit `0`, 16 bits | `50–51` | Voltaje de red (V, trama larga) |
| 17 | `t_fresh_air` | `b=3`, bit `31` | — | `b=102`, bit `6`, 1 bit | `117` | Renovación de aire (Fresh Air) |
| 18 | `f_cool_qvalue` | — | — | `b=138`, bit `0`, 16 bits | `153–154` | Valor Q refrigeración |
| 19 | `f_heat_qvalue` | — | — | `b=140`, bit `0`, 16 bits | `155–156` | Valor Q calefacción |
| 20 | `t_eco` | `b=18`, bit `5` (en:4) | `33` | `b=20`, bit `2`, 1 bit | `35` | Modo ECO / ahorro energía |
| 21 | `t_fan_mute` | `b=20`, bit `5` (en:4) | `35` | `b=21`, bit `2`, 1 bit | `36` | Modo Silencio (Quiet/Mute) |
| 22 | `t_super` | `b=18`, bit `3` (en:2) | `33` | `b=20`, bit `1`, 1 bit | `35` | Modo Super / Turbo |
| 23 | `t_demand_response` | `b=44`, bit `7` (en:6) | `59` | `b=68`, bit `7`, 1 bit | `83` | Demand Response (DR) |
| 24 | `t_dal` | `b=44`, bit `5` (en:4) | `59` | `b=68`, bit `6`, 1 bit | `83` | DAL |
| 25 | `t_talr` | `b=44`, bit `3` (en:2) | `59` | `b=68`, bit `5`, 1 bit | `83` | TALR |
| 26 | `f-filter` | — | — | `b=22`, bit `3`, 1 bit | `37` | Aviso limpieza de filtro |
| 27 | `t_8heat` | `b=22`, bit `1` (en:0) | `37` | `b=62`, bit `0`, 1 bit | `77` | Calefacción mantenimiento +8 °C |
| 28 | `t_purify` | `b=19`, bit `7` (en:6) | `34` | `b=21`, bit `7`, 1 bit | `36` | Purificador / ionizador / Hi-Nano |
| 29 | `t_dimmer` | `b=21`, bit `7` (en:6) | `36` | `b=22`, bit `7`, 1 bit | `37` | Pantalla LED de la unidad interior |
| 30 | `f_humidity` | — | — | `b=8`, bit `0`, 8 bits | `23` | Humedad interior (%) |
| 31 | `f_temp_in` | — | — | `b=5`, bit `0`, 8 bits | `20` | Temperatura interior actual (°C) |

### 5.2. Flags de fallo / diagnóstico (`f_e_*`, solo lectura en `102_0`)

| # | Campo | RX `102_0` (`byte`, `bit`) | Frame RX (`15+b`) | Significado |
|---:|---|---|---:|---|
| 33 | `f_e_intemp` | `b=24`, bit `7` | `39` | Error sensor temperatura interior |
| 34 | `f_e_incoiltemp` | `b=24`, bit `6` | `39` | Error sensor batería interior |
| 35 | `f_e_inhumidity` | `b=24`, bit `5` | `39` | Error sensor humedad interior |
| 36 | `f_e_infanmotor` | `b=24`, bit `3` | `39` | Error motor ventilador interior |
| 37 | `f_e_arkgrille` | `b=24`, bit `2` | `39` | Error rejilla |
| 38 | `f_e_invzero` | `b=24`, bit `1` | `39` | Error cruce por cero |
| 39 | `f_e_incom` | `b=24`, bit `0` | `39` | Error comunicación interior-exterior |
| 40 | `f_e_indisplay` | `b=25`, bit `7` | `40` | Error placa display |
| 41 | `f_e_inkeys` | `b=25`, bit `6` | `40` | Error botonera |
| 42 | `f_e_inwifi` | `b=25`, bit `5` | `40` | Error módulo Wi-Fi |
| 43 | `f_e_inele` | `b=25`, bit `4` | `40` | Error medición eléctrica |
| 44 | `f_e_ineeprom` | `b=25`, bit `3` | `40` | Error EEPROM interior |
| 45 | `f_e_outeeprom` | `b=49`, bit `6` | `64` | Error EEPROM exterior |
| 46 | `f_e_outcoiltemp` | `b=49`, bit `5` | `64` | Error sensor batería exterior |
| 47 | `f_e_outgastemp` | `b=49`, bit `4` | `64` | Error sensor descarga compresor |
| 48 | `f_e_outtemp` | `b=49`, bit `3` | `64` | Error sensor ambiente exterior |
| 49 | `f_e_waterfull` | `b=24`, bit `4` | `39` | Depósito de condensados lleno |
| 50 | `f_e_upmachine` | `b=24`, bit `3` | `39` | Fallo unidad superior |
| 51 | `f_e_dwmachine` | `b=24`, bit `2` | `39` | Fallo unidad inferior |
| 52–53 | `f_e_over_cold` / `f_e_over_hot` | `b=51`, bit `4` | `66` | Protección sobre-enfriamiento / sobre-calentamiento |

*(El firmware también incluye una segunda tabla de 18 campos en `0x06A5D6` para deshumidificadores con código de dispositivo `0x15`.)*

---

## 6. Compatibilidad con componentes ESPHome y hallazgos en vivo

El análisis confirma que el protocolo del AEH-W4G2 de Daitsu coincide **exactamente** con el protocolo implementado por:

1. **Componente `ac_hi` incluido en este repositorio (`components/ac_hi`, basado en `Druidblack/AC-Hisense` / `artshevchenko/AC-Hi`) — Recomendado:**
   - Usa `tx_pin: PA23` (`GPIO23`), `rx_pin: PA18` (`GPIO18`), **`flow_control_pin: PA14` (`GPIO14`)**, `9600 8N1`.
   - Incluye adaptación específica para **RTL8710B (LibreTiny v1.13.0 / v1.14.0)**:
     - **Parche de regresión `UART0 RX` en LibreTiny v1.13.0 / v1.14.0** (`rtl8710b_uart_rx_fix.c`, reportado en [libretiny-eu/libretiny#470](https://github.com/libretiny-eu/libretiny/issues/470)): en LibreTiny `v1.13.0` y `v1.14.0`, `SerialClass::begin()` ejecuta `beginPrivate()` (que habilita `UART_RxCmd` y la interrupción `RUART_IER_ERBI`) *antes* que `configure()` (que llama a `UART_Init()`, borrando `DLH_INTCR` y dejando el RX de `UART0` completamente mudo aunque el TX funcione). Al reactivar `UART_RxCmd(UART0_DEV, ENABLE)` y `UART_INTConfig(UART0_DEV, RUART_IER_ERBI, ENABLE)` en `setup()`, se restaura la recepción sin tener que bajar a LibreTiny `v1.11.0`.
     - Libera `PA14` de `SWD_CLK` (`lt_set_debug_mode(DEBUG_MODE_OFF)`) y añade la guarda real de transmisión RS-485 tras `flush()`.
   - Implementa polling `0x66 0x00`, escritura `0x65 0x00`, validación CRC16, `adaptive_startup`, `ack_state_sync`, presets (`ECO`, `BOOST`, `SLEEP` 1–4, `QUIET`, `+8 °C`), `led_switch`, `sound_switch` y telemetría avanzada.
   - **Particularidades verificadas en vivo en Daitsu `DS-12KKD WIFI` (SW `272` / Proto `534`, trama larga `0x66/0x00` de 160 bytes con `len=0x97`):**
     - `byte 60` (`current`): corriente RMS de la unidad exterior en **décimas de amperio (`0,1 A`)** con pasos de `0,2 A` (`12` → `1,2 A`, `16` → `1,6 A`, `48` → `4,8 A`). Contrastado frente a disyuntor inteligente: `1,6 A` exterior + `~0,18 A` de la unidad interior (`25–40 W` nominales) = `1,78 A` totales exactos.
     - `bytes 55–56` (BE) y `144–145` (LE): son idénticos punto por punto a `byte 60 × 100` (`800`..`4800`, es decir, **miliamperios `mA`**, no vatios activos `W`). Como el factor de potencia real varía entre `~0,48` al ralentí (`20 Hz`, `200 W` / `1,78 A`) y `~0,96` en carga media/alta (`565 W` / `2,50 A`), este registro no debe exponerse como potencia activa en vatios.
       - **Segunda unidad (split Hisense, mismo SW `272` / Proto `534`):** `power` fue siempre exactamente `byte 60 × 100 + 260` en 14 niveles distintos en calefacción (`0` → `260`, `16` → `1860`, `36` → `3860`), así que el desfase varía entre unidades. La conclusión es la misma: sigue a la corriente y no es potencia activa.
     - `bytes 45` y `46`: están intercambiados respecto al etiquetado por defecto de `ac_hi` (`byte 45` = batería/evaporador exterior, `-2 °C` a 81 Hz y `10 °C` a 20 Hz en calefacción; `byte 46` = descarga del compresor, `53–76 °C` a 81 Hz y `35 °C` a 20 Hz).
     - `t_temp_compensate` (`TX[23]`/`RX[26]`) y `t_swing_angle` (`TX[31]`/`RX[34]`): probados en vivo; esta placa (`swing8=0`) no aplica compensación de temperatura ni posiciones fijas de lama vertical (solo oscilación vertical ON/OFF en `TX[32]`/`RX[35]`).
     - `f-filter` (`RX[37]` bit 3): expuesto mediante el `binary_sensor` opcional `filter_clean_alert` (`Limpieza de Filtro`).
2. **[`pio2398/W4G2`](https://github.com/pio2398/W4G2) (`hisense`) — Alternativa ligera:**
   - Mismo protocolo (`0x66 0x00` / `0x65 0x00`) y pines (`PA23`/`PA18`/`PA14`), menor huella de flash si necesitas espacio extra.

> **Nota sobre la configuración inicial `daitsu-ac.yaml`:** en la primera prueba OTA el YAML incluía `web_server: version: 3` (llevando la flash al **95,5 %**) y solo tenía el bloque `uart:` en modo depuración (sin bloque `climate:` ni `flow_control_pin: PA14`). Al quitar `web_server` y añadir `climate:` con `flow_control_pin: PA14` / `GPIO14`, el módulo puede controlar el aire acondicionado por RS-485 manteniendo actualizaciones OTA.
