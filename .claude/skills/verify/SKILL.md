---
name: verify
description: Verificar Cátedra de punta a punta (pruebas, interfaz en el navegador y app compilada). Usar antes de hacer commit, de subir o de publicar.
---

# Verificar un cambio de Cátedra

No digas que algo funciona sin haber corrido estos pasos; informa qué corriste y qué viste.

## 1. Todo lo automático

```bash
PYTHONUTF8=1 backend/venv/bin/python dev/verificar.py
```

Tiene que terminar en «TODO EN VERDE». Mientras trabajas, `--rapido` tarda segundos (versiones, archivos prohibidos,
instaladores y dependencias). Si falla «Instaladores sincronizados»: `backend/venv/bin/python dev/sync_ejecutable.py`.

Si tocaste `plan_impreso.py` o `exportar_pdf.py`: `dev/pdf_regresion.py --guardar DIR` ANTES del cambio y
`--comparar DIR` después (DIR fuera del repositorio).

## 2. La interfaz, usando la app

1. Inicia la vista previa `demo-manual` de `.claude/launch.json` (datos inventados y clave falsa; puerto 8794) y abre
   `http://127.0.0.1:8794/#t=prueba-local`. **Nunca** `uvicorn main:app` suelto ni `app-prueba`: usan la base real.
   Si no existe esa configuración, es `backend/venv/bin/python dev/servidor_demo_manual.py`.
2. Recorre el flujo que cambiaste haciendo clic como un docente, y el camino vecino (por ejemplo, editar y después
   «Generar XML»; exportar y mirar la vista previa).
3. Revisa que la consola no tenga errores y toma una captura de lo que cambió.
4. Detén la vista previa.

## 3. La app compilada (si cambió algo que va dentro del instalador)

```bash
cd ejecutable_mac && bash build_mac.sh < /dev/null
```

```bash
python3 dev/probar_app_compilada.py
```

La compilación termina con código 1 por su «Presiona Enter»: es normal si dejó `dist/Catedra.dmg`. El CI hace lo
mismo en Windows y macOS.

## Límites

- No uses Gemini (`dev/eval.py`) sin que el usuario lo pida.
- No leas ni cambies `.env`, `clave.dat`, `data/` ni los datos de la app.
- Di claramente lo que no pudiste probar (Word real, impresión, un Moodle real, Windows).
