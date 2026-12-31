"""
revision_visual.py — mira TODAS las pantallas de Cátedra en los motores de la app: WebKit (macOS) y Chromium (Windows).

En Chrome no se ven los fallos de WebKit: con la 3.30 salieron unos botones encimados y una celda que desaparecía al
sombrear la tabla. Esto abre la interfaz en un WKWebView de verdad, recorre las pantallas en 8 ventanas (de la mínima a
un monitor ultrapanorámico, con la escala que pone la app: launcher.escala_para), en claro y en oscuro, y avisa de
textos o controles encimados, textos cortados o fuera de su caja, páginas más anchas que la ventana, poco contraste y
errores de JavaScript (lo mide revision_visual.js). Con --capturas deja además las imágenes: el
detector no sustituye a mirarlas.

No llama a Gemini. GitHub la corre en los dos motores al subir un cambio de la interfaz (.github/workflows/pantallas.yml)
y guarda las capturas. A mano:

    backend/venv/bin/python tests/revision_visual.py [--capturas CARPETA] [grupo…]

  · En macOS usa WebKit, con el pyobjc que ya trae pywebview. En los demás sistemas, o con --chromium, usa Edge o Chrome
    (el motor de la ventana de Windows) con Playwright, que no es del proyecto: `pip install playwright`.
  · Si la demostración (`demo-manual`, puerto 8794; datos inventados) no está en marcha, la enciende y la apaga.
  · Con --capturas deja además un indice.html para verlas juntas. --a-la-vez N cambia cuántos recorridos corren a la vez.
Sale con 1 si encuentra algo.
"""
import base64
import collections
import contextlib
import html
import itertools
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

AQUI = os.path.dirname(os.path.abspath(__file__))
PUERTO = 8794
URL = f'http://127.0.0.1:{PUERTO}/#t=prueba-local'
sys.path[:0] = [os.path.dirname(AQUI), os.path.join(os.path.dirname(AQUI), 'backend')]
from launcher import escala_para  # noqa: E402

# La mínima · angostas · un portátil al 125 % · corrientes · 2560 × 1440 · 21:9 (el monitor, no la página: lleva su escala)
VENTANAS = [(500, 480), (640, 720), (800, 650), (1093, 540), (1000, 720), (1320, 820), (2560, 1369), (3440, 1369)]
CON_FOTO = (500, 1000, 1093, 2560, 3440)

if sys.platform == 'darwin':
    import objc
    from AppKit import *        # noqa: F403
    from Foundation import *    # noqa: F403
    from WebKit import *        # noqa: F403

    BOTON = [0]

    class NSEvent(objc.Category(NSEvent)):       # WebKit pregunta al sistema qué botón está pulsado  # noqa: F405
        @classmethod
        def pressedMouseButtons(cls): return BOTON[0]

    class _Ventana(NSWindow):  # noqa: F405
        def isKeyWindow(self): return True
        def isMainWindow(self): return True
        def canBecomeKeyWindow(self): return True


# ruff: noqa: E701, E702, F405
class WK:
    """Una ventana con WKWebView detrás del escritorio, con ratón y teclado de verdad."""
    def __init__(s, ancho=1200, alto=800):
        global _app
        _app = NSApplication.sharedApplication(); _app.setActivationPolicy_(1)
        cfg = WKWebViewConfiguration.alloc().init()
        cfg.setWebsiteDataStore_(WKWebsiteDataStore.nonPersistentDataStore())
        js = "window.__err=[];addEventListener('error',e=>__err.push(String(e.message)+' '+e.filename+':'+e.lineno));addEventListener('unhandledrejection',e=>__err.push('promesa '+(e.reason&&e.reason.stack||e.reason)));" \
             "{const o=console.error;console.error=(...a)=>{__err.push('console '+a.join(' '));o(...a)}}"
        cfg.userContentController().addUserScript_(WKUserScript.alloc().initWithSource_injectionTime_forMainFrameOnly_(js, 0, True))
        r = NSMakeRect(0, 0, ancho, alto)
        s.win = _Ventana.alloc().initWithContentRect_styleMask_backing_defer_(r, 0, 2, False)
        s.win.setReleasedWhenClosed_(False); s.win.setLevel_(-2147483000);  # detrás del fondo del escritorio
        s.v = WKWebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, ancho, alto), cfg)
        try: s.v._setWindowOcclusionDetectionEnabled_(False)
        except Exception: pass
        s.win.setContentView_(s.v); s.win.orderFrontRegardless(); s.win.makeFirstResponder_(s.v)
        s.alto, s.ancho = alto, ancho; s.n = 0
    def gira(s, seg):
        fin = time.time() + seg
        while time.time() < fin:
            e = _app.nextEventMatchingMask_untilDate_inMode_dequeue_(0xFFFFFFFFFFFFFFFF, NSDate.dateWithTimeIntervalSinceNow_(0.01), NSDefaultRunLoopMode, True)
            if e: _app.sendEvent_(e)
    def _hasta(s, caja, seg=20):
        fin = time.time() + seg
        while not caja and time.time() < fin: s.gira(0.005)
        if not caja: raise TimeoutError('sin respuesta')
        return caja[0]
    def abre(s, url, seg=1.5):
        s.v.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url))); s.gira(0.4)
        fin = time.time() + 20
        while s.v.isLoading() and time.time() < fin: s.gira(0.05)
        s.gira(seg)
    def js(s, codigo, seg=30):
        """Cuerpo de una función async; devuelve lo que haga return."""
        caja = []
        s.v.callAsyncJavaScript_arguments_inFrame_inContentWorld_completionHandler_(
            "const __r = await (async()=>{" + codigo + "})(); return JSON.stringify(__r === undefined ? null : __r)", {}, None, WKContentWorld.pageWorld(), lambda r, e: caja.append((r, e)))
        r, e = s._hasta(caja, seg)
        if e: raise RuntimeError(str(e.userInfo().get('WKJavaScriptExceptionMessage') or e))
        return json.loads(r)
    def foto(s, ruta):
        caja = []
        c = WKSnapshotConfiguration.alloc().init(); c.setAfterScreenUpdates_(True)
        s.v.takeSnapshotWithConfiguration_completionHandler_(c, lambda im, e: caja.append((im, e)))
        im, e = s._hasta(caja)
        rep = NSBitmapImageRep.imageRepWithData_(im.TIFFRepresentation())
        rep.representationUsingType_properties_(4, {}).writeToFile_atomically_(ruta, True)
    def _raton(s, tipo, x, y, clics=1, mod=0):
        s.n += 1; BOTON[0] = 1 if tipo in (1, 6) else 0
        e = NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            tipo, NSMakePoint(x, s.alto - y), mod, NSProcessInfo.processInfo().systemUptime(), s.win.windowNumber(), None, s.n, clics, 1.0 if tipo in (1, 6) else 0.0)
        {1: s.v.mouseDown_, 2: s.v.mouseUp_, 5: s.v._simulateMouseMove_, 6: s.v.mouseDragged_}[tipo](e); s.gira(0.03)
    def clic(s, x, y, veces=1, mod=0):
        s._raton(5, x, y)
        for k in range(1, veces + 1): s._raton(1, x, y, k, mod); s._raton(2, x, y, k, mod)
        s.gira(0.12)
    def arrastra(s, x1, y1, x2, y2, pasos=12, suelta=True):
        s._raton(5, x1, y1); s._raton(1, x1, y1)
        for k in range(1, pasos + 1): s._raton(6, x1 + (x2 - x1) * k / pasos, y1 + (y2 - y1) * k / pasos)
        if suelta: s._raton(2, x2, y2)
        s.gira(0.15)
    def centro(s, sel):
        return s.js("const e=document.querySelector(%s); if(!e) throw new Error('no existe '+%s); e.scrollIntoView({block:'center'}); await new Promise(r=>setTimeout(r,250)); const r=e.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2,r.x,r.y,r.width,r.height]" % (json.dumps(sel), json.dumps(sel)))
    def toca(s, sel):
        c = s.centro(sel); s.clic(c[0], c[1]); return c
    def tecla(s, car, codigo=0, mod=0):
        for t in (10, 11):
            e = NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                t, NSMakePoint(0, 0), mod, NSProcessInfo.processInfo().systemUptime(), s.win.windowNumber(), None, car, car, False, codigo)
            if t == 10:
                if mod & (1 << 20) and s.v.performKeyEquivalent_(e): pass
                else: s.v.keyDown_(e)
            else: s.v.keyUp_(e)
            s.gira(0.02)
        s.gira(0.04)
    def escribe(s, t):
        for c in t: s.tecla(c)
    def errores(s): return s.js("return window.__err")
    def medida(s, ancho, alto, escala):
        r = NSMakeRect(0, 0, ancho, alto); s.win.setFrame_display_(r, True); s.v.setFrame_(r); s.v.setPageZoom_(escala); s.ancho, s.alto = ancho, alto


class CR:
    """Lo mismo en Chromium, el motor de la ventana de Windows (WebView2), a densidad 1 como un monitor corriente."""
    def __init__(s, ancho=1200, alto=800):
        from playwright.sync_api import sync_playwright
        s.pw = sync_playwright().start()
        s.nav = s.pw.chromium.launch(channel='msedge' if sys.platform == 'win32' else 'chrome')
        s.pag = s.nav.new_page(); s.cdp = s.pag.context.new_cdp_session(s.pag); s.err = []
        s.pag.on('pageerror', lambda e: s.err.append(str(e)))
        s.pag.on('console', lambda m: s.err.append('console ' + m.text) if m.type == 'error' else None)
        s.medida(ancho, alto, 1)
    def cierra(s): s.nav.close(); s.pw.stop()
    def gira(s, seg): s.pag.wait_for_timeout(seg * 1000)
    def abre(s, url, seg=1.5): s.pag.goto(url); s.gira(seg)
    def js(s, codigo, seg=30):
        return json.loads(s.pag.evaluate("async () => { const __r = await (async()=>{" + codigo + "})(); return JSON.stringify(__r === undefined ? null : __r) }"))
    def foto(s, ruta):
        with open(ruta, 'wb') as f: f.write(base64.b64decode(s.cdp.send('Page.captureScreenshot', {'format': 'png'})['data']))
    def _raton(s, tipo, x, y, clics=1, mod=0):
        r = s.pag.mouse
        if tipo in (5, 6): r.move(x, y)
        elif tipo == 1: r.down(click_count=clics)
        else: r.up(click_count=clics)
        s.gira(0.03)
    def tecla(s, car, codigo=0, mod=0):
        if car == '\x1b': s.pag.keyboard.press('Escape')
        else: s.pag.keyboard.type(car)
        s.gira(0.04)
    clic, centro, toca, escribe = WK.clic, WK.centro, WK.toca, WK.escribe
    def errores(s): return list(s.err)
    def medida(s, ancho, alto, escala):
        s.ancho, s.alto = ancho, alto
        s.cdp.send('Emulation.setDeviceMetricsOverride', {'width': round(ancho / escala), 'height': round(alto / escala), 'deviceScaleFactor': escala, 'mobile': False})


MOTOR = CR if sys.platform != 'darwin' or os.environ.get('REVISION_CHROMIUM') else WK


# ── El documento de prueba: tablas, fórmulas, código, listas y los ocho tipos ──
def _tabla(filas,enc=True,cls="table table-bordered table-sm w-auto"):
    r=''
    for i,f in enumerate(filas):
        t='th scope="col"' if enc and i==0 else 'td'
        r+='<tr>'+''.join(f'<{t}>{c}</{t[:2]}>' for c in f)+'</tr>'
    return f'<table class="{cls}" border="1"><tbody>{r}</tbody></table>'
def _q(tipo,nombre,texto,resto): return f'<question type="{tipo}"><name><text>{nombre}</text></name><questiontext format="html"><text><![CDATA[{texto}]]></text></questiontext><defaultgrade>10</defaultgrade>{resto}</question>'
def _op(fr,t): return f'<answer fraction="{fr}" format="html"><text><![CDATA[{t}]]></text></answer>'
T1=_tabla([['Tipo de Usuario','Frecuencia','Prioridad'],['Primario','Frecuente','Eficiencia'],['Secundario','Ocasional','']],cls="table table-bordered table-sm")
T2=_tabla([['Mes','Piezas','\\(\\frac{x^2}{\\sqrt{y+1}}\\)'],['Enero','<strong>45</strong>','<code>print(x)</code>'],['Febrero con un nombre muy largo que ocupa','49','<em>nota</em> con <u>subrayado</u>']])
T8=_tabla([['Columna número '+str(i) for i in range(1,9)]]+[[f'dato {f}.{c}' for c in range(1,9)] for f in range(6)])
_PREGUNTAS=[
 _q('multichoice','P1','<p>Un gerente de supermercado utiliza el sistema administrativo de ventas una vez al mes para descargar un reporte, mientras que el personal de caja lo usa diariamente.</p>'+T1+'<p>Considerando el uso mensual del gerente, ¿qué prioridad de diseño debe tener la interfaz para este usuario?</p>','<single>true</single>'+_op(100,'Facilidad de aprendizaje')+_op(0,'<strong>Eficiencia</strong> en \\(\\sqrt{x}\\)')+_op(0,'<pre><code>x = 1\nprint(x)</code></pre>')+_op(0,'Densidad visual')),
 _q('multichoice','P2','<p>Observa la tabla con \\(\\int_0^1 \\frac{a+b}{c}\\,dx\\) y contesta:</p>'+T2,'<single>true</single>'+_op(100,'45')+_op(0,'49')),
 _q('truefalse','P3','<p>El programa imprime 3:</p><pre><code>def f(x):\n    return x + 1\nprint(f(2))</code></pre><ul><li>uno</li><li><strong>dos</strong></li></ul>',_op(100,'true')+_op(0,'false')),
 _q('essay','P4','<p>Explica la tabla ancha.</p>'+T8,''),
 _q('matching','P5','<p>Relaciona</p>','<subquestion format="html"><text><![CDATA[<p><strong>Francia</strong></p>]]></text><answer><text>París</text></answer></subquestion><subquestion format="html"><text><![CDATA[<p>Italia</p>]]></text><answer><text>Roma</text></answer></subquestion><subquestion format="html"><text><![CDATA[<p>\\(E=mc^2\\)</p>]]></text><answer><text>Energía</text></answer></subquestion>'),
 _q('shortanswer','P6','<p>¿Qué órgano <em>bombea</em> la sangre?</p>',_op(100,'corazón')),
 _q('numerical','P7','<p>Calcula \\(v = \\frac{d}{t}\\) con d = 10 m y t = 4 s.</p>','<answer fraction="100"><text>2.5</text><tolerance>0</tolerance></answer>'),
 '<question type="cloze"><name><text>P8</text></name><questiontext format="html"><text><![CDATA[<p>El agua <strong>hierve</strong> a {1:MULTICHOICE:=100~50~20} grados, se congela a {1:MULTICHOICE:=0~10~5} y el hielo es agua en estado {1:SHORTANSWER:=sólido}.</p>]]></text></questiontext></question>',
 _q('ordering','P9','<p>Ordena las fases de la mitosis.</p>','<layouttype>VERTICAL</layouttype><selecttype>ALL</selecttype><gradingtype>ABSOLUTE_POSITION</gradingtype>'+''.join(_op(k,t) for k,t in enumerate(('<p>Profase</p>','<p><strong>Metafase</strong>: los cromosomas se alinean en el centro de la célula, a la misma distancia de los dos polos, y quedan unidos al huso</p>','<p>Anafase, con \\(2n = 46\\)</p>','<p>Telofase</p>'),1))),
]
XML='<?xml version="1.0" encoding="UTF-8"?><quiz>'+''.join(_PREGUNTAS)+'</quiz>'


# ── Moverse por la aplicación ──
def vis(sel): return "(e=>e&&e.getClientRects().length)(document.querySelector(%s))" % json.dumps(sel)


class Pantallas:
    def __init__(s, tema, carpeta):
        s.tema, s.carpeta, s.hallazgos, s.errores = tema, carpeta, collections.OrderedDict(), []
        s.detector = open(os.path.join(AQUI, 'revision_visual.js'), encoding='utf-8').read()
        s.w = None; s.nueva()

    def nueva(s):
        if s.w: s.cierra()
        w = s.w = MOTOR(1000, 720)
        w.abre(URL); w.js("localStorage.clear();localStorage.setItem('conversor.tema','%s')" % ('dark' if s.tema == 'oscuro' else 'light'))
        w.abre('about:blank', 0.2); w.abre(URL)
        s.w.js("document.documentElement.dataset.theme='%s'" % ('dark' if s.tema == 'oscuro' else 'light'))

    def cierra(s):
        s.errores += s.w.errores()
        if MOTOR is CR: s.w.cierra()
        s.w = None

    def js(s, codigo): return s.w.js(codigo)
    def pausa(s, seg): s.w.gira(seg)
    def toca(s, sel): s.w.toca(sel)
    def escape(s): s.w.tecla('\x1b', 53); s.w.gira(.5)
    def pulsa(s, texto, donde='document'):
        s.js("const b=[...%s.querySelectorAll('button')].filter(b=>b.getClientRects().length&&%s.test(b.textContent));if(!b.length)throw new Error('no hay botón '+%s);b[0].click()" % (donde, texto, json.dumps(texto)))
        s.pausa(.8)
    def espera(s, cond, seg=30):
        if not s.w.js("const f=performance.now()+%d;while(performance.now()<f){if(%s)return true;await new Promise(r=>setTimeout(r,60))}return false" % (seg * 1000, cond), seg + 10):
            raise TimeoutError(cond)
        s.pausa(.35)
    def pon(s, sel, texto):
        s.js("const e=document.querySelector(%s);e.value=%s;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))" % (json.dumps(sel), json.dumps(texto)))
    def archivo(s, sel, nombre, tipo, texto):
        s.js("const d=new DataTransfer();d.items.add(new File([%s],%s,{type:%s}));const i=document.querySelector(%s);i.files=d.files;i.dispatchEvent(new Event('change',{bubbles:true}))" % tuple(json.dumps(x) for x in (texto, nombre, tipo, sel)))
    def talla(s, ancho, alto):
        s.w.medida(ancho, alto, escala_para(ancho, alto)); s.pausa(.35)

    def mira(s, nombre):
        s.js("document.querySelectorAll('.asistente-burbuja').forEach(e=>e.style.display='none');document.querySelectorAll('.driver-popover,.driver-overlay').forEach(e=>e.remove())")
        for ancho, alto in VENTANAS:
            s.talla(ancho, alto)
            for h in s.js(s.detector): s.hallazgos.setdefault(tuple(h), []).append(f'{nombre} a {ancho} px')
            if s.carpeta and ancho in CON_FOTO: s.w.foto(os.path.join(s.carpeta, f'{nombre}-{ancho}-{s.tema}.png'))
        s.talla(1000, 720)

    def abre_xml(s):
        s.toca('#inicio-xml'); s.espera(vis('#panel-upload')); s.archivo('#file-input', 'prueba.xml', 'text/xml', XML); s.pausa(.6)
    def al_editor(s):
        s.abre_xml(); s.toca('#btn-convert'); s.espera(vis('#panel-editor .editor-card'), 40); s.pausa(1.2)
    def a_exportar(s):
        s.al_editor(); s.toca('#btn-generate-xml'); s.espera(vis('#panel-success')); s.pausa(1)
    def a_cato(s):
        s.toca('#inicio-cero'); s.espera(vis('#nuevo-nombre')); s.pon('#nuevo-nombre', 'Quiz 1 de Ciencias')
        s.toca("[data-accion='abrirCatedraIA']"); s.espera(vis('#ia-siguiente'))
        s.archivo('#ia-archivo', 'ciclo-del-agua.txt', 'text/plain', open(os.path.join(AQUI, 'cato_grabaciones/materiales/ciclo-del-agua.txt'), encoding='utf-8').read())
        s.espera(vis('.ia-archivo.es-listo')); s.toca("label:has(input[name='evaluacion'][value='Quiz'])")
    def sigue(s): s.toca('#ia-siguiente')


# ── Los recorridos: uno por grupo, cada uno en su proceso ──
def cato(p):
    p.mira('inicio'); p.a_cato(); p.mira('cato-1'); p.sigue(); p.espera(vis('#ia-temas .ia-tema-nombre'))
    p.pon('#ia-tema-nuevo', 'Un tema que agrego yo con un nombre bastante largo'); p.toca('#ia-tema-agregar'); p.mira('cato-2')
    p.sigue(); p.espera(vis('#ia-cantidad')); p.pon('#ia-idea', 'que en los problemas se vea la fórmula'); p.toca('#ia-idea-agregar'); p.pausa(1.5)
    p.js("[...document.querySelectorAll(\"input[name='tipos']\")].pop().click();document.querySelectorAll('#vista-ia details').forEach(d=>d.open=true)")
    p.js("document.querySelector('#ia-recursos').scrollIntoView()"); p.mira('cato-3')
    # «Ordenar» solo entra si se pide: su contador y, en los detalles, cuántos elementos lleva.
    p.js("document.querySelector('[data-contar=ia-cant-ordering]:not([data-delta^=\"-\"])').click()"); p.pausa(.3)
    p.js("document.querySelectorAll('.ia-forma-tipo:not([data-forma-tipo=ordering])').forEach(e=>e.style.display='none');document.querySelector('#ia-forma-ordering_elementos').scrollIntoView({block:'center',behavior:'instant'})"); p.mira('cato-3-forma')

def cato_crea(p):
    p.a_cato(); p.sigue(); p.espera(vis('#ia-temas .ia-tema-nombre')); p.sigue(); p.espera(vis('#ia-cantidad')); p.sigue(); p.espera(vis('.ia-linea-idea'), 40)
    p.mira('cato-4'); p.js("document.querySelector('.ia-linea-supuesto')?.scrollIntoView({block:'center'})"); p.pausa(.4); p.mira('cato-4-datos'); p.pulsa('/^\\s*Crear la eval/', "document.querySelector('#vista-ia')"); p.espera(vis('#panel-editor .editor-card'), 40); p.pausa(1.5)
    p.pulsa('/Más con Cato/'); p.mira('mas-con-cato'); p.js("document.querySelector('.tipo-nuevo[data-accion=abrirCatedraIA]').click()"); p.pausa(1); p.mira('cato-agrega')

def sin_marcar(p):
    """Lo que Cato no pudo confirmar llega sin respuesta (3.36): las siete clases salen «Incompleta», con su motivo, y no hay XML."""
    p.toca('#inicio-cero'); p.espera(vis('#panel-editor'))
    p.js("""const {renderEditor}=await import('/js/editor/tarjetas.js'),D='no pude confirmar la que había elegido (dos formas de resolverla dan resultados distintos: 3 y 4)';
      const q=(num,type,data)=>({num,type,points:1,data:{creada_ia:true,avisos_ia:['Marca tú la respuesta: '+D],...data}}),o={A:'Dos pasadas',B:'Tres pasadas',C:'Cuatro pasadas',D:'Cinco pasadas'};
      const v=t=>({type:t,answer:''});
      renderEditor({questions:[q(1,'multichoice',{stem:'¿Cuántas pasadas hace este código con la lista [4, 3, 2, 1]?',options:o}),q(2,'truefalse',{stem:'La inserción directa es siempre más rápida.'}),
        q(3,'shortanswer',{stem:'¿Cómo se llama el elemento que divide la lista?'}),q(4,'numerical',{stem:'¿Cuántas comparaciones hace en total?'}),
        q(5,'matching',{stem:'Relaciona cada método con lo que hace.',col_a:{1:'Burbuja',2:'Selección'},col_b:{a:'Compara vecinos',b:'Busca el menor',c:'Divide la lista'}}),
        q(6,'cloze',{text:'La búsqueda [A: binaria / lineal] exige una lista ordenada.'}),q(7,'ordering',{stem:'Pon en orden los pasos.',items:{a:'Elegir el pivote',b:'Partir la lista',c:'Ordenar cada parte'}})],
        answer_key:{1:v('multichoice'),2:v('truefalse'),3:v('shortanswer'),4:v('numerical'),5:{...v('matching'),pairs:{}},6:{...v('cloze'),huecos:[{letra:'A',options:['binaria','lineal'],correct_idx:[]}]},7:v('ordering')},
        catedra_ia:{creadas:7,para_revisar:7,comprobadas:{total:7,confirmadas:0,sin_marcar:7,cambiadas:0}}},{nuevo:true});return 1"""); p.pausa(1)
    faltan = p.js("return [...document.querySelectorAll('.editor-card')].filter(c=>!c.querySelector('.card-issues')?.textContent.trim()||!/Marca tú la respuesta/.test(c.textContent)).map(c=>c.dataset.type||c.className)")
    if faltan or p.js("return document.querySelectorAll('.editor-card').length") != 7: p.hallazgos.setdefault(('Sin marcar', f'no sale incompleta o sin su motivo: {faltan}'), []).append('editor')
    p.mira('cato-sin-marcar'); p.js("document.querySelectorAll('.editor-card')[4].scrollIntoView({block:'start'})"); p.pausa(.4); p.mira('cato-sin-marcar-2')

def esperas(p):
    """La barra por etapas (avance.js) en sus esperas. Se manejan los mismos módulos de la app con avances inventados."""
    p.js("const m=n=>import('/static/js/'+n);[window._g,window._n,window._s]=await Promise.all([m('progreso.js'),m('navegacion.js'),m('subida.js')]);return 1")
    p.js("_n.showPanel('progress');_g.startProgress('images');_g.onProgressStage({key:'extract',message:'Leyendo el documento…'})"); p.pausa(1.2); p.mira('espera-leer')
    p.js("_g.onProgressStage({key:'ai',message:'Ordenando preguntas y respuestas con IA…',expected:128});window._ahora=Date.now;Date.now=()=>_ahora()+6e4;_g.onProgressCount({done:70,expected:128})"); p.pausa(1.2); p.mira('espera-ordenar')
    p.js("_g.onProgressStage({key:'queue',message:'Hay otras conversiones en curso: la tuya empieza en cuanto se libere un lugar…'})"); p.pausa(.3); p.mira('espera-en-cola')
    p.js("_g.onProgressStage({key:'review',message:'Revisando respuestas y marcas del documento…'});Date.now=()=>_ahora()+4e5"); p.pausa(1.2); p.mira('espera-tarda-mucho')
    p.js("Date.now=_ahora;_g.stopProgress(true)"); p.pausa(1.2); p.mira('espera-lista')
    p.js("_g.progresoBreve('Generando el archivo XML','Verificando cada pregunta y armando el archivo…')"); p.pausa(1); p.mira('espera-xml'); p.js("_g.stopProgress(false)")
    p.js("_n.showPanel('upload')"); p.archivo('#file-input', 'Evaluación con muchas imágenes.pdf', 'application/pdf', '%PDF-1.4'); p.pausa(.4)
    p.js("window._b=_s.barraDeSubida({size:6e7});_b.progreso(2.4e7,6e7)"); p.pausa(1); p.mira('espera-subir')
    p.js("_b.revisando()"); p.pausa(1.5); p.mira('espera-subir-revisar'); p.js("_b.fin()")

def editor(p):
    p.al_editor(); p.js("document.querySelectorAll('.editor-card details').forEach(d=>d.open=true)"); p.toca('.cr-campo table td'); p.mira('editor-tabla')
    for i, t in enumerate(('letra', 'parrafo', 'insertar', 'evaluacion')):
        p.js("document.querySelectorAll('.cinta [role=tab]')[%d].click()" % i); p.pausa(.3); p.mira('cinta-' + t)
    # «Completar» con un espacio que se escribe, sin las demás preguntas ni los otros espacios.
    p.js("document.activeElement.blur();document.querySelectorAll('.editor-card, .cloze-blank-card').forEach(c=>{if(!c.querySelector('.cloze-escrita'))c.style.display='none'});document.querySelector('.cloze-escrita').scrollIntoView({block:'center'})"); p.pausa(.4); p.mira('espacio-de-escribir')
    # De elegir a escribir se quitan opciones escritas por el docente: «Deshacer» las devuelve con su marca.
    ESPACIO = "const c=[...document.querySelectorAll('.cloze-blank-card')].filter(x=>!x.querySelector('.cloze-escrita'))[0];return c?[[...c.querySelectorAll('.cloze-option-input')].map(x=>x.value),[...c.querySelectorAll('.cloze-option-row input:not([type=text])')].map(x=>x.checked)]:null"
    antes = p.js(ESPACIO); p.js("document.querySelector('[data-accion=clozeEscribir]').click()"); p.pausa(.4); escrito = p.js(ESPACIO)
    p.js("document.querySelector('.toast-action').click()"); p.pausa(.4); luego = p.js(ESPACIO)
    if not antes or escrito == antes or luego != antes: p.hallazgos.setdefault(('«Que la escriba el estudiante» no se deshizo', f'{antes} → {escrito} → {luego}'), []).append('editor')

def imagenes(p):
    """La pestaña «Imagen» de la cinta sale sola al pegar, agregar o tocar una imagen, como «Tabla» (3.34)."""
    def quiere(cond, que):
        if not p.js('return !!(%s)' % cond): p.hallazgos.setdefault(('Imágenes en el editor', que), []).append('editor')
    ABIERTA = "document.querySelector('#cinta-tab-imagen').getAttribute('aria-selected')==='true'"
    CERRADA = "document.querySelector('#cinta-tab-imagen').hidden&&document.querySelector('#cinta-tab-letra').getAttribute('aria-selected')==='true'"
    PEGA = ("const c=document.createElement('canvas');c.width=%d;c.height=%d;const x=c.getContext('2d');x.fillStyle='#dbeafe';x.fillRect(0,0,c.width,c.height);x.strokeStyle='#0369a1';x.lineWidth=8;x.strokeRect(6,6,c.width-12,c.height-12);x.fillStyle='#0f172a';x.font='40px sans-serif';x.fillText('Figura',30,70);"
            "const b=await new Promise(r=>c.toBlob(r)),d=new DataTransfer();d.items.add(new File([b],'captura.png',{type:'image/png'}));%s"
            "const e=new ClipboardEvent('paste',{bubbles:true,cancelable:true});Object.defineProperty(e,'clipboardData',{value:d});document.activeElement.dispatchEvent(e);await new Promise(r=>setTimeout(r,900))")
    ULTIMA = "[...document.querySelectorAll('.q-image')].pop()"
    p.toca('#inicio-cero'); p.espera(vis('#panel-editor'))
    p.js("[...document.querySelectorAll('.tipo-nuevo')].filter(b=>b.getClientRects().length&&/m[uú]ltiple/i.test(b.textContent))[0].click()"); p.pausa(.8)
    p.toca('.editor-card .cr-campo [contenteditable]'); p.w.escribe('Observe la figura'); p.pausa(.3)
    p.js(PEGA % (900, 500, "d.setData('text/plain','texto de Word');"))
    quiere("!document.querySelector('.q-image')", 'con texto en el portapapeles manda el texto')
    p.js(PEGA % (900, 500, ''))
    quiere("document.querySelectorAll('.editor-card .q-image').length===1", 'pegar una imagen la agrega a la pregunta')
    quiere(ABIERTA, 'al pegarla sale su pestaña'); quiere("/600 × 333 px/.test(document.querySelector('.imagen-nota').textContent)", 'dice con qué tamaño saldrá')
    p.mira('imagen-pegada')
    p.js("document.head.insertAdjacentHTML('beforeend','<style>.toast,#panel-editor :has(> * > #editor-datos-titulo){display:none!important}</style>')")
    ancho = "Math.round(%s.querySelector('img').getBoundingClientRect().width)" % ULTIMA
    grande = p.js('return ' + ancho)
    p.toca("#cinta-panel-imagen [data-tam='pequena']"); p.toca("#cinta-panel-imagen [data-alin='centro']"); p.pausa(.3)
    quiere(f"Math.abs({ancho}*2-{grande})<4", 'pequeña mide la mitad que grande')
    quiere("(()=>{const f=%s,h=f.querySelector('.q-image-hoja').getBoundingClientRect(),i=f.querySelector('img').getBoundingClientRect();return Math.abs((i.left-h.left)-(h.right-i.right))<2})()" % ULTIMA, 'centrada queda en el centro')
    p.mira('imagen-pequena-centro')
    p.js("%s.scrollIntoView({block:'center'})" % ULTIMA); p.pausa(.4)
    p.toca('.editor-card .cr-campo [contenteditable]'); p.pausa(.3); quiere(CERRADA, 'al volver al texto se va su pestaña')
    p.toca('.q-image img'); p.pausa(.3); quiere(ABIERTA, 'al tocar la imagen vuelve su pestaña')
    quiere("document.querySelector('#cinta-panel-imagen [data-tam=pequena]').getAttribute('aria-pressed')==='true'", 'con lo que tenía puesto')
    p.escape(); quiere(CERRADA, 'Escape la suelta')
    p.js(PEGA.replace('document.activeElement', "document.querySelector('.editor-card .cr-campo [contenteditable]')") % (500, 900, '')); p.toca("#cinta-panel-imagen [data-alin='derecha']")
    p.toca("#cinta-panel-imagen [data-tam='completa']"); p.pausa(.3); p.mira('imagen-vertical-completa')
    # Antes o después del enunciado: la vista previa se pone donde saldrá.
    ENCIMA = "(()=>{const f=document.querySelector('.q-image.elegida'),t=f.closest('.editor-card').querySelector('.cr-campo');return f.getBoundingClientRect().bottom<=t.getBoundingClientRect().top})()"
    quiere('!' + ENCIMA, 'de entrada va después del enunciado')
    p.js("document.querySelector('#cinta-panel-imagen [data-lugar=antes]').click()"); p.pausa(.8); quiere(ENCIMA, '«Antes» la pone encima del enunciado'); quiere(ABIERTA, 'y sigue elegida')
    p.mira('imagen-antes')
    p.js("document.querySelector('#cinta-panel-imagen [data-lugar=\"\"]').click()"); p.pausa(.5); quiere('!' + ENCIMA, '«Después» la devuelve')
    # Con el teclado: Entrar lleva a la cinta, Escape vuelve a la imagen y Suprimir la quita.
    p.escape(); TECLA = "%s.querySelector('.q-image-hoja').focus();document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'%%s',bubbles:true,cancelable:true}))" % ULTIMA
    p.js(TECLA % 'Enter'); quiere("document.activeElement.closest('#cinta-panel-imagen')", 'Entrar la elige y lleva a la cinta')
    p.escape(); quiere("document.activeElement.classList.contains('q-image-hoja')", 'Escape vuelve a la imagen')
    # Moverla y deshacer; quitarla y deshacer.
    HAY = "[...document.querySelectorAll('.editor-card')].map(c=>c.querySelectorAll('.q-image').length).join()"
    quiere("document.querySelector('.imagen-mover').hidden", 'con una sola pregunta no se ofrece mover')
    p.js("[...document.querySelectorAll('.tipo-nuevo')].filter(b=>b.getClientRects().length&&/desarrollo/i.test(b.textContent))[0].click()"); p.pausa(1)
    antes = p.js('return ' + HAY)
    p.js("document.querySelector('.q-image img').click();const m=document.querySelector('.imagen-mover');m.dispatchEvent(new Event('focusin',{bubbles:true}));m.value='1';m.dispatchEvent(new Event('change',{bubbles:true}))"); p.pausa(.6)
    quiere(f"{antes!r}==='2,0'&&{HAY}==='1,1'", '«Mover a…» la lleva a la otra pregunta'); quiere(ABIERTA, 'y sigue elegida allí')
    DESHACER = "[...document.querySelectorAll('.toast-action')].pop().click()"
    p.js(DESHACER); p.pausa(.4); quiere(f"{HAY}==='2,0'", 'y «Deshacer» la devuelve')
    p.js("document.querySelector('.q-image img').click();document.querySelector('#cinta-panel-imagen [data-quitar]').click()"); p.pausa(.4)
    quiere(f"{HAY}==='1,0'", '«Quitar» la quita'); quiere(CERRADA, 'al quitarla se va su pestaña')
    p.js(DESHACER); p.pausa(.4); quiere(f"{HAY}==='2,0'", 'y «Deshacer» la trae'); p.js(TECLA % 'Delete'); p.pausa(.4); quiere(f"{HAY}==='1,0'", 'Suprimir también la quita')
    # Una tabla y una imagen: cada una con su pestaña.
    p.toca('.editor-card .cr-campo'); p.pausa(.3); p.js("document.querySelector('[data-formato=tabla]').click()"); p.pausa(.4)
    quiere("document.querySelector('#cinta-tab-tabla').getAttribute('aria-selected')==='true'", 'al insertar una tabla sale la suya')
    p.js("%s.scrollIntoView({block:'center'})" % ULTIMA); p.pausa(.4); p.toca('.q-image img'); p.pausa(.3); quiere(ABIERTA, 'de la tabla a la imagen')
    p.escape(); quiere("document.querySelector('#cinta-tab-letra').getAttribute('aria-selected')==='true'", 'y de vuelta a la primera')

def editor_paneles(p):
    p.al_editor()
    for a in ('toggleFilterMenu', 'togglePointsToolMenu', 'toggleCatoMenu', 'toggleBuscar'):
        boton = "document.querySelector(\"[data-accion='%s']\").click()" % a
        p.js(boton); p.pausa(.5); p.mira('panel-' + a); p.js(boton); p.pausa(.3)
    p.js("document.querySelector(\"[data-accion='alternarTodas']\").click()"); p.pausa(.6); p.mira('editor-plegado')

def desde_cero(p):
    p.toca('#inicio-cero'); p.espera(vis('#panel-editor')); p.pausa(.8); p.mira('cero')
    for k in range(8):
        p.js("[...document.querySelectorAll('.tipo-nuevo')].filter(b=>b.getClientRects().length&&!/Cato|compartido/i.test(b.textContent))[%d].click()" % k); p.pausa(.5)
    p.mira('cero-todos-los-tipos'); p.js("document.querySelector('#btn-generate-xml').click()"); p.pausa(.8); p.mira('cero-incompleta')

def ordenar(p):
    """«Ordenar» (3.35): los botones, el arrastre, Intro, pegar una lista y confirmar el orden, con ratón y teclado de verdad."""
    def quiere(cond, que):
        if not p.js('return !!(%s)' % cond): p.hallazgos.setdefault(('Ordenar', que), []).append('editor')
    TEXTOS = "[...document.querySelectorAll('.orden-texto')].map(e=>e.value).join('|')"
    p.js("document.head.insertAdjacentHTML('beforeend','<style>.driver-popover,.driver-overlay,#asistente,.toast,#panel-editor :has(> * > #editor-datos-titulo){display:none!important}</style>')")
    p.toca('#inicio-cero'); p.espera(vis('#panel-editor')); p.pausa(.5); p.mira('orden-tarjetas')
    p.js("[...document.querySelectorAll('.tipo-nuevo')].filter(b=>b.getClientRects().length&&/^\\s*Ordenar/.test(b.textContent))[0].click()"); p.pausa(.8)
    quiere("document.querySelectorAll('.orden-fila').length===3", 'nace con tres elementos')
    p.toca('.orden-fila .cr-campo'); p.w.escribe('Uno'); p.w.tecla('\r', 36); p.w.escribe('Dos'); p.w.tecla('\r', 36); p.w.escribe('Tres'); p.w.tecla('\r', 36); p.w.escribe('Cuatro'); p.pausa(.4)
    quiere(TEXTOS + "==='Uno|Dos|Tres|Cuatro'", 'Intro pasa al siguiente y agrega el último')
    p.toca('.orden-bajar'); p.toca('.orden-fila:nth-child(2) .orden-bajar'); p.pausa(.4)
    quiere(TEXTOS + "==='Dos|Tres|Uno|Cuatro'", 'bajar mueve de uno en uno')
    quiere("[...document.querySelectorAll('.orden-num')].map(e=>e.textContent).join('')==='1234'&&document.querySelector('.orden-subir').disabled", 'los números siguen el lugar')
    ASA = "const a=[...document.querySelectorAll('.orden-asa')].map(e=>e.getBoundingClientRect());return a.map(r=>[r.x+r.width/2,r.y+r.height/2])"
    def arrastra(de, a, suelta=True):
        p.js("document.querySelector('.orden-lista').scrollIntoView({block:'center'})"); p.pausa(.4); c = p.js(ASA)
        p.w._raton(5, *c[de]); p.w._raton(1, *c[de])
        for k in range(1, 9): p.w._raton(6, c[de][0], c[de][1] + (c[a][1] + (18 if a > de else -18) - c[de][1]) * k / 8)
        p.pausa(.15)
        if suelta: p.w._raton(2, c[de][0], c[a][1] + (18 if a > de else -18)); p.pausa(.5)
    arrastra(3, 0); quiere(TEXTOS + "==='Cuatro|Dos|Tres|Uno'", 'arrastrar al principio')
    arrastra(0, 2); quiere(TEXTOS + "==='Dos|Tres|Cuatro|Uno'", 'arrastrar hacia abajo')
    arrastra(0, 2, suelta=False); quiere("document.querySelector('.orden-lista[data-soltar] .orden-en-mano')", 'al arrastrar se ve dónde queda')
    if p.carpeta: p.w.foto(os.path.join(p.carpeta, f'orden-arrastrando-1000-{p.tema}.png'))
    p.escape(); p.w._raton(2, 5, 5); p.pausa(.3); quiere(TEXTOS + "==='Dos|Tres|Cuatro|Uno'&&!document.querySelector('.orden-en-mano')", 'Escape lo deja donde estaba')
    p.js("const c=document.querySelectorAll('.orden-fila .ProseMirror, .orden-fila .orden-texto');const u=[...document.querySelectorAll('.orden-fila')].pop();const d=new DataTransfer();d.setData('text/plain','1. Cinco\\n2. Seis');const e=new ClipboardEvent('paste',{bubbles:true,cancelable:true});Object.defineProperty(e,'clipboardData',{value:d});(u.querySelector('.ProseMirror')||u.querySelector('.orden-texto')).dispatchEvent(e)"); p.pausa(.5)
    quiere(TEXTOS + "==='Dos|Tres|Cuatro|Uno|Cinco|Seis'", 'pegar una lista agrega un elemento por renglón')
    p.toca('.orden-fila:nth-child(6) .orden-quitar'); quiere("document.querySelectorAll('.orden-fila').length===5", 'quitar un elemento')
    # Formato dentro de un elemento, y que viaje con él.
    p.pon('.q-stem', 'Ordena'); p.pausa(.3)
    datos = p.js("const t=await import(new URL('js/editor/tarjetas.js',document.baseURI));const r=t.collectEditorData();return [r.questions[0].data.items,r.answer_key[1]]")
    if [datos[0][x] for x in datos[1]['orden']] != ['Dos', 'Tres', 'Cuatro', 'Uno', 'Cinco']: p.hallazgos.setdefault(('Ordenar: lo que se guarda no es lo que se ve', str(datos)), []).append('editor')
    BAJAR = "document.head.insertAdjacentHTML('beforeend','<style>.main-wrapper>*:not(#panel-editor),.cinta,.editor-card .sec:has(.q-stem){display:none!important}</style>');document.querySelector('.orden-lista').scrollIntoView({block:'center'})"
    p.mira('orden-escrito'); p.js(BAJAR); p.pausa(.3); p.mira('orden-lista')
    # El documento no decía el orden: no cuenta hasta confirmarlo.
    p.js("const js=f=>import(new URL('js/'+f,document.baseURI)),{estado}=await js('estado.js'),t=await js('editor/tarjetas.js');const {questions,answer_key}=t.collectEditorData();answer_key[1]={type:'ordering',answer:''};t.renderEditor({...estado.currentParseResult,questions,answer_key})"); p.pausa(.8)
    quiere("/Falta confirmar el orden/.test(document.querySelector('.editor-card').textContent)", 'sin orden en el documento queda incompleta')
    p.toca('.orden-bajar'); quiere("/Falta confirmar el orden/.test(document.querySelector('.editor-card').textContent)", 'mover un elemento no la da por contestada')
    p.mira('orden-sin-confirmar'); p.js("document.querySelector('.orden-fijar').scrollIntoView({block:'center'})"); p.toca("[data-accion='fijarOrden']"); p.pausa(.9)
    quiere("!/Falta confirmar/.test(document.querySelector('.editor-card').textContent)&&document.querySelector('.orden-num').textContent==='1'", 'confirmar el orden la completa')

def clics(p):
    """Un clic no se pierde porque el renglón de «Incompleta» aparezca o se vaya y mueva el contenido (3.31)."""
    TARJETA = "const c=[...document.querySelectorAll('.editor-card')].pop(),b=c.querySelector('[data-accion=addMatchingPairRow]');"
    def cuantas(): return p.js(TARJETA + "return [c.querySelectorAll('.matching-pair-row').length,!!c.querySelector(':scope > .card-issues')]")
    def pone(tipo): p.js("[...document.querySelectorAll('.tipo-nuevo')].filter(b=>b.getClientRects().length&&%s.test(b.textContent))[0].click()" % tipo); p.pausa(.6)
    p.js("document.head.insertAdjacentHTML('beforeend','<style>.driver-popover,.driver-overlay,#asistente{display:none!important}</style>')")
    p.talla(1000, 1500); p.toca('#inicio-cero'); p.espera(vis('#panel-editor')); pone('/emparej/i')
    for donde in ('arriba del todo', 'con la página desplazada'):
        if donde != 'arriba del todo': p.talla(1000, 720); pone('/m[uú]ltiple/i'); pone('/emparej/i')
        for modo in ('con el botón presionado', 'con el puntero ya apuntando'):
            for _ in range(5):
                # Todo escrito menos la última pareja: el aviso está puesto y se va al escribirla.
                x, y, x2, y2 = p.js(TARJETA + "const pon=(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}))};c.querySelectorAll('.q-stem,.pair-left,.pair-right').forEach((e,k)=>pon(e,'dato '+k));"
                                    "const u=[...c.querySelectorAll('.pair-right')].pop();pon(u,'');if(%s)b.scrollIntoView({block:'center'});else scrollTo(0,0);await new Promise(r=>setTimeout(r,900));"
                                    "const m=e=>{const r=e.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]},[bx,by]=m(b);window.__ritmo={};"
                                    "window.__mira??=(['pointermove','pointerdown','pointerup'].forEach(t=>addEventListener(t,e=>{const [dx,dy]=window.__destino,r=window.__ritmo;if(!(t in r)&&Math.hypot(e.clientX-dx,e.clientY-dy)<3){r[t]=performance.now();r.sobre??=!!e.target.closest('[data-accion=addMatchingPairRow]')}},true)),1);"
                                    "window.__destino=[bx,by];return [...m(u),bx,by]" % ('false' if donde == 'arriba del todo' else 'true'))
                antes = cuantas(); p.w.clic(x, y); p.w.escribe('z')
                if modo == 'con el botón presionado': p.w._raton(5, x2, y2); p.w._raton(1, x2, y2); p.pausa(.4); p.w._raton(2, x2, y2)
                else: p.w._raton(5, x2, y2); p.pausa(.3); p.w._raton(1, x2, y2); p.w._raton(2, x2, y2)
                p.pausa(1.2); despues = cuantas()
                if not antes[1]: raise RuntimeError('la prueba no partió de una pregunta incompleta')
                # Solo cuenta si fue al ritmo de una mano: en un equipo muy cargado, el aviso puede irse antes de que el puntero
                # llegue, o pasar tanto entre apuntar y presionar que Cátedra ya lo da por quieto (quieto.js). Se repite.
                if p.js("const r=window.__ritmo;return !!r.sobre&&r.pointerdown-r.pointermove<390&&r.pointerup-r.pointerdown<1500"): break
            else: raise RuntimeError('ningún clic llegó al ritmo de una mano: el equipo va muy cargado')
            if despues[0] != antes[0] + 1: p.hallazgos.setdefault(('Se perdió el clic en «Agregar pareja»', modo), []).append(donde)

def aviso_corregido(p):
    """«Tiene palabras que no están así en tu documento» se va al corregir esa palabra, y solo entonces (3.31)."""
    p.al_editor()
    p.js("const js=f=>import(new URL('js/'+f,document.baseURI)),{estado}=await js('estado.js'),t=await js('editor/tarjetas.js');const {questions,answer_key}=t.collectEditorData();"
         "questions[5].data.avisos_ia=['Tiene palabras que no están así en tu documento («sangre»): compárala con el original'];"
         "t.renderEditor({...estado.currentParseResult,questions,answer_key})")
    TARJETA = "const c=document.querySelectorAll('.editor-card')[5];"
    def hay(): p.pausa(.9); return p.js(TARJETA + "return [/no están así/.test(c.textContent),Math.round(c.querySelector('.q-sa-answer').getBoundingClientRect().top)]")
    def pon_cursor(antes_de):
        x, y = p.js(TARJETA + "const w=document.createTreeWalker(c.querySelector('.ProseMirror'),4);let n;while((n=w.nextNode())){const k=n.data.indexOf(%s);if(k>=0){const r=document.createRange();r.setStart(n,k);r.setEnd(n,k+1);const b=r.getBoundingClientRect();return [b.x+1,b.y+b.height/2]}}" % json.dumps(antes_de)); p.w.clic(x, y)
    p.js(TARJETA + "c.scrollIntoView({block:'center'})"); p.pausa(.5)
    if not hay()[0]: raise RuntimeError('la prueba no partió de una pregunta con el aviso')
    p.mira('aviso-antes'); p.js(TARJETA + "c.scrollIntoView({block:'center'})")
    pon_cursor('órgano'); p.w.escribe('gran '); igual_que_antes = hay()
    if not igual_que_antes[0]: p.hallazgos.setdefault(('El aviso se fue sin corregir la palabra',), []).append('editor')
    pon_cursor('sangre'); p.w.escribe('x'); despues = hay()
    if despues[0]: p.hallazgos.setdefault(('El aviso sigue después de corregir la palabra',), []).append('editor')
    if abs(despues[1] - igual_que_antes[1]) > 1: p.hallazgos.setdefault(('Al irse el aviso, la pregunta se movió', str(despues[1] - igual_que_antes[1])), []).append('editor')
    p.mira('aviso-corregido')

def exportar(p):
    p.a_exportar(); p.mira('final'); p.toca('#btn-exportar-pdf'); p.espera("document.querySelector('#vista-pdf.open')"); p.pausa(2)
    for t in ('examen', 'encabezado', 'pagina', 'preguntas'):
        p.js("document.querySelector('#pdf-tab-%s').click();document.querySelectorAll('#vista-pdf details').forEach(d=>d.open=true)" % t); p.pausa(.6); p.mira('exportar-' + t)
    p.js("document.querySelector('#btn-pdf-exportar').click()"); p.pausa(2.5); p.mira('imprimir')

def celular(p):
    p.a_exportar(); p.toca('#btn-exportar-pdf'); p.espera("document.querySelector('#vista-pdf.open')"); p.pausa(1.5)
    p.js("document.querySelector('#pdf-ver-activar').click();document.querySelector('#pdf-ver-n').scrollIntoView()"); p.pausa(1); p.mira('versiones'); p.js("document.querySelector('#pdf-ver-activar').click()")
    p.js("document.querySelector('#pdf-tab-respuestas').click();[...document.querySelectorAll(\"input[name='como_contestan']\")].pop().click()"); p.pausa(1.5); p.mira('exportar-respuestas')
    p.pulsa('/Conectar el tel/'); p.pausa(2); p.mira('calificar-con-el-celular')

def guia(p):
    p.js("document.querySelector('.header-nav [aria-label^=\"Abrir guía\"]').click()"); p.pausa(.6)
    for t in p.js("return [...document.querySelectorAll('#modal-help .modal-tab')].map(t=>t.id)"):
        p.js("document.getElementById('%s').click();document.querySelectorAll('#modal-help details').forEach(d=>d.open=true)" % t); p.pausa(.3); p.mira('guia-' + t)
        if t == 'tab-prompt':
            p.js("document.querySelector('#otra-ia-modos [value=crear]').click()"); p.pausa(.2); p.mira('guia-otra-ia-crear')

def acerca(p):
    p.js("document.querySelector('.header-nav [aria-label^=\"Acerca\"]').click()"); p.pausa(.6)
    for t in ('ofrece', 'clave', 'privacidad', 'legal'):
        p.js("document.querySelector('#acerca-t-%s').click();document.querySelectorAll('#modal-acerca details').forEach(d=>d.open=true)" % t); p.pausa(.6); p.mira('acerca-' + t)
    p.js("document.querySelector('#acerca-t-clave').click()"); p.pulsa('/Cambiar o quitar/'); p.mira('clave')

def materias(p):
    p.js("document.querySelector('#btn-materias').click()"); p.espera(vis('.vm-tarjetas')); p.mira('materias')
    p.pulsa('/Nueva materia/'); p.mira('materia-nueva'); p.escape(); p.pulsa('/Todas las eval/')
    p.js("[...document.querySelectorAll('#vm-cuerpo input[type=checkbox]')].slice(1,3).forEach(c=>c.click())"); p.mira('todas-las-evaluaciones')
    p.nueva(); p.js("document.querySelector('.header-nav [aria-label^=\"Mi perfil\"]').click()"); p.pausa(1); p.mira('perfil')
    p.js("document.querySelector(\"[data-accion='nuevoPerfilEnc']\").click()"); p.pausa(.7); p.mira('perfil-nuevo')


GRUPOS = {f.__name__: f for f in (cato, cato_crea, sin_marcar, esperas, editor, imagenes, editor_paneles, desde_cero, ordenar, clics, aviso_corregido, exportar, celular, guia, acerca, materias)}


def _uno(grupo, tema, carpeta):
    p = Pantallas(tema, carpeta)
    GRUPOS[grupo](p)
    for k, donde in p.hallazgos.items(): print('  ' + ' · '.join(x for x in k if x) + '  ←  ' + ', '.join(donde[:4]) + (f' y {len(donde) - 4} más' if len(donde) > 4 else ''))
    p.cierra()
    for e in p.errores: print('  JavaScript: ' + e)
    return 1 if p.hallazgos or p.errores else 0


def _responde():
    try: urllib.request.urlopen(f'http://127.0.0.1:{PUERTO}/', timeout=5).close(); return True
    except urllib.error.HTTPError: return True          # contesta, aunque sea para pedir el token
    except OSError: return False


@contextlib.contextmanager
def _demo():
    """La demostración encendida: la que ya estaba en marcha, o una propia que se apaga al terminar."""
    if _responde(): yield; return
    demo = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(AQUI), 'scripts', 'servidor_demo_manual.py')])
    try:
        fin = time.time() + 90
        while not _responde():
            if demo.poll() is not None or time.time() > fin: raise SystemExit('La demostración no arrancó.')
            time.sleep(.5)
        yield
    finally: demo.terminate(); demo.wait(20)


def _indice(carpeta):
    """Todas las capturas en una página: cada pantalla en un renglón, de la ventana más angosta a la más ancha."""
    renglones = collections.OrderedDict()
    for n in sorted(f for f in os.listdir(carpeta) if f.endswith('.png')):
        nombre, ancho, tema = n[:-4].rsplit('-', 2); renglones.setdefault((nombre, tema), []).append((int(ancho), n))
    cuerpo = ''.join(f'<h2>{html.escape(nombre)} · {tema}</h2><div>' + ''.join(f'<a href="{html.escape(n)}"><img loading="lazy" src="{html.escape(n)}" alt="">{a} px</a>' for a, n in sorted(fotos)) + '</div>'
                     for (nombre, tema), fotos in renglones.items())
    with open(os.path.join(carpeta, 'indice.html'), 'w', encoding='utf-8') as f:
        f.write('<!DOCTYPE html><html lang="es"><meta charset="utf-8"><title>Pantallas de Cátedra</title><style>body{font:14px system-ui;margin:24px;background:#e8ebf0}div{display:flex;gap:12px;overflow-x:auto;align-items:flex-start}'
                'a{flex:none;text-decoration:none;color:#333}img{display:block;height:300px;border:1px solid #aaa}</style><h1>Pantallas de Cátedra</h1>' + cuerpo + '</html>')


def main(args):
    carpeta, a_la_vez = None, 6
    if '--chromium' in args: args.remove('--chromium'); os.environ['REVISION_CHROMIUM'] = '1'
    if '--a-la-vez' in args: i = args.index('--a-la-vez'); a_la_vez = int(args[i + 1]); del args[i:i + 2]
    if '--capturas' in args:
        i = args.index('--capturas'); carpeta = os.path.abspath(args[i + 1]); del args[i:i + 2]; os.makedirs(carpeta, exist_ok=True)
    if args[:1] == ['--uno']: return _uno(args[1], args[2], carpeta)
    raros = [a for a in args if a not in GRUPOS]
    if raros: print(f'No existe: {", ".join(raros)}. Grupos: {", ".join(GRUPOS)}'); return 2
    tareas = [(g, t) for g in (args or GRUPOS) for t in ('claro', 'oscuro')]

    def corre(t):
        return t, subprocess.run([sys.executable, os.path.abspath(__file__), '--uno', *t, *(['--capturas', carpeta] if carpeta else [])], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900)
    mal = 0
    # `clics` mide tiempos: va al final y solo, sin otros recorridos que carguen el equipo.
    juntas, solas = [t for t in tareas if t[0] != 'clics'], [t for t in tareas if t[0] == 'clics']
    with _demo(), ThreadPoolExecutor(a_la_vez) as ex:
        for (g, t), r in itertools.chain(ex.map(corre, juntas), map(corre, solas)):
            mal += r.returncode != 0
            detalle = r.stdout + (r.stderr[-600:] if r.returncode and not r.stdout else '')
            print(f'{"FALLA" if r.returncode else "ok   "} {g} ({t})'); print(detalle, end='', flush=True)
            if r.returncode and os.environ.get('GITHUB_ACTIONS') == 'true': print(f'::error title=Pantallas: {g} ({t})::' + detalle.strip()[:1500].replace('%', '%25').replace('\n', '%0A'))
    if carpeta: _indice(carpeta)
    print('\nTODO OK' if not mal else f'\n{mal} CON FALLOS')
    return 1 if mal else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
