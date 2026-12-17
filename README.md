# Daitsu AC — Migración de módulo Wi-Fi AEH-W4G2 a ESPHome (Control 100 % Local)

Documentación completa, ingeniería inversa del firmware original y configuraciones de **ESPHome** para sustituir el firmware cloud de Hisense/ConnectLife en el módulo Wi-Fi **AEH-W4G2** (usado en aires acondicionados **Daitsu** / **Hisense** OEM) por control 100 % local en **Home Assistant**.

> **Estado actual del proyecto**
> - [x] Captura de logs por `UART2` e identificación real del hardware (`RTL8710BL` / 1 MiB Flash).
> - [x] Entrada fiable en *Download Mode* (`TX2 → GND` al encender) y resolución del bug de baudios con CH340.
> - [x] Copia de seguridad completa de la flash original (1 MiB) y eFuse (256 B) con `ltchiptool`.
> - [x] Compilación y primer flasheo exitoso de **ESPHome 2026.10.2** (`UF2` en `OTA 1`) con actualizaciones **OTA** operativas.
> - [x] Ingeniería inversa del dump original (`S1798.6.03.08.CM`): confirmación de pines UART/RS-485 (`PA23`, `PA18`, `PA14`) y extracción de la tabla completa de 55 campos del protocolo `F4 F5 ... F4 FB`.
> - [x] Compilación y actualización OTA exitosa del firmware completo `ac_hi` (`95,8 %` Flash, `14,1 %` RAM) con `flow_control_pin: PA14`.
> - [x] Diagnóstico y parche de regresión `UART0 RX` en LibreTiny `v1.13.0` / `v1.14.0` (`rtl8710b_uart_rx_fix.c`): recepción bidireccional completa verificada en vivo en **Daitsu DS-12KKD WIFI**.
> - [x] Adaptación del YAML específico para **Daitsu DS-12KKD WIFI** (solo swing vertical, escalado de corriente `0,1 A`, corrección de etiquetas de temperatura exterior/descarga y limpieza de entidades en Home Assistant).

---

## Resumen del hardware (AEH-W4G2)

Datos verificados directamente mediante `ltchiptool` y análisis del dump de flash y eFuse de este módulo (PCB **Hisense MW11 / `M2741E4(MW11.01) V1.00`**, carcasa **`AEH-W4G2 HARDWARE: V1.00`**):

| Vista frontal (PCB + carcasa) | Vista trasera (pads soldados `UART2` / `5V` / `GND`) |
|---|---|
| ![PCB frontal y carcasa AEH-W4G2](docs/images/aeh-w4g2-pcb-front-case.jpg) | ![PCB trasera con cables de programación soldados](docs/images/aeh-w4g2-pcb-back-wiring.jpg) |

| Parámetro | Valor verificado |
|---|---|
| **Módulo** | Hisense / Daitsu **AEH-W4G2** |
| **Unidad AC probada** | **Daitsu DS-12KKD WIFI** (3400 W frío / 3800 W calor, R32, Eurofred, SW `272` / Proto `534`) |
| **SoC** | Realtek **RTL8710BL** (`CHIPID: 0xF7`, familia AmebaZ / `RTL8710B`, reportado en ROM como `<RTL8195A>`) |
| **Memoria Flash** | **1 MiB** (`0x100000`, JEDEC `C8 40 14` — GigaDevice GD25Q80) |
| **Particiones OTA** | `OTA1 @ 0x00B000` y `OTA2 @ 0x080000` (**468 KiB máximos por firmware**) |
| **Firmware original** | `HISENSE_VERSION: S1798.6.03.08.CM` (compilado `Dec 8 2023`, nube `ac-eu-link.hijuconn.com:443`) |
| **Interfaz hacia el AC** | UART a **9600 baudios, 8N1** sobre transceptor **RS-485 half-duplex** |
| **Pines verificados en firmware** | `TX = PA23` (`GPIO23`), `RX = PA18` (`GPIO18`), **RS-485 DE/RE = `PA14` (`GPIO14`)** |
| **Consola / Flasheo (`UART2`)** | `LOG_TX = PA30` (`TX2`), `LOG_RX = PA29` (`RX2`), `GND`, alimentación **5 V** por conector principal |

### Unidad probada: Daitsu DS-12KKD WIFI

| Unidad interior en funcionamiento (control local HA) | Placa de características (`DS-12KKD WIFI`) |
|---|---|
| ![Unidad interior Daitsu DS-12KKD WIFI](docs/images/daitsu-ds12kkd-indoor-unit.jpg) | ![Etiqueta Daitsu DS-12KKD WIFI](docs/images/daitsu-ds12kkd-label.jpg) |

Capacidades verificadas en vivo mediante trama `0x66/0x40` (`len=44`):
- **Soportado:** modos `HEAT`, `COOL`, `DRY`, `FAN_ONLY`, `AUTO`, presets (`ECO`, `BOOST`, `SLEEP` 1–4, `Quiet`, `+8 °C`), oscilación **vertical** motorizada, `Display LED`, `Sonido comandos`, telemetría completa (temperatura interior, batería interior, exterior, batería exterior, descarga compresor, frecuencia compresor, voltaje y corriente).
- **No soportado por el modelo:** oscilación horizontal motorizada (`supports_horizontal_swing: false`), sensor de humedad (`humidity=0`), Hi-Nano (`purify=0`), posicionamiento 8-pasos (`swing8=0`).

---

## Estructura del repositorio

```text
aeh-w4g2-esphome/
├── README.md                           # Este documento
├── components/
│   └── ac_hi/                          # Componente ESPHome autocontenido (con parches RS-485 RTL8710B)
├── docs/
│   ├── flashing-guide.md               # Guía paso a paso: conexión, Download Mode, CH340 y ltchiptool
│   ├── firmware-analysis.md            # Ingeniería inversa del dump 1 MiB + eFuse y tabla completa del protocolo
│   ├── images/
│   │   ├── aeh-w4g2-pcb-front-case.jpg # PCB frontal (blindaje RF + RS-485 + JST) y carcasa AEH-W4G2
│   │   ├── aeh-w4g2-pcb-back-wiring.jpg# Macro trasero de la PCB MW11.01 con pads soldados
│   │   ├── aeh-w4g2-workbench-setup.jpg# Montaje completo en banco con adaptador USB-TTL
│   │   ├── daitsu-ds12kkd-indoor-unit.jpg # Unidad interior Daitsu DS-12KKD WIFI operando en local
│   │   ├── daitsu-ds12kkd-label.jpg    # Placa técnica Daitsu DS-12KKD WIFI (sin código de serie)
│   │   ├── ltchiptool-read-flash.jpg   # Captura de lectura del backup original (1 MiB)
│   │   └── ltchiptool-write-uf2.png    # Captura de escritura del firmware ESPHome (.uf2)
│   └── logs/
│       └── esphome-build-example.txt   # Log real de compilación con ESPHome 2026.10.2 + LibreTiny v1.13.0
├── esphome/
│   ├── daitsu-ac-base-ota.yaml         # Firmware mínimo de arranque (Wi-Fi + OTA + sniffer UART)
│   ├── daitsu-ac-hisense.yaml          # Config recomendada con ac_hi (este repositorio) + PA14
│   ├── daitsu-ac-pio2398.yaml          # Config ligera alternativa con pio2398/W4G2 + PA14
│   └── secrets.yaml.example            # Plantilla de credenciales (copiar a secrets.yaml)
└── tools/
    └── decode_hisense_frame.py         # Decodificador/validador de tramas F4 F5 ... F4 FB
```

---

## Guías y documentación

1. **[Guía de flasheo y recuperación (`docs/flashing-guide.md`)](docs/flashing-guide.md)**
   - Cómo entrar en *Download Mode* sin pin `CEN` (evitando alimentación parásita y brownouts).
   - Solución al error `Timeout in read(1024) - not enough data received (1023)` con adaptadores **CH340** (lectura a `115200`/`230400`, **escritura a `115200`**).
   - Backup de Flash + eFuse y carga del `.uf2` con `ltchiptool v4.15.0`.

2. **[Análisis del firmware original y protocolo (`docs/firmware-analysis.md`)](docs/firmware-analysis.md)**
   - Mapa real de la flash de 1 MiB (`IMG1`, `System Data`, `OTA1`, `OTA2`, `NVRAM`) y contenido del eFuse.
   - Desensamblado de `uart_init` (`0x067FE4`) y `set_device_rs485` (`0x067FAC`): confirmación de `PA23`, `PA18`, `PA14` (DE/RE con guardas de 5 ms) y `9600 8N1`.
   - Formato de trama `F4 F5 ... F4 FB`, checksum de 16 bits y comandos (`0x0A 0x04`, `0x07 0x01`, `0x66 0x40`, `0x66 0x00`, `0x65 0x00`, `0x65 0x03`).
   - Tabla completa de **55 campos AC** (extraída de `0x06A342`) y **18 campos deshumidificador** (`0x06A5D6`).

---

## Configuraciones de ESPHome

> **Límite crítico de flash (468 KiB):** al tener una flash de 1 MiB con dos ranuras OTA (`479.232 B` útiles cada una), evita activar `web_server` **y `captive_portal`** junto al componente `ac_hi`: `captive_portal` arrastra `ESPAsyncWebServer`, `AsyncTCP` y `DNSServer` (~35–45 KiB), provocando un desbordamiento en `XIP1`. Sin ambos, `ac_hi` compila con margen suficiente y mantiene OTA operativo.

1. Copia [`esphome/secrets.yaml.example`](esphome/secrets.yaml.example) a `esphome/secrets.yaml` y rellena tus credenciales.
2. Elige la configuración que prefieras:
   - **Recomendada (autocontenida y más completa):** [`esphome/daitsu-ac-hisense.yaml`](esphome/daitsu-ac-hisense.yaml) — usa el componente `ac_hi` incluido en este mismo repositorio (`github://reivajpg/aeh-w4g2-esphome@main`) con `flow_control_pin: PA14`, parches de temporización RS-485/SWD para RTL8710B, presets (`ECO`, `BOOST`, `SLEEP`, `QUIET`, `+8 °C`), LED y sonido.
   - **Alternativa ligera:** [`esphome/daitsu-ac-pio2398.yaml`](esphome/daitsu-ac-pio2398.yaml) — usa [`pio2398/W4G2`](https://github.com/pio2398/W4G2) (`hisense`) con `flow_control_pin: PA14`.
   - **Base mínima / depuración UART:** [`esphome/daitsu-ac-base-ota.yaml`](esphome/daitsu-ac-base-ota.yaml) — configuración usada inicialmente para validar Wi-Fi, OTA y capturar tramas `F4 F5 ... F4 FB`.

---

## Seguridad y privacidad

Los backups binarios de la flash (`*.bin`), el eFuse y las credenciales locales están excluidos explícitamente en [`.gitignore`](.gitignore) porque contienen:
- SSID y contraseña Wi-Fi almacenados por el firmware original.
- Claves del dispositivo (`PUB key`, `DEV_FEATURE_CODE`, `serial_no`, `phone_id`, dirección MAC).
- Claves de cifrado de API/OTA de ESPHome.

**Nunca subas tus dumps `.bin` ni tu `secrets.yaml` a un repositorio público.**

---

## Créditos y referencias

- [Druidblack/AC-Hisense](https://github.com/Druidblack/AC-Hisense) y [artshevchenko/AC-Hi](https://github.com/artshevchenko/AC-Hi) — Base original del componente `ac_hi` integrado en `components/ac_hi/`
- [pio2398/W4G2](https://github.com/pio2398/W4G2) — Documentación inicial de flasheo del AEH-W4G2 y parche `RingBufferFix`
- [LibreTiny](https://docs.libretiny.eu/) y [`ltchiptool`](https://github.com/libretiny-eu/ltchiptool)
