# Reporte de verificación — Avance 03 (Ubuntu en WSL2, clon limpio)

## Datos de la ejecución

| Campo | Valor |
|---|---|
| Fecha y hora local | 2026-11-30 20:20, UTC-06:00 |
| Plataforma | Ubuntu sobre WSL2 (usuario sin privilegios `root`) |
| Python | 3.12.3 |
| Commit base verificado | `d1ba284` (rama `Preview-03---Bryan-Avila`, sincronizada con `main`) |
| Dependencias externas | Ninguna (biblioteca estándar de Python) |

## Comandos ejecutados

```bash
git clone [https://github.com/BeanRunner/BeanRunner.git](https://github.com/BeanRunner/BeanRunner.git) /tmp/beanrunner-clean
cd /tmp/beanrunner-clean
make re
```

En el clon limpio inicial se detectó una condición de carrera en `tests/test_storage.py` (`test_metadata_is_persisted_through_queue_running_and_cancellation` cancelaba el trabajo activo antes que el encolado). Tras invertir el orden de cancelación en la prueba, se reejecutó `make re` en Ubuntu/WSL2 con resultado aprobatorio completo.

## Resultados PASS / FAIL

| Verificación | Comando | Resultado | Detalle |
|---|---|---|---|
| Compilación / sintaxis | `make check` | **PASS** | Todos los archivos en `src/`, `tests/` y `verif/scripts/` compilaron sin errores. |
| Suite unitaria e integración | `python3 -m unittest discover -s tests -v` | **PASS** | 83/83 pruebas aprobadas (protocolo TCP, allowlist CIDR, autenticación, concurrencia, métricas, recuperación `SIGKILL` y 500 trabajos en menos de 1 s). |
| Script funcional Hito 1 | `python3 verif/scripts/verify_hito1.py` | **PASS** | 4/4 verificaciones aprobadas (arranque, entrada inválida, código de salida no cero, cancelación). |
| Script end-to-end Hito 3 | `python3 verif/scripts/verify_hito3.py` | **PASS** | 4/4 verificaciones aprobadas (ciclo TCP completo + salud + métricas, persistencia tras reinicio, allowlist IPv4/IPv6, desconexión de cliente). |

## Alcance y limitaciones de esta corrida

- Valida reproducibilidad desde clon limpio (`RNF-02`), ejecución en Linux sin `root` (`RNF-01`, `RNF-03`), persistencia/consulta de 500 trabajos (`RNF-05`, `RNF-06`) y flujo TCP cliente-servidor local y remoto.
- La demostración presencial entre dos computadoras distintas sobre VPN/LAN queda programada para la presentación del 1 de diciembre de 2026.