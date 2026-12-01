# Empaquetado Linux

El paquete utiliza PyInstaller en modo directorio: incluye el intérprete Python,
la biblioteca estándar, el cliente y el servidor. No necesita Python instalado en
los equipos destino; los programas enviados como trabajos sí necesitan sus propios
intérpretes y dependencias. Se construye **en Linux**, para la misma arquitectura
que el destino. PyInstaller no realiza compilación cruzada desde Windows.

## Construcción

Con Python 3.10 o posterior, `venv`, `pip`, GNU tar y gzip disponibles:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r linux-package/requirements.txt
PYTHON=.venv/bin/python sh linux-package/build.sh
```

En Ubuntu 22.04 también se necesitan `binutils` y la biblioteca compartida del
intérprete; con el Python del sistema se proporciona en `libpython3.10`.

El resultado es `dist/beanrunner-linux-<arquitectura>.tar.gz`. Las versiones de
las dependencias de construcción están fijadas; `SOURCE_DATE_EPOCH` controla la
fecha de las entradas del tar (por defecto 0) y gzip no guarda fecha. Esto no
garantiza binarios idénticos entre sistemas o compilaciones. Para repetir una
compilación use la misma revisión, Python, arquitectura, distribución,
dependencias y entorno de construcción.

El binario enlaza bibliotecas del sistema, en particular glibc: no es un binario
estático ni universal. Construya en una distribución con glibc igual o anterior
a la de ambos destinos y pruebe allí; por ejemplo, un artefacto generado en
Ubuntu 26.04 con glibc 2.43 no es apropiado para Ubuntu con glibc anterior.
Construya otro paquete para cada arquitectura y ABI requerida.

Se verificó un artefacto x86_64 construido en Ubuntu 22.04.5 (Python 3.10,
glibc 2.35) instalándolo y ejecutando trabajos locales y remotos autenticados
en WSL Ubuntu 22.04.5 y 24.04.5 (glibc 2.39). La instalación 24.04 de prueba
no tenía Python instalado. Ambas distribuciones estaban en el mismo equipo;
esto no sustituye la prueba de conectividad entre dos equipos.

## Instalación y verificación

Copie y extraiga el tar en cada equipo. Desde el directorio extraído:

```sh
sh install.sh "$HOME/.local"
export PATH="$HOME/.local/bin:$PATH"
bean ping
bean stop
```

El prefijo debe ser absoluto; por defecto es `~/.local`. La instalación copia el
runtime a `PREFIX/lib/beanrunner` y crea los enlaces `PREFIX/bin/bean` y
`PREFIX/bin/bean-server`. No sobrescribe instalaciones ni enlaces existentes.
Para desinstalar o actualizar, primero detenga el servicio y retire esos tres
elementos; los datos en `BEANRUNNER_DATA_DIR` o `~/.local/state/beanrunner` no
se eliminan. No mueva el prefijo después de instalar, pues los enlaces son
absolutos.

Para comprobar dos equipos, inicie en el servidor (ajuste IP, puerto, red y ruta):

```sh
export BEANRUNNER_AUTH_TOKEN='un-token-ASCII-de-al-menos-32-caracteres'
bean-server --data-dir "$HOME/.local/state/beanrunner" --host 0.0.0.0 \
  --port 43827 --allow-network 192.168.1.0/24
```

En el cliente, con el mismo token, ejecute `bean --host IP_DEL_SERVIDOR --port
43827 ping` y, por ejemplo, `bean --host IP_DEL_SERVIDOR submit /bin/echo hola`.
El comando se ejecuta en el servidor. La allowlist y el firewall deben permitir
al cliente; el token autentica pero no cifra el protocolo, por lo que se debe
usar una VPN o red protegida. `bean --host IP_DEL_SERVIDOR stop` detiene el
servidor. No inicie a la vez otro daemon en el mismo puerto.
En WSL2 la IP de la distribución puede no ser accesible desde la otra máquina
según el modo de red y el firewall; configure acceso LAN o VPN apropiado y
verifique la dirección y el puerto desde el cliente.

El `bean` congelado arranca el servicio local mediante el mismo ejecutable con
un selector interno, no mediante `python -m`. `bean-server` usa ese mismo
selector para iniciar el servidor explícitamente. En el servidor se restaura
`LD_LIBRARY_PATH` antes de lanzar trabajos externos. Los registros del daemon
quedan en `daemon.log` dentro del directorio de datos.
