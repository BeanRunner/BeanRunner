# Control de cambios y análisis de impacto

Este registro enlaza los cambios técnicos con su issue de origen y documenta
riesgos, superficies afectadas y verificación. Los issues identifican el
alcance solicitado; su inclusión aquí no implica que una revisión del equipo
esté aprobada. El estado permanece sujeto a revisión del repositorio.

| ID | Origen | Cambio y motivo | Impacto técnico / riesgo | Verificación y estado |
|---|---|---|---|---|
| CR-070 | [Issue #70](https://github.com/BeanRunner/BeanRunner/issues/70) | Consolidar stdout/stderr en un registro JSONL común, correlacionado por ID. | Cambia el formato de almacenamiento de salidas; los lectores deben preservar los dos canales. Los datos heredados `stdout.log`/`stderr.log` se leen y migran al guardar. El reemplazo atómico evita registros parciales; metadatos y salidas siguen siendo archivos separados. | Pruebas de almacenamiento, migración y corrupción; commit `fd3118c`. Implementado; revisión del equipo pendiente. |
| CR-053 | [Issue #53](https://github.com/BeanRunner/BeanRunner/issues/53) | Requerir allowlist explícita de IP/CIDR fuera de loopback y exponer resumen de salud. | La política remota cambia de permiso general a listas CIDR repetibles. Los clientes no autorizados reciben rechazo; la regla de red no reemplaza autenticación, VPN ni firewall. `health` amplía el protocolo y la CLI. | Pruebas de allowlist IPv4/IPv6, salud y CLI; commit `7f81bd2`. Implementado; revisión del equipo pendiente. |
| CR-071 | [Issue #71](https://github.com/BeanRunner/BeanRunner/issues/71) | Medir, persistir y consultar duración, CPU y memoria pico. | Amplía los metadatos persistidos y respuestas; campos ausentes en registros antiguos se restauran como métricas vacías. CPU/memoria dependen de soporte del SO y del muestreo; las limitaciones se reportan, no se sustituyen por valores inventados. | Pruebas de proceso, persistencia, protocolo y CLI; mediciones reales en Windows; commit `e908874`. Implementado; revisión del equipo pendiente. |
| CR-055 | [Issue #55](https://github.com/BeanRunner/BeanRunner/issues/55) | Tratar como desconexión una respuesta TCP cuyo cliente ya cerró, sin afectar un trabajo aceptado. | El hilo del cliente puede desaparecer antes de responder; el proceso y su monitor son independientes. El error de escritura se registra sin cerrar el servidor. | Prueba TCP de desconexión, finalización del trabajo y ping posterior; commit `4f6f1b0`. Implementado; revisión del equipo pendiente. |
| CR-066 | [Issue #66](https://github.com/BeanRunner/BeanRunner/issues/66) | Añadir plan, casos detallados y verificación E2E repetible. | Agrega comprobaciones a `make test`; requiere Python 3.10+ y usa datos temporales. Ajusta una prueba y su caso documental al ID corto de 8 caracteres que ya genera el producto. | Suite unitaria y script E2E; commit `f76b1d4`. Implementado; revisión del equipo pendiente. |
| CR-062 | [Issue #62](https://github.com/BeanRunner/BeanRunner/issues/62) | Formalizar este registro de cambios/impacto y el registro de incidentes. | Añade documentación de proceso sin alterar comportamiento del servicio; los incidentes previos solo se incorporan si existe evidencia confirmable. | Revisión documental y enlaces desde README. Implementado; revisión del equipo pendiente. |
| CR-063 | [Issue #63](https://github.com/BeanRunner/BeanRunner/issues/63) | Completar trazabilidad de requisitos y registrar uso de IA; rechazar versiones de protocolo incompatibles. | Añade filas para los 64 RF/RNF y marca brechas de evidencia; el protocolo pasa a rechazar versiones distintas de `1.0`. Clientes sin versión deben actualizarse. | Verificación de unicidad/cobertura de 64 IDs, pruebas de versión y cancelación concurrente. Implementado; commit asociado a #63 en el historial y revisión del equipo pendiente. |

## Flujo para nuevos cambios

1. Abrir o enlazar un issue que describa necesidad y criterio de aceptación.
2. Evaluar antes de implementar los módulos, el formato de datos, el protocolo,
   la compatibilidad, la seguridad y las pruebas afectadas.
3. Registrar el cambio y su impacto en esta tabla; identificar si requiere
   migración o cambio de configuración.
4. Implementar en un cambio revisable y añadir pruebas.
5. Registrar resultado, riesgos restantes, commit y estado de revisión. No
   declarar aprobado un cambio solo porque compila o pasa una prueba local.
