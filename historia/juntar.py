"""Junta una foto de lo que se está emitiendo y la suma a la historia del día.

Activado por orden de la dirección (30/12/2026): corre cada tres horas (ver LEEME.md de esta carpeta).

Guarda dos cosas:
  - cuentas: cuántas embarcaciones hay en las aguas de cada país, por bandera y por clase;
  - posiciones: solo las que llegan de receptores de licencia abierta (CC0). Las de AISHub no se guardan,
    porque no se permite entregarlas.
Con las cuentas arma resumen.json: el promedio de cada día por país, que lee la página y el informe semanal.

Uso: python -I -X utf8 juntar.py --preparar   (una vez, en la carpeta de la fundación: escribe aguas.json)
     python -I -X utf8 juntar.py              (en cada vuelta: escribe datos/AAAA-MM-DD.json y resumen.json
                                               en la carpeta HISTORIA_DIR, o en datos/ si no se indica)"""
import json
import math
import os
import struct
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

A = Path(__file__).resolve().parent
API = 'https://ais.openwaters.io/v1/vessels/tiles'
HUB = 'https://raw.githubusercontent.com/fundacion-sherman-kent/proteo/vivo-aishub/barcos.json'
Z, VIGENCIA = 5, 1800
AMERICA = set('AG AR BB BO BR BS BZ CA CL CO CR CU DM DO EC GD GT GY HN HT JM KN LC MX NI PA PE PR PY SR SV TT US UY VC VE VI'.split())
TERRITORIO = set('AI AW BL BM BQ CW FK GF GL GP GS KY MF MQ MS PM SX TC VG'.split())


class Lector:
    def __init__(self, b):
        self.b, self.i = b, 0

    def queda(self):
        return self.i < len(self.b)

    def num(self):
        r = m = 0
        while True:
            x = self.b[self.i]
            self.i += 1
            r += (x & 127) << m
            m += 7
            if not x & 128:
                return r

    def trozo(self):
        n = self.num()
        s = self.b[self.i:self.i + n]
        self.i += n
        return s

    def fijo(self, formato, n):
        v = struct.unpack_from(formato, self.b, self.i)[0]
        self.i += n
        return v

    def salta(self, t):
        if t == 0:
            self.num()
        elif t == 2:
            self.trozo()
        else:
            self.i += 8 if t == 1 else 4


def zigzag(n):
    return -(n + 1) // 2 if n % 2 else n // 2


def valor(b):
    r, v = Lector(b), None
    while r.queda():
        k = r.num()
        c = k >> 3
        if c == 1:
            v = r.trozo().decode('utf-8', 'replace')
        elif c == 2:
            v = r.fijo('<f', 4)
        elif c == 3:
            v = r.fijo('<d', 8)
        elif c in (4, 5):
            v = r.num()
        elif c == 6:
            v = zigzag(r.num())
        elif c == 7:
            v = bool(r.num())
        else:
            r.salta(k & 7)
    return v


def puntos(datos, z, x, y):
    """Los puntos de una tesela vectorial, con sus datos y su longitud y latitud."""
    salida, t = [], Lector(datos)
    while t.queda():
        k = t.num()
        if k >> 3 != 3:
            t.salta(k & 7)
            continue
        c = Lector(t.trozo())
        claves, valores, rasgos, lado = [], [], [], 4096
        while c.queda():
            kk = c.num()
            n = kk >> 3
            if n == 2:
                rasgos.append(c.trozo())
            elif n == 3:
                claves.append(c.trozo().decode('utf-8'))
            elif n == 4:
                valores.append(valor(c.trozo()))
            elif n == 5:
                lado = c.num()
            else:
                c.salta(kk & 7)
        for b in rasgos:
            f, marcas, geo = Lector(b), None, None
            while f.queda():
                kk = f.num()
                n = kk >> 3
                if n == 2:
                    marcas = Lector(f.trozo())
                elif n == 4:
                    geo = Lector(f.trozo())
                else:
                    f.salta(kk & 7)
            if geo is None:
                continue
            p = {}
            while marcas and marcas.queda():
                clave = claves[marcas.num()]
                p[clave] = valores[marcas.num()]
            geo.num()
            gx, gy = zigzag(geo.num()), zigzag(geo.num())
            if not (0 <= gx < lado and 0 <= gy < lado):
                continue
            total = 2 ** z
            p['lon'] = (x + gx / lado) / total * 360 - 180
            p['lat'] = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + gy / lado) / total))))
            salida.append(p)
    return salida


def dentro(anillos, x, y):
    si = False
    for r in anillos:
        j = len(r) - 1
        for i, (xi, yi) in enumerate(r):
            xj, yj = r[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                si = not si
            j = i
    return si


def clase(t):
    if t in (35, 55):
        return 'estado'
    if t == 30:
        return 'pesca'
    if 70 <= t < 90:
        return 'carga y tanque'
    if 60 <= t < 70:
        return 'pasaje'
    return 'otras'


def preparar():
    """Escribe aguas.json con las zonas marítimas, para que la recolección no dependa del resto del proyecto."""
    import importlib.util
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location('plataforma', A.parent / 'armar.py')
    armar = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(armar)
    _, zonas = armar.tierra_con_territorios()
    aguas = [[z['iso'], [list(zip(an[::2], an[1::2])) for p in z['d'] for an in p]] for z in zonas
             if z.get('t') in ('zee', 'ocupada') and z.get('iso')]
    (A / 'aguas.json').write_text(json.dumps(aguas, separators=(',', ':')), encoding='utf-8')
    hechos = [{'fecha': f['fecha'], 'tipo': 'robo o asalto en el mar', 'donde': f['lugar'], 'que': f['resumen']}
              for f in json.loads((A.parent / 'datos/pirateria.json').read_text(encoding='utf-8'))['filas']]
    hechos += [{'fecha': f['emitido'], 'tipo': 'aviso a navegantes', 'donde': f['emisor'], 'que': f['resumen']}
               for f in json.loads((A.parent / 'datos/avisos.json').read_text(encoding='utf-8'))['filas']]
    (A / 'hechos.json').write_text(json.dumps(sorted(hechos, key=lambda h: h['fecha'], reverse=True), ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(len(aguas), 'zonas marítimas ·', len(hechos), 'hechos')


def teselas():
    def mx(lon):
        return (lon + 180) / 360

    def my(lat):
        s = math.sin(math.radians(max(-85, min(85, lat))))
        return .5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)

    n = 2 ** Z
    for x in range(int(mx(-122) * n), int(mx(-20) * n) + 1):
        for y in range(int(my(33.5) * n), int(my(-65) * n) + 1):
            yield x, y


def sumar_aishub(barcos, ahora=None):
    """Agrega los barcos de la otra red (rama vivo-aishub, la trae aishub.py). Devuelve cuántos sumó."""
    try:
        with urllib.request.urlopen(urllib.request.Request(HUB, headers={'User-Agent': 'proteo-historia'}), timeout=60) as r:
            filas = json.load(r)['filas']
    except Exception as e:
        print('Sin la señal de AISHub:', type(e).__name__)
        return 0
    ahora, sumados = ahora or time.time(), 0
    for mmsi, lat, lon, t, _sog, _cog, tipo, _omi, _n, _sd, bandera, *_ in filas:
        if ahora - t <= VIGENCIA and mmsi not in barcos and -65 <= lat <= 33.5 and -122 <= lon <= -20:
            barcos[mmsi] = {'mmsi': mmsi, 'lat': lat, 'lon': lon, 'flag': bandera, 'type': tipo, 'source': 'aishub'}
            sumados += 1
    return sumados


def juntar():
    aguas = [(iso, anillos) for iso, anillos in json.loads((A / 'aguas.json').read_text(encoding='utf-8'))]
    barcos, fallas, pedidas = {}, 0, 0
    for x, y in teselas():
        pedidas += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(f'{API}/{Z}/{x}/{y}?kind=vessel', headers={'User-Agent': 'proteo-historia'}), timeout=30) as r:
                cuerpo = r.read() if r.status == 200 else b''
            for p in puntos(cuerpo, Z, x, y):
                if (p.get('position_age_s') or p.get('age_s') or 0) <= VIGENCIA and p.get('mmsi'):
                    barcos[int(p['mmsi'])] = p
        except urllib.error.HTTPError as e:
            if e.code == 429:
                sys.exit('El servicio pidió frenar: se intenta en la próxima vuelta.')
            fallas += 1
        except (urllib.error.URLError, TimeoutError):
            fallas += 1
        time.sleep(.6)
    if fallas >= pedidas / 4:
        sys.exit(f'Fallaron {fallas} de {pedidas} pedidos: no se guarda una foto incompleta.')
    sumados = sumar_aishub(barcos)
    print(sumados, 'sumadas por AISHub')
    carpeta = Path(os.environ.get('HISTORIA_DIR') or A / 'datos')
    guardar(barcos.values(), aguas, carpeta / 'datos' if os.environ.get('HISTORIA_DIR') else carpeta, aishub=sumados)
    resumir(carpeta / 'datos' if os.environ.get('HISTORIA_DIR') else carpeta, carpeta / 'resumen.json')


def resumir(datos, salida, hechos=None):
    """El promedio de cada día, por país: total, de fuera de América, de China y de pesca. Últimos 70 días."""
    dias = []
    for archivo in sorted(datos.glob('????-??-??.json'))[-70:]:
        fotos = json.loads(archivo.read_text(encoding='utf-8'))['fotos']
        con = [f for f in fotos if f.get('aishub')]
        fotos = con or fotos          # el día que vuelve AISHub no se mezclan las fotos de antes
        suma = {}
        for foto in fotos:
            for k, v in foto['cuentas'].items():
                zona, bandera, tipo = k.split('|')
                if not zona:
                    continue
                p = suma.setdefault(zona, [0, 0, 0, 0])
                extra = bool(bandera) and bandera not in AMERICA and bandera not in TERRITORIO
                for i, si in enumerate((True, extra, bandera in ('CN', 'HK', 'MO'), tipo == 'pesca')):
                    p[i] += v if si else 0
        dias.append({'d': archivo.stem, 'fotos': len(fotos), 'aishub': bool(con), 'paises': {z: [round(x / len(fotos), 1) for x in p] for z, p in suma.items()}})
    if hechos is None:
        origen = A / 'hechos.json'
        hechos = json.loads(origen.read_text(encoding='utf-8')) if origen.exists() else []
    salida.write_text(json.dumps({'hecho': int(time.time()), 'columnas': ['total', 'de fuera de América', 'de China', 'de pesca'], 'dias': dias, 'hechos': hechos[:40]},
                                 ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


def guardar(barcos, aguas, carpeta, ahora=None, aishub=0):
    ahora = ahora or datetime.now(timezone.utc)
    cuentas, abiertas = {}, []
    for p in barcos:
        zona = next((iso for iso, anillos in aguas if dentro(anillos, p['lon'], p['lat'])), '')
        k = '|'.join((zona, str(p.get('flag') or ''), clase(int(p.get('type') or 0))))
        cuentas[k] = cuentas.get(k, 0) + 1
        if str(p.get('source') or '').startswith('station'):
            abiertas.append([int(p['mmsi']), round(p['lat'], 4), round(p['lon'], 4)])
    carpeta.mkdir(exist_ok=True)
    archivo = carpeta / f'{ahora:%Y-%m-%d}.json'
    dia = json.loads(archivo.read_text(encoding='utf-8')) if archivo.exists() else {
        'fuente': 'AIS vía Open Waters (https://openwaters.io/ais/). Cuentas: Open Waters y AISHub (Data: AISHub contributors, https://www.aishub.net). Posiciones: solo receptores CC0.', 'fotos': []}
    dia['fotos'].append({'hora': f'{ahora:%H:%M}', 'aishub': aishub, 'total': sum(cuentas.values()), 'cuentas': cuentas, 'posiciones': abiertas})
    archivo.write_text(json.dumps(dia, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'{ahora:%Y-%m-%d %H:%M} · {sum(cuentas.values())} embarcaciones · {len(abiertas)} posiciones de licencia abierta')


if __name__ == '__main__':
    preparar() if '--preparar' in sys.argv else juntar()
