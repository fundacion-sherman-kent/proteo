"""Prepara los datos de cables submarinos y Antártida. No descarga nada: se le pasan los
archivos ya bajados. La piratería no pasa por acá: la página la pide en el momento a la copia
pública de NGA ASAM.

Uso: python -I -X utf8 capas.py CARPETA_DE_ARCHIVOS CARPETA_DEL_PROYECTO
  CARPETA_DE_ARCHIVOS  cables.json (OpenStreetMap, ODbL), comnap.csv (COMNAP, uso educativo y no comercial)
  CARPETA_DEL_PROYECTO de donde se lee el contorno de Natural Earth (dominio público)"""
import csv
import json
import math
import re
import sys
from pathlib import Path

A = Path(__file__).resolve().parent


def escribir(nombre, dato):
    (A / 'datos' / nombre).write_text(json.dumps(dato, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


def adelgazar(puntos, minimo):
    salida = [puntos[0]]
    for p in puntos[1:-1]:
        if math.hypot(p[0] - salida[-1][0], p[1] - salida[-1][1]) >= minimo:
            salida.append(p)
    return salida + puntos[-1:]


# ---------- cables ----------
FIBRA = {'fibre_optic', 'fiber_optic', 'optical', 'telephone'}


def nombre_cable(n):
    if re.match(r'(?i)(sam-1|souh america|south america-1)', n):
        return 'SAm-1'
    if re.match(r'(?i)americas.?2', n):
        return 'Americas-2'
    if re.match(r'(?i)maya-1', n):
        return 'Maya-1'
    if re.match(r'(?i)atlantis.?2', n):
        return 'Atlantis-2'
    return n


def cables(ruta):
    j = json.loads(ruta.read_text(encoding='utf-8'))
    salida = []
    for e in j['elements']:
        t = e.get('tags', {})
        nombre = (t.get('name') or t.get('seamark:name') or '').strip()
        categoria = t.get('seamark:cable_submarine:category', '')
        if categoria in ('power', 'sensor', 'disused') or t.get('power') or t.get('disused') == 'yes' or re.search(r'(?i)el[eé]tric|power', nombre):
            continue
        telecom = t.get('communication') == 'line' or t.get('telecom') == 'line' or categoria in FIBRA
        if not (telecom or nombre):          # sin nombre ni señal de que sea de comunicaciones, no entra
            continue
        linea = [[round(q['lon'], 3), round(q['lat'], 3)] for q in e.get('geometry', [])]
        if len(linea) > 1:
            salida.append([nombre_cable(nombre), t.get('operator', '')[:80], adelgazar(linea, .25), e['id']])
    escribir('cables.json', {'fecha': j['osm3s']['timestamp_osm_base'][:10], 'tramos': salida})
    print(len(salida), 'tramos de cable,', len({s[0] for s in salida if s[0]}), 'con nombre')


# ---------- Antártida ----------
PAISES = {'Argentina': 'Argentina', 'Australia': 'Australia', 'Belgium': 'Bélgica', 'Brazil': 'Brasil', 'Bulgaria': 'Bulgaria',
          'Chile': 'Chile', 'China': 'China', 'Czech Republic': 'Chequia', 'Ecuador': 'Ecuador', 'Finland': 'Finlandia', 'France': 'Francia',
          'Germany': 'Alemania', 'India': 'India', 'Italy': 'Italia', 'Japan': 'Japón', 'Netherlands': 'Países Bajos', 'New Zealand': 'Nueva Zelanda',
          'Norway': 'Noruega', 'Peru': 'Perú', 'Poland': 'Polonia', 'Republic of Belarus': 'Bielorrusia', 'Republic of Korea': 'Corea del Sur',
          'Russia': 'Rusia', 'South Africa': 'Sudáfrica', 'Spain': 'España', 'Sweden': 'Suecia', 'Türkiye': 'Turquía', 'Ukraine': 'Ucrania',
          'United Kingdom': 'Reino Unido', 'United States': 'Estados Unidos', 'Uruguay': 'Uruguay'}
TIPOS = {'Station': 'Base', 'Camp': 'Campamento', 'Refuge': 'Refugio', 'Airfield Camp': 'Campamento con pista', 'Laboratory': 'Laboratorio', 'Depot': 'Depósito'}
TEMPORADA = {'Year-Round': 'Todo el año', 'Seasonal': 'Solo en temporada'}
ESTADO = {'Open': 'Abierta', 'Temporarily Closed': 'Cerrada por ahora'}


def bases(ruta):
    crudo = ruta.read_bytes()
    try:
        texto = crudo.decode('utf-8-sig')
    except UnicodeDecodeError:
        texto = crudo.decode('cp1252')
    salida = []
    for f in csv.DictReader(texto.splitlines()):
        operador = f['Operator (primary)'].strip()
        assert operador in PAISES, operador
        nombre = (f['Official Name'] or f['English Name']).strip()
        salida.append([nombre, PAISES[operador], TIPOS.get(f['Type'], f['Type']), TEMPORADA.get(f['Seasonality'], f['Seasonality']),
                       ESTADO.get(f['Status'], f['Status']), f['Year Established'].strip(), f['Peak Population'].strip(),
                       round(float(f['Latitude (DD)']), 4), round(float(f['Longitude (DD)']), 4)])
    return salida


def contorno(proyecto):
    """Costas al sur de los 40 grados (Antártida, Tierra del Fuego e islas), de Natural Earth."""
    t = json.loads((proyecto / 'herramientas/.cache-countries-50m.json').read_text(encoding='utf-8'))
    (ex, ey), (dx, dy) = t['transform']['scale'], t['transform']['translate']
    arcos = []
    for a in t['arcs']:
        x = y = 0
        pts = []
        for px, py in a:
            x, y = x + px, y + py
            pts.append([x * ex + dx, y * ey + dy])
        arcos.append(pts)
    lineas = []
    for a in arcos:
        tramo = []
        for lon, lat in a:
            # fuera la costura del mapa plano (meridiano 180 y el borde del polo)
            if lat < -40 and lat > -88 and abs(lon) < 179.5:
                tramo.append([round(lon, 2), round(lat, 2)])
            elif len(tramo) > 1:
                lineas.append(adelgazar(tramo, .4))
                tramo = []
            else:
                tramo = []
        if len(tramo) > 1:
            lineas.append(adelgazar(tramo, .4))
    return lineas


def antartida(ruta, proyecto):
    b, c = bases(ruta), contorno(proyecto)
    escribir('antartida.json', {'fecha': '2024-11', 'bases': b, 'costa': c})
    print(len(b), 'instalaciones antárticas,', sum(map(len, c)), 'puntos de costa')


if __name__ == '__main__':
    entrada, proyecto = Path(sys.argv[1]), Path(sys.argv[2])
    cables(entrada / 'cables.json')
    antartida(entrada / 'comnap.csv', proyecto)
