// Ponte entre a página do SolarViewer e a extensão. Só repassa "ping" e "kits".
document.documentElement.dataset.svSolfacil = chrome.runtime.getManifest().version;
addEventListener('message', async (ev) => {
  if (ev.source !== window || ev.origin !== location.origin || ev.data?.app !== 'sv-solfacil') return;
  const { id, type, body } = ev.data;
  if (type !== 'ping' && type !== 'kits') return;
  let reply;
  try { reply = await chrome.runtime.sendMessage({ type, body }); }
  catch { reply = { error: 'A extensão foi atualizada. Recarregue a página do SolarViewer.' }; }
  postMessage({ app: 'sv-solfacil-reply', id, ...reply }, location.origin);
});
