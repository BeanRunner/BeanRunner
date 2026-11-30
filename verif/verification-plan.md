# Plan de verificación del Avance 03

## Alcance

La verificación comprueba el ciclo de vida de trabajos locales y TCP, captura
separada de salidas, métricas, persistencia, recuperación, cancelación,
allowlist de red y resiliencia a la desconexión de un cliente. No se considera
evidencia de autenticación o cifrado, pruebas de carga, ni operación en Linux
si la corrida se ejecutó en otro sistema operativo.

## Entorno y preparación

- Python 3.10 o posterior.
- Biblioteca estándar de Python; no requiere servicios ni dependencias externas.
- Ejecutar desde la raíz del repositorio. Los datos temporales se guardan en
  carpetas temporales y se eliminan al terminar.
- Para comprobar el entorno actual, ejecutar `python --version`.

## Ejecución

```text
python -m unittest discover -s tests -v
python verif/scripts/verify_hito3.py
```

La primera orden ejecuta pruebas unitarias y de integración. El script
end-to-end imprime un resultado `[PASS]` o `[FAIL]` por escenario y un total;
devuelve código de salida `0` solo si todos pasan, o `1` si alguno falla.
`make test` ejecuta la suite y ambas verificaciones de hitos.

## Casos automatizados end-to-end

| Escenario | Requisitos | Comprobación |
|---|---|---|
| Ciclo TCP | RF-18, RF-19, RF-21 | Enviar, listar, consultar estado/salida/métricas, cancelar y consultar salud. |
| Persistencia | RF-12, RF-13 | Reiniciar `JobRunner` y recuperar salida y métricas de un trabajo terminado. |
| Allowlist | RF-20 | Aceptar loopback y direcciones dentro del CIDR; rechazar las externas. |
| Desconexión | RF-22 | Cerrar el cliente tras enviar; confirmar que el trabajo termina y el servicio sigue disponible. |

Los casos detallados están en [`test-cases/`](test-cases/). Las pruebas
unitarias cubren validaciones y errores más específicos; se consultan con
`python -m unittest discover -s tests -v`.

## Criterios de aceptación

1. Los comandos finalizan con el código de salida indicado y no dejan procesos
   de prueba activos.
2. Cada escenario end-to-end imprime `[PASS]`; un error imprime `[FAIL]`,
   informa el motivo y hace fallar el proceso.
3. Las salidas estándar y de error no se mezclan; los valores persistidos
   corresponden al ID del trabajo.
4. Las limitaciones del entorno (por ejemplo, métricas que el sistema no pudo
   muestrear) se muestran explícitamente y no se reportan como valores medidos.
5. Se registra por separado la plataforma y versión de Python de cada corrida;
   no se extrapola una prueba Windows a Linux.

## Evidencia

El script imprime un resumen reproducible en la terminal y no altera reportes
anteriores. Para una entrega, guardar la salida, fecha, plataforma, versión de
Python y revisión de Git en un reporte nuevo bajo `verif/results/`. No editar
reportes pasados para ocultar fallas. La verificación manual en un equipo
Linux debe quedar identificada como pendiente hasta que se ejecute realmente.
