# Registro personal de uso de IA — Admin Alvarez Orozco

## Para qué utilicé la IA

Durante el desarrollo de BeanRunner utilicé un asistente de IA como apoyo
técnico para comprender a fondo los requisitos de cada avance, resolver dudas de
arquitectura y avanzar en tareas de implementación, verificación y
documentación. En particular, le pedí ayuda para:

- Analizar las diferencias entre el Avance 01, Avance 02 y la entrega final,
  identificando los requisitos funcionales y no funcionales asociados a mis
  issues (`RF-13`, `RF-14`, `RF-30`, `RNF-10`, `RNF-22`, `RNF-31`).
- Diseñar e implementar la política de escalamiento de dos fases para
  trabajos que no responden (`SIGTERM` con tiempo de gracia y escalamiento a
  `SIGKILL`), así como la lógica de recuperación tras reinicios del servicio
  (`INTERRUPTED`) y la bitácora centralizada con correlación por `job_id`.
- Comprender la estructura interna de módulos clave como `src/models.py` y
  `src/submitter.py`, incluyendo el uso de sus librerías estándar (`uuid`,
  `shlex`, `enum`, `dataclasses`) y la adaptación del identificador único a un
  formato hexadecimal corto de 8 caracteres.
- Diseñar la especificación del protocolo binario sobre TCP/IP con encabezado
  de longitud fija (`!HI`) para evitar fragmentación de tramas y manejar
  desconexiones abruptas de clientes sin afectar procesos activos.
- Gestionar el flujo de trabajo en Git (ramas breves como `Revision`, limpieza
  de artefactos `__pycache__`, Pull Requests) y estructurar documentación
  técnica, casos de prueba, minutas de seguimiento y guías de defensa.

## Justificación

Utilicé la IA porque el proyecto involucra conceptos avanzados de sistemas
operativos, concurrencia, manejo de señales POSIX y comunicación por sockets
TCP/IP que requieren precisión técnica para evitar condiciones de carrera,
procesos huérfanos o corrupción de estado. Contar con esta asistencia me
permitió explorar alternativas de diseño, validar casos de borde y dividir
problemas complejos en módulos claros y verificables.

Asimismo, empleé la herramienta para agilizar la redacción de documentación
técnica, tablas de trazabilidad y minutas del equipo, manteniendo coherencia
con los entregables solicitados. La IA funcionó estrictamente como un recurso
de consulta y apoyo; todas las decisiones de diseño, la integración del código
y la responsabilidad sobre su funcionamiento recaen en mí y en la revisión del
equipo.

## Revisión y verificación

Ninguna propuesta obtenida mediante IA fue incorporada directamente sin ser
analizada y probada. Cada sugerencia de código o documentación fue contrastada
contra los requisitos de BeanRunner y sometida a pruebas prácticas:

- En la máquina de estados, se revisó y corrigió el modelo preliminar para
  incluir casos de borde como la transición directa `QUEUED` → `FAILED` ante
  errores de invocación y los metadatos nulos (`pid = null`) en trabajos
  cancelados antes de ejecutarse.
- En la modificación de `src/submitter.py`, se verificó que acortar el UUID a
  8 caracteres mantuviera intacta la validación de comandos (`RF-02`) y la
  sincronización con `threading.Lock`.
- Para los mecanismos de resiliencia y red, se diseñaron pruebas de simulación
  de fallos: envío de señales de cancelación a procesos bloqueados, terminación
  abrupta del *daemon* (`kill -9`) para validar la conciliación al estado
  `INTERRUPTED`, y envío de tramas TCP fragmentadas para comprobar la
  reconstrucción íntegra de mensajes.

De cara a la evaluación presencial, revisé el recorrido completo de cada módulo
a mi cargo para poder explicar su funcionamiento y demostrar su comportamiento
en vivo.

## Aprendizaje

Aprendí que una solución generada por IA es solo un punto de partida y que la
verdadera validez técnica se demuestra mediante pruebas controladas en el
entorno real de ejecución. Comprendí en la práctica cómo interactúan las
señales del sistema operativo (`SIGTERM` vs. `SIGKILL`) para liberar recursos
sin dejar procesos zombis, cómo desacoplar el ciclo de vida de un socket TCP
del proceso trabajador en segundo plano y la importancia de mantener una
bitácora estructurada para diagnosticar fallos en sistemas concurrentes.
