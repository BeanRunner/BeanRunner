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
explícita con una lista de redes autorizadas. Loopback siempre se permite; un
servidor enlazado a una interfaz remota rechaza el inicio si no recibe al menos
una IP/CIDR:

```text
python -m src.server --data-dir <directorio> --host 0.0.0.0 \
  --allow-network 192.168.1.0/24 --allow-network 10.8.0.4/32
```

Se admiten redes IPv4 e IPv6 y la opción `--allow-network` se puede repetir.
Solo las direcciones cliente incluidas en esa lista, además de loopback, reciben
solicitudes. Las IP no autorizadas reciben un rechazo JSON y se registran en la
bitácora. Un CIDR no comprueba por sí mismo que la red sea privada: configura
únicamente rangos de una LAN/VPN controlada y bloquea el puerto en el firewall
para el resto. El cliente remoto no inicia automáticamente un servicio.

## Delimitación y respuestas

La versión actual es `1.0` y cada solicitud debe incluir `"version":"1.0"`;
las versiones desconocidas o ausentes se rechazan explícitamente y se registran.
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
| `health` | — | Estado, tiempo activo, trabajos en cola/ejecución y errores recientes. |
| `submit` | `command` (argumentos separados), `request_id`, `cwd` | Metadatos e ID del trabajo. |
| `jobs` | `status` opcional | Trabajos y tabla legible. |
| `status` | `job_id` | Metadatos del trabajo. |
| `output` | `job_id` | `stdout` y `stderr` separados. |
| `metrics` | `job_id` | Métricas disponibles y métricas no soportadas. |
| `cancel` | `job_id` | Resultado de la solicitud de cancelación. |
| `events` | `limit` opcional, máximo 500 | Eventos estructurados recientes. |
| `stop` | — | Cierre controlado del servicio local. |

`request_id` es obligatorio para enviar. Si se repite con el mismo comando y
directorio, se devuelve el trabajo ya registrado; reutilizarlo con otro
contenido se rechaza. Los envíos independientes usan claves distintas y crean
trabajos separados.

## Límite de seguridad actual

El protocolo no incluye autenticación ni cifrado. La lista CIDR es un control de
acceso a nivel de red, no una identidad fuerte, y no reemplaza un firewall ni
una VPN. Las solicitudes permitidas pueden ejecutar comandos, cancelar
trabajos, consultar salidas y detener el servicio. Nunca expongas el puerto
directamente a Internet.
