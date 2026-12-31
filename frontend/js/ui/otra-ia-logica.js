/**
 * otra-ia-logica.js — las instrucciones de la Guía → «Con otra IA» (3.35).
 *
 * Son dos: `convertir` (una evaluación que ya existe: transcribe y nunca resuelve) y `crear` (una evaluación nueva: escribe
 * preguntas y respuestas). No se pueden mezclar: lo que una prohíbe, la otra lo pide. El FORMATO del archivo es el mismo y
 * va escrito una sola vez; `de(modo, …)` elige las frases propias de cada una. Lo que sale se convierte con
 * backend/parser.py sin usar la IA de Cátedra: si aquí cambia una palabra de RESPUESTAS o un rótulo, cambia allá.
 * Sin DOM: lo prueba tests/test_frontend.mjs, y tests/test_otra_ia.py convierte el ejemplo de los ocho tipos.
 */

const VALLA = '```';

export const MODOS = ['convertir', 'crear'];

/** Las palabras de la columna «Tipo» de RESPUESTAS, en el orden de los tipos (las lee parser.py). */
export const PALABRAS = ['múltiple', 'ciertofalso', 'emparejamiento', 'completar', 'ensayo', 'respuestacorta', 'numerico', 'ordenar'];

const de = (modo, convertir, crear) => (modo === 'crear' ? crear : convertir);

const ENTRADA_CONVERTIR = `Tengo adjunta una evaluación (examen, prueba o quiz). Necesito que la conviertas al siguiente formato de texto plano para poder procesarla con un programa. Sigue estas reglas EXACTAMENTE. Eres un TRANSCRIPTOR, no un solucionador de exámenes: nunca inventes ni deduzcas una respuesta que no esté marcada explícitamente en el original (con ✓, círculo, negrita, subrayado, resaltado, color o una clave de respuestas ya incluida). La marca o la clave del original mandan, aunque te parezcan equivocadas: no las corrijas.

Si el documento NO es una evaluación (por ejemplo, un libro, apuntes o material de estudio, aunque traiga preguntas de repaso), no lo conviertas: dímelo.

`;

const ENTRADA_CREAR = `Eres un docente con experiencia en redactar evaluaciones. Crea una evaluación NUEVA con estos datos y escríbela en el formato de texto plano que sigue, para poder procesarla con un programa. Sigue estas reglas EXACTAMENTE.

── DATOS DE LA EVALUACIÓN (los llena el docente) ─────────────

Tema: 
¿Sale de un material adjunto?: (sí / no)
Asignatura: 
Nivel de los estudiantes: 
Tiempo para contestarla: 
Cuántas preguntas de cada tipo (deja en 0 las que no quieras):
  Selección múltiple: 0
  Verdadero o falso: 0
  Emparejamiento: 0
  Completar: 0
  Desarrollo: 0
  Respuesta corta: 0
  Numérica: 0
  Ordenar: 0
Exigencia: (básica / equilibrada / alta)
Qué evitar o qué no puede faltar: 

Escribe SOLO los tipos que tienen un número mayor que 0, y de cada uno exactamente esa cantidad. Si no hay tema ni material, o si todos están en 0, pregúntamelo ANTES de escribir nada. Lo demás, si está vacío, decídelo tú.

── CÓMO SE ESCRIBEN LAS PREGUNTAS ────────────────────────────

- Si hay un material adjunto, pregunta SOLO por lo que está en él. No pongas datos, nombres ni cifras que no trae.
- Si no lo hay, usa solo contenido seguro y conocido del tema. Si dudas de un dato, no lo uses.
- Cada pregunta evalúa una idea distinta, se entiende sola y tiene UNA respuesta que se pueda defender (salvo desarrollo). No menciones «el texto» ni «el material» si el estudiante no lo tendrá delante.
- Exigencia equilibrada: al menos la mitad pide aplicar, comparar o decidir con un caso o unos datos, no recordar una definición. Básica: sobre todo comprender. Alta: sobre todo aplicar y analizar.
- Selección múltiple: 4 opciones, salvo que se pida otra cosa. Las incorrectas son errores que cometería alguien que estudió a medias, todas de la misma clase, con el mismo tono y de un largo parecido al de la correcta. Nada de «todas las anteriores» ni «ninguna de las anteriores». Cambia de lugar la correcta de una pregunta a otra.
- Verdadero o falso: una sola idea, sin «siempre», «nunca» ni dobles negaciones. Mezcla verdaderas y falsas.
- Emparejamiento: de 4 a 6 conceptos de la misma clase, cada uno con una sola pareja posible. La Columna B va DESORDENADA y con una de más.
- Respuesta corta: solo si hay una única forma de escribir la respuesta (un término, un nombre).
- Numérica: el enunciado dice en qué unidad y con cuántos decimales se contesta.
- Ordenar: de 4 a 6 elementos con UN solo orden posible (etapas que dependen una de otra, fechas, valores). El enunciado dice el criterio y el sentido. Los elementos se escriben DESORDENADOS y ninguno delata su lugar («primero», «por último», «Paso 1»). Si el tema no tiene una secuencia así, no la fuerces: dímelo antes de escribir.
- Resuelve cada pregunta paso a paso ANTES de fijar su respuesta. En las de cálculo o de código, repite la cuenta.

`;

const formato = modo => `── CUERPO DEL EXAMEN ─────────────────────────────────────────

${de(modo, '', 'Lo que sigue enseña a escribir los ocho tipos. Es solo el formato: NO es la lista de preguntas que pido. Usa los tipos y las cantidades de los datos.\n\n')}Cada pregunta debe comenzar con:
  Pregunta N:
(donde N es el número correlativo, empezando en 1${de(modo, ', aunque el original no numere las preguntas o las numere mal', '')})
${de(modo, 'Transcribe TODAS las preguntas, también las que no tienen ninguna respuesta marcada.\n', '')}
TIPO 1 – Selección múltiple:
Pregunta 1:
Enunciado de la pregunta
A. Primera opción
B. Segunda opción
C. Tercera opción
D. Cuarta opción
${de(modo, `(rotula SIEMPRE las opciones A. B. C. D., aunque el original use a), números o viñetas, y no copies junto a ellas la marca de la respuesta)
(si el examen original tiene 5 o 6 opciones, consérvalas todas: sigue con E. F. — nunca elimines opciones para forzar que sean exactamente 4; consérvalas en el mismo orden)`, '(rotula SIEMPRE las opciones A. B. C. D. y no marques junto a ellas cuál es la correcta)')}
(si la pregunta acepta MÁS DE UNA respuesta correcta a la vez — "selecciona todas las que correspondan" — eso se indica en RESPUESTAS, no aquí en el cuerpo)

TIPO 2 – Verdadero o falso:
Pregunta 2:
Escribe aquí la afirmación que puede ser verdadera o falsa.

TIPO 3 – Emparejamiento:
Pregunta 3:
Instrucción de la pregunta.

Columna A:
1. Primer concepto
2. Segundo concepto
3. Tercer concepto

Columna B:
a. Definición o pareja de alguno de los conceptos
b. Definición o pareja de alguno de los conceptos
c. Definición o pareja de alguno de los conceptos
(la Columna A lleva números y la Columna B letras minúsculas${de(modo, ', aunque el original use otros rótulos', '')})
(el número y la letra son solo identificadores de lista — NO asumas que 1 va con a, 2 con b, etc. La pareja real de cada número se indica aparte, en RESPUESTAS)
(la Columna B puede tener elementos de más, que no son pareja de ninguno${de(modo, ': consérvalos', '')}. Cada columna lleva al menos 2 elementos)

TIPO 4 – Completar (cloze):
Pregunta 4:
El enunciado con espacios en blanco se escribe así: el concepto de [A: opción correcta / opción incorrecta 1 / opción incorrecta 2] es fundamental para [B: otra respuesta correcta / distractor 1 / distractor 2].
(separa las opciones con " / ", con un espacio a cada lado, y nombra los espacios A, B, C... en orden)
${de(modo, '(usa SOLO las opciones que trae el original, por ejemplo un banco de palabras que se repite en cada espacio; NUNCA inventes opciones incorrectas. Si el original no da opciones para un espacio, pon en él solo la respuesta que marca el original —[A: respuesta]—: el estudiante la escribirá. Si tampoco trae la respuesta, déjalo así: [A: ])', '(cada espacio lleva de 3 a 4 opciones, todas de la misma clase. Si prefieres que el estudiante ESCRIBA la respuesta, pon en el espacio solo esa: [A: respuesta])')}
(el orden de las opciones dentro de los corchetes no importa — la correcta se identifica por su texto en RESPUESTAS, no por ir primero)
(cada espacio puede aceptar una sola respuesta correcta, o varias a la vez si dice "selecciona todas las que correspondan" — eso también se indica en RESPUESTAS)

TIPO 5 – Desarrollo (respuesta abierta, se califica manualmente en Moodle; en RESPUESTAS se escribe "ensayo"):
Pregunta 5:
Una instrucción abierta que pide explicar, describir, analizar u opinar ("Explica...", "Describe...", "Analiza...", "Da tu opinión sobre..."). Nunca tiene una única respuesta correcta.

TIPO 6 – Respuesta corta:
Pregunta 6:
Una pregunta cuya respuesta completa es una sola palabra, término o frase corta (ej. "¿Cómo se llama...?").

TIPO 7 – Numérica:
Pregunta 7:
Una pregunta cuya respuesta es puramente un número (un cálculo, una cantidad).

TIPO 8 – Ordenar:
Pregunta 8:
Instrucción que dice con qué criterio se ordena (ej. "Ordena los hechos del más antiguo al más reciente").

Elementos:
a. Un elemento de la lista
b. Otro elemento
c. Otro elemento
d. Otro elemento
(la línea "Elementos:" va siempre, sola en su renglón. La letra es solo un identificador: el orden correcto se indica aparte, en RESPUESTAS)
${de(modo, `(copia los elementos en el orden en que aparecen en el original, aunque estén desordenados, y rotúlalos a. b. c., aunque el original use números o una raya para escribir el lugar)
(es de ordenar SOLO si lo que se pide es poner TODOS los elementos en una secuencia. Si cada opción ya es una secuencia escrita —"A. 2, 1, 3"— es selección múltiple; si cada elemento se relaciona con otra columna, es emparejamiento)`, '(escríbelos DESORDENADOS)')}

(Verdadero o falso, Desarrollo, Respuesta corta y Numérica se ven igual en el cuerpo — solo un enunciado sin decoración. Lo que los distingue es la intención: una AFIRMACIÓN a juzgar es verdadero o falso; una instrucción abierta de varias oraciones es de desarrollo; una pregunta que espera una palabra es respuesta corta; una pregunta que espera un número es numérica.)

── ENUNCIADO COMPARTIDO (un material para varias preguntas) ──

Si un mismo caso, texto, tabla, código o situación sirve para dos o más preguntas seguidas, escríbelo UNA sola vez, justo antes de la primera de ellas y con una línea que diga qué preguntas lo usan, con TU numeración:

Lee el siguiente caso y responde las preguntas 9 a 10:
(aquí va el caso completo${de(modo, ', tal como está en el original', '')})

Pregunta 9:
Primera pregunta sobre el caso

Pregunta 10:
Segunda pregunta sobre el caso

(no repitas el caso dentro de cada pregunta ni uses esa línea para un material que solo necesita una: en ese caso va dentro de su enunciado)

── TEXTO, FÓRMULAS, CÓDIGO E IMÁGENES ────────────────────────

${de(modo, '- Copia el contenido tal como está: no lo resumas, reescribas ni corrijas.\n', '')}- Escribe las fórmulas en LaTeX entre \\( y \\), por ejemplo \\(\\frac{x^2}{2}\\) o \\(\\sqrt{3}\\). Nunca con signos $. Los exponentes y subíndices sencillos pueden ir como texto (x², 10⁶, H₂O)${de(modo, ', pero no los pierdas: 10⁶ no es 106', '')}. Dentro de las opciones de completar no uses LaTeX.
- El código va línea por línea y con su ${de(modo, 'misma ', '')}sangría, entre una línea con ${VALLA} antes y otra con ${VALLA} después.${de(modo, ' Si está en una imagen, transcríbelo exactamente.', '')}
- Una tabla del enunciado va con una línea por fila, así: | celda | celda |
${de(modo, `- Si una pregunta depende de una figura que no se puede escribir, transcribe su texto igual, sin describir ni inventar la figura (la imagen la agrego yo después).
- Si el original explica por qué una respuesta es correcta, copia esa explicación debajo de su pregunta, en una línea que empiece con "Justificación:". Nunca la pongas en la sección RESPUESTAS ni la escribas tú.`, `- No escribas preguntas que dependan de una figura.
- Debajo de cada pregunta (después de sus opciones, columnas o elementos) escribe UNA línea que empiece con "Justificación:" y diga en una o dos oraciones por qué esa es la respuesta. En desarrollo, qué debe traer una buena respuesta. No la pongas en la sección RESPUESTAS.`)}

── SECCIÓN RESPUESTAS (siempre al final) ─────────────────────

RESPUESTAS
Nº  Tipo            Respuesta correcta
1   múltiple        Escribe aquí el texto EXACTO de la opción correcta (cópialo tal cual de las opciones)
2   ciertofalso     Verdadero   ← o Falso
3   emparejamiento  1-c; 2-a; 3-b
4   completar       A. opción correcta del espacio A; B. opción correcta del espacio B
5   ensayo          ${de(modo, '(deja una nota breve como "respuesta abierta" — nunca inventes ni resuelvas)', 'respuesta abierta')}
6   respuestacorta  Texto exacto de la respuesta corta esperada
7   numerico        Solo el número (por ejemplo, «60»), nunca escrito en palabras ni con unidades
8   ordenar         c; a; d; b   (las letras de los elementos, del primero al último)

Ejemplo real de cómo debe verse un emparejamiento completo (nota que el orden NO es alfabético${de(modo, ' — así es exactamente como debe ir si esa es la correspondencia real del examen original', '')}):

  Columna A:
  1. Perro
  2. Gato
  3. Vaca

  Columna B:
  a. Felino
  b. Bovino
  c. Canino

  RESPUESTAS → ...  3   emparejamiento   1-c; 2-a; 3-b
  (1-Perro es Canino=c, 2-Gato es Felino=a, 3-Vaca es Bovino=b)

Y uno de ordenar ("Ordena de menor a mayor"):

  Elementos:
  a. Metro
  b. Milímetro
  c. Kilómetro
  d. Centímetro

  RESPUESTAS → ...  8   ordenar   b; d; a; c

── REGLAS IMPORTANTES ────────────────────────────────────────
${de(modo, '- Las preguntas deben salir en el MISMO ORDEN en que aparecen en el documento original (de principio a fin) — nunca las agrupes por tipo ni las reordenes.\n', '- Solo los tipos pedidos y su cantidad exacta. Si pedí 4 de ordenar y nada más, son 4 de ordenar y nada más.\n')}- En la sección RESPUESTAS usa EXACTAMENTE las palabras: ${PALABRAS.join(', ')}.
- Para ciertofalso escribe "Verdadero" o "Falso" (con mayúscula inicial).
- Cada respuesta ocupa su propia línea y empieza con el número de su pregunta.
- Para múltiple copia el texto íntegro de la opción correcta tal como aparece en la pregunta (nunca solo la letra, y sin la letra delante: "Rust", no "C. Rust"). Si la pregunta acepta MÁS DE UNA respuesta correcta a la vez, escribe el texto completo de cada una separado por " | " (ej. "Opción B | Opción D"). Si es una sola (el caso más común), escribe solo esa, sin "|".
- Para emparejamiento escribe SOLO pares "número-letra" separados por "; " (ej. "1-c; 2-a; 3-b") — NUNCA reescribas el texto de las columnas en esta línea, y NUNCA asumas que el orden es 1-a, 2-b, 3-c: ${de(modo, 'usa la correspondencia real marcada en el examen original, sea cual sea el orden', 'usa la correspondencia real')}.
${de(modo, `- Si el examen original ya trae la clave en formato "1-c, 2-a, 3-b" o similar, transcríbela tal cual, sin reinterpretarla.
- Si un concepto de un emparejamiento no tiene pareja marcada, no lo pongas en la línea: no la deduzcas.
`, '')}- Para ordenar escribe las letras de TODOS los elementos separadas por "; ", del que va primero al que va último (ej. "c; a; d; b"). ${de(modo, 'Si el original marca el lugar de cada uno con un número ("3 Metafase, 1 Profase"), pásalo a ese orden. Si no lo marca todo, escribe SIN_RESPUESTA: no lo deduzcas.', 'Ninguna falta ni se repite.')}
- Para completar, documenta CADA espacio por separado con el formato "Letra. respuesta"; si hay varios espacios, sepáralos con "; " (ej. "A. respuesta1; B. respuesta2") — no solo el primero. Si un espacio acepta varias respuestas correctas a la vez, sepáralas con " | " dentro de esa misma letra (ej. "A. opción1 | opción3").
${de(modo, `- Para ensayo, NUNCA resuelvas la pregunta ni escribas "SIN_RESPUESTA" — deja una nota breve tipo "respuesta abierta, se califica manualmente" en RESPUESTAS.
- Para numerico, escribe SOLO el número tal como está en el original (por ejemplo, «60»). Si el original lo escribió en palabras o con una unidad, transcríbelo exactamente como aparece, sin convertirlo ni inventar un valor. No agregues separadores de miles; si el original trae miles y decimales juntos (1,234.5), escríbelo sin el de miles (1234.5). Los negativos van con el signo - del teclado.
- Si una pregunta (que no sea ensayo) no tiene respuesta marcada en el original, escribe "SIN_RESPUESTA" en su lugar — nunca la resuelvas tú.`, `- Para ensayo escribe solo "respuesta abierta".
- Para numerico, escribe SOLO el número, con punto decimal, sin separador de miles (1234.5) y sin unidad. Los negativos van con el signo - del teclado.
- Todas las preguntas llevan su fila en RESPUESTAS.`)}
- No agregues numeración extra, bullets, ni markdown. Solo texto plano.
- Responde ÚNICAMENTE con el contenido del archivo: sin saludos, sin explicaciones y sin envolver todo el archivo en un bloque de código.
- Mantén tildes y caracteres especiales del español (á, é, í, ó, ú, ñ).

── ÚLTIMA COMPROBACIÓN ───────────────────────────────────────
`;

const CIERRE_CONVERTIR = `Antes de responder, revisa una por una las filas de RESPUESTAS: si no puedes señalar la marca o la clave del original que respalda una respuesta, escribe SIN_RESPUESTA, aunque tú sepas cuál es la correcta.

Ahora convierte el examen adjunto a este formato.`;

const CIERRE_CREAR = `Antes de responder, contesta tu propia evaluación sin mirar RESPUESTAS, como un estudiante que la lee por primera vez. Si no llegas a la misma respuesta, si otra opción también se puede defender o si una pista la delata, corrige la pregunta. Comprueba también que el texto de cada respuesta sea idéntico al de su opción y que la cantidad de cada tipo sea la pedida.

Vuelve a leer los DATOS DE LA EVALUACIÓN, cuenta cuántas pedí de cada tipo y escribe solo esas, en este formato.`;

/** El texto completo que el docente copia. Con otro modo, el de convertir (el que nunca resuelve). */
export function instrucciones(modo) {
  return de(modo, ENTRADA_CONVERTIR, ENTRADA_CREAR) + formato(modo) + de(modo, CIERRE_CONVERTIR, CIERRE_CREAR);
}
