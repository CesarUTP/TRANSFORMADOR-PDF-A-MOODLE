// revision_visual.js — lo inyecta revision_visual.py en cada pantalla: devuelve [[fallo, texto, elemento], …].
// Es el cuerpo de una función: se mide lo que quedó DIBUJADO (rectángulos del texto), no lo que dice el CSS.
const out=[]; const VW=document.documentElement.clientWidth;
const nom=e=>e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+(typeof e.className==='string'&&e.className?'.'+e.className.trim().split(/\s+/).slice(0,3).join('.'):'');
const visible=e=>{{const d=e.closest('details:not([open])');if(d&&!e.closest('summary'))return false}for(let x=e;x&&x!==document.documentElement;x=x.parentElement){const c=getComputedStyle(x);if(c.visibility==='hidden'||c.display==='none'||+c.opacity<0.15)return false;if(c.clipPath!=='none'&&c.position==='absolute')return false;if(x.classList.contains('sr-only')||x.inert||x.getAttribute('aria-hidden')==='true'&&x.closest('.katex-mathml'))return false}return true};
const recorte=e=>{let r={l:-1e6,t:-1e6,r:1e6,b:1e6};for(let x=e;x;x=x.parentElement){const c=getComputedStyle(x);if(/(hidden|clip)/.test(c.overflowX+c.overflowY)&&x!==document.body&&x!==document.documentElement){const q=x.getBoundingClientRect();if(/hidden|clip/.test(c.overflowX)){r.l=Math.max(r.l,q.left);r.r=Math.min(r.r,q.right)}if(/hidden|clip/.test(c.overflowY)){r.t=Math.max(r.t,q.top);r.b=Math.min(r.b,q.bottom)}}if(c.position==='fixed')break}return r};
const desp=e=>{for(let x=e;x;x=x.parentElement){const c=getComputedStyle(x);if(/auto|scroll/.test(c.overflowX+c.overflowY))return x}return null};
const grupo=e=>[flota(e),desp(e)];const igual=(a,b)=>{const p=grupo(a),q=grupo(b);return p[0]===q[0]&&p[1]===q[1]};
const flota=e=>{for(let x=e;x;x=x.parentElement){const p=getComputedStyle(x).position;if(p==='fixed'||p==='sticky')return x}return null};
const capa=[...document.querySelectorAll('.modal-backdrop.open,.vista-materias.open,dialog[open]')].filter(e=>e.getClientRects().length).pop();
const raiz=capa||document.body;
const textos=[]; const w=document.createTreeWalker(raiz,NodeFilter.SHOW_TEXT);
while(w.nextNode()){const n=w.currentNode;if(!n.data.trim())continue;const p=n.parentElement;if(!p||/^(SCRIPT|STYLE|OPTION|TEXTAREA|TITLE|NOSCRIPT)$/.test(p.tagName)||p.closest('.katex,svg,math,math-field,.asistente,.cr-oculto'))continue;if(!p.getClientRects().length||!visible(p))continue;
 const g=document.createRange();g.selectNodeContents(n);const c=recorte(p);
 for(const q of g.getClientRects()){if(q.width<2||q.height<4)continue;const r={l:Math.max(q.left,c.l),t:Math.max(q.top,c.t),r:Math.min(q.right,c.r),b:Math.min(q.bottom,c.b)};
  textos.push({p,n,q,r,ver:r.r-r.l>1&&r.b-r.t>1,t:n.data.trim().slice(0,34)})}}
// 1. textos encimados
const vs=textos.filter(x=>x.ver).sort((a,b)=>a.r.t-b.r.t);
for(let i=0;i<vs.length;i++)for(let j=i+1;j<vs.length&&vs[j].r.t<vs[i].r.b;j++){const a=vs[i],b=vs[j];if(a.n===b.n)continue;const ax=Math.min(a.r.r,b.r.r)-Math.max(a.r.l,b.r.l),ay=Math.min(a.r.b,b.r.b)-Math.max(a.r.t,b.r.t);
 const h=Math.min(a.r.b-a.r.t,b.r.b-b.r.t);if(ax>3&&ay>h*0.4&&igual(a.p,b.p))out.push(['encimados',a.t+' × '+b.t,nom(a.p)+' × '+nom(b.p)])}
const caja=e=>{for(let x=e;x&&x!==document.body;x=x.parentElement){const c=getComputedStyle(x);if(c.display==='inline')continue;if((parseFloat(c.borderLeftWidth)>0&&c.borderLeftStyle!=='none'&&!/, 0\)$|transparent/.test(c.borderLeftColor))||x.tagName==='BUTTON')return x}return null};
const vistos=new Set();
for(const x of textos){
 // 2. salido de su caja
 const c=caja(x.p);if(x.ver&&c&&!vistos.has(c)&&!(desp(x.p)&&c.contains(desp(x.p))&&desp(x.p)!==c)){const k=c.getBoundingClientRect();const cs=getComputedStyle(c);if(cs.overflowX==='visible'&&(x.r.r>k.right+1||x.r.l<k.left-1)||cs.overflowY==='visible'&&(x.r.b>k.bottom+3||x.r.t<k.top-3)){vistos.add(c);out.push(['salido',x.t,nom(x.p)+' en '+nom(c)])}}
 // 3. cortado sin puntos suspensivos
 for(let e=x.p;e&&e!==document.body;e=e.parentElement){const cs=getComputedStyle(e);if(cs.overflowX==='hidden'||cs.overflowX==='clip'){if(e.scrollWidth>e.clientWidth+1&&x.q.right>e.getBoundingClientRect().right+2&&cs.textOverflow!=='ellipsis'&&!vistos.has(e)){vistos.add(e);out.push(['cortado',x.t,nom(e)])}break}if(/auto|scroll/.test(cs.overflowX))break}
 if(x.q.right>VW+1&&x.ver&&x.r.r>VW+1&&!desp(x.p)&&!vistos.has(x.p)){vistos.add(x.p);out.push(['fuera de pantalla',x.t,nom(x.p)])}
}
// 4. contraste (lo que está apareciendo, yéndose o cambiando de color todavía no tiene el suyo: no se mide a medio camino)
const cambiando=e=>e.getAnimations().some(a=>a.playState==='running'&&isFinite(a.effect.getComputedTiming().endTime)&&a.effect.getKeyframes().some(k=>'opacity' in k||'color' in k||'backgroundColor' in k));
const rgb=s=>{let m=s.match(/rgba?\(([^)]+)\)/);if(m){const v=m[1].split(/[ ,\/]+/).map(Number);return [v[0],v[1],v[2],v[3]===undefined?1:v[3]]}m=s.match(/color\(srgb ([^)]+)\)/);if(m){const v=m[1].split(/[ \/]+/).map(Number);return [v[0]*255,v[1]*255,v[2]*255,v[3]===undefined?1:v[3]]}return null};
const mez=(a,b)=>[0,1,2].map(i=>a[i]*a[3]+b[i]*(1-a[3])).concat(1);
const lum=c=>{const f=c.slice(0,3).map(v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4});return .2126*f[0]+.7152*f[1]+.0722*f[2]};
const hecho=new Set();
for(const x of vs){if(hecho.has(x.p))continue;hecho.add(x.p);if(x.p.closest('button:disabled,[aria-disabled=true],.disabled,label:has(input:disabled)'))continue;let capas=[],e=x.p,op=1,img=false;for(;e;e=e.parentElement){if(cambiando(e)){img=true;break}const c=getComputedStyle(e);op*=+c.opacity;if(c.backgroundImage!=='none')img=true;const b=rgb(c.backgroundColor);if(b&&b[3]>0){capas.push(b);if(b[3]===1)break}}if(img)continue;let f=[255,255,255,1];for(const b of capas.reverse())f=mez(b,f);const cs=getComputedStyle(x.p);let t=rgb(cs.color);if(!t)continue;t=mez([t[0],t[1],t[2],t[3]*op],f);const a=lum(t),b=lum(f),k=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);const g=parseFloat(cs.fontSize);const lim=g>=24||g>=18.6&&+cs.fontWeight>=700?3:4.5;if(k<lim-0.05)out.push(['contraste '+k.toFixed(2),x.t,nom(x.p)])}
// 5. controles encimados o fuera de pantalla
const cs=[...raiz.querySelectorAll('button,input:not([type=hidden]),select,textarea,a[href],summary')].filter(e=>e.getClientRects().length&&visible(e)&&!e.closest('.asistente')&&getComputedStyle(e).pointerEvents!=='none').map(e=>{const q=e.getBoundingClientRect(),c=recorte(e);return{e,l:Math.max(q.left,c.l),t:Math.max(q.top,c.t),r:Math.min(q.right,c.r),b:Math.min(q.bottom,c.b),q}}).filter(x=>x.r-x.l>2&&x.b-x.t>2);
for(let i=0;i<cs.length;i++){const a=cs[i];if(a.q.right>VW+1&&a.r>VW+1&&!desp(a.e))out.push(['control fuera',(a.e.textContent||a.e.name||'').trim().slice(0,30),nom(a.e)]);for(let j=i+1;j<cs.length;j++){const b=cs[j];if(a.e.contains(b.e)||b.e.contains(a.e)||!igual(a.e,b.e))continue;if(/vm-tarjeta-editar|fecha-boton|apikey-reveal/.test(b.e.className))continue;const ax=Math.min(a.r,b.r)-Math.max(a.l,b.l),ay=Math.min(a.b,b.b)-Math.max(a.t,b.t);if(ax>3&&ay>3)out.push(['controles encimados',(a.e.textContent||a.e.name||'').trim().slice(0,24)+' × '+(b.e.textContent||b.e.name||'').trim().slice(0,24),nom(a.e)+' × '+nom(b.e)])}}
// 6. desborde lateral de la página
if(document.documentElement.scrollWidth>VW+1)out.push(['página más ancha que la ventana',String(document.documentElement.scrollWidth-VW),'']);
const u=new Set();return out.filter(o=>{const k=o.join('|');if(u.has(k))return false;u.add(k);return true}).slice(0,60);
