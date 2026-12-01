# Guía de Usuario — BeanRunner v1.0.0

Esta guía describe cómo instalar, iniciar, operar y diagnosticar BeanRunner en modo local y remoto sobre Linux (Ubuntu 22.04/24.04 o WSL2) sin privilegios de `root`.

## 1. Requisitos previos

- **Sistema operativo:** Linux (Ubuntu 22.04/24.04 nativo o sobre WSL2).
- **Intérprete:** Python 3.10 o superior (`python3 --version`).
- **Dependencias externas:** Ninguna; el servicio y el cliente utilizan únicamente la biblioteca estándar de Python.
- **Red (solo para modo remoto):** Red privada controlada (LAN autorizada o VPN como Tailscale/WireGuard). No expongas el servicio directamente a Internet.

## 2. Instalación desde un clon limpio

1. Clona el repositorio y selecciona la versión liberada:
   ```bash
   git clone https://github.com/BeanRunner/BeanRunner.git
   cd BeanRunner
   git checkout v1.0.0
   ```
2. Crea y activa un entorno virtual, e instala el comando `bean`:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   python3 -m pip install -e .
   ```
3. Verifica la instalación y la suite de pruebas en un solo comando:
   ```bash
   bean --help
   make re
   ```

## 3. Operación local (un solo equipo)

En modo local (`127.0.0.1` / `localhost`, puerto `43827`), el comando `bean` inicia automáticamente el servicio en segundo plano cuando aún no está activo.

### Ciclo de vida básico de un trabajo

```bash
# Enviar un comando como trabajo
bean submit python3 -c "import sys; print('salida-ok'); print('aviso-err', file=sys.stderr)"

# Listar todos los trabajos o filtrar por estado (QUEUED, RUNNING, SUCCEEDED, FAILED, CANCELED)
bean jobs
bean jobs RUNNING

# Consultar estado, PID, fechas y código de salida
bean status <JOB_ID>

# Consultar stdout y stderr capturados por separado
bean output <JOB_ID>

# Consultar métricas de proceso registradas
bean metrics <JOB_ID>

# Cancelar un trabajo en cola o en ejecución
bean submit python3 -c "import time; time.sleep(60)"
bean cancel <JOB_ID>
```

### Diagnóstico, salud, eventos y cierre controlado

```bash
# Verificar conectividad y resumen de salud del servicio
bean ping
bean health

# Consultar los eventos recientes del servicio (50 por defecto, máximo 500)
bean events 20

# Revisar entorno, carpeta de datos y estado del servicio
bean doctor

# Abrir consola interactiva (incluye historial y autocompletado)
bean --interactive

# Detener el servicio de forma controlada sin borrar el historial
bean stop
```

## 4. Operación remota (dos equipos en LAN o VPN)

El servicio nunca escucha en interfaces remotas por defecto. Para aceptar conexiones desde otro equipo debes indicar explícitamente la interfaz (`--host`) y al menos una IP o subred autorizada (`--allow-network <CIDR>`).

### Paso A: Iniciar el servidor en el Equipo Servidor

Genera un token compartido (mínimo 32 caracteres ASCII) y compártelo con el cliente por un canal privado (nunca lo subas a Git):

```bash
export BEANRUNNER_AUTH_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
echo "TOKEN=$BEANRUNNER_AUTH_TOKEN"

python3 -m src.server \
  --data-dir "$HOME/.local/state/beanrunner" \
  --host "<IP-VPN-SERVIDOR>" \
  --port 43827 \
  --max-concurrency 3 \
  --max-queue-size 100 \
  --allow-network "<IP-VPN-CLIENTE>/32"
```

*Nota de red:* Asegúrate de que el firewall del servidor permita el puerto TCP `43827` únicamente desde la interfaz de tu VPN o LAN autorizada. Puedes repetir `--allow-network` para autorizar más de una IP o rango CIDR (IPv4 o IPv6).

### Paso B: Conectar desde el Equipo Cliente

```bash
export BEANRUNNER_HOST="<IP-VPN-SERVIDOR>"
export BEANRUNNER_PORT="43827"
export BEANRUNNER_AUTH_TOKEN="<MISMO-TOKEN-DEL-SERVIDOR>"

bean ping
bean health
bean submit python3 -c "print('hola desde el cliente remoto')"
bean jobs
bean status <JOB_ID>
bean output <JOB_ID>
bean metrics <JOB_ID>
bean cancel <JOB_ID>
```

En modo remoto, el cliente **nunca** inicia un servidor local automáticamente y omite su directorio local (`cwd=None`) para ejecutar el comando bajo el entorno del servidor. Si un cliente intenta conectarse sin el token correcto o desde una IP fuera de `--allow-network`, la solicitud es rechazada explícitamente.

## 5. Referencia rápida de opciones y variables de entorno

### Opciones globales (se colocan antes del comando)

| Opción | Descripción |
|---|---|
| `--host <ip\|host>` | Dirección del servicio (por defecto `BEANRUNNER_HOST` o `127.0.0.1`). |
| `--port <puerto>` | Puerto TCP del servicio (por defecto `BEANRUNNER_PORT` o `43827`). |
| `--timeout <seg>` | Tiempo máximo de espera de red en segundos. |
| `--json` | Emite resultados estructurados en formato JSON. |
| `--quiet` | Suprime mensajes exitosos; los errores siguen visibles en `stderr`. |
| `--no-color` | Desactiva colores en la salida. |
| `--interactive` | Abre la sesión interactiva de `bean`. |

### Variables de entorno y ubicación de datos

| Variable | Uso | Valor por defecto (Linux / WSL2) |
|---|---|---|
| `BEANRUNNER_DATA_DIR` | Carpeta de metadatos, salidas y bitácoras. | `~/.local/state/beanrunner` |
| `BEANRUNNER_HOST` | Host del servicio objetivo. | `127.0.0.1` |
| `BEANRUNNER_PORT` | Puerto TCP del servicio. | `43827` |
| `BEANRUNNER_AUTH_TOKEN` | Token compartido (mínimo 32 caracteres ASCII). | Sin token (opcional en local) |

Dentro de `BEANRUNNER_DATA_DIR` se almacenan `jobs/<job_id>/metadata.json`, `outputs.jsonl` (salidas consolidadas), `events.jsonl` (bitácora de eventos) y `daemon.log` (registro del servicio).

## 6. Códigos de salida y solución de problemas

| Código | Significado |
|---|---|
| `0` | Operación completada correctamente. |
| `1` | Error de ejecución, autenticación, red o servicio no disponible. |
| `2` | Error de uso o argumentos inválidos en la CLI. |

- **El cliente remoto no conecta:** verifica que `src.server` esté activo en el servidor, que ambos equipos se alcancen por la VPN/LAN, que la IP del cliente esté dentro de `--allow-network` y que el puerto `43827` esté permitido en el firewall.
- **Error de autenticación:** confirma que `BEANRUNNER_AUTH_TOKEN` tenga exactamente el mismo valor (al menos 32 caracteres) en servidor y cliente.
- **Cola llena:** aumenta `--max-queue-size` o espera a que terminen trabajos activos antes de reenviar.