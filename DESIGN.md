---
name: Cátedra
description: La mesa clara y ordenada donde el docente prepara, revisa y entrega sus evaluaciones, con Cato como ayudante.
colors:
  bg: "#f1f5f9"
  bg-alt: "#e2e8f0"
  surface: "#ffffff"
  surface-hover: "#f8fafc"
  border: "#cbd5e1"
  border-campo: "#718098"
  border-subtle: "#e2e8f0"
  text: "#0f172a"
  text-muted: "#475569"
  text-subtle: "#606f85"
  brand: "#1e3a5f"
  accent: "#0273ae"
  on-accent: "#ffffff"
  cta: "#0369a1"
  cta-hover: "#075985"
  cta-success: "#047857"
  cta-success-hover: "#065f46"
  success: "#047d58"
  success-bg: "#ecfdf5"
  warning: "#ac5f05"
  warning-bg: "#fffbeb"
  error: "#d31b44"
  error-bg: "#fff1f2"
  error-solid: "#be123c"
  robot-bg: "#e0f2fe"
  tipo-multichoice: "#0270a9"
  tipo-truefalse: "#047854"
  tipo-matching: "#a25904"
  tipo-cloze: "#6d28d9"
  tipo-essay: "#be185d"
  tipo-shortanswer: "#0f766e"
  tipo-numerical: "#c2410c"
typography:
  display:
    fontFamily: "Outfit, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "28px"
    fontWeight: 800
    lineHeight: 1.25
    letterSpacing: "-0.4px"
  headline:
    fontFamily: "Outfit, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "-0.4px"
  section:
    fontFamily: "Outfit, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 800
    lineHeight: 1.25
  title:
    fontFamily: "Outfit, Hanken Grotesk, system-ui, sans-serif"
    fontSize: "19px"
    fontWeight: 800
    lineHeight: 1.2
    letterSpacing: "-0.3px"
  large:
    fontFamily: "Hanken Grotesk, system-ui, -apple-system, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.4
  body:
    fontFamily: "Hanken Grotesk, system-ui, -apple-system, sans-serif"
    fontSize: "14px"
    fontWeight: 500
    lineHeight: 1.6
  small:
    fontFamily: "Hanken Grotesk, system-ui, -apple-system, sans-serif"
    fontSize: "12.5px"
    fontWeight: 500
    lineHeight: 1.5
  label:
    fontFamily: "Hanken Grotesk, system-ui, -apple-system, sans-serif"
    fontSize: "11.5px"
    fontWeight: 800
    lineHeight: 1.3
    letterSpacing: "0.4px"
  mono:
    fontFamily: "JetBrains Mono, monospace"
    fontSize: "12.5px"
    fontWeight: 500
    lineHeight: 1.6
rounded:
  xs: "4px"
  sm: "8px"
  md: "14px"
  lg: "20px"
  xl: "28px"
  full: "9999px"
spacing:
  "2": "2px"
  "4": "4px"
  "6": "6px"
  "8": "8px"
  "10": "10px"
  "12": "12px"
  "14": "14px"
  "16": "16px"
  "20": "20px"
  "24": "24px"
  "28": "28px"
  "32": "32px"
  "40": "40px"
  "48": "48px"
components:
  button-primary:
    backgroundColor: "{colors.cta}"
    textColor: "#ffffff"
    rounded: "{rounded.md}"
    padding: "12px 22px"
  button-primary-hover:
    backgroundColor: "{colors.cta-hover}"
  button-success:
    backgroundColor: "{colors.cta-success}"
    textColor: "#ffffff"
    rounded: "{rounded.md}"
    padding: "12px 22px"
  button-success-hover:
    backgroundColor: "{colors.cta-success-hover}"
  button-ghost:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
    padding: "12px 22px"
  button-danger:
    backgroundColor: "{colors.error-solid}"
    textColor: "#ffffff"
    rounded: "{rounded.md}"
    padding: "12px 22px"
  button-danger-soft:
    backgroundColor: "{colors.error-bg}"
    textColor: "{colors.error}"
    rounded: "{rounded.md}"
    padding: "12px 22px"
  button-danger-soft-hover:
    backgroundColor: "{colors.error-solid}"
    textColor: "#ffffff"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.text-muted}"
    rounded: "{rounded.md}"
    padding: "8px 12px"
  card-choice:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
    padding: "14px 16px"
  card-destination:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.xl}"
    padding: "22px 20px 16px"
  input-field:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
---

# Design System: Cátedra

## Overview

**Creative North Star: "La mesa del docente"**

Cátedra es un escritorio claro y ordenado donde el docente prepara, revisa y entrega sus evaluaciones: llega un documento o una idea, pasa por pasos visibles (empezar, escribir o revisar preguntas, exportar) y sale como Moodle XML o como papel listo para imprimir. Todo el lenguaje visual sirve a esa mesa de trabajo: fondo claro por defecto, superficies blancas sólidas, tipografía geométrica para escanear rápido y un único azul reservado para lo que se puede hacer ahora. Cato, el robot ayudante, es el único personaje: explica cada pantalla y, en su propia pantalla, pregunta una cosa a la vez para crear o completar una evaluación.

Es una herramienta de trabajo (modo Operar) para docentes sin conocimientos técnicos: la claridad, la previsibilidad y la coherencia entre pantallas pesan más que la expresión. El único color decorativo con intención propia es la paleta de 7 tipos de pregunta, para que una evaluación de cientos de preguntas se recorra por color sin leer cada etiqueta. Cada color de acción tiene UN significado (avanzar, producir, borrar), y el rojo se reserva para lo que borra trabajo.

Se rechazó explícitamente el vocabulario de «interfaz generada por IA»: sin texto en degradado, sin halos de color, sin vidrio, sin fuentes sobreusadas (Inter, Plus Jakarta Sans, Space Grotesk, Roboto, Geist) y sin bordes de acento de más de 1px.

**Key Characteristics:**
- **Se abre siempre en modo claro** (`data-theme="light"`); el modo oscuro está a un clic durante la sesión.
- Un acento funcional (azul) + verde para producir el resultado + rojo solo para borrar + 7 colores categóricos de tipo.
- Todas las pantallas miden lo mismo (`--ancho-app`, 1052 px útiles) y comparten una escala de títulos.
- Sombras neutras con desplazamiento real; ningún halo.
- Todo lo que se pulsa responde: un botón sube 1 px y se hunde al pulsar; una tarjeta que se elige sube 2 px.
- Outfit para títulos, Hanken Grotesk para el texto.

## Colors

Base fría y de baja saturación (slate), un azul para la acción, un verde para el resultado, un rojo para lo destructivo y una paleta categórica no jerárquica para los tipos de pregunta. El modo oscuro (`:root` en base.css) conserva los mismos papeles con valores propios: fondo `#090d16`, superficie `#131c31`, texto `#f8fafc`, error `#f43f5e` sobre `#2f1426`.

### Primary
- **Azul Señal** (`#0369a1`, hover `#075985`; `--color-cta`): botones de acción principal, «Seguir editando», «Siguiente», «Ver el resumen». Significa «avanzar».
- **Verde Resultado** (`#047857`, hover `#065f46`; `--color-cta-success`): solo la acción que produce el entregable (Generar XML, Procesar, Descargar).
- **Texto sobre acento** (`--color-on-accent`): blanco en claro y `#06101f` en oscuro, para que todo relleno de acento o de tipo pase 7:1.

### Secondary
- **Azul de marca** (`#1e3a5f`; `--color-brand`): el nombre «Cátedra» y la identidad; nunca un botón.
- **Celeste de Cato** (`#e0f2fe`, borde `#bae6fd`): el fondo del robot ayudante y de su tarjeta «Crear con Cato».

### Neutral
- **Fondo** (`#f1f5f9`) y **Superficie** (`#ffffff`, hover `#f8fafc`).
- **Borde** (`#cbd5e1`) y **Borde sutil** (`#e2e8f0`): tarjetas y separadores.
- **Borde de campo** (`--color-border-campo`: `#718098` en claro, `#70809b` en oscuro): el contorno de todo lo que se escribe o se elige; pasa de 3:1 (WCAG 1.4.11).
- **Texto** (`#0f172a`), **Atenuado** (`#475569`), **Sutil** (`#606f85`): los tres pasan 4,5:1 sobre la superficie.

### Categóricos: tipos de pregunta (uno por tipo, en todo el producto)
Selección múltiple `#0270a9` · Verdadero o falso `#047854` · Emparejamiento `#a25904` · Completar `#6d28d9` · Desarrollo `#be185d` · Respuesta corta `#0f766e` · Numérica `#c2410c` (cada uno con su fondo al 12 % y su borde al 30 %).

### Semánticos
- **Éxito** (`#047d58` sobre `#ecfdf5`), **Aviso** (`#ac5f05` sobre `#fffbeb`), **Error** (`#d31b44` sobre `#fff1f2`; sólido `#be123c`).

### Named Rules
**La Regla del Color con Significado.** Azul = avanzar; verde = producir el resultado; rojo = borra trabajo del docente, siempre con ícono y verbo; neutro = salir sin perder nada (Cerrar, Cancelar, Volver, Atrás). Un mismo verbo nunca lleva dos colores.

**La Regla del Acento Único.** El azul solo va en lo accionable (botones principales, foco, enlaces); nunca como decoración.

**La Regla Sin Halo.** Ninguna sombra de color a desplazamiento cero; la elevación usa sombras neutras con desplazamiento y difuminado reales.

## Typography

**Display/Heading Font:** Outfit (respaldo Hanken Grotesk, system-ui)
**Body Font:** Hanken Grotesk (respaldo system-ui, -apple-system)
**Mono Font:** JetBrains Mono, solo para código y formatos (XML, instrucciones para otra IA).

**Character:** un geométrico contundente para títulos cortos, con un grotesco humanista que se lee bien en instrucciones densas.

### Escala (tokens `--text-*` en base.css; todo tamaño sale de aquí, ninguno se escribe a mano)
`xs` 11.5 · `sm` 12.5 · `md` 14 · `lg` 16 · `title` 19 · `section` 20 · `headline` 22 · `display` 28 (`display-sm` 24 en pantalla estrecha).

### Hierarchy
- **Display** (800, 28px, 1.25): el título de cada pantalla (`.screen-title`, `.inicio-titulo`, `.vm-titulo`): inicio, carga, editor, Mis materias, Mi perfil, Cato. Recibe el foco al cambiar de paso.
- **Headline** (800, 22px): el título de un paso dentro de una pantalla (la pregunta de Cato, «Resumen de tus decisiones»).
- **Section** (800, 20px): secciones dentro de una pantalla (Guía, Mi perfil).
- **Title** (800, 19px): títulos de tarjeta y de bloque (tarjetas del inicio y de Mis materias, «Datos de la evaluación»).
- **Body** (500, 14px, 1.6): texto, campos, botones y opciones.
- **Small** (12.5px): ayudas, notas, rótulos de campo.
- **Rótulo de campo** (700, 12.5px, caja normal, color del texto): encima de cada campo; nunca en mayúsculas.
- **Label** (800, 11.5px, 0.4px, mayúsculas): solo chips y etiquetas cortas de tipo.

### Named Rules
**La Regla de las Mayúsculas Cortas.** Mayúsculas solo en chips y etiquetas de tipo (≤ 20 caracteres). Rótulos de campo, encabezados pequeños (los del resumen de Cato) y toda oración van en caja normal: en mayúsculas no se lee la forma de la palabra.

## Layout

Un mismo ancho para todo: `--ancho-app` (1100px con 24px de relleno por lado = 1052px útiles) en la cabecera, el inicio, la carga, la pantalla final, Mis materias, Mi perfil y Cato. El editor usa `--ancho-columna` (860px) para la columna de preguntas y, a partir de 1160px, el mapa del examen (196px) a su derecha: el conjunto mide lo mismo que las demás pantallas y la cabecera termina en el borde del mapa. Por debajo de 1160px, el mapa pasa a una barra fija abajo. Excepciones a propósito: Exportar (`--ancho-pdf`, 1280px, por la vista previa del papel) y las ventanas (la Guía, 1040px).

**Monitores grandes.** Estas medidas son para una ventana de 1920 × 1000. En una mayor, la app agranda TODO en proporción con el zoom del motor (`escala_para` en `launcher.py`, de 1 a 2): nunca se agranda a mano en el CSS. En monitores muy anchos (21:9 y 32:9, desde 2200px ya escalados) las pantallas se ensanchan: `--ancho-app` 1340px, `--ancho-columna` 1100px y `--ancho-pdf` 1600px; las barras no pasan de `--ancho-barra` (1920px).

**Espacios:** relleno, margen y separación salen SOLO de la escala `--esp-2` … `--esp-48` (2, 4, 6, 8, 10, 12, 14, 16, 20, 24, 28, 32, 40, 48). Solo se escriben a mano 1px, los negativos y lo que reserva sitio a otra pieza (el de Cato). Lo vigila `tests/test_frontend.mjs`.

**Ancho de lectura:** una nota o explicación no pasa de `--ancho-lectura` (66ch).

**Barras fijas:** `editor/paneles.js` mide la cabecera, la cinta y la barra de abajo, y `scroll-padding` (`base.css`) usa esas medidas: lo que recibe el foco nunca queda debajo. En una ventana baja (menos de 600px) y angosta (menos de 1160px) la cabecera no se queda fija.

Ritmo vertical con `gap` (12-24px entre bloques); en pantalla estrecha (≤ 720px) una sola columna y relleno de 16px. Las opciones de Cato se reparten en columnas (`repeat(auto-fit, minmax(240px, 1fr))`), como las tarjetas de tipos del editor.

## Elevation & Depth

Plano en reposo: las tarjetas se separan del fondo por un borde de 1-1.5px y una superficie blanca. La sombra aparece como respuesta a un estado (una tarjeta bajo el puntero, una ventana abierta), siempre neutra y con desplazamiento.

**Lo que flota (ventanas, globo del recorrido, globo de Cato) lleva UNA sola señal de profundidad por tema:** en claro, solo la sombra suave (`--shadow-lg`), sin borde; en oscuro, donde la sombra casi no se ve, el canto (borde de 1px) con una sombra corta (`--shadow-sm`). Nunca un borde finísimo junto a una sombra amplia. Excepción: la ficha del robot conserva su canto celeste de 1.5px y su sombra, porque es identidad (como el ícono de la app).

### Shadow Vocabulary
- **`--shadow-sm`** (`0 1px 3px rgba(0,0,0,0.05)`): botones principales.
- **`--shadow-md`** (`0 4px 16px rgba(0,0,0,0.08)`): una tarjeta bajo el puntero, menús.
- **`--shadow-lg`** (`0 12px 40px rgba(0,0,0,0.12)`): ventanas y globos en claro (sin borde).

## Shapes

Radios por escala y por papel: `4px` marcas dentro del texto (una tecla, un resaltado), `8px` controles pequeños, `14px` botones, campos y tarjetas de opción (tipos del editor, opciones de Cato), `20px` tarjetas de sección, `28px` tarjetas de destino (inicio, Mis materias) y la zona de carga, `9999px` píldoras (chips, etiquetas). Bordes de 1-1.5px; los avisos de estado llevan borde de 1px en sus 4 lados.

## Components

### Buttons
Táctiles y sobrios: contestan al puntero sin llamar la atención.
- **Shape:** `14px` (`--radius-md`), alto cómodo (`12px 22px`), texto 14px en negrita.
- **Primary** (azul) y **Success** (verde): sólidos, texto blanco, `--shadow-sm`. Una sola acción principal por vista.
- **Ghost:** superficie blanca con borde de 1.5px, para salir o acciones secundarias (Cerrar, Cancelar, Volver, Atrás): neutros, nunca rojos.
- **Danger, en tres pesos:** rojo sólido (`.btn-danger`) solo en la ventana que confirma; rojo suave (`.btn-danger-soft`, fondo `#fff1f2`, texto y borde rojos, sólido al pasar) para descartar o borrar en reposo (Descartar la evaluación o el borrador, con papelera); texto rojo (`.btn-danger-text`) para quitar una parte (opción, pareja, espacio, imagen, logo, archivo). En la confirmación, la opción segura es neutra y recibe el foco.
- **Quiet:** sin fondo ni borde, para acciones menores dentro de un bloque.
- **Hover y press:** con puntero fino, el relleno se oscurece un paso y el botón sube 1px (150ms); al pulsar se hunde 1px con escala 0,985 (90ms). Con «reducir movimiento», solo color.

### Cards / Containers
- **Tarjetas que se eligen o llevan a otro sitio** (inicio, Mis materias, tipos del editor, opciones de Cato): al pasar suben 2px, oscurecen el borde y ganan `--shadow-md` (180ms al entrar, 120 al salir); al pulsar se hunden (escala 0,99). La opción elegida de Cato lleva borde y fondo de acento.
- **Tarjetas de contenido:** superficie blanca, borde de 1px, sin sombra en reposo, relleno de 18-32px.

### Inputs / Fields
- **Style:** fondo `--color-bg`, borde de campo (`--color-border-campo`), radio 14px, texto 14px; el ejemplo de dentro, en `--color-text-muted`. Etiqueta siempre visible encima; el «Ej.:» de dentro es corto, complementario y neutro (sirve a cualquier materia, institución o país; lo vigila `tests/test_textos_neutros.py`).
- **Focus:** borde azul y anillo de 3px a baja opacidad (la única excepción a «sin halo»: es accesibilidad).

### Chips y etiquetas de tipo
Píldora completa, fondo del color del tipo al 12-15 %, texto y borde en el color sólido; el chip de filtro activo se rellena con `--color-on-accent`. En las preguntas solo hay dos marcas: **Incompleta** (rojo) y **Revisar** (ámbar, con el motivo escrito).

### Navigation
Barra superior fija: logo y nombre a la izquierda, Mis materias, Guía, Acerca de, tema y Mi perfil a la derecha. Las pantallas completas tienen su barra propia con la tarea («Crear evaluación», «Agregar preguntas», «Mis materias») y un «Cerrar» neutro. Bajo 480px quedan solo íconos (con `aria-label`).

### Barra de carga por etapas
La misma pieza (`avance.js`, `.avance-*`) para subir, convertir, generar el XML y Cato. Se parte en las etapas reales de esa espera (`ETAPAS` en `avance-logica.js`); con una sola va entera. La etapa en curso mide 8px y lleva un trazo celeste (`--color-accent-trazo`); las demás, la mitad y quietas. El ícono se dibuja al empezar cada etapa. Nunca se ve llena antes de terminar; al terminar bien se cierra en verde (`--color-success-solid`) y se espera medio segundo. Con error no hay pausa.

### Cato (componente de firma)
El robot 3D ayudante en la esquina, que explica cada pantalla con su recorrido. **Nunca tapa el contenido:** por debajo de 1320px la ficha baja de 104 a 64px; entre 480 y 1219px las pantallas le dejan 84px a la izquierda; en el editor sin mapa al costado va dentro de la barra de abajo (48px). En su pantalla se sienta junto al título («Hola, soy Cato»): la barra dice la tarea, el título quién habla y el subtítulo cómo. Pregunta una cosa a la vez con una barra de avance (`<progress>`); cada pregunta entra suave, el resumen llega en cascada corta la primera vez. Mientras espera, la barra indeterminada recorre la pista (nunca queda en blanco).

### Stepper
Tres pasos (Empezar, Escribir preguntas, Exportar) con círculos numerados: el activo en azul, los hechos en verde, los futuros en gris.

### Modales
`abrirModal`/`cerrarModal`: el foco entra, el resto queda inerte, Escape cierra el de más arriba y el foco vuelve a quien lo abrió. Entran desde el centro en 200ms.

## Motion

Tokens en base.css: `--ease-out: cubic-bezier(0.23, 1, 0.32, 1)`, `--ease-in-out: cubic-bezier(0.77, 0, 0.175, 1)`, `--dur-press` 120ms, `--dur-fast` 150ms, `--dur-enter` 200ms; keyframes `fadeInUp` (6px) y `fadeOnly`.
- Solo se anima lo que cambiaría de golpe (un paso nuevo, una ventana, un campo que aparece) y la respuesta al puntero; nada de UI pasa de 250ms.
- Las acciones de teclado repetidas (J/K) no se animan.
- Solo `transform` y `opacity` (las barras usan `scaleX` o su propio relleno, nunca `width`).
- «Reducir movimiento»: fundidos sí, desplazamientos y escalas no; las barras indeterminadas van más lento, nunca se detienen.

## Do's and Don'ts

### Do:
- **Do** usar los tokens de ancho (`--ancho-app`, `--ancho-columna`) y de tamaño (`--text-*`); ninguna pantalla ni texto con medidas escritas a mano.
- **Do** dar a cada color de acción un solo significado (azul avanzar, verde producir, rojo borrar, neutro salir) y acompañar el rojo de ícono y verbo.
- **Do** confirmar en una ventana solo lo que borra trabajo grande, con la opción segura neutra y enfocada; para lo pequeño y reversible, «Deshacer».
- **Do** mantener un color fijo por tipo de pregunta en todo el producto.
- **Do** escribir los ejemplos de los campos de modo que sirvan a cualquier docente.
- **Do** escapar siempre el texto de la evaluación (`esc_html`).

### Don't:
- **Don't** usar texto en degradado, degradados en botones, vidrio (`backdrop-filter`) ni halos.
- **Don't** poner rojo en Cerrar, Cancelar, Volver o Atrás: no destruyen nada y el rojo perdería su aviso.
- **Don't** usar glifos (✕ ⚠ →) como íconos: siempre Lucide.
- **Don't** usar Inter, Plus Jakarta Sans, Space Grotesk, Roboto ni Geist.
- **Don't** animar `width`/`height`, ni dejar animaciones infinitas sin alternativa para «reducir movimiento».
- **Don't** usar un color de tipo para otro significado (el ámbar de Emparejamiento no es «aviso»).
