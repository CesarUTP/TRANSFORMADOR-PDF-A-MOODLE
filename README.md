<div align="center">

<img src="frontend/img/icono.png" alt="Ícono de Cátedra" width="96" height="96">

# Cátedra

### Tu espacio para gestionar tus evaluaciones: del documento a Moodle y al papel

[![Versión](https://img.shields.io/github/v/release/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE?style=for-the-badge&label=versi%C3%B3n&color=1f6feb)](https://github.com/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Gemini](https://img.shields.io/badge/Gemini-3.1_Flash--Lite-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white)](https://aistudio.google.com/)
[![Moodle](https://img.shields.io/badge/Moodle-XML-F98012?style=for-the-badge&logo=moodle&logoColor=white)](https://docs.moodle.org/en/Moodle_XML_format)

![Windows](https://img.shields.io/badge/Windows-0078D6?style=flat-square&logo=windows&logoColor=white)
![macOS](https://img.shields.io/badge/macOS_(chip_Apple)-000000?style=flat-square&logo=apple&logoColor=white)
![Sin framework](https://img.shields.io/badge/interfaz-sin_framework-F7DF1E?style=flat-square&logo=javascript&logoColor=black)
![Procesamiento local](https://img.shields.io/badge/procesamiento-en_tu_equipo-informational?style=flat-square)

**[Descargar](https://catedra-edu.vercel.app/landing%20page/descargar.html)** · **[Página de Cátedra](https://catedra-edu.vercel.app/)** · **[Manual de usuario (PDF)](docs/manual-usuario/Catedra-Manual-de-Usuario.pdf)** · **[Identidad visual (PDF)](docs/identidad/Catedra-Manual-de-Identidad-Visual.pdf)**

</div>

---

**Cátedra** (antes «Conversor a Moodle XML») es una app de escritorio para Windows y macOS que lleva tus evaluaciones de punta a punta:

- **Convierte** una evaluación que ya tienes escrita (PDF, Word o TXT, también un PDF escaneado) en un archivo **Moodle XML** listo para importar.
- **La crea contigo**: con **Cato**, el robot ayudante, la IA escribe las preguntas desde tu material o desde un tema, y tú las revisas.
- **La arma desde cero** en el editor, o **abre un Moodle XML** que ya tengas para corregirlo.
- **La imprime** en PDF o Word, con su clave, hoja de respuestas aparte o en modo folleto, y saca **varias versiones**.
- **La guarda** en **Mis materias**, ordenada por materia, en tu equipo.

No hace falta saber nada técnico para usarla.

> [!IMPORTANT]
> **Al convertir, Cátedra nunca inventa ni resuelve una respuesta.** Solo usa las que ya trae el documento (la clave o las marcas: color, resaltado, subrayado, ✓, X). Si una pregunta no tiene respuesta, la marca y no deja generar el Moodle XML hasta que la completes.
>
> **Con Cato, la IA sí escribe las preguntas y su clave**, porque se lo pides tú. Por eso todo llega al editor para que lo revises, y lo que Cato no pudo comprobar sale marcado «Revisar» con el motivo. Nada se exporta sin pasar por el editor.

<div align="center">

```mermaid
flowchart TB
    subgraph EMPEZAR["1 · Cuatro formas de empezar"]
        A1["📄 Convertir un documento<br/>PDF · Word · TXT · escaneado"]
        A2["🤖 Crear con Cato<br/>desde tu material o un tema"]
        A3["✏️ Crear desde cero"]
        A4["🗂️ Abrir un Moodle XML"]
    end
    subgraph LECTURA["Lectura en tu equipo"]
        B["🔍 Texto · color · tablas · imágenes<br/>marcas resueltas en código"]
    end
    subgraph IA["IA (Gemini)"]
        C["Ordena la estructura<br/>sin inventar respuestas"]
        C2["Escribe y comprueba<br/>las preguntas de Cato"]
    end
    D["✅ Validación<br/>(la misma del XML)"]
    E["✏️ 2 · Editor: tú decides<br/>«Revisar» con el motivo · página original al lado"]
    subgraph SALIDA["3 · Exportar"]
        G["📦 Moodle XML"]
        H["🖨️ PDF o Word<br/>con su clave"]
        I["🗃️ Varias versiones"]
    end
    J[("📚 Mis materias<br/>en tu equipo")]

    A1 --> B --> C --> D
    A2 --> C2 --> D
    A3 --> E
    A4 -->|"sin IA"| D
    D --> E
    E --> G
    E --> H
    E --> I
    E <-->|"guardar · reabrir"| J

    classDef entrada fill:#e3f2fd,stroke:#1976d2,color:#0d47a1
    classDef ia fill:#f3e5f5,stroke:#8e75b2,color:#4a148c
    classDef codigo fill:#fff3e0,stroke:#f57c00,color:#e65100
    classDef revision fill:#e8f5e9,stroke:#388e3c,color:#1b5e20
    classDef salida fill:#fff8e1,stroke:#f9a825,color:#7a4a00
    class A1,A2,A3,A4 entrada
    class C,C2 ia
    class B,D codigo
    class E revision
    class G,H,I,J salida
```

<sub>La IA solo ordena el documento al convertir, escribe las preguntas de Cato y da las ayudas que tú pides en el editor. Las marcas de respuesta, la validación, el Moodle XML, el PDF, el Word y las versiones los hace código propio.</sub>

</div>

---

## ✨ Qué puedes hacer

### 🚪 Empezar

La primera pantalla ofrece tres caminos, y en el editor está el cuarto:

| Camino | Qué hace | ¿Usa IA? |
|---|---|:---:|
| **Convertir un documento** | Lee tu evaluación (PDF, Word o TXT) y la pasa al editor | Sí |
| **Crear desde cero** | Abre el editor vacío; las preguntas llegan en blanco y el puntaje se reparte solo hasta que lo toques | No |
| **Editar un Moodle XML** | Abre un XML de Cátedra o de tu banco de preguntas para corregirlo y volver a generarlo | No |
| **Crear con Cato** | En el editor, junto a los tipos de pregunta (o **Agregar con Cato** si ya hay preguntas) | Sí |

También puedes soltar un archivo sobre la primera pantalla, y si dejaste una evaluación a medias, ahí mismo la retomas.

### 📄 Convertir un documento

- **Ocho tipos de pregunta de Moodle:** selección múltiple (también con varias correctas), verdadero o falso, emparejamiento, completar (sus huecos son **espacios**: el estudiante elige de una lista o escribe la respuesta), respuesta corta, numérica, desarrollo y ordenar (necesita Moodle 4.4 o posterior).
- **Las marcas se leen, no se adivinan:** color, resaltado, subrayado, negrita, ✓, X, asterisco, «(correcta)», la V/F escrita, las letras o códigos («ABC») del emparejamiento y cuadros con X se resuelven **en código** ([`backend/mark_resolver.py`](backend/mark_resolver.py)), igual que la clave escrita en el documento —tabla o apartado al final, «Respuesta: b» debajo— ([`backend/clave_documento.py`](backend/clave_documento.py)); la IA solo dice qué es enunciado y qué es opción. Un docente que subraya en una pregunta y resalta en otra queda cubierto. Una evaluación sin resolver llega al editor con sus preguntas incompletas, sin respuestas inventadas, y los logos del encabezado no se tratan como imágenes.
- **Word (.docx):** se leen sus marcas, tablas, numeración automática y ecuaciones (pasan a LaTeX) ([`backend/extractor_docx.py`](backend/extractor_docx.py)).
- **Lo que entrega el chat de una IA:** Word, PDF o texto con su Markdown a la vista («##», «**», tablas con «|»), numeración que vuelve a empezar en cada parte, «Completar» con rayas o letras y la clave al final en tablas, listas o rangos ([`backend/markdown_pegado.py`](backend/markdown_pegado.py), [`backend/completar_documento.py`](backend/completar_documento.py)).
- **Páginas a dos o tres columnas**, giradas o con letras que el PDF no sabe decir, casillas (☑, ☒), óvalos alrededor de la letra, notas al pie y TXT en codificaciones antiguas ([`backend/columnas_pdf.py`](backend/columnas_pdf.py), [`backend/extractor.py`](backend/extractor.py)).
- **Lo que devuelve la IA se compara con el documento** ([`backend/cotejo.py`](backend/cotejo.py)): opciones que faltan, palabras o números cambiados y preguntas que no volvieron. Y si contestó algo que el documento no marca, esa respuesta se quita.
- **PDF escaneados:** «Leer el PDF con IA» lee las páginas como imagen (hasta 15). Como el código no puede comprobar ninguna marca, cada respuesta sale en «Revisar» para compararla con el original.
- **Imágenes en su pregunta:** la imagen de cada pregunta se asigna en código y va dentro del Moodle XML; las preguntas encadenadas sobre la misma imagen la reciben las dos ([`backend/imagenes.py`](backend/imagenes.py)). En el editor se elige su tamaño, su posición y si va antes o después del enunciado; ninguna pasa de 600 × 450 px si no se pide, que es lo que cabe en una pregunta de Moodle ([`backend/medidas_imagen.py`](backend/medidas_imagen.py)).
- **Enunciado compartido** («Lea el caso y responda las preguntas 1 a 5»): se reconoce al convertir y también se crea o corrige en el editor. En Moodle va dentro de cada pregunta del grupo; en el papel, una sola vez.
- **Fidelidad al documento:** cada enunciado y opción se compara con el texto del documento. Si la IA cambió palabras («in Python» donde dice «en Python»), la pregunta sale en «Revisar» con esas palabras ([`backend/fidelidad.py`](backend/fidelidad.py)).
- **Solo evaluaciones:** un libro, un manual o una presentación no se convierten. Los documentos largos con muy pocas preguntas (o con ISBN) se detienen antes de usar la IA y se le pregunta al docente ([`backend/material.py`](backend/material.py)).

### 🤖 Crear con Cato

Cuatro pasos y la IA escribe la evaluación ([`backend/cato_plan.py`](backend/cato_plan.py), [`backend/cato_crear.py`](backend/cato_crear.py), [`frontend/js/ui/catedra-ia.js`](frontend/js/ui/catedra-ia.js)):

1. **Material:** qué evaluación es y hasta 5 archivos (PDF, Word, PowerPoint o TXT), un texto pegado o solo el tema. Se lee en tu equipo, vive solo en memoria y no se guarda. De un PowerPoint se lee también el texto de sus diagramas SmartArt y los datos de sus gráficos. Si el material trae imágenes, esquemas o diagramas, Cato avisa cuáles no leyó y ofrece **Leer también las imágenes y los diagramas** (hasta 20 por evaluación; esas imágenes se envían a Google y lo que salga de ellas queda en «Revisar») ([`backend/material_figuras.py`](backend/material_figuras.py)).
2. **Temas:** los que Cato encontró en el material, cada uno con «No entra», «Normal» o «Más peso», y los que agregues.
3. **Cómo la quieres:** cuántas (hasta 75) y de qué tipos, exigencia, enfoque (teoría, problemas, casos de estudio, opinión razonada) y si llevan **tablas, fórmulas o código**. Todo viene elegido; duración, retroalimentación y forma de cada tipo están en «Ajustar detalles». En **Tu toque** escribes cómo te gusta preguntar: Cato dice cómo entendió cada idea, a qué preguntas se aplica y, si no la cumplió en alguna, la marca en «Revisar».
4. **Propuesta:** una línea por pregunta (tipo, tema, idea) antes de escribir nada. Pide otra idea, hazla más exigente o más sencilla, o quítala.

**Como la última vez** repite lo elegido la última vez en esa materia y va directo a la propuesta.

El reparto de tipos, niveles, temas y recursos lo decide el código; la IA pone las ideas y los datos. Las tablas, las fórmulas y el código llegan en campos propios y Cátedra arma el formato: así salen iguales en el editor, en Moodle, en PDF y en Word.

**Lo que Cato comprueba antes de entregarte las preguntas:**

- Que lo que se pregunta salga **de tu material**: vale con una frase que lo respalde o, en un caso práctico, con que el concepto que se aplica esté en él (el caso es nuevo y no puede estar). Solo si no está sale «Pide algo que no encontré en tu material».
- **Cada respuesta se confirma antes de marcarla** ([`backend/cato_comprobar.py`](backend/cato_comprobar.py)): la IA resuelve la pregunta aparte, sin ver las opciones ni la clave; otra llamada la compara con la clave, y otra busca un motivo para reclamarla. Si no se confirma, Cato la escribe de nuevo o la cambia por otra del mismo tema y tipo; si tampoco, **llega sin respuesta marcada**, «Incompleta» y con el motivo.
- **Otra lectura** contesta con las opciones a la vista. Si una opción incorrecta **también se puede defender**, la pregunta sale en «Revisar» con el motivo.
- **Opciones sin pistas:** la correcta se reparte entre las letras y se reescriben las incorrectas cuando el largo, un «solo» o un «nunca», o las palabras del enunciado delatan la correcta.
- **Resultados:** las cuentas de los problemas y lo que hace un código en Python o en pseudocódigo los calcula Cátedra ([`backend/calculo_seguro.py`](backend/calculo_seguro.py), [`backend/traza_codigo.py`](backend/traza_codigo.py), [`backend/pseudocodigo.py`](backend/pseudocodigo.py)), tal como está escrito; ese resultado manda sobre lo que diga la IA.
- **Nivel:** si una pregunta quedó más fácil de lo que pedía el plan, Cato intenta hacerla más exigente; la nueva solo se queda si otra comprobación la confirma. Si no lo logra, queda como estaba y tú decides.
- **Forma:** sin correcta, dos correctas, opciones repetidas, espacios que no cuadran, parejas repetidas o una numérica que no es un número se marcan.
- **Tildes** que falten (solo se acepta si el texto queda idéntico salvo tildes y eñes) y **fórmulas** escritas como texto («x^2 - 4») pasadas a LaTeX para que se vean bien en el editor, en Moodle y en el papel.
- Las de **desarrollo** traen una rúbrica que va a Moodle como «Información para el calificador».

Si la evaluación **ya tiene preguntas**, Cato se las **agrega**: la duración es la de toda la evaluación y recomienda **Lo que le falta**, sin repetir lo que ya pregunta. Con un material largo, Cato lo guarda unos minutos en el caché de Gemini (más rápido y barato) y lo borra al terminar.

### ✏️ Revisar en el editor

- **Mapa de la evaluación** siempre a la vista: las preguntas **incompletas en rojo** y las que conviene mirar en ámbar. *Generar XML* no avanza mientras haya incompletas.
- **Una sola marca, «Revisar»,** con el motivo escrito (respuesta deducida por la IA, lectura dudosa, palabras que no están en el documento, lo que Cato no pudo comprobar…). Lo incompleto, en rojo. No hay más etiquetas.
- **La página original al lado:** el chip «Pág. N» abre el recorte de la página donde está la pregunta, con zoom y paso a la anterior o siguiente; en la página completa lo que no es de la pregunta sale atenuado y la vista baja sola hasta ella. Con un **Word (.docx)**, que no tiene páginas fijas, el botón «Ver original» muestra los párrafos, tablas e imágenes de la pregunta con sus colores y resaltados, y «Con lo de alrededor» suma los de antes y después ([`backend/origen_docx.py`](backend/origen_docx.py)); si el enunciado no se encuentra en el documento no hay botón, Cátedra no adivina. El original vive **solo en memoria** mientras Cátedra está abierta ([`backend/originales.py`](backend/originales.py)).
- **Ayudas con IA, siempre a tu elección:** «Sugerir respuesta» en todos los tipos, junto a «Mejorar redacción» (propone la respuesta completa —todas las parejas, todos los espacios— o, en desarrollo, la respuesta esperada para quien califica; el código la valida contra la pregunta y nada cambia hasta que la aceptas), «Mejorar redacción» (se rechaza si cambian números, fórmulas o código) y «Escribir con IA» la retroalimentación. Nada se aplica sin que lo aceptes ([`backend/ayuda_ia.py`](backend/ayuda_ia.py)).
- **Ayuda de Cato para toda la evaluación:** «Revisar la clave» (Cato contesta selección múltiple, V/F, respuesta corta y numéricas sin ver tu clave; lo que no coincide, lo ambiguo y otra opción defendible quedan en «Revisar» hasta que cambies esa pregunta) y «Escribir la retroalimentación» de las que no la tienen, una propuesta en cada pregunta. En cada pregunta: «Mejorar opciones incorrectas» (más creíbles y del largo de la correcta) y **«Más con Cato»**: «Dame otra» (una pregunta nueva del mismo tema, con una tabla, más exigente, más corta…), «Agregar formato» (tabla, fórmula o código, sin cambiar palabras ni números: lo comprueba el código) y «Reescribir en otro tipo», con la pregunta nueva a la vista antes de reemplazar nada ([`backend/revision_ia.py`](backend/revision_ia.py), [`backend/cato_editor.py`](backend/cato_editor.py)).
- **Tiempo y exigencia** en la pantalla final: el tiempo para contestar según el tipo de cada pregunta y, si lo pides, cuántas piden recordar, aplicar o analizar (lo clasifica Cato; es una orientación).
- **Avisos de calidad sin IA:** preguntas repetidas, opciones iguales y opciones que dependen del orden («Todas las anteriores», «A y B»), que no se mezclan en Moodle ni en el papel ([`frontend/js/editor/calidad.js`](frontend/js/editor/calidad.js)).
- **Mover preguntas:** subir, bajar y duplicar preguntas; un grupo con enunciado compartido se mueve entero. Selección múltiple con 2 a 10 opciones; emparejamiento con opciones de más.
- **Puntos:** por pregunta, en partes iguales o según el tipo (cuánto vale cada pregunta de cada tipo; el total es la suma). Se escriben con coma o punto, y «Completar» lleva puntos enteros porque Moodle suma los de sus espacios.
- **Editor de texto completo**, con una barra por pestañas como la de un programa de oficina: negrita, cursiva, subrayado, tachado, superíndice y subíndice, código (en la frase o en bloque, con letra de programación), listas y **tablas** (filas y columnas, encabezado, ancho al contenido, a la ventana o fijo, bordes y alineación). Todo sale igual en Moodle XML, PDF y Word ([`backend/texto_rico.py`](backend/texto_rico.py)).
- **Fórmulas** con plantillas y editor visual (MathLive) o en LaTeX entre `\(` y `\)`, dibujadas en el propio texto; en Moodle las dibuja MathJax. Paleta de símbolos.
- **Buscar y reemplazar** en toda la evaluación, sin perder el formato y con *Deshacer*.
- **Al convertir**, el código, las tablas y el énfasis de parte de una frase se conservan desde el documento, por código y sin IA; nunca en las opciones ([`backend/formato_documento.py`](backend/formato_documento.py)).
- **Nada se pierde:** el editor se guarda solo como borrador, con *Deshacer* al borrar una pregunta o repartir puntos, y pregunta antes de reemplazar una evaluación a medias.
- **Atajos:** <kbd>J</kbd>/<kbd>K</kbd> siguiente/anterior, <kbd>I</kbd> siguiente incompleta, <kbd>R</kbd> siguiente para revisar, <kbd>?</kbd> abre la Guía. Se pueden apagar en la Guía → «Editor».

### 📦 Moodle XML

- Un archivo **Moodle XML Question Format** listo para *Banco de preguntas → Importar*, con imágenes incrustadas, fórmulas, retroalimentación y la rúbrica de las de desarrollo ([`backend/xml_builder.py`](backend/xml_builder.py)).
- **Probado en un Moodle real** (Cátedra 3.3, 28 de noviembre de 2026): las 25 preguntas de prueba se importaron como se esperaba, incluidas las fracciones de varias correctas, los escapes de «Completar» y la respuesta corta con apóstrofo. Lo aprendido está en [`tests/conformidad_moodle/LEEME.md`](tests/conformidad_moodle/LEEME.md).
- **Lo que importa a Moodle es solo el Moodle XML.** El PDF y el Word son documentos de apoyo para el papel: salen de las mismas preguntas y la misma clave, así que no pueden contradecirlo.

### 🖨️ Imprimir en PDF o Word

La pantalla **Exportar** tiene cinco pestañas (*Evaluación*, *Respuestas*, *Encabezado*, *Diseño* y *Preguntas*) y vista previa de la página, con la hoja de preguntas, la de respuestas y la clave por separado y el número de página escribible para saltar:

- **Un documento cada vez:** la evaluación (o la hoja de preguntas), la hoja de respuestas o la clave. En PDF, normal o en **modo folleto** (dos páginas por cara, para imprimir a doble cara y doblar) ([`backend/plegado.py`](backend/plegado.py)).
- **PDF, Word editable o los dos en un ZIP.** Los dos salen del mismo plan ([`backend/plan_impreso.py`](backend/plan_impreso.py)), que decide una sola vez el orden, las letras impresas, la clave y las medidas; [`exportar_pdf.py`](backend/exportar_pdf.py) y [`exportar_docx.py`](backend/exportar_docx.py) solo lo dibujan.
- **Calificar con el celular:** al elegir en la pestaña «Respuestas» la hoja que califica el celular, la hoja sale con el diseño de siempre (encabezado, logos, partes) más marcas en las esquinas y los costados y una tira de código ([`backend/omr.py`](backend/omr.py)) que la cámara del teléfono lee; al dibujarla se mide dónde cayó cada burbuja y esas posiciones viajan en el enlace. Un código QR abre la aplicación de calificar ([`docs/corregir/`](docs/corregir/), página estática en el sitio) con las claves en el `#` de la dirección; la visión por computador (marcas → homografía → burbujas) corre en el teléfono, sin enviar fotos ni claves a ningún servidor. Califica con la cámara las preguntas de marcar; lo escrito a mano lo anota el docente. El lector tolera una burbuja rellena a medias, una X o un chulo (y los señala para revisar), y en el teléfono se puede corregir cada respuesta, anular una pregunta o aceptar otra respuesta, leer varias fotos o un PDF de escáner de una vez y hacer una copia de seguridad. Las burbujas se acomodan solas en las columnas que caben, para gastar menos hojas, y la clave sale como la misma hoja rellena, con sus marcas, así que se puede escanear para comprobarla. La página es un asistente que se puede instalar como aplicación (con modo claro y oscuro): lee ella misma el código QR, guarda las evaluaciones para retomarlas y usa el lector de códigos del navegador o, donde no lo hay, [jsQR](docs/corregir/vendor/) (Apache-2.0).
- **Calificar por cédula o número de estudiante:** con la lista oficial de cada grupo ([`backend/listas.py`](backend/listas.py)) y la cuadrícula de cédula de la hoja (su encabezado lleva solo nombre y grupo; la fecha va en el pie), el teléfono propone de quién es cada hoja, el docente confirma y aprueba la nota, y descarga PDF, Excel o el CSV para el libro de calificaciones de Moodle. El reporte por correo es opcional ([`docs/api/`](docs/api/), función en Vercel).
- **Opciones y parejas mezcladas** (la clave usa las letras impresas), partes por tipo con su nombre e indicación, partes en hoja nueva, cuadro de puntos, recuadro para el procedimiento y recuadro en blanco para las de desarrollo.
- **Encabezado:** institución, logos, docente, materia, grupo y fecha, guardados como **perfiles de encabezado**; tipo y tamaño de letra, papel y márgenes.
- **Puntos enteros** en el papel (el Moodle XML no cambia): la evaluación usa su propia copia de los puntos en enteros, con el mismo total.
- **Fórmulas:** las sencillas se escriben como texto (x², ½, √); las que no caben en una línea (matrices, integrales, fracciones compuestas) se dibujan sin red ni TeX ([`backend/formulas.py`](backend/formulas.py)).
- **Imágenes** pequeñas, medianas, grandes o de margen a margen, a la izquierda, al centro o a la derecha.

### 🗃️ Varias versiones

Una evaluación grande hace de **banco** para el papel (en Moodle el sorteo lo hace Moodle). Pides cuántas versiones y cuántas preguntas lleva cada una, al azar o por tipo; si alcanzan, ninguna se repite. Cada versión tiene su vista previa y su suma de puntos, y se descarga un **ZIP con un PDF o Word por versión**, cada uno rotulado «VERSIÓN A», «VERSIÓN B»… ([`backend/versiones.py`](backend/versiones.py)). Lo sorteado **se recuerda** en el equipo (por lo que se imprime: enunciados y opciones): al volver a Exportar la misma evaluación salen las mismas versiones, así que puedes sacar de nuevo el código QR del teléfono de las hojas ya impresas. Si cambias, agregas o quitas preguntas, se sortea de nuevo.

### 📚 Mis materias y Mi perfil

- **Mis materias** guarda tus evaluaciones por materia, en tu equipo: reabrir en el editor, descargar el Moodle XML, exportar al papel, mover, buscar y borrar. Cada materia guarda además las listas de sus grupos (cédula, nombre y correo), y se borran al terminar el semestre. Cada materia puede traer su perfil de encabezado, docente y grupo. Al llenarse (300 evaluaciones o 400 MB) se borran primero las que no tienen materia ([`backend/rutas_materias.py`](backend/rutas_materias.py)).
- **Mi perfil:** cómo sales en el encabezado y tus perfiles de encabezado, con uno **predeterminado**. Al exportar, la materia manda sobre tu perfil predeterminado y este sobre lo último que escribiste ([`backend/rutas_perfil.py`](backend/rutas_perfil.py)).

### 🧭 Ayuda dentro de Cátedra

- **Cato**, el robot 3D de la esquina, ofrece el **recorrido guiado** de la pantalla en que estás y resalta sus partes paso a paso ([three.js](https://threejs.org) y [driver.js](https://driverjs.com), MIT, incluidos en Cátedra; sin WebGL queda un ícono).
- **Guía** con todo lo que hace Cátedra, el formato de un TXT y cómo usar otra IA para preparar el documento.
- **Acerca de:** versión con «Buscar actualizaciones», **Clave de Gemini** (con el **consumo de la IA**: gráfica y detalle de cada uso), **Privacidad y datos**, y **Legal y ayuda** (avisos de terceros con sus licencias).
- **Accesible:** foco atrapado en las ventanas, contraste AA, anuncios para lector de pantalla, «reducir movimiento», modo claro y oscuro.

---

## 🔐 Privacidad y clave de Gemini

- **Tu documento se procesa en tu equipo.** A Google solo va lo necesario para que la IA trabaje: el texto extraído y, cuando hace falta, la imagen de algunas páginas (código en una captura, marcas dentro de una imagen, un PDF escaneado), o el material que le das a Cato. Aparte de eso, solo sale lo que tú pidas: si envías las notas a tu correo desde el teléfono, pasan por la función de Vercel y por Gmail (la función no las guarda; queda una copia en la cuenta que envía).
- **La clave de Gemini es tuya.** Cátedra no trae ninguna clave dentro. La primera vez que algo usa la IA, una ventana explica cómo obtenerla gratis en [Google AI Studio](https://aistudio.google.com/apikey), la comprueba con Google y la guarda **cifrada** en tu equipo; la acción sigue sola. Crear desde cero y editar un Moodle XML no la necesitan.
- **Clave gratuita:** según los términos de la API de Gemini, con el plan gratuito Google puede usar lo que se le envía para mejorar sus productos y personas de Google pueden revisarlo; con el plan de pago (facturación activada) no. Si tus evaluaciones o tu material son confidenciales, activa la facturación. Cátedra lo avisa al pedir la clave, en la Guía y en «Acerca de».
- **Costo aproximado con el plan de pago:** cerca de 1 centavo de dólar por evaluación convertida y de 2 a 8 centavos por evaluación creada con Cato. En *Acerca de → Clave de Gemini* se ve lo consumido en cada uso, con sus tokens y su costo aproximado a los precios publicados (no es la factura de Google ni muestra el saldo).

---

## 🚀 Descargar e instalar

Los instaladores están en [**la página de descargas**](https://catedra-edu.vercel.app/landing%20page/descargar.html), donde también puedes elegir una versión anterior, y en [GitHub](https://github.com/CesarUTP/TRANSFORMADOR-PDF-A-MOODLE/releases/latest):

- **macOS:** `Catedra.dmg`. Ábrelo y arrastra **Cátedra** a Aplicaciones. Está compilado para **Macs con chip Apple** (M1 o posterior); no funciona en un Mac con procesador Intel.
- **Windows:** `Catedra_Setup.exe`, con acceso directo y desinstalador.

Cada versión publica la huella SHA-256 de sus instaladores (en la página de descargas, en las notas y en `SHA256SUMS.txt`). Para comprobar la descarga: `shasum -a 256 Catedra.dmg` en macOS o `certutil -hashfile Catedra_Setup.exe SHA256` en Windows. Si no coincide, no la instales.

Cátedra avisa sola cuando hay una versión nueva (*Acerca de → Buscar actualizaciones*). Si vienes del **Conversor a Moodle XML**, tus evaluaciones, materias, perfil y clave se conservan.

<details>
<summary><b>Desde el código, sin instalador</b></summary>

<br>

1. Descarga o clona el proyecto.
2. Doble clic en `iniciar.command` (macOS) o `iniciar.bat` (Windows). La primera vez instala todo solo (unos minutos); después abre directo.
3. Para compilar tu propio instalador: [`packaging/windows/LEEME.txt`](packaging/windows/LEEME.txt) (Setup.exe) o [`packaging/macos/LEEME.txt`](packaging/macos/LEEME.txt) (.dmg). Un `.exe` solo se compila en Windows.

</details>

---

## 📊 Qué tan bien funciona

**Convertir.** Set de regresión de **18 documentos** (13 sintéticos con la respuesta exacta conocida y 5 evaluaciones reales), cada uno procesado 3 veces:

<div align="center">

| | Base | Texto + marcas | JSON + marcas | **Configuración actual** |
|:---|:---:|:---:|:---:|:---:|
| 🧪 **Sintéticos** (271 preguntas) | 87 % | 98 % | 99–100 % | **✅ 100 %** |
| 📄 **Reales** (153 preguntas) | 96 % | 95 % | 96 % | **✅ 96 %** |
| 🎲 Varianza entre corridas | sí | no | no | **no** |

</div>

**Exactitud** = preguntas que llegan al editor con el tipo, el enunciado completo **y** la respuesta correctos. Varios sintéticos traen a propósito claves *incorrectas* (Saturno como el planeta más grande) para detectar si el modelo resuelve en vez de transcribir. Detalle en [`tests/eval_results/RESULTADOS.md`](tests/eval_results/RESULTADOS.md).

<details>
<summary><b>🥊 Evaluaciones hechas para romperlo</b></summary>

<br>

**13 sintéticos adversariales** (517 preguntas) atacan cada uno un punto débil: numeración caótica, 10 estilos de rótulo de opción, clave en 3 formatos, marcas ambiguas o mezcladas, dos columnas, marcas de agua, respuestas numéricas en palabras, caracteres que chocan con la sintaxis de Moodle, «Completar» con código, un escaneado degradado y una evaluación casi sin respuestas.

**Resultado: 94 % (487/517), sin inventar ninguna respuesta.** El punto débil es el escaneado degradado (72 %): sin texto que leer, no hay código que compruebe las marcas. Con una IA perfecta ([`tests/xml_fidelity.py`](tests/xml_fidelity.py)), el Moodle XML es **100 % fiel (517/517)**.

</details>

<details>
<summary><b>⏱️ Tiempo y fidelidad</b></summary>

<br>

El trabajo local (abrir el PDF, extraer texto, color y tablas) tarda entre **0,6 y 2,9 s**. El resto es la IA, a unos 350 tokens por segundo: 15 preguntas, ~9 s; 55 preguntas, ~40 s; 150 preguntas, ~57 s. Con el plan gratuito, la saturación del servicio (503) puede sumar hasta 50 s; Cátedra espera y reintenta sola.

La comprobación de fidelidad, medida con Gemini real sobre 7 documentos del repositorio, dio **1 aviso en 231 preguntas, y fue un acierto** («n om» donde el PDF dice «nom»).

</details>

**Crear con Cato.** Medido con Gemini real ([`tests/eval_cato.py`](tests/eval_cato.py)): en 12 evaluaciones entregó las 115 preguntas pedidas, con la tabla, la fórmula o el código en las 20 que los llevaban y las 23 reglas de «Tu toque» cumplidas; el 85 % de las que debían pedir aplicar o más lo piden de verdad (lo clasifica otra lectura de la IA). Unos 3 centavos por evaluación. Las pruebas reproducen sin red esos 12 casos grabados ([`tests/test_cato_grabado.py`](tests/test_cato_grabado.py)).

---

## 🏗️ Arquitectura

```
Backend      FastAPI + Uvicorn en 127.0.0.1; el trabajo pesado, en un threadpool
Streaming    NDJSON (una línea JSON por evento) para el avance en vivo
IA           Gemini por REST + SSE con requests, sin el SDK de Google
Interfaz     Módulos ES que el navegador carga tal cual: sin npm ni compilación
Escritorio   pywebview envuelve el servidor local en una ventana nativa
Instaladores PyInstaller → .exe + Inno Setup (Windows) · .app + .dmg (macOS)
```

<details>
<summary><b>📁 Estructura del proyecto</b></summary>

<br>

```
Cátedra/
├── launcher.py            ← Punto de entrada de escritorio (pantalla de carga + pywebview)
├── iniciar.command / .bat ← Doble clic para abrir desde el código
│
├── backend/               ← Todo módulo va plano aquí (el instalador solo copia backend/*.py)
│   ├── main.py, rutas_*.py          ← La API: convertir, XML, PDF, Cato, historial, materias, perfil, clave…
│   ├── seguridad.py                 ← Token por arranque, Host/Origin y CSP
│   ├── pipeline.py                  ← El flujo completo de una conversión
│   ├── extractor.py, extractor_docx.py ← Texto, marcas, tablas e imágenes de PDF, Word y TXT
│   ├── mark_resolver.py             ← Las respuestas marcadas se deciden en código
│   ├── formatter.py, parser.py, schema_adapter.py ← La salida de la IA → preguntas
│   ├── modelo.py, models.py         ← El modelo tipado de pregunta y los de la API
│   ├── validator.py, xml_builder.py ← Validación y Moodle XML
│   ├── importar_xml.py              ← Moodle XML existente → editor (sin IA)
│   ├── fidelidad.py                 ← ¿Dice la pregunta lo que dice el documento?
│   ├── asistente_ia.py              ← Cato: material, encargo y comprobaciones
│   ├── cato_plan.py, cato_crear.py  ← Cato: temas, propuesta y cómo se escriben las preguntas
│   ├── cato_comprobar.py            ← Cato: confirma cada respuesta antes de marcarla
│   ├── pseudocodigo.py              ← Sigue el pseudocódigo impreso, sin IA
│   ├── cato_editor.py               ← Cato en una pregunta: «Dame otra» y «Agregar formato»
│   ├── calculo_seguro.py, traza_codigo.py ← Comprueban cuentas y código sin ejecutarlo
│   ├── formulas_sueltas.py          ← Fórmulas escritas como texto → LaTeX (solo Cato)
│   ├── ia_gemini.py, ia_proveedor.py, ia_reintentos.py, ia_prompts.py ← La IA: llamadas, reintentos,
│   │                                   cambio de modelo, caché del material y las instrucciones
│   ├── ayuda_ia.py                  ← Sugerir respuesta, mejorar redacción, retroalimentación
│   ├── revision_ia.py               ← Ayuda de Cato: revisar la clave, retroalimentación, opciones, otro tipo, niveles
│   ├── plan_impreso.py              ← QUÉ lleva el papel; exportar_pdf.py y exportar_docx.py lo dibujan
│   ├── latex_texto.py, formulas.py, plegado.py, versiones.py ← Fórmulas, folleto y versiones
│   ├── originales.py, imagenes.py   ← La página original en memoria; imágenes a su pregunta
│   ├── database.py, credenciales.py ← Mis materias (SQLite) y la clave cifrada
│   └── autoprueba.py                ← La app compilada se comprueba sola (CI y publicación)
│
├── frontend/              ← index.html, pruebas.html, css/, fonts/, img/, legal/
│   └── js/                ← app.js (entrada), estado.js, inicio.js, carga.js, borrador.js, biblioteca.js…
│       ├── editor/        ← tarjetas, panel, calidad, procedencia, compartido, orden, imágenes, Completar…
│       └── ui/            ← catedra-ia.js (Cato), exportar-pdf.js, versiones.js, original.js, tour.js,
│                             profe-3d.js (el robot), clave.js, acerca.js…  (*-logica.js: lógica con pruebas)
│
├── tests/                 ← Baterías test_*.py, test_frontend.mjs, grabaciones de Cato y evaluaciones con Gemini
├── scripts/               ← verificar.py, publicar.py, generadores de manuales, servidor de demostración…
├── packaging/             ← comun/preparar.py (qué entra en la app), macos/, windows/ y notas/ (las de cada versión)
├── docs/                  ← Lo que se publica en catedra-edu.vercel.app: página, manual de usuario e identidad
├── assets/                ← Ícono y logo (SVG)
├── samples/               ← Documentos de prueba (golden/ es lo esperado por tests/eval.py)
├── .github/workflows/     ← Lo que GitHub hace solo: pruebas, pantallas, publicar, librerías, auditoría
├── version.json           ← La versión que anuncia «Buscar actualizaciones»
└── requirements-build.in / .lock ← Dependencias fijadas con huellas SHA-256
```

</details>

---

## 👩‍💻 Para desarrolladores

<details open>
<summary><b>Puesta en marcha</b></summary>

<br>

```bash
cd backend
python3 -m venv venv
source venv/bin/activate              # Windows: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install "pywebview==6.2.1"        # solo para la ventana de escritorio
```

Para ver la interfaz con **datos inventados** (sin tocar tus evaluaciones ni tu clave):

```bash
backend/venv/bin/python scripts/servidor_demo_manual.py
```

y abre `http://127.0.0.1:8794/#t=prueba-local`. La app de escritorio: `python launcher.py` desde la raíz.

> [!WARNING]
> Un `uvicorn main:app` suelto usa la base **real** de `data/` del repositorio. Para probar, usa el servidor de demostración o las baterías.

</details>

<details open>
<summary><b>Pruebas: un solo comando antes de subir</b></summary>

<br>

```bash
PYTHONUTF8=1 backend/venv/bin/python scripts/verificar.py
```

Corre todas las baterías `tests/test_*.py`, las pruebas de la interfaz en Node, las versiones, las dependencias y que no haya claves ni datos versionados; termina en «TODO EN VERDE» o muestra cada fallo. `--rapido` tarda segundos; `--tag vX.Y` exige esa versión. Es lo mismo que corre el CI en Linux, macOS y Windows, además de **compilar la app en Windows y macOS y pedirle que se compruebe sola**.

- **Sin red ni Gemini:** todo lo anterior. La IA se simula, y Cato reproduce respuestas reales grabadas (`tests/test_cato_grabado.py`; `--guardar` fija un cambio hecho a propósito).
- **Redes de los refactores:** `tests/test_xml_baseline.py` (el XML de 25 evaluaciones sintéticas no cambia sin querer) y `tests/pdf_regresion.py --guardar DIR` / `--comparar DIR` (234 PDF idénticos píxel a píxel, en la misma máquina).
- **Con Gemini real** (cuestan, correr a propósito): `tests/eval.py` (conversión, varias llamadas por documento) y `tests/eval_cato.py` (~250 llamadas; `--grabar` reemplaza las grabaciones) y `tests/eval_claves.py` (~25: cuántas claves falsas detecta Cato).
- La lógica de la interfaz también se ve en el navegador, en `/static/pruebas.html`.

Cómo se revisa un cambio: [`REVIEW.md`](REVIEW.md).

</details>

<details>
<summary><b>Publicar una versión</b></summary>

<br>

Se publica con un botón, desde el navegador. Aquí no se compila nada: salen los mismos dos instaladores que GitHub creó y probó con ese commit.

1. Subir el número en los tres sitios a la vez (`APP_VERSION` en `backend/config.py`, `MyAppVersion` en `packaging/windows/installer.iss` y `version.json`) y escribir las notas en `packaging/notas/X.Y.md`.
2. Commit y push a `colaboracion`; esperar **«Todo en verde»**. En esa corrida, «Pruebas» crea `Catedra.dmg` y `Catedra_Setup.exe`, instala el de Windows, abre la app que sale de cada uno y los guarda 30 días (*Artifacts*).
3. **Actions → [Publicar una versión](../../actions/workflows/publicar.yml) → Run workflow**, rama `colaboracion`, y escribir el número. Comprueba todo ([`scripts/publicar.py`](scripts/publicar.py)), avanza `main`, crea el tag y el release con los dos instaladores y sus huellas, y vuelve a comprobar lo publicado. Con **«Solo ensayar»** hace las comprobaciones y se detiene antes.

También se puede desde la terminal, con `python scripts/publicar.py` y luego `--publicar`. Los instaladores se pueden compilar a mano: [macOS](packaging/macos/LEEME.txt) y [Windows](packaging/windows/LEEME.txt).

</details>

<details>
<summary><b>Lo que hace GitHub solo</b></summary>

<br>

| Cuándo | Qué hace | Archivo |
|---|---|---|
| Cada subida y pull request | Todas las pruebas en Windows, macOS y Linux; crea y prueba los dos instaladores: «Todo en verde» | `pruebas.yml` |
| Al cambiar la interfaz | Recorre las pantallas en WebKit y Edge, en 8 tamaños de ventana, claro y oscuro, y guarda las capturas (*Artifacts → pantallas-…*, abrir `indice.html`) | `pantallas.yml` |
| Con el botón | Publica una versión | `publicar.yml` |
| Al publicar o editar un release | Comprueba el tag, `main`, los instaladores y sus huellas | `publicacion.yml` |
| Cada lunes | Busca vulnerabilidades conocidas en las librerías | `auditoria.yml` |
| El día 1 de cada mes | Busca versiones nuevas de las librerías, corre todas las pruebas con ellas y abre un aviso con el resultado y el enlace para aceptarlas; las acciones de GitHub llegan como pull request | `librerias.yml`, `dependabot.yml` |
| Al subir código | Bloquea la subida si trae una clave que reconoce, y no deja avanzar `main` sin «Todo en verde» | Ajustes del repositorio |

</details>

<details>
<summary><b>Notas sobre la interfaz</b></summary>

<br>

Sin framework y sin `npm`: **módulos ES** que el navegador carga directamente. El estado compartido vive en [`js/estado.js`](frontend/js/estado.js), que avisa con `notificar()`; las vistas derivadas se suscriben en `app.js`. La lógica que no toca el DOM va en archivos `*-logica.js` con pruebas. Por la CSP no hay `onclick` en línea: los botones llevan `data-accion` y se registran en `ACCIONES` de `app.js`.

</details>

---

## 📄 Formato de un TXT

Cátedra entiende documentos en cualquier formato razonable (numeración con `1.` o `1)`, respuestas con ✓, claves compactas…). Si escribes un TXT a mano, o le pides a otra IA que prepare uno (la Guía trae unas instrucciones para convertir y otras para crear), este es el formato. Un TXT que lo sigue al pie de la letra (preguntas numeradas 1, 2, 3… y una fila de RESPUESTAS por pregunta) se convierte al instante, sin usar la IA; ante la menor duda se usa la IA como siempre:

```text
Pregunta 1:
¿Cuál es la definición de interfaz de usuario?
A. El espacio de contacto entre usuario y sistema
B. Un componente de software únicamente
C. Un protocolo de red
D. Una base de datos relacional

Pregunta 2:
Enunciado con un espacio así: [A: opción_correcta / opción2 / opción3]

RESPUESTAS
Nº  Tipo         Respuesta correcta
1   multichoice  El espacio de contacto entre usuario y sistema
2   cloze        A. opción_correcta
```

| Tipo | En RESPUESTAS |
|------|---------------|
| Selección múltiple (`multichoice`) | El texto de la opción correcta. Varias: sepáralas con `" \| "` |
| Verdadero o falso (`truefalse`) | `Verdadero` o `Falso` |
| Emparejamiento (`matching`) | Parejas `número-letra`: `1-a; 2-b; 3-c` |
| Completar (`cloze`) | Un espacio: `A. correcta` · varios: `A. resp_A; B. resp_B` · varias correctas en un espacio: `A. op1 \| op3` |
| Ordenar (`ordenar`) | Las letras de los elementos, del primero al último: `b; d; a; c`. En la pregunta van bajo `Elementos:`, uno por renglón (`a. …`) |
| Respuesta corta, numérica y desarrollo (`shortanswer`, `numerical`, `ensayo`) | La respuesta; el desarrollo no lleva |

Los espacios de «Completar» usan corchetes con letras correlativas: `[A: op1 / op2] … [B: op1 / op2]`; la correcta se reconoce por su texto, no por su posición. Con una sola, `[A: respuesta]`, el estudiante la escribe.

> [!CAUTION]
> Si una pregunta no trae su respuesta, queda como `SIN_RESPUESTA` y **no se genera el Moodle XML** hasta que la completes: así no llega a Moodle una clave inventada.

---

## 🔌 La API local

La interfaz habla con el servidor local por estas rutas (todas las `/api/` piden la cabecera `X-Conversor-Token`):

| Método | Ruta | Qué hace |
|:---|:---|:---|
| `GET` | `/api/salud` | Responde firmado con el token (el launcher comprueba que habla con Cátedra) |
| `POST` | `/api/check_special_cases` | Antes de convertir: imágenes incrustadas, material de estudio |
| `POST` | `/api/parse` · `/api/parse_stream` | Convierte un PDF, Word o TXT (con avance en NDJSON) |
| `POST` | `/api/normalize_with_ai` · `…_stream` | Lee un PDF escaneado como imagen |
| `POST` | `/api/importar_xml` | Abre un Moodle XML existente (sin IA) |
| `POST` | `/api/generate_xml` | Genera el Moodle XML final |
| `POST` | `/api/exportar_examen` | PDF, Word o los dos en un ZIP (`datos.formato`) |
| `POST` | `/api/exportar_pdf` · `/api/vista_previa_pdf` | El PDF, o una página como PNG |
| `POST` | `/api/exportar_versiones` | ZIP con un PDF o Word por versión |
| `POST` | `/api/asistente/material` | Cato: lee un archivo del docente y lo guarda solo en memoria |
| `POST` | `/api/asistente/temas` · `…/toque` · `…/propuesta` · `…/otra_idea` · `…/crear` | Cato: los cuatro pasos y la creación (avance en NDJSON) |
| `POST` | `/api/sugerir_respuesta` · `/api/mejorar_enunciado` · `/api/retroalimentacion` | Ayudas con IA de una pregunta |
| `POST` | `/api/otra_pregunta` · `/api/agregar_formato` · `/api/cambiar_tipo` · `/api/mejorar_opciones` | «Más con Cato» y las opciones incorrectas |
| `GET` | `/api/original/{id}/pagina/{n}` | La página (o el recorte) del PDF de esta sesión |
| `GET` `PATCH` `DELETE` `POST` | `/api/history…` | Mis materias: listar, reabrir, descargar, mover, borrar y espacio usado |
| `GET` `POST` `PATCH` `DELETE` | `/api/materias…` | Crear, cambiar y borrar materias (sus evaluaciones pasan a «sin materia») |
| `GET` `PUT` `DELETE` `POST` | `/api/perfiles_pdf…` · `/api/yo` | Perfiles de encabezado y tus datos |
| `GET` `POST` `DELETE` | `/api/api-key` | La clave de Gemini (nunca se devuelve completa) |
| `GET` | `/api/acerca` · `/api/actualizacion` | Versión, rutas de datos y si hay una versión nueva |

Los `_stream` devuelven una línea JSON por evento: `{"type": "stage" | "progress" | "result" | "error", …}`.

<details>
<summary><b>🛡️ Seguridad del servidor local</b></summary>

<br>

El servidor escucha solo en `127.0.0.1`, pero cualquier página web o programa del equipo puede enviarle peticiones. Por eso ([`backend/seguridad.py`](backend/seguridad.py), [`launcher.py`](launcher.py)):

- **Token por arranque** en la cabecera `X-Conversor-Token`. El launcher abre la ventana en `…/#t=TOKEN`; el fragmento `#` nunca viaja al servidor.
- **Sin CORS, con Host y Origin fijos** (corta el *DNS rebinding*), **puerto aleatorio** reservado antes de arrancar y comprobación con `/api/salud`.
- **Puente nativo mínimo:** el JavaScript solo puede guardar un archivo y abrir páginas de una lista permitida.
- **CSP:** sin scripts en línea ni de otros servidores; todo (Lucide, three.js, driver.js, KaTeX y las fuentes) va dentro de Cátedra. Sin `/docs` ni `/openapi.json`.
- **Límites:** 40 MB por petición, 150 páginas por PDF, 12 MP por página dibujada, 75 preguntas por evaluación de Cato y 2 conversiones a la vez.
- **Dependencias con versión exacta y huella SHA-256** (`requirements-build.lock`, instaladas con `--require-hashes`) y `pip-audit` cada semana.
- **El instalador no lleva datos:** [`packaging/comun/preparar.py`](packaging/comun/preparar.py) se niega a incluir un `.env`, `clave.dat`, una base de datos o un registro.
- **Registros con tope:** `errores.log` y `launcher_error.log` rotan al pasar 1 MB.

</details>

---

## 🤖 Cómo usa la IA

Cátedra usa **Gemini 3.1 Flash-Lite** por su API REST.

- **Al convertir**, la IA ordena la *estructura* (qué es enunciado, qué es opción, qué tipo de pregunta), con un esquema JSON. El texto que recibe lleva las marcas anotadas (`⟦rojo⟧…⟦/rojo⟧`, `⟦subrayado⟧…`) y las tablas con su forma, y el código decide cuáles son las respuestas: una marca solo cuenta si funciona como sistema de respuestas (algunas opciones marcadas, en al menos 2 preguntas y el 30 % de las ubicadas), así la negrita de un título no reemplaza la clave. Si el documento no es una evaluación, se rechaza sin generar nada.
- **Con Cato**, la IA escribe la evaluación en varias llamadas (temas, propuesta, crear por partes y comprobar), siempre con tu material como instrucción del sistema y la tarea al final.
- **Si Google retira el modelo** (responde 404), Cátedra pasa sola a **Gemini 3.5 Flash-Lite** y repite la petición. Así las versiones instaladas siguen funcionando cuando Google retire 3.1 (anunciado desde el 7 de mayo de 2027).

| Situación | Qué hace Cátedra |
|---|---|
| 🔌 La API no responde | 3 reintentos; una llamada colgada se corta (180 s en texto, 300 s en JSON) |
| ⏳ Límite por minuto (429) | Espera lo que indica Google y reintenta |
| 🔥 Modelo saturado (503) | Espera creciente (5, 10, 20, 30 s) y la pantalla dice «reintentando en N s» |
| ✂️ La respuesta llega cortada | Se detecta y se reintenta |
| 🛑 Cuota diaria agotada | Lo dice de inmediato, sin reintentar |
| 🚫 Google rechaza la clave | Lo dice y explica dónde pegar una nueva (*Acerca de → Clave de Gemini*) |

<details>
<summary><b>Variables de entorno (desarrollo)</b></summary>

<br>

| Variable | Por defecto | Qué hace |
|---|:---:|---|
| `GEMINI_API_KEY` | — | Solo para desarrollo; la clave guardada en Cátedra tiene prioridad. Ver [`.env.example`](.env.example) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | El modelo (para comparar con `tests/eval.py` sin tocar el código) |
| `GEMINI_MODEL_RESPALDO` | `gemini-3.5-flash-lite` | El modelo al que pasa si Google retira el anterior |
| `ENRICH_PDF_TEXT` | `1` | Marcas y tablas anotadas y resueltas en código |
| `NORMALIZER_MODE` | `json` | Conversión: `json` (más fiel) o `text` (más rápido) |
| `NORMALIZER_MODE_AI` | `text` | «Leer el PDF con IA» (escaneados) |

</details>

---

## 📦 Dependencias

Versiones exactas en [`backend/requirements.txt`](backend/requirements.txt) (y todas, con huellas, en `requirements-build.lock`):

```
fastapi 0.162.5      pdfplumber 0.11.10    reportlab 4.2.5      cryptography 51.0.1
starlette 1.7.0      pdfminer.six 20260107 python-docx 1.2.0    requests 2.34.2
uvicorn 0.54.0       pypdfium2 5.15.2      ziamath 0.13         pydantic 2.14.4
python-multipart 0.0.32  lxml 6.2.1        ziafont 0.11         Pillow 13.0.0 (12.3.0 con Python 3.10)
                                           latex2mathml 3.81.1
```

Además, `pywebview` para la ventana de escritorio. La llamada a Gemini va directo contra su API REST con `requests`: el SDK de Google no entregaba la respuesta por partes (sin eso no hay avance en vivo) y sumaba decenas de MB al instalador.

---

## 🛠️ Solución de problemas

<details>
<summary><b>Aparece «Ocurrió un error inesperado»</b></summary>

<br>

La traza completa queda en **`errores.log`** (el mismo mensaje muestra la ruta):

- macOS: `~/Library/Application Support/ConversorMoodleXML/errores.log`
- Windows: `%LOCALAPPDATA%\ConversorMoodleXML\errores.log`
- Desde el código: en la raíz del proyecto.

La carpeta conserva el nombre de antes de Cátedra para no perder los datos de nadie.

</details>

<details>
<summary><b>Windows se queda en la pantalla de carga</b></summary>

<br>

Revisa **`launcher_error.log`**, junto al `.exe`, en la carpeta donde se instaló. La causa más común es un módulo que PyInstaller no incluyó: hay que declararlo con `--hidden-import` o `--collect-all` en [`packaging/windows/build.py`](packaging/windows/build.py) (y en el de macOS). El CI compila la app y la hace comprobarse sola para detectarlo antes.

</details>

<details>
<summary><b>La clave de Gemini: pedirla, cambiarla, dónde queda</b></summary>

<br>

Se cambia o se quita en **Acerca de → Clave de Gemini**. Queda cifrada (Fernet: AES + HMAC) con una llave derivada de **ese equipo y ese usuario**, así que copiada a otra computadora no sirve:

- macOS: `~/Library/Application Support/ConversorMoodleXML/clave.dat`
- Windows: `%LOCALAPPDATA%\ConversorMoodleXML\clave.dat`

Si no se puede descifrar (otro equipo, cambio de placa), Cátedra simplemente vuelve a pedirla.

</details>

<details>
<summary><b>Tarda mucho o dice «reintentando»</b></summary>

<br>

El tiempo depende de cuántas preguntas escribe la IA: unos 9 s para 15 preguntas y un minuto para 150. «Reintentando en N s» significa que el servicio de Google está saturado (pasa con el plan gratuito): Cátedra espera y sigue sola. No es un problema del documento.

</details>

---

<div align="center">

### Créditos

Desarrollado por **César González** y **Vicente Urriola**

</div>
