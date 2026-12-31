import json, urllib.request, urllib.parse
FUENTES = {
 'ofac': 'https://www.treasury.gov/ofac/downloads/sdn.csv',
 'opensanctions': 'https://data.opensanctions.org/datasets/latest/maritime/maritime.csv',
 'oim': 'https://missingmigrants.iom.int/sites/g/files/tmzbdl601/files/report-migrant-incident/Missing_Migrants_Global_Figures_allData.csv',
 'nga': 'https://msi.nga.mil/api/publications/broadcast-warn?output=json&status=A',
 'overpass': 'https://overpass-api.de/api/interpreter?' + urllib.parse.urlencode({'data': '[out:json][timeout:60];way["seamark:type"="cable_submarine"](-60,-125,34,-20);out tags 3;'}),
}
for k, u in FUENTES.items():
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Proteo-actualiza'}), timeout=120) as r:
            b = r.read()
        print('==', k, r.status, len(b), 'bytes')
        if k == 'nga':
            j = json.loads(b)
            print(list(j.keys()))
            filas = next(v for v in j.values() if isinstance(v, list))
            print(len(filas), 'avisos')
            for f in filas[:2] + [x for x in filas if x.get('navArea') in ('4', '12')][:3]:
                print(json.dumps(f)[:900])
        else:
            print(b[:500].decode('utf-8', 'replace'))
    except Exception as e:
        print('==', k, 'FALLA', type(e).__name__, e)
