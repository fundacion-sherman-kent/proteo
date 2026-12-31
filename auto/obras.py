"""Ordena por país los puertos y astilleros de datos/puertos-astilleros.json. No descarga nada: lo llama armar.py.

El archivo crudo se bajó el 29/12/2026:
  puertos: World Port Index (NGA, publicación 150), copia pública en ArcGIS con última edición del 9/8/2023
           (el portal de NGA estaba en mantenimiento).
  astilleros y varaderos: OpenStreetMap (industrial=shipyard y waterway=boatyard), © sus colaboradores, ODbL."""
import json
import math
import re
from pathlib import Path

A = Path(__file__).resolve().parent
# territorios de potencias extrarregionales que la portada cuenta como región (por el nombre en el mapa base)
TERRITORIOS = {'Puerto Rico': 'PR', 'U.S. Virgin Is.': 'VI', 'British Virgin Is.': 'VG', 'Anguilla': 'AI', 'Cayman Is.': 'KY',
               'Montserrat': 'MS', 'Turks and Caicos Is.': 'TC', 'France': 'FR', 'Aruba': 'AW', 'Curaçao': 'CW',
               'Sint Maarten': 'SX', 'St-Martin': 'MF', 'St-Barthélemy': 'BL', 'Netherlands': 'BQ'}
MALVINAS = {'PORT STANLEY': 'Puerto Argentino', 'STANLEY HARBOUR': 'Puerto Argentino', 'STANLEY HARBOR': 'Puerto Argentino', 'STANLEY': 'Puerto Argentino',
            # Georgias del Sur: nombres en castellano (Wikipedia en español; falta confirmar con IGN o Hidrografía Naval)
            'STROMNESS HARBOR': 'Puerto Stromness', 'PRINCE OLAV HARBOR': 'Puerto del Príncipe Olav', 'GRYTVIKEN': 'Grytviken'}


def km(a, b):
    return math.hypot((a[1] - b[1]) * 111, (a[0] - b[0]) * 111 * math.cos(math.radians((a[1] + b[1]) / 2)))


def dentro(anillos, x, y):
    si = False
    for r in anillos:
        j = len(r) - 1
        for i in range(len(r)):
            if (r[i][1] > y) != (r[j][1] > y) and x < (r[j][0] - r[i][0]) * (y - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0]:
                si = not si
            j = i
    return si


def francia(lon, lat):
    return 'GF' if lat < 8 else 'MQ' if lat < 15 else 'GP'


def titulo(n):
    t = n.title()
    for a, b in ((' De La ', ' de la '), (' De Los ', ' de los '), (' De ', ' de '), (' Del ', ' del ')):
        t = t.replace(a, b)
    return re.sub(r"'S\b", "'s", t)


def ubicador(tierra):
    """tierra: [(codigo, anillos en longitud y latitud)]. Devuelve (país de un punto o None, códigos válidos)."""
    formas = [(c, rs, (min(p[0] for r in rs for p in r), min(p[1] for r in rs for p in r),
                       max(p[0] for r in rs for p in r), max(p[1] for r in rs for p in r))) for c, rs in tierra]
    validos = {c for c, _, _ in formas if c != 'USA'}

    def pais(lon, lat):
        for c, rs, (x0, y0, x1, y1) in formas:
            if x0 <= lon <= x1 and y0 <= lat <= y1 and dentro(rs, lon, lat):
                return c
        cerca = min(((km((lon, lat), p), c) for c, rs, (x0, y0, x1, y1) in formas
                     if x0 - .5 <= lon <= x1 + .5 and y0 - .5 <= lat <= y1 + .5 for r in rs for p in r), default=None)
        return cerca[1] if cerca and cerca[0] < 40 else None

    return pais, validos


def ordenar(tierra):
    """Devuelve [[nombre, país, lon, lat, tipo, operador, número del World Port Index]]."""
    crudo = json.loads((A / 'datos/puertos-astilleros.json').read_text(encoding='utf-8'))
    pais, validos = ubicador(tierra)

    iso2 = {'AR': 'ARG', 'FK': 'ARG', 'GS': 'ARG', 'BR': 'BRA', 'CL': 'CHL', 'MX': 'MEX', 'VE': 'VEN', 'CU': 'CUB', 'PE': 'PER',
            'DO': 'DOM', 'CO': 'COL', 'JM': 'JAM', 'PA': 'PAN', 'TT': 'TTO', 'UY': 'URY', 'HN': 'HND', 'BS': 'BHS', 'CR': 'CRI',
            'EC': 'ECU', 'NI': 'NIC', 'HT': 'HTI', 'SR': 'SUR', 'GT': 'GTM', 'SV': 'SLV', 'GY': 'GUY', 'LC': 'LCA', 'DM': 'DMA',
            'KN': 'KNA', 'BB': 'BRB', 'VC': 'VCT', 'BZ': 'BLZ', 'GD': 'GRD', 'AG': 'ATG', 'PY': 'PRY', 'BO': 'BOL'}
    territorios = set(TERRITORIOS.values()) | {'GF', 'GP', 'MQ'}
    sitios = []
    for n, c, lon, lat, numero in crudo['puertos']:
        c = 'MF' if c == 'FR' else iso2.get(c, c if c in territorios else None)   # el único "FR" es Marigot, en San Martín
        if c:
            nombre = MALVINAS.get(n, titulo(n))
            sitios.append([nombre, c, lon, lat, 0, None, numero])
    puertos = len(sitios)

    obras = []
    for n, lon, lat, tipo, operador, _ in crudo['astilleros']:
        c = pais(lon, lat)
        if c in validos:
            c = francia(lon, lat) if c == 'FR' else c
            obras.append([n, c, lon, lat, 1 if tipo == 'astillero' else 2, operador])
    # varios galpones de un mismo predio vienen como elementos separados: a menos de 500 m se cuentan una vez
    unicos = []
    for o in sorted(obras, key=lambda o: (o[4], not o[5], not o[0])):
        if not any(u[4] == o[4] and km((o[2], o[3]), (u[2], u[3])) < .5 for u in unicos):
            unicos.append(o)
    assert puertos > 300 and len(unicos) > 200, (puertos, len(unicos))
    return sitios + unicos
