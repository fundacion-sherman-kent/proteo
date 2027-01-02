# Convierte maritime.csv de OpenSanctions (CC BY-NC 4.0, uso no comercial) en datos/sanciones-mundo.json.
# El CSV se baja a mano desde https://www.opensanctions.org/datasets/maritime/ y se pasa como argumento:
#   python -I -X utf8 sanciones_mundo.py ruta/maritime.csv 2026-12-30
import csv, json, pathlib, re, sys

PREFIJOS = (('us_', 'Estados Unidos'), ('eu_', 'la Unión Europea'), ('gb_', 'Reino Unido'), ('ca_', 'Canadá'),
            ('ch_', 'Suiza'), ('un_', 'la ONU'), ('fr_', 'Francia'), ('mc_', 'Mónaco'), ('be_', 'Bélgica'), ('ae_', 'Emiratos Árabes'))


def numeros(texto):
    return [int(n) for n in (re.sub(r'\D', '', p) for p in texto.split(';')) if n]


# controles de puerto: detenciones por deficiencias (Tokio, Mar Negro, Abuya) y buques vetados en puertos europeos (París)
CONTROLES = {'T': 'tokyo_mou_detention', 'B': 'black_sea_mou_detention', 'A': 'abuja_mou_detention', 'P': 'paris_mou_banned'}


def main(origen, fecha):
    buques, detenidos = {}, {k: set() for k in CONTROLES}
    for f in csv.DictReader(open(origen, encoding='utf-8')):
        riesgos = f['risk'].split(';')
        sancion, sombra = 'sanction' in riesgos, 'mare.shadow' in riesgos
        if f['type'] == 'VESSEL':
            for k, origen_ in CONTROLES.items():
                if origen_ in f['datasets'].split(';'):
                    detenidos[k].update(numeros(f['imo']))
        if f['type'] != 'VESSEL' or not (sancion or sombra):
            continue
        omis, mmsis = numeros(f['imo']), numeros(f['mmsi'])
        if not (omis or mmsis):
            continue
        b = buques.setdefault(omis[0] if omis else -mmsis[0], {'omi': omis[0] if omis else 0, 'mmsi': set(), 'nombre': f['caption'], 'quien': set(), 'sombra': False})
        b['mmsi'].update(mmsis)
        b['sombra'] |= sombra
        if sancion:
            b['quien'].update(n for d in f['datasets'].split(';') for p, n in PREFIJOS if d.startswith(p))
    orden = [n for _, n in PREFIJOS]
    filas = [[sorted(b['mmsi']), b['omi'], b['nombre'], [n for n in orden if n in b['quien']]] for b in buques.values()]
    filas.sort(key=lambda x: (x[1], x[2]))
    assert len(filas) > 1500, len(filas)
    destino = pathlib.Path(__file__).parent / 'datos/sanciones-mundo.json'
    destino.write_text(json.dumps({'fecha': fecha, 'buques': filas, 'detenidos': {k: sorted(v) for k, v in detenidos.items()}}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(len(filas), 'buques;', sum(bool(x[3]) for x in filas), 'con sanción;', sum(not x[3] for x in filas), 'solo en la lista de Ucrania;',
          destino.stat().st_size // 1024, 'KB')
    print('controles de puerto:', {k: len(v) for k, v in detenidos.items()})


if __name__ == '__main__':
    main(*sys.argv[1:3])
