"""One shared, versioned pre-sale layout per lead. No changes to the sale or work order."""
import json
import os
from typing import Annotated, Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import update, select
from sqlalchemy.exc import IntegrityError


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)


Distance = Annotated[float, Field(ge=-1000, le=1000)]
Point = tuple[Distance, Distance]
Sun = Annotated[float, Field(gt=0, le=12)]


class Shape(Strict):
    kind: Literal['roof', 'obstacle']
    points: list[Point] = Field(min_length=3, max_length=40)
    rise: float = Field(default=0, ge=0, le=100)
    moves: dict[Annotated[str, Field(pattern=r'^\d{1,4}-\d{1,4}$')], Point] = Field(default_factory=dict, max_length=2000)
    landscape: bool = False
    removed: list[str] = Field(default_factory=list, max_length=2000)
    tilt: float = Field(default=0, ge=0, le=75)
    azimuth: float = Field(default=0, ge=0, lt=360)

    @staticmethod
    def check_size(shapes):
        if sum(len(s.moves) for s in shapes) > 2000 or sum(len(s.removed) for s in shapes) > 2000 or any(
                len(i) > 16 for s in shapes for i in s.removed):
            raise HTTPException(422, 'Seleção de módulos muito grande.')


class Photo(Strict):
    data: str = Field(max_length=520000, pattern=r'^data:image/jpeg;base64,/9j/[A-Za-z0-9+/]+=*$')
    width: float = Field(ge=1, le=1000)
    ratio: float = Field(ge=.1, le=10)


class Electrical(Strict):
    voc: float | None = Field(default=None, ge=0.001, le=10000)
    vmp: float | None = Field(default=None, ge=0.001, le=10000)
    isc: float | None = Field(default=None, ge=0.001, le=10000)
    imp: float | None = Field(default=None, ge=0.001, le=10000)
    system: float | None = Field(default=None, ge=0.001, le=10000)
    ac: float | None = Field(default=None, ge=0.001, le=10000)
    dc: float | None = Field(default=None, ge=0.001, le=10000)
    max: float | None = Field(default=None, ge=0.001, le=10000)
    start: float | None = Field(default=None, ge=0.001, le=10000)
    lo: float | None = Field(default=None, ge=0.001, le=10000)
    hi: float | None = Field(default=None, ge=0.001, le=10000)
    amps: float | None = Field(default=None, ge=0.001, le=10000)
    short: float | None = Field(default=None, ge=0.001, le=10000)
    bv: float | None = Field(default=None, ge=-2, le=0)
    bm: float | None = Field(default=None, ge=-2, le=0)
    ai: float | None = Field(default=None, ge=0, le=2)
    gain: float | None = Field(default=None, ge=1, le=3)
    cold: float | None = Field(default=None, ge=-60, le=70)
    hot: float | None = Field(default=None, ge=0, le=110)
    tracks: int | None = Field(default=None, ge=1, le=64)
    ports: int | None = Field(default=None, ge=1, le=16)
    wires: int | None = Field(default=None, ge=1, le=10)
    run: float | None = Field(default=None, ge=0, le=10000)
    line: float | None = Field(default=None, ge=0, le=10000)
    pipe: float | None = Field(default=None, ge=0, le=10000)
    earth: float | None = Field(default=None, ge=0, le=10000)
    plan: str = Field(default='', max_length=32000)
    source: str = Field(default='', max_length=240)
    micro: bool = False


class Profile(Strict):
    kind: Literal['module', 'inverter']
    ref: str = Field(min_length=1, max_length=160, pattern=r'^(ft|local):[a-zA-Z0-9_.:-]+$')
    data: Electrical
    watts: int | None = Field(default=None, ge=50, le=1000)
    width: float | None = Field(default=None, ge=.3, le=4)
    height: float | None = Field(default=None, ge=.3, le=4)


class Layout(Strict):
    moduleRef: str = Field(default='', max_length=160)
    inverterRef: str = Field(default='', max_length=160)
    design: Electrical | None = None
    photo: Photo | None = None
    origin: tuple[Annotated[float, Field(ge=-80, le=80)], Annotated[float, Field(ge=-180, le=180)]] | None
    shapes: list[Shape] = Field(max_length=20)
    watts: int = Field(ge=50, le=1000)
    width: float = Field(ge=.3, le=4)
    height: float = Field(ge=.3, le=4)
    margin: float = Field(ge=0, le=10)
    gap: float = Field(ge=0, le=2)
    consumption: float = Field(ge=0, le=1e9)
    losses: float = Field(ge=0, le=95)
    hsp: Sun
    monthly: list[Sun] | None = Field(default=None, min_length=12, max_length=12)
    surface: str = Field(max_length=64, pattern=r'^[a-z:-]*$')
    module: str = Field(max_length=240)
    inverter: str = Field(max_length=240)


class MapSettings(Strict):
    public_key: str = Field(max_length=128, pattern=r'^(?:[A-Za-z0-9_-]{8,128})?$')


class Save(Strict):
    revision: int = Field(ge=0, le=2**31)
    layout: Layout


def install(app, g):
    Config = g['PlatformConfig']
    map_id = 'study-map:platform'

    def global_map(d):
        row = d.get(Config, map_id)
        # A saved empty value intentionally disables even the deployment fallback.
        return row.value if row else os.getenv('SV_MAPTILER_PUBLIC_KEY', '').strip()

    def map_status(d):
        row = d.get(Config, map_id)
        return {'configured': bool(global_map(d)),
                'source': 'platform' if row else ('environment' if global_map(d) else 'none')}

    @app.get('/api/platform/maptiler')
    def platform_map(c=Depends(g['sv_admin_context'])):
        return map_status(c[0])

    @app.put('/api/platform/maptiler')
    def store_platform_map(body: MapSettings, c=Depends(g['sv_admin_context'])):
        d, admin, _ = c
        d.merge(Config(id=map_id, value=body.public_key))
        d.add(g['PlatformAudit'](admin_id=admin.id, action='maptiler.update',
                                  detail=json.dumps({'enabled': bool(body.public_key)})))
        d.commit()
        return map_status(d)


    def key(d, user, lead_id):
        g['write_kind']('proposals', user)
        lead = g['get_record'](d, user.org_id, 'leads', lead_id)
        return f'solar-study:{user.org_id}:{lead.id}'

    def profile_prefix(user):
        return f'study-profile:{user.org_id}:'

    @app.get('/api/solar-studies/equipment/profiles')
    def profiles(c=Depends(g['context'])):
        d, user, _ = c
        g['write_kind']('proposals', user)
        return [json.loads(v) for v in d.scalars(select(Config.value).where(
            Config.id.startswith(profile_prefix(user), autoescape=True)))]

    @app.put('/api/solar-studies/equipment/profiles')
    def store_profile(body: Profile, c=Depends(g['context'])):
        d, user, _ = c
        g['req_role'](user, {'owner', 'admin'})
        g['write_kind']('proposals', user)
        module = body.kind == 'module'
        fields = ('voc vmp isc imp system bv bm ai' if module else
                  'ac dc max start lo hi amps short tracks ports micro').split()
        if not body.data.source.strip() or (module and not all((body.width, body.height, body.watts))):
            raise HTTPException(422, 'Informe referência e medidas da ficha.')
        data = body.data.model_dump(include=set(fields + ['source']), exclude_none=True)
        if not all(k in data for k in fields):
            raise HTTPException(422, 'Complete a ficha do equipamento antes de compartilhar.')
        if (module and (data['imp'] > data['isc'] or data['vmp'] >= data['voc'] or
                        abs(data['imp'] * data['vmp'] - body.watts) > .05 * body.watts)) or (
                not module and (not data['lo'] < data['hi'] <= data['max'] or
                                data['start'] > data['max'] or data['short'] < data['amps'])):
            raise HTTPException(422, 'Revise os limites elétricos da ficha.')
        value = dict(kind=body.kind, ref=body.ref, data=data)
        if module:
            value.update(width=body.width, height=body.height, watts=body.watts)
        ident = profile_prefix(user) + body.kind + ':' + body.ref
        d.merge(Config(id=ident, value=json.dumps(value)))
        g['add_audit'](d, user, user.org_id, 'solar-study.profile', {'equipment': body.ref})
        d.commit()
        return value

    @app.get('/api/solar-studies/{lead_id}')
    def read(lead_id: str, c=Depends(g['context'])):
        d, user, _ = c
        row = d.get(Config, key(d, user, lead_id))
        result = json.loads(row.value) if row else {'revision': 0, 'layout': None}
        # Only a domain-restricted, browser-facing map key belongs here.
        result['satelliteKey'] = global_map(d)
        result['canProject'] = user.role in {'owner', 'admin', 'manager'}
        result['manageMap'] = False
        result['manageProfiles'] = user.role in {'owner', 'admin'}
        return result

    @app.put('/api/solar-studies/{lead_id}/map')
    def map_settings(lead_id: str, body: MapSettings, c=Depends(g['context'])):
        d, user, _ = c
        g['req_role'](user, {'owner', 'admin'})
        key(d, user, lead_id)
        raise HTTPException(403, 'O satélite é configurado exclusivamente pela administração da plataforma.')

    @app.put('/api/solar-studies/{lead_id}')
    def save(lead_id: str, body: Save, c=Depends(g['context'])):
        d, user, _ = c
        ident = key(d, user, lead_id)
        Shape.check_size(body.layout.shapes)
        row = d.get(Config, ident)
        previous = row.value if row else None
        conflict = HTTPException(409, 'Outra pessoa salvou este estudo. Reabra para ver a última versão.')
        if (json.loads(previous)['revision'] if previous else 0) != body.revision:
            raise conflict
        revision = body.revision + 1
        value = json.dumps({'revision': revision, 'layout': body.layout.model_dump()}, ensure_ascii=False)
        if row:
            changed = d.execute(update(Config).where(Config.id == ident, Config.value == previous)
                                .values(value=value).execution_options(synchronize_session=False))
            if changed.rowcount != 1:
                raise conflict
        else:
            d.add(Config(id=ident, value=value))
        try:
            g['add_audit'](d, user, user.org_id, 'solar-study.save', {'leadId': lead_id, 'revision': revision})
            d.commit()
        except IntegrityError:
            d.rollback()
            raise conflict from None
        return {'revision': revision}
