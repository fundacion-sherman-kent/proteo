"""Ordena las bases militares de datos/militares.json (OpenStreetMap, ODbL). No descarga nada: lo llama armar.py.

Consulta del 29/12/2026: military=naval_base, airfield, base y coast_guard. Puede faltar o sobrar alguna:
es lo que los colaboradores de OpenStreetMap cargaron, no un inventario oficial."""
import json
import re
from pathlib import Path

import obras

A = Path(__file__).resolve().parent
# territorios que administra (u ocupa) una potencia: quién manda ahí
MANDA = {'PR': 'Estados Unidos', 'VI': 'Estados Unidos', 'GF': 'Francia', 'GP': 'Francia', 'MQ': 'Francia', 'MF': 'Francia', 'BL': 'Francia',
         'AW': 'Países Bajos', 'CW': 'Países Bajos', 'SX': 'Países Bajos', 'BQ': 'Países Bajos',
         'KY': 'Reino Unido', 'TC': 'Reino Unido', 'VG': 'Reino Unido', 'AI': 'Reino Unido', 'MS': 'Reino Unido'}
POTENCIA = [('Estados Unidos', r'United States|\bU\.?S\.? ?(Navy|Army|Air Force|Coast Guard|Space Force|Marine)|Guant[aá]namo'),
            ('Reino Unido', r'Royal (Air Force|Navy)|British|\bRAF\b'),
            ('Países Bajos', r'Ministerie van Defensie|Koninklijke'),
            ('Francia', r"Arm[ée]e (de l|française)|Marine nationale|Gendarmerie|R[ée]giment|RSMA|\bFAG\b|Base navale"),
            ('Rusia', r'Russia|Росси'), ('China', r'People.s Liberation|中国')]
NAVAL = r'Naval|Armada|Marina|Marinha|Navy|Capitan[ií]a|Prefectura'
AEREA = r'A[ée]rea|Aérea|Air Force|Air Base|Base a[ée]rienne|Aviaci[óo]n'
MALVINAS = {'RAF Mount Pleasant': 'Base aérea de Monte Agradable (RAF Mount Pleasant)'}


def ordenar(tierra):
    """Devuelve [[nombre, país, lon, lat, tipo (0 naval, 1 aérea, 2 otra, 3 guardacostas), fuerza, potencia de afuera, elemento]]."""
    pais, validos = obras.ubicador(tierra)
    crudo = json.loads((A / 'datos/militares.json').read_text(encoding='utf-8'))
    salida = []
    for nombre, lon, lat, clase, operador, fuerza, abandono, pais_op, elemento in crudo['filas']:
        if abandono or not clase or re.search(r'Former|\bEx\b|Site of|R[ée]serve Marine|Reserva Marina', nombre or '', re.I):
            continue
        c = pais(lon, lat)
        if c not in validos:
            continue
        c = obras.francia(lon, lat) if c == 'FR' else c
        texto = ' '.join(x for x in (nombre, operador, fuerza) if x)
        tipo = {'naval_base': 0, 'airfield': 1, 'coast_guard': 3}.get(clase)
        if tipo is None:
            tipo = 0 if re.search(NAVAL, texto) else 1 if re.search(AEREA, texto) else 2
        malvinas = c == 'ARG' and lat < -50 and lon > -62
        ajena = next((p for p, patron in POTENCIA if re.search(patron, texto)), None) or ('Reino Unido' if malvinas else MANDA.get(c))
        if nombre and 'Stanley' in nombre:
            nombre = nombre.replace('Port Stanley', 'Puerto Argentino').replace('Stanley', 'Puerto Argentino')
        castellano = {'Marinebasis Parera': 'Base naval Parera', 'Ministerie van Defensie': 'Ministerio de Defensa'}
        quien = operador or fuerza
        salida.append([MALVINAS.get(nombre, castellano.get(nombre, nombre)), c, round(lon, 4), round(lat, 4), tipo, castellano.get(quien, quien), ajena, elemento])
    # un mismo predio puede venir como varios elementos: a menos de 1 km y del mismo tipo se cuenta una vez
    unicas = []
    for b in sorted(salida, key=lambda b: (b[4], not b[0], not b[5])):
        if not any(u[4] == b[4] and obras.km((b[2], b[3]), (u[2], u[3])) < 1 for u in unicas):
            unicas.append(b)
    assert len(unicas) > 200, len(unicas)
    return unicas
