import { buscarKits } from './loja.js';
const LOJA = 'https://loja.solfacil.com.br/';

const carregada = (tabId) => new Promise((ok, falha) => {
  const fim = setTimeout(() => { chrome.tabs.onUpdated.removeListener(ver); falha(new Error('A loja Solfácil não abriu.')); }, 20000);
  async function ver(id, info) {
    if (id !== tabId || info.status !== 'complete') return;
    clearTimeout(fim); chrome.tabs.onUpdated.removeListener(ver); ok();
  }
  chrome.tabs.onUpdated.addListener(ver);
});

async function abaDaLoja() {
  const [aba] = await chrome.tabs.query({ url: LOJA + '*', status: 'complete', discarded: false });
  if (aba) return { id: aba.id, nova: false };
  const nova = await chrome.tabs.create({ url: LOJA, active: false });
  await carregada(nova.id);
  return { id: nova.id, nova: true };
}

async function kits(body) {
  const power = Number(body?.power), phase = Number(body?.phase), voltage = String(body?.voltage), uf = String(body?.uf);
  if (!(power > 0 && power <= 1000) || ![1, 2, 3].includes(phase) || !/^(127|220|380)$/.test(voltage) || !/^[A-Z]{2}$/.test(uf))
    return { error: 'Dados do dimensionamento inválidos.' };
  const aba = await abaDaLoja();
  const LOGIN = { error: 'Entre na sua conta da Solfácil na aba que abriu e consulte de novo.' };
  let r;
  try {
    [{ result: r }] = await chrome.scripting.executeScript({ target: { tabId: aba.id }, func: buscarKits, args: [{ power, phase, voltage, surface: String(body.surface || ''), uf }] });
  } catch {
    // Sem login a loja redireciona para a página de entrada, onde a extensão não tem permissão.
    r = { error: 'login' };
  }
  if (!r || r.error === 'login') { await chrome.tabs.update(aba.id, { active: true }).catch(() => {}); return LOGIN; }
  if (aba.nova) await chrome.tabs.remove(aba.id).catch(() => {});
  return r;
}

chrome.runtime.onMessage.addListener((msg, _de, responder) => {
  if (msg?.type === 'ping') { responder({ result: chrome.runtime.getManifest().version }); return; }
  if (msg?.type !== 'kits') return;
  kits(msg.body).then(responder, (e) => responder({ error: e?.message || 'Falha na extensão.' }));
  return true;
});
