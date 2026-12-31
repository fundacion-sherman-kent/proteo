"""Compara, para cada sitio vigilado, la imagen Sentinel-2 más reciente sin nubes con otra de unos meses antes.

    python mirar.py <sitios.json> <carpeta de salida>

Sale: <carpeta>/satelite.json y, por sitio, <id>-antes.jpg y <id>-despues.jpg. Imágenes del programa Copernicus,
leídas del archivo abierto de AWS (catálogo Earth Search de Element 84), sin cuenta ni clave.
La cifra de cambio solo ordena qué mirar primero: no dice qué pasó. 10 metros por punto: se ven obras, muelles y
buques grandes; no drones, misiles ni lanchas chicas."""
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import transform
from rasterio.windows import Window

CATALOGO = 'https://earth-search.aws.element84.com/v1/search'
AGENTE = {'User-Agent': 'Proteo-satelite'}
LADO = 160              # puntos de 10 m: 1,6 km de lado
NUBES = (3, 8, 9, 10)   # sombra, nube probable, nube segura, cirro (capa SCL)
SIN_DATO = (0, 1)
AGUA = 6
AHORA = datetime.now(timezone.utc)


def pedir(url, datos=None):
    pedido = urllib.request.Request(url, data=json.dumps(datos).encode() if datos else None,
                                    headers={**AGENTE, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(pedido, timeout=60) as r:
        return json.load(r)


def ubicar(nombre):
    """El punto de un sitio según OpenStreetMap (una consulta por segundo como mucho)."""
    time.sleep(1.2)
    r = pedir('https://nominatim.openstreetmap.org/search?format=json&limit=1&q=' + urllib.parse.quote(nombre))
    return (float(r[0]['lat']), float(r[0]['lon']), r[0].get('display_name', '')) if r else None


def pasadas(lat, lon, desde, hasta):
    d = {'collections': ['sentinel-2-l2a'], 'intersects': {'type': 'Point', 'coordinates': [lon, lat]},
         'datetime': f'{desde:%Y-%m-%dT00:00:00Z}/{hasta:%Y-%m-%dT23:59:59Z}', 'limit': 60,
         'query': {'eo:cloud_cover': {'lt': 70}}, 'sortby': [{'field': 'properties.datetime', 'direction': 'desc'}]}
    return pedir(CATALOGO, d).get('features', [])


def recorte(url, lat, lon, lado, bandas, modo):
    with rasterio.open(url) as f:
        x, y = transform('EPSG:4326', f.crs, [lon], [lat])
        fila, col = f.index(x[0], y[0])
        paso = f.res[0] / 10          # cuántos puntos de 10 m tiene cada punto de esta banda
        n = int(round(lado / paso))
        v = Window(col - n // 2, fila - n // 2, n, n)
        return f.read(bandas, window=v, boundless=True, fill_value=0, out_shape=(len(bandas), lado, lado), resampling=modo)


def mirar(escena, lat, lon, lado):
    """La imagen, su capa de clases y el infrarrojo cercano, o None si hay nubes sobre el sitio o falta dato."""
    a = escena['assets']
    clases = recorte(a['scl']['href'], lat, lon, lado, [1], Resampling.nearest)[0]
    if np.isin(clases, NUBES).mean() > .08 or np.isin(clases, SIN_DATO).mean() > .02:
        return None
    color = recorte(a['visual']['href'], lat, lon, lado, [1, 2, 3], Resampling.bilinear)
    banda = (a['nir'].get('raster:bands') or [{}])[0]
    corre = 0 if escena['properties'].get('earthsearch:boa_offset_applied') else banda.get('offset', 0)
    nir = recorte(a['nir']['href'], lat, lon, lado, [1], Resampling.bilinear)[0].astype(float) * banda.get('scale', .0001) + corre
    return np.moveaxis(color, 0, -1), clases, nir


def primera(escenas, lat, lon, lado, tope=10):
    probadas = 0
    for e in escenas:
        if probadas >= tope:
            break
        probadas += 1
        r = mirar(e, lat, lon, lado)
        if r:
            return e['properties']['datetime'][:10], r
    return None


def cambio(antes, despues):
    """Porcentaje de lo sólido (tierra, obras, cascos) que cambió. Se mide en infrarrojo cercano, donde el agua
    queda oscura aunque venga turbia; no cuentan las nubes ni lo que es agua en las dos fechas."""
    (_, ca, na), (_, cb, nb) = antes, despues
    seco = lambda c, n: (n > .12) & (c != AGUA)
    util = ~np.isin(ca, NUBES + SIN_DATO) & ~np.isin(cb, NUBES + SIN_DATO) & (seco(ca, na) | seco(cb, nb))
    if util.sum() < 500:
        return None
    a, b = ((n - np.median(n[util])) / (n[util].std() + .01) for n in (na, nb))      # iguala la luz de las dos fechas
    return round(float((np.abs(b - a)[util] > 1.1).mean() * 100), 1)


def guardar(imagen, ruta):
    Image.fromarray(imagen).resize((480, 480), Image.NEAREST if len(imagen) <= 240 else Image.LANCZOS).save(ruta, quality=82)


def main():
    sitios = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    salida = Path(sys.argv[2])
    salida.mkdir(parents=True, exist_ok=True)
    filas, fallas = [], []
    for s in sitios:
        try:
            lado = s.get('lado', LADO)
            if 'lat' not in s:
                nombres = s['buscar'] if isinstance(s['buscar'], list) else [s['buscar']]
                punto = next(filter(None, map(ubicar, nombres)), None)
                if not punto:
                    fallas.append(f"{s['id']}: no se pudo ubicar")
                    continue
                s['lat'], s['lon'], s['hallado'] = punto
            despues = primera(pasadas(s['lat'], s['lon'], AHORA - timedelta(days=75), AHORA), s['lat'], s['lon'], lado)
            if not despues:
                fallas.append(f"{s['id']}: sin imagen despejada en 75 días")
                continue
            fin = datetime.fromisoformat(despues[0]).replace(tzinfo=timezone.utc)
            antes = primera(pasadas(s['lat'], s['lon'], fin - timedelta(days=170), fin - timedelta(days=80)), s['lat'], s['lon'], lado)
            if not antes:
                fallas.append(f"{s['id']}: sin imagen despejada para comparar")
                continue
            guardar(antes[1][0], salida / f"{s['id']}-antes.jpg")
            guardar(despues[1][0], salida / f"{s['id']}-despues.jpg")
            filas.append({k: s[k] for k in ('id', 'iso', 'tipo', 'nombre')} | {
                'lat': round(s['lat'], 4), 'lon': round(s['lon'], 4), 'km': round(lado / 100, 1), 'antes': antes[0], 'despues': despues[0],
                'cambio': cambio(antes[1], despues[1]), **({'hallado': s['hallado']} if 'hallado' in s else {})})
            print(s['id'], antes[0], '→', despues[0], 'cambio', filas[-1]['cambio'])
        except Exception as e:
            fallas.append(f"{s['id']}: {type(e).__name__} {str(e)[:120]}")
    previo = salida / 'satelite.json'      # lo que esta vez no se pudo mirar conserva su última comparación
    if previo.exists():
        hechos, vigilados = {f['id'] for f in filas}, {s['id'] for s in sitios}
        filas += [f for f in json.loads(previo.read_text(encoding='utf-8'))['sitios'] if f['id'] in vigilados - hechos]
    filas.sort(key=lambda f: -(f['cambio'] or 0))
    (salida / 'satelite.json').write_text(json.dumps({'hecho': int(time.time()), 'sitios': filas, 'fallas': fallas}, ensure_ascii=False), encoding='utf-8')
    print(len(filas), 'sitios comparados ·', len(fallas), 'sin comparar')
    for f in fallas:
        print('  ', f)


if __name__ == '__main__':
    main()
