# Protocolo TCP del servicio

El comando instalado `bean` es un cliente del servicio persistente. De forma
predeterminada, el cliente y el servicio se comunican por TCP en `127.0.0.1`;
el puerto es `43827` y puede configurarse con `BEANRUNNER_PORT`.

Para conectar un cliente a otro equipo se pueden usar `--host`, `--port` y
`--timeout`, por ejemplo:

```text
bean --host 192.168.1.50 --port 43827 ping
bean --host 192.168.1.50 jobs
```

En el equipo servidor, el acceso remoto es opcional y debe habilitarse de forma
explícita:

```text
python -m src.server --data-dir <directorio> --host 0.0.0.0 --allow-remote
```

Sin `--allow-remote`, el servidor solo acepta direcciones loopback. En modo
remoto el cliente no intenta iniciar ni detener automáticamente otro servicio.

## Delimitación y respuestas

Cada conexión lleva una solicitud JSON terminada por `\n`, seguida de una
respuesta JSON terminada por `\n`. Se permite que TCP fragmente o agrupe
lecturas: el cliente escribe con `sendall` y el servicio lee hasta el
delimitador. Una solicitud no puede exceder 1 MiB.

Las respuestas exitosas incluyen `"ok": true`; los rechazos incluyen
`"ok": false` y un mensaje en `"error"`. El cliente abre una conexión por
operación y una desconexión no detiene trabajos ni el servicio.

## Operaciones

| `operation` | Campos principales | Respuesta |
|---|---|---|
| `ping` | — | Disponibilidad del servicio. |
| `submit` | `command` (argumentos separados), `request_id`, `cwd` | Metadatos e ID del trabajo. |
| `jobs` | `status` opcional | Trabajos y tabla legible. |
| `status` | `job_id` | Metadatos del trabajo. |
| `output` | `job_id` | `stdout` y `stderr` separados. |
| `cancel` | `job_id` | Resultado de la solicitud de cancelación. |
| `events` | `limit` opcional, máximo 500 | Eventos estructurados recientes. |
| `stop` | — | Cierre controlado del servicio local. |

`request_id` es obligatorio para enviar. Si se repite con el mismo comando y
directorio, se devuelve el trabajo ya registrado; reutilizarlo con otro
contenido se rechaza. Los envíos independientes usan claves distintas y crean
trabajos separados.

## Límite de seguridad actual

El protocolo no incluye autenticación, cifrado ni una lista de redes permitidas.
`--allow-remote` permite ejecutar comandos, cancelar trabajos, consultar su
salida y detener el servicio desde cualquier cliente que alcance el puerto.
Por ello debe usarse únicamente en una LAN o VPN de confianza, con restricciones
del firewall, y nunca debe exponerse directamente a Internet.
