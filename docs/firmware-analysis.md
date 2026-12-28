# Stock AEH-W4G2 Firmware Reverse Engineering (`S1798.6.03.08.CM`)

🌐 **English** | [Español](es/firmware-analysis.md)

This document details the technical findings extracted directly from a **1 MiB Flash** dump and **256 B eFuse** backup of a **Hisense / Daitsu AEH-W4G2** Wi-Fi module, along with live verification on a **Daitsu `DS-12KKD WIFI`** indoor split unit.

> All private device identifiers (MAC address, `phone_id`, `serial_no`, `WID`, `PUB key`, and Wi-Fi credentials) have been redacted.

---

## 1. Flash Memory Map (1 MiB / `0x100000`)

The module uses a **Realtek RTL8710BL** SoC (`CHIPID = 0xF7` at eFuse `0xF8`, AmebaZ / `RTL8710B` family) paired with a **1 MiB** SPI flash (`JEDEC C8 40 14`, GigaDevice GD25Q80).

| Flash Range | Size | Region | Verified Dump Details |
|---|---:|---|---|
| `0x000000 – 0x001FFF` | 8 KiB | **Bootloader (`IMG1`)** | Signature `99 99 96 96 3F CC 66 FC`, size `0x0D3C`, XIP `0x08000020` |
| `0x009000 – 0x009FFF` | 4 KiB | **System Data** | `OTA2 ADDR = 0x08080000` (`0x009000`), `OTAx SELE = 0xFFFFFFFC` (`0x009004` → selects `OTA1`) |
| `0x00B000 – 0x078FFF` | 440 KiB | **Active Firmware (`OTA1` / `IMG2`)** | Signature `81958711`, XIP `0x0800B020`, RAM segment `8544 B` at `0x076868 → 0x10005000` (`RTKWin`). Version **`S1798.6.03.08.CM`** (built `Dec 8 2023`) |
| `0x07F000 – 0x07FFFF` | 4 KiB | **Wi-Fi / Calibration Data** | Auxiliary sector before `OTA2` |
| `0x080000 – 0x0D6FFF` | 348 KiB | **Backup Firmware (`OTA2` / `IMG2`)** | Signature `81958711`, XIP `0x08080020`, older factory image (~2020) |
| `0x0F5000 – 0x0F7FFF` | 12 KiB | **Hisense NVRAM** | `phone_id`, `serial_no`, cloud host (`ac-eu-link.hijuconn.com:443`), `WID`, `PUB key`, Wi-Fi credentials |

### eFuse Structure (256 B)

- `0x00 – 0x0F`: RF/chip configuration and Realtek base MAC (`00:E0:4C:...`).
- `0x12 – 0x17`: Active module MAC address (OUI `50:BA:02:...`).
- `0x18 – 0x2A`: Wi-Fi TX power calibration tables.
- `0xF8`: `0xF7` → **`CHIPID = 0x000000F7` (`RTL8710BL`)**.

> **ESPHome Takeaway:** Each usable OTA slot is **468 KiB (`479,232 B`)**. Always use `board: generic-rtl8710bn-2mb-468k` (never `788k` profiles) and keep firmware size under 468 KiB to preserve OTA updates.

---

## 2. Disassembled UART & RS-485 Pinout

ARM Thumb-2 disassembly of `OTA1` (`0x067FAC – 0x06803C` and `0x06652C – 0x06662E`) confirms the exact pins and timing used by the factory firmware:

### 2.1. UART Initialization (`Flash 0x067FE4`)

```c
// Exact reconstruction of 0x067FF6..0x06801C (AmebaZ PinNames: PORT_A = 0x00 + pin)
serial_init(&uart_ctx.sobj, PA_23 /* 0x17 */, PA_18 /* 0x12 */);
serial_baud(&uart_ctx.sobj, 9600);               // 0x2580 = 9600 baud
serial_format(&uart_ctx.sobj, 8, ParityNone, 1); // 8N1
```

### 2.2. Half-Duplex RS-485 Initialization (`Flash 0x067FAC` — `set_device_rs485`)

```c
// Exact reconstruction of 0x067FAC..0x067FDC
gpio_init(&uart_ctx.rs485_gpio, PA_14 /* 0x0E */);
gpio_dir(&uart_ctx.rs485_gpio, PIN_OUTPUT);
gpio_mode(&uart_ctx.rs485_gpio, PullNone);
gpio_write(&uart_ctx.rs485_gpio, 0);             // LOW = Receive mode (RX)
uart_ctx.is_rs485 = 1;
```

### 2.3. Transmission Guard Timing (`Flash 0x06652C` `uart_send_buf` & `0x0665A0` `uart_send_buffer`)

When `uart_ctx.is_rs485 == 1`:
1. Drives **`PA14 = HIGH (1)`** (enables RS-485 TX driver).
2. Waits **`5 ms`** (`vTaskDelay(5)`).
3. Transmits all frame bytes over `PA23` at `9600 8N1`.
4. Waits **`5 ms`** (`vTaskDelay(5)`).
5. Drives **`PA14 = LOW (0)`** (returns transceiver to RX mode).

Additionally, at `0x0695D0 – 0x069678`, the stock firmware first polls `DevTypeCMD` without RS-485 direction control; after **7 unanswered attempts**, it logs `.....set_device_rs485....` and switches `PA14` into RS-485 DE/RE mode (matching the live bench boot log).

| Signal | RTL8710BL Pin | LibreTiny / ESPHome Pin | Role |
|---|---|---|---|
| **UART TX** | `PA_23` (`0x17`) | `PA23` / `GPIO23` | Serial output to RS-485 transceiver (`DI`) |
| **UART RX** | `PA_18` (`0x12`) | `PA18` / `GPIO18` | Serial input from RS-485 transceiver (`RO`) |
| **RS-485 DE/RE** | `PA_14` (`0x0E`) | `PA14` / `GPIO14` | `flow_control_pin` (`HIGH` = TX, `LOW` = RX) |
| **Baud Rate** | `9600 8N1` | `baud_rate: 9600` | 8 data bits, no parity, 1 stop bit |

---

## 3. Hisense / Daitsu Wire Frame Format

Every frame exchanged with the indoor unit uses the same envelope (with `0xF4` byte-stuffing on the wire):

```text
F4 F5 | 00 40 <LEN> <hdr[5..12]> | <CMD_TYPE> <CMD_SUB> <PAYLOAD...> | <CRC_HI> <CRC_LO> | F4 FB
```

| Offset | Field | Description |
|---:|---|---|
| `0 – 1` | `F4 F5` | Start tag |
| `2` | `0x00` | Reserved / flags (`0x00` TX, `0x01` RX) |
| `3` | `0x40` | Network layer (`0x40`) |
| `4` | `LEN` | Declared length; unstuffed frame length = `LEN + 9` bytes |
| `5 – 8` | `00 00 00 00` or `00 00 01 01` | Link header / source address |
| `9 – 10` | `FE 01` | Destination address (indoor unit) |
| `11 – 12` | `00 00` | Reserved |
| `13` | `CMD_TYPE` | Command type (`0x0A`, `0x07`, `0x66`, `0x65`, `0x1E`) |
| `14` | `CMD_SUB` | Subcommand (`0x04`, `0x01`, `0x00`, `0x03`, `0x40`) |
| `15 … LEN+4` | `PAYLOAD` | Command payload (byte `15` is `offset 0` in the firmware table) |
| `LEN+5 … LEN+6` | `CRC16` | Simple 16-bit **big-endian** byte sum from index `2` through `LEN+4` |
| `LEN+7 … LEN+8` | `F4 FB` | End tag |

### Verified Real Frames

1. **`DevTypeCMD` (captured from stock AEH-W4G2 log):**
   ```text
   F4 F5 00 40 0B 00 00 00 00 FE 01 00 00 0A 04 00 01 58 F4 FB
   ```
   - `LEN = 0x0B (11)` → `11 + 9 = 20` bytes total.
   - `CMD_TYPE = 0x0A (10)`, `CMD_SUB = 0x04 (4)`.
   - Sum `bytes[2..15]` = `0x00 + 0x40 + 0x0B + 0xFE + 0x01 + 0x0A + 0x04 = 0x0158` ✓.

2. **`StatusCmd` (periodic status poll):**
   ```text
   F4 F5 00 40 0C 00 00 01 01 FE 01 00 00 66 00 00 00 01 B3 F4 FB
   ```
   - `LEN = 0x0C (12)` → `12 + 9 = 21` bytes total.
   - `CMD_TYPE = 0x66 (102)`, `CMD_SUB = 0x00 (0)`.
   - Sum `bytes[2..16]` = `0x01B3` ✓.

---

## 4. Protocol Commands Found in Stock Firmware

| Command | `CMD_TYPE` | `CMD_SUB` | Flash Address | Function |
|---|---:|---:|---|---|
| **`DevTypeCMD`** | `0x0A` (10) | `0x04` (4) | `0x063B5E` | Discovers appliance type (AC `0x01` vs dehumidifier `0x15`) and triggers RS-485 (`PA14`) fallback |
| **`VerCMD`** | `0x07` (7) | `0x01` (1) | `0x062D4E` | Queries indoor firmware and protocol version (`VerResp: softver %d protocol: %d`) |
| **`ProductType` (`102_64`)** | `0x66` (102) | `0x40` (64) | `0x062D84` | Queries supported features (`ac_cool_heat`, `ac_ai`, `ac_power_save`, `ac_fan_mute`, `ac_swing_direction_8`, `ac_swing_follow`, `ac_power_display`, `ac_8heat`, `ac_purify`, etc.) |
| **`StatusCmd` (`102_0`)** | `0x66` (102) | `0x00` (0) | `0x063BA6` | Requests full status (temperatures, modes, fan, swing, LED, electrical telemetry, fault flags) |
| **`ControlCmd` (`101_0`)** | `0x65` (101) | `0x00` (0) | `0x063CE6` | Sends sparse control writes to the AC (33-byte or 51-byte payload) |
| **`ControlCmd Ext` (`101_3`)** | `0x65` (101) | `0x03` (3) | `0x063CF2` | Extended control variant (`101_3`) |
| **`send_num30_cmd`** | `0x1E` (30) | — | `0x069118` | Wi-Fi status / clock notification to indoor unit |

---

## 5. Complete AC Protocol Field Table (`Flash 0x06A342`)

The stock firmware stores a static **55-entry** 12-byte table at `0x06A342` mapping every parameter (`t_*` = read/write control, `f_*` = read-only telemetry/faults) to its exact bit position in **`101_0` (TX control)** and **`102_0` (RX status)**:

- **TX (`0x65 0x00`):** frame index = `15 + tx_byte`. Each writable field places its value starting at `tx_bit` and sets the **write-enable bit at `tx_bit - 1`**.
- **RX (`0x66 0x00`):** frame index = `15 + rx_byte`. The `rx_spec` byte encodes `bit_width = rx_spec >> 3` and `bit_offset = rx_spec & 0x07`.

### 5.1. Control & Primary Telemetry Fields

| # | Field | TX `101_0` (`byte`, `bit`) | TX Frame (`15+b`) | RX `102_0` (`byte`, `bit`, `bits`) | RX Frame (`15+b`) | Description |
|---:|---|---|---:|---|---:|---|
| 0 | `t_work_mode` | `b=3`, bit `5` (en:4) | `18` | `b=3`, bit `4`, 3 bits | `18` | Mode (`0`=Fan, `1`=Heat, `2`=Cool, `3`=Dry, `4`=Auto/Smart) |
| 1 | `t_power` | `b=3`, bit `3` (en:2) | `18` | `b=3`, bit `3`, 1 bit | `18` | Power (`1`=ON, `0`=OFF) |
| 2 | `t_temp` | `b=4`, bit `1` (en:0) | `19` | `b=4`, bit `0`, 7 bits | `19` | Target setpoint (°C, 16–30) |
| 3 | `t_temp_type` | `b=8`, bit `1` (en:0) | `23` | `b=11`, bit `1`, 1 bit | `26` | Temperature unit (`0`=°C, `1`=°F) |
| 4 | `t_fan_speed` | `b=1`, bit `1` (en:0) | `16` | `b=1`, bit `1`, 7 bits | `16` | Fan speed (Auto/Quiet/Low/Med/High) |
| 5 | `t_fan_speed_s` | `b=1`, bit `1` | `16` | `b=0`, bit `0`, 7 bits | `15` | Fan speed (variant) |
| 6 | `t_fanspeedCV` | `b=25`, bit `1` (en:0) | `40` | `b=59`, bit `0`, 7 bits | `74` | Continuous percentage fan speed |
| 7 | `t_swing_angle` | `b=16`, bit `1` (en:0) | `31` | `b=19`, bit `1`, 3 bits | `34` | Vertical vane angle |
| 8 | `t_swing_direction` | `b=32`, bit `1` (en:0) | `47` | `b=69`, bit `0`, 3 bits | `84` | 8-position swing direction |
| 9 | `t_swing_follow` | `b=26`, bit `2` | `41` | `b=65`, bit `4`, 2 bits | `80` | Air follow / avoid |
| 10 | `t_tms` | `b=32`, bit `5` | `47` | `b=69`, bit `6`, 1 bit | `84` | TMS / AI mode |
| 11 | `t_temp_compensate` | `b=8`, bit `4` | `23` | `b=11`, bit `4`, 4 bits | `26` | Temperature compensation |
| 12 | `t_up_down` | `b=17`, bit `7` (en:6) | `32` | `b=20`, bit `7`, 1 bit | `35` | Vertical swing (Up/Down) |
| 13 | `t_left_right` | `b=17`, bit `5` (en:4) | `32` | `b=20`, bit `6`, 1 bit | `35` | Horizontal swing (Left/Right) |
| 14 | `t_sleep` | `b=2`, bit `1` (en:0) | `17` | `b=2`, bit `1`, 7 bits | `17` | Sleep program (`0`=Off, `1..4`=curves) |
| 16 | `f_votage` | — | — | `b=35`, bit `0`, 16 bits | `50–51` | Mains voltage (V, long status frame) |
| 17 | `t_fresh_air` | `b=3`, bit `31` | — | `b=102`, bit `6`, 1 bit | `117` | Fresh air intake |
| 18 | `f_cool_qvalue` | — | — | `b=138`, bit `0`, 16 bits | `153–154` | Cooling Q-value |
| 19 | `f_heat_qvalue` | — | — | `b=140`, bit `0`, 16 bits | `155–156` | Heating Q-value |
| 20 | `t_eco` | `b=18`, bit `5` (en:4) | `33` | `b=20`, bit `2`, 1 bit | `35` | ECO / energy-saving mode |
| 21 | `t_fan_mute` | `b=20`, bit `5` (en:4) | `35` | `b=21`, bit `2`, 1 bit | `36` | Quiet / Mute mode |
| 22 | `t_super` | `b=18`, bit `3` (en:2) | `33` | `b=20`, bit `1`, 1 bit | `35` | Super / Turbo mode |
| 23 | `t_demand_response` | `b=44`, bit `7` (en:6) | `59` | `b=68`, bit `7`, 1 bit | `83` | Demand Response (DR) |
| 24 | `t_dal` | `b=44`, bit `5` (en:4) | `59` | `b=68`, bit `6`, 1 bit | `83` | DAL |
| 25 | `t_talr` | `b=44`, bit `3` (en:2) | `59` | `b=68`, bit `5`, 1 bit | `83` | TALR |
| 26 | `f-filter` | — | — | `b=22`, bit `3`, 1 bit | `37` | Filter cleaning reminder |
| 27 | `t_8heat` | `b=22`, bit `1` (en:0) | `37` | `b=62`, bit `0`, 1 bit | `77` | +8 °C frost-protection heating |
| 28 | `t_purify` | `b=19`, bit `7` (en:6) | `34` | `b=21`, bit `7`, 1 bit | `36` | Purifier / Ionizer / Hi-Nano |
| 29 | `t_dimmer` | `b=21`, bit `7` (en:6) | `36` | `b=22`, bit `7`, 1 bit | `37` | Indoor LED display |
| 30 | `f_humidity` | — | — | `b=8`, bit `0`, 8 bits | `23` | Indoor humidity (%) |
| 31 | `f_temp_in` | — | — | `b=5`, bit `0`, 8 bits | `20` | Current indoor temperature (°C) |

### 5.2. Fault & Diagnostic Flags (`f_e_*`, Read-Only in `102_0`)

| # | Field | RX `102_0` (`byte`, `bit`) | RX Frame (`15+b`) | Meaning |
|---:|---|---|---:|---|
| 33 | `f_e_intemp` | `b=24`, bit `7` | `39` | Indoor room temp sensor fault |
| 34 | `f_e_incoiltemp` | `b=24`, bit `6` | `39` | Indoor coil temp sensor fault |
| 35 | `f_e_inhumidity` | `b=24`, bit `5` | `39` | Indoor humidity sensor fault |
| 36 | `f_e_infanmotor` | `b=24`, bit `3` | `39` | Indoor fan motor fault |
| 37 | `f_e_arkgrille` | `b=24`, bit `2` | `39` | Grille fault |
| 38 | `f_e_invzero` | `b=24`, bit `1` | `39` | Zero-crossing fault |
| 39 | `f_e_incom` | `b=24`, bit `0` | `39` | Indoor–outdoor communication fault |
| 40 | `f_e_indisplay` | `b=25`, bit `7` | `40` | Display board fault |
| 41 | `f_e_inkeys` | `b=25`, bit `6` | `40` | Keypad fault |
| 42 | `f_e_inwifi` | `b=25`, bit `5` | `40` | Wi-Fi module fault |
| 43 | `f_e_inele` | `b=25`, bit `4` | `40` | Power measurement fault |
| 44 | `f_e_ineeprom` | `b=25`, bit `3` | `40` | Indoor EEPROM fault |
| 45 | `f_e_outeeprom` | `b=49`, bit `6` | `64` | Outdoor EEPROM fault |
| 46 | `f_e_outcoiltemp` | `b=49`, bit `5` | `64` | Outdoor coil temp sensor fault |
| 47 | `f_e_outgastemp` | `b=49`, bit `4` | `64` | Compressor discharge temp sensor fault |
| 48 | `f_e_outtemp` | `b=49`, bit `3` | `64` | Outdoor ambient temp sensor fault |
| 49 | `f_e_waterfull` | `b=24`, bit `4` | `39` | Condensate tank full |
| 50 | `f_e_upmachine` | `b=24`, bit `3` | `39` | Upper unit fault |
| 51 | `f_e_dwmachine` | `b=24`, bit `2` | `39` | Lower unit fault |
| 52–53 | `f_e_over_cold` / `f_e_over_hot` | `b=51`, bit `4` | `66` | Over-cooling / over-heating protection |

*(The stock firmware also includes a second 18-entry table at `0x06A5D6` for dehumidifiers with device code `0x15`.)*

---

## 6. ESPHome Integration, LibreTiny `v1.13`/`v1.14` RX Bug & Live Findings

### 6.1. Critical LibreTiny `v1.13.0` / `v1.14.0` `UART0 RX` Regression on `RTL8710B` ([`libretiny#470`](https://github.com/libretiny-eu/libretiny/issues/470))

When running ESPHome `2026.10+` (which ships LibreTiny `v1.13.0` / `v1.14.0`) on `realtek-ambz` (`RTL8710B`), **`UART0 TX` works while `UART0 RX` receives 0 bytes**:
- In LibreTiny `v1.11.0`, `SerialClass::begin()` ran `configure()` (`UART_Init()`) **before** enabling `UART_RxCmd()` and `RUART_IER_ERBI`.
- In LibreTiny `v1.13.0` and `v1.14.0`, `SerialClass::begin()` runs `beginPrivate()` (enabling `UART_RxCmd` and `RUART_IER_ERBI`) **before** `configure()`, which then calls `UART_Init(uart, &cfg)` and clears `DLH_INTCR`, silently disabling `UART0` RX interrupts!
- **Fix included in [`components/ac_hi/rtl8710b_uart_rx_fix.c`](../components/ac_hi/rtl8710b_uart_rx_fix.c):** calling `UART_RxCmd(UART0_DEV, ENABLE)` and `UART_INTConfig(UART0_DEV, RUART_IER_ERBI, ENABLE)` from `ACHIClimate::setup()` immediately restores full hardware `UART0` reception without downgrading LibreTiny.
- Additionally, `ACHIClimate::setup()` calls `lt_set_debug_mode(DEBUG_MODE_OFF)` to release **`PA14`** from `SWD_CLK` and adds RS-485 TX wire-time guards around `flush()`.

### 6.2. Live-Verified Model Quirks on Daitsu `DS-12KKD WIFI` (`SW 272` / `Proto 534`)

Tested against the 160-byte (`len=0x97`) `0x66/0x00` status reply and cross-checked against an external smart circuit breaker:
- **`byte 60` (`current`):** reports outdoor unit RMS current in **tenths of an amp (`0.1 A`)** with `0.2 A` resolution (`12` → `1.2 A`, `16` → `1.6 A`, `48` → `4.8 A`). Verified against the breaker: `1.6 A` outdoor + `~0.18 A` indoor unit (`25–40 W` rated) = `1.78 A` total.
- **`bytes 55–56` (BE) & `144–145` (LE) (`power`):** on units with `ac_power_display=0`, these bytes always equal `byte 60 × 100` (`800`..`4800`, i.e. **milliamps `mA`**, not active Watts). Because inverter power factor varies from `~0.48` at 20 Hz (`200 W` / `1.78 A`) to `~0.96` at medium/high load (`565 W` / `2.50 A`), `power` is disabled by default in `esphome/daitsu-ac-hisense.yaml`.
  - **Second unit (Hisense split, same `SW 272` / `Proto 534`):** `power` was always exactly `byte 60 × 100 + 260` across 14 distinct levels in heating (`0` → `260`, `16` → `1860`, `36` → `3860`), so the offset varies between units. The conclusion is the same: it follows the current and is not active power.
- **`bytes 45` & `46` (temperatures):** swapped relative to `ac_hi`'s default sensor names on this board (`byte 45` = outdoor coil/evaporator, `-2 °C` at 81 Hz and `10 °C` at 20 Hz in heating; `byte 46` = compressor discharge, `53–76 °C` at 81 Hz and `35 °C` at 20 Hz). Renamed cleanly in `esphome/daitsu-ac-hisense.yaml`.
- **`t_temp_compensate` (`TX[23]` / `RX[26]`) & `t_swing_angle` (`TX[31]` / `RX[34]`):** tested live; neither shifts `f_temp_in` nor moves the louver to fixed positions on this `swing8=0` board (only binary Vertical Swing ON/OFF on `TX[32]` / `RX[35]` is supported).
- **`f-filter` (`RX[37]` bit 3):** exposed via optional `filter_clean_alert` diagnostic binary sensor.

### 6.3. Compatible ESPHome Components

1. **Self-contained `components/ac_hi` (this repository — Recommended):** full climate + presets + telemetry + `RTL8710B` RS-485/SWD and LibreTiny `v1.13`/`v1.14` RX fixes.
2. **[`pio2398/W4G2`](https://github.com/pio2398/W4G2) (`hisense` — Lightweight alternative):** smaller flash footprint using the same `PA23`/`PA18`/`PA14` `9600 8N1` protocol.
