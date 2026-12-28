# Hisense / Daitsu AEH-W4G2 Wi-Fi Module on ESPHome (100% Local Home Assistant Control)

🌐 **English** | [Español](README.es.md)

[![ESPHome](https://img.shields.io/badge/ESPHome-2026.10%2B-000000?logo=esphome&logoColor=white)](https://esphome.io/)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-100%25%20Local-18BCF2?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![SoC](https://img.shields.io/badge/SoC-RTL8710BL%20(AmebaZ)-0070C0)](https://docs.libretiny.eu/)
[![LibreTiny](https://img.shields.io/badge/LibreTiny-v1.13%2Fv1.14%20RX%20Fixed-2EA44F)](components/ac_hi/rtl8710b_uart_rx_fix.c)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Complete flashing guide, stock firmware reverse engineering, and a **self-contained ESPHome external component** to replace the proprietary Hisense/ConnectLife cloud firmware on the **AEH-W4G2** (`RTL8710BL` / `RTL8710B`) Wi-Fi dongle — used in **Hisense**, **Daitsu**, and OEM split air conditioners — with **100% local control in Home Assistant**, encrypted **OTA updates**, and **zero modification to the AC mainboard**.

> ### Highlights & Fixes Included
> - **Full 1 MiB stock firmware reverse engineering (`S1798.6.03.08.CM`):** confirmed exact UART & RS-485 pins (`TX=PA23`, `RX=PA18`, `DE/RE=PA14`, `9600 8N1`) and extracted the full 55-field Hisense `F4 F5 ... F4 FB` protocol table.
> - **Built-in LibreTiny `v1.13.0` / `v1.14.0` `UART0 RX` regression fix ([`rtl8710b_uart_rx_fix.c`](components/ac_hi/rtl8710b_uart_rx_fix.c), reported upstream in [libretiny-eu/libretiny#470](https://github.com/libretiny-eu/libretiny/issues/470)):** in LibreTiny `v1.13+` (`realtek-ambz`), `SerialClass::begin()` calls `UART_Init()` *after* enabling `UART0 RX` and `RUART_IER_ERBI`, leaving `UART0 TX` working while `UART0 RX` is completely silent. This repo's `ac_hi` component re-enables `UART0 RX` + `ERBI` automatically, releases `PA14` from SWD (`lt_set_debug_mode(DEBUG_MODE_OFF)`), and guards RS-485 TX timing.
> - **Jumper-free flashing shortcut & CH340 fix:** enter Download Mode from the stock `UART2` console with `reboot uartburn` (no `TX2 → GND` jumper needed while stock firmware is present) plus verified `ltchiptool` baudrates to eliminate CH340 `not enough data received (1023)` errors.
> - **Confirmed on 3 live AC units:** tested end-to-end on **Daitsu `DS-12KKD WIFI`** (`SW 272 / Proto 534`) and two additional **Hisense split units** (`Proto 534` and `Proto 533`, reported in [#1](https://github.com/reivajpg/AEH-W4G2-ESPHome/pull/1)).

---

## Project Status

- [x] `UART2` log capture and hardware identification (`RTL8710BL`, 1 MiB GigaDevice GD25Q80 flash).
- [x] Reliable *Download Mode* entry (`TX2 → GND` on power-up) and CH340 baudrate fix.
- [x] Full stock backup (1 MiB Flash + 256 B eFuse) via `ltchiptool`.
- [x] Initial **ESPHome** `.uf2` flash to `OTA 1` (`0x00B000`) with encrypted Noise **OTA** working.
- [x] Disassembly of `S1798.6.03.08.CM` (`uart_init`, `set_device_rs485`, 55-field protocol table).
- [x] Root-cause diagnosis and fix for **LibreTiny `v1.13.0` / `v1.14.0` `UART0 RX` regression** on `RTL8710B`.
- [x] Live bidirectional control, sensors, and Home Assistant tuning verified on **Daitsu DS-12KKD WIFI**.

---

## Hardware Summary (`AEH-W4G2`)

Verified directly via `ltchiptool` and disassembly of the stock 1 MiB dump + 256 B eFuse (PCB silkscreen: **Hisense MW11 / `M2741E4(MW11.01) V1.00`**, casing: **`AEH-W4G2 HARDWARE: V1.00`**):

| Front View (PCB + Case) | Back View (Soldered `UART2` / `5V` / `GND` Pads) |
|---|---|
| ![AEH-W4G2 front PCB and casing](docs/images/aeh-w4g2-pcb-front-case.jpg) | ![AEH-W4G2 back PCB with programming wires](docs/images/aeh-w4g2-pcb-back-wiring.jpg) |

| Parameter | Verified Value |
|---|---|
| **Wi-Fi Module** | Hisense / Daitsu **AEH-W4G2** |
| **Tested AC Unit** | **Daitsu DS-12KKD WIFI** (3400 W cooling / 3800 W heating, R32, Eurofred, AC SW `272` / Proto `534`) |
| **SoC** | Realtek **RTL8710BL** (`CHIPID: 0xF7`, AmebaZ / `RTL8710B` family, ROM banner `<RTL8195A>`) |
| **Flash Memory** | **1 MiB** (`0x100000`, JEDEC `C8 40 14` — GigaDevice GD25Q80) |
| **OTA Slots** | `OTA1 @ 0x00B000` & `OTA2 @ 0x080000` (**468 KiB / `479,232 B` max per slot**) |
| **Stock Firmware** | `HISENSE_VERSION: S1798.6.03.08.CM` (built `Dec 8 2023`, cloud `ac-eu-link.hijuconn.com:443`) |
| **AC Bus Interface** | **9600 baud, 8N1** UART over **half-duplex RS-485** transceiver |
| **Verified AC Pins** | `TX = PA23` (`GPIO23`), `RX = PA18` (`GPIO18`), **RS-485 DE/RE = `PA14` (`GPIO14`)** |
| **Flashing / Console (`UART2`)** | `LOG_TX = PA30` (`TX2`), `LOG_RX = PA29` (`RX2`), `GND`, **5 V** power via main connector |

### Live-Tested Unit: Daitsu `DS-12KKD WIFI`

| Indoor Unit Running Local ESPHome Control | Technical Nameplate (`DS-12KKD WIFI`) |
|---|---|
| ![Daitsu DS-12KKD WIFI indoor unit](docs/images/daitsu-ds12kkd-indoor-unit.jpg) | ![Daitsu DS-12KKD WIFI nameplate](docs/images/daitsu-ds12kkd-label.jpg) |

Capabilities confirmed live via `0x66/0x40` (`len=44`):
- **Supported:** `HEAT`, `COOL`, `DRY`, `FAN_ONLY`, `AUTO`, presets (`ECO`, `BOOST`, `SLEEP` 1–4, `Quiet`, `+8 °C`), motorized **vertical** swing, `Display LED`, `Command Sound`, `Filter Clean Alert` (`f-filter`), full telemetry (indoor room, indoor coil/pipe, outdoor ambient, outdoor coil, compressor discharge, compressor Hz, mains voltage, outdoor unit RMS current, and 18 fault flags).
- **Not present on this model:** motorized horizontal swing (`supports_horizontal_swing: false`), humidity sensor (`humidity=0`), Hi-Nano ionizer (`purify=0`), 8-position 4D swing (`swing8=0`), active power sensor (`ac_power_display=0`).

### Confirmed Compatible AC Units

| Brand / Model | AC SW / Proto | Capabilities `0x66/0x40` | Notes / Reporter |
|---|---|---|---|
| **Daitsu `DS-12KKD WIFI`** | `272` / `534` | `len=44` (`heat=1 eco=1 quiet=1 8C=1 swing8=0`) | Full control, sensors, filter alert, OTA & electrical calibration verified (`@reivajpg`) |
| **Hisense Split (`128分体空调`)** | `272` / `534` | Long status frame (`power = b[60]*100 + 260`) | Heating, setpoint, status, bytes 45/46 & 60, OTA verified (`@nelio12`, [#1](https://github.com/reivajpg/AEH-W4G2-ESPHome/pull/1)) |
| **Hisense Split (`104冷暖节能无功率`)** | `272` / `533` | `len=37` | Wi-Fi, HA, status & setpoint changes verified (`@nelio12`, [#1](https://github.com/reivajpg/AEH-W4G2-ESPHome/pull/1)) |

*(Using this on another Hisense / Daitsu / OEM model? Pull requests adding your model to this table are very welcome!)*

---

## Quick Start (ESPHome)

> **Critical 468 KiB Flash Limit:** Because the AEH-W4G2 has a 1 MiB flash split into two **468 KiB (`479,232 B`)** OTA partitions (`generic-rtl8710bn-2mb-468k`), **do NOT enable `web_server:` or `captive_portal:`** alongside `ac_hi`. `captive_portal` pulls in `ESPAsyncWebServer`, `AsyncTCP`, and `DNSServer` (~35–45 KiB), overflowing `XIP1`. Use ESPHome's modern encrypted `ota: encryption:` (reusing `api.encryption.key`) rather than legacy `password:` to save another ~3.6 KiB.

1. Follow the **[Flashing & Backup Guide (`docs/flashing-guide.md`)](docs/flashing-guide.md)** to back up your stock 1 MiB flash + eFuse and flash your initial `.uf2` via `ltchiptool`.
2. Copy [`esphome/secrets.yaml.example`](esphome/secrets.yaml.example) to `esphome/secrets.yaml` and fill in your credentials.
3. Point your ESPHome YAML directly to this self-contained repository:

```yaml
external_components:
  - source: github://reivajpg/aeh-w4g2-esphome@main
    components: [ac_hi]
    refresh: 1d
```

4. Choose a ready-to-use configuration from [`esphome/`](esphome/):
   - **Recommended (self-contained, full-featured):** [`esphome/daitsu-ac-hisense.yaml`](esphome/daitsu-ac-hisense.yaml) — uses `components/ac_hi` from this repo with `flow_control_pin: PA14`, the LibreTiny `v1.13`/`v1.14` `UART0 RX` fix, SWD release on `PA14`, presets, and tuned sensors for Daitsu `DS-12KKD WIFI`.
   - **Lightweight alternative:** [`esphome/daitsu-ac-pio2398.yaml`](esphome/daitsu-ac-pio2398.yaml) — uses [`pio2398/W4G2`](https://github.com/pio2398/W4G2) (`hisense`) with `flow_control_pin: PA14`.
   - **Minimal OTA & UART sniffer:** [`esphome/daitsu-ac-base-ota.yaml`](esphome/daitsu-ac-base-ota.yaml) — minimal firmware for initial bring-up, OTA verification, and `F4 F5 ... F4 FB` frame sniffing.

> **Troubleshooting slow Wi-Fi joins after OTA (watchdog resets):** The Realtek SDK Wi-Fi join can block for up to ~20 s (`RTW_JOIN_TIMEOUT`), while LibreTiny's default watchdog timeout is 10 s. If a module resets mid-join on a slow AP, extend the watchdog at boot (credit `@nelio12`, [#1](https://github.com/reivajpg/AEH-W4G2-ESPHome/pull/1)):
> ```yaml
> esphome:
>   on_boot:
>     priority: 600
>     then:
>       - lambda: lt_wdt_enable(30000);
> ```

---

## Documentation

| Guide | English | Español |
|---|---|---|
| **Flashing & Recovery Guide** (wiring, *Download Mode*, CH340 fix, `ltchiptool` backup/restore) | [`docs/flashing-guide.md`](docs/flashing-guide.md) | [`docs/es/flashing-guide.md`](docs/es/flashing-guide.md) |
| **Firmware Reverse Engineering & Protocol** (1 MiB map, `PA23`/`PA18`/`PA14` disassembly, LibreTiny `v1.13`/`v1.14` RX bug, 55-field table) | [`docs/firmware-analysis.md`](docs/firmware-analysis.md) | [`docs/es/firmware-analysis.md`](docs/es/firmware-analysis.md) |

---

## Repository Structure

```text
aeh-w4g2-esphome/
├── README.md                              # Main documentation (English)
├── README.es.md                           # Main documentation (Spanish)
├── components/
│   └── ac_hi/                             # Self-contained ESPHome component (RTL8710B RS-485 + UART0 RX fix)
├── docs/
│   ├── flashing-guide.md                  # Step-by-step wiring, Download Mode, CH340 & ltchiptool guide (EN)
│   ├── firmware-analysis.md               # Stock 1 MiB dump reverse engineering & protocol reference (EN)
│   ├── es/
│   │   ├── flashing-guide.md              # Flashing guide (ES)
│   │   └── firmware-analysis.md           # Firmware reverse engineering & protocol reference (ES)
│   ├── images/
│   │   ├── aeh-w4g2-pcb-front-case.jpg    # Front PCB (RF shield + RS-485 + JST) & AEH-W4G2 casing
│   │   ├── aeh-w4g2-pcb-back-wiring.jpg   # Back macro of MW11.01 PCB with soldered UART2 pads
│   │   ├── aeh-w4g2-workbench-setup.jpg   # Full bench programming setup with USB-TTL adapter
│   │   ├── daitsu-ds12kkd-indoor-unit.jpg # Daitsu DS-12KKD WIFI indoor unit running locally
│   │   ├── daitsu-ds12kkd-label.jpg       # Daitsu DS-12KKD WIFI technical nameplate (serial removed)
│   │   ├── ltchiptool-read-flash.jpg      # Screenshot of 1 MiB stock flash backup
│   │   └── ltchiptool-write-uf2.png       # Screenshot of ESPHome .uf2 flashing
│   └── logs/
│       └── esphome-build-example.txt      # Example ESPHome + LibreTiny build output
├── esphome/
│   ├── daitsu-ac-base-ota.yaml            # Minimal boot firmware (Wi-Fi + OTA + UART sniffer)
│   ├── daitsu-ac-hisense.yaml             # Recommended production config with ac_hi + PA14
│   ├── daitsu-ac-pio2398.yaml             # Lightweight alternative config with pio2398/W4G2
│   └── secrets.yaml.example               # Credentials template (copy to secrets.yaml)
└── tools/
    └── decode_hisense_frame.py            # CLI validator/decoder for F4 F5 ... F4 FB frames
```

---

## Security & Privacy

Binary flash dumps (`*.bin`), eFuse dumps, and local secrets are explicitly excluded via [`.gitignore`](.gitignore) because they contain:
- Your Wi-Fi SSID and password saved by the stock firmware.
- Unique factory device credentials (`PUB key`, `DEV_FEATURE_CODE`, `serial_no`, `phone_id`, MAC address).
- ESPHome API / OTA encryption keys.

**Never commit your `.bin` dumps or `secrets.yaml` to a public repository.**

---

## Credits & References

- [Druidblack/AC-Hisense](https://github.com/Druidblack/AC-Hisense) & [artshevchenko/AC-Hi](https://github.com/artshevchenko/AC-Hi) — Upstream base of the `ac_hi` component vendored and patched for RTL8710B in `components/ac_hi/`
- [pio2398/W4G2](https://github.com/pio2398/W4G2) — Initial AEH-W4G2 flashing documentation and `RingBufferFix` reference
- [LibreTiny](https://docs.libretiny.eu/) & [`ltchiptool`](https://github.com/libretiny-eu/ltchiptool)
