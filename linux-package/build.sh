#!/bin/sh
set -eu

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
if [ "$(uname -s)" != Linux ]; then
    echo "El empaquetado debe ejecutarse en Linux." >&2
    exit 1
fi
python=${PYTHON:-python3}
if [ "$("$python" -m PyInstaller --version)" != "6.17.0" ]; then
    echo "Se requiere PyInstaller 6.17.0; instala linux-package/requirements.txt." >&2
    exit 1
fi
arch=$(uname -m)
name="beanrunner-linux-$arch"
stage="dist/$name"
mkdir -p build/linux-package dist
PYINSTALLER_CONFIG_DIR="$root/build/linux-package/config"
export PYINSTALLER_CONFIG_DIR
"$python" -m PyInstaller --noconfirm --onedir --name bean \
    --paths "$root" --distpath "$root/build/linux-package/dist" \
    --workpath "$root/build/linux-package/work" \
    --specpath "$root/build/linux-package" linux-package/entrypoint.py
rm -rf "$stage"
mkdir -p "$stage/runtime"
cp -R build/linux-package/dist/bean/. "$stage/runtime/"
cp linux-package/bean-server "$stage/runtime/bean-server"
cp linux-package/install.sh "$stage/install.sh"
cp docs/user-guide/prueba-rapida-linux.md "$stage/GUIA-RAPIDA.md"
chmod 755 "$stage/install.sh" "$stage/runtime/bean-server"
tar --sort=name --mtime="@${SOURCE_DATE_EPOCH:-0}" --owner=0 --group=0 \
    --numeric-owner -C dist -cf - "$name" | gzip -n > "dist/$name.tar.gz"
echo "Paquete: dist/$name.tar.gz"
