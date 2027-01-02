"""Tarea diaria de Global Fishing Watch. La corre GitHub (gfw.yml) y deja gfw.json, mar.json y buques.json en la rama "vivo-gfw".

La clave llega en la variable GFW_TOKEN (secreto del repositorio). No va en la página ni en este archivo.
Condiciones: solo uso no comercial (CC BY-NC 4.0) y la leyenda "Powered by Global Fishing Watch" enlazada.
Documentación: https://globalfishingwatch.org/our-apis/documentation
"""
import datetime
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = 'https://gateway.api.globalfishingwatch.org/v3/'
DIAS = 14          # los datos llegan con varios días de atraso: se piden dos semanas
TOPE = 400         # hechos por tipo, para que el archivo siga siendo liviano
# el radar (Sentinel-1) mira sobre todo aguas cercanas a las costas; se pide por zonas para no agotar el tiempo del servicio
ZONAS_RADAR = {
    'Ecuador y Galápagos': (-93, -5, -79, 3),
    'Perú': (-84, -19, -70, -5),
    'Caribe sur': (-78, 8, -60, 16),
    'Plataforma argentina y uruguaya': (-66, -50, -52, -34),
    'Mar austral argentino y Malvinas': (-70, -58, -50, -50),
    'Sur y centro de Chile': (-80, -58, -71, -34),
}


def rectangulo(oeste, sur, este, norte):
    return {'type': 'Polygon', 'coordinates': [[[oeste, sur], [este, sur], [este, norte], [oeste, norte], [oeste, sur]]]}


REGION = rectangulo(-120, -60, -20, 32)


def pedir(camino, parametros, cuerpo=None, intentos=4):
    url = API + camino + '?' + urllib.parse.urlencode(parametros)
    pedido = urllib.request.Request(url, data=None if cuerpo is None else json.dumps(cuerpo).encode(), method='GET' if cuerpo is None else 'POST', headers={
        'Authorization': 'Bearer ' + os.environ['GFW_TOKEN'], 'Content-Type': 'application/json', 'User-Agent': 'Proteo'})
    for i in range(intentos):
        try:
            with urllib.request.urlopen(pedido, timeout=180) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detalle = e.read()[:300].decode('utf-8', 'replace')
            if e.code not in (429, 503, 524) or i == intentos - 1:
                raise RuntimeError(f'{camino}: {e.code} {detalle}') from None
            time.sleep(60 * (i + 1))


IDS = {}          # número MMSI -> identificador de Global Fishing Watch, para pedir después sus registros


def barco(v):
    v = v or {}
    if v.get('ssvid') and v.get('id'):
        IDS.setdefault(str(v['ssvid']), v['id'])
    return [(v.get('name') or '').strip()[:40], v.get('flag') or '', str(v.get('ssvid') or ''), v.get('type') or '']


def horas(e):
    a, b = (datetime.datetime.fromisoformat(e[k].replace('Z', '+00:00')) for k in ('start', 'end'))
    return round((b - a).total_seconds() / 3600)


def hechos(dataset, desde, hasta, filtro=None):
    """Todas las entradas de un tipo de hecho en la región (o de los barcos que diga el filtro), de a 500."""
    offset, salida = 0, []
    for _ in range(20):
        j = pedir('events', {'offset': offset, 'limit': 500},
                  {'datasets': [dataset], 'startDate': desde, 'endDate': hasta, **(filtro or {'geometry': REGION})})
        salida += j.get('entries', [])
        offset = j.get('nextOffset')
        if not offset:
            break
    return salida


def encuentros(desde, hasta):
    filas, vistos = [], set()
    for e in hechos('public-global-encounters-events:latest', desde, hasta):
        uno, otro = barco(e.get('vessel')), barco((e.get('encounter') or {}).get('vessel'))
        clave = (frozenset((uno[2], otro[2])), e['start'])      # el mismo encuentro viene una vez por cada barco
        if clave in vistos:
            continue
        vistos.add(clave)
        filas.append([round(e['position']['lat'], 3), round(e['position']['lon'], 3), e['start'][:10], horas(e), uno, otro])
    return sorted(filas, key=lambda f: f[2], reverse=True)[:TOPE]


def merodeo(desde, hasta):
    """Barcos que dan vueltas 12 horas o más, a más de 50 km de la costa."""
    filas = []
    for e in hechos('public-global-loitering-events:latest', desde, hasta):
        m = e.get('loitering') or {}
        # más de un mes en el mismo sector es una instalación fija (las plataformas petroleras tapaban a los barcos)
        if not 12 <= (m.get('totalTimeHours') or 0) <= 720 or (m.get('averageDistanceFromShoreKm') or 0) < 50:
            continue
        filas.append([round(e['position']['lat'], 3), round(e['position']['lon'], 3), e['start'][:10],
                      round(m['totalTimeHours']), barco(e.get('vessel'))])
    return sorted(filas, key=lambda f: f[3], reverse=True)[:TOPE]


def radar(desde, hasta):
    """Detecciones de radar que no coinciden con ninguna señal, sumadas en celdas de un décimo de grado."""
    celdas, faltan = {}, []
    parametros = {'spatial-resolution': 'HIGH', 'temporal-resolution': 'DAILY', 'datasets[0]': 'public-global-sar-presence:latest',
                  'date-range': f'{desde},{hasta}', 'format': 'JSON', 'filters[0]': "matched='false'"}
    for nombre, caja in ZONAS_RADAR.items():          # el servicio admite un informe por vez
        try:
            forma = rectangulo(*caja)
            try:
                j = pedir('4wings/report', parametros, {'geojson': forma})
            except RuntimeError as e:
                if ': 422 ' not in str(e):
                    raise
                j = pedir('4wings/report', parametros, {'geojson': json.dumps(forma)})     # la documentación muestra ambas formas
            for entrada in j.get('entries', []):
                for filas in entrada.values():
                    for d in filas or []:
                        k = (round(d['lat'], 1), round(d['lon'], 1))
                        n, ultima = celdas.get(k, (0, ''))
                        celdas[k] = (n + d.get('detections', 1), max(ultima, d.get('date', '')[:10]))
        except Exception as e:                        # una zona que falla no tira las demás
            print('radar,', nombre, '->', e, file=sys.stderr)
            faltan.append('radar: ' + nombre)
    filas = sorted(([lat, lon, n, ultima] for (lat, lon), (n, ultima) in celdas.items()), key=lambda f: -f[2])
    return filas[:4000], faltan


# señal de posición tomada también por satélite, para el mar al que no llegan las antenas de la costa. Los recuadros no se pisan
ZONAS_MAR = {
    'Atlántico austral': (-70, -60, -30, -45), 'Pacífico austral': (-95, -60, -70, -40), 'Atlántico sur': (-70, -45, -30, -20),
    'Pacífico sur': (-95, -40, -70, -18), 'Pacífico ecuatorial': (-95, -18, -70, 8), 'Atlántico ecuatorial': (-55, -20, -20, 25),
    'Caribe': (-90, 8, -55, 25), 'Golfo y Bahamas': (-90, 25, -70, 31), 'Golfo de México': (-98, 18, -90, 31),
    'Pacífico de Centroamérica': (-98, 8, -90, 18), 'Pacífico mexicano': (-120, 8, -98, 33),
}


def presencia(hoy):
    """Horas de presencia de barcos por celda de medio grado y bandera, en los últimos seis días disponibles (llegan con unos cuatro)."""
    desde, hasta = str(hoy - datetime.timedelta(days=10)), str(hoy - datetime.timedelta(days=4))
    celdas, faltan = {}, []
    parametros = {'spatial-resolution': 'LOW', 'temporal-resolution': 'ENTIRE', 'group-by': 'FLAG',
                  'datasets[0]': 'public-global-presence:latest', 'date-range': f'{desde},{hasta}', 'format': 'JSON'}
    for nombre, caja in ZONAS_MAR.items():
        try:
            forma = rectangulo(*caja)
            try:
                j = pedir('4wings/report', parametros, {'geojson': forma})
            except RuntimeError as e:
                if ': 422 ' not in str(e):
                    raise
                j = pedir('4wings/report', parametros, {'geojson': json.dumps(forma)})
            for entrada in j.get('entries', []):
                for filas in entrada.values():
                    for d in filas or []:
                        k = (math.floor(d['lat'] * 2), math.floor(d['lon'] * 2))
                        c = celdas.setdefault(k, {})
                        b = d.get('flag') or ''
                        c[b] = c.get(b, 0) + (d.get('hours') or 0)
        except Exception as e:
            print('presencia,', nombre, '->', e, file=sys.stderr)
            faltan.append(nombre)
    filas = []
    for (la, lo), banderas in celdas.items():
        total = sum(banderas.values())
        if total >= 1:
            primeras = sorted(banderas.items(), key=lambda b: -b[1])[:4]
            filas.append([(la + .5) / 2, (lo + .5) / 2, round(total), [[b, round(h)] for b, h in primeras]])
    return {'hora': int(time.time()), 'desde': desde, 'hasta': hasta, 'fuente': 'Global Fishing Watch (CC BY-NC 4.0)', 'celdas': filas, 'faltan': faltan}


def identidades(ids):
    """Matrícula, medidas y dueños según los registros, de a 40 barcos."""
    de_id = {v: k for k, v in ids.items()}
    salida, faltan, lista = {}, [], list(ids.values())
    for i in range(0, len(lista), 40):
        parametros = {'datasets[0]': 'public-global-vessel-identity:latest'}
        parametros.update({f'ids[{n}]': v for n, v in enumerate(lista[i:i + 40])})
        try:
            entradas = pedir('vessels', parametros).get('entries', [])
        except Exception as e:
            print('registros ->', e, file=sys.stderr)
            faltan.append('registros')
            break
        for x in entradas:
            propio = x.get('selfReportedInfo') or []
            propio = propio if isinstance(propio, list) else [propio]
            suyos = [p.get('id') for p in propio] + [c.get('vesselId') for c in x.get('combinedSourcesInfo') or []]
            mmsi = next((de_id[v] for v in suyos if v in de_id), None)
            if not mmsi:
                continue
            r = (x.get('registryInfo') or [{}])[0]
            omi = next((p.get('imo') for p in [r, *propio] if p.get('imo')), None)
            sd = next((p.get('callsign') for p in [r, *propio] if p.get('callsign')), None)
            duenos = []
            for d in x.get('registryOwners') or []:
                fila = [(d.get('name') or '')[:80], d.get('flag') or '', (d.get('dateFrom') or '')[:10], (d.get('dateTo') or '')[:10]]
                if fila[0] and fila[0] not in [f[0] for f in duenos]:
                    duenos.append(fila)
            salida[mmsi] = {k: v for k, v in (('omi', omi), ('sd', sd), ('eslora', r.get('lengthM')), ('arqueo', r.get('tonnageGt')), ('duenos', duenos[:4])) if v}
    return salida, faltan


def registros(desde, hasta):
    """Lo que hay de cada barco de los encuentros y merodeos: dueño, puertos donde entró y cuándo apagó la señal."""
    faltan, buques = [], {}

    def ficha(e):
        v = e.get('vessel') or {}
        nombre, bandera, mmsi, tipo = barco(v)
        if not mmsi or tipo == 'gear':
            return None
        f = buques.setdefault(mmsi, {})
        if nombre:
            f.update(nombre=nombre, bandera=bandera, tipo=tipo)
        return f

    # señales apagadas a propósito en toda la región: suma barcos que no aparecen en encuentros ni merodeos
    try:
        for e in hechos('public-global-gaps-events:latest', desde, hasta):
            f = ficha(e)
            if f is not None and e.get('position'):
                f.setdefault('apagones', []).append([e['start'][:10], horas(e), round(e['position']['lat'], 3), round(e['position']['lon'], 3)])
    except Exception as e:
        print('apagones ->', e, file=sys.stderr)
        faltan.append('apagones')
    ids = dict(list(IDS.items())[:1200])
    de_registro, otros = identidades(ids)
    faltan += otros
    for mmsi, datos in de_registro.items():
        buques.setdefault(mmsi, {}).update(datos)
    lista = list(ids.values())
    try:
        for i in range(0, len(lista), 50):
            for e in hechos('public-global-port-visits-events:latest', desde, hasta, {'vessels': lista[i:i + 50], 'confidences': ['4']}):
                f, p = ficha(e), e.get('port_visit') or {}
                a = p.get('startAnchorage') or {}
                if f is not None and a.get('name'):
                    f.setdefault('puertos', []).append([e['start'][:10], a['name'][:40], a.get('flag') or '', round(p.get('durationHrs') or 0)])
    except Exception as e:
        print('puertos ->', e, file=sys.stderr)
        faltan.append('puertos')
    for f in buques.values():
        for k in ('apagones', 'puertos'):
            if k in f:
                f[k] = sorted(f[k], reverse=True)[:12]
    return {'hora': int(time.time()), 'desde': desde, 'hasta': hasta, 'fuente': 'Global Fishing Watch (CC BY-NC 4.0)', 'buques': buques, 'faltan': faltan}


def main(salida):
    if not os.environ.get('GFW_TOKEN'):
        sys.exit('Falta el secreto GFW_TOKEN')
    hoy = datetime.datetime.now(datetime.timezone.utc).date()
    desde, hasta = str(hoy - datetime.timedelta(days=DIAS)), str(hoy)
    j = {'hora': int(time.time()), 'desde': desde, 'hasta': hasta, 'fuente': 'Global Fishing Watch (CC BY-NC 4.0)',
         'encuentros': [], 'merodeo': [], 'radar': [], 'faltan': []}
    for nombre, traer in (('encuentros', encuentros), ('merodeo', merodeo)):
        try:
            j[nombre] = traer(desde, hasta)
        except Exception as e:
            print(nombre, '->', e, file=sys.stderr)
            j['faltan'].append(nombre)
    j['radar'], faltan = radar(desde, hasta)
    j['faltan'] += faltan
    if not (j['encuentros'] or j['merodeo'] or j['radar']):
        sys.exit('No llegó ningún dato: no se publica')     # queda la foto del día anterior
    with open(salida, 'w', encoding='utf-8') as f:
        json.dump(j, f, ensure_ascii=False, separators=(',', ':'))
    reg = registros(desde, hasta)
    if reg['buques']:
        with open(os.path.join(os.path.dirname(os.path.abspath(salida)), 'buques.json'), 'w', encoding='utf-8') as f:
            json.dump(reg, f, ensure_ascii=False, separators=(',', ':'))
    print(len(reg['buques']), 'buques con registros · faltan:', reg['faltan'])
    mar = presencia(hoy)
    if mar['celdas']:                       # va aparte: la pantalla que lo usa lo pide sola
        with open(os.path.join(os.path.dirname(os.path.abspath(salida)), 'mar.json'), 'w', encoding='utf-8') as f:
            json.dump(mar, f, ensure_ascii=False, separators=(',', ':'))
    print(len(mar['celdas']), 'celdas con presencia por satélite y costa · faltan:', mar['faltan'])
    print(len(j['encuentros']), 'encuentros ·', len(j['merodeo']), 'merodeos ·', len(j['radar']), 'celdas de radar · faltan:', j['faltan'])


if __name__ == '__main__':
    main(sys.argv[1])
