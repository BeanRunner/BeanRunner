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

### 2. Servicio en red (LAN/VPN), control de acceso y cierre controlado
- Servicio TCP JSON-lines (`src.server`) en modo loopback por defecto (`127.0.0.1:43827`); el acceso remoto exige redes o IPs explícitas mediante `--allow-network <CIDR>` (IPv4/IPv6 repetible).
- Límite de conexiones concurrentes (`--max-client-connections`, 32 por defecto) con rechazo explícito ante saturación y versionado estricto de protocolo (`1.0`).
- Autenticación opcional mediante token compartido (`BEANRUNNER_AUTH_TOKEN`, mínimo 32 caracteres ASCII) validado en tiempo constante sobre una VPN privada.
- Resumen de salud del servicio (`health`) con estado operativo, trabajos activos, cola y errores recientes.
- Cierre controlado mediante `bean stop` y señales POSIX (`SIGINT`/`SIGTERM`), drenando conexiones activas, cancelando trabajos en curso y liberando el puerto.

### 3. Cliente remoto y CLI (`bean`)
- Opciones globales `--host`, `--port`, `--timeout`, `--json`, `--quiet`, `--no-color` e `--interactive`.
- Ciclo de vida completo local y remoto: `ping`, `submit`/`run`, `jobs [estado]`, `status`, `output`, `metrics`, `cancel`, `events`, `health`, `doctor` y `stop`.
- Separación explícita entre modo local (auto-inicio del servicio) y modo remoto (sin auto-arranque local, omisión de `cwd` local y errores descriptivos ante fallas de conectividad).

### 4. Persistencia atómica, salidas consolidadas y recuperación post-reinicio
- Metadatos por trabajo en `<data_dir>/jobs/<job_id>/metadata.json` y salidas `stdout`/`stderr` consolidadas en `<data_dir>/outputs.jsonl` (con lectura y migración automática de archivos heredados `stdout.log`/`stderr.log`), escritas con archivos `.tmp`, `fsync()` y `os.replace()`.
- Recuperación limpia tras caídas abruptas (`SIGKILL` o corte de energía): limpieza automática de archivos `.tmp` huérfanos, descarte de directorios incompletos sin `metadata.json` y reparación de líneas truncadas en `events.jsonl`.
- Al reiniciar, los trabajos `RUNNING` interrumpidos se marcan como `FAILED` con causa explícita (sin reejecutarse automáticamente) y los `QUEUED` se reencolan en orden de creación.
- Validado con 500 registros persistidos y consultas por debajo de 1 segundo (`tests/test_storage.py`).

## Limitaciones conocidas

- **Canal seguro delegado a la red:** El protocolo TCP JSON-lines no incluye cifrado TLS nativo; el despliegue remoto debe operar únicamente dentro de una VPN privada (Tailscale/WireGuard) o LAN confiable con firewall y `BEANRUNNER_AUTH_TOKEN`.
- **Captura de salidas al finalizar:** `stdout` y `stderr` se persisten al concluir el proceso hijo, no mediante streaming en tiempo real mientras sigue en ejecución.
- **Métricas dependientes de la plataforma:** La recolección de métricas de proceso (`bean metrics`) depende del soporte del sistema operativo; los campos no disponibles se reportan explícitamente sin simular valores.
- **Atomicidad por archivo:** `metadata.json` y `outputs.jsonl` se reemplazan atómicamente de forma individual, no como una transacción multi-archivo.
- **Sin privilegios elevados:** Los comandos se ejecutan bajo el usuario del servicio; no se admiten cargas que requieran privilegios de `root`.

## Defectos conocidos y alcance de esta versión

- Los comandos enviados en modo remoto se ejecutan con el directorio de trabajo del servidor (`cwd=None`), por lo que las rutas relativas del equipo cliente no se traducen automáticamente.
- El historial interactivo de la CLI (`cli_history.jsonl`) conserva las últimas 500 líneas por usuario local.
- Los casos de prueba detallados cubren `TC-001` a `TC-008`; el resto de escenarios automatizados del Hito 3 se verifica mediante la suite de 83 pruebas en `tests/` y `verif/scripts/verify_hito3.py`.

## Instrucciones de reproducción desde un clon limpio

### Construcción y verificación en un solo comando (Ubuntu / WSL2)

```bash
git clone [https://github.com/BeanRunner/BeanRunner.git](https://github.com/BeanRunner/BeanRunner.git)
cd BeanRunner
git checkout v1.0.0
make re
```

`make re` limpia cachés previas, compila sintaxis de todo el repositorio (`check`), ejecuta las 83 pruebas unitarias/integración y corre `verif/scripts/verify_hito1.py` y `verif/scripts/verify_hito3.py`.

### Instalación del comando `bean` en entorno virtual

```bash
python3 -m venv venv
source venv/bin/activate
python3 -m pip install -e .
bean --help
```

### Operación remota básica (LAN / VPN)

En el equipo servidor (sustituye las IPs por las de tu VPN/LAN autorizada):

```bash
export BEANRUNNER_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
echo "TOKEN=$BEANRUNNER_AUTH_TOKEN"
python3 -m src.server --data-dir "$HOME/.local/state/beanrunner" \
  --host "<IP-VPN-SERVIDOR>" --port 43827 \
  --allow-network "<IP-VPN-CLIENTE>/32"
```

En el equipo cliente (usando el mismo token):

```bash
export BEANRUNNER_AUTH_TOKEN="<MISMO-TOKEN>"
export BEANRUNNER_HOST="<IP-VPN-SERVIDOR>"
export BEANRUNNER_PORT="43827"

bean ping
bean health
bean submit python3 -c "print('hola remoto')"
bean jobs
bean status <JOB_ID>
bean output <JOB_ID>
bean metrics <JOB_ID>
```