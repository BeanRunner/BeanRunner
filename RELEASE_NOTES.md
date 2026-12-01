# Release Notes — BeanRunner v1.0.0

**Fecha de liberación:** Diciembre 2026
**Etiqueta de Git:** `v1.0.0`
**Plataforma objetivo:** Linux (Ubuntu 22.04/24.04 y WSL2) con Python 3.10+
**Materia:** Programación de Sistemas Avanzados (2026B) — CUCEI, Universidad de Guadalajara

## Funciones principales

### 1. Ejecución aislada y concurrencia controlada
- Recepción y validación de comandos sin shell implícito, asignación de identificadores únicos y ejecución en procesos hijos aislados.
- Control de concurrencia simultánea (`max_concurrency`, 3 por defecto) y cola de espera acotada (`max_queue_size`) con rechazo explícito al alcanzar capacidad máxima.
- Cancelación cooperativa con escalado a terminación forzada (`kill`) y recolección de procesos hijos sin dejar procesos zombis.
- Idempotencia de envíos mediante `request_id` para evitar duplicación ante reintentos de red.

### 2. Servicio en red (LAN/VPN) y cierre controlado
- Servicio TCP JSON-lines (`src.server`) en modo loopback por defecto (`127.0.0.1:43827`); el acceso remoto requiere redes explícitas con `--allow-network`.
- Límite de conexiones concurrentes (`--max-client-connections`, 32 por defecto) con rechazo explícito ante saturación.
- Autenticación opcional mediante token compartido (`BEANRUNNER_AUTH_TOKEN`, mínimo 32 caracteres ASCII) validado en tiempo constante sobre red VPN privada.
- Cierre controlado mediante `bean stop` y señales POSIX (`SIGINT`/`SIGTERM`), drenando conexiones activas, cancelando trabajos en curso y liberando el puerto.

### 3. Cliente remoto y CLI (`bean`)
- Opciones globales `--host`, `--port`, `--timeout`, `--json`, `--quiet`, `--no-color` e `--interactive`.
- Ciclo de vida completo local y remoto: `ping`, `submit`/`run`, `jobs [estado]`, `status`, `output`, `cancel`, `events`, `doctor` y `stop`.
- Separación explícita entre modo local (auto-inicio del servicio) y modo remoto (sin auto-arranque local, omisión de `cwd` local y errores descriptivos ante fallas de conectividad).

### 4. Persistencia atómica y recuperación post-reinicio
- Persistencia por trabajo en `<data_dir>/jobs/<job_id>/` (`metadata.json`, `stdout.log`, `stderr.log`) mediante archivos temporales `.tmp`, `fsync()` y `os.replace()`.
- Recuperación limpia tras caídas abruptas (`SIGKILL` o corte de energía): limpieza automática de archivos `.tmp` huérfanos, descarte de directorios incompletos sin `metadata.json` y reparación de líneas truncadas en `events.jsonl`.
- Al reiniciar, los trabajos `RUNNING` interrumpidos se marcan como `FAILED` con causa explícita (sin reejecutarse automáticamente) y los `QUEUED` se reencolan en orden de creación.
- Validado con al menos 500 registros persistidos y consultas por debajo de 1 segundo.

## Limitaciones conocidas

- **Canal seguro delegado a la red:** El protocolo TCP JSON-lines no incluye cifrado TLS nativo; el despliegue remoto debe operar únicamente dentro de una VPN privada (Tailscale/WireGuard) o LAN confiable con reglas de firewall y `BEANRUNNER_AUTH_TOKEN`.
- **Captura de salidas al finalizar:** `stdout` y `stderr` se persisten en disco al concluir el proceso hijo, no mediante streaming en tiempo real mientras sigue en ejecución.
- **Atomicidad por archivo:** `metadata.json`, `stdout.log` y `stderr.log` se escriben atómicamente de forma individual, no como una transacción multi-archivo.
- **Sin privilegios elevados:** Los comandos se ejecutan bajo el usuario del servicio; no se admiten cargas que requieran privilegios de `root`.

## Defectos conocidos y alcance de esta versión

- Las pruebas automatizadas de esta entrega fueron verificadas en Ubuntu sobre WSL2 y Windows con Python 3.10+; cualquier cambio futuro de integración del equipo antes de la etiqueta `v1.0.0` debe revalidar `make re`.
- Los comandos enviados en modo remoto se ejecutan con el directorio de trabajo del servidor (`cwd=None`), por lo que rutas relativas del equipo cliente no se traducen automáticamente.
- El historial interactivo de la CLI (`cli_history.jsonl`) conserva las últimas 500 líneas por usuario local.

## Instrucciones de reproducción desde un clon limpio

### Construcción y verificación en un solo comando (Ubuntu / WSL2)

```bash
git clone [https://github.com/BeanRunner/BeanRunner.git](https://github.com/BeanRunner/BeanRunner.git)
cd BeanRunner
git checkout v1.0.0
make re