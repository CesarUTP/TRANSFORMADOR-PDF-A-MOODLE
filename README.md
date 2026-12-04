<div align="center">

<img src="frontend/img/icono.png" alt="Ícono de Cátedra" width="96" height="96">

# Cátedra

### Tu espacio para gestionar tus evaluaciones: del documento a Moodle y al papel

[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Gemini](https://img.shields.io/badge/Gemini-3.1_Flash_Lite-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white)](https://aistudio.google.com/)
[![Moodle](https://img.shields.io/badge/Moodle-XML-F98012?style=for-the-badge&logo=moodle&logoColor=white)](https://docs.moodle.org/en/Moodle_XML_format)

![Windows](https://img.shields.io/badge/Windows-0078D6?style=flat-square&logo=windows&logoColor=white)
![macOS](https://img.shields.io/badge/macOS-000000?style=flat-square&logo=apple&logoColor=white)
![Sin framework](https://img.shields.io/badge/Frontend-sin_framework-F7DF1E?style=flat-square&logo=javascript&logoColor=black)
![Exactitud](https://img.shields.io/badge/exactitud-100%25_sintéticos_·_96%25_reales-2ea44f?style=flat-square)
![Procesamiento local](https://img.shields.io/badge/procesamiento-local-informational?style=flat-square)

</div>

---

**Cátedra** (antes «Conversor a Moodle XML») lleva tus evaluaciones de punta a punta: convierte pruebas, cuestionarios y exámenes (**PDF**, Word o **TXT**) en un archivo **Moodle XML Question Format** listo para importar, los imprime en PDF con su clave, saca varias versiones y los ordena por materia. Corre como una app de escritorio nativa en Windows y macOS — **no hace falta saber nada técnico para usarla**.

> [!TIP]
> **Manual de usuario:** [**Cátedra: Manual de usuario (PDF)**](docs/manual-usuario/Catedra-Manual-de-Usuario.pdf) explica, con capturas de la 3.4, cómo instalar Cátedra, las tres formas de empezar, el editor, cómo importar en Moodle, imprimir en PDF o Word (también en modo folleto), sacar varias versiones y ordenar tus evaluaciones por materia.

> [!TIP]
> **Identidad visual:** el logo, los colores, las tipografías y el tono de Cátedra están en el [**Manual de identidad visual (PDF)**](docs/identidad/Catedra-Manual-de-Identidad-Visual.pdf). Los archivos del logo (SVG) están en [`assets/marca/`](assets/marca/).

> [!IMPORTANT]
> El sistema **nunca inventa ni resuelve una respuesta**. Solo lee las que ya están en el documento (la clave final o las marcas del propio examen). Si una pregunta no tiene respuesta indicada, la señala y bloquea el XML hasta que la completes.

<div align="center">

```mermaid
flowchart TB
    subgraph ENTRADA["1 · Entrada"]
        A1["📄 PDF · Word · TXT<br/>(o un PDF escaneado)"]
        A2["🗂️ Moodle XML<br/>que ya tienes"]
    end
    subgraph LECTURA["2 · Lectura en tu equipo"]
        B["🔍 Extracción<br/>texto · color · tablas · imágenes"]
        B2["🎯 Marcas resueltas en código<br/>color · subrayado · ✓ · X"]
    end
    subgraph IA["3 · Orden con IA"]
        C["🤖 Gemini<br/>ordena la estructura<br/>sin inventar respuestas"]
        C2["🧩 Modelo de preguntas<br/>con el origen<br/>de cada respuesta"]
    end
    D["✅ Validador<br/>(el mismo del XML)"]
    subgraph REV["4 · Revisión: tú decides"]
        E["✏️ Editor lado a lado<br/>con la página original"]
        E2["💡 Ayudas con IA<br/>solo si las aceptas"]
    end
    subgraph SALIDA["5 · Exportar"]
        G["📦 Moodle XML"]
        H["🖨️ PDF o Word con su clave<br/>o con hoja de respuestas aparte"]
        I["🗃️ Varias versiones<br/>un ZIP, un PDF o Word por versión"]
    end
    J[("📚 Mis materias<br/>en tu equipo")]

    A1 --> B --> B2 --> C --> C2 --> D --> E
    A2 -->|"sin IA"| C2
    E <--> E2
    E --> G
    E --> H
    E --> I
    E <-->|"guardar · reabrir"| J

    classDef entrada fill:#e3f2fd,stroke:#1976d2,color:#0d47a1
    classDef ia fill:#f3e5f5,stroke:#8e75b2,color:#4a148c
    classDef codigo fill:#fff3e0,stroke:#f57c00,color:#e65100
    classDef revision fill:#e8f5e9,stroke:#388e3c,color:#1b5e20
    classDef salida fill:#fff8e1,stroke:#f9a825,color:#7a4a00
    class A1,A2 entrada
    class C,C2,E2 ia
    class B,B2,D codigo
    class E revision
    class G,H,I,J salida
```

<sub>La IA solo interviene en el paso 3 (y en las ayudas opcionales del paso 4); todo lo demás —marcas, validación, XML, PDF, versiones— lo hace código propio. Un PDF escaneado no tiene texto que leer: se envía como imagen y todas sus respuestas quedan marcadas «Revisar» para que las verifiques contra el original.</sub>

</div>

---

## ✨ Características principales

<table>
<tr>
<td width="50%" valign="top">

### 🎯 Lectura fiel del examen

- **7 tipos de pregunta Moodle**: opción múltiple, verdadero/falso, emparejamiento, completar (Cloze), ensayo, respuesta corta y numérica.
- **Respuestas múltiples** en opción múltiple y en cada espacio de un Cloze.
- **Imprimir lo que haga falta, y en modo folleto** (3.2): al exportar se elige un documento (examen u hoja de preguntas, hoja de respuestas o clave) y, en PDF, si va normal o en **modo folleto** —dos páginas por cara, ordenadas para imprimir a doble cara por el borde corto y doblar por la mitad ([`backend/plegado.py`](backend/plegado.py))—. El Word se descarga igual, un documento a la vez, siempre normal.
- **El papel, más completo** (3.2): un **cuadro de puntos por parte** en la primera hoja para anotar lo obtenido, partes que empiezan **en hoja nueva**, cada **imagen** pequeña, mediana o grande, y las **fórmulas** que no caben en una línea (matrices, integrales y sumas con límites, fracciones compuestas) **dibujadas** en el PDF y el Word ([`backend/formulas.py`](backend/formulas.py), con ziamath; sin red ni TeX). La pantalla de exportar se ordenó en cuatro pestañas: *Examen*, *Encabezado*, *Página* y *Preguntas*.
- **Ordenar el examen**: en la revisión se suben, bajan y duplican preguntas (un grupo con enunciado compartido no se parte al mover). En el PDF y el Word se elige el orden de las partes, se puede escribir su nombre e indicación propios, y añadir un recuadro para el procedimiento en preguntas numéricas y de respuesta corta.
- **Un enunciado para varias preguntas** («del siguiente caso responda las preguntas 1 a 5»): la IA lo reconoce y se puede crear o corregir en la revisión. En el PDF y el Word sale una sola vez, con los números impresos; en el Moodle XML va dentro de cada pregunta del grupo.
- **Marcas leídas del PDF, no adivinadas**: color, resaltado, subrayado, negrita, ✓ y cuadros con X — resueltas **en código**, no por la IA.
- **PDF escaneados**: "Leer el PDF con IA" lee las páginas como imagen (hasta 15); como el código no puede comprobar ninguna marca, todas sus respuestas quedan marcadas «Revisar», con un aviso («Escaneado: verifica cada respuesta contra el original»).
- **Cato: crear una evaluación desde tu material** (3.6): en el editor, la tarjeta «Crear con Cato» hace nueve preguntas al docente, una a la vez (material —hasta 5 PDF, Word o TXT, un texto pegado o solo el tema—, tipo de evaluación, tema y asignatura, para quién, **duración**, **cuántas preguntas y de qué tipos** en un solo paso —con la cantidad que cabe en la duración sugerida y la cuenta de **ítems**: cada pareja y cada espacio es uno— y **su forma**: opciones y **respuestas correctas** de la selección múltiple —una, varias, mezcladas o cuántas con varias—, parejas y **opciones de más** de cada emparejamiento (de 0 a 5), espacios de cada completar—, casos, exigencia y extras; «Otro» abre su campo solo al elegirlo), muestra el **resumen de sus decisiones** para aprobar (cuántas de cada tipo, qué piden, minutos frente a la duración —el aviso se recalcula con cada cambio—, temas; se ajusta con − y + y con «Cambiar» en cada respuesta) y crea las preguntas con Gemini. El código comprueba que cada dato esté **en el material** (la IA cita la frase que respalda cada respuesta), reparte la correcta entre las letras, **camufla las opciones** (reescribe las incorrectas cuando el largo, un absoluto como «solo» o las palabras del enunciado delatan la correcta; el largo deja de ser pista y no se pasa al otro extremo), pone las **tildes** que falten (solo se acepta si el texto queda idéntico salvo tildes y eñes), pide las que falten y otra llamada contesta las preguntas **sin ver la clave**, dice qué opción incorrecta **también se podría defender** y qué **nivel** exige de verdad cada pregunta, y **reescribe las que quedaron más fáciles** que el plan (la nueva se queda solo si otra comprobación la confirma, 3.11); las fórmulas escritas en texto plano («x^2 - 4») se pasan a LaTeX para que se vean bien en el editor, en Moodle y en el papel; en «¿Algo más?» cada opción dice qué cambia y lleva su detalle (el lenguaje del código, qué fórmulas, qué cálculos); lo que no cuadra queda como «Revisar» con su motivo («otra lectura da otra respuesta», «la opción … también se puede defender»…). Con un material largo, Cato lo guarda unos minutos en el caché de Gemini y lo borra al terminar (más barato y rápido). Las pruebas reproducen sin red respuestas reales de Gemini grabadas (`tests/test_cato_grabado.py`; se miden y regraban a mano con `tests/eval_cato.py`). Las de desarrollo traen una rúbrica que va a Moodle como «Información para el calificador». Si la evaluación **ya tiene preguntas** (3.7), Cato se las **agrega**: no pregunta qué evaluación es, la duración es la de toda la evaluación, pregunta «¿Cuántas agrego y de qué tipos?» y recomienda «Lo que le falta» (la mezcla para la evaluación entera menos lo que ya tiene), sin repetir lo que ya pregunta. Todo pasa por la revisión del docente en el editor ([`backend/asistente_ia.py`](backend/asistente_ia.py); medido con Gemini real: 60 preguntas en un minuto por unos 5 centavos).
- **Tres formas de empezar** (3.2): convertir un documento (PDF, Word o TXT), **crear el examen desde cero** en el editor —sin IA; las preguntas llegan en blanco y el puntaje se reparte solo hasta que lo toques— o editar un Moodle XML.
- **Importar un Moodle XML** existente (uno de la app o exportado de tu banco de preguntas) al editor, sin IA: se corrige y se vuelve a generar. Lo que no se puede editar (calculadas, arrastrar y soltar…) queda entre las «no incluidas», con su motivo ([`backend/importar_xml.py`](backend/importar_xml.py)).
- **Exportar el examen en PDF** (2.1): junto al XML, un botón genera el examen impreso —con docente, materia, tipo de actividad, grupo y fecha que el docente escribe— y su **clave de respuestas** en páginas aparte (o solo uno de los dos). Es un documento de apoyo: sale de las mismas preguntas y la misma clave que el XML, así que no puede discrepar de él; la clave pone letra Y texto de cada respuesta porque Moodle mezcla las opciones. Las fórmulas `\( … \)` sencillas se escriben como texto (x², ½, √, α), las demás se dibujan (3.2) y lo que no se entiende queda en LaTeX con un aviso ([`backend/exportar_pdf.py`](backend/exportar_pdf.py), [`backend/latex_texto.py`](backend/latex_texto.py); ReportLab y la fuente DejaVu Sans, que viaja en `backend/fuentes/`). Desde la 2.2 se eligen los márgenes (como los de Word) y las opciones de selección múltiple y la Columna B de los emparejamientos se **mezclan** (la clave del documento suele ir 1-a, 2-b, 3-c…, y en papel eso delata las respuestas); la clave usa siempre las letras impresas. La pantalla trae **vista previa** de la página, **perfiles de encabezado** guardados con nombre (institución, logos, docente y formato) y se abre también desde cada examen del **Historial**; se puede ocultar el valor de cada pregunta (queda el de cada parte) y elegir el alto del recuadro en blanco donde se contesta cada ensayo. También se elige el tipo de letra (DejaVu Sans, Arial —Liberation Sans— o Times New Roman —Liberation Serif—) y el tamaño de los títulos y encabezados por un lado y de las preguntas por otro.
- **Rechaza lo que no es un examen**: si suben una presentación, un manual o un artículo, lo dice claro en vez de inventar preguntas.

</td>
<td width="50%" valign="top">

### ✏️ Revisión antes de generar

- **Mapa del examen** siempre a la vista: la pregunta actual, las **incompletas en rojo** y las que conviene mirar con **borde ámbar discontinuo**. *Generar XML* no avanza mientras haya incompletas.
- **Todas las preguntas abiertas la primera vez** (3.9; se pliegan con su flecha o con «Plegar todas»): avisos en una línea y herramientas plegadas (Mostrar por tipo · Puntos); *Añadir pregunta* va al final.
- **Nada se pierde**: *Deshacer* al borrar una pregunta o repartir puntos, la revisión **se guarda sola** (*Retomar revisión* al volver a abrir la app), *Volver a la revisión* desde la pantalla final y *Descartar* con confirmación.
- **Fidelidad al documento** (3.11): al convertir, cada enunciado y opción se compara con el texto del documento; si la IA cambió palabras («in Python» donde dice «en Python»), la pregunta sale en «Revisar» con esas palabras. No juzga el código de una captura ni las páginas escaneadas ([`backend/fidelidad.py`](backend/fidelidad.py)).
- **Revisión con el original** (PDF): el chip «Pág. N» abre un modal con el recorte de la página donde está la pregunta, resaltado, junto a la respuesta que propone la app, de dónde salió y, si conviene revisarla, por qué; zoom, «página completa» y paso a la anterior/siguiente (o «para revisar») sin cerrar. El PDF vive **solo en memoria** mientras la app está abierta (nada del original va al Historial) ([`backend/originales.py`](backend/originales.py), [`frontend/js/ui/original.js`](frontend/js/ui/original.js)).
- **IA asistida, siempre marcada**: cuando la clave no trae una respuesta, «Sugerir respuesta con IA» la propone con su motivo; el código la valida contra las opciones de la pregunta y solo se aplica si el docente la acepta (queda marcada «Revisar»). Además, avisos de calidad **sin IA**, que aparecen como motivo de esa misma marca: preguntas repetidas, opciones iguales, opciones que dependen de las demás («todas las anteriores», que Moodle desordena) ([`frontend/js/editor/calidad.js`](frontend/js/editor/calidad.js)).
- **Una sola marca, «Revisar»**: lo que conviene confirmar (respuesta deducida o sugerida por la IA, lectura dudosa, pregunta armada de un cuadro o recuperada, posibles problemas) lleva una marca ámbar con el motivo escrito; lo incompleto, en rojo. Lo demás no lleva etiquetas ([`frontend/js/editor/procedencia.js`](frontend/js/editor/procedencia.js)).
- **Preguntas plegables**: cada pregunta es una fila con su resumen; solo se abren las que piden revisión.
- **Atajos de teclado**: <kbd>J</kbd>/<kbd>K</kbd> siguiente/anterior, <kbd>I</kbd> siguiente incompleta, <kbd>R</kbd> siguiente para revisar, <kbd>?</kbd> abre la guía.
- **Constructor visual de Cloze**: sin escribir corchetes a mano.
- **Progreso en vivo**: avance real de la subida del archivo, por qué pregunta va la IA y cuánto falta (se puede cancelar).
- **Recorridos guiados** (2.3): **Cato**, el **robot ayudante 3D flotante** de la esquina (el ícono de Cátedra hecho robot: cabeza de cantos redondos con pantalla, ojos felices, antena y la «C» en el pecho, en los colores de Cátedra, armado con [three.js](https://threejs.org) —MIT— sin ningún modelo ni imagen descargados: al aparecer se mueve unos segundos y **saca la mano para saludar**; mientras pasas el cursor o llegas con el teclado respira, parpadea y te sigue con la mirada, y el resto del tiempo está quieto; sin WebGL queda un ícono) ofrece, con un globo («¿No sabes por dónde empezar? ¡Déjame ayudarte!»), el recorrido de la pantalla en que estás —cargar, revisión, pantalla final, Mis materias, Mi perfil y la pantalla del PDF—; al hacer clic resalta, paso a paso, sus partes y explica para qué sirven, con [driver.js](https://driverjs.com) (MIT, copiado en `frontend/js/vendor/driver/`, sin red). La primera vez se ofrece el de bienvenida; los pasos cuyo elemento no está en pantalla se saltan ([`ui/asistente.js`](frontend/js/ui/asistente.js), [`ui/profe-3d.js`](frontend/js/ui/profe-3d.js), [`ui/tour.js`](frontend/js/ui/tour.js), [`tour-logica.js`](frontend/js/ui/tour-logica.js)).
- **Mi perfil** (2.3): el ícono de la esquina (con tus iniciales) abre tus datos —cómo sales en el encabezado («Facilitador: Ing. Ana Pérez»)— y tus **perfiles de encabezado** (institución, facultad, departamento, logos, indicaciones y formato de impresión, con vista previa de cómo sale). Se pueden crear, editar, duplicar, renombrar y borrar; uno se marca como **predeterminado**. Al exportar un PDF el diálogo empieza con todo puesto: la materia (su perfil, docente y grupo) manda sobre tu perfil predeterminado y tus datos, y estos sobre lo último que escribiste. Renombrar o borrar un perfil actualiza las materias que lo usaban ([`backend/rutas_perfil.py`](backend/rutas_perfil.py), [`frontend/js/perfil.js`](frontend/js/perfil.js)).
- **Mis materias** (2.3): el Historial es una biblioteca organizada por materia. La materia (y el tipo de actividad, ej. «Parcial 1») se elige en el paso 1, al cargar el examen, y se puede cambiar al terminar. Cada materia es un espacio con todos sus exámenes —reabrir la revisión, descargar el XML, exportar el PDF, mover, cambiar el tipo de actividad o borrar— y **«Nuevo examen en esta materia»** vuelve al paso 1 con ella elegida. Cada materia puede traer valores por defecto para el PDF (perfil de encabezado, docente, grupo) y el diálogo de exportar los usa. «Sin materia» y «Todos los exámenes» (la lista de siempre, con **buscador**; en cada lista, «Elegir todos» y borrar o mover lo elegido de una vez) completan la pantalla; un **asistente** propone la materia de los exámenes viejos según su categoría y su nombre (el docente decide qué se mueve). Cuando el Historial se llena (300 exámenes o 400 MB) se borran primero los exámenes **sin materia**; la app avisa al acercarse al límite y muestra el espacio usado. No se separa por período ([`backend/rutas_materias.py`](backend/rutas_materias.py), [`frontend/js/biblioteca.js`](frontend/js/biblioteca.js)).
- **Exportar también en Word** (2.8): la pantalla de exportar (ahora «Exportar examen») tiene el selector *Formato del archivo*: **PDF**, **Word (.docx)** o **PDF y Word** en un ZIP; con versiones, un archivo por versión. El Word es **editable** (estilos de párrafo con nombre, tablas reales, «Página X de Y» con campos de Word, un encabezado por sección) y dice **exactamente lo mismo** que el PDF: los dos salen del mismo *plan* ([`backend/plan_impreso.py`](backend/plan_impreso.py)), que decide una sola vez el orden de las preguntas, el barajado y las letras de las opciones, la clave, las indicaciones, las fórmulas y las medidas; [`backend/exportar_pdf.py`](backend/exportar_pdf.py) y [`backend/exportar_docx.py`](backend/exportar_docx.py) solo lo dibujan. Arial y Times New Roman se escriben con su nombre en el Word (el PDF usa Liberation Sans y Liberation Serif, que miden lo mismo: las líneas se parten en los mismos sitios); **DejaVu Sans** va incrustada en el .docx (Word de escritorio la respeta; Word en línea y Google Docs la cambian). Casillas y burbujas son imágenes pequeñas. La vista previa sigue siendo la del PDF y en Word la paginación puede variar un poco. Si el docente edita el Word y lo vuelve a subir a Cátedra, las opciones salen en el orden del archivo (no se promete «ida y vuelta»). Pruebas: [`tests/test_exportar_docx.py`](tests/test_exportar_docx.py) (cada texto del plan está en el Word, mismas palabras que el PDF, fuentes incrustadas que se desofuscan a la original, rutas) y [`tests/pdf_regresion.py`](tests/pdf_regresion.py) (el PDF no cambió ni un píxel con el refactor).
- **Varias versiones de un examen** (2.5): un examen grande hace de **banco** (el XML de Moodle sigue siendo el del examen completo, y allí el sorteo lo hace Moodle). Para papel, la pantalla de exportar el PDF —ahora una **vista a pantalla completa**, no un diálogo— tiene la sección *Versiones del examen*: se piden N versiones y cuántas preguntas lleva cada una, **totalmente al azar** o **por tipo** (por ejemplo, todas las de verdadero o falso, 25 de selección múltiple y 10 de emparejamiento). Si las preguntas alcanzan, ninguna se repite entre versiones; si no, se repiten las menos posibles y se avisa antes de sortear. Cada versión tiene su pestaña con su vista previa y su suma de puntos, que se puede ajustar (según el tipo o en partes iguales, o pregunta por pregunta) para que cuadre con el total deseado; la app no cambia puntos por su cuenta. Se descarga un **ZIP con un PDF por versión** (examen y clave, o folleto, hoja y clave: todas igual), cada uno rotulado «VERSIÓN A», «VERSIÓN B»… también en su clave. El sorteo se hace en la interfaz (con semilla, para que la vista previa y el PDF coincidan) y el servidor arma cada versión a partir del examen completo: la clave de una versión es siempre la de sus preguntas ([`backend/versiones.py`](backend/versiones.py), [`frontend/js/versiones-logica.js`](frontend/js/versiones-logica.js), [`frontend/js/ui/versiones.js`](frontend/js/ui/versiones.js)).
- **Puntos enteros en el PDF** (2.7): en papel, un valor como 6,67 complica calificar y deja errores de redondeo. La opción *Puntos enteros* (activada de fábrica; en la pestaña *Preguntas* y guardada con el perfil de encabezado) hace que el PDF —y cada versión— use **su propia copia de los puntos, en enteros y con el mismo total**. **El Moodle XML no cambia**: allí los puntos siguen como en el editor y Moodle los suma solo. Si se puede, todas las preguntas de un mismo tipo valen lo mismo (7, 3 y 10 en vez de 6,67, 3,33 y 10); si no, algunas valen 1 punto más y la pantalla lo dice y ofrece totales cercanos que sí cuadran (por ejemplo 90 o 105 en vez de 100). Un panel muestra cuánto vale cada pregunta en el PDF frente a Moodle y deja cambiar cualquiera; el servidor nunca redondea, rechaza decimales si se pidieron enteros ([`frontend/js/puntos-pdf.js`](frontend/js/puntos-pdf.js), [`frontend/js/ui/puntos-pdf.js`](frontend/js/ui/puntos-pdf.js)).
- **API de Gemini propia**: no se pide al abrir. La primera vez que algo usa la IA, una ventana explica cómo obtener la clave gratis en Google AI Studio, la comprueba con Google, la guarda **cifrada** en el equipo (Mac y Windows) y la acción sigue sola. Crear desde cero y editar un XML funcionan sin clave. Se cambia o se quita desde *Acerca de → Clave de Gemini*.
- **Solo evaluaciones**: un libro o material de estudio con preguntas de repaso no se convierte. Antes de usar la IA, el código detiene los documentos largos con muy pocas preguntas para su tamaño (o con ISBN) y pregunta al docente ([`backend/material.py`](backend/material.py)); además, la IA los rechaza.
- **Los puntos que ves son los de Moodle**: se escriben con coma o punto; lo que el XML no escribiría tal cual (vacío, negativo, «Completar» con decimales) deja la pregunta incompleta, y Mis materias guarda la suma real.
- **Word (.docx)**: además de PDF y TXT. Las marcas (color, resaltado, subrayado, negrita), las tablas y la numeración automática se leen del documento, y las ecuaciones de Word se convierten a LaTeX ([`backend/extractor_docx.py`](backend/extractor_docx.py)).
- **Imágenes en Moodle**: la imagen de cada pregunta (de un PDF o un Word) se asigna a su pregunta en código y va incrustada en el XML (`<file encoding="base64">` + `@@PLUGINFILE@@`); cuando la imagen queda entre dos preguntas decide el enunciado («el siguiente código» frente a «el código»), y las preguntas encadenadas sobre la misma imagen («¿Cuántos errores tiene el código?» / «Escribe cuáles son») la reciben las dos (`comparte_imagen_anterior` de la IA). En la revisión se puede quitar, mover a otra pregunta (flechas o arrastrar y soltar) o agregar una propia ([`backend/imagenes.py`](backend/imagenes.py), [`frontend/js/editor/imagenes.js`](frontend/js/editor/imagenes.js)).
- **Mejorar redacción**: botón por pregunta que corrige ortografía, tildes y claridad del enunciado con la IA; el código comprueba que números, fórmulas y líneas de código siguen iguales, y el docente ve la propuesta con las diferencias y la acepta o descarta (lo mismo con «Escribir con IA») ([`backend/ayuda_ia.py`](backend/ayuda_ia.py)).
- **Retroalimentación opcional**: si el examen trae la justificación de una respuesta se copia a `<generalfeedback>`; si no, el docente puede escribirla, pedírsela a la IA con el botón «Escribir con IA» (solo esa pregunta, revisable antes de exportar) o dejarla vacía.
- **Fórmulas (LaTeX)**: se transcriben entre `\(` y `\)` (Moodle las muestra con MathJax, activado por defecto) con vista previa en el editor (KaTeX, incluido en la app). Las páginas de un PDF con fuentes de ecuaciones se envían como imagen a la IA.
- **Acerca de**: versión instalada con «Buscar actualizaciones» y «Descargar» cuando hay una nueva, la API de Gemini, privacidad y datos (qué se guarda, qué sale del equipo, cookies), información legal, avisos de terceros con los textos completos de las licencias, y créditos.
- **Accesible**: foco atrapado en las ventanas, contraste AA, anuncios para lector de pantalla y "reducir movimiento".

</td>
</tr>
</table>

> [!NOTE]
> **Privacidad:** el documento se procesa en tu equipo. A Google solo se envía lo necesario para ordenar las preguntas — el texto extraído y, cuando hace falta, imágenes de algunas páginas (código en captura, marcas dentro de una imagen, o un PDF escaneado). Ningún otro dato sale de tu máquina.
>
> **Clave gratuita de Gemini:** según los términos de la API de Gemini, con el plan gratuito Google puede usar lo que se le envía para mejorar sus productos y personas de Google pueden revisarlo; con el plan de pago (facturación activada) no. Si tus exámenes son confidenciales, activa la facturación. La app lo avisa al pedir la clave, en la Guía y en «Acerca de».

---

## 🚀 Uso para el usuario final

### Descargar

Los instaladores están en la página de [**la última versión**](https://github.com/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE/releases/latest):

- **macOS:** `Catedra.dmg` — ábrelo y arrastra **Cátedra** a la carpeta Aplicaciones. Está compilado para **Macs con chip Apple** (M1 o posterior); no funciona en un Mac con procesador Intel.
- **Windows:** `Catedra_Setup.exe` — instalador con acceso directo y desinstalador (se sube a la versión cuando está compilado).

Cátedra te pide tu clave de la API de Gemini (gratis; explica cómo obtenerla) la primera vez que algo usa la IA; crear desde cero o editar un XML no la necesita. Si vienes del **Conversor a Moodle XML** (hasta la 2.3), tus exámenes, materias, perfil y clave se conservan.

### Desde el código

```
1️⃣  Descarga o clona el proyecto
2️⃣  Doble clic en iniciar.command (macOS) o iniciar.bat (Windows)
3️⃣  La primera vez instala todo solo (unos minutos); después abre directo
4️⃣  Elige: convertir un documento, crear desde cero o editar un XML → revisa → exporta: el XML de Moodle, el PDF o el Word, o varias versiones
5️⃣  Cuando algo use la IA por primera vez, pega tu clave de la API de Gemini (gratis; la app explica cómo obtenerla)
```

En Moodle: **Banco de preguntas → Importar**.

> [!TIP]
> ¿Quieres un instalador de verdad, sin que el usuario final necesite Python?
> · **Windows** → [`packaging/windows/LEEME.txt`](packaging/windows/LEEME.txt) (`Setup.exe` con ícono, acceso directo y desinstalador)
> · **macOS** → [`packaging/macos/LEEME.txt`](packaging/macos/LEEME.txt) (`.dmg` que se arrastra a Aplicaciones)
> Los dos compilan desde el código del repositorio. La app **no trae ninguna API key**: pide la del usuario cuando algo va a usar la IA (ver "La API de Gemini").

---

## 📊 Qué tan bien funciona

Set de regresión de **18 documentos** (13 sintéticos con verdad exacta por construcción + 5 exámenes reales), cada uno procesado 3 veces.

<div align="center">

| | Base | Texto + enriquecido | JSON + enriquecido | **Configuración actual** |
|:---|:---:|:---:|:---:|:---:|
| 🧪 **Sintéticos** (271 preguntas) | 87 % | 98 % | 99–100 % | **✅ 100 %** |
| 📄 **Reales** (153 preguntas) | 96 % | 95 % | 96 % | **✅ 96 %** |
| 🎲 Varianza entre corridas | sí | no | no | **no** |

</div>

**Exactitud** = preguntas que llegan al editor con el tipo, el enunciado completo **y** la respuesta correctos. Varios exámenes sintéticos traen a propósito claves *incorrectas* (ej. Saturno como el planeta más grande) para detectar si el modelo resuelve en vez de transcribir. Detalle por documento en [`tests/eval_results/RESULTADOS.md`](tests/eval_results/RESULTADOS.md).

<details>
<summary><b>⏱️ Dónde se va el tiempo</b> (medido, no estimado)</summary>

<br>

El trabajo local (abrir el PDF, extraer texto, color y tablas) tarda entre **0,6 y 2,9 s** — un 3–5 % del total. Todo lo demás es la llamada a la IA, y su duración depende casi exclusivamente de **cuánto texto escribe el modelo**, a un ritmo constante de ~350 tokens/s:

| Documento | Preguntas | Tokens de salida | Tiempo |
|---|---:|---:|---:|
| s10 estrés | 150 | 20 034 | 57 s |
| real Parcial 1 2026 | 55 | 14 871 | 40 s |
| real parcial n.1 | 40 | 10 744 | 27 s |
| real Historia/Geografía | 15 | 2 885 | 9 s |

Las excepciones a esa línea recta son esperas por **saturación del servicio** en el plan gratuito (503 "high demand"), que pueden añadir hasta 50 s aunque el examen sea de 3 preguntas. No es el documento ni el código: es la cuota.

</details>

<details>
<summary><b>🥊 Puesto a prueba con exámenes hechos para romperlo</b></summary>

<br>

Aparte del set de regresión, hay **13 exámenes sintéticos adversariales** (30–50 preguntas cada uno, 517 en total) diseñados a propósito para atacar un punto débil distinto: numeración caótica, 10 estilos de rótulo de opción distintos, clave final en 3 formatos mezclados, marcas de color a propósito ambiguas (o mezclando color/resaltado/subrayado/negrita en el mismo examen), texto en dos columnas, ruido documental (encabezados, marcas de agua, pasajes de lectura), respuestas numéricas escritas en palabras, caracteres que chocan con la sintaxis interna (`| / = ]`), Cloze con código (`arr[0]`), un escaneado degradado y un examen donde falta la mayoría de las respuestas.

**Resultado: 94 % (487/517)** — sin inventar ninguna respuesta. El único punto débil real es el **escaneado degradado** (72 %): sin capa de texto extraíble, el modelo puede "corregir" una marca de color con su propio conocimiento en vez de transcribirla, y ahí no hay lector en código que lo blindee (decisión consciente: no es el fuerte de la app). Con una IA perfecta (`tests/xml_fidelity.py`, sin usar la API), el generador de XML es **100 % fiel (517/517)**.

Detalle completo, incluida la clasificación de cada fallo por causa, en la sección "Pruebas adversariales" de [`RESULTADOS.md`](tests/eval_results/RESULTADOS.md).

</details>

---

## 🏗️ Arquitectura

```
Backend    FastAPI + Uvicorn en 127.0.0.1, todo el trabajo pesado en threadpool
Streaming  NDJSON (una línea JSON por evento) para el progreso en vivo
IA         Gemini por REST + SSE con requests — sin el SDK de Google
Frontend   Módulos ES que el navegador carga tal cual, sin npm ni compilación
Escritorio pywebview envuelve el backend local en una ventana nativa
Empaquetado PyInstaller → .exe + Inno Setup (Windows) · .app + .dmg (macOS)
```

<details>
<summary><b>📁 Estructura del proyecto</b> (desplegar)</summary>

<br>

```
Cátedra/
├── iniciar.command       ← Doble clic para abrir la app en macOS
├── iniciar.bat           ← Doble clic para abrir la app en Windows
├── launcher.py           ← Punto de entrada de escritorio (splash + pywebview)
│
├── backend/
│   ├── main.py           ← API FastAPI (endpoints)
│   ├── config.py         ← Configuración centralizada + prompt del sistema (IA)
│   ├── credenciales.py   ← Clave de la API de Gemini, cifrada en clave.dat
│   ├── extractor.py      ← Extracción de texto (.pdf / .txt)
│   ├── pipeline.py       ← Flujo completo (lo usan la API y tests/eval.py)
│   ├── formatter.py      ← Llamada a Gemini (modo texto o JSON con esquema)
│   ├── parser.py         ← Lee el formato de texto que devuelve la IA
│   ├── schema_adapter.py ← Convierte la salida JSON de la IA
│   ├── mark_resolver.py  ← Decide en código las respuestas marcadas
│   ├── originales.py     ← El PDF de la sesión, solo en memoria, y el dibujo del recorte
│   ├── importar_xml.py   ← Moodle XML existente → editor (sin IA)
│   ├── plan_impreso.py   ← Qué lleva el examen en el papel (orden, letras, clave, indicaciones, medidas): el plan que dibujan el PDF y el Word
│   ├── exportar_pdf.py   ← Dibuja el plan como PDF imprimible (ReportLab)
│   ├── exportar_docx.py  ← Dibuja el mismo plan como Word editable (python-docx; DejaVu incrustada)
│   ├── versiones.py      ← Arma cada versión de un examen (preguntas, puntos y clave) y el ZIP
│   ├── latex_texto.py    ← Fórmulas \( … \) → texto Unicode, para el PDF
│   ├── validator.py      ← Validación contra el spec Moodle XML
│   ├── xml_builder.py    ← Generación del XML Moodle
│   ├── database.py       ← Historial de conversiones y materias (SQLite)
│   ├── models.py         ← Modelos Pydantic
│   ├── requirements.txt  ← Dependencias Python
│   └── venv/             ← Entorno virtual (no versionado)
│
├── frontend/             ← Interfaz web (sin framework ni compilación)
│   ├── index.html        ← Estructura de la página
│   ├── pruebas.html      ← Pruebas de la lógica pura (no se empaqueta)
│   ├── css/              ← base (tokens, reset) · componentes · editor
│   ├── img/icono.png     ← Ícono oficial (de assets/Icon.ico): cabecera, favicon y splash
│   └── js/               ← Módulos ES
│       ├── app.js        ← Entrada: conecta eventos y publica lo que usa el HTML
│       ├── estado.js     ← Estado compartido + avisos (suscribir/notificar)
│       ├── dom.js, util.js
│       ├── carga.js      ← Elegir el examen y leer el progreso en vivo
│       ├── subida.js     ← Envío con avance real de la subida (XMLHttpRequest)
│       ├── borrador.js   ← La revisión se guarda sola y se puede retomar
│       ├── progreso.js   ← Pantalla de carga y tiempo estimado
│       ├── puntos.js     ← Reparto del puntaje (lógica pura, con pruebas)
│       ├── validacion.js ← Qué le falta a una pregunta (con pruebas)
│       ├── resultado.js, navegacion.js
│       ├── historial.js  ← Lo que se hace con un examen guardado (reabrir, XML, PDF, borrar)
│       ├── biblioteca.js ← «Mis materias»: pantalla con las materias y sus exámenes
│       ├── materias.js, materias-logica.js ← Lista de materias, selector, crear/editar; lógica pura con pruebas
│       ├── perfil.js, perfil-logica.js ← «Mi perfil»: tus datos y tus perfiles de encabezado; lógica pura con pruebas
│       ├── editor/       ← tarjetas · panel · filtros · paneles · cloze · puntos-ui
│       └── ui/           ← tema · toast (con Deshacer) · modales (foco atrapado) · confirmar · clave
│
├── tests/                ← Las baterías (test_*.py, test_frontend.mjs) y lo que usan
│   ├── synthetic/        ← Generador de los exámenes sintéticos
│   ├── eval_results/     ← Líneas base y resultados de la evaluación (ver RESULTADOS.md)
│   ├── conformidad_moodle/ ← XML para importar a mano en un Moodle real
│   ├── eval.py, compare.py ← Evaluación con Gemini contra samples/golden/ (a mano)
│   └── pdf_regresion.py, xml_fidelity.py ← Redes de seguridad de los refactores
│
├── scripts/              ← Herramientas de desarrollo (no van en el instalador)
│   ├── verificar.py      ← TODO lo que debe estar bien antes de subir
│   ├── publicar.py       ← Publica una versión solo si todo está en verde
│   ├── verificar_release.py, probar_app_compilada.py, huellas_instaladores.py
│   ├── generar_*.py      ← Manuales, íconos y conformidad con Moodle
│   └── servidor_demo_manual.py, capturas_manual_usuario.py, list_models.py…
│
├── packaging/            ← Los instaladores (compilan desde el código de arriba; no hay copias)
│   ├── comun/            ← preparar.py (qué entra en la app) y avisos de terceros
│   ├── macos/            ← build.py · build_mac.sh · LEEME.txt · assets/
│   └── windows/          ← build.py · build_windows.bat · installer.iss · LEEME.txt · assets/
│
├── assets/               ← Ícono oficial y logo de Cátedra (SVG)
├── docs/                 ← Lo que publica GitHub Pages: página, manuales e identidad; spec de Moodle XML
├── samples/              ← Documentos de prueba (synthetic/ y golden/)
├── .github/workflows/    ← Pruebas, publicación y auditoría de dependencias
├── data/                 ← Historial en desarrollo (se crea solo, no versionado)
├── version.json          ← La versión que anuncia «Buscar actualizaciones» (no mover)
├── requirements-build.in / .lock ← Dependencias fijadas con huellas
└── REVIEW.md             ← Cómo se revisa un cambio
```

</details>

---

## 👩‍💻 Para desarrolladores

<details open>
<summary><b>Puesta en marcha</b></summary>

<br>

```bash
# 1. Entorno virtual
cd backend
python -m venv venv

# 2. Activarlo
source venv/bin/activate          # macOS / Linux
.\venv\Scripts\Activate.ps1       # Windows (PowerShell)

# 3. Dependencias
pip install -r requirements.txt
pip install "pywebview==6.2.1"    # solo para la app de escritorio

# 4. Backend (CONVERSOR_TOKEN fija el token para que no cambie en cada recarga)
CONVERSOR_TOKEN=dev uvicorn main:app --reload --port 8000
```

| | |
|---|---|
| 🌐 App | `http://localhost:8000/#t=dev` — el backend sirve el frontend; sin `#t=…` la API responde 401 (ver [Seguridad del servidor local](#seguridad-del-servidor-local)) |
| 📚 Swagger | `http://localhost:8000/docs` (las rutas `/api/` piden la cabecera `X-Conversor-Token`) |
| 🧪 Pruebas del frontend | `http://localhost:8000/static/pruebas.html` |
| 🖥️ App de escritorio | `python launcher.py` desde la raíz |

</details>

<details>
<summary><b>Evaluar cambios en la normalización</b></summary>

<br>

> [!WARNING]
> Antes de tocar el prompt, el modelo o la extracción, **corre el set de regresión**. Es la única forma de saber si un cambio que suena bien empeora la exactitud.

```bash
backend/venv/bin/python tests/eval.py                    # 18 documentos × 3 corridas
backend/venv/bin/python tests/eval.py --only s02 s05     # solo algunos
backend/venv/bin/python tests/eval.py --runs 1           # rápido, sin medir varianza
backend/venv/bin/python tests/eval.py --mode json        # probar el modo JSON
backend/venv/bin/python tests/compare.py tests/eval_results/A.json tests/eval_results/B.json
```

Además: `tests/synthetic/generate_adversarial.py` crea 13 exámenes hostiles (`--only x`), `tests/xml_fidelity.py` mide el XML con una IA perfecta y `tests/test_casos_borde.py` prueba sin API los casos que rompían el XML (ver la sección "Pruebas adversariales" de [`RESULTADOS.md`](tests/eval_results/RESULTADOS.md)).

Cómo se mide: [`tests/eval.py`](tests/eval.py) · formato del golden: [`samples/golden/README.md`](samples/golden/README.md) · resultados: [`tests/eval_results/RESULTADOS.md`](tests/eval_results/RESULTADOS.md).

</details>

<details>
<summary><b>Notas sobre el frontend</b></summary>

<br>

Sin framework y sin `npm`: son **módulos ES** que el navegador carga directamente, así que editar y recargar alcanza — no hay paso de compilación que mantener ni que recordar antes de generar el instalador.

El estado compartido vive en [`js/estado.js`](frontend/js/estado.js), que avisa con `notificar()` cuando el examen cambia; las vistas derivadas (chips de filtro, mapa de preguntas, contador de puntos) se **suscriben** en `app.js` en vez de refrescarse a mano desde cada sitio.

La lógica que no toca el DOM (`puntos.js`, `validacion.js`) tiene pruebas en `frontend/pruebas.html`: se abren en el navegador y dicen en el momento cuántas pasan.

</details>

---

## 📄 Formato esperado del examen

El documento puede subirse en **cualquier formato razonable** (numeración con `1.`, `1)`, respuestas marcadas con ✓, claves de emparejamiento compactas…) — el prefiltro de IA lo normaliza al formato interno antes de procesarlo:

```text
Pregunta 1:
¿Cuál es la definición de interfaz de usuario?
A. El espacio de contacto entre usuario y sistema
B. Un componente de software únicamente
C. Un protocolo de red
D. Una base de datos relacional

Pregunta 4:
Enunciado con un espacio así: [A: opción_correcta / opción2 / opción3]

RESPUESTAS
Nº  Tipo         Respuesta correcta
1   multichoice  El espacio de contacto entre usuario y sistema
2   truefalse    Verdadero
3   matching     1-a; 2-b; 3-c
4   cloze        A. opción_correcta
```

### Tipos de pregunta soportados

| Tipo | Formato en RESPUESTAS |
|------|----------------------|
| 🔘 `multichoice` | Texto completo de la opción correcta. Varias a la vez → sepáralas con `" \| "` (ej. `Opción B \| Opción D`). |
| ✔️ `truefalse` | `Verdadero` o `Falso` |
| 🔗 `matching` | Pares compactos `número-letra`, ej. `1-a; 2-b; 3-c` |
| 🧩 `cloze` | Un espacio: `A. opción_correcta` · Varios: `A. resp_A; B. resp_B` · Varias correctas en un espacio: `A. opción1 \| opción3` |
| 📝 `essay` · ✍️ `shortanswer` · 🔢 `numerical` | Según el spec Moodle XML |

Las preguntas **cloze** usan corchetes en el cuerpo, con letras correlativas si hay más de un espacio: `[A: opción1 / opción2] … [B: opción1 / opción2]`. El orden dentro de los corchetes no importa — la correcta se identifica por su texto, no por su posición.

> [!CAUTION]
> Si una pregunta no tiene respuesta indicada explícitamente en el original, el sistema la marca como `SIN_RESPUESTA` y **bloquea la generación del XML** hasta corregirla, para no importar a Moodle una clave inventada.

---

## 🔌 Endpoints de la API

| Método | Ruta | Qué hace |
|:---|:---|:---|
| `POST` | `/api/check_special_cases` | Avisa si el PDF trae imágenes incrustadas, antes de convertir |
| `POST` | `/api/parse` | Sube `.pdf`/`.txt`, lo normaliza y devuelve las preguntas parseadas y validadas |
| `POST` | `/api/parse_stream` | Igual, pero con progreso en vivo (NDJSON) — es lo que usa la interfaz |
| `POST` | `/api/normalize_with_ai` | Camino para PDF escaneados (lee las páginas como imagen) |
| `POST` | `/api/normalize_with_ai_stream` | Igual, con progreso en vivo |
| `POST` | `/api/generate_xml` | Recibe las preguntas (editadas o no) y devuelve el Moodle XML final |
| `POST` | `/api/retroalimentacion` | «Escribir con IA»: retroalimentación de UNA pregunta (texto plano) |
| `POST` | `/api/mejorar_enunciado` | «Mejorar redacción»: enunciado corregido; se rechaza si la IA cambió números, fórmulas o código |
| `POST` | `/api/sugerir_respuesta` | «Sugerir respuesta con IA»: propone la respuesta de UNA pregunta sin clave; el código la valida contra la pregunta (`NO_SE` es una respuesta válida) |
| `POST` | `/api/vista_previa_pdf` | Lo mismo que `/api/exportar_pdf`, pero devuelve una página (`?pagina=N`) como PNG |
| `GET` `PUT` `DELETE` | `/api/perfiles_pdf[/{nombre}]` | Perfiles de encabezado del PDF guardados con nombre (institución, logos, formato) |
| `POST` | `/api/exportar_pdf` | Mismas preguntas y clave que `/api/generate_xml` más los datos de la portada; devuelve el PDF del examen y/o su clave (no se guarda en el Historial) |
| `POST` | `/api/exportar_examen` | Lo mismo, pero con `datos.formato` = `pdf`, `word` (.docx editable) o `ambos` (un ZIP con los dos); el PDF y el Word salen del mismo plan y dicen lo mismo |
| `POST` | `/api/exportar_versiones` | El examen completo y las versiones sorteadas (números de pregunta y puntos de cada una); devuelve un ZIP con el PDF y/o el Word (según `datos.formato`) de cada versión y su clave (no se guarda en el Historial) |
| `POST` | `/api/asistente/material` | Cato: lee un PDF, Word o TXT del docente y lo guarda solo en memoria (sin IA); devuelve su id, páginas y palabras |
| `POST` | `/api/asistente/resumen` | Cato: qué va a tener la evaluación, para aprobarlo (avance en NDJSON) |
| `POST` | `/api/asistente/crear` | Cato: crea las preguntas del resumen aprobado y las comprueba; devuelve lo mismo que `/api/parse` (avance en NDJSON) |
| `POST` | `/api/importar_xml` | Abre un Moodle XML existente en el editor (sin IA): devuelve lo mismo que `/api/parse` |
| `GET` | `/api/original/{id}/pagina/{n}` | PNG de la página (o del recorte de la pregunta) del PDF de esta sesión; `?vista=recorte\|pagina&recuadro=x0,y0,x1,y1&zoom=1..3` |
| `GET` | `/api/history` | Últimos 300 exámenes convertidos (solo metadatos, con su materia y actividad; el buscador filtra sobre esta lista) |
| `GET` | `/api/history/{id}/download` | Vuelve a descargar el XML de una conversión anterior |
| `GET` | `/api/history/{id}/editor` | Preguntas tal como quedaron en el editor, para *Reabrir* esa revisión |
| `DELETE` | `/api/history/{id}` | Borra una entrada del historial |
| `PATCH` | `/api/history/{id}` | Cambia la materia y/o la actividad de un examen |
| `POST` | `/api/history/borrar` | Borra varios exámenes a la vez (los elegidos en «Mis materias») |
| `POST` | `/api/history/mover` | Pasa varios exámenes a una materia (o a «sin materia») |
| `GET` | `/api/history/uso` | Cuánto del Historial está usado y cuántos exámenes no tienen materia (lo primero que se borra) |
| `GET` `PUT` | `/api/yo` | Tus datos (nombre, cómo te llamas en el encabezado) y tu perfil de encabezado predeterminado |
| `POST` | `/api/perfiles_pdf/{nombre}/renombrar` | Cambia el nombre de un perfil (y de lo que apuntaba a él) |
| `GET` `POST` | `/api/materias` | Lista las materias (con cuántos exámenes tiene cada una) / crea una (nombre, color, perfil de encabezado, docente, grupo) |
| `PATCH` `DELETE` | `/api/materias/{id}` | Cambia una materia (también archivarla) / la borra; sus exámenes NO se borran: pasan a «sin materia» |
| `GET` | `/api/acerca` | Versión y rutas donde se guardan historial, clave y registro (para «Acerca de») |
| `GET` | `/api/actualizacion` | Si hay una versión nueva (`?forzar=true` vuelve a consultar) |
| `GET` | `/api/api-key` | Si hay clave de la API de Gemini guardada (solo sus 4 últimos caracteres, nunca la clave) |
| `POST` | `/api/api-key` | Comprueba la clave con Google (sin costo) y la guarda cifrada; reemplaza la anterior si la había |
| `DELETE` | `/api/api-key` | Quita la clave de este equipo |

<details>
<summary><b>Detalle de respuestas</b></summary>

<br>

**`/api/parse`** — `200`: `{ filename, questions, answer_key, was_reformatted }` · `422`: `{"detail": {"message": "...", "errors": [...]}}`, incluido el caso de un documento que no parece una prueba.

**Los `_stream`** devuelven una línea JSON por evento:
```json
{"type": "stage",    "key": "ai", "message": "…"}
{"type": "progress", "done": 12, "expected": 40}
{"type": "result",   "data": {…}}
{"type": "error",    "status": 503, "detail": "…"}
```

**`/api/generate_xml`** — descarga del `.xml`, con el header `X-Question-Stats` (JSON con conteo por tipo y puntajes calculados). El nombre del archivo va en `Content-Disposition` con `filename*=UTF-8''…` (RFC 6266): así sirven nombres con tildes o ñ, incluidos los que macOS entrega en forma descompuesta (NFD).

**`/api/api-key`** — la clave nunca se devuelve completa (solo sus 4 últimos caracteres).

#### Seguridad del servidor local

El servidor escucha solo en `127.0.0.1`, pero cualquier página web abierta en el navegador o cualquier programa del equipo puede enviarle peticiones. Por eso ([`backend/seguridad.py`](backend/seguridad.py) y [`launcher.py`](launcher.py)):

- **Token por arranque.** Toda ruta `/api/` exige la cabecera `X-Conversor-Token`. El launcher genera un token nuevo en cada arranque y abre la ventana en `…/#t=TOKEN`; el fragmento `#` nunca viaja al servidor y [`frontend/js/api.js`](frontend/js/api.js) lo guarda en `sessionStorage`.
- **Sin CORS, Host y Origin fijos.** Solo se aceptan `Host` `127.0.0.1` o `localhost` con el puerto real, lo que corta el *DNS rebinding*. Si llega un `Origin`, tiene que ser la propia app.
- **Puerto aleatorio.** El launcher reserva un puerto libre y le entrega el socket a uvicorn, así que otro programa no puede ocupar el puerto antes. Antes de cargar la app comprueba con `/api/salud` que quien responde firma con el token.
- **Puente nativo mínimo.** El JavaScript solo puede llamar a `save_xml_file` y `open_url`, publicadas con `window.expose`. Antes se usaba un objeto `js_api` que guardaba la ventana, y pywebview resuelve atributos con `_`, de modo que el JS podía llegar hasta `os.system`. Los enlaces externos (`window.open`) solo abren las páginas de Google de la lista permitida.
- **CSP.** No se ejecutan scripts en línea ni de otros servidores. Por eso los botones dibujados como HTML usan `data-accion="función"` en vez de `onclick`, y un solo oyente en `app.js` los despacha. Lucide va dentro de la app, en `frontend/js/vendor/`. `'unsafe-eval'` se permite solo porque pywebview arma su API con `new Function`.
- **Datos que se dibujan.** `num` y `type` de cada pregunta se validan en el servidor (`validate_questions`) y se sanean al dibujar el editor.
- **Límites.** El cuerpo de una petición admite 40 MB y un PDF, 150 páginas. Cada página se renderiza con 12 MP como máximo. Corren 2 conversiones a la vez. La búsqueda de marcas se omite en páginas con demasiados objetos. Sin clave de la API no se lee el documento.
- **Nada se carga de internet.** Lucide y las fuentes (Outfit, Hanken Grotesk y JetBrains Mono, licencia OFL) van dentro de la app, en `frontend/js/vendor/` y `frontend/fonts/`. La splash lleva las fuentes incrustadas.
- **Dependencias con versión exacta y huella digital.** `backend/requirements.txt` fija las de la app. Para compilar, `requirements-build.lock` fija **todas**, también las indirectas y las propias de Mac y de Windows, con su huella SHA-256. Lo genera `uv pip compile --universal --generate-hashes` a partir de `requirements-build.in`. Los guiones de compilación instalan con `pip install --require-hashes`, que rechaza cualquier paquete alterado. El CI instala con el mismo lock y una auditoría (`pip-audit`) corre cada semana buscando vulnerabilidades conocidas en esas dependencias.
- **Verificar la descarga.** Cada release publica la huella SHA-256 de sus instaladores (también en el archivo `SHA256SUMS.txt` adjunto). En macOS: `shasum -a 256 Catedra.dmg`; en Windows: `certutil -hashfile Catedra_Setup.exe SHA256`. Si no coincide con la publicada, no instales ese archivo.
- **Pruebas automáticas en GitHub** ([`.github/workflows/pruebas.yml`](.github/workflows/pruebas.yml)). En cada push y pull request [`scripts/verificar.py`](scripts/verificar.py) corre todas las baterías en Linux, macOS y Windows, la interfaz en Node y comprueba versiones, dependencias y que no haya claves ni datos versionados; además se **compila la app en Windows y macOS y se le pide que se compruebe sola** ([`backend/autoprueba.py`](backend/autoprueba.py)). El resultado se resume en «Todo en verde» y cada fallo queda anotado en el commit o el PR. Sin claves ni Gemini; las acciones están fijadas a un commit exacto y con permisos de solo lectura.
- **Compilación y publicación.** Hay una sola copia del código: antes de compilar, [`packaging/comun/preparar.py`](packaging/comun/preparar.py) reúne en una carpeta limpia solo lo que va dentro de la app, y se niega a incluir un `.env`, `clave.dat`, una base de datos o un registro. [`scripts/publicar.py`](scripts/publicar.py) no crea el tag ni el release si algo no está en verde, y al publicar [`publicacion.yml`](.github/workflows/publicacion.yml) comprueba que lo que se descarga coincide con sus huellas. Cómo se revisa un cambio: [`REVIEW.md`](REVIEW.md). `test_seguridad.py` corre en una copia temporal, sin tu `.env`, tu clave ni tu historial.
- **Registros con tope.** `errores.log` y `launcher_error.log` rotan al pasar 1 MB.
- **Aviso de versión nueva.** Al arrancar, la app lee `version.json` en `config.URL_ACTUALIZACIONES`. Si ahí hay una versión mayor que `config.APP_VERSION`, muestra un aviso con el botón «Descargar». El enlace solo puede apuntar a `config.PREFIJO_DESCARGAS`. La dirección tiene que ser **pública**: mientras el repositorio sea privado, GitHub responde 404 y la app no avisa nada.
- **Avisos de terceros.** `packaging/comun/generar_avisos_terceros.py` arma `frontend/legal/avisos-terceros.txt` con el texto de la licencia de cada paquete que va dentro de la app. Los dos `build.py` lo regeneran con el Python de compilación antes de empaquetar, porque Windows y macOS no llevan los mismos paquetes. La app lo muestra en «Acerca de».
- **Desinstalar en Windows** pregunta si también se borran el historial y la clave guardados en `%LOCALAPPDATA%\ConversorMoodleXML` (la carpeta conserva el nombre de antes del renombrado a Cátedra, para no perder los datos de nadie). La respuesta por defecto es «No».

**Errores inesperados** — un fallo no previsto al procesar se **reintenta una vez** solo; si se repite, el mensaje trae el detalle técnico y la ruta de `errores.log`.

</details>

---

## 🤖 El prefiltro de IA

Usa **Gemini 3.1 Flash Lite** para normalizar la *estructura* de los documentos — nunca para resolver ni inventar respuestas.

### Las marcas se leen, no se adivinan

En un PDF digital, `extract_text()` pierde justo las marcas de respuesta más comunes: el color de una opción, el resaltado, el subrayado, la negrita y la columna de la "X" en un cuadro. Sin ellas el modelo tiende a **resolver** la pregunta con su propio conocimiento. Por eso:

1. **El texto que recibe el modelo lleva las marcas anotadas** — `⟦rojo⟧Lista (list)⟦/rojo⟧`, `⟦resaltado⟧…`, `⟦subrayado⟧…`, `⟦negrita⟧…` — y las tablas con su estructura (`| Evento | … | x |`).
2. **`mark_resolver.py` decide en código** cuáles son las respuestas marcadas; el modelo solo estructura (qué es enunciado, qué es opción). También resuelve verdadero/falso marcado (`( X ) Verdadero`, o la palabra en color) y **marcas mezcladas**: un docente que subraya en una pregunta, resalta en otra y pone negrita en la siguiente igual queda cubierto.
3. **Una marca se aplica solo si funciona como sistema de respuestas**: algunas opciones marcadas (no todas), en al menos 2 preguntas y el 30 % de las ubicadas. Así la negrita de los títulos no reemplaza la clave.
4. **El editor lo dice**: un aviso corto arriba y la marca **Revisar** donde la IA tuvo que interpretar.

### Configuración (variables de entorno o `.env`)

| Variable | Por defecto | Qué hace |
|---|:---:|---|
| `GEMINI_API_KEY` | — | Solo para desarrollo: la app usa la clave que el usuario pega al abrirla (guardada cifrada en `clave.dat`, que tiene prioridad). Ver `.env.example` |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Modelo de Gemini. Sirve para comparar modelos con `tests/eval.py` sin tocar el código (ver la comparación con 3.5-flash-lite en [`RESULTADOS.md`](tests/eval_results/RESULTADOS.md)) |
| `GEMINI_MODEL_RESPALDO` | `gemini-3.5-flash-lite` | Si Google retira el modelo (responde 404), Cátedra sigue sola con este, sin `temperature` (3.11) |
| `ENRICH_PDF_TEXT` | `1` | Marcas (color, resaltado, subrayado, negrita, tablas) anotadas y resueltas en código |
| `NORMALIZER_MODE` | `json` | Carga normal. `json`: la IA devuelve JSON con esquema (más fiel) · `text`: formato propio (2–5× más rápido) |
| `NORMALIZER_MODE_AI` | `text` | Botón "Leer el PDF con IA" (escaneados), donde el modo texto midió mejor |

### Qué pasa en cada situación

| Situación | Acción |
|---|---|
| ✅ El documento **ya tiene** el formato estándar | Gemini lo devuelve sin cambios significativos |
| 🔧 El documento **no tiene** el formato estándar | Reformatea **solo la estructura**, conservando preguntas y respuestas tal cual |
| 🚫 El documento **no es una prueba** | Responde con un centinela interno (`NO_ES_UNA_PRUEBA`); el backend devuelve `422` sin generar nada |
| ❓ Una pregunta **no tiene respuesta marcada** | Se marca `SIN_RESPUESTA` — se bloquea el XML en vez de adivinar |
| 🔌 La API **no está disponible** | 3 reintentos (10 s entre intentos); una llamada colgada se corta (180 s en texto, 300 s en JSON) |
| ⏳ **Límite por minuto** (429) | Espera lo que indica Google y reintenta |
| 🔥 Modelo **saturado** (503 "high demand") | Espera creciente (5, 10, 20, 30, 30 s); la pantalla muestra "reintentando en N s" y aclara que no es culpa del documento |
| ✂️ La respuesta **llega cortada** | Se detecta (sin `finishReason`) y se reintenta, en vez de fallar como JSON malformado |
| 🛑 **Cuota diaria agotada** | Avisa de inmediato, sin reintentar |

---

## 📦 Dependencias

```
fastapi==0.115.12          pdfplumber==0.11.6         requests>=2.31
uvicorn[standard]==0.34.2  lxml>=5.3.2                Pillow>=10.0
python-multipart==0.0.20   pydantic>=2.11.3           cryptography>=42
```

> [!NOTE]
> La llamada a Gemini va **directo contra su API REST** con `requests` (streaming SSE), sin el SDK de Google: el SDK no entregaba la respuesta por partes (sin eso no hay progreso en vivo) y sumaba decenas de MB al ejecutable (`grpc`, `protobuf`…).

Además: `pywebview` para la app de escritorio (fuera de `requirements.txt` porque el backend solo no la necesita) y `tests/requirements-dev.txt` para `tests/eval.py` y los exámenes sintéticos.

---

## 🛠️ Solución de problemas

<details>
<summary><b>El instalador de Windows se queda pegado en la pantalla de carga</b></summary>

<br>

El `.exe` de PyInstaller usa `--noconsole`: si uvicorn falla al arrancar, la app no muestra ningún error y se queda en la splash para siempre. Por eso `launcher.py` escribe cualquier fallo en un archivo **`launcher_error.log`**, junto al `.exe`, dentro de la carpeta donde quedó instalada la app. **Revísalo primero.**

**Causa más común:** un módulo que usa `backend/` (fastapi, uvicorn, sqlite3…) no quedó incluido en el `.exe`. PyInstaller trata `backend/` como datos copiados tal cual (vía `--add-data`), no como código que analiza, así que **no detecta sus imports** — hay que declararlos a mano con `--hidden-import` o `--collect-all` en [`packaging/windows/build.py`](packaging/windows/build.py) (y en [`packaging/macos/build.py`](packaging/macos/build.py)) y recompilar. El CI compila la app y la hace comprobarse sola para detectarlo antes.

</details>

<details>
<summary><b>Aparece "Ocurrió un error inesperado"</b></summary>

<br>

Todo error no previsto queda con su traza completa en **`errores.log`**:

- Desde el código: en la raíz del proyecto.
- App instalada en macOS: `~/Library/Application Support/ConversorMoodleXML/errores.log`
- App instalada en Windows: `%LOCALAPPDATA%\ConversorMoodleXML\errores.log`

El mismo mensaje de error muestra la ruta. Ese archivo es lo primero que hay que mirar (o enviar) para saber la causa exacta.

</details>

<details>
<summary><b>La API de Gemini (pedirla, cambiarla, dónde queda)</b></summary>

<br>

La app **no trae ninguna API key incluida**: cada usuario usa la suya. La primera vez que algo usa la IA (convertir un documento o una ayuda del editor) aparece una ventana que explica cómo obtenerla **gratis** en [Google AI Studio](https://aistudio.google.com/apikey), con un botón que abre la página directo. La clave se **comprueba con Google** antes de guardarse (listar modelos: no gasta tokens) y queda **cifrada** en la carpeta de datos de la app:

- macOS: `~/Library/Application Support/ConversorMoodleXML/clave.dat`
- Windows: `%LOCALAPPDATA%\ConversorMoodleXML\clave.dat`

Cifrado Fernet (AES + HMAC) con una llave derivada del identificador de **ese equipo y ese usuario** (más una sal al azar): copiado a otra computadora, el archivo no sirve. No se guarda un hash porque la app necesita la clave tal cual para llamar a Google. No se usa el Llavero de macOS porque, con una app sin firma de desarrollador, pediría permiso después de cada actualización.

Desde **Acerca de → API de Gemini** («Cambiar o quitar la clave»), arriba a la derecha, se pega una clave nueva (reemplaza la anterior solo si Google la acepta) o se quita. Si el archivo no se puede descifrar (otro equipo, cambio de placa), la app simplemente vuelve a pedir la clave.

Las instalaciones anteriores que tenían la clave en texto plano en `…/ConversorMoodleXML/.env` la **cifran solas** en `clave.dat` al abrir la versión nueva, y la línea del `.env` queda vacía.

Desde el código, un `.env` en la raíz del proyecto con `GEMINI_API_KEY=` sigue sirviendo para desarrollo (ver [`.env.example`](.env.example)).

</details>

<details>
<summary><b>La conversión tarda mucho o dice "reintentando"</b></summary>

<br>

El tiempo depende de cuántas preguntas tenga que escribir la IA (~350 tokens/s): un examen de 15 preguntas tarda ~9 s y uno de 150, ~57 s. Si aparece "reintentando en N s", el modelo está **saturado del lado de Google** — pasa en el plan gratuito y el sistema se recupera solo esperando. No es un problema del documento.

</details>

---

<div align="center">

### Créditos

Desarrollado por **César González** y **Vicente Urriola**

</div>
