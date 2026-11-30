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
python -m src.server --data-dir <directorio> --host <IPv4-VPN> --allow-remote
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
| `jobs` | `status` opcional | Trabajos y tabla legible, del más viejo al más reciente. Los metadatos incluyen `execution_host` cuando el proceso ya inició. |
| `status` | `job_id` | Metadatos del trabajo. |
| `output` | `job_id` | `stdout` y `stderr` separados. |
| `cancel` | `job_id` | Resultado de la solicitud de cancelación. |
| `events` | `limit` opcional, máximo 500 | Eventos estructurados recientes. |
| `stop` | — | Cierre controlado del servicio local. |

`request_id` es obligatorio para enviar. Si se repite con el mismo comando y
directorio, se devuelve el trabajo ya registrado; reutilizarlo con otro
contenido se rechaza. Los envíos independientes usan claves distintas y crean
trabajos separados.

## Acceso remoto protegido por VPN

`--allow-remote` habilita las conexiones remotas explícitamente. Sin token,
el protocolo no autentica ni cifra las solicitudes. Usa este modo únicamente
dentro de una VPN privada o LAN de confianza, aplica reglas de firewall y no
expongas el puerto directamente a Internet.

Como control adicional, configura `BEANRUNNER_AUTH_TOKEN` en el proceso
servidor y en los clientes. Si el servidor tiene un token configurado, valida
cada solicitud mediante comparación segura; el token debe tener al menos 32
caracteres ASCII. La autenticación no cifra el tráfico: usa la VPN como canal
privado y cifrado, y no compartas el token por el repositorio, argumentos de
proceso o bitácoras.

La VPN proporciona el canal privado entre los equipos; si se configura, el
token autoriza las solicitudes de BeanRunner. Limita también el firewall del
equipo servidor para permitir el puerto únicamente desde la interfaz/red VPN.

### Conectar dos computadoras

1. Instala una VPN privada en ambas computadoras. Para una demostración rápida
   se puede usar Tailscale: inicia sesión en el mismo tailnet en ambos equipos
   y confirma que las políticas del tailnet permitan el tráfico entre ellos.
   También se puede usar una VPN WireGuard administrada por el equipo. No abras
   el puerto de BeanRunner en el router.
2. En la computadora servidora, identifica su IPv4 asignada por la VPN.
   Genera una clave aleatoria con Python y compártela con el cliente por un
   canal privado, no por Git:

   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

   Usa la misma clave en ambas computadoras; no la guardes en el repositorio.
3. En PowerShell, configura el servidor y arráncalo en la dirección VPN con el
   acceso remoto habilitado:

   ```powershell
   $env:BEANRUNNER_AUTH_TOKEN = "<clave-aleatoria-compartida>"
   python -m src.server --data-dir "$env:LOCALAPPDATA\BeanRunner" `
     --host "<IPv4-VPN-del-servidor>" --port 43827 --allow-remote
   ```

4. En la computadora cliente, configura la misma clave y la dirección VPN del
   servidor, luego ejecuta una operación `bean`:

   ```powershell
   $env:BEANRUNNER_AUTH_TOKEN = "<clave-aleatoria-compartida>"
   $env:BEANRUNNER_HOST = "<IPv4-VPN-del-servidor>"
   $env:BEANRUNNER_PORT = "43827"
   bean jobs
   bean python -c "print('trabajo remoto')"
   ```

Los comandos enviados se ejecutan en la computadora servidora, con sus
permisos y archivos. Conecta solo equipos de confianza y envía comandos que
ambos usuarios estén autorizados a ejecutar.

## Concurrencia y límites

El servidor atiende solicitudes con hilos concurrentes, con un máximo
configurable de conexiones activas (`--max-client-connections`, 32 por defecto).
Al alcanzar ese máximo, las conexiones adicionales reciben un rechazo explícito
sin bloquear el bucle de aceptación ni crear hilos ilimitados. El límite de
conexiones es independiente de `max_concurrency`, que controla procesos de
trabajo simultáneos; los trabajos restantes esperan en la cola.

## Cierre controlado

La operación `stop` y las señales del sistema operativo `SIGINT` y `SIGTERM`
solicitan el mismo cierre controlado. El servidor deja de aceptar conexiones,
espera a que los handlers activos terminen (las conexiones sin una solicitud
se descartan tras un timeout), y después cancela los trabajos en cola y los
procesos activos. El runner espera a que sus monitores recojan la salida y
persistan los estados finales antes de cerrar. Al completar la limpieza se
registra el evento `service_stopped`; el puerto queda disponible para un nuevo
arranque.
