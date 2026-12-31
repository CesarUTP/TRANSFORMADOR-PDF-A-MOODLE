"""
formula_ia.py — Arreglos de las fórmulas que escribe Cato (3.30). Solo para lo que escribe la IA: en una conversión, el
documento no se toca.

Medido con Gemini real (23-dic-2026, química, física, estadística y finanzas): en el campo «formula» a veces no usa
LaTeX («σ = sqrt(Σ(x - μ)^2 / N)»), escribe palabras sueltas, que dibujadas quedan pegadas y en cursiva
(«Rendimiento = (Real / Teórico)»), y las reacciones químicas van con «=» y sin subíndices («2H2 + O2 = 2H2O»).
"""

import re
from typing import Any, Dict, Iterable, List, Tuple

from formulas_sueltas import a_latex

_FUNCIONES = {"sin", "cos", "tan", "cot", "sec", "csc", "ln", "log", "exp", "arcsin", "arccos", "arctan", "lim", "max", "min"}
# Lo que no se mira dentro de una fórmula: los textos que ya van como texto y los nombres de las órdenes.
_YA_TEXTO = re.compile(r"\\(?:text|textrm|textbf|textit|mathrm|mathbf|mathit|mathsf|mathbb|mathcal|operatorname|begin|end)\*?\s?\{[^{}]{0,200}\}(?:\{[^{}]{0,40}\})?"
                       r"|\\[A-Za-z]+")
_L = "A-Za-zÁÉÍÓÚÜÑáéíóúüñ"
_PALABRA = re.compile(rf"(?<![{_L}])[{_L}]{{2,40}}(?: [{_L}]{{2,40}}){{0,8}}(?![{_L}])")


def _una_palabra(m: "re.Match") -> str:
    t = m.group(0)
    if t in _FUNCIONES:
        return "\\" + t
    if t == "sen":
        return "\\operatorname{sen}"
    sueltas = t.split(" ")
    if len(sueltas) > 1 and any(p in _FUNCIONES or p == "sen" or len(p) < 3 and p not in ("de", "la", "el", "en") for p in sueltas):
        return " ".join(_PALABRA.sub(_una_palabra, p) for p in sueltas)
    # «ab», «mgh», «nRT», «CVu»: un producto de letras o un símbolo, no una palabra.
    if len(sueltas) == 1 and not re.search(r"[áéíóúñÁÉÍÓÚÑ]", t) and (len(t) < 4 or not re.search(r"[aeiou]", t) or re.search(r".[A-Z]", t)
                                                                      or t.lower() == "abcd"):
        return t
    return "\\text{" + t + "}"


def arreglar(formula: str) -> str:
    """El campo «formula», en LaTeX de verdad y con sus palabras como texto. Vacía, igual."""
    t = str(formula or "")
    if not t.strip() or "\\(" in t or "\\begin" in t:
        return t
    if "\\" not in t:
        t = a_latex(t)
    # «\\text{sen}(x)» es una función y «\\text{F}_1» una variable, no palabras.
    t = re.sub(r"(\\[A-Za-z]{1,20})?\\text\{ ?([A-Za-z]) ?\}", lambda m: f"{m.group(1)} {m.group(2)}" if m.group(1) else m.group(2), t)     # «\\Delta x», no «\\Deltax»
    t = re.sub(r"\\text\{(\([A-Za-z0-9 +*/^-]{1,40}\))\}", r"\1", t)          # «\\text{(x-h)}^2» es una cuenta
    t = re.sub(r"\\text\{ ?(" + "|".join(sorted(_FUNCIONES)) + r") ?\}", r"\\\1", t).replace("\\text{sen}", "\\operatorname{sen}")
    salida, fin = [], 0
    for m in _YA_TEXTO.finditer(t):
        salida += [_PALABRA.sub(_una_palabra, t[fin:m.start()]), m.group(0)]
        fin = m.end()
    salida.append(_PALABRA.sub(_una_palabra, t[fin:]))
    return re.sub(r"(\\[A-Za-z]+) (?=\()", r"\1", "".join(salida))


# ── Química ─────────────────────────────────────────────────────────────────

_ELEMENTOS = ("He Li Be Ne Na Mg Al Si Cl Ar Ca Sc Ti Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te "
              "Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa Np Pu "
              "H B C N O F P S K V Y I W U").split()
_EL = "(?:" + "|".join(_ELEMENTOS) + ")"
_FORMULA = rf"(?:{_EL}\d{{0,3}}|\((?:{_EL}\d{{0,3}}){{1,6}}\)\d{{0,3}}){{1,10}}"
_ESPECIE = rf"(?:\d{{1,3}} ?)?{_FORMULA}(?:\((?:s|l|g|ac|aq)\))?"
_LADO = rf"{_ESPECIE}(?: ?\+ ?{_ESPECIE}){{0,6}}"
_ANTES = re.compile(rf"(?<![\w({{\\]){_LADO} ?$")
_DESPUES = re.compile(rf" ?{_LADO}(?![\w^{{])")
_FLECHA = re.compile(r"-{1,3}>|→|⟶|⟹|⇌|⇄|<=>|<-+>|↔|=>|=")
_ELEMENTO = re.compile(_EL)
# Las que se reconocen solas en una frase. Con una regla general, «CSS3» o «PHP8» saldrían con subíndice.
_CONOCIDAS = ("H2O H2O2 CO2 NH3 NH4 CH4 SO2 SO3 NO2 NO3 N2O N2O4 H2SO4 HNO3 H3PO4 H2CO3 CaCO3 CaCl2 MgCl2 MgSO4 CuSO4 AgNO3 NaNO3 KNO3 Na2CO3 "
              "NaHCO3 Na2SO4 K2SO4 KMnO4 KClO3 FeCl3 FeCl2 Fe2O3 Fe3O4 Al2O3 AlCl3 SiO2 TiO2 MnO2 P2O5 PCl5 PCl3 C6H12O6 C12H22O11 C2H5OH "
              "C2H6O C2H6 C2H4 C2H2 C3H8 C4H10 C6H6 CCl4 CH3OH CH3COOH Ca(OH)2 Mg(OH)2 Ba(OH)2 Al(OH)3 Fe(OH)3 Ca(NO3)2 (NH4)2SO4").split()
_BAJO = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_CON_CODIGO = re.compile(r"(```.{0,6000}?```|`[^`\n]{1,200}`|\\\(.{0,600}?\\\)|\\\[.{0,600}?\\\])", re.S)


def _con_subindices(lado: str) -> str:
    """«2H2 + O2» → «2H_{2} + O_{2}»: abajo las cifras que siguen a un elemento o a un paréntesis."""
    return re.sub(r"(?<=[A-Za-z)])(\d{1,3})", r"_{\1}", " ".join(lado.split()))


def _es_quimica(izquierda: str, derecha: str) -> bool:
    """Una reacción de verdad: con una sustancia de dos elementos («C1 -> C2» son celdas o casillas, no carbono)."""
    if not re.search(r"\d", izquierda + derecha):
        return False
    return any(len(set(_ELEMENTO.findall(x))) > 1 for x in re.split(r"\+", izquierda + "+" + derecha))


def _reacciones_en(texto: str) -> Tuple[str, List[str]]:
    salida, fin, vistas = [], 0, []
    for m in _FLECHA.finditer(texto):
        if m.start() < fin:
            continue
        a, b = _ANTES.search(texto[max(fin, m.start() - 160):m.start()]), _DESPUES.match(texto[m.end():m.end() + 160])
        if not a or not b or not _es_quimica(a.group(0), b.group(0)):
            continue
        # «CO2 = 44 g/mol» es una masa, no una reacción: con «=» hace falta que se sume algo.
        if m.group(0) == "=" and "+" not in a.group(0) + b.group(0):
            continue
        flecha = "\\rightleftharpoons" if m.group(0) in ("⇌", "⇄", "<=>", "↔") or m.group(0).startswith("<-") else "\\rightarrow"
        desde = m.start() - len(a.group(0))
        cola = b.group(0)
        salida += [texto[fin:desde], f"\\(\\mathrm{{{_con_subindices(a.group(0))} {flecha} {_con_subindices(cola)}}}\\)"]
        fin = m.end() + len(cola)
        vistas += re.findall(_FORMULA, a.group(0) + " " + cola)
    salida.append(texto[fin:])
    return "".join(salida), vistas


# ── Órdenes de LaTeX sueltas (3.36) ─────────────────────────────────────────
# «2H_2 + O_2 \rightarrow 2H_2O», «3 \times 10^5»: sin \( … \) el estudiante lee la orden tal cual. Un símbolo se escribe con
# su carácter, que se ve bien en todas partes; una fracción o una raíz se envuelve.
_SIMBOLOS = {"rightarrow": "→", "longrightarrow": "→", "to": "→", "Rightarrow": "⇒", "rightleftharpoons": "⇌", "leftrightarrow": "↔", "leftarrow": "←",
             "times": "×", "cdot": "·", "div": "÷", "pm": "±", "neq": "≠", "ne": "≠", "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "approx": "≈",
             "infty": "∞", "degree": "°", "circ": "°", "Delta": "Δ", "Omega": "Ω", "Sigma": "Σ", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
             "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω",
             "land": "∧", "lor": "∨", "neg": "¬", "forall": "∀", "exists": "∃", "in": "∈", "notin": "∉", "cup": "∪", "cap": "∩", "subset": "⊂"}
_SIMBOLO = re.compile(r"\\(" + "|".join(sorted(_SIMBOLOS, key=len, reverse=True)) + r")(?![A-Za-z{_^])")
_CON_LLAVES = re.compile(r"(?<![\\\w])\\(?:[dt]?frac\{[^{}\n]{1,60}\}|sqrt(?:\[\d{1,2}\])?)\{[^{}\n]{1,60}\}")
_SUBINDICE_QUIMICO = re.compile(rf"(?<=[A-Za-z)])_\{{?(\d{{1,3}})\}}?")
_CON_GUION = re.compile(rf"(?<![\w\\{{_])\d{{0,3}}(?:{_EL}(?:_\{{?\d{{1,3}}\}}?|\d{{1,3}})?|\((?:{_EL}(?:_\{{?\d{{1,3}}\}}?|\d{{1,3}})?){{1,6}}\)(?:_\{{?\d{{1,3}}\}}?|\d{{1,3}})?){{1,10}}(?![\w{{^])")


def _con_simbolos(texto: str) -> str:
    t = _SIMBOLO.sub(lambda m: _SIMBOLOS[m.group(1)], texto)
    return re.sub(r"(?<=\S)([→⇌⇒↔←≠≤≥≈])", r" \1", re.sub(r"([→⇌⇒↔←≠≤≥≈])(?=\w)", r"\1 ", t)) if t != texto else t


def _quimica_sin_guion(renglon: str) -> str:
    """«NH_3» y «2H_{2}O» son sustancias, no variables con subíndice; un solo elemento («H_2», «S_1»), solo junto a una flecha."""
    en_reaccion = "→" in renglon or "⇌" in renglon
    return _CON_GUION.sub(lambda m: _SUBINDICE_QUIMICO.sub(r"\1", m.group(0))
                          if en_reaccion or len(set(_ELEMENTO.findall(m.group(0)))) > 1 else m.group(0), renglon)


def ordenes_sueltas(texto: Any, envolver: bool = True) -> Any:
    """El texto sin órdenes de LaTeX a la vista fuera de \\( … \\). El código y lo que ya está en LaTeX no se tocan."""
    if not isinstance(texto, str) or "\\" not in texto and "_" not in texto:
        return texto
    if (envolver and re.search(r"\\[A-Za-z]", texto) and len(texto) <= 160 and not re.search(r"\\[(\[]|[\n`$]", texto)
            and not re.search(rf"[{_L}]{{3,}}|(?i:\b(?:es|si|de|la|el|en|un|al|se|su|no|lo|da|ni)\b)", re.sub(r"\\text\{[^{}]{0,80}\}|\\[A-Za-z]+", " ", texto))):
        return f"\\({texto.strip()}\\)"               # todo él es una expresión: «4.2 \times 10^{-4}»
    trozos = _CON_CODIGO.split(texto)
    for i in range(0, len(trozos), 2):
        t = trozos[i]
        if "\\" in t:
            if envolver:
                t = _CON_LLAVES.sub(lambda m: f"\\({m.group(0)}\\)", t)
            partes = _CON_CODIGO.split(t)
            t = "".join(x if k % 2 else _con_simbolos(x) for k, x in enumerate(partes))
        if "_" in t:
            t = "\n".join(_quimica_sin_guion(r) if "_" in r else r for r in t.split("\n"))
        trozos[i] = t
    return "".join(trozos)


def reacciones(texto: Any) -> Tuple[Any, List[str]]:
    """El texto con sus reacciones químicas en LaTeX, y las sustancias que salen en ellas. El código y lo que ya está en
    LaTeX no se tocan."""
    if not isinstance(texto, str) or not re.search(r">|→|⟶|⟹|⇌|⇄|↔|=", texto):
        return texto, []
    vistas: List[str] = []
    trozos = _CON_CODIGO.split(texto)
    for i in range(0, len(trozos), 2):
        trozos[i], suyas = _reacciones_en(trozos[i])
        vistas += suyas
    return "".join(trozos), vistas


def sustancias(texto: Any, otras: Iterable[str] = ()) -> Any:
    """«H2O» → «H₂O»: las sustancias conocidas y las que salen en una reacción de la misma pregunta."""
    if not isinstance(texto, str) or not re.search(r"[A-Za-z)]\d", texto):
        return texto
    lista = {x for x in (*_CONOCIDAS, *otras) if re.search(r"\d", x)}
    patron = re.compile(r"(?<![\w(])(\d{0,3})(" + "|".join(re.escape(x) for x in sorted(lista, key=len, reverse=True)) + r")(?![\w(^])")
    trozos = _CON_CODIGO.split(texto)
    for i in range(0, len(trozos), 2):
        trozos[i] = patron.sub(lambda m: m.group(1) + m.group(2).translate(_BAJO), trozos[i])
    return "".join(trozos)


def formula_quimica(formula: str) -> str:
    """El campo «formula» si es una reacción («2H2 + O2 = 2H2O»), ya con sus \\( \\); si no, ""."""
    plana = re.sub(r"\\(?:mathrm|text|ce)\s?|[{}_]", "", re.sub(r"\\(?:long)?rightarrow|\\to(?![a-z])", "->", str(formula or "")))
    plana = re.sub(r"\\rightleftharpoons|\\leftrightarrow", "<->", plana).strip()
    nueva, vistas = _reacciones_en(" ".join(plana.split()))
    return nueva if vistas and re.fullmatch(r"\\\(\\mathrm\{.*\}\\\)", nueva) else ""


def quimica(q: Dict[str, Any], textos: List[Tuple[str, Any, Any]]) -> None:
    """Las reacciones y las sustancias de una pregunta. `textos`: (id, contenedor, clave), sin los que Moodle lee tal cual."""
    vistas: List[str] = []
    for _, c, k in textos:
        c[k], suyas = reacciones(c[k])
        vistas += suyas
    for s in re.findall(r"\\mathrm\{(.{1,400}?)\}\\\)", str(q.get("enunciado_compartido") or "") + str(q.get("enunciado") or "")):
        vistas += re.findall(_FORMULA, re.sub(r"[_{}]", "", s))
    for _, c, k in textos:
        c[k] = sustancias(c[k], vistas)
