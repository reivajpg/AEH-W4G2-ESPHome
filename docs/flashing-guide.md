# AEH-W4G2 (`RTL8710BL`) Flashing & Backup Guide with `ltchiptool`

🌐 **English** | [Español](es/flashing-guide.md)

This guide documents the verified step-by-step process to read a full backup (1 MiB Flash + 256 B eFuse) and flash **ESPHome** onto a Hisense / Daitsu **AEH-W4G2** Wi-Fi module using an inexpensive **CH340** USB-TTL adapter.

---

## 1. Requirements

- **AEH-W4G2** Wi-Fi module removed from the indoor air conditioner unit.
- **3.3 V USB-TTL adapter** (tested with **WCH CH340**; FT232RL, CP2102, or CH343 also work great).
  > ⚠️ **Never apply 5 V to `TX2`/`RX2`**, as the RTL8710BL uses **3.3 V logic levels**.
- Stable **5 V power supply** connected to the module's main power connector (the AEH-W4G2 has an onboard 5 V → 3.3 V DC-DC regulator).
  > ⚠️ **Do NOT power the module from the USB-TTL adapter's `3.3V` pin**: Wi-Fi TX current spikes cause continuous brownout boot loops (visible in logs as repeated resets right after `RTL8195A[Driver]: set ssid [...]`).
- [`ltchiptool`](https://github.com/libretiny-eu/ltchiptool) (tested with **v4.15.0** on Windows).

---

## 2. Wiring (`UART2` Console & Flashing Interface)

| AEH-W4G2 Module | 3.3 V USB-TTL / Power Supply | Notes |
|---|---|---|
| `5V` (main connector) | External `+5V` supply | Stable main power |
| `GND` | Common `GND` (PSU + USB-TTL) | Shared ground is mandatory |
| `TX2` (`PA30` / `LOG_TX`) | USB-TTL `RX` | Also shorted to `GND` at power-up for *Download Mode* |
| `RX2` (`PA29` / `LOG_RX`) | USB-TTL `TX` | Disconnect briefly when power-cycling if back-powering occurs |

### Real Solder Points & Bench Setup

| Soldered Pads on Back Side (`MW11.01`) | Front Side & Casing (`AEH-W4G2 V1.00`) |
|---|---|
| ![AEH-W4G2 back PCB soldered pads](images/aeh-w4g2-pcb-back-wiring.jpg) | ![AEH-W4G2 front PCB and case](images/aeh-w4g2-pcb-front-case.jpg) |

![Full breadboard bench setup with USB-TTL adapter](images/aeh-w4g2-workbench-setup.jpg)

---

## 3. Entering *Download Mode* (No `CEN` Pin Required)

Unlike ESP8266/ESP32 boards, the **RTL8710B** has no `GPIO0` boot strap. Its ROM bootloader enters *Download Mode* when **`TX2` (`LOG_TX` / `PA30`) is held to `GND` during power-up**. Because the `CEN` reset pin is not exposed on the AEH-W4G2 pads, use a clean power cycle:

1. **Disconnect 5 V power** from the AEH-W4G2.
   - If your USB-TTL adapter back-powers the chip through `TX → RX2`, briefly disconnect `RX2` (or wait 3–5 seconds) to guarantee a full reset.
2. **Disconnect `TX2`** from the USB-TTL `RX` pin and **short `TX2` directly to `GND`**.
   - Avoid shorting it while still connected to USB-TTL `RX` if your adapter has a strong pull-up.
3. **Apply 5 V power** to the module.
4. **Wait ~1 second**.
5. **Without removing power**, release `TX2` from `GND` and reconnect **`TX2 → RX`** (and `RX2 → TX`) on the USB-TTL adapter.

### Alternative: No Jumper, From the Stock Firmware Console

While the module still runs the **stock firmware**, its `UART2` console can restart it straight into *Download Mode*. No `TX2 → GND` jumper is needed:

1. Wire `TX2`, `RX2`, `GND` and `5V` as in Section 2 and power the module normally.
2. Open a serial terminal at **`115200` 8N1**. You should see the Hisense log, and `?` lists the console commands.
3. Send:

   ```text
   reboot uartburn
   ```

4. **Close the terminal** and run `ltchiptool` as usual.

Verified on two modules with stock firmware `S1798.6.03.08.CM` (macOS, `ltchiptool v4.15.0`), for backup and for the first ESPHome flash. ESPHome does not provide this command, so keep the `TX2 → GND` method for recovery.

> ⚠️ The same console also has commands that erase or write flash and eFuse. Send only `reboot uartburn`.

### Quick Verification

- Opening a serial monitor at `115200` baud:
  - **In Download Mode (good):** `<RTL8195A>ROM:[V0.1]` does **NOT** appear. Only tiny bursts of garbage characters appear roughly every second (the ROM bootloader attempting to link at `1,500,000` baud).
  - **Normal boot (retry):** `<RTL8195A>ROM:[V0.1]` and Hisense boot logs appear. Repeat from Step 1 and make sure there is no parasitic power via `RX2`.
- **Close any serial monitor** and uncheck **Auto Open** in `ltchiptool`'s *Terminal* tab before clicking *Start*.

---

## 4. Verified `ltchiptool v4.15.0` Settings (CH340 Fix)

### Known CH340 Issue (`not enough data received (1023)`)

Leaving `Flashing (read/write)` on `Default` (`460800` baud) commonly causes CH340 adapters to drop 1 byte per 1024-byte block due to clock drift (~2.1%) and a small RX FIFO:

```text
I: Transmission successful (ACK received).
I: Transmission successful (ACK received).
E: Data read error at 0x9000. Trying 9 more times: Timeout in read(1024) - not enough data received (1023)
W: Dumping failed at 0x9000, discarding 1 blocks...
```

### Verified Reliable Baud Rates

| `ltchiptool` Setting | Reading (Backup) | Writing (`.uf2` Flash) |
|---|---|---|
| **Chip family** | `Realtek AmebaZ` | `Realtek AmebaZ` |
| **Linking** | `Default` (`1500000`) | `Default` (`1500000`) |
| **Flashing (read/write)** | **`115200`** or **`230400`** | **`115200`** (100% reliable) |
| **Terminal tab → Auto Open** | Unchecked | Unchecked |

> **Important:** After every operation (or after any failed attempt), the ROM bootloader has already changed its internal baud rate. Always perform a **fresh Download Mode power cycle** (Section 3) before starting the next operation.

---

## 5. Step-by-Step: Backup & Flashing

### 5.1. Verify Chip Info

1. Enter *Download Mode*.
2. In `ltchiptool`: select your COM port, set `Chip family: Realtek AmebaZ`, select **Get chip info**, and click **Start**.
3. Expected output:
   - `Chip info: Unknown 0xF7` (**RTL8710BL**)
   - Flash ID `C8 40 14` (**1 MiB**)
   - `OTA2 Address: 0x8080000` (468 KiB OTA slots)

### 5.2. Back Up Stock Flash (1 MiB) & eFuse (256 B)

1. Perform a clean *Download Mode* power cycle.
2. Select **Read flash**, set `Flashing (read/write): 115200` (or `230400`), and click **Start**.
   - Save the resulting **1,048,576-byte (1 MiB)** file somewhere safe (never upload it publicly!).

![Reading the 1 MiB stock flash backup with ltchiptool](images/ltchiptool-read-flash.jpg)

3. Perform another *Download Mode* power cycle and run **Read eFuse** to back up the **256-byte** eFuse image.

### 5.3. Build & Flash ESPHome (`.uf2`)

1. Build your ESPHome YAML (e.g., [`esphome/daitsu-ac-base-ota.yaml`](../esphome/daitsu-ac-base-ota.yaml) or [`esphome/daitsu-ac-hisense.yaml`](../esphome/daitsu-ac-hisense.yaml)) and download the **`.uf2`** binary (`Manual Download → Factory / UF2`).
   - Verify in the build log that Flash usage is `< 100%` of **479,232 bytes** (`generic-rtl8710bn-2mb-468k`). **Never use a `788k` board profile**, as it exceeds the 1 MiB flash layout.
2. Perform a clean *Download Mode* power cycle.
3. In `ltchiptool`:
   - Select **Write flash / identify file** and load your `.uf2` file.
   - Set **Linking: `Default`** and **Flashing (read/write): `115200`**.
   - Click **Start** and wait for flashing into `OTA 1 (0x00B000)` to complete.

![Flashing ESPHome UF2 firmware with ltchiptool](images/ltchiptool-write-uf2.png)

4. Power-cycle the module normally (without shorting `TX2`). It will boot ESPHome, connect to your Wi-Fi, and from this point on all future updates can be done wirelessly over **OTA**.

---

## 6. Restoring the Stock Firmware

To revert the module back to factory Hisense / Daitsu firmware at any time:
1. Enter *Download Mode*.
2. In `ltchiptool`, choose **Write flash / identify file**, select your 1 MiB backup (`Start address: 0x0`, `Flashing: 115200`), and click **Start**.
