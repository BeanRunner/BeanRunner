# Prueba rápida: dos equipos con Ubuntu/WSL2

## 1. Instalar en ambos equipos

Copien `beanrunner-linux-x86_64.tar.gz` a ambos Ubuntu y, en la carpeta donde
lo guardaron, ejecuten:

```bash
tar -xzf beanrunner-linux-x86_64.tar.gz
cd beanrunner-linux-x86_64
sh install.sh
export PATH="$HOME/.local/bin:$PATH"
bean --help
```

No se necesita instalar Python para ejecutar BeanRunner. El paquete es para
Ubuntu x86_64 (64 bits), probado en 22.04 y 24.04. En cada terminal nueva,
vuelvan a ejecutar `export PATH="$HOME/.local/bin:$PATH"`.

## 2. Preparar la conexión

- Los dos equipos necesitan poder comunicarse por una red privada o VPN.
- El equipo servidor ejecutará los comandos enviados por el cliente. Comparte
  el acceso únicamente con personas de confianza.
- El servicio no cifra la conexión: usa una VPN cifrada y no abras su puerto
  directamente a Internet.

En cada equipo, identifica la IP privada que usarás para la prueba. Si usas
Tailscale dentro de Ubuntu, puedes verla con `tailscale ip -4`. En el servidor,
genera un token y compártelo con el cliente por un canal privado:

```bash
openssl rand -hex 32
```

No guarden el token en el repositorio ni lo compartan públicamente.

## 3. Iniciar el servidor

En Ubuntu del servidor, sustituyan las IP por las de la VPN del servidor y
del cliente. Introduzcan el token generado cuando se solicite y mantengan
abierta esta terminal:

```bash
export PATH="$HOME/.local/bin:$PATH"
read -rs -p "Token compartido: " BEANRUNNER_AUTH_TOKEN; echo
export BEANRUNNER_AUTH_TOKEN
bean-server --data-dir "$HOME/.local/state/beanrunner" \
  --host "IP_DEL_SERVIDOR" --port 43827 \
  --allow-network "IP_DEL_CLIENTE/32"
```

El firewall del servidor debe permitir el puerto TCP 43827 solo desde el
cliente autorizado. Si el puerto ya está ocupado, detengan el servicio previo.

## 4. Probar desde el cliente

En la terminal de Ubuntu del cliente, usa la IP privada del servidor y el
mismo token que se configuró en él:

```bash
export BEANRUNNER_HOST="IP_DEL_SERVIDOR"
export BEANRUNNER_PORT="43827"
read -rs -p "Token compartido: " BEANRUNNER_AUTH_TOKEN; echo
export BEANRUNNER_AUTH_TOKEN

bean ping
bean submit /bin/echo "Hola desde el servidor"
bean jobs
```

Anota el ID que devuelve `submit` para consultar el resultado:

```bash
bean status ID
bean output ID
bean metrics ID
```

Para probar la cancelación:

```bash
bean submit /bin/sleep 60
bean cancel ID
```

Sustituye `ID` por el identificador real. `bean stop` apaga el servidor y
cancela sus trabajos activos.

## Si no conecta

Comprueba que el servicio esté encendido, que la IP y el token coincidan, y
que el firewall permita TCP 43827 desde el cliente autorizado. WSL2 puede usar
una red NAT: la IP interna de Ubuntu no siempre es accesible desde otra
computadora; verifica la conectividad de la VPN en ambos Ubuntu.
