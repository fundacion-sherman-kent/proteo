import json, urllib.request
def pedir(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Proteo-actualiza'}), timeout=120) as r:
        return r.status, r.read()
try:
    _, b = pedir('https://data.humdata.org/api/3/action/package_show?id=iom-missing-migrants-project-data')
    d = json.loads(b)['result']
    print('== hdx', d.get('metadata_modified'), d.get('last_modified'), d.get('dataset_date'))
    for x in d['resources']:
        print(x.get('format'), x.get('last_modified'), x.get('url'))
    u = next(x['url'] for x in d['resources'] if x.get('format', '').upper() == 'CSV')
    s, b = pedir(u)
    t = b.decode('utf-8', 'replace').splitlines()
    print('== csv', s, len(b), len(t), 'lineas'); print(t[0][:600]); print(t[1][:600]); print(t[-1][:600])
except Exception as e:
    print('== hdx FALLA', type(e).__name__, e)
for u in ('https://msi.nga.mil/api/publications/broadcast-warn?output=json&status=A', 'https://msi.nga.mil/NavWarnings', 'https://www.dhn.mil.pe/portal/navarea/radioavisos-warnings'):
    try:
        s, b = pedir(u); print('==', s, len(b), u)
    except Exception as e:
        print('== FALLA', u, type(e).__name__, e)
