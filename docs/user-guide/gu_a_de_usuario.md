# Guía de Usuario — BeanRunner

**BeanRunner** es un prototipo académico diseñado para enviar, ejecutar y supervisar trabajos locales o remotos como procesos independientes. Desarrollado para la materia *Programación de Sistemas Avanzados (2026B)* en el Centro Universitario de Ciencias Exactas e Ingenierías (CUCEI), Universidad de Guadalajara.

---

## 1. Descripción General y Capacidades

La versión actual permite gestionar trabajos desde una interfaz de línea de comandos interactiva o mediante el comando global `bean`, ofreciendo:

* **Ejecución aislada:** Ejecuta comandos como procesos hijos sin shell implícito, respetando comillas y capturando por separado `stdout` y `stderr` en un archivo centralizado (`outputs.jsonl`).
* **Control de concurrencia y cola:** Límite de 3 trabajos simultáneos (`max_concurrency = 3`) y hasta 5 trabajos en espera (`DEFAULT_MAX_QUEUE_SIZE = 5`) por defecto, con rechazo explícito al alcanzar la capacidad máxima.
* **Cancelación con escalamiento:** Intenta detener el proceso ordenadamente (`SIGTERM` / terminación suave) con un tiempo de gracia de 1 segundo; si el proceso no responde, aplica terminación forzosa (`SIGKILL` / `kill`) y espera hasta 1 segundo para confirmar la liberación de recursos.
* **Persistencia y recuperación:** Guarda metadatos de trabajos fuera del repositorio y concilia estados tras reinicios.
* **Idempotencia:** Cada invocación genera una clave de solicitud única (`request_id`); reintentos con la misma clave devuelven el trabajo original sin duplicarlo.
* **Operación local y remota sobre VPN:** El servicio local arranca automáticamente en loopback (`127.0.0.1:43827`), y puede exponerse explícitamente sobre una VPN privada con lista blanca de redes (`--allow-network`) y autenticación por token (`BEANRUNNER_AUTH_TOKEN`).

---

## 2. Requisitos del Sistema

* **Python:** Versión **3.10 o posterior**.
* **Sistema operativo objetivo:** Linux (Ubuntu 22.04 / 24.04) o Windows 10/11 mediante **WSL2** (también compatible de forma nativa con Windows para desarrollo).
* **Dependencias:** La ejecución usa únicamente la biblioteca estándar de Python. Instalar el comando global `bean` requiere `pip` y `setuptools`.
* **Herramientas opcionales:** `make` para atajos de verificación y pruebas.

---

## 3. Instalación

### 3.1. En Ubuntu o WSL2 (Recomendado)

Si usas Windows y aún no tienes una distribución Linux instalada, abre PowerShell como administrador y ejecuta:
```powershell
wsl --install -d Ubuntu
```

Dentro de la terminal de Ubuntu, actualiza paquetes, clona el repositorio e instala el comando `bean` en un entorno virtual aislado para no alterar el Python del sistema:

```bash
sudo apt update
sudo apt install -y python3 python3-venv git make

git clone https://github.com/AdminAlvarez/BeanRunner.git
cd BeanRunner

# Crear entorno virtual e instalar el comando global
python3 -m venv ~/.venvs/beanrunner
~/.venvs/beanrunner/bin/python -m pip install .
sudo ln -s "$HOME/.venvs/beanrunner/bin/bean" /usr/local/bin/bean

# Verificar instalación
bean --help
```

> **Modo desarrollo:** Si vas a modificar el código fuente, instala en modo editable para que `bean` apunte directamente al checkout actual:
> ```bash
> ~/.venvs/beanrunner/bin/python -m pip install -e .
> ```

### 3.2. En Windows (Nativo)

Instala el paquete utilizando el lanzador `py` desde CMD o PowerShell:

```powershell
git clone https://github.com/AdminAlvarez/BeanRunner.git
cd BeanRunner
py -m pip install .
# O en modo editable para desarrollo:
# py -m pip install -e .
```

Asegúrate de que la carpeta `Scripts` de tu instalación de Python esté agregada a la variable de entorno `PATH`, abre una terminal nueva y comprueba:
```powershell
bean --help
```

---

## 4. Uso del Comando Global `bean`

Al ejecutar cualquier operación normal por primera vez, `bean` inicia automáticamente el servicio en segundo plano escuchando en `127.0.0.1:43827` y se reconecta a él en invocaciones posteriores.

### 4.1. Comandos Principales

| Comando | Descripción |
| :--- | :--- |
| `bean <comando> [args...]` | Envía un programa del `PATH` para su ejecución (ej. `bean sleep 10`, `bean ls -la`). |
| `bean run <programa> [args...]` | Ejecuta un programa cuyo nombre coincide con un comando administrativo reservado (ej. `bean run jobs`). |
| `bean jobs` | Lista los trabajos persistidos del más viejo al más reciente, incluyendo la columna `EJECUTOR`. |
| `bean status <job-id>` | Consulta estado actual, PID, tiempos y metadatos de un trabajo. |
| `bean output <job-id>` | Muestra por separado las salidas estándar (`stdout`) y de error (`stderr`). |
| `bean metrics <job-id>` | Muestra estimaciones de duración, tiempo de CPU y memoria residente pico (si el SO lo soporta). |
| `bean cancel <job-id>` | Cancela un trabajo en cola o aplica escalamiento de terminación si está en ejecución. |
| `bean events` | Muestra la bitácora de eventos recientes del servicio. |
| `bean health` | Resume el estado de salud del servicio, trabajadores activos y capacidad de la cola. |
| `bean doctor` | Diagnostica la versión de Python, carpeta de datos, configuración y conectividad (sin iniciar el servicio). |
| `bean stop` | Detiene ordenadamente el servicio local. |
| `bean help [comando]` | Muestra la sintaxis y descripción general o de un comando específico (ej. `bean help cancel`). |

### 4.2. Opciones Globales y Códigos de Salida

Las opciones globales deben colocarse **antes** del subcomando:

```bash
bean --json jobs          # Devuelve salida estructurada en JSON (ideal para scripts)
bean --quiet cancel <id>  # Suprime mensajes de confirmación, conservando errores
bean --no-color jobs      # Desactiva secuencias de color ANSI en terminal
```

**Códigos de salida de la CLI:**
* `0`: Operación completada con éxito.
* `1`: Error operativo o del servicio (ej. trabajo no encontrado, cola saturada, error de conexión).
* `2`: Error de sintaxis o uso incorrecto de argumentos.

---

## 5. Modo Interactivo (`--interactive`)

Puedes iniciar la consola interactiva de dos formas equivalentes:
```bash
bean --interactive
# O directamente desde el módulo fuente:
python3 -m src.main --interactive
```

En terminales compatibles con `readline`, la tecla `Tab` autocompleta comandos y filtros de estado, y las flechas permiten navegar el historial almacenado en `cli_history.jsonl`.

### Comandos dentro de la Sesión Interactiva

| Comando | Acción |
| :--- | :--- |
| `submit <comando>` | Valida, registra y encola/ejecuta un trabajo; devuelve su ID. |
| `status <job-id>` | Consulta el estado, PID y metadatos del trabajo. |
| `list [ESTADO]` | Lista todos los trabajos o filtra por estado (`QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELED`, `INTERRUPTED`). |
| `output <job-id>` | Muestra `stdout` y `stderr` registrados para el trabajo. |
| `cancel <job-id>` | Cancela el trabajo en cola o detiene su proceso en ejecución. |
| `history` | Muestra el historial de comandos de la sesión interactiva. |
| `help` | Despliega la lista de comandos disponibles. |
| `exit` | Cierra la sesión interactiva y cancela los procesos que sigan activos. |

**Ejemplo de sesión:**
```text
beanrunner> submit python3 -c "print('hola desde BeanRunner')"
Trabajo aceptado: d8ee3403 (estado: QUEUED)
beanrunner> list
beanrunner> status d8ee3403
beanrunner> output d8ee3403
beanrunner> exit
```

### Modos de Demostración Rápida
* **Demostración automatizada de ejecución y cancelación:**
  ```bash
  python3 -m src.main --run-job-demo
  ```
* **Demostración de recepción y validación sin ejecutar procesos:**
  ```bash
  python3 -m src.main --demo
  ```

---

## 6. Configuración, Persistencia y Operación Remota (VPN)

### 6.1. Variables de Entorno y Rutas de Estado

Los metadatos, salidas (`outputs.jsonl`) e historial se almacenan **fuera del repositorio**:
* **Linux / WSL2:** `~/.local/state/beanrunner`
* **Windows:** `%LOCALAPPDATA%\BeanRunner`

| Variable | Propósito | Valor por defecto |
| :--- | :--- | :--- |
| `BEANRUNNER_DATA_DIR` | Sobrescribe el directorio donde se persisten los datos. | Ruta del sistema arriba indicada |
| `BEANRUNNER_HOST` | Dirección IP del servidor al que se conectará el cliente CLI. | `127.0.0.1` |
| `BEANRUNNER_PORT` | Puerto TCP del servicio. | `43827` |
| `BEANRUNNER_AUTH_TOKEN` | Token secreto compartido (mínimo 32 caracteres ASCII) para autenticar clientes. | Deshabilitado (opcional) |

### 6.2. Exposición Segura en Red Privada (VPN)

El acceso remoto está **deshabilitado por defecto**. Un cliente configurado con un `BEANRUNNER_HOST` remoto **no** arranca el servicio automáticamente en la máquina destino; el servidor debe iniciarse explícitamente en el equipo remoto:

1. **Generar y exportar un token de autenticación en ambos equipos** (nunca lo guardes en el repositorio):
   ```bash
   export BEANRUNNER_AUTH_TOKEN="tu_token_aleatorio_seguro_de_al_menos_32_caracteres"
   ```
2. **Iniciar el servidor en el equipo remoto** enlazado a la IP privada de la VPN y restringido mediante `--allow-network`:
   ```bash
   python3 -m src.server --host 10.8.0.2 --port 43827 --allow-network 10.8.0.0/24
   ```
   *(Consulta `docs/technical-guide/local-protocol.md` para detalles del protocolo, límites de conexiones simultáneas y reglas de firewall).*
3. **Conectar desde el equipo cliente:**
   ```bash
   export BEANRUNNER_HOST=10.8.0.2
   export BEANRUNNER_AUTH_TOKEN="tu_token_aleatorio_seguro_de_al_menos_32_caracteres"
   bean health
   bean sleep 15
   ```

> **Advertencia de seguridad:** El protocolo local no cifra el tráfico de red y ejecuta comandos directamente en el equipo servidor. Úsalo exclusivamente sobre una VPN privada de confianza, restringe el puerto TCP en el firewall y envía únicamente comandos confiables.

---

## 7. Pruebas y Verificación

Para validar el funcionamiento del sistema desde la raíz del repositorio:

```bash
# Ejecutar suite completa de pruebas unitarias
python3 -m unittest discover -s tests -v

# Ejecutar scripts de verificación funcional
python3 verif/scripts/verify_hito1.py
python3 verif/scripts/verify_hito3.py

# Atajos mediante Makefile (si make está instalado)
make check
make test
```

Los casos de prueba se encuentran en `verif/test-cases/` y los reportes de ejecución se almacenan en `verif/results/`.

---

## 8. Estructura del Repositorio y Equipo

```text
BeanRunner/
├── src/                   # Código fuente del servicio, motor de ejecución y CLI
├── tests/                 # Pruebas unitarias
├── docs/
│   ├── decisions/         # Registros de Decisiones de Arquitectura (ADR-001 a ADR-003)
│   ├── technical-guide/   # Modelo de estados y especificación del protocolo local
│   ├── user-guide/        # Guía de usuario (este documento)
│   └── ai-usage/          # Registros de apoyo con herramientas de IA
├── verif/                 # Plan de verificación, casos de prueba, scripts y resultados
└── project-management/    # Control de cambios e incidentes
```

### Equipo de Desarrollo (CUCEI — 2026B)

| Integrante | Responsabilidad Principal | GitHub |
| :--- | :--- | :--- |
| **Alvarez Orozco Admin** | Liderazgo; motor de procesos y concurrencia | `@AdminAlvarez` |
| **Avila Arellano Bryan Aaron** | CLI, redes y gestión del proyecto | `@AviAre16` |
| **Alvarado Ahedo Alan Ricardo** | Persistencia, registros y resiliencia | `@AlanAlvarado23` |
| **Ortega Gutiérrez Franco Josep** | QA, trazabilidad y repositorio | `@FrancoJOG` |