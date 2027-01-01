"""Kits da Loja Solfácil na proposta.

Os preços são lidos ao vivo pela extensão do Chrome (extensao-solfacil/), na sessão da própria pessoa.
O CRM nunca recebe senha nem token: chegam só as ofertas, que aqui são conferidas e viram cotação de
15 minutos no mesmo formato dos kits Fortlev. Só proprietário e administrador, porque a origem é o navegador.
"""
import json, re, time, uuid
from decimal import Decimal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from fortlev_catalog import KitRequest, ROOF_GROUPS, component_watts, kit_dc_screen, kit_electrical_compatible, kit_meets_consumption, high_power_module

SUPPLIER = 'Solfácil'

class OfferDetail(BaseModel):
    label: str = Field(max_length=100)
    value: str = Field(max_length=300)

class OfferItem(BaseModel):
    category: str = Field(max_length=60)
    details: list[OfferDetail] = Field(max_length=30)

class OfferSku(BaseModel):
    sku: str = Field(min_length=1, max_length=60)
    amount: int = Field(ge=1, le=100000)

class Offer(BaseModel):
    description: str = Field(default='', max_length=300)
    inverter: str = Field(max_length=120)
    module: str = Field(max_length=120)
    total: str = Field(max_length=40)
    pix: str | None = Field(default=None, max_length=40)
    network: str = Field(max_length=60)
    structure: str = Field(max_length=80)
    items: list[OfferItem] = Field(min_length=1, max_length=20)
    skus: list[OfferSku] = Field(min_length=1, max_length=60)

class OffersRequest(BaseModel):
    selection: KitRequest
    offers: list[Offer] = Field(max_length=150)

def brl(text):
    """'R$ 10.980,39' -> 10980.39. Devolve None se não for valor positivo."""
    m = re.fullmatch(r'\s*R\$\s*(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})\s*', str(text or '').replace('\xa0', ' '))
    value = float(m.group(1).replace('.', '') + '.' + m.group(2)) if m else 0
    return value or None

def watts(text):
    """'720 W' -> 720, '5 kW' -> 5000, '8.5 kW' -> 8500."""
    m = re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*(kW|W)p?\s*', str(text or ''), re.I)
    return float(m.group(1).replace(',', '.')) * (1000 if m.group(2).lower() == 'kw' else 1) if m else None

def network_matches(network, phase, voltage):
    """Monofásico da loja é 220 V: serve em mono 220 e em bifásico. Trifásico precisa bater a tensão."""
    n = network.lower()
    if phase == 3:
        return n.startswith('trif') and voltage in re.findall(r'\d{3}', n)
    return n.startswith('mono') and (phase == 2 or voltage == '220')

def offer_kit(offer):
    """Oferta da loja no formato de kit do CRM, ou None se faltar dado essencial."""
    components = []
    for item in offer.items:
        kind = {'inversor': 'Inversor', 'módulo': 'Módulo'}.get(item.category.strip().lower())
        if not kind:
            continue
        d = {x.label.strip().lower(): x.value.strip() for x in item.details}
        quantity, model = d.get('quantidade', ''), d.get('modelo', '')
        power = watts(d.get('potência nominal') or d.get('potência'))
        if not re.fullmatch(r'[1-9]\d{0,4}', quantity) or not model or not power:
            return None
        quantity = int(quantity)
        brand = (offer.inverter if kind == 'Inversor' else offer.module).strip()
        micro = 'microinversor' in brand.lower()
        brand = re.sub(r'\s*-\s*microinversor$', '', brand, flags=re.I)
        label = 'Microinversor' if micro else kind
        size = f'{power / 1000:g}kW' if kind == 'Inversor' else f'{power:g}W'
        c = {'id': f'sf-{kind}-{model}', 'name': f'{label} {brand} {size} {model}', 'kind': kind, 'brand': brand,
             'model': model, 'quantity': quantity, 'power': power, 'unitPrice': None, 'imageUrl': None}
        if kind == 'Inversor':
            c['maxPvPower'] = watts(d.get('potência máx. entrada'))
            c['network'] = offer.network
        components.append(c)
    modules = [c for c in components if c['kind'] == 'Módulo']
    inverters = [c for c in components if c['kind'] == 'Inversor']
    price = brl(offer.total)
    if not modules or not inverters or not price:
        return None
    power = sum(component_watts(c) * c['quantity'] for c in modules)
    return {'name': f'Kit Solfácil • {power / 1000:g} kWp', 'kind': 'Kit fotovoltaico', 'supplier': SUPPLIER,
            # 'fortlev-kit' é o nome interno de "kit cotado" em todo o CRM, não o fornecedor.
            'source': 'fortlev-kit', 'power': power, 'price': price, 'pixPrice': brl(offer.pix), 'stock': 1, 'stockVerified': False,
            'hasPhoto': False, 'imageUrl': None, 'imageLabel': None, 'imageUrls': [], 'components': components,
            'inverter': ', '.join(c['name'] for c in inverters), 'module': ', '.join(c['name'] for c in modules),
            'panels': sum(c['quantity'] for c in modules), 'freight': None, 'validUntil': None, 'fortlevReference': '',
            'solfacilSkus': [x.model_dump() for x in offer.skus], 'surfaceName': offer.structure}

def install_solfacil(app, g):
    ctx = g['context']
    Candidate = g['Base'].metadata.tables['fortlev_quote_candidate']

    @app.post('/api/solfacil/kits')
    def kits(body: OffersRequest, c=Depends(ctx)):
        from proposal_policy import allowed_brand, brand_category
        from v17 import cent, commercial_cash_totals
        d, u, _ = c
        g['req_role'](u, {'owner', 'admin'})
        s = body.selection
        if s.system != 'On-grid':
            raise HTTPException(422, 'Kits Solfácil disponíveis na proposta só para sistema on-grid.')
        policy = g['sv_proposal_policy'](d, u.org_id)
        rules = g['v236_quote_rules'](d, u.org_id)
        commission = g['v23_prefs'](d, u.org_id).commissionPct
        roof = ROOF_GROUPS[s.surface][1] if s.surface in ROOF_GROUPS else s.roofType
        low = s.consume * 620 / 80 if s.consume is not None else s.power * 1000
        unique, hidden = {}, {}
        def hide(reason):
            hidden[reason] = hidden.get(reason, 0) + 1
        seen = set()
        for offer in body.offers:
            skus = tuple(sorted((x.sku, x.amount) for x in offer.skus))
            if (skus, offer.total) in seen:
                continue
            seen.add((skus, offer.total))
            p = offer_kit(offer)
            if p is None:
                hide('incomplete'); continue
            if not network_matches(offer.network, s.phase, s.voltage):
                hide('electrical'); continue
            if not allowed_brand(p, policy.excludedBrands):
                hide('brand'); continue
            if kit_dc_screen(p, policy.maxOverloadPct) != 'ok':
                hide('overload'); continue
            if not kit_electrical_compatible(p, s.phase, s.voltage, policy.maxOverloadPct):
                hide('module700' if any(high_power_module(x) for x in p['components']) else 'electrical'); continue
            # Mesma faixa da busca Fortlev, com folga de 3% para baixo na busca por kWp (arredondamento de placas).
            if not kit_meets_consumption(p, s.consume) or not low * (.97 if s.consume is None else 1) - 1e-6 <= p['power'] <= low * 1.5 + 1e-6:
                hide('size'); continue
            inverter_watts = sum(component_watts(x) * x['quantity'] for x in p['components'] if brand_category(x) in ('inverter', 'micro'))
            _, sale, *_ = commercial_cash_totals(cent(p['price']), p['panels'], roof, rules, commission, Decimal(0), False, 0)
            p.update(id='ftk-' + uuid.uuid4().hex, expiresAt=time.time() + 900, selection=s.model_dump(), requestedPower=s.power,
                     queryPower=s.power, alternativePower=False, resolvedSurface=None, roofGroup=s.surface if s.surface in ROOF_GROUPS else None,
                     dcSizingStatus='ok', dcAcRatio=p['power'] / inverter_watts, maxOverloadPct=policy.maxOverloadPct, salePrice=float(sale))
            if skus not in unique or p['price'] < unique[skus]['price']:
                unique[skus] = p
        result = sorted(unique.values(), key=lambda x: x['salePrice'])
        for p in result:
            d.execute(Candidate.insert().values(id=p['id'], org_id=u.org_id, body=json.dumps(p, ensure_ascii=False)))
        d.commit()
        return {'kits': result, 'hidden': hidden}
