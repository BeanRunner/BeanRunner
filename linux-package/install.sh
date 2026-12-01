#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
prefix=${1:-"$HOME/.local"}
case "$prefix" in
    /*) ;;
    *) echo "El prefijo debe ser una ruta absoluta." >&2; exit 1 ;;
esac
target="$prefix/lib/beanrunner"
if [ -e "$target" ] || [ -L "$target" ] || [ -e "$prefix/bin/bean" ] || [ -L "$prefix/bin/bean" ] || [ -e "$prefix/bin/bean-server" ] || [ -L "$prefix/bin/bean-server" ]; then
    echo "La instalación o sus enlaces ya existen; retíralos antes de instalar." >&2
    exit 1
fi
mkdir -p "$prefix/lib" "$prefix/bin"
cp -R "$root/runtime" "$target"
ln -s "$target/bean" "$prefix/bin/bean"
ln -s "$target/bean-server" "$prefix/bin/bean-server"
echo "Instalado en $prefix; añade $prefix/bin a PATH."
