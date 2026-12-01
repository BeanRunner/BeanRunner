# Matriz de trazabilidad de BeanRunner

La matriz cubre los 30 requisitos funcionales (RF-01 a RF-30) y los 34 no
funcionales (RNF-01 a RNF-34) identificados en
[`../requerimientos.md`](../requerimientos.md). La existencia de código o de
una prueba no implica que se haya demostrado cada umbral en la plataforma
objetivo. `Parcial` y `Pendiente` señalan explícitamente evidencia faltante;
no deben presentarse como cumplimiento.

| Req ID | Descripción breve | Prioridad | Método | Caso(s) | Evidencia | Resultado | Defecto / excepción |
|---|---|---|---|---|---|---|---|
| RF-01 | Aceptar comando y devolver ID único | Obligatoria | Unitario | TC-001 | `src/submitter.py`; `test_submitter.py` | Implementado; ID corto de 8 hexadecimales | Sin prueba de colisión a gran escala. |
| RF-02 | Validar solicitudes y rechazar las inválidas | Obligatoria | Unitario / integración | TC-002 | `test_submitter.py`, `test_main.py` | Implementado | El catálogo de comandos permitidos depende del usuario/OS. |
| RF-03 | Mantener cola si no hay capacidad inmediata | Obligatoria | Integración | TC-002 | `src/Job_Runner.py`; `test_runner_starts_queued_jobs_when_a_slot_frees` | Implementado | El caso formal detallado aún no está en archivo independiente. |
| RF-04 | Ejecutar procesos aislados sin bloquear solicitudes | Obligatoria | Integración | TC-003, TC-006 | `src/executor.py`; `test_job_runner.py` | Implementado con `subprocess.Popen` | El proceso hereda los privilegios del servicio; no es sandbox. |
| RF-05 | Configurar y respetar concurrencia máxima | Obligatoria | Integración | TC-003 | `test_runner_starts_queued_jobs_when_a_slot_frees`; configuración de `JobRunner` | Implementado | Umbral de tres trabajos simultáneos no medido en una prueba de aceptación. |
| RF-06 | Representar estados de ciclo de vida | Obligatoria | Unitario / integración | TC-003 | `src/models.py`; `test_job_runner.py`, `test_storage.py` | Implementado | `INTERRUPTED` no es estado; `RUNNING` recuperado pasa a `FAILED` con causa. |
| RF-07 | Guardar tiempos y código de salida | Obligatoria | Integración | TC-003, TC-006 | `src/models.py`, `src/executor.py`; `test_successful_process_records_output_and_exit_code` | Implementado | Ninguna para el flujo normal. |
| RF-08 | Consultar estado y metadatos por ID | Obligatoria | Protocolo / CLI | TC-004, TC-007 | `src/server.py`, `src/cli.py`; `test_json_lines_client_uses_persistent_runner` | Implementado | No hay SLA de latencia comprobado. |
| RF-09 | Listar y filtrar trabajos | Obligatoria | Unitario / protocolo | TC-004, TC-007 | `src/manager.py`, `src/server.py`; `test_manager.py`, `test_service.py` | Implementado | Escala de filtrado no medida con 100+ trabajos. |
| RF-10 | Cancelar trabajos en cola y ejecución | Obligatoria | Integración | TC-005, TC-007 | `src/manager.py`, `src/executor.py`; `test_job_runner.py`, `test_service.py` | Implementado | El resultado depende de que el SO confirme la terminación. |
| RF-11 | Capturar stdout/stderr separados y consultarlos | Obligatoria | Integración / persistencia | TC-006, TC-007 | `src/executor.py`, `src/storage.py`; `test_storage.py`, `test_service.py` | Implementado | La salida se persiste al terminar; no es streaming. |
| RF-12 | Conservar metadatos/resultados tras reinicio | Obligatoria | Reinicio simulado | TC-007, TC-008 | `src/storage.py`; `test_round_trip_persists_metadata_and_consolidated_output_log`; `verify_hito3.py` | Implementado y probado localmente | No es prueba de apagón del sistema operativo. |
| RF-13 | Recuperar historial y clasificar trabajos interrumpidos | Obligatoria | Reinicio simulado | TC-007, TC-008 | `src/Job_Runner.py`; `test_restart_marks_unfinished_work_failed_with_reason`, `test_restart_resumes_queued_jobs_in_creation_order` | Implementado | No se reanuda automáticamente un proceso que estaba `RUNNING`. |
| RF-14 | Bitácora de eventos correlacionada por ID/tiempo | Obligatoria | Inspección / integración | TC-007 | `src/events.py`; `test_storage.py`, `test_service.py` | Implementado | No existe rotación ni retención máxima configurada. |
| RF-15 | Iniciar/detener controladamente y dejar de aceptar trabajos | Obligatoria | Integración | TC-009 | `src/server.py`, `src/Job_Runner.py`; `test_json_lines_client_uses_persistent_runner` | Implementado | Falta una prueba de carrera de envío exactamente durante el cierre. |
| RF-16 | Configurar directorio, concurrencia, interfaz y puerto | Obligatoria | Inspección / integración | TC-013 | `src/server.py`, `src/service.py`; `test_service.py` | Implementado | No hay archivo de configuración independiente; usa argumentos y entorno. |
| RF-17 | Ayuda y códigos de salida adecuados en el cliente | Obligatoria | CLI | TC-015 | `src/cli.py`; `test_contextual_help_does_not_connect_to_service`, `test_usage_errors_return_two_without_connecting` | Implementado | La evaluación de usabilidad con usuarios está pendiente. |
| RF-18 | Operaciones completas mediante cliente remoto documentado | Obligatoria | TCP end-to-end | TC-010, TC-007 | `src/cli.py`, `src/server.py`, guía local; `verify_hito3.py` | Parcial: ciclo probado sobre loopback | Falta demostración desde otro equipo LAN/VPN. |
| RF-19 | Misma semántica local/remota | Obligatoria | Integración | TC-010 | `src/service.py`, `src/server.py`; pruebas de `ServiceClient` | Parcial | No hay comparación de todos los comandos en dos equipos. |
| RF-20 | Restringir acceso remoto a redes autorizadas | Obligatoria | Unitario / configuración | TC-011, TC-008 | `src/server.py`; `test_remote_server_requires_and_enforces_explicit_network_allowlist` | Implementado a nivel de IP/CIDR | Falta prueba de cliente no autorizado desde interfaz remota real; no sustituye firewall/VPN. |
| RF-21 | Delimitar mensajes, errores y lecturas parciales | Obligatoria | Protocolo TCP | TC-012, TC-023 | `src/server.py`, guía local; `test_fragmented_request_and_sequential_requests_are_supported`, `test_truncated_response_without_newline_is_rejected` | Parcialmente probado | No se fuerza fragmentación de una respuesta saliente. |
| RF-22 | Tolerar desconexión de cliente sin tumbar servicio/trabajo | Obligatoria | TCP end-to-end | TC-012, TC-019, TC-008 | `src/server.py`; `test_disconnect_after_submit_does_not_interrupt_job_or_server` | Implementado y probado tras recibir una solicitud completa | No se puede determinar si el cliente perdió la respuesta antes o después de aceptación; usar `request_id` para reintento seguro. |
| RF-23 | Rechazar y registrar solicitudes sobre límites | Obligatoria | Integración | TC-002, TC-016 | `src/Job_Runner.py`, `src/server.py`; `test_json_lines_client_uses_persistent_runner` | Implementado para capacidad de cola y tamaño de solicitud | No hay límite configurable de conexiones simultáneas. |
| RF-24 | Resumen de salud con activos, cola y errores recientes | Obligatoria | Protocolo / CLI | TC-013, TC-007 | `src/server.py`, `src/cli.py`; `test_health_command_returns_service_summary`, `test_json_lines_client_uses_persistent_runner` | Implementado | El resumen usa los últimos 500 eventos disponibles, no métricas de sistema. |
| RF-25 | Rechazar explícitamente al llenar la cola | Obligatoria | Integración | TC-016 | `src/Job_Runner.py`; `test_rejects_submission_when_waiting_queue_is_full`, `test_service.py` | Implementado | El límite de conexiones y memoria no tiene backpressure propio. |
| RF-26 | Cancelaciones concurrentes con estado coherente | Obligatoria | Prueba concurrente | TC-017 | `src/Job_Runner.py`, `src/manager.py`; `test_concurrent_cancellation_requests_leave_one_terminal_state` | Implementado y probado | La segunda respuesta puede indicar que el trabajo ya terminó; ambas observan estado terminal coherente. |
| RF-27 | Solicitudes duplicadas sin estados contradictorios | Obligatoria | Integración concurrente | TC-018 | `src/Job_Runner.py`; `test_idempotency.py` | Implementado mediante `request_id` | Reutilizar la clave con distinto comando/directorio se rechaza. |
| RF-28 | Estado coherente si se pierde conexión durante una solicitud | Obligatoria | TCP end-to-end | TC-019, TC-008 | `test_disconnect_after_submit_does_not_interrupt_job_or_server`; `test_idempotency.py` | Parcialmente implementado y probado | Una pérdida de respuesta no permite al cliente inferir aceptación; reintento con la misma clave devuelve el trabajo si fue aceptado. |
| RF-29 | Detectar terminación del hijo, liberar y registrar diagnóstico | Obligatoria | Integración | TC-020, TC-006 | `src/executor.py`; `test_failed_process_records_nonzero_exit_code`, `test_launch_failure_marks_job_failed_without_raising` | Implementado para salida no cero y fallo de lanzamiento | No hay prueba que mate externamente el proceso mientras se supervisa. |
| RF-30 | Escalar cancelación y verificar terminación | Obligatoria | Unitario / integración | TC-021 | `src/executor.py`; `test_cancellation_escalates_to_kill_after_grace_period`, `test_unconfirmed_escalation_is_persisted_as_failure_to_cancel` | Implementado | Si el SO no confirma `kill`, se reporta explícitamente y se mantiene supervisión. |
| RNF-01 | Ejecutar en una distribución Linux declarada | Obligatoria | Plataforma | TC-014 | Python estándar; `verif/results/run-hito3-ubuntu/test-report.md` | Probado en Ubuntu/WSL2 | Verificado en Ubuntu sobre WSL2 con Python 3.12.3 (83 tests + verify_hito1 + verify_hito3). |
| RNF-02 | Reproducir construcción desde clon limpio | Obligatoria | Instalación limpia | TC-014 | `pyproject.toml`, `README.md`, `Makefile`, `verif/results/run-hito3-ubuntu/test-report.md` | Probado | Validado desde clon limpio en `/tmp/beanrunner-clean` con `make re`. |
| RNF-03 | Operación normal sin root | Obligatoria | Plataforma / permisos | TC-014 | `README.md`; `verif/results/run-hito3-ubuntu/test-report.md` | Probado | Ejecutado y verificado bajo usuario estándar sin `root` en Ubuntu/WSL2. |
| RNF-04 | Mantener al menos 3 trabajos simultáneos con límite 3 | Obligatoria | Rendimiento | TC-003 | `src/Job_Runner.py`; prueba actual controla `max_concurrency=1` | Pendiente | Umbral de 3 no medido. |
| RNF-05 | Consultar estado en <1 s con 100 registros | Obligatoria | Benchmark | TC-004 | `src/manager.py`; `tests/test_storage.py::test_persists_and_queries_500_jobs_within_latency_limit` | Implementado y probado | Valida consulta en menos de 1 s sobre 500 trabajos persistidos (cubre umbral de 100). |
| RNF-06 | Soportar 500 registros sin pérdida de metadatos | Obligatoria | Persistencia / carga | TC-016 | `src/storage.py`; `tests/test_storage.py::test_persists_and_queries_500_jobs_within_latency_limit` | Implementado y probado | Persiste, recarga y consulta 500 trabajos sin pérdida en Ubuntu/WSL2. |
| RNF-07 | No exceder límite de concurrencia | Obligatoria | Integración | TC-003 | `src/Job_Runner.py`; `test_runner_starts_queued_jobs_when_a_slot_frees` | Implementado y probado con límite 1 | No hay evidencia específica de límite 3. |
| RNF-08 | Solicitud inválida/desconexión no termina servicio | Obligatoria | Integración | TC-002, TC-012 | `test_submitter.py`, `test_service.py`; `verify_hito3.py` | Implementado y probado | No cubre fallos abruptos del propio proceso servidor. |
| RNF-09 | Fallo de trabajo no afecta a otros | Obligatoria | Aislamiento | TC-008 | Procesos aislados en `src/executor.py` | Parcial | No hay prueba simultánea que demuestre que un hijo fallido no altera otro. |
| RNF-10 | No reportar `RUNNING` tras reinicio sin proceso supervisado | Obligatoria | Reinicio simulado | TC-007 | `test_restart_marks_unfinished_work_failed_with_reason` | Implementado y probado | La interrupción se representa como `FAILED`, no `INTERRUPTED`. |
| RNF-11 | Evitar actualización persistente parcialmente escrita | Obligatoria | Persistencia / corrupción | TC-022 | `src/storage.py`; `test_corrupt_metadata_fails_explicitly`, `test_corrupt_output_log_fails_explicitly` | Parcial | Reemplazo por archivo es atómico; no hay inyección de corte entre metadata y salida. |
| RNF-12 | No escuchar en interfaces públicas por defecto | Obligatoria | Configuración | TC-011 | `DEFAULT_HOST` y `ServiceClient._start_service`; `test_loopback_vs_remote_host_detection` | Implementado | La configuración explícita de enlace amplio depende del operador. |
| RNF-13 | Limitar remoto a localhost/CIDR privado autorizado/VPN | Obligatoria | Allowlist | TC-011, TC-008 | `BeanServer.is_peer_allowed`; `test_remote_server_requires_and_enforces_explicit_network_allowlist` | Implementado por CIDR configurado | Debe usarse solo con rangos de confianza y firewall; VPN no se verifica automáticamente. |
| RNF-14 | Validar tamaño y formato de mensajes | Obligatoria | Protocolo | TC-012 | `src/server.py`, `src/service.py`; prueba de respuesta truncada | Parcial | Falta caso de frontera para solicitudes/respuestas de tamaño máximo. |
| RNF-15 | No exponer secretos en logs | Obligatoria | Inspección de logs | TC-015 | `src/events.py`, logging en `src/submitter.py` | Pendiente / riesgo conocido | El logger de submit registra argumentos de comando; evitar secretos en argumentos y revisar política de redacción. |
| RNF-16 | Mínimo privilegio y modelo de amenazas | Obligatoria | Revisión documental | TC-015 | `docs/technical-guide/local-protocol.md`; ejecución con permisos del usuario | Parcial | No hay sandbox/autenticación/cifrado; falta modelo de amenazas formal. |
| RNF-17 | Módulos con responsabilidades identificables | Obligatoria | Inspección | — | `src/` separado por modelo, executor, storage, server, CLI | Implementado | Revisión de arquitectura sigue siendo del equipo. |
| RNF-18 | Documentar interfaces y decisiones | Obligatoria | Revisión documental | — | ADR-001..005, guías técnica y de usuario, README y protocolo | Implementado | Validar que la documentación siga sincronizada en futuras modificaciones. |
| RNF-19 | Sin advertencias nuevas bajo opciones acordadas | Obligatoria | Lint / build | TC-014 | `Makefile check` compila fuentes Python | Parcial | No hay configuración de linter ni baseline de advertencias acordado. |
| RNF-20 | Un comando documentado para pruebas automatizadas | Obligatoria | Ejecución | — | `Makefile test`; suite y scripts de verificación | Implementado | Requiere `make` si se usa el target; los comandos Python directos están documentados. |
| RNF-21 | Errores con operación, causa y acción sugerida | Obligatoria | CLI / protocolo | TC-015 | `ServiceClient`, `src/cli.py`; pruebas de errores de conexión/uso | Parcial | El detalle y acción sugerida varían según la excepción del SO. |
| RNF-22 | Correlacionar solicitud con trabajo | Obligatoria | Inspección / integración | TC-013 | `src/events.py`, `request_id`; pruebas de eventos e idempotencia | Implementado | Eventos de inicio del servicio no tienen ID de trabajo por diseño. |
| RNF-23 | Guía permite instalar e iniciar sin asistencia | Obligatoria | Revisión de documentación | TC-015 | `README.md`, `docs/user-guide/user-guide.md` | Parcial | No se hizo prueba de usabilidad con una persona externa. |
| RNF-24 | Protocolo soporta mensajes fragmentados y secuenciales | Obligatoria | TCP | TC-012, TC-023 | `test_fragmented_request_and_sequential_requests_are_supported` | Implementado para solicitudes entrantes | No se fuerza una respuesta TCP fragmentada artificialmente. |
| RNF-25 | Liberar sockets y procesos al cerrar | Obligatoria | Integración | TC-009 | `BeanServer.server_close`, `JobRunner.shutdown`; pruebas de servicio/runner | Parcial | No hay prueba bajo carga de sockets concurrentes. |
| RNF-26 | Demostración remota solo en LAN/VPN | Obligatoria | Demostración de red | TC-010 | Guía de protocolo prohíbe exposición pública | Pendiente | No se ejecutó demostración entre dos equipos LAN/VPN. |
| RNF-27 | Transiciones consistentes ante solicitudes concurrentes | Obligatoria | Concurrencia | TC-017, TC-018 | `test_concurrent_cancellation_requests_leave_one_terminal_state`, `test_idempotency.py` | Implementado y probado para cancelación/idempotencia | No cubre todas las intercalaciones de operaciones concurrentes. |
| RNF-28 | Escrituras atómicas o recuperables | Obligatoria | Persistencia / fallos | TC-022 | `JobStore._atomic_write`; pruebas de carga/corrupción | Parcial | No se simuló interrupción del proceso durante cada reemplazo. |
| RNF-29 | Backpressure al alcanzar límites | Obligatoria | Saturación | TC-016 | Cola limitada en `src/Job_Runner.py`; prueba de rechazo | Parcial | Cola limitada; conexiones, memoria y descriptores no tienen límites independientes. |
| RNF-30 | No dejar procesos huérfanos | Obligatoria | Cierre / procesos | TC-009, TC-024 | `JobExecutor.wait_for_jobs`, cierre; `test_running_job_can_be_canceled_and_reaped` | Parcial | No hay prueba de estrés que enumere procesos del sistema antes/después. |
| RNF-31 | Distinguir pendientes, terminados e interrumpidos | Obligatoria | Reinicio | TC-007, TC-022 | Recuperación de `QUEUED`/`RUNNING` en `src/Job_Runner.py`; `test_storage.py` | Implementado | Estado interrumpido se normaliza a `FAILED` con motivo persistido. |
| RNF-32 | Versionar protocolo y rechazar incompatibilidades | Obligatoria | Protocolo | TC-023 | `PROTOCOL_VERSION`; `test_server_rejects_incompatible_protocol_versions` | Implementado y probado | Solo versión `1.0`; no hay negociación/migración entre versiones. |
| RNF-33 | Demostrar liberación de recursos bajo estrés | Obligatoria | Estrés / medición | TC-024 | Pruebas normales de cierre de pipes/monitores | Pendiente | No existe prueba de estrés con medición de memoria, sockets y descriptores. |
| RNF-34 | Analizar riesgo y asociar prueba para cambios críticos | Obligatoria | Control de cambios | — | ADRs y `project-management/change-control.md` | Parcial | El registro cubre cambios recientes; no sustituye análisis formal de todos los cambios históricos. |

## Alcance de los casos existentes

Hay archivos de casos detallados TC-001 a TC-008. El documento de requisitos
también referencia TC-009 a TC-024, pero esos archivos todavía no existen; las
referencias de la matriz a esos números identifican cobertura planificada, no
casos ya documentados. El plan y la verificación ejecutable actual están en
[`verification-plan.md`](verification-plan.md) y
[`scripts/verify_hito3.py`](scripts/verify_hito3.py).

## Evidencia por plataforma y uso de IA

Las ejecuciones registradas deben consultarse en [`results/`](results/) con
plataforma, versión de Python, commit y salida PASS/FAIL. La validación en
Ubuntu/WSL2 (clon limpio, 83 pruebas, carga de 500 trabajos y scripts de
verificación) está registrada en
[`results/run-hito3-ubuntu/test-report.md`](results/run-hito3-ubuntu/test-report.md);
la demostración presencial entre dos equipos LAN/VPN se ejecuta en la entrega.
El uso de IA y la responsabilidad de revisión se documentan en
[`../docs/ai-usage/`](../docs/ai-usage/), incluidos los registros personales de
Bryan y Franco. La IA no reemplaza la revisión del equipo.