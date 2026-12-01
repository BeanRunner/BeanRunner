# BeanRunner

BeanRunner es un prototipo académico para enviar, ejecutar y supervisar
trabajos locales como procesos separados. Se desarrolla para la materia
Programación de Sistemas Avanzados (2026B), CUCEI, Universidad de Guadalajara.

## Hito 1 y avance actual

La versión actual permite iniciar trabajos locales desde una CLI interactiva,
asignarles un ID, ejecutarlos en procesos hijos con concurrencia limitada,
consultar/listar trabajos, cancelarlos y recuperar su código de salida y
`stdout`/`stderr`. Una entrada inválida se informa sin cerrar la sesión.

Tanto la CLI interactiva como el comando global `bean` persisten los metadatos
de los trabajos. `bean` usa un servicio que se inicia automáticamente para
loopback. También puede conectarse a un servicio remoto sobre una VPN privada
con autenticación opcional mediante token; los detalles están en la guía del
[protocolo local](docs/technical-guide/local-protocol.md).

Para una prueba sencilla entre dos equipos Ubuntu, consulta la
[guía rápida](docs/user-guide/prueba-rapida-linux.md).

## Requisitos

- Para ejecutar desde el código fuente: Python 3.10 o posterior.
- Sistema objetivo del equipo: Linux (Ubuntu 22.04/24.04 o WSL2).
- La aplicación usa la biblioteca estándar; instalar desde código fuente
  requiere `pip` y setuptools.
- `make` es opcional.

Para instalar el paquete autónomo de Linux sin Python, sigue la
[guía rápida](docs/user-guide/prueba-rapida-linux.md). Las instrucciones para
construirlo están en la [guía de empaquetado](docs/technical-guide/linux-packaging.md).

## Instalación en Ubuntu o WSL2

En Windows, instala Ubuntu si todavía no tienes una distribución:

```powershell
wsl --install -d Ubuntu
```

En la terminal de Ubuntu:

```bash
sudo apt update
sudo apt install -y python3 git make
git clone https://github.com/AdminAlvarez/BeanRunner.git
cd BeanRunner
```

## Ejecución interactiva

Desde la raíz del repositorio:

```bash
python3 -m src.main --interactive
```

Comandos disponibles:

| Comando | Acción |
|---|---|
| `submit <comando>` | Valida, registra y ejecuta un trabajo; muestra su ID. |
| `status <job-id>` | Consulta estado, PID y metadatos del trabajo. |
| `list [ESTADO]` | Lista los trabajos o filtra por estado. |
| `output <job-id>` | Muestra `stdout` y `stderr` cuando estén disponibles. |
| `cancel <job-id>` | Cancela un trabajo en cola o solicita terminar su proceso. |
| `help` | Muestra ayuda. |
| `exit` | Cierra la sesión y cancela procesos todavía activos. |

Ejemplo de sesión:

```text
beanrunner> submit python3 -c "print('hola')"
beanrunner> list
beanrunner> status <job-id>
beanrunner> output <job-id>
beanrunner> exit
```

## Instalar y usar el comando global `bean`

En Windows, instala BeanRunner con el Python que ejecutas desde CMD:

```powershell
py -m pip install .
```

Para desarrollo se puede usar `py -m pip install -e .`. El directorio `Scripts`
de esa instalación de Python debe estar en `PATH`; después abre una terminal
nueva y comprueba `bean --help`.

En Ubuntu/WSL, instala en un entorno virtual para no modificar el Python del
sistema administrado por `apt`:

```bash
sudo apt install -y python3-venv
python3 -m venv ~/.venvs/beanrunner
~/.venvs/beanrunner/bin/python -m pip install .
sudo ln -s "$HOME/.venvs/beanrunner/bin/bean" /usr/local/bin/bean
bean --help
```

Durante el desarrollo, usa `~/.venvs/beanrunner/bin/python -m pip install -e .`
para que la instalación editable apunte al checkout actual.

El comando `bean` inicia el servicio local automáticamente la primera vez y
se conecta a él en invocaciones posteriores. El servicio local escucha en
loopback (`127.0.0.1`). Para acceso remoto, inicia el servidor explícitamente
con `--host` apuntando a una interfaz privada y una o varias redes/IP
autorizadas mediante `--allow-network`; las IP fuera de la lista se rechazan.
El token `BEANRUNNER_AUTH_TOKEN` es opcional, pero recomendado; si se configura
en el servidor, también debe configurarse en los clientes. El servicio limita
las conexiones simultáneas y rechaza las que excedan el máximo. La VPN y
BeanRunner deben restringirse a dispositivos de confianza: los comandos se
ejecutan en el equipo servidor. Consulta
[`docs/technical-guide/local-protocol.md`](docs/technical-guide/local-protocol.md)
para los pasos y variables.

```text
bean sleep 10             # Envia el programa sleep como trabajo
bean run jobs             # Ejecuta un programa cuyo nombre es reservado
bean jobs                 # Lista trabajos persistidos
bean status <job-id>      # Consulta estado y metadatos
bean output <job-id>      # Consulta stdout y stderr
bean metrics <job-id>     # Consulta duración, CPU y memoria disponibles
bean cancel <job-id>      # Cancela un trabajo
bean events               # Muestra eventos recientes
bean health               # Resume la salud del servicio y la cola
bean doctor               # Diagnostica configuración y conexión al servicio
bean stop                 # Detiene el servicio local
```

`bean metrics <job-id>` muestra duración, tiempo de CPU y memoria residente
pico cuando el sistema operativo permite medirlos (Linux y Windows). Las
métricas que no se pudieron medir se indican explícitamente; el muestreo es
periódico y los valores son estimaciones, no límites ni cuotas del proceso.
`bean jobs` muestra los trabajos del más viejo al más reciente e incluye la
columna `EJECUTOR` con el nombre del equipo que inició cada proceso. Los
trabajos que aún no comenzaron y los registros antiguos sin ese dato muestran
`-`. Cada servicio lista los trabajos de su propio equipo.

### Ayuda y opciones de la CLI

`bean help <comando>` muestra la sintaxis y el propósito de un comando; por
ejemplo, `bean help cancel`. Las opciones globales deben ir antes del comando:

```text
bean --json jobs          # Salida JSON para scripts
bean --quiet cancel ID    # Oculta confirmaciones, conserva errores
bean --no-color jobs      # Desactiva colores en terminales compatibles
```

Los errores de uso devuelven código `2`; los errores del servicio u operación,
código `1`; las operaciones exitosas, código `0`. `bean doctor` revisa la
versión de Python, la carpeta de datos y la configuración del servicio, e
informa si el servicio local responde sin iniciarlo. El servicio se inicia
automáticamente cuando se ejecuta una operación normal.

En `bean --interactive`, Tab completa comandos y filtros de estado cuando la
plataforma dispone del módulo `readline`. El historial se guarda en
`cli_history.jsonl` dentro de la carpeta de datos, se puede consultar con
`history` y se recupera con las teclas de historial en terminales compatibles.
Las dos formas de abrir la consola (`bean --interactive` y
`python -m src.main --interactive`) usan la misma interfaz.

Los argumentos se ejecutan sin shell implícito. Por eso el ejecutable debe
existir en el `PATH` del sistema donde corre el servicio. `bean ls` ejecuta el
programa `ls` en el directorio desde donde se llamó; `bean jobs` lista el
historial de BeanRunner. Usa `bean run <programa>` para ejecutar un nombre que
coincida con un comando administrativo. El estado se guarda fuera del
repositorio:
`%LOCALAPPDATA%\BeanRunner` en Windows, `~/.local/state/beanrunner` en Linux,
o la ruta indicada por `BEANRUNNER_DATA_DIR`.
El puerto local predeterminado es `43827`; puede cambiarse con
`BEANRUNNER_PORT`.
`BEANRUNNER_HOST` selecciona la dirección del servicio para la CLI, y `--host`
selecciona la interfaz donde escucha el servidor. El acceso remoto está
deshabilitado por defecto y requiere una allowlist `--allow-network`; úsalo
únicamente por una VPN privada, limita el puerto con el firewall a esa red y
prefiere enlazar el servicio a la IPv4 privada de la VPN. El protocolo no cifra
el tráfico. Configura en ambos equipos un
`BEANRUNNER_AUTH_TOKEN` aleatorio de al menos 32 caracteres ASCII para exigir
autenticación; nunca lo guardes en el repositorio. Un cliente configurado para
un host remoto no inicia automáticamente un daemon en esa computadora: el
servidor debe arrancarse allí explícitamente.

Cada invocación genera una clave de solicitud única. La misma clave repetida
por un reintento de transporte devuelve el mismo trabajo; dos invocaciones
independientes del mismo comando crean trabajos distintos.

Los argumentos se separan respetando comillas, pero los trabajos se inician
sin shell implícito. Envía únicamente comandos y programas confiables.
`max_concurrency` es 3 por defecto; el resto de trabajos válidos espera en
cola hasta que haya un espacio disponible. La cola admite hasta 5 trabajos en
espera por defecto; al llenarse, los nuevos envíos se rechazan explícitamente
sin registrarse. Los trabajos en ejecución no cuentan para ese límite. Para
cambiarlo en el proyecto, modifica `DEFAULT_MAX_QUEUE_SIZE` en
`src/Job_Runner.py`; también se puede indicar `max_queue_size` al construir un
`JobRunner`.
Al finalizar o cancelar un trabajo, BeanRunner recoge el proceso hijo, drena y
cierra sus pipes de salida y espera a que termine el hilo monitor. El cierre
del runner cancela los trabajos activos y espera a que sus monitores finalicen.
La cancelación intenta primero terminar el proceso y espera 1 segundo; si sigue
activo, lo fuerza con `kill` y espera hasta 1 segundo para confirmar. Si tampoco
se confirma el cierre, informa el error y mantiene el proceso bajo supervisión.

Sin opciones, `python3 -m src.main` conserva el comportamiento de arranque
simple y termina después de mostrar un mensaje. Para una demostración
automatizada de ejecución y cancelación:

```bash
python3 -m src.main --run-job-demo
```

Para ver los ejemplos de recepción y validación sin ejecutar los comandos:

```bash
python3 -m src.main --demo
```

## Pruebas y verificación

```bash
python3 -m unittest discover -s tests -v
python3 verif/scripts/verify_hito1.py
python3 verif/scripts/verify_hito3.py
```

Con `make` también se puede ejecutar:

```bash
make check
make test
```

`make test` ejecuta la suite unitaria y el script end-to-end. Los casos de
prueba y los criterios están en [`verif/verification-plan.md`](verif/verification-plan.md)
y [`verif/test-cases/`](verif/test-cases/). El script `verify_hito3.py`
reporta PASS/FAIL por escenario y devuelve un código de salida no cero si
alguna verificación falla. Los reportes de corridas registradas se guardan en
[`verif/results/`](verif/results/).

La suite incluye pruebas para persistencia, salida separada, recuperación de
trabajos interrumpidos, idempotencia concurrente y protocolo local. Las salidas
de todos los trabajos se guardan en un único `outputs.jsonl`; cada registro
contiene `job_id`, `stdout` y `stderr`, por lo que conserva la procedencia y el
canal sin mezclar ambos flujos.

## Estructura

```text
src/                         Código del servicio local y la CLI
tests/                       Pruebas unitarias
docs/decisions/              ADR de arquitectura
docs/technical-guide/        Guías técnicas, incluido el modelo de estados
docs/ai-usage/               Registro del apoyo de herramientas de IA
verif/test-cases/            Casos de prueba funcionales
verif/scripts/               Verificación automatizada
verif/results/               Reportes de ejecución
project-management/          Control de cambios e incidentes
```

Los registros de [cambios e impacto](project-management/change-control.md) y
[incidentes](project-management/incident-register.md) se mantienen junto al
código para revisión y trazabilidad.

## Arquitectura y trazabilidad

- [ADR-001](docs/decisions/ADR-001.md): lenguaje y plataforma.
- [ADR-002](docs/decisions/ADR-002.md): aislamiento de procesos y concurrencia.
- [ADR-003](docs/decisions/ADR-003.md): persistencia y recuperación implementadas.
- [Modelo de estados](docs/technical-guide/state-model.md): ciclo de vida
  implementado y funciones futuras distinguidas.
- [Matriz de trazabilidad](verif/traceability-matrix.md): relación de RF-01 a
  RF-30 y RNF-01 a RNF-34 con diseño, implementación, pruebas y excepciones.

## Equipo

| Integrante | Responsabilidad principal | GitHub |
|---|---|---|
| Alvarez Orozco Admin | Liderazgo; motor de procesos y concurrencia | [@AdminAlvarez](https://github.com/AdminAlvarez) |
| Avila Arellano Bryan Aaron | CLI, redes y gestión del proyecto | [@AviAre16](https://github.com/AviAre16) |
| Alvarado Ahedo Alan Ricardo | Persistencia, registros y resiliencia | [@AlanAlvarado23](https://github.com/AlanAlvarado23) |
| Ortega Gutiérrez Franco Josep | QA, trazabilidad y repositorio | [@FrancoJOG](https://github.com/FrancoJOG) |

## Estado de entrega

Los reportes históricos de Hito 1 incluyen Windows con Python 3.14.3 y Ubuntu
sobre WSL2 con Python 3.14.4. La verificación de los cambios actuales debe
consultarse por separado en [`verif/results/`](verif/results/); no se atribuye
a Linux evidencia ejecutada solo en Windows.
