"""
ia_gemini.py — Proveedor de IA: Gemini (Google AI Studio).

La llamada se hace directo contra la API REST con streaming (SSE), no con
el SDK: el SDK en modo REST junta toda la respuesta antes de entregarla,
así que no hay forma de saber cuántas preguntas lleva procesadas. Con SSE
las preguntas llegan a medida que se generan y la pantalla de carga puede
mostrar el avance real ("pregunta 12 de ~40, faltan ~20 s").

Aquí vive TODO lo propio de Gemini: la URL y las cabeceras, el formato del
cuerpo (systemInstruction / contents / generationConfig), la lectura del SSE,
la clasificación de los errores HTTP y de finishReason. La clave se obtiene
con credenciales.get_api_key. El resto de la app solo ve ia_proveedor.
"""

import json
import logging
import re
import threading
import time
from typing import List, Optional

import requests

import consumo
from credenciales import get_api_key
from config import GEMINI_MODEL_NAME, GEMINI_MODELO_RESPALDO, MISSING_API_KEY_MESSAGE, MODELOS_SIN_TEMPERATURA
from ia_cancelacion import ConversionCancelada, cancelacion_actual
from ia_proveedor import (
    ErrorIA, IAErrorHTTP, IACuotaError, IASaturadaError, IARechazadaError,
    IASinClaveError, IATimeoutError, IASinConexionError,
    OnTexto, ParteIA, ProveedorIA, RespuestaCortada, RespuestaIA, RespuestaVacia,
    normalizar_finish,
)

_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

logger = logging.getLogger(__name__)


# ── Errores HTTP de la API de Gemini ─────────────────────────────────────────
# Tres familias, según qué conviene hacer con cada una (ver
# ia_reintentos.generar_con_reintentos). El texto de la excepción lleva el
# cuerpo completo de la respuesta de Google: ahí vienen "Please retry in 38s"
# y el nombre de la cuota agotada ("...PerDay...").

# Nombres de siempre (los usan las pruebas y el registro de errores).
GeminiHTTPError = IAErrorHTTP
GeminiOverloadedError = IASaturadaError   # 500/502/503/504: Google saturado o con un error interno
GeminiRejectedError = IARechazadaError    # 400/401/403/404: modelo inexistente, API key inválida o petición mal formada


def _quota_retry_seconds(exc: Exception) -> float:
    """Segundos que Google pide esperar tras un 429 ("Please retry in 38.7s")."""
    m = re.search(r"retry in ([\d.]+)s", str(exc))
    return min(float(m.group(1)) + 1.0, 65.0) if m else 30.0


class GeminiQuotaError(IACuotaError):
    """429: cuota por minuto o por día agotada. Lee del cuerpo cuál de las dos
    y cuánto pide esperar Google."""

    def __init__(self, code: int, body: str):
        super().__init__(code, body, diaria="PerDay" in f"{code} {body}")
        self.espera_segundos = _quota_retry_seconds(self)


def _http_error(code: int, body: str) -> IAErrorHTTP:
    if code == 429:
        return GeminiQuotaError(code, body)
    if code in (500, 502, 503, 504):
        return IASaturadaError(code, body)
    if code in (400, 401, 402, 403, 404):   # 402: se agotó el saldo de una clave de pago
        return IARechazadaError(code, body)
    return IAErrorHTTP(code, body)


# ── Cuerpo de la petición ───────────────────────────────────────────────────

def _parte_gemini(parte: ParteIA) -> dict:
    if parte.es_imagen:
        return {"inline_data": {"mime_type": parte.mime, "data": parte.datos_b64}}
    return {"text": parte.texto}


def construir_cuerpo(partes: List[ParteIA], *, instruccion: str = "", esquema: Optional[dict] = None,
                     temperatura: float = 0.0, max_tokens: Optional[int] = None, cache: Optional[str] = None,
                     razonamiento: Optional[str] = None) -> dict:
    """El JSON que espera streamGenerateContent. Sin esquema, salida de texto;
    con esquema, JSON restringido por él (decodificación con esquema). Con `cache`, la instrucción del
    sistema ya está en el caché (Gemini no admite las dos) y `partes` es lo que va después de lo guardado."""
    config_gen: dict = {"temperature": temperatura}
    if esquema is not None:
        config_gen["responseMimeType"] = "application/json"
        config_gen["responseSchema"] = esquema
    if max_tokens is not None:
        config_gen["maxOutputTokens"] = max_tokens
    if razonamiento:
        config_gen["thinkingConfig"] = {"thinkingLevel": razonamiento}
    cuerpo = {
        "systemInstruction": {"parts": [{"text": instruccion}]},
        "contents": [{"role": "user", "parts": [_parte_gemini(p) for p in partes]}],
        "generationConfig": config_gen,
    }
    if cache:
        del cuerpo["systemInstruction"]
        cuerpo["cachedContent"] = cache
    return cuerpo


# ── Llamada REST con streaming ──────────────────────────────────────────────

def _post(url: str, headers: dict, body: dict, timeout: int):
    """requests.post que se puede abandonar al cancelar: la petición corre en
    un hilo aparte cuando hay una Cancelacion activa, porque esperar las
    cabeceras de la respuesta puede tardar bastante y no hay otra forma de
    interrumpirlo. Si se abandona, ese hilo cierra la respuesta al recibirla."""
    kwargs = dict(
        headers=headers, json=body, stream=True,
        # (conexión, lectura entre fragmentos): una respuesta que deja de
        # llegar se corta sin esperar el tope total.
        timeout=(20, min(timeout, 120)),
    )
    canc = cancelacion_actual()
    if canc is None:
        return requests.post(url, **kwargs)
    canc.comprobar()
    estado: dict = {"resp": None, "exc": None, "abandonado": False}
    lock = threading.Lock()

    def run() -> None:
        try:
            r = requests.post(url, **kwargs)
        except BaseException as exc:  # noqa: BLE001 — se re-lanza en el hilo que espera
            with lock:
                estado["exc"] = exc
            return
        with lock:
            abandonada = estado["abandonado"]
            if not abandonada:
                estado["resp"] = r
        if abandonada:
            try:
                r.close()
            except Exception:  # noqa: BLE001
                pass

    hilo = threading.Thread(target=run, daemon=True)
    hilo.start()
    while True:
        hilo.join(0.25)
        if not hilo.is_alive():
            break
        if canc.cancelada:
            with lock:
                estado["abandonado"] = True
            raise ConversionCancelada()
    if estado["exc"] is not None:
        raise estado["exc"]
    return estado["resp"]


# ── El modelo en uso (y el cambio automático si Google lo retira) ──────────
_modelo = GEMINI_MODEL_NAME
_modelo_lock = threading.Lock()


def modelo_actual() -> str:
    return _modelo


def _acepta_temperatura(modelo: str) -> bool:
    return not any(modelo.startswith(p) for p in MODELOS_SIN_TEMPERATURA)


def _modelo_retirado(exc: Exception, modelo: str) -> bool:
    """¿El 404 dice que el MODELO ya no existe? (no un caché vencido ni otra cosa)."""
    texto = str(exc)
    return (getattr(exc, "code", None) == 404 and f"models/{modelo}" in texto and "cachedContent" not in texto)


def _pasar_al_respaldo(desde: str) -> bool:
    """Cambia al modelo de respaldo (una sola vez, para todos los hilos). False si ya se estaba en él."""
    global _modelo
    with _modelo_lock:
        if _modelo != desde or desde == GEMINI_MODELO_RESPALDO:
            return _modelo != desde
        _modelo = GEMINI_MODELO_RESPALDO
    logger.warning("Gemini: el modelo %s ya no está disponible; Cátedra sigue con %s.", desde, GEMINI_MODELO_RESPALDO)
    return True


def _stream_generate(body: dict, timeout: int, on_text: OnTexto) -> RespuestaIA:
    """
    Una llamada a streamGenerateContent (SSE). Va acumulando el texto y
    llama a on_text(texto_acumulado) con cada fragmento. Los errores HTTP se
    convierten en IACuotaError / IASaturadaError / IARechazadaError para el
    manejo de reintentos de ia_reintentos.
    """
    url = f"{_API_BASE}/models/{modelo_actual()}:streamGenerateContent?alt=sse"
    deadline = time.monotonic() + timeout
    canc = cancelacion_actual()
    modelo_pedido = modelo_actual()
    clave = get_api_key()
    resp = _post(url, {"x-goog-api-key": clave, "Content-Type": "application/json"}, body, timeout)
    if resp.status_code != 200:
        try:
            body = resp.text
        finally:
            resp.close()
        raise _http_error(resp.status_code, body)
    # El stream SSE llega como "text/event-stream" sin charset, y requests
    # asume ISO-8859-1 en ese caso: las tildes salían como "Â¿CuÃ¡nto" en
    # vez de "¿Cuánto" (lo detectó tests/eval.py). La API siempre responde
    # en UTF-8.
    resp.encoding = "utf-8"
    if canc is not None:
        canc.registrar(resp.close)  # cancelar cierra la conexión y desbloquea la lectura

    text, finish, prompt_tokens, output_tokens, cached_tokens, block = "", "", 0, 0, 0, ""
    pensamiento, modelo_usado = 0, ""
    try:
        # Se parte solo por "\n" (bytes) y se decodifica a mano: con
        # decode_unicode=True, requests usa str.splitlines(), que también
        # corta en U+2028, U+2029 y U+0085 — caracteres que pueden ir dentro
        # del texto de una pregunta — y el evento JSON llegaba partido.
        for raw in resp.iter_lines(delimiter=b"\n"):
            if canc is not None:
                canc.comprobar()
            if time.monotonic() > deadline:
                raise IATimeoutError(f"La respuesta de la IA superó {timeout} s")
            line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
            line = line.rstrip("\r")
            if not line or not line.startswith("data:"):
                continue
            event = json.loads(line[5:])
            if event.get("error"):
                # Un error que llega DENTRO del stream (ya con status 200),
                # típicamente la sobrecarga del modelo a mitad de respuesta.
                err = event["error"]
                raise _http_error(int(err.get("code") or 500), json.dumps(err, ensure_ascii=False))
            block = (event.get("promptFeedback") or {}).get("blockReason") or block
            for cand in event.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    text += part.get("text", "")
                finish = cand.get("finishReason") or finish
            usage = event.get("usageMetadata") or {}
            prompt_tokens = usage.get("promptTokenCount", prompt_tokens) or prompt_tokens
            output_tokens = usage.get("candidatesTokenCount", output_tokens) or output_tokens
            cached_tokens = usage.get("cachedContentTokenCount", cached_tokens) or cached_tokens
            pensamiento = usage.get("thoughtsTokenCount", pensamiento) or pensamiento
            modelo_usado = event.get("modelVersion") or modelo_usado
            if on_text:
                on_text(text)
    except ConversionCancelada:
        raise
    except Exception:
        # Cancelar cierra la conexión y la lectura falla con un error
        # cualquiera: eso no es un fallo que reintentar.
        if canc is not None and canc.cancelada:
            raise ConversionCancelada() from None
        raise
    finally:
        if canc is not None:
            canc.quitar(resp.close)
        resp.close()
        # Lo que Google ya generó se cobra aunque la respuesta falle o se cancele. El precio es el del modelo que
        # Google dice haber usado; sin ese dato se anotan solo los tokens.
        if prompt_tokens or output_tokens or pensamiento:
            if modelo_usado and modelo_usado.split("/")[-1] != modelo_pedido:
                logger.info("Gemini: se pidió %s y contestó %s.", modelo_pedido, modelo_usado)
            consumo.registrar(modelo=modelo_usado.split("/")[-1], entrada=prompt_tokens, salida=output_tokens,
                              pensamiento=pensamiento, cache=cached_tokens, clave=clave or "")

    if not text:
        # Bloqueo de seguridad, respuesta vacía, etc.: cuenta como un intento
        # fallido más y se reintenta.
        raise RespuestaVacia(finish, block)
    if not finish:
        # El stream terminó sin finishReason: la conexión se cortó a mitad
        # de la respuesta. Sin esto, el texto truncado llegaba al parser
        # como un JSON mal formado ("Expecting value: line 50…").
        raise RespuestaCortada(f"La respuesta de la IA llegó cortada ({len(text)} caracteres)")
    return RespuestaIA(text=text, finish_reason=normalizar_finish(finish),
                       prompt_tokens=prompt_tokens, output_tokens=output_tokens, cached_tokens=cached_tokens)


# Cachés abiertos: nombre → (cuándo, tokens, modelo, segundos que dura), para anotar lo que costó guardarlos.
_caches_abiertos: dict = {}


class GeminiProveedor(ProveedorIA):
    nombre = "gemini"

    def comprobar_listo(self) -> None:
        if not get_api_key():
            raise IASinClaveError(MISSING_API_KEY_MESSAGE)

    def generar(self, partes: List[ParteIA], *, instruccion: str = "", esquema: Optional[dict] = None,
                temperatura: float = 0.0, max_tokens: Optional[int] = None, stream: bool = True,
                on_texto: OnTexto = None, timeout: int = 180, cache: Optional[str] = None,
                razonamiento: Optional[str] = None) -> RespuestaIA:
        # `stream` se ignora: Gemini siempre se lee por SSE (también es lo que
        # permite cancelar y mostrar el avance).
        modelo = modelo_actual()
        body = construir_cuerpo(partes, instruccion=instruccion, esquema=esquema,
                                temperatura=temperatura, max_tokens=max_tokens, cache=cache, razonamiento=razonamiento)
        if not _acepta_temperatura(modelo):
            body["generationConfig"].pop("temperature", None)
        try:
            try:
                return _stream_generate(body, timeout, on_texto)
            except IARechazadaError as exc:
                if razonamiento and getattr(exc, "code", None) == 400 and "hinking" in str(exc):
                    body["generationConfig"].pop("thinkingConfig", None)     # un modelo que no lo admite: sin él
                    return _stream_generate(body, timeout, on_texto)
                # Google retiró el modelo: se sigue con el de respaldo (sin `temperature` si no la acepta) y la
                # misma petición se repite una vez. Un caché del material es del modelo viejo: va sin él.
                if not _modelo_retirado(exc, modelo) or not _pasar_al_respaldo(modelo):
                    raise
                if cache:            # el caché es del modelo viejo: Cato repite sin él (recibe un 502)
                    raise
                body = construir_cuerpo(partes, instruccion=instruccion, esquema=esquema,
                                        temperatura=temperatura, max_tokens=max_tokens, razonamiento=razonamiento)
                if not _acepta_temperatura(modelo_actual()):
                    body["generationConfig"].pop("temperature", None)
                return _stream_generate(body, timeout, on_texto)
        except (ErrorIA, ConversionCancelada):
            raise
        except requests.exceptions.ReadTimeout as exc:
            # La IA (o la conexión) dejó de responder a tiempo.
            raise IATimeoutError(str(exc)) from exc
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
            # Sin internet (o Google inalcanzable): no es «servicio saturado».
            raise IASinConexionError(str(exc)) from exc

    # ── Caché explícito (cachedContents) ────────────────────────────────────
    # Medido con gemini-3.1-flash-lite (2-dic-2026): el caché implícito se rompe si cambia el esquema JSON
    # entre llamadas (cada paso de Cato tiene el suyo); el explícito no, y lee del caché el material entero.

    def crear_cache(self, partes: List[ParteIA], *, instruccion: str = "", segundos: int = 600) -> Optional[str]:
        clave = get_api_key()
        if not clave:
            return None
        cuerpo = {
            "model": f"models/{modelo_actual()}", "ttl": f"{int(segundos)}s",
            "systemInstruction": {"parts": [{"text": instruccion}]},
            "contents": [{"role": "user", "parts": [_parte_gemini(p) for p in partes]}],
        }
        try:
            r = _post(f"{_API_BASE}/cachedContents", {"x-goog-api-key": clave, "Content-Type": "application/json"},
                      cuerpo, 60)
            try:
                if r.status_code != 200:
                    logger.info("Gemini: no se creó el caché del material (%s).", r.status_code)
                    return None
                datos = r.json() or {}
                nombre = datos.get("name")
                tokens = (datos.get("usageMetadata") or {}).get("totalTokenCount") or 0
            finally:
                r.close()
            if not (isinstance(nombre, str) and nombre.startswith("cachedContents/")):
                return None
            _caches_abiertos[nombre] = (time.monotonic(), tokens, modelo_actual(), segundos)
            return nombre
        except ConversionCancelada:
            raise
        except Exception as exc:  # noqa: BLE001 — es solo un ahorro
            logger.info("Gemini: no se creó el caché del material: %s", type(exc).__name__)
            return None

    def borrar_cache(self, nombre: str) -> None:
        if not (isinstance(nombre, str) and re.fullmatch(r"cachedContents/[A-Za-z0-9_-]+", nombre)):
            return
        abierto = _caches_abiertos.pop(nombre, None)
        if abierto:
            desde, tokens, modelo, dura = abierto
            consumo.registrar_almacen(modelo=modelo, tokens=tokens, segundos=min(time.monotonic() - desde, dura),
                                      clave=get_api_key() or "")
        try:
            requests.delete(f"{_API_BASE}/{nombre}", headers={"x-goog-api-key": get_api_key()}, timeout=15).close()
        except Exception as exc:  # noqa: BLE001 — si no se borra, Google lo borra al vencer
            logger.info("Gemini: no se borró el caché del material: %s", type(exc).__name__)
