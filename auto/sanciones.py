"""Buques de la lista de sanciones de Estados Unidos (OFAC, SDN) puestos por programas sobre Rusia o Irán.
Uso: python -I -X utf8 sanciones.py <sdn.csv> <AAAA-MM-DD de descarga>  → datos/sanciones.json
Archivo: https://www.treasury.gov/ofac/downloads/sdn.csv (dominio público). No descarga nada."""
import csv, json, re, sys
from pathlib import Path

archivo, fecha = sys.argv[1], sys.argv[2]
RUSIA = re.compile(r'RUSSIA|UKRAINE-EO1366[12]|UKRAINE-EO13685|PEESA')
IRAN = re.compile(r'IRAN|IFSR|IRGC')
buques = []
for f in csv.reader(open(archivo, encoding='utf-8', errors='replace')):
    if len(f) < 12 or f[2].strip() != 'vessel':
        continue
    paises = [p for p, r in (('RU', RUSIA), ('IR', IRAN)) if r.search(f[3])]
    if not paises:
        continue
    omi, mmsi = (re.search(r'\bIMO (\d{7})\b', f[11]), re.search(r'\bMMSI (\d{9})\b', f[11]))
    if omi or mmsi:
        buques.append([int(mmsi[1]) if mmsi else 0, int(omi[1]) if omi else 0, ''.join(paises), f[1].strip()])
assert buques, 'el archivo no trae buques: revisar el formato'
salida = Path(__file__).with_name('datos') / 'sanciones.json'
salida.write_text(json.dumps({'fecha': fecha, 'buques': buques}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
print(len(buques), 'buques · Rusia', sum('RU' in b[2] for b in buques), '· Irán', sum('IR' in b[2] for b in buques),
      '· con MMSI', sum(bool(b[0]) for b in buques), '· con OMI', sum(bool(b[1]) for b in buques), '·', salida.stat().st_size // 1024, 'KB')
