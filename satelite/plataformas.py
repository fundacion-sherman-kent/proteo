"""Estructuras fijas en el mar (petróleo, eólicas y sin identificar) que el radar de Sentinel-1 ve en la región, y
cuáles aparecieron en los últimos doce meses. Capa de Global Fishing Watch (Paolo et al., 2024), uso no comercial,
con la mención "Powered by Global Fishing Watch". La clave llega en GFW_TOKEN y no va en la página.

    python plataformas.py <carpeta de salida>

Una estructura nueva puede ser un pozo, una boya de carga, un parque o un buque fondeado mucho tiempo: hay que mirarla."""
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import mapbox_vector_tile

API = 'https://gateway.api.globalfishingwatch.org/v3/datasets/public-fixed-infrastructure-filtered:latest/context-layers'
ZOOM = 5
OESTE, SUR, ESTE, NORTE = -120, -60, -30, 33
AGUAS = Path(__file__).resolve().parent.parent / 'historia' / 'aguas.json'


def tesela(lat, lon):
    n = 2 ** ZOOM
    r = math.radians(lat)
    return int((lon + 180) / 360 * n), int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n)


def pedir(x, y):
    pedido = urllib.request.Request(f'{API}/{ZOOM}/{x}/{y}', headers={'Authorization': 'Bearer ' + os.environ['GFW_TOKEN'], 'User-Agent': 'Proteo'})
    for espera in (20, 60, None):
        try:
            with urllib.request.urlopen(pedido, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return b''
            if e.code not in (429, 503, 524) or espera is None:
                raise
            time.sleep(espera)


def dentro(anillos, x, y):
    si = False
    for r in anillos:
        for (x1, y1), (x2, y2) in zip(r, r[1:] + r[:1]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                si = not si
    return si


def milis(v):
    """La fecha en milisegundos. La capa la manda como texto, en número o escrita; vacía si no corresponde."""
    s = str('' if v is None else v).strip()
    if s in ('', 'null', 'None'):
        return 0
    try:
        return float(s)
    except ValueError:
        d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp() * 1000


def main():
    if not os.environ.get('GFW_TOKEN'):
        sys.exit('Falta el secreto GFW_TOKEN')
    salida = Path(sys.argv[1])
    salida.mkdir(parents=True, exist_ok=True)
    x0, y0 = tesela(NORTE, OESTE)
    x1, y1 = tesela(SUR, ESTE)
    todas = {}
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            crudo = pedir(x, y)
            for capa in (mapbox_vector_tile.decode(crudo).values() if crudo else []):
                for f in capa['features']:
                    p = f['properties']
                    if OESTE <= float(p['lon']) <= ESTE and SUR <= float(p['lat']) <= NORTE:
                        todas[p['structure_id']] = p
            time.sleep(.3)
    if not todas:
        sys.exit('La capa no devolvió ninguna estructura')
    for p in todas.values():
        p['lat'], p['lon'] = float(p['lat']), float(p['lon'])
        p['desde'], p['fin'] = milis(p.get('structure_start_date')), milis(p.get('structure_end_date'))
    aguas = json.loads(AGUAS.read_text(encoding='utf-8')) if AGUAS.exists() else []
    for p in todas.values():
        p['iso'] = next((iso for iso, anillos in aguas if dentro(anillos, p['lon'], p['lat'])), None)
    # el recuadro pedido alcanza aguas de Estados Unidos: se sacan las que no son de un país de la región
    ajena = lambda p: not p['iso'] and ((p['lon'] > -100 and p['lat'] > 24) or (17.7 < p['lat'] < 18.7 and -67.5 < p['lon'] < -64.4))
    print('  fuera de la región (Estados Unidos):', sum(ajena(p) for p in todas.values()))
    todas = {k: p for k, p in todas.items() if not ajena(p)}
    fecha = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).strftime('%Y-%m-%d') if ms else None
    hasta = max(max(p['fin'], p['desde']) for p in todas.values())
    corte = (datetime.fromtimestamp(hasta / 1000, timezone.utc) - timedelta(days=365)).timestamp() * 1000
    sigue = lambda p: not p['fin'] or p['fin'] >= hasta - 120 * 864e5     # sin fecha de fin: sigue ahí
    # la que aparece donde otra dejó de verse (a menos de 150 m) suele ser la misma, no una obra nueva
    idas = {}
    for p in todas.values():
        if not sigue(p):
            idas.setdefault((round(p['lat'], 2), round(p['lon'], 2)), []).append(p)
    def reaparece(p):
        for dy in (-.01, 0, .01):
            for dx in (-.01, 0, .01):
                for v in idas.get((round(p['lat'] + dy, 2), round(p['lon'] + dx, 2)), []):
                    if v['desde'] < p['desde'] and math.hypot(v['lat'] - p['lat'], (v['lon'] - p['lon']) * math.cos(math.radians(p['lat']))) < .00135:
                        return True
        return False
    recientes = [p for p in todas.values() if p['desde'] >= corte and sigue(p)]
    firmes = [p for p in recientes if p.get('label_confidence') in ('high', 'medium') and not reaparece(p)]
    print(f'  aparecidas en doce meses y aún presentes: {len(recientes)} · firmes: {len(firmes)}')
    nuevas = [{'id': p['structure_id'], 'lat': round(p['lat'], 4), 'lon': round(p['lon'], 4), 'tipo': p.get('label'),
               'confianza': p.get('label_confidence'), 'desde': fecha(p['desde']), 'iso': p['iso']}
              for p in firmes]
    nuevas.sort(key=lambda f: f['desde'] or '', reverse=True)
    vigentes = [p for p in todas.values() if sigue(p)]
    (salida / 'plataformas.json').write_text(json.dumps({
        'hecho': int(time.time()), 'hasta': fecha(hasta), 'vistas': len(vigentes), 'tipos': Counter(p.get('label') for p in vigentes),
        'paises': Counter(p['iso'] for p in vigentes if p['iso']), 'nuevas': nuevas,
        'todas': [[round(p['lat'], 3), round(p['lon'], 3), p['iso'] or '', p.get('label') or ''] for p in vigentes]}, ensure_ascii=False), encoding='utf-8')
    print(len(todas), 'estructuras ·', len(vigentes), 'vigentes ·', len(nuevas), 'nuevas en doce meses · dato hasta', fecha(hasta))
    print('  nuevas por tipo', dict(Counter(f['tipo'] for f in nuevas)), '· por país', dict(Counter(f['iso'] for f in nuevas).most_common(8)))


if __name__ == '__main__':
    main()
