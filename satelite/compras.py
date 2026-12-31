"""Indicios en compras públicas: procesos publicados por fuerzas y empresas de defensa que nombran materiales o
sistemas de interés naval o no tripulado. Portales abiertos, sin cuenta: SECOP II (Colombia) y PNCP (Brasil).

    python compras.py <carpeta de salida>

Una compra es un indicio, no una prueba de lo que se construye. La apreciación la firma una persona."""
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

AGENTE = {'User-Agent': 'Proteo-compras', 'Accept': 'application/json'}
DESDE = datetime.now(timezone.utc) - timedelta(days=120)

# tema → palabras que lo delatan (sin tildes, en español y portugués)
TEMAS = {
    'No tripulados': r'\b(drones?|uav|uas|rpas|vant|sarp)\b|no tripulad|nao tripulad',
    'Submarinos y sonar': r'\bsubmarin|\bsonar|\btorpedo|hidrofon',
    'Misiles y cohetes': r'\bmisil|\bmissil|\bcohete|\bfoguete|propelente|propergol',
    'Construcción naval': r'\bastillero|\bestaleiro|construccion (de )?(buque|embarcacion|lancha)|construcao (de )?(navio|embarcac|lancha)|\bcasco naval',
    'Radar y guerra electrónica': r'\bradar|guerra electronica|guerra eletronica|interferidor|jammer',
    'Materiales sensibles': r'fibra de carbono|explosivo|detonador|nitrocelulosa|perclorato',
}
DEFENSA = r'armada|naval|marinha|marina|defensa|defesa|fuerza aero?(espacial)?|fuerza aerea|forca aerea|ejercito|exercito|cotecmar|indumil|aeronautica|comando d|fuerzas militares|maritima|dimar'

# Se descarta entero: lo que toca salud o personas (puede nombrar a un particular) y el gasto de oficina y vehículos
AJENO = (r'sanidad|hospital|protesis|paciente|usuario|\bsalud|servicios profesionales|apoyo a la gestion|identificad[oa] con|cedula|'
         r'combustible|gasolina|llantas|lubricante|cableado|condicionado|artefacto explosivo|municiones y explosivos|deteccion de explosivos')


def llano(t):
    return ''.join(c for c in unicodedata.normalize('NFD', str(t or '').lower()) if unicodedata.category(c) != 'Mn')


def pedir(url):
    for espera in (30, 120, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENTE), timeout=90) as r:
                cuerpo = r.read()
            return json.loads(cuerpo) if cuerpo.strip() else None
        except urllib.error.HTTPError as e:      # el portal pide esperar: se espera lo que diga, sin insistir de más
            if e.code not in (429, 503) or espera is None:
                raise
            pide = e.headers.get('Retry-After', '')
            time.sleep(min(int(pide), 300) if pide.isdigit() else espera)


def temas(texto):
    t = llano(texto)
    return [n for n, r in TEMAS.items() if re.search(r, t)]


def colombia():
    filas = []
    base = 'https://www.datos.gov.co/resource/p6dx-8zbt.json'
    for palabra in ('drone', 'no tripulad', 'submarin', 'sonar', 'torpedo', 'misil', 'cohete', 'astillero', 'radar', 'fibra de carbono', 'explosivo'):
        q = {'$q': palabra, '$where': f"fecha_de_publicacion_del > '{DESDE:%Y-%m-%dT00:00:00}'", '$limit': 200, '$order': 'fecha_de_publicacion_del DESC'}
        hallados = pedir(base + '?' + urllib.parse.urlencode(q))
        for x in hallados:
            texto = f"{x.get('nombre_del_procedimiento', '')}. {x.get('descripci_n_del_procedimiento', '')}"
            texto = texto[:300]      # solo lo que la compra dice de entrada: más abajo suele nombrar cosas que no compra
            if not re.search(DEFENSA, llano(x.get('entidad'))):
                continue
            url = x.get('urlproceso')
            filas.append({'iso': 'COL', 'fecha': str(x.get('fecha_de_publicacion_del', ''))[:10], 'comprador': x.get('entidad', ''),
                          'que': texto[:300], 'monto': x.get('precio_base'), 'moneda': 'COP', 'temas': temas(texto),
                          'url': url.get('url') if isinstance(url, dict) else url, 'fuente': 'SECOP II'})
        time.sleep(1)
    return filas


# Las cuatro reparticiones de defensa del Brasil, por su CNPJ; se confirma con el nombre que devuelve el portal
BRASIL = ('00394502000144', '00394429000100', '00394452000103', '03277610000125')


def brasil():
    filas, hasta = [], datetime.now(timezone.utc)
    for cnpj in BRASIL:
        for modalidad in (4, 6, 8, 9):      # concurrencia, subasta, compra directa, proveedor único
            pagina = 1
            while pagina <= 20:
                q = {'dataInicial': f'{hasta - timedelta(days=14):%Y%m%d}', 'dataFinal': f'{hasta:%Y%m%d}',
                     'codigoModalidadeContratacao': modalidad, 'cnpj': cnpj, 'pagina': pagina, 'tamanhoPagina': 50}
                r = pedir('https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao?' + urllib.parse.urlencode(q)) or {}
                for x in r.get('data', []):
                    comprador = f"{(x.get('orgaoEntidade') or {}).get('razaoSocial', '')} · {(x.get('unidadeOrgao') or {}).get('nomeUnidade', '')}"
                    texto = str(x.get('objetoCompra') or '')
                    if not temas(texto[:300]) or not re.search(DEFENSA, llano(comprador)):
                        continue
                    ano, seq = x.get('anoCompra'), x.get('sequencialCompra')
                    filas.append({'iso': 'BRA', 'fecha': str(x.get('dataPublicacaoPncp') or '')[:10], 'comprador': comprador, 'que': texto[:300],
                                  'monto': x.get('valorTotalEstimado'), 'moneda': 'BRL', 'temas': temas(texto[:300]),
                                  'url': f'https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}' if ano and seq else '', 'fuente': 'PNCP'})
                if pagina >= (r.get('totalPaginas') or 0):
                    break
                pagina += 1
                time.sleep(2)
            time.sleep(2)
    return filas


def main():
    salida = Path(sys.argv[1])
    salida.mkdir(parents=True, exist_ok=True)
    filas, fallas = [], []
    for nombre, traer in (('Colombia', colombia), ('Brasil', brasil)):
        try:
            nuevas = [f for f in traer() if f['temas'] and not re.search(AJENO, llano(f"{f['comprador']} {f['que']}"))]
            filas += nuevas
            print(nombre, len(nuevas))
        except Exception as e:
            fallas.append(nombre)
            print(nombre, 'no llegó:', type(e).__name__, str(e)[:200])
    previo = salida / 'compras.json'      # si un portal no responde, se conserva lo que ya se había traído de él
    if fallas and previo.exists():
        caidos = {{'Colombia': 'COL', 'Brasil': 'BRA'}[n] for n in fallas}
        filas += [f for f in json.loads(previo.read_text(encoding='utf-8'))['filas'] if f['iso'] in caidos]
    # la misma compra vuelve a publicarse en cada etapa del trámite: se cuenta una sola vez
    unicas = list({(f['comprador'], re.sub(r'\([^()]*(\([^()]*\))?[^()]*\)|[^a-z0-9]', '', llano(f['que']))[:70]): f for f in filas}.values())
    unicas.sort(key=lambda f: f['fecha'], reverse=True)
    (salida / 'compras.json').write_text(json.dumps({'hecho': int(time.time()), 'desde': f'{DESDE:%Y-%m-%d}', 'filas': unicas, 'fallas': fallas}, ensure_ascii=False), encoding='utf-8')
    print(len(unicas), 'procesos con algún tema')
    for f in unicas[:12]:
        print(' ', f['iso'], f['fecha'], '|', f['comprador'][:60], '|', ', '.join(f['temas']), '|', f['que'][:110].replace('\n', ' '))


if __name__ == '__main__':
    main()
