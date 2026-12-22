"""Leitura da geração nos portais dos fabricantes de inversor.

Cada portal vira duas funções: listar as usinas da conta e trazer a geração por dia. Só leitura, nada é alterado no portal.
Endereços e campos conferidos na documentação de cada fabricante:
Growatt OpenAPI v1 (token), SolisCloud API (KeyID e KeySecret), Huawei FusionSolar Northbound (usuário e SystemCode) e SolarEdge Monitoring API (API key).
A Deye já tinha conexão própria em v16.py e continua por lá; aqui só entra a leitura diária dela.
"""
import asyncio, base64, hashlib, hmac, json, math, re, time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
import httpx

TRANSPORT = None  # os testes trocam por um transporte falso
PAUSE = 1.0


class PortalError(Exception):
    pass


PORTALS = {
    'deye': {'name': 'DeyeCloud', 'fields': []},
    'growatt': {'name': 'Growatt', 'fields': ['token']},
    'solis': {'name': 'SolisCloud', 'fields': ['keyId', 'keySecret']},
    'huawei': {'name': 'Huawei FusionSolar', 'fields': ['host', 'user', 'code']},
    'solaredge': {'name': 'SolarEdge', 'fields': ['apiKey']},
}


def client():
    return httpx.Client(timeout=25, follow_redirects=False, transport=TRANSPORT)


def send(c, name, method, url, **kw):
    """Nunca devolve endereço, chave ou corpo do portal na mensagem de erro."""
    try:
        r = c.request(method, url, **kw)
    except httpx.TimeoutException:
        raise PortalError(f'{name} demorou para responder. Tente de novo em alguns minutos.') from None
    except httpx.HTTPError:
        raise PortalError(f'Não consegui falar com {name} agora.') from None
    if r.status_code in (401, 403):
        raise PortalError(f'{name} recusou a chave. Confira se ela está certa e liberada para leitura.')
    if r.status_code == 429:
        raise PortalError(f'{name} pediu para esperar: limite de consultas atingido.')
    if not 200 <= r.status_code < 300:
        raise PortalError(f'{name} respondeu com erro {r.status_code}.')
    try:
        x = r.json()
    except ValueError:
        raise PortalError(f'{name} respondeu algo que não é a leitura esperada.') from None
    if not isinstance(x, dict):
        raise PortalError(f'{name} respondeu algo que não é a leitura esperada.')
    return x, r


def number(v):
    try:
        v = float(str(v).replace(',', '.')) if v not in (None, '') else None
    except ValueError:
        return None
    return v if v is not None and math.isfinite(v) and v >= 0 else None


def clean_days(pairs, start, end):
    out = {}
    for d, v in pairs:
        d, v = str(d or '')[:10], number(v)
        if v is not None and re.fullmatch(r'\d{4}-\d{2}-\d{2}', d) and start <= d <= end:
            out[d] = round(v, 2)
    return sorted(out.items())


def station(i, name, kwp, online=None, city=''):
    return {'id': str(i), 'name': str(name or 'Usina ' + str(i))[:150], 'kwp': number(kwp) or 0, 'online': online, 'city': str(city or '')[:80]}


def span(start, end, size):
    a, z = date.fromisoformat(start), date.fromisoformat(end)
    while a <= z:
        b = min(z, a + timedelta(days=size - 1))
        yield a.isoformat(), b.isoformat()
        a = b + timedelta(days=1)


def months(start, end):
    m, out = start[:7], []
    while m <= end[:7]:
        out.append(m)
        y, k = int(m[:4]), int(m[5:7])
        m = f'{y + k // 12}-{k % 12 + 1:02d}'
    return out


# ---------- Growatt ----------
GROWATT = 'https://openapi.growatt.com/v1/'


def growatt(c, cfg, path, params):
    x, _ = send(c, 'Growatt', 'GET', GROWATT + path, params=params, headers={'token': cfg['token']})
    code = x.get('error_code')
    if code not in (0, '0'):
        raise PortalError('Growatt recusou o token. Peça um novo ou confira se ele tem acesso às usinas.' if str(code) in ('10011', '10001') else f'Growatt não liberou a leitura (código {str(code)[:8]}).')
    return x.get('data') or {}


def growatt_stations(cfg):
    out = []
    with client() as c:
        for page in range(1, 11):
            rows = growatt(c, cfg, 'plant/list', {'page': page, 'perpage': 100}).get('plants') or []
            out += [station(p['plant_id'], p.get('name'), p.get('peak_power'), None, p.get('city')) for p in rows if isinstance(p, dict) and p.get('plant_id') is not None]
            if len(rows) < 100:
                break
    return out


def growatt_days(cfg, sid, start, end):
    out = []
    with client() as c:
        for i, (a, b) in enumerate(span(start, end, 7)):
            if i:
                time.sleep(PAUSE)
            data = growatt(c, cfg, 'plant/energy', {'plant_id': sid, 'start_date': a, 'end_date': b, 'time_unit': 'day', 'page': 1, 'perpage': 100})
            out += [(x.get('date'), x.get('energy')) for x in data.get('energys') or [] if isinstance(x, dict)]
    return clean_days(out, start, end)


# ---------- SolisCloud ----------
SOLIS = 'https://www.soliscloud.com:13333'


def solis(c, cfg, path, body):
    raw = json.dumps(body, separators=(',', ':'))
    md5 = base64.b64encode(hashlib.md5(raw.encode()).digest()).decode()
    when = format_datetime(datetime.now(timezone.utc), usegmt=True)
    sign = base64.b64encode(hmac.new(cfg['keySecret'].encode(), f'POST\n{md5}\napplication/json\n{when}\n{path}'.encode(), hashlib.sha1).digest()).decode()
    x, _ = send(c, 'SolisCloud', 'POST', SOLIS + path, content=raw, headers={'Content-MD5': md5, 'Content-Type': 'application/json', 'Date': when, 'Authorization': f"API {cfg['keyId']}:{sign}"})
    if str(x.get('code')) != '0':
        raise PortalError(f"SolisCloud não liberou a leitura (código {str(x.get('code'))[:12]}).")
    return x.get('data')


def solis_stations(cfg):
    out = []
    with client() as c:
        for page in range(1, 11):
            data = solis(c, cfg, '/v1/api/userStationList', {'pageNo': page, 'pageSize': 100}) or {}
            rows = ((data.get('page') or {}).get('records')) or []
            out += [station(p['id'], p.get('stationName') or p.get('sno'), p.get('capacity'), {1: True, 2: False, 3: True}.get(p.get('state')), p.get('cityStr')) for p in rows if isinstance(p, dict) and p.get('id')]
            if len(rows) < 100:
                break
            time.sleep(PAUSE)
    return out


def solis_days(cfg, sid, start, end):
    out = []
    with client() as c:
        for i, m in enumerate(months(start, end)):
            if i:
                time.sleep(PAUSE)
            for x in solis(c, cfg, '/v1/api/stationMonth', {'id': str(sid), 'money': 'BRL', 'month': m, 'timeZone': -3}) or []:
                if not isinstance(x, dict):
                    continue
                v, unit = number(x.get('energy')), str(x.get('energyStr') or 'kWh').lower()
                d = str(x.get('dateStr') or '')[:10]
                if not d and number(x.get('date')):
                    d = (datetime.fromtimestamp(number(x['date']) / 1000, timezone.utc) - timedelta(hours=3)).date().isoformat()
                if v is not None:
                    out.append((d, v * {'mwh': 1000, 'wh': .001}.get(unit, 1)))
    return clean_days(out, start, end)


# ---------- Huawei FusionSolar ----------
def huawei_host(host):
    h = re.sub(r'^https?://', '', str(host or '').strip().lower()).split('/')[0]
    if not re.fullmatch(r'([a-z0-9-]+\.)*fusionsolar\.huawei\.com', h):
        raise PortalError('Use o endereço em que você entra no FusionSolar, como la5.fusionsolar.huawei.com.')
    return 'https://' + h


def huawei(cfg):
    base, c = huawei_host(cfg['host']), client()
    x, r = send(c, 'FusionSolar', 'POST', base + '/thirdData/login', json={'userName': cfg['user'], 'systemCode': cfg['code']})
    token = r.headers.get('xsrf-token') or r.cookies.get('XSRF-TOKEN')
    if x.get('success') is False or not token:
        c.close()
        raise PortalError('FusionSolar recusou o usuário ou o SystemCode da conta de integração.')

    def call(path, body):
        x, _ = send(c, 'FusionSolar', 'POST', base + '/thirdData/' + path, json=body, headers={'XSRF-TOKEN': token})
        if x.get('success') is False:
            code = str(x.get('failCode'))[:8]
            raise PortalError('FusionSolar pediu para esperar: muitas consultas seguidas.' if code == '407' else f'FusionSolar não liberou a leitura (código {code}).')
        return x.get('data')
    return c, call


def huawei_stations(cfg):
    c, call = huawei(cfg)
    with closing(c):
        out = []
        for page in range(1, 11):
            data = call('stations', {'pageNo': page}) or {}
            rows = data.get('list') if isinstance(data, dict) else data
            out += [station(p.get('plantCode'), p.get('plantName'), p.get('capacity'), None, '') for p in rows or [] if isinstance(p, dict) and p.get('plantCode')]
            if not isinstance(data, dict) or page >= int(number(data.get('pageCount')) or 1):
                break
        for k in range(0, len(out), 100):
            part = out[k:k + 100]
            state = {x.get('stationCode'): (x.get('dataItemMap') or {}).get('real_health_state') for x in call('getStationRealKpi', {'stationCodes': ','.join(p['id'] for p in part)}) or [] if isinstance(x, dict)}
            for p in part:
                p['online'] = {1: False, 2: True, 3: True}.get(int(number(state.get(p['id'])) or 0))
        return out


def huawei_days(cfg, sid, start, end):
    c, call = huawei(cfg)
    out = []
    with closing(c):
        for i, m in enumerate(months(start, end)):
            if i:
                time.sleep(PAUSE)
            at = int(datetime.fromisoformat(m + '-15T15:00:00+00:00').timestamp() * 1000)
            for x in call('getKpiStationDay', {'stationCodes': str(sid), 'collectTime': at}) or []:
                k, when = (x.get('dataItemMap') or {}), number(x.get('collectTime'))
                v = k.get('PVYield') if k.get('PVYield') is not None else k.get('inverter_power')
                if when and v is not None:
                    out.append(((datetime.fromtimestamp(when / 1000, timezone.utc) - timedelta(hours=3)).date().isoformat(), v))
    return clean_days(out, start, end)


# ---------- SolarEdge ----------
SOLAREDGE = 'https://monitoringapi.solaredge.com'


def solaredge_stations(cfg):
    with client() as c:
        x, _ = send(c, 'SolarEdge', 'GET', SOLAREDGE + '/sites/list', params={'size': 100, 'api_key': cfg['apiKey']})
    rows = ((x.get('sites') or {}).get('site')) or []
    return [station(p['id'], p.get('name'), p.get('peakPower'), None, (p.get('location') or {}).get('city')) for p in rows if isinstance(p, dict) and p.get('id') is not None]


def solaredge_days(cfg, sid, start, end):
    if not re.fullmatch(r'\d{1,12}', str(sid)):
        raise PortalError('Usina da SolarEdge inválida.')
    with client() as c:
        x, _ = send(c, 'SolarEdge', 'GET', f'{SOLAREDGE}/site/{sid}/energy', params={'timeUnit': 'DAY', 'startDate': start, 'endDate': end, 'api_key': cfg['apiKey']})
    e = x.get('energy') or {}
    k = {'wh': .001, 'kwh': 1, 'mwh': 1000}.get(str(e.get('unit') or 'Wh').lower(), .001)
    return clean_days([(v.get('date'), number(v['value']) * k) for v in e.get('values') or [] if isinstance(v, dict) and number(v.get('value')) is not None], start, end)


# ---------- Deye: a conexão é a de v16.py ----------
def deye_days(cfg, sid, start, end):
    import v16
    from fastapi import HTTPException
    try:
        data = asyncio.run(v16.fetch_station_detail(cfg, str(int(sid)), start, end))
    except (HTTPException, ValueError) as e:
        raise PortalError(str(getattr(e, 'detail', '') or 'Usina da Deye inválida.')[:200]) from None
    return clean_days([(x['date'], x['generation']) for x in data['days']], start, end)


STATIONS = {'growatt': growatt_stations, 'solis': solis_stations, 'huawei': huawei_stations, 'solaredge': solaredge_stations}
DAYS = {'growatt': growatt_days, 'solis': solis_days, 'huawei': huawei_days, 'solaredge': solaredge_days, 'deye': deye_days}
