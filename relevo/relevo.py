"""Relevo de aviones militares. adsb.lol no deja que el navegador lo consulte, así que un programa en la nube
pide la lista, se queda con la región y la deja en la rama "vivo" del repositorio público.

Datos: adsb.lol, licencia ODbL 1.0. Límite sin clave: 500 pedidos por día; este pide una vez por corrida."""
import json
import sys
import time
import urllib.request

PEDIDO = urllib.request.Request('https://api.adsb.lol/v2/mil', headers={'User-Agent': 'Proteo-relevo', 'Accept': 'application/json'})


def main(salida):
    with urllib.request.urlopen(PEDIDO, timeout=60) as r:
        j = json.load(r)
    filas = []
    for a in j.get('ac', []):
        lat, lon = a.get('lat'), a.get('lon')
        if lat is None or lon is None or not (-60 <= lat <= 32 and -120 <= lon <= -20) or a.get('seen_pos', 0) > 300:
            continue
        filas.append([a.get('hex', ''), (a.get('flight') or '').strip(), a.get('r', ''), a.get('t', ''),
                      round(lat, 4), round(lon, 4), a.get('alt_baro'), a.get('gs'), a.get('track')])
    with open(salida, 'w', encoding='utf-8') as f:
        json.dump({'hora': int(time.time()), 'fuente': 'adsb.lol (ODbL 1.0)', 'filas': filas}, f, separators=(',', ':'))
    print(len(filas), 'aviones en la región')


if __name__ == '__main__':
    main(sys.argv[1])
