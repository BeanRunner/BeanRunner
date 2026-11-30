# Bitácora de Uso de Inteligencia Artificial

**Autor:** Bryan Aarón Avila Arellano  
**Herramienta Utilizada:** Gemini  
**Módulos / Funcionalidades:**  
- **Hito 1:** `JobManager` (Listado y Cancelación de Trabajos - RF-09, RF-10), Pruebas Unitarias y Debugging de Integración.  
- **Avance 03 (Hito Final):** Cliente Remoto TCP (`#56`), Operaciones Remotas de Ciclo de Vida (`#57`), Recuperación Post-Reinicio y Persistencia (`#59`), Empaquetado, Versionado y Release Notes (`#64`).

---

## Parte 1 — Hito 1 (Avance 1)

### 1. Propósito General
Se utilizó asistencia de Inteligencia Artificial durante el desarrollo del Hito 1 (Avance 1) para comprender los requerimientos técnicos del proyecto, estructurar el código inicial de los módulos asignados y resolver problemas para la integración del código.

### 2. Casos de Uso Específicos

#### A. Comprensión de Requisitos y Teoría
* **Interacción:** Se solicitó a la IA explicar la diferencia entre el uso de hilos (`threading`) y procesos (`subprocess`) en Python para cumplir con el requerimiento de aislamiento.
* **Resultado:** Comprensión profunda de cómo Linux maneja los procesos hijos, la asignación de PIDs y el uso de señales POSIX. Esto permitió entender por qué un proceso cancelado arroja un *Exit Code* de `-15` (SIGTERM).

#### B. Generación de Código y Estructura
* **Interacción:** Se requirió apoyo para crear la clase `JobManager` enfocada en cumplir los requerimientos **RF-09** (Listar trabajos) y **RF-10** (Cancelar trabajos).
* **Resultado:** Generación de la lógica para filtrar trabajos por estado, formatear la salida en una tabla legible para la CLI y manejar el estado de cancelación en memoria antes de acoplarlo al sistema de procesos.

#### C. Refactorización e Integración Continua
* **Interacción:** Tras el *push* y la refactorización arquitectónica realizada por el equipo (orquestador `JobRunner`), se usó la IA para analizar los cambios remotos y entender cómo adaptar el `JobManager`.
* **Resultado:** Se integró exitosamente el módulo de listado y cancelación delegando la llamada POSIX al `JobExecutor`, respetando el patrón de concurrencia y los bloqueos (`threading.RLock`) del nuevo motor central.

#### D. Resolución de Errores (Debugging)
* **AttributeError en `executor.py`:** Se diagnosticó un fallo al ejecutar el comando `status`, causado porque las fechas se estaban guardando como texto (`.isoformat()`) prematuramente en lugar de objetos `datetime` nativos.

#### E. Apoyo para flujo GitHub y terminal WSL2
* Se utilizó la IA como guía práctica para comandos de Git y administración básica del repositorio en Ubuntu sobre WSL2.

---

## Parte 2 — Avance 03 (Entrega Final v1.0.0)

### 1. Propósito General
Durante el Avance 03 se utilizó Gemini como apoyo para diseñar, implementar, probar e integrar la capa cliente remota TCP, reforzar la recuperación de persistencia ante reinicios bruscos y preparar el empaquetado reproducible del repositorio. Cada cambio propuesto fue revisado, adaptado al código vigente del equipo y validado en Ubuntu sobre WSL2.

### 2. Casos de Uso Específicos y Verificación

#### A. Cliente Remoto y Comandos Básicos (`#56`)
* **Alcance:** Adaptar `src/service.py` y `src/cli.py` para aceptar `--host`, `--port` y `--timeout`, distinguir entre direcciones loopback y remotas (`is_local_host` / `is_remote`), deshabilitar el auto-arranque local en conexiones remotas, agregar el comando `bean ping` y actualizar `bean doctor` para reportar servicios remotos inalcanzables.
* **Cambios relacionados:** `src/service.py`, `src/cli.py`, `tests/test_service.py`, `tests/test_cli.py` (integrado en `main` mediante PR #75 y #76).
* **Verificación:** 17 pruebas unitarias en `tests/test_service.py` y `tests/test_cli.py` en `OK`, más pruebas manuales con `bean ping` local y `bean --host 192.0.2.10 --timeout 1 ping` verificando timeout y error descriptivo.

#### B. Recuperación Post-Reinicio y Persistencia (`#59`)
* **Alcance:** Blindar `JobStore`, `EventLog` y `JobRunner` frente a cierres bruscos (`SIGKILL` o interrupciones durante escritura) sin dejar el repositorio inutilizable (RF-12, RF-13, RNF-06, RNF-11, RNF-28, RNF-31).
* **Cambios relacionados:**
  * `src/storage.py`: limpieza automática de archivos `.tmp` huérfanos y descarte seguro de directorios de trabajos incompletos sin `metadata.json`, conservando el rechazo explícito ante metadatos corruptos.
  * `src/events.py`: método `recover()` para truncar líneas parciales al final de `events.jsonl`.
  * `src/Job_Runner.py`: ejecución de recuperación al arrancar, evento `storage_recovered` y resumen `recovery_summary`.
  * `tests/test_storage.py`: 6 pruebas nuevas incluyendo caída brusca real con `SIGKILL` y persistencia/consulta de 500 trabajos (< 1 s).
* **Verificación:** `python3 -W default -m unittest tests/test_storage.py tests/test_job_runner.py tests/test_idempotency.py -v` → **25 tests OK** y `make check` sin errores.

#### C. Operaciones Remotas de Ciclo de Vida (`#57`)
* **Alcance:** Exponer métodos explícitos de operaciones remotas en `ServiceClient` (`ping`, `submit_job`, `list_jobs`, `get_status`, `get_output`, `cancel_job`), agregar el subcomando explícito `bean submit`, asegurar la separación de `STDOUT`/`STDERR` y validar el flujo completo autenticado con `BEANRUNNER_AUTH_TOKEN`.
* **Cambios relacionados:** `src/service.py`, `src/cli.py`, `tests/test_remote_operations.py`.
* **Verificación:** `python3 -W default -m unittest discover -s tests -v` → **70 tests OK** (incluyendo transferencia remota fragmentada de salidas grandes de 120 KiB + 60 KiB) y `make check` en `OK`.

#### D. Empaquetado, Versionado y Release Notes (`#64`)
* **Alcance:** Actualizar la versión del paquete a `1.0.0`, consolidar la construcción/verificación automatizada en un solo comando en `Makefile`, actualizar `.gitignore` y redactar `RELEASE_NOTES.md` con funciones, limitaciones, defectos conocidos e instrucciones de reproducción desde un clon limpio.
* **Cambios relacionados:** `pyproject.toml`, `src/__init__.py`, `.gitignore`, `Makefile`, `RELEASE_NOTES.md`.
* **Verificación:** Prueba de construcción en clon limpio en Ubuntu/WSL2 mediante `make re` y verificación de instalación en entorno virtual (`pip install -e .`).

### 3. Revisión Humana y Reflexión
La IA agilizó la identificación de casos borde (como archivos `.tmp` huérfanos, líneas truncadas en `events.jsonl` y timeouts no finitos) y la escritura de pruebas automatizadas. Todas las decisiones de integración, resolución de conflictos con cambios del equipo y validación en el entorno Linux/WSL2 fueron ejecutadas y comprobadas directamente antes de cada commit y Pull Request.