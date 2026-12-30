/**
 * tour-logica.js — los recorridos guiados («Recorrido» de cada pantalla) sin tocar el DOM (se prueba en Node).
 * Cada recorrido es una lista de pasos { el, titulo, texto, lado, si, sin }: `el` es el selector del elemento que se
 * resalta (null: un paso de presentación, en el centro); si varios coinciden, se resalta el primero que se ve. Los
 * pasos cuyo elemento no está en pantalla se saltan (por ejemplo, el de la «Pág. N» cuando el examen no es un PDF).
 * `si` y `sin` son selectores que deben verse (o no) para que el paso salga: sirven cuando el mismo lugar de la
 * pantalla se explica distinto según el caso (convertir un documento o abrir un XML, por ejemplo).
 * Los pasos van en ORDEN DE LECTURA: de arriba abajo y de izquierda a derecha.
 * Los textos son HTML escrito aquí, nunca datos del docente.
 * El recorrido lo dibuja driver.js (js/vendor/driver); ver tour.js.
 */

export const CLAVE_VISTOS = 'conversor.tours';

const MARCO_COMPARTIDO = 'El <b>marco</b> reúne un texto o figura y las preguntas que salen de él. Se pliega y se mueve entero. En papel sale una sola vez; en Moodle va dentro de cada pregunta.';

export const TOURS = {
  inicio: {
    pasos: [
      { el: '#draft-banner', titulo: 'Tienes algo sin terminar', texto: 'Cátedra guarda sola la evaluación que estabas revisando. <b>Seguir editando</b> la retoma y <b>Descartar</b> la borra.', lado: 'bottom' },
      { el: '#inicio-titulo', titulo: 'Tres formas de empezar', texto: 'Todas terminan igual: en el <b>editor</b>, y de ahí salen el <b>XML para Moodle</b>, el PDF o el Word para imprimir y, si quieres, varias versiones.', lado: 'bottom' },
      { el: '#inicio-documento', titulo: 'Convertir un documento', texto: 'Si la evaluación ya está en <b>Word, PDF o TXT</b>: Cátedra la lee y tú revisas las preguntas. Usa IA, así que necesita tu <b>clave de Gemini</b>.', lado: 'bottom' },
      { el: '#inicio-cero', titulo: 'Crear desde cero', texto: 'Abre el editor vacío: eliges el tipo de cada pregunta y la escribes.', lado: 'bottom' },
      { el: '#inicio-xml', titulo: 'Editar un Moodle XML', texto: 'Abre un XML que ya tengas para corregirlo y volver a generarlo.', lado: 'bottom' },
      { el: '.inicio-pie', titulo: 'Dos atajos', texto: 'Puedes <b>arrastrar un archivo</b> a esta pantalla, o reabrir una evaluación que ya guardaste.', lado: 'bottom' },
      { el: '#btn-materias', titulo: 'Mis materias', texto: 'Tu biblioteca: todas tus evaluaciones ordenadas por materia, para reabrirlas, descargarlas o exportarlas en PDF o Word.', lado: 'bottom' },
      { el: '#btn-help', titulo: 'Guía', texto: 'La explicación completa: qué hace Cátedra, los formatos que lee y cómo llevar el XML a Moodle.', lado: 'bottom' },
      { el: '#btn-acerca', titulo: 'Acerca de', texto: 'La versión, tu <b>clave de Gemini</b> y lo que ha consumido la IA, qué pasa con tus datos y los avisos legales.', lado: 'bottom' },
      { el: '#btn-perfil', titulo: 'Mi perfil', texto: 'Guarda tu nombre y los encabezados de tu institución (con logos) una sola vez: saldrán solos en cada PDF o Word.', lado: 'bottom' },
      { el: '#asistente-boton', titulo: 'Soy Cato', texto: 'Tu ayudante. Haz clic en mí en cualquier pantalla para ver su recorrido, las veces que quieras. En el editor también puedo <b>escribir preguntas</b> desde tu material.', lado: 'right' },
    ],
  },
  cargar: {
    pasos: [
      { el: '.stepper', titulo: 'Tres pasos', texto: '<b>Cargas</b> tu archivo, <b>revisas</b> las preguntas y <b>exportas</b>: el XML para Moodle, el PDF o el Word, o varias versiones.', lado: 'bottom' },
      { el: '#btn-volver-inicio', titulo: 'Volver', texto: 'Regresa a la elección de cómo empezar.', lado: 'bottom' },
      { el: '#drop-zone', si: '#points-input', titulo: 'Elige tu documento', texto: 'Arrástralo aquí o haz clic para buscarlo. Sirve un <b>PDF</b>, un <b>Word</b> (.docx) o un <b>TXT</b>.', lado: 'right' },
      { el: '#drop-zone', sin: '#points-input', titulo: 'Elige tu XML', texto: 'Arrástralo aquí o haz clic para buscarlo. Debe ser un <b>Moodle XML</b>.', lado: 'right' },
      { el: '#category-input', titulo: 'Categoría de Moodle', texto: 'El nombre de la carpeta donde quedarán las preguntas en el <b>Banco de preguntas</b> de Moodle. Por ejemplo: <i>Parcial-Historia-2026</i>.', lado: 'bottom' },
      { el: '#points-input', titulo: 'Puntaje total', texto: 'Cuánto vale toda la evaluación. En el editor, Cátedra lo reparte entre las preguntas y tú lo ajustas; o escribes cuánto vale cada tipo y el total sale de la suma.', lado: 'bottom' },
      { el: '#materia-select', titulo: 'Materia (opcional)', texto: 'Elige a qué materia pertenece, o crea una nueva desde aquí. Así la encuentras después en <b>Mis materias</b>, y con materia la evaluación <b>no se borra sola</b> cuando se llena el espacio.', lado: 'top' },
      { el: '#actividad-input', titulo: 'Tipo de actividad (opcional)', texto: 'Para distinguirla dentro de la materia: <i>Parcial 1</i>, <i>Quiz 2</i>… Sale en el encabezado al imprimirla.', lado: 'top' },
      { el: '#btn-convert', si: '#points-input', titulo: 'Procesar y convertir', texto: 'Se activa cuando eliges un archivo. Si falta tu clave de Gemini, te la pide aquí. La lectura puede tardar desde unos segundos hasta un par de minutos.', lado: 'top' },
      { el: '#btn-convert', sin: '#points-input', titulo: 'Abrir en el editor', texto: 'Se activa cuando eliges un archivo. El XML se abre al instante, sin IA; la categoría y los puntos salen del propio XML.', lado: 'top' },
    ],
  },
  revision: {
    pasos: [
      { el: '.editor-head', sin: '#editor-datos', titulo: 'Compara y corrige', texto: 'Si convertiste un documento, compara cada pregunta con él: la lectura puede tener errores o respuestas faltantes. Cátedra <b>no inventa nada</b>; lo dudoso queda marcado para que lo veas.', lado: 'bottom' },
      { el: '.editor-head', si: '#editor-datos', titulo: 'Escribe tu evaluación', texto: 'Aquí la armas pregunta por pregunta. Cuando esté lista, generas el <b>XML para Moodle</b>.', lado: 'bottom' },
      { el: '#editor-datos', titulo: 'Datos de la evaluación', texto: 'Nombre de la actividad, puntaje total, categoría de Moodle, materia y tipo de actividad. El total se reparte solo entre las preguntas hasta que cambies algún punto.', lado: 'bottom' },
      { el: '.editor-vacio', titulo: 'Tu primera pregunta', texto: 'Elige el tipo y escríbela. Llega vacía: Cátedra no pone texto ni respuestas por ti.', lado: 'top' },
      { el: '[data-accion="toggleFilterMenu"]', titulo: 'Mostrar', texto: 'Deja ver solo un tipo de pregunta o las que están <b>para revisar</b>. Las que ocultes igual van al XML.', lado: 'bottom', pestana: 'cinta-tab-evaluacion' },
      { el: '[data-accion="togglePointsToolMenu"]', titulo: 'Puntos', texto: 'Cuánto suman frente al total. Repártelos igual para todas, o escribe cuántos puntos vale <b>cada pregunta de cada tipo</b>: el total de la evaluación es la suma. Puedes deshacerlo.', lado: 'bottom', pestana: 'cinta-tab-evaluacion' },
      { el: '[data-accion="toggleCatoMenu"]', titulo: 'Ayuda de Cato', texto: 'Contesto tu evaluación <b>sin ver tu clave</b> y te marco para revisar lo que no coincide o se puede defender de otra forma. También escribo la retroalimentación que falta. Nada cambia hasta que lo aceptas.', lado: 'bottom', pestana: 'cinta-tab-evaluacion' },
      { el: '[data-accion="toggleBuscar"]', titulo: 'Buscar y reemplazar', texto: 'Cambia una palabra en toda la evaluación de una vez, sin perder el formato. Puedes deshacerlo.', lado: 'bottom' },
      { el: '#barra-formato', titulo: 'La barra de herramientas', texto: 'Va por pestañas: <b>Letra</b>, <b>Párrafo</b> e <b>Insertar</b> actúan sobre el texto en el que escribes; <b>Evaluación</b> tiene lo de todas las preguntas, y <b>Tabla</b> e <b>Imagen</b> aparecen solas al tocar una. Todo sale igual en <b>Moodle</b> y en el <b>papel</b>.', lado: 'bottom', pestana: 'cinta-tab-letra' },
      { el: '#btn-plegar-todas', titulo: 'Abrir o plegar todas', texto: 'Despliega todas las preguntas para leerlas seguidas, o las pliega para verlas en una lista corta.', lado: 'bottom' },
      // El marco se explica donde está: antes de las tarjetas si encabeza la lista; si no, después.
      { el: ':is(.editor-notices + .grupo-compartido, #editor-questions-container > .grupo-compartido:first-child) .bloque-compartido', titulo: 'Un enunciado compartido', texto: MARCO_COMPARTIDO, lado: 'bottom' },
      { el: '.editor-card .card-head', titulo: 'Cada pregunta es una tarjeta',texto: 'Plegada muestra su número, tipo, enunciado, respuesta y puntos. La primera vez todas salen abiertas; con la flecha la pliegas o la vuelves a abrir.', lado: 'bottom' },
      { el: '.editor-card .stem-ia', titulo: 'Ayuda de la IA en cada pregunta', texto: '<b>Mejorar redacción</b> corrige ortografía y claridad sin tocar datos; <b>Sugerir respuesta</b> propone la respuesta correcta (o, en desarrollo, la esperada) y <b>Más con Cato</b> te da otra pregunta, le pone formato (tabla, fórmula o código) o la reescribe en otro tipo. Nada cambia hasta que <b>aceptas</b> la propuesta. Usan tu clave de Gemini.', lado: 'bottom' },
      { el: '.editor-card .card-orden', titulo: 'Ordenar y duplicar', texto: 'Sube o baja la pregunta, o duplícala para usarla como base de otra.', lado: 'bottom' },
      // Solo cuando «Pág. N» es un botón: al reabrir desde Mis materias no hay original y es una simple etiqueta.
      { el: '.editor-card .proc-boton', titulo: 'Pág. N: compara con el original',texto: 'Si tu evaluación es un PDF, este botón abre el <b>recorte de la página</b> donde está la pregunta; con un Word dice «Ver original» y muestra sus párrafos con los colores del documento. Junto, la respuesta que propone Cátedra.', lado: 'bottom' },
      { el: '.editor-card .card-revisar, .editor-card .card-issues', titulo: 'Por qué mirar esta pregunta', texto: '<b>Revisar</b> (ámbar) dice qué conviene comprobar. <b>Incompleta</b> (rojo) dice qué falta, y mientras falte no se genera el XML.', lado: 'bottom' },
      { el: '.grupo-compartido .bloque-compartido', sin: ':is(.editor-notices + .grupo-compartido, #editor-questions-container > .grupo-compartido:first-child)', titulo: 'Un enunciado compartido', texto: MARCO_COMPARTIDO, lado: 'top' },
      { el: '.elegir-tipo [data-accion="nuevoCompartido"]', titulo: 'Enunciado compartido', texto: 'Para <b>varias preguntas</b> que salen de un mismo caso, texto o figura: se escribe una vez y las preguntas van dentro de su marco.', lado: 'top' },
      { el: '.elegir-tipo [data-accion="abrirCatedraIA"]', titulo: 'Preguntas con Cato', texto: 'Eliges los temas y cómo la quieres, te muestro qué voy a preguntar y, si te gusta, <b>escribo las preguntas</b> desde tu material: la evaluación entera o las que le falten. Llegan aquí para que las revises.', lado: 'top' },
      { el: '.elegir-tipo [data-accion="toggleAddQuestionMenu"]', titulo: 'Agregar pregunta', texto: 'Al final de la lista. Entre los tipos está también <b>Enunciado compartido</b>, para varias preguntas que salen de un mismo caso, texto o figura.', lado: 'top' },
      { el: '#review-rail .rail-grid-wrap', sin: '.editor-vacio', titulo: 'Mapa de la evaluación',texto: 'Un cuadro por pregunta: <b>rojo</b> = incompleta, <b>ámbar</b> = para revisar. Haz clic para ir a esa pregunta; con las teclas <kbd>J</kbd> y <kbd>K</kbd> avanzas y retrocedes.', lado: 'left' },
      { el: '#btn-generate-xml', titulo: 'Generar XML', texto: 'Cuando todo esté bien. No avanza mientras haya preguntas incompletas o propuestas de la IA sin aceptar ni descartar.', lado: 'top' },
      { el: '#btn-discard-review', titulo: 'Descartar', texto: 'Borra lo que estás revisando y vuelve al inicio (pide confirmación). Mientras no la descartes, Cátedra la guarda sola en este equipo.', lado: 'top' },
    ],
  },
  catedraIa: {
    pasos: [
      { el: '#ia-cato', titulo: 'Así trabajamos', texto: 'Leo <b>tu material</b>, eliges los temas y cómo la quieres, y te muestro qué voy a preguntar antes de escribir nada. Si tu evaluación ya tiene preguntas, le agrego más sin repetirlas. Haz clic en mí para ver de nuevo este recorrido.', lado: 'right' },
      { el: '#ia-avance', titulo: 'Cuatro pasos', texto: 'Haz clic en un paso ya hecho para volver a él: lo que elegiste no se pierde.', lado: 'bottom' },
      { el: '#ia-zona', titulo: 'Tu material', texto: 'Arrastra o elige hasta 5 archivos (PDF, Word, PowerPoint o TXT). Se leen en tu equipo y no se guardan. Con tu material, compruebo cada dato.', lado: 'top' },
      { el: '#ia-ultima', titulo: 'Como la última vez', texto: 'Repite lo que elegiste la última vez en esta materia y va directo a la propuesta. Solo cambias el material.', lado: 'top' },
      { el: '#ia-temas', titulo: 'Los temas', texto: 'Marca <b>No entra</b> en lo que no viste en clase y <b>Más peso</b> en lo que más te importa. Puedes agregar los tuyos.', lado: 'top' },
      { el: '#ia-recursos', titulo: 'Tablas, fórmulas y código', texto: 'Elige si las preguntas los llevan. Solo ofrezco los que vi en tus temas.', lado: 'top' },
      { el: '#ia-idea-caja', titulo: 'Tu toque', texto: '¿Cómo te gusta preguntar? Escribe una idea; te digo cómo la entendí y la cumplo en las preguntas que toque.', lado: 'top' },
      { el: '#ia-propuesta', titulo: 'La propuesta', texto: 'Una línea por pregunta. Pide <b>otra idea</b>, hazla más exigente o más sencilla, o quítala. Todavía no he escrito nada.', lado: 'top' },
      { el: '#ia-siguiente', titulo: 'Avanzar', texto: 'Este botón dice lo que sigue. Al final, las preguntas llegan al editor y lo que no pude comprobar sale como <b>Revisar</b>, con el motivo.', lado: 'top' },
    ],
  },
  final: {
    pasos: [
      { el: '#success-title', titulo: 'Tu evaluación está lista', texto: 'Ya tienes el XML. Desde aquí lo llevas a Moodle o la preparas para imprimir.', lado: 'bottom' },
      { el: '#btn-back-to-review', titulo: 'Volver al editor', texto: '¿Viste un error? Regresa, corrige y genera el XML otra vez.', lado: 'bottom' },
      { el: '.destino-moodle', titulo: 'Para Moodle', texto: '<b>Descarga el XML</b> y, en tu curso: <b>Banco de preguntas → Importar → Formato XML de Moodle</b>. Aquí también se avisa si quedó alguna pregunta fuera.', lado: 'right' },
      { el: '.destino:not(.destino-moodle)', titulo: 'Para imprimir', texto: 'En <b>PDF</b> o en <b>Word</b> editable, con su clave, con hoja de respuestas aparte, en varias versiones o en modo folleto. Se abre una pantalla con <b>vista previa</b>.', lado: 'left' },
      { el: '#exito-materia', titulo: 'Guardada en tu materia', texto: 'Aquí ves en qué materia quedó y puedes cambiarla.', lado: 'top' },
      { el: '#points-chart-card', titulo: 'Preguntas y puntos por tipo', texto: 'Cuántas preguntas y cuántos puntos hay de cada tipo, y cuánto pesa cada uno en el total.', lado: 'top' },
      { el: '#final-exigencia', titulo: 'Tiempo y exigencia', texto: 'Cuánto suele tomar contestarla, según el tipo de cada pregunta, y, si me lo pides, cuántas piden recordar, aplicar o analizar. Es una orientación: ajústala a tu grupo.', lado: 'top' },
      { el: '#btn-reset-success', titulo: 'Empezar otra evaluación', texto: 'Vuelve al inicio para empezar con otra.', lado: 'top' },
    ],
  },
  biblioteca: {
    pasos: [
      { el: '#vm-cuerpo .vm-cab', titulo: 'Tu biblioteca', texto: 'Cada <b>materia</b> es un espacio con todas sus evaluaciones. Elige una para reabrir, descargar o exportar sus evaluaciones en PDF o Word.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-cab-acciones [data-accion="nuevaMateria"]', titulo: 'Nueva materia', texto: 'Créala con un nombre y un color. Opcionalmente le pones su perfil de encabezado, su docente y su grupo: el PDF los usará solos.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-cab-acciones [data-accion="abrirTodos"]', titulo: 'Todas las evaluaciones', texto: 'La lista completa, de la más reciente a la más antigua, con buscador.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-aviso', titulo: 'Aviso de espacio', texto: 'Aparece cuando el espacio se está llenando (300 evaluaciones o 400 MB).', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-ordenar', titulo: 'Evaluaciones sin materia', texto: 'Cuando puede, Cátedra propone a qué materia pertenece cada una según su categoría y su nombre. <b>Tú decides</b> qué se mueve.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-tarjetas .vm-tarjeta:not(.vm-tarjeta-sin)', titulo: 'Una materia', texto: 'Haz clic para entrar. El lápiz la edita, la archiva o la borra (borrar una materia <b>no</b> borra sus evaluaciones).', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-tarjeta-sin', titulo: 'Sin materia', texto: 'Las evaluaciones sin materia. Cuando se llena el espacio, <b>estas se borran primero</b>; mueve a una materia lo que quieras conservar.', lado: 'top' },
      { el: '#vm-cuerpo .vm-archivadas', titulo: 'Archivadas', texto: 'Las materias que ya no usas. Despliega la lista para verlas.', lado: 'top' },
      { el: '#vm-cuerpo .vm-uso', titulo: 'Cuánto espacio usas', texto: 'Cuántas evaluaciones tienes guardadas y cuánto ocupan.', lado: 'top' },
    ],
  },
  bibliotecaLista: {
    pasos: [
      { el: '#vm-cuerpo .vm-cab', titulo: 'Las evaluaciones de esta lista', texto: 'Aquí están las evaluaciones guardadas. Con <b>Mis materias</b> (arriba a la izquierda) vuelves a tus materias.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-cab-acciones [data-accion="nuevoExamenEnMateria"]', titulo: 'Nueva evaluación en esta materia', texto: 'Vuelve al inicio con esta materia ya elegida.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-cab-acciones [data-accion="editarMateria"]', titulo: 'Editar materia', texto: 'Cambia su nombre y color, ponle perfil de encabezado, docente y grupo predeterminados, archívala o bórrala.', lado: 'bottom' },
      { el: '#vm-cuerpo #vm-grupos', titulo: 'Grupos', texto: 'Sube la <b>lista oficial</b> de cada grupo para que, al calificar con el celular, cada hoja salga con el nombre de su estudiante. Al terminar el semestre se borran desde aquí.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-cab-acciones [data-accion="abrirAsistente"]', titulo: 'Ordenar con ayuda', texto: 'Propone a qué materia pertenece cada evaluación según su categoría y su nombre. <b>Tú decides</b> qué se mueve.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-aviso', titulo: 'Aviso de espacio', texto: 'Aparece cuando el espacio se está llenando (300 evaluaciones o 400 MB).', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-buscar', titulo: 'Buscar', texto: 'Por nombre del archivo, categoría, tipo de actividad o fecha. No distingue mayúsculas ni tildes.', lado: 'bottom' },
      { el: '#vm-cuerpo #vm-seleccion', titulo: 'Elegir varios', texto: 'Marca <b>Elegir todas</b> o algunas evaluaciones para <b>moverlas</b> a una materia o <b>borrarlas</b> de una vez. Útil para limpiar pruebas.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-fila .vm-fila-acciones', titulo: 'Qué hacer con una evaluación', texto: '<b>Reabrir</b> la abre en el editor; <b>Exportar</b> la saca en PDF o Word; <b>XML</b> la descarga otra vez.', lado: 'bottom' },
      { el: '#vm-cuerpo .vm-organizar-boton', titulo: 'Organizar', texto: 'Cambia su materia o su tipo de actividad, o bórrala.', lado: 'left' },
      { el: '#vm-cuerpo .vm-uso', titulo: 'Cuánto espacio usas', texto: 'Cuántas evaluaciones tienes guardadas y cuánto ocupan.', lado: 'top' },
    ],
  },
  perfil: {
    pasos: [
      { el: '#vp-form', titulo: 'Mis datos', texto: 'Tu nombre y cómo te llamas en el encabezado (<i>Facilitador</i>, <i>Docente</i> o <i>Profesor</i>). Los escribes una vez y salen en cada PDF o Word.', lado: 'bottom' },
      { el: '.vp-vista-datos', titulo: 'Así sale en el encabezado', texto: 'Una muestra de cómo quedan tus datos en la hoja, con la institución de tu perfil predeterminado.', lado: 'left' },
      { el: '[data-accion="nuevoPerfilEnc"]', titulo: 'Perfiles de encabezado', texto: 'Un perfil guarda la <b>institución, los logos, las indicaciones generales y el formato de impresión</b>, con vista previa. Crea uno por cada institución donde das clase.', lado: 'bottom' },
      { el: '#vp-perfiles .vp-perfil', titulo: 'Tu perfil', texto: '<b>Editar</b> lo cambia, <b>Duplicar</b> hace una copia para variarla, y la papelera lo borra.', lado: 'bottom' },
      { el: '#vp-perfiles .vp-perfil [data-accion="predeterminadoPerfilEnc"]', titulo: 'Perfil predeterminado', texto: 'El perfil predeterminado es con el que empieza la pantalla de exportar. Este botón lo marca o lo quita.', lado: 'top' },
      { el: null, titulo: 'Qué se aplica al exportar', texto: 'Al exportar en PDF o Word, la pantalla empieza con lo de la <b>materia</b> (su perfil, docente y grupo); si no, con tu <b>perfil predeterminado</b> y tus datos; si no, con lo último que escribiste. Siempre puedes cambiarlo en esa evaluación.' },
    ],
  },
  pdf: {
    pasos: [
      { el: '#pdf-pestanas', titulo: 'Cinco pestañas', texto: '<b>Evaluación</b> es lo que cambia cada vez y <b>Respuestas</b>, cómo contestan; <b>Encabezado</b>, <b>Diseño</b> y <b>Preguntas</b> se configuran una vez y se recuerdan.', lado: 'bottom', pestana: 'pdf-tab-examen' },
      { el: '#pdf-datos-examen', titulo: 'Datos de esta evaluación', texto: 'Materia, tipo de actividad, grupo y fecha: salen en el encabezado. Al elegir una materia se rellenan su perfil, su docente y su grupo. Todo es opcional.', lado: 'right', pestana: 'pdf-tab-examen' },
      { el: '#pdf-grupo-formato', titulo: 'Formato del archivo', texto: '<b>PDF</b> para imprimir, <b>Word</b> (.docx) para editarlo antes, o los dos en un ZIP. Salen del mismo plan: mismas preguntas, mismo orden de las opciones y misma clave. La vista previa es la del PDF.', lado: 'right', pestana: 'pdf-tab-examen' },
      { el: '#pdf-grupo-papel', titulo: 'Más en el papel', texto: 'El recuadro <b>«Antes de empezar»</b> (tiempo, materiales permitidos, tus propias líneas y casillas para que el estudiante revise su hoja) y la <b>clave comentada</b>, con la retroalimentación y la rúbrica de cada pregunta para quien califica.', lado: 'right', pestana: 'pdf-tab-examen' },
      { el: '#pdf-versiones', titulo: 'Versiones de la evaluación', texto: 'Con una evaluación grande como banco (por ejemplo 100 preguntas) puedes sacar <b>varios parciales distintos</b>: elige cuántas versiones y cuántas preguntas lleva cada una, al azar o <b>por tipo</b> (todas las de verdadero o falso, 25 de selección múltiple…). Cada versión sale con su clave, en un ZIP.', lado: 'right', pestana: 'pdf-tab-examen' },
      { el: '#pdf-grupo-incluir', titulo: '¿Cómo contestan?', texto: '<b>En la misma evaluación</b>, <b>en una hoja aparte</b> (hoja de preguntas, hoja de respuestas y la clave ya llena) o <b>en una hoja que califica el celular</b>.', lado: 'right', pestana: 'pdf-tab-respuestas' },
      { el: '#pdf-corregible', titulo: 'Calificar con el celular', texto: 'Con esta respuesta la hoja sale con marcas que la cámara del teléfono lee. Abajo eliges si se identifican con cédula o con número de estudiante, y <b>Conectar el teléfono</b> te da un código QR: ahí van las respuestas correctas, así que no lo muestres a tus estudiantes.', lado: 'right', pestana: 'pdf-tab-respuestas' },
      { el: '.pdf-perfil', titulo: 'Perfil de encabezado', texto: 'Carga de una vez lo que guardaste de <b>Encabezado</b>, <b>Diseño</b> y <b>Preguntas</b>; <b>Guardar</b> conserva lo que tienes ahora. Los perfiles se administran en <b>Mi perfil</b>.', lado: 'right', pestana: 'pdf-tab-encabezado' },
      { el: '#pdf-sec-encabezado', titulo: 'Institución y docente', texto: 'Institución, facultad, departamento, docente y cómo se le llama.', lado: 'right', pestana: 'pdf-tab-encabezado' },
      { el: '#pdf-grupo-logos', titulo: 'Logos e indicaciones', texto: 'Uno o dos logos, a los lados del título. Justo debajo van las <b>indicaciones generales</b>, una por línea.', lado: 'right', pestana: 'pdf-tab-encabezado' },
      { el: '#pdf-grupo-portada', titulo: 'En la primera hoja', texto: 'El cuadro con los datos del estudiante y el <b>cuadro de puntos</b>: el valor de cada parte y un renglón para anotar lo obtenido al calificar.', lado: 'right', pestana: 'pdf-tab-encabezado' },
      { el: '#pdf-grupo-estilo', titulo: 'Estilo', texto: 'Cuatro diseños de partida: <b>Clásico</b>, <b>Moderno</b>, <b>Institucional</b> y <b>Compacto</b>. Cada uno pone de una vez la disposición, la letra y lo que lleva el papel. Con <b>Guardar este diseño</b> conservas el tuyo.', lado: 'right', pestana: 'pdf-tab-pagina' },
      { el: '#pdf-grupo-disposicion', titulo: 'Disposición', texto: 'El <b>aire</b> entre las preguntas, <b>dos columnas</b> para las preguntas cortas y las <b>opciones en una línea</b> cuando caben: menos hojas sin achicar la letra.', lado: 'right', pestana: 'pdf-tab-pagina' },
      { el: '#pdf-grupo-pie', titulo: 'Pie de página', texto: 'Ábrelo para marcar lo que lleva el pie (materia, actividad, docente, grupo, fecha, número de página…) y si va a la izquierda, al centro o a la derecha.', lado: 'right', pestana: 'pdf-tab-pagina' },
      { el: '#pdf-hoja-letra', titulo: 'Hoja y letra', texto: 'El <b>papel</b>, los <b>márgenes</b> y el tipo y tamaño de la letra: uno para los títulos y otro para las preguntas, las opciones y la clave.', lado: 'right', pestana: 'pdf-tab-pagina' },
      { el: '#pdf-grupo-espacios', titulo: 'Espacio para responder', texto: 'El <b>fondo</b> de los recuadros (renglones, cuadrícula o puntos), el alto del recuadro de <b>desarrollo</b> y, si quieres, un recuadro de <b>procedimiento</b> para mostrar el trabajo.', lado: 'right', pestana: 'pdf-tab-preguntas' },
      { el: '#pdf-grupo-opciones', titulo: 'Opciones y puntos', texto: 'Si se <b>mezclan las opciones</b> (para que la clave no delate las respuestas), si cada pregunta dice cuánto vale y <b>puntos enteros</b>: el papel usa solo enteros (7 pts en vez de 6,67), aquí mismo ves o cambias cada uno y el Moodle XML no cambia.', lado: 'right', pestana: 'pdf-tab-preguntas' },
      { el: '#pdf-sec-partes', titulo: 'Partes de la evaluación', texto: 'Cambia el <b>orden</b> de las partes con las flechas, haz que una empiece en <b>Hoja nueva</b> y, con el lápiz, escribe tu propia indicación.', lado: 'right', pestana: 'pdf-tab-preguntas' },
      { el: '#pdf-sec-imagenes', titulo: 'Imágenes en el papel', texto: 'El <b>tamaño</b> y la <b>posición</b> de cada imagen. Solo cambia el papel, no el Moodle XML.', lado: 'right', pestana: 'pdf-tab-preguntas' },
      { el: '#pdf-previa', titulo: 'Vista previa', texto: 'La página tal como saldrá; se actualiza al cambiar cualquier dato. Arriba eliges si ver la hoja de preguntas, la de respuestas o la clave, y puedes escribir el número de página. Con versiones, cada una tiene su pestaña, y ahí mismo ajustas sus <b>puntos</b>.', lado: 'left' },
      { el: '#btn-pdf-exportar', titulo: 'Exportar', texto: 'Pregunta <b>qué quieres imprimir</b> (la evaluación o la hoja de preguntas, la hoja de respuestas o la clave) y, en PDF, si va <b>normal</b> o en <b>modo folleto</b>: dos páginas por cara, para doblar y ahorrar papel. El XML no cambia.', lado: 'top' },
    ],
  },
};

/** El recorrido que toca según dónde esté el docente: en una lista de «Mis materias» (hayLista) es otro que en su raíz. */
export function nombreDeTour(nombre, { hayLista = false } = {}) {
  if (nombre === 'biblioteca' && hayLista) return 'bibliotecaLista';
  return Object.hasOwn(TOURS, nombre) ? nombre : null;
}

/**
 * Los pasos que se pueden mostrar ahora: los de presentación (sin elemento) y los cuyo elemento está en pantalla,
 * siempre que se cumplan sus condiciones `si` (se ve) y `sin` (no se ve).
 */
export function pasosVisibles(pasos, existe) {
  return pasos.filter(p => (!p.si || existe(p.si)) && (!p.sin || !existe(p.sin))
    && (p.el === null || p.el === undefined || existe(p.el, p)));
}

export function leerVistos(raw) {
  try {
    const v = JSON.parse(raw || '{}');
    return v && typeof v === 'object' && !Array.isArray(v) ? { vistos: Array.isArray(v.vistos) ? v.vistos.filter(n => typeof n === 'string') : [], descartado: v.descartado === true } : { vistos: [], descartado: false };
  } catch (_) {
    return { vistos: [], descartado: false };
  }
}

export function marcarVisto(estado, nombre) {
  return { ...estado, vistos: estado.vistos.includes(nombre) ? estado.vistos : [...estado.vistos, nombre] };
}

/** ¿Se le ofrece el recorrido de bienvenida? Solo a quien aún no lo hizo ni lo descartó. */
export function debeOfrecer(estado) {
  return !estado.descartado && !estado.vistos.includes('inicio');
}

// ── El asistente flotante (ui/asistente.js) ──────────────────────────────
/** Los ids de las ventanas encima de las cuales el asistente sigue disponible (con su recorrido). */
const CONTEXTO_POR_VENTANA = { 'vista-pdf': 'pdf', 'vista-perfil': 'perfil', 'vista-materias': 'biblioteca', 'vista-ia': 'catedraIa' };
const CONTEXTO_POR_PANEL = { inicio: 'inicio', upload: 'cargar', editor: 'revision', success: 'final' };

/**
 * Qué recorrido toca ahora: el de la ventana de más arriba si es una con recorrido; si hay otra ventana
 * (confirmación, Guía, clave…) o una pantalla de espera, null y el asistente se esconde.
 */
export function contextoDeAyuda({ ventana = null, panel = 'inicio' } = {}) {
  if (ventana) return Object.hasOwn(CONTEXTO_POR_VENTANA, ventana) ? CONTEXTO_POR_VENTANA[ventana] : null;
  return Object.hasOwn(CONTEXTO_POR_PANEL, panel) ? CONTEXTO_POR_PANEL[panel] : null;
}

export const MENSAJES = {
  inicio: { titulo: '¡Hola, soy Cato!', texto: '¿No sabes por dónde empezar? Te explico las tres formas.' },
  cargar: { titulo: '¿Qué pongo aquí?', texto: 'Te enseño esta pantalla paso a paso.' },
  revision: { titulo: '¿Qué reviso primero?', texto: 'Te muestro cómo revisar las preguntas y qué significa cada color.' },
  final: { titulo: '¿Y ahora qué hago?', texto: 'Te explico cómo llevar el XML a Moodle y qué más puedes hacer.' },
  biblioteca: { titulo: '¿Cómo funcionan las materias?', texto: 'Te enseño a ordenar y a encontrar tus evaluaciones.' },
  perfil: { titulo: '¿Para qué sirve tu perfil?', texto: 'Te cuento cómo guardar tu nombre y tus encabezados.' },
  pdf: { titulo: '¿Qué opciones tiene la exportación?', texto: 'Te explico cada parte de esta pantalla.' },
  catedraIa: { titulo: '¿Armamos tu evaluación?', texto: 'Te explico los cuatro pasos.' },
};

/**
 * ¿Se le ofrece el recorrido con un globo, sin que lo pida? Solo si no pidió que dejara de ofrecerlos, aún
 * no hizo ese recorrido y no se le ofreció ya en esta sesión (`yaOfrecidos`: los contextos de esta sesión).
 */
export function debeSaludar(estado, contexto, yaOfrecidos) {
  if (!contexto || !Object.hasOwn(MENSAJES, contexto)) return false;
  const tour = contexto === 'biblioteca' ? ['biblioteca', 'bibliotecaLista'] : [contexto];
  return !estado.descartado && !tour.some(n => estado.vistos.includes(n)) && !yaOfrecidos.has(contexto);
}
