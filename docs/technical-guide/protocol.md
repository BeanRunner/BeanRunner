# Especificación del Protocolo de Red — BeanRunner (v1)

## 1. Transporte y Arquitectura
* **Capa de Transporte:** TCP/IP (`AF_INET`, `SOCK_STREAM`).
* **Codificación de Carga Útil:** JSON UTF-8.
* **Orden de Bytes (Endianness):** Network Byte Order (Big-Endian, `!`).

## 2. Estructura de la Trama (Frame Format)

```text
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|       Protocol Version        |        Payload Length         |
|          (16 bits)            |       (32 bits - parte alta)  |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|   Payload Length (baja)       |                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+                               +
|                     JSON Payload (UTF-8)                      |
|                        (N bytes...)                           |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
