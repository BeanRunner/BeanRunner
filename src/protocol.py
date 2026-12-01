import json
import socket
import struct
from typing import Any

PROTOCOL_VERSION = 1
HEADER_FORMAT = "!HI"  # ! = Network (big-endian), H = uint16 (versión), I = uint32 (longitud)
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # 6 bytes
MAX_PAYLOAD_SIZE = 10 * 1024 * 1024  # Límite de seguridad: 10 MB por trama


class ProtocolError(Exception):
    """Error de versión incompatible, trama corrupta o tamaño excedido."""


def pack_message(payload: dict[str, Any], version: int = PROTOCOL_VERSION) -> bytes:
    """Serializa un diccionario a JSON y antepone el encabezado binario de 6 bytes."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_PAYLOAD_SIZE:
        raise ProtocolError(f"Payload excede el máximo permitido ({MAX_PAYLOAD_SIZE} bytes).")
    header = struct.pack(HEADER_FORMAT, version, len(body))
    return header + body


def _recv_exact(sock: socket.socket, num_bytes: int) -> bytes:
    """Garantiza la lectura exacta de N bytes aunque el SO entregue fragmentos parciales."""
    buffer = bytearray()
    while len(buffer) < num_bytes:
        chunk = sock.recv(num_bytes - len(buffer))
        if not chunk:
            raise ConnectionResetError("Conexión cerrada por el extremo remoto durante la lectura.")
        buffer.extend(chunk)
    return bytes(buffer)


def unpack_message(sock: socket.socket) -> dict[str, Any]:
    """Lee el encabezado, valida la versión y reconstruye el payload completo."""
    header_bytes = _recv_exact(sock, HEADER_SIZE)
    version, payload_length = struct.unpack(HEADER_FORMAT, header_bytes)

    if version != PROTOCOL_VERSION:
        raise ProtocolError(
            f"Versión de protocolo no soportada: recibida v{version}, esperada v{PROTOCOL_VERSION}."
        )
    if payload_length > MAX_PAYLOAD_SIZE:
        raise ProtocolError(f"Tamaño de trama inválido: {payload_length} bytes.")

    body_bytes = _recv_exact(sock, payload_length)
    try:
        return json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"Payload JSON malformado: {exc}") from exc
