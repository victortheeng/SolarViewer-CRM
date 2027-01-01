// Roda dentro da aba da loja, na sessão da própria pessoa. Só faz consultas (query), nunca carrinho ou pedido.
// O token fica nesta função: não é salvo nem enviado para o CRM.
export async function buscarKits({ power, phase, voltage, surface, uf }) {
  const PRAZO = Date.now() + 45000;
  const ESTRUTURA = {
    'group:fibro-madeira': 'Fibrocimento', 'group:fibro-metal': 'Fibrometal', 'group:laje': 'Laje',
    'group:solo': 'Solo', 'group:metalico': 'Trapezoidal',
  }[surface];
  if (!ESTRUTURA) return { error: 'Selecione uma estrutura atendida pela Solfácil.' };
  const REDE = Number(phase) === 3 ? `Trifásico ${voltage}V` : 'Monofásico';
  const Q_FILTROS = `query searchProductsAssembleKit($region: String!, $inverter_manufacturer: String, $inverter_nominal_power: String, $structure_installation: String, $network_type: String, $inverter_type: String) {
    searchProductsAssembleKit(region: $region inverter_manufacturer: $inverter_manufacturer inverter_nominal_power: $inverter_nominal_power structure_installation: $structure_installation network_type: $network_type inverter_type: $inverter_type) {
      dc_id facets { filter_name options { value } } } }`;
  const Q_KITS = `query getCustomKitOffersV2($channel: String, $region: String, $dc_id: Int, $power: Float, $inverter_manufacturer: String, $inverter_nominal_power: String, $network_type: String, $structure_installation: String, $inverter_type: String) {
    getCustomKitOffersV2(channel: $channel region: $region dc_id: $dc_id power: $power inverter_manufacturer: $inverter_manufacturer inverter_nominal_power: $inverter_nominal_power network_type: $network_type structure_installation: $structure_installation inverter_type: $inverter_type) {
      offers { inverter_manufacturer module_manufacturer description total_value items { category details { label value } } request { items { sku amount } } payment_conditions { enabled final_price payment_name } } } }`;
  try {
    const login = await fetch('/api/auth/refresh', { method: 'POST' });
    const token = login.ok ? (await login.json()).access_token : null;
    if (!token) return { error: 'login' };
    const consulta = async (operationName, query, variables) => {
      const r = await fetch('https://kong.solfacil.com.br/prd-bff-store/api/graphql', {
        method: 'POST',
        headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
        body: JSON.stringify({ operationName, query, variables }),
      });
      const j = await r.json().catch(() => null);
      if (!r.ok || j?.errors?.length || !j?.data) throw new Error(j?.errors?.[0]?.message || `HTTP ${r.status}`);
      return j.data;
    };
    const base = { region: uf, network_type: REDE, structure_installation: ESTRUTURA, inverter_type: 'String' };
    const filtros = async (extra) => {
      const d = (await consulta('searchProductsAssembleKit', Q_FILTROS, { ...base, ...extra })).searchProductsAssembleKit;
      const opcoes = (nome) => (d?.facets || []).find((f) => f.filter_name === nome)?.options.map((o) => o.value) || [];
      return { dc: d?.dc_id || 0, marcas: opcoes('inverter_manufacturer'), potencias: opcoes('inverter_nominal_power') };
    };
    let falhas = 0;
    // No máximo 4 consultas ao mesmo tempo, para não sobrecarregar a loja.
    const emFila = async (itens, fn) => {
      const saida = []; let i = 0;
      await Promise.all(Array.from({ length: 4 }, async () => {
        while (i < itens.length) {
          const item = itens[i++];
          if (Date.now() > PRAZO) { falhas++; continue; }
          try { saida.push(await fn(item)); } catch { falhas++; }
        }
      }));
      return saida;
    };
    const inicio = await filtros({});
    const marcas = inicio.marcas.filter((m) => !/h[ií]brido/i.test(m));
    const buscas = (await emFila(marcas, async (marca) => {
      const f = await filtros({ inverter_manufacturer: marca });
      const kw = f.potencias.map((p) => ({ p, n: parseFloat(p) })).filter((x) => x.n > 0);
      // Micro: qualquer potência unitária serve, a loja calcula a quantidade. Demais: inversor perto da potência do kit.
      const escolha = /microinversor/i.test(marca) ? kw.slice(-2)
        : kw.filter((x) => x.n >= power / 1.5 && x.n <= power * 1.2).sort((a, b) => a.n - b.n).slice(0, 2);
      return escolha.map((x) => ({ marca, potencia: x.p, dc: f.dc }));
    })).flat();
    const respostas = await emFila(buscas, async ({ marca, potencia, dc }) =>
      (await consulta('getCustomKitOffersV2', Q_KITS, { ...base, channel: 'autoservico', dc_id: dc, power, inverter_manufacturer: marca, inverter_nominal_power: potencia })).getCustomKitOffersV2?.offers || []);
    const vistos = new Set(), offers = [];
    for (const o of respostas.flat()) {
      const skus = (o.request?.items || []).map((x) => ({ sku: String(x.sku), amount: x.amount }));
      const chave = JSON.stringify([skus, o.total_value]);
      if (!o.total_value || !skus.length || vistos.has(chave)) continue;
      vistos.add(chave);
      offers.push({
        description: o.description || '', inverter: o.inverter_manufacturer || '', module: o.module_manufacturer || '', total: o.total_value,
        pix: (o.payment_conditions || []).find((c) => c.enabled && c.payment_name === 'Pix')?.final_price || null,
        network: REDE, structure: ESTRUTURA, skus,
        items: (o.items || []).map((i) => ({ category: i.category || '', details: (i.details || []).map((d) => ({ label: d.label || '', value: String(d.value ?? '') })) })),
      });
    }
    if (!offers.length && falhas) return { error: 'A Solfácil não respondeu às consultas. Tente novamente.' };
    return { result: { offers: offers.slice(0, 150), partial: falhas > 0 } };
  } catch (e) {
    return { error: 'Consulta à Solfácil falhou: ' + (e?.message || 'sem resposta') };
  }
}
