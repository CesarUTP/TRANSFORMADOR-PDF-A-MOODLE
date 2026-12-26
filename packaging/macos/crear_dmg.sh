#!/bin/bash
# crear_dmg.sh — mete dist/Catedra.app en dist/Catedra.dmg. Lo usan build_mac.sh y GitHub (.github/workflows/pruebas.yml).
set -e
cd "$(dirname "$0")"
rm -f dist/Catedra.app/Contents/MacOS/launcher_error.log
rm -rf dist/dmg_staging
mkdir -p dist/dmg_staging
cp -R dist/Catedra.app dist/dmg_staging/
ln -s /Applications dist/dmg_staging/Aplicaciones

# hdiutil a veces encuentra el disco «ocupado» (sobre todo en las máquinas de GitHub): se intenta tres veces.
for intento in 1 2 3; do
    hdiutil create -volname "Cátedra" -srcfolder dist/dmg_staging -ov -format UDZO dist/Catedra.dmg && break
    [ "$intento" = 3 ] && exit 1
    sleep 10
done
rm -rf dist/dmg_staging
