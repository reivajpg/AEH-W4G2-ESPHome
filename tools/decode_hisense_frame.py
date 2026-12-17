#!/usr/bin/env python3
"""Decodificador y validador de tramas UART/RS-485 del protocolo Hisense / Daitsu (AEH-W4G2).

Basado en la tabla de campos extraída del firmware original S1798.6.03.08.CM (offset 0x06A342).

Uso:
    python decode_hisense_frame.py "F4 F5 00 40 0B 00 00 00 00 FE 01 00 00 0A 04 00 01 58 F4 FB"
    python decode_hisense_frame.py "F4 F5 00 40 0C 00 00 01 01 FE 01 00 00 66 00 00 00 01 B3 F4 FB"
"""

from __future__ import annotations

import sys
from typing import Dict, List, Tuple

CMD_NAMES: Dict[Tuple[int, int], str] = {
    (0x0A, 0x04): "DevTypeCMD (consulta tipo de dispositivo)",
    (0x07, 0x01): "VerCMD (consulta versión software/protocolo)",
    (0x66, 0x00): "StatusCmd 102_0 (lectura/respuesta de estado)",
    (0x66, 0x40): "ProductType 102_64 (capacidades del equipo)",
    (0x65, 0x00): "ControlCmd 101_0 (escritura de control)",
    (0x65, 0x03): "ControlCmd Ext 101_3 (control extendido)",
}

WORK_MODES = {
    0: "FAN_ONLY",
    1: "HEAT",
    2: "COOL",
    3: "DRY",
    4: "AUTO/SMART",
}

# (nombre, rx_byte_offset_desde_15, rx_bit_start, rx_bit_len)
STATUS_FIELDS_102_0: List[Tuple[str, int, int, int]] = [
    ("t_fan_speed", 1, 1, 7),
    ("t_sleep", 2, 1, 7),
    ("t_work_mode", 3, 4, 3),
    ("t_power", 3, 3, 1),
    ("t_temp (target °C)", 4, 0, 7),
    ("f_temp_in (indoor °C)", 5, 0, 8),
    ("f_humidity (%)", 8, 0, 8),
    ("t_temp_type (0=C,1=F)", 11, 1, 1),
    ("t_up_down (swing V)", 20, 7, 1),
    ("t_left_right (swing H)", 20, 6, 1),
    ("t_eco", 20, 2, 1),
    ("t_super (turbo)", 20, 1, 1),
    ("t_purify", 21, 7, 1),
    ("t_fan_mute (quiet)", 21, 2, 1),
    ("t_dimmer (LED)", 22, 7, 1),
    ("f_filter", 22, 3, 1),
    ("f_voltage (V)", 35, 0, 16),
    ("t_8heat", 62, 0, 1),
]


def parse_hex_bytes(raw: str) -> bytes:
    cleaned = raw.replace("0x", " ").replace(",", " ").replace(":", " ")
    tokens = [t for t in cleaned.split() if t]
    return bytes(int(t, 16) for t in tokens)


def unstuff_f4(frame: bytes) -> bytes:
    """Elimina byte-stuffing (0xF4 0xF4 -> 0xF4) en el cuerpo entre cabecera y cola."""
    if len(frame) < 6:
        return frame
    body = frame[2:-2]
    out = bytearray()
    i = 0
    while i < len(body):
        out.append(body[i])
        if body[i] == 0xF4 and i + 1 < len(body) and body[i + 1] == 0xF4:
            i += 2
        else:
            i += 1
    return frame[:2] + bytes(out) + frame[-2:]


def extract_bits(payload: bytes, byte_off: int, bit_start: int, bit_len: int) -> int | None:
    if bit_len == 16:
        if byte_off + 1 >= len(payload):
            return None
        return payload[byte_off] | (payload[byte_off + 1] << 8)
    if byte_off >= len(payload):
        return None
    mask = (1 << bit_len) - 1
    return (payload[byte_off] >> bit_start) & mask


def decode_frame(raw_hex: str) -> None:
    raw = parse_hex_bytes(raw_hex)
    print(f"Raw ({len(raw)} B): {' '.join(f'{b:02X}' for b in raw)}")

    if len(raw) < 18 or raw[:2] != b"\xF4\xF5" or raw[-2:] != b"\xF4\xFB":
        print("[ERROR] La trama no tiene cabecera F4 F5 y cola F4 FB válidas.")
        return

    frame = unstuff_f4(raw)
    if len(frame) != len(raw):
        print(f"Unstuffed ({len(frame)} B): {' '.join(f'{b:02X}' for b in frame)}")

    declared_len = frame[4]
    expected_total = declared_len + 9
    cmd_type = frame[13]
    cmd_sub = frame[14]

    calc_crc = sum(frame[2:-4]) & 0xFFFF
    recv_crc = (frame[-4] << 8) | frame[-3]
    crc_ok = calc_crc == recv_crc

    print(f"Dirección/Flags : 0x{frame[2]:02X} 0x{frame[3]:02X} | Len declarada: {declared_len} (esperado {expected_total} B, real {len(frame)} B)")
    print(f"Cabecera red    : {' '.join(f'{b:02X}' for b in frame[5:13])}")
    print(f"Comando         : 0x{cmd_type:02X} 0x{cmd_sub:02X} -> {CMD_NAMES.get((cmd_type, cmd_sub), 'Desconocido')}")
    print(f"CRC16           : recibido=0x{recv_crc:04X}, calculado=0x{calc_crc:04X} -> {'OK' if crc_ok else 'ERROR'}")

    payload = frame[15:-4]
    print(f"Payload ({len(payload)} B)  : {' '.join(f'{b:02X}' for b in payload)}")

    # Decodificación de respuesta larga de estado (0x66 0x00)
    if cmd_type == 0x66 and cmd_sub == 0x00 and len(payload) > 6:
        print("\n--- Campos decodificados (Status 102_0) ---")
        for name, byte_off, bit_start, bit_len in STATUS_FIELDS_102_0:
            val = extract_bits(payload, byte_off, bit_start, bit_len)
            if val is None:
                continue
            extra = ""
            if name == "t_work_mode":
                extra = f" ({WORK_MODES.get(val, '?')})"
            elif name == "t_power":
                extra = " (ON)" if val else " (OFF)"
            print(f"  {name:<24}: {val}{extra}")

    # Decodificación rápida de comando de control (0x65 0x00)
    elif cmd_type == 0x65 and cmd_sub == 0x00 and len(payload) >= 5:
        print("\n--- Campos principales modificados (Control 101_0) ---")
        b18 = payload[3]
        if b18 & 0x04:
            print(f"  t_power  -> {'ON' if (b18 & 0x08) else 'OFF'}")
        if b18 & 0x10:
            mode = (b18 >> 5) & 0x07
            print(f"  t_mode   -> {mode} ({WORK_MODES.get(mode, '?')})")
        b19 = payload[4]
        if b19 & 0x01:
            print(f"  t_temp   -> {b19 >> 1} °C")
        b16 = payload[1]
        if b16 & 0x01:
            print(f"  t_fan    -> raw {b16 >> 1}")
        if len(payload) > 17 and (payload[17] & 0x50):
            print(f"  t_swing  -> byte[32]=0x{payload[17]:02X}")
        if len(payload) > 21 and (payload[21] & 0x40):
            print(f"  t_dimmer -> {'ON' if (payload[21] & 0x80) else 'OFF'}")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    decode_frame(" ".join(sys.argv[1:]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
