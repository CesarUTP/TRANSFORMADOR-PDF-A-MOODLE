/**
 * otra-ia.js — la pestaña «Con otra IA» de la Guía: qué instrucciones se ven y cuáles copia el botón (3.35).
 * Los textos están en otra-ia-logica.js.
 */

import { aiPromptText } from '../dom.js';
import { instrucciones } from './otra-ia-logica.js';

const TITULO = { convertir: 'Para convertir la que ya tengo', crear: 'Para crear una desde cero' };

function mostrar(modo) {
  aiPromptText.textContent = instrucciones(modo);
  aiPromptText.scrollTop = 0;
  document.getElementById('otra-ia-cual').textContent = TITULO[modo];
  document.querySelectorAll('[data-otra-ia]').forEach(el => { el.hidden = el.dataset.otraIa !== modo; });
}

export function iniciarOtraIA() {
  const modos = document.getElementById('otra-ia-modos');
  modos.addEventListener('change', e => { if (e.target.name === 'otra_ia') mostrar(e.target.value); });
  // El enlace de la pantalla de carga habla de un documento que ya existe: abre siempre la de convertir.
  document.querySelector('[data-accion="openHelp"][data-arg="prompt"]')?.addEventListener('click', () => {
    modos.querySelector('[value="convertir"]').checked = true;
    mostrar('convertir');
  });
  mostrar(modos.querySelector('input:checked')?.value || 'convertir');
}
