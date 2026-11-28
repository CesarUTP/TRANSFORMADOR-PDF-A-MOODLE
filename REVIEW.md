# Cómo se revisa un cambio de Cátedra

Cátedra convierte exámenes de docentes a Moodle XML y a papel. Revisa en español.

## Qué es «Importante» aquí

- El contenido de un examen se altera, se pierde o se inventa: un texto, un exponente, una imagen, un punto o, sobre
  todo, **una respuesta marcada que ni el documento ni el docente pusieron**.
- Moodle rechazaría el XML o calificaría distinto de lo que el editor muestra.
- El PDF o el Word no coinciden con el XML (preguntas, letras de las opciones, clave), se salen de la hoja o fallan.
- El docente puede perder trabajo (borrador, Mis materias, perfiles) sin que se le pregunte.
- Seguridad: la clave de Gemini se muestra, se guarda sin cifrar o viaja a otro sitio; se afloja
  `backend/seguridad.py` (token, Host/Origin, CSP); entra HTML sin escapar.
- El instalador saldría distinto de lo probado: un módulo fuera de `backend/` plano, `ejecutable*/` editado a mano,
  una dependencia sin fijar en el lock.

El estilo y los nombres son, como mucho, un detalle menor (Nit).

## Comprobar siempre

- Cada arreglo de la lógica trae su prueba en `dev/test_*.py` o en `frontend/js/pruebas.js`.
- `ejecutable/` y `ejecutable_mac/` cambian solo con `dev/sync_ejecutable.py`, y en el mismo commit que su origen.
- Una regla que existe en el servidor y en la interfaz (validación, opciones que no se mezclan, números con separador
  de miles, orden impreso de las versiones) cambia en los dos y con la misma tabla de casos.
- Lo que va a la página como HTML pasa por `esc_html`; los botones usan `data-accion`, nunca `onclick`.
- Si cambia una función visible: la Guía, el recorrido de su pantalla y el README.
- Al subir de versión, el número coincide en `backend/config.py`, `ejecutable/installer.iss` y `version.json`.
- Nunca entran al repositorio: `.env`, `clave.dat`, `data/`, documentos personales de `samples/`, claves.

## Sin ruido

- Como máximo cinco detalles menores por revisión.
- No revises `ejecutable/`, `ejecutable_mac/` (son copias), `frontend/js/vendor/`, `backend/fuentes/`,
  `requirements-build.lock` ni `dev/eval_results/`.
- Toda afirmación sobre el comportamiento cita archivo y línea, y dice con qué entrada falla.

## Antes de dar algo por bueno

`PYTHONUTF8=1 backend/venv/bin/python dev/verificar.py` en verde, y «Todo en verde» en GitHub.
