# Guía de flasheo del módulo AEH-W4G2 (RTL8710BL) con `ltchiptool`

🌐 [English](../flashing-guide.md) | **Español**

Esta guía resume el procedimiento verificado paso a paso para leer el backup completo (Flash 1 MiB + eFuse) y programar **ESPHome** en el módulo Wi-Fi **AEH-W4G2** usando un adaptador USB-TTL económico (**CH340**).

---

## 1. Requisitos

- Módulo **AEH-W4G2** desmontado de la unidad interior del aire acondicionado.
- Adaptador **USB-TTL a 3,3 V** (probado con **WCH CH340**, también recomendados FT232RL, CP2102 o CH343).
  > ⚠️ **Nunca apliques 5 V a los pines `TX2`/`RX2`**, el RTL8710BL trabaja con lógica de **3,3 V**.
- Fuente estable de **5 V** para alimentar el módulo por su conector principal (el AEH-W4G2 incorpora su propio regulador DC-DC de 5 V → 3,3 V).
  > ⚠️ **Evita alimentar el módulo desde el pin `3.3V` del adaptador USB-TTL**: al encender el Wi-Fi se producen picos de consumo y reinicios en bucle (*brownout*), visibles en el log como reinicios repetidos tras `RTL8195A[Driver]: set ssid [...]`.
- [`ltchiptool`](https://github.com/libretiny-eu/ltchiptool) (probado con **v4.15.0** en Windows).

---

## 2. Conexiones (`UART2` de consola/programación)

| Módulo AEH-W4G2 | Adaptador USB-TTL (3,3 V) / Fuente | Notas |
|---|---|---|
| `5V` (conector principal) | Fuente externa `+5V` | Alimentación principal estable |
| `GND` | `GND` común (fuente + USB-TTL) | Imprescindible compartir masa |
| `TX2` (`PA30` / `LOG_TX`) | `RX` del USB-TTL | También se usa puenteado a `GND` para entrar en *Download Mode* |
| `RX2` (`PA29` / `LOG_RX`) | `TX` del USB-TTL | Desconectar al cortar 5 V si produce alimentación parásita |

### Fotos reales de los puntos de soldadura y montaje en banco

| Pads soldados en la cara trasera (`MW11.01`) | Cara frontal y carcasa (`AEH-W4G2 V1.00`) |
|---|---|
| ![Pads soldados en PCB trasera AEH-W4G2](../images/aeh-w4g2-pcb-back-wiring.jpg) | ![PCB frontal y carcasa AEH-W4G2](../images/aeh-w4g2-pcb-front-case.jpg) |

![Montaje completo en banco de pruebas con protoboard](../images/aeh-w4g2-workbench-setup.jpg)

---

## 3. Cómo entrar en modo programación (*Download Mode*)

El **RTL8710B** no dispone de un pin `GPIO0` como los ESP8266/ESP32. El bootloader ROM entra en modo descarga si detecta **`TX2` (`LOG_TX` / `PA30`) conectado a `GND` durante el arranque**. Como el pin `CEN` (reset) no es accesible fácilmente en el AEH-W4G2, se realiza por ciclo de alimentación:

1. **Desconecta la alimentación de 5 V** del módulo AEH-W4G2.
   - Si tu adaptador USB-TTL inyecta corriente parásita por `TX → RX2`, desconecta también `RX2` un instante (o espera 3–5 segundos) para garantizar un reset completo.
2. **Desconecta `TX2`** del pin `RX` del adaptador USB-TTL y **puentea `TX2` directamente a `GND`**.
   - No lo puentees en paralelo con el USB-TTL conectado si el adaptador tiene pull-up fuerte.
3. **Conecta la alimentación de 5 V** al módulo.
4. **Espera ~1 segundo**.
5. **Sin quitar la alimentación**, desconecta `TX2` de `GND` y vuelve a conectar **`TX2 → RX`** (y `RX2 → TX`) en el adaptador USB-TTL.

### Alternativa: sin puente, desde la consola del firmware original

Mientras el módulo conserve el **firmware original**, su consola `UART2` puede reiniciarlo directamente en *Download Mode*, sin puentear `TX2 → GND`:

1. Conecta `TX2`, `RX2`, `GND` y `5V` como en la sección 2 y alimenta el módulo normalmente.
2. Abre una consola serie a **`115200` 8N1**. Verás el log de Hisense, y `?` muestra los comandos disponibles.
3. Envía:

   ```text
   reboot uartburn
   ```

4. **Cierra la consola serie** y usa `ltchiptool` como siempre.

Verificado en dos módulos con firmware original `S1798.6.03.08.CM` (macOS, `ltchiptool v4.15.0`), tanto para el backup como para el primer flasheo de ESPHome. ESPHome no ofrece este comando, así que conserva el método `TX2 → GND` para recuperar el módulo.

> ⚠️ Esa misma consola incluye comandos que borran o escriben la flash y la eFuse. Envía solo `reboot uartburn`.

### Verificación rápida

- Si abres una consola serie a `115200` baudios:
  - **En Download Mode (correcto):** NO aparece `<RTL8195A>ROM:[V0.1]`. Solo aparecen pequeños bloques de caracteres basura cada ~1 s (el bootloader ROM intentando enlazar a `1.500.000` baudios).
  - **Arranque normal (incorrecto):** vuelve a salir `<RTL8195A>ROM:[V0.1]` y el log de Hisense. Repite desde el paso 1 comprobando la alimentación parásita.
- **Cierra la consola serie** y asegúrate de desmarcar **Auto Open** en la pestaña *Terminal* de `ltchiptool` antes de pulsar *Start*.

---

## 4. Ajustes probados en `ltchiptool v4.15.0` (con CH340)

### Problema conocido con CH340 (`not enough data received (1023)`)

Si dejas `Flashing (read/write)` en `Default` (`460800` baudios), el CH340 suele perder 1 byte en cada bloque de 1024 bytes debido a su error de reloj (~2,1 %) y su pequeño buffer RX:

```text
I: Transmission successful (ACK received).
I: Transmission successful (ACK received).
E: Data read error at 0x9000. Trying 9 more times: Timeout in read(1024) - not enough data received (1023)
W: Dumping failed at 0x9000, discarding 1 blocks...
```

### Velocidades verificadas que SÍ funcionan

| Parámetro en `ltchiptool` | Lectura (Backup) | Escritura (Flasheo `.uf2`) |
|---|---|---|
| **Chip family** | `Realtek AmebaZ` | `Realtek AmebaZ` |
| **Linking** | `Default` (`1500000`) | `Default` (`1500000`) |
| **Flashing (read/write)** | **`115200`** o **`230400`** | **`115200`** (fiable 100 %) |
| **Pestaña Terminal → Auto Open** | Desmarcado | Desmarcado |

> **Importante:** tras cada operación (o si una operación falla), el chip ya cambió su velocidad interna. Haz siempre un **ciclo limpio de Download Mode** (sección 3) antes de lanzar la siguiente operación.

---

## 5. Paso a paso: Backup y flasheo

### 5.1. Comprobar información del chip

1. Entra en *Download Mode*.
2. En `ltchiptool`: selecciona tu puerto COM, `Chip family: Realtek AmebaZ`, marca **Get chip info** y pulsa **Start**.
3. Deberías ver:
   - `Chip info: Unknown 0xF7` (corresponde a **RTL8710BL**)
   - Flash ID `C8 40 14` (**1 MiB**)
   - `OTA2 Address: 0x8080000` (ranuras OTA de 468 KiB)

### 5.2. Hacer copia de seguridad (Flash 1 MiB + eFuse)

1. Haz un ciclo limpio de *Download Mode*.
2. Selecciona **Read flash** con `Flashing (read/write): 115200` (o `230400`) y pulsa **Start**.
   - Guarda el archivo resultante de exactamente **1.048.576 bytes (1 MiB)** en un lugar seguro (fuera del repositorio público).

![Lectura de la flash original de 1 MiB con ltchiptool](../images/ltchiptool-read-flash.jpg)

3. Haz otro ciclo limpio de *Download Mode* y ejecuta **Read eFuse** para guardar los **256 bytes** del eFuse.

### 5.3. Compilar y flashear ESPHome (`.uf2`)

1. Compila tu YAML de ESPHome (por ejemplo [`esphome/daitsu-ac-base-ota.yaml`](../../esphome/daitsu-ac-base-ota.yaml) o [`esphome/daitsu-ac-hisense.yaml`](../../esphome/daitsu-ac-hisense.yaml)) y descarga el binario **`.uf2`** (`Manual Download → Factory / UF2`).
   - Verifica en el log de compilación que el uso de Flash sea `< 100 %` de los **479.232 bytes** (`generic-rtl8710bn-2mb-468k`). **Nunca uses placas de `788k`**, sobrescribirían la flash de 1 MiB.
2. Haz un ciclo limpio de *Download Mode*.
3. En `ltchiptool`:
   - Selecciona **Write flash / identify file** y carga tu archivo `.uf2`.
   - Configura **Linking: `Default`** y **Flashing (read/write): `115200`**.
   - Pulsa **Start** y espera a que complete la escritura en `OTA 1 (0x00B000)`.

![Flasheo del firmware UF2 de ESPHome con ltchiptool](../images/ltchiptool-write-uf2.png)

4. Reinicia el módulo (desconecta y vuelve a conectar 5 V sin puentear `TX2`). El módulo arrancará con ESPHome, se conectará a tu Wi-Fi y a partir de ese momento podrás actualizarlo directamente por **OTA** sin volver a soldar ni conectar el USB-TTL.

---

## 6. Restaurar el firmware original (si alguna vez lo necesitas)

Si quieres devolver el módulo al estado de fábrica de Hisense/Daitsu:
1. Entra en *Download Mode*.
2. En `ltchiptool`, selecciona **Write flash / identify file**, elige tu backup de 1 MiB (`Start address: 0x0`, `Flashing: 115200`) y pulsa **Start**.
