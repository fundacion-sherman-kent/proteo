"""El parte diario por país: qué hay ahora en sus aguas, qué pasó estos días y en qué se aparta de lo habitual.
Corre después de juntar.py, cada tres horas. Escribe parte.json en la carpeta de la historia.

Solo cuenta y compara; no concluye. La apreciación, si la hay, la escribe una persona en apreciacion.json.

Uso: python -I -X utf8 parte.py <carpeta de la historia> <index.html de la página>"""
import json
import math
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

A = Path(__file__).resolve().parent
sys.path.insert(0, str(A))
from juntar import AMERICA, TERRITORIO, dentro

AHORA = datetime.now(timezone.utc)
HOY = AHORA.date().isoformat()
CORTE = '2027-01-01'                  # desde ese día la fuente no recibe AISHub: lo anterior no sirve de base
BASE_MINIMA = 7                       # días de historia antes de decir que algo se aparta de lo habitual
OBSERVADAS = {'CN': 'China', 'HK': 'China', 'MO': 'China', 'RU': 'Rusia', 'IR': 'Irán'}
TRES = {'CHN': 'China', 'HKG': 'China', 'RUS': 'Rusia', 'IRN': 'Irán'}
MEDIDAS = (('total', 'embarcaciones que emiten señal'), ('extra', 'de fuera de América'), ('china', 'de China'),
           ('rusia', 'de Rusia'), ('iran', 'de Irán'), ('pesca', 'de pesca'))
RAW = 'https://raw.githubusercontent.com/fundacion-sherman-kent/proteo'


def hace(dias):
    return (AHORA.date() - timedelta(days=dias)).isoformat()


def pedir(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'proteo-parte'}), timeout=120) as r:
        return json.loads(r.read())


def intentar(nombre, funcion, faltan):
    try:
        return funcion()
    except Exception as e:
        print('no llegó', nombre, type(e).__name__, e)
        faltan.append(nombre)
        return None


def cuentas_de(foto):
    paises = {}
    for k, v in foto['cuentas'].items():
        zona, bandera, tipo = k.split('|')
        if not zona:
            continue
        p = paises.setdefault(zona, dict.fromkeys((m for m, _ in MEDIDAS), 0))
        p['total'] += v
        p['extra'] += v if bandera and bandera not in AMERICA and bandera not in TERRITORIO else 0
        p['china'] += v if OBSERVADAS.get(bandera) == 'China' else 0
        p['rusia'] += v if bandera == 'RU' else 0
        p['iran'] += v if bandera == 'IR' else 0
        p['pesca'] += v if tipo == 'pesca' else 0
    return paises


def historia(carpeta):
    """(cuentas de la última foto, lo habitual por país, cuántos días de base, hora de la foto)."""
    archivos = sorted(carpeta.glob('????-??-??.json'))
    ultimo = json.loads(archivos[-1].read_text(encoding='utf-8'))['fotos'][-1]
    ahora, hora = cuentas_de(ultimo), f"{archivos[-1].stem}T{ultimo['hora']}:00Z"
    diarios = []
    for a in [a for a in archivos if CORTE <= a.stem < HOY][-30:]:
        # solo se comparan fotos armadas con las mismas redes: con AISHub o sin ella
        fotos = [cuentas_de(f) for f in json.loads(a.read_text(encoding='utf-8'))['fotos'] if bool(f.get('aishub')) == bool(ultimo.get('aishub'))]
        if not fotos:
            continue
        zonas = set().union(*fotos) if fotos else set()
        diarios.append({z: {m: sum(f.get(z, {}).get(m, 0) for f in fotos) / len(fotos) for m, _ in MEDIDAS} for z in zonas})
    habitual = {}
    if len(diarios) >= BASE_MINIMA:
        for z in set().union(*diarios):
            habitual[z] = {m: round(statistics.median(d.get(z, {}).get(m, 0) for d in diarios), 1) for m, _ in MEDIDAS}
    return ahora, habitual, len(diarios), hora


def main(carpeta, pagina):
    aguas = json.loads((A / 'aguas.json').read_text(encoding='utf-8'))
    cajas = []
    for iso, anillos in aguas:
        xs, ys = [p[0] for r in anillos for p in r], [p[1] for r in anillos for p in r]
        cajas.append((iso, anillos, min(xs), min(ys), max(xs), max(ys)))

    def zona(lat, lon):
        return next((iso for iso, rs, x0, y0, x1, y1 in cajas if x0 <= lon <= x1 and y0 <= lat <= y1 and dentro(rs, lon, lat)), None)

    D = json.loads(re.search(r'<script id="datos" type="application/json">(.*?)</script>', pagina.read_text(encoding='utf-8'), re.S)[1].replace('<\\/', '</'))
    ahora, habitual, base, hora = historia(carpeta / 'datos')
    faltan = []
    paises = {iso: {'iso': iso, 'nombre': D['nombres'].get(iso, iso), 'encuentros': [], 'merodeos': [], 'radar': None,
                    'aviones': [], 'manchas': [], 'robos': [], 'avisos': []} for iso, *_ in cajas if iso in D['nombres']}

    def frente(lat, lon, tope=1.7):
        """El país cuyas aguas quedan a menos de unas 100 millas del punto, para lo que pasa justo afuera."""
        k, mejor, cual = math.cos(math.radians(lat)), tope * tope, None
        for iso, rs, x0, y0, x1, y1 in cajas:
            if x0 - tope / k <= lon <= x1 + tope / k and y0 - tope <= lat <= y1 + tope:
                for r in rs:
                    for x, y in r:
                        d = ((x - lon) * k) ** 2 + (y - lat) ** 2
                        if d < mejor:
                            mejor, cual = d, iso
        return cual

    def poner(lat, lon, clave, dato):
        z = zona(lat, lon)
        if z is None:
            z, dato['afuera'] = frente(lat, lon), True
        if z in paises:
            paises[z][clave].append(dato)

    gfw = intentar('Global Fishing Watch', lambda: pedir(f'{RAW}/vivo-gfw/gfw.json?t={int(time.time())}'), faltan) or {}
    for lat, lon, dia, horas, uno, otro in gfw.get('encuentros', []):
        if dia >= hace(10):
            poner(lat, lon, 'encuentros', {'dia': dia, 'horas': horas, 'barcos': [uno[0] or uno[2], otro[0] or otro[2]],
                                           'banderas': [uno[1], otro[1]], 'lat': lat, 'lon': lon})
    for lat, lon, dia, horas, barco in gfw.get('merodeo', []):
        if dia >= hace(10):
            poner(lat, lon, 'merodeos', {'dia': dia, 'horas': horas, 'barco': barco[0] or barco[2], 'bandera': barco[1], 'lat': lat, 'lon': lon})
    for lat, lon, n, dia in gfw.get('radar', []):
        z = zona(lat, lon)
        if z in paises and dia >= hace(14):
            paises[z]['radar'] = (paises[z]['radar'] or 0) + n

    aviones = intentar('aviones militares', lambda: pedir(f'{RAW}/vivo/aviones.json?t={int(time.time())}'), faltan)
    if aviones and time.time() - aviones['hora'] < 3600:
        for hexa, vuelo, matricula, tipo, lat, lon, *_ in aviones['filas']:
            poner(lat, lon, 'aviones', {'tipo': tipo, 'vuelo': vuelo or matricula or hexa})

    def manchas():
        momento = lambda d: (AHORA - timedelta(days=d)).strftime('%Y-%m-%dT%H:%M:%SZ')
        u = ('https://api.cerulean.skytruth.org/collections/public.slick_plus/items?bbox=-120,-60,-20,32&datetime=' + f'{momento(10)}/{momento(-1)}'
             + '&datetime-column=slick_timestamp&filter=' + urllib.parse.quote('area>5000000 AND machine_confidence>0.6')
             + '&sortby=-slick_timestamp&limit=1000&f=geojson&bbox-only=true&properties=slick_timestamp,area,machine_confidence')
        for f in pedir(u)['features']:
            pts = [f['geometry']['coordinates']]
            while isinstance(pts[0][0], list):
                pts = [q for grupo in pts for q in grupo]
            lon, lat = sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts)
            poner(lat, lon, 'manchas', {'dia': f['properties']['slick_timestamp'][:10], 'km2': round(f['properties']['area'] / 1e6, 1), 'lat': round(lat, 3), 'lon': round(lon, 3)})
    intentar('manchas en el agua', manchas, faltan)

    def asam():
        u = ('https://services.arcgis.com/nGt4QxSblgDfeJn9/arcgis/rest/services/NGA_ASAM/FeatureServer/0/query?where=1%3D1&outFields=Reference,DateOfOcc,Aggressor,Victim'
             '&geometry=-125,-60,-20,34&geometryType=esriGeometryEnvelope&inSR=4326&spatialRel=esriSpatialRelIntersects&outSR=4326&f=json&orderByFields=DateOfOcc%20DESC&resultRecordCount=200')
        for f in pedir(u)['features']:
            a, g = f['attributes'], f.get('geometry')
            d = a.get('DateOfOcc')
            dia = datetime.fromtimestamp(d / 1000, timezone.utc).date().isoformat() if isinstance(d, (int, float)) else str(d)[:10]
            if g and dia >= hace(30):
                poner(g['y'], g['x'], 'robos', {'dia': dia, 'que': f"{a.get('Aggressor') or 'Agresores sin identificar'} contra {a.get('Victim') or 'un barco sin identificar'}", 'fuente': 'NGA ASAM'})
    intentar('piratería de la marina de Estados Unidos', asam, faltan)
    for r in D['pirateria']['filas']:
        if r['fecha'] >= hace(30):
            poner(r['lat'], r['lon'], 'robos', {'dia': r['fecha'], 'que': r['resumen'], 'fuente': r.get('url', '')})
    for a in D['avisos']['filas']:
        if not a.get('vence') or a['vence'] >= HOY:
            poner(a['lat'], a['lon'], 'avisos', {'dia': a['emitido'], 'que': a['resumen'], 'categoria': a['categoria'], 'fuente': a.get('url', '')})

    for iso, p in paises.items():
        p['ahora'] = ahora.get(iso, dict.fromkeys((m for m, _ in MEDIDAS), 0))
        p['habitual'] = habitual.get(iso)
        cambios = []
        if p['habitual']:
            for m, nombre in MEDIDAS:
                v, h = p['ahora'][m], p['habitual'][m]
                if abs(v - h) >= 3 and (v >= h * 1.5 or v <= h * .5):
                    cambios.append(f'{"Más" if v > h else "Menos"} {"embarcaciones " if m != "total" else ""}{nombre}: {v} ahora; lo habitual es {h:g}.')
        tres = [e for e in p['encuentros'] if any(b in TRES for b in e['banderas'])]
        if tres:
            cambios.append(f'{len(tres)} {"encuentro" if len(tres) == 1 else "encuentros"} en el mar en estos días con barcos de ' + ', '.join(sorted({TRES[b] for e in tres for b in e['banderas'] if b in TRES})) + '.')
        nuevos = [x for k in ('robos', 'avisos') for x in p[k] if x['dia'] >= hace(1)]
        if nuevos:
            cambios.append(f'{len(nuevos)} {"hecho o aviso" if len(nuevos) == 1 else "hechos o avisos"} de ayer u hoy.')
        p['cambios'] = cambios
        for k in ('encuentros', 'merodeos', 'manchas', 'robos', 'avisos'):
            p[k].sort(key=lambda x: x['dia'], reverse=True)
    lista = sorted(paises.values(), key=lambda p: (-len(p['cambios']), -(p['ahora']['china'] + p['ahora']['rusia'] + p['ahora']['iran']), -p['ahora']['total'], p['nombre']))
    nota = A / 'apreciacion.json'
    salida = {'hecho': int(time.time()), 'foto': hora, 'dias_de_base': base, 'base_minima': BASE_MINIMA, 'gfw_hasta': max((f[2] for f in gfw.get('encuentros', [])), default=None),
              'faltan': faltan, 'medidas': [list(m) for m in MEDIDAS], 'apreciacion': json.loads(nota.read_text(encoding='utf-8')) if nota.exists() else None, 'paises': lista}
    (carpeta / 'parte.json').write_text(json.dumps(salida, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(len(lista), 'países ·', sum(bool(p['cambios']) for p in lista), 'con novedades ·', base, 'días de base · faltan:', faltan)


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    main(Path(sys.argv[1]), Path(sys.argv[2]))
