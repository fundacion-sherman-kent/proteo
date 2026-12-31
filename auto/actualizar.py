"""Renueva solos los datos de la página, sin rehacerla. Corre en GitHub; también se usa al publicar a mano.

  python -I -X utf8 actualizar.py index.html diario     sanciones, flotas marcadas y avisos vencidos
  python -I -X utf8 actualizar.py index.html mensual    puertos y astilleros, bases militares y cables
  python -I -X utf8 actualizar.py index.html poner      vuelve a poner en la página lo ya renovado (al publicar)
  python -I -X utf8 actualizar.py index.html revisar    mira si las fuentes citadas siguen en pie

Si una fuente falla o trae mucho menos que antes, queda el dato anterior y la corrida termina en rojo.
No se disfraza para saltear un rechazo: la OIM (403) queda para la revisión semanal."""
import datetime
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

A = Path(__file__).resolve().parent
D = A / 'datos'
sys.path.insert(0, str(A))
AGENTE = {'User-Agent': 'Proteo-actualiza'}
HOY = datetime.date.today().isoformat()
BLOQUE = re.compile(r'(<script id="datos" type="application/json">)(.*?)(</script>)', re.S)
# clave de la página → archivo renovado
CLAVES = {'sanciones': 'sanciones.json', 'sancionesMundo': 'sanciones-mundo.json', 'cables': 'cables.json',
          'obras': 'obras.json', 'bases': 'bases.json', 'consultas': 'consultas.json'}


def leer(pagina):
    h = pagina.read_text(encoding='utf-8')
    return h, json.loads(BLOQUE.search(h)[2].replace('<\\/', '</'))


def guardar_pagina(pagina, h, datos):
    cuerpo = json.dumps(datos, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    nuevo = BLOQUE.sub(lambda m: m[1] + cuerpo + m[3], h, count=1)
    if nuevo != h:
        pagina.write_text(nuevo, encoding='utf-8', newline='')


def escribir(nombre, valor):
    D.mkdir(exist_ok=True)
    (D / nombre).write_text(json.dumps(valor, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


def abrir(url, datos=None, espera=240):
    with urllib.request.urlopen(urllib.request.Request(url, data=datos, headers=AGENTE), timeout=espera) as r:
        return r.read()


def overpass(consulta):
    j = json.loads(abrir('https://overpass-api.de/api/interpreter', urllib.parse.urlencode({'data': consulta}).encode(), 400))
    assert not j.get('remark'), j['remark']          # respuesta cortada por tiempo o memoria
    return j


def parecido(nombre, nuevos, antes):
    assert antes * .8 <= nuevos <= antes * 2 + 20, f'{nombre}: llegaron {nuevos} y había {antes}; no se reemplaza'


# ---------- cada fuente ----------
def sanciones(datos):
    crudo = A / 'sdn.tmp'
    crudo.write_bytes(abrir('https://www.treasury.gov/ofac/downloads/sdn.csv'))
    subprocess.run([sys.executable, '-I', '-X', 'utf8', str(A / 'sanciones.py'), str(crudo), HOY], check=True)
    crudo.unlink()
    nuevo = json.loads((D / 'sanciones.json').read_text(encoding='utf-8'))
    parecido('sanciones', len(nuevo['buques']), len(datos['sanciones']['buques']))
    datos['sanciones'] = nuevo


def sanciones_mundo(datos):
    crudo = A / 'maritime.tmp'
    crudo.write_bytes(abrir('https://data.opensanctions.org/datasets/latest/maritime/maritime.csv'))
    subprocess.run([sys.executable, '-I', '-X', 'utf8', str(A / 'sanciones_mundo.py'), str(crudo), HOY], check=True)
    crudo.unlink()
    nuevo = json.loads((D / 'sanciones-mundo.json').read_text(encoding='utf-8'))
    parecido('lista mundial', len(nuevo['buques']), len(datos['sancionesMundo']['buques']))
    datos['sancionesMundo'] = nuevo


def avisos(datos):
    """Saca los avisos a navegantes que ya vencieron."""
    datos['avisos']['filas'] = [f for f in datos['avisos']['filas'] if not f.get('vence') or f['vence'] >= HOY]


def cables(datos):
    import capas
    crudo = A / 'cables.tmp'
    crudo.write_text(json.dumps(overpass(
        '[out:json][timeout:300];(way["communication"="line"]["submarine"="yes"](-60,-125,34,-20);'
        'way["seamark:type"="cable_submarine"](-60,-125,34,-20);way["communication"="line"]["location"="underwater"](-60,-125,34,-20);'
        'way["telecom"="line"]["submarine"="yes"](-60,-125,34,-20););out tags geom;')), encoding='utf-8')
    D.mkdir(exist_ok=True)
    capas.cables(crudo)
    crudo.unlink()
    nuevo = json.loads((D / 'cables.json').read_text(encoding='utf-8'))
    parecido('cables', len(nuevo['tramos']), len(datos['cables']['tramos']))
    datos['cables'] = nuevo


def sin_nombre_ajeno(t):
    return t and t.replace('Falkland Islands', 'Islas Malvinas').replace('Port Stanley', 'Puerto Argentino').replace('Stanley', 'Puerto Argentino')


def punto(e):
    c = e if 'lon' in e else e['center']
    return round(c['lon'], 5), round(c['lat'], 5)


def tierra():
    return [(c, [[tuple(p) for p in an] for an in anillos]) for c, anillos in json.loads((A / 'tierra.json').read_text(encoding='utf-8'))]


def astilleros(datos):
    import obras
    j = overpass('[out:json][timeout:300];(nwr["industrial"="shipyard"](-56,-118,33,-34);nwr["waterway"="boatyard"](-56,-118,33,-34););out center tags;')
    crudo = json.loads((D / 'puertos-astilleros.json').read_text(encoding='utf-8'))
    filas = []
    for e in j['elements']:
        t = e.get('tags', {})
        filas.append([sin_nombre_ajeno(t.get('name:es') or t.get('name')), *punto(e), 'astillero' if t.get('industrial') == 'shipyard' else 'varadero',
                      t.get('operator'), f"{e['type']}/{e['id']}"])
    parecido('astilleros', len(filas), len(crudo['astilleros']))
    escribir('puertos-astilleros.json', {'consulta': HOY, 'puertos': crudo['puertos'], 'astilleros': filas})
    nuevo = obras.ordenar(tierra())
    parecido('puertos y astilleros', len(nuevo), len(datos['obras']))
    datos['obras'] = json.loads(json.dumps(nuevo))
    escribir('obras.json', datos['obras'])
    datos.setdefault('consultas', {})['obras'] = HOY


def bases(datos):
    import bases as mod
    j = overpass('[out:json][timeout:300][bbox:-60,-118,33,-25];(nwr["military"~"^(naval_base|airfield|base)$"];nwr["amenity"="coast_guard"];'
                 'nwr["military"="coast_guard"];);out center tags;')
    filas = []
    for e in j['elements']:
        t = e.get('tags', {})
        filas.append([sin_nombre_ajeno(t.get('name:es') or t.get('name')), *punto(e), t.get('military') or ('coast_guard' if t.get('amenity') == 'coast_guard' else None),
                      t.get('operator'), t.get('military_service') or t.get('military:branch'), t.get('disused') or t.get('disused:military') or t.get('abandoned'),
                      t.get('operator:country') or t.get('country'), f"{e['type']}/{e['id']}"])
    parecido('bases (crudo)', len(filas), len(json.loads((D / 'militares.json').read_text(encoding='utf-8'))['filas']))
    escribir('militares.json', {'consulta': HOY, 'filas': filas})
    nuevo = mod.ordenar(tierra())
    parecido('bases', len(nuevo), len(datos['bases']))
    datos['bases'] = json.loads(json.dumps(nuevo))
    escribir('bases.json', datos['bases'])
    datos.setdefault('consultas', {})['bases'] = HOY


GRUPOS = {'diario': (sanciones, sanciones_mundo, avisos), 'mensual': (astilleros, bases, cables)}


def poner(datos):
    for clave, nombre in CLAVES.items():
        if (D / nombre).exists():
            nuevo = json.loads((D / nombre).read_text(encoding='utf-8'))
            # al publicar manda lo más nuevo: si la página recién armada trae una fecha posterior, queda la suya
            if isinstance(nuevo, dict) and str(datos.get(clave, {}).get('fecha', '')) > str(nuevo.get('fecha', 'z')):
                continue
            datos[clave] = nuevo
    avisos(datos)


# ---------- ¿siguen en pie las fuentes citadas? ----------
def citas(x, donde=''):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ('fuente', 'url') and isinstance(v, str) and v.startswith('http'):
                yield v, donde
            else:
                yield from citas(v, f'{donde} {k}'.strip())
    elif isinstance(x, list):
        for v in x:
            rotulo = f"{v.get('pais', '')} {v.get('puerto', '')}".strip() if isinstance(v, dict) else ''
            yield from citas(v, f'{donde} {rotulo}'.strip())


def mirar(url):
    try:
        b = abrir(urllib.parse.quote(url, safe=':/?&=%#.,()-_~+'), espera=60)
    except urllib.error.HTTPError as e:
        return str(e.code), ''
    except Exception as e:
        return type(e).__name__, ''
    texto = re.sub(rb'(?s)<(script|style)\b.*?</\1>|<[^>]+>|\s+', b' ', b)
    return 'ok', hashlib.sha1(re.sub(rb' +', b' ', texto)).hexdigest()[:12]


def revisar(datos):
    lista = {}
    for url, donde in citas({k: datos.get(k) for k in ('armadas', 'puertosExtra', 'pirateria')}):
        lista.setdefault(url, donde)
    antes = json.loads((D / 'revision.json').read_text(encoding='utf-8')) if (D / 'revision.json').exists() else {}
    with ThreadPoolExecutor(8) as p:
        hallado = dict(zip(lista, p.map(mirar, lista)))
    ficha = {u: {'donde': lista[u], 'estado': e, 'huella': h, 'fecha': HOY} for u, (e, h) in hallado.items()}
    caidas = [u for u, f in ficha.items() if f['estado'] in ('404', '410')]
    cerradas = [u for u, f in ficha.items() if f['estado'] != 'ok' and u not in caidas]
    cambiadas = [u for u, f in ficha.items() if f['estado'] == 'ok' and antes.get(u, {}).get('huella') not in (None, '', f['huella'])]
    escribir('revision.json', ficha)

    def bloque(titulo, urls):
        esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('"', '&quot;')
        items = ''.join(f'<li><b>{esc(lista[u])}</b><br><a href="{esc(u)}">{esc(u)}</a></li>' for u in sorted(urls, key=lambda u: lista[u]))
        return f'<h2>{titulo} ({len(urls)})</h2><ul>{items or "<li>Ninguna.</li>"}</ul>'

    (A.parent / 'revision.html').write_text(
        '<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Proteo · para la revisión semanal</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:52em;margin:0 auto;padding:20px;'
        'background:#F9F9F7;color:#00121E}a{color:#8C00E0;overflow-wrap:anywhere}li{margin:0 0 10px}h1{margin-bottom:4px}</style>'
        f'<h1>Para revisar esta semana</h1><p>Fuentes miradas el {HOY}: {len(ficha)}. Un cambio de página no siempre cambia la cifra.</p>'
        + bloque('Desaparecieron', caidas) + bloque('Cambiaron desde la última vez', cambiadas) + bloque('No se dejan leer solas: abrir a mano', cerradas)
        + '<h2>Siempre a mano</h2><ul><li>Muertes y desapariciones de migrantes: <a href="https://missingmigrants.iom.int/downloads">archivo de la OIM</a> (no permite descarga automática).</li>'
          '<li>Avisos a navegantes nuevos.</li></ul></html>', encoding='utf-8')
    print(len(ficha), 'fuentes ·', len(caidas), 'caídas ·', len(cambiadas), 'cambiadas ·', len(cerradas), 'para abrir a mano')


def main(pagina, orden):
    h, datos = leer(pagina)
    fallas = []
    if orden == 'revisar':
        revisar(datos)
        return 0
    if orden == 'poner':
        poner(datos)
    else:
        for paso in GRUPOS[orden]:
            antes = json.loads(json.dumps(datos))
            try:
                paso(datos)
                print('bien:', paso.__name__)
            except Exception as e:          # una fuente caída no frena a las demás
                datos = antes
                fallas.append(paso.__name__)
                print('FALLA:', paso.__name__, type(e).__name__, e)
        if (A / 'datos').exists() and datos.get('consultas'):
            escribir('consultas.json', datos['consultas'])
    guardar_pagina(pagina, h, datos)
    return 1 if fallas else 0


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    sys.exit(main(Path(sys.argv[1]).resolve(), sys.argv[2]))
