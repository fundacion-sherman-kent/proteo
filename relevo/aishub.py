"""Señal de AISHub para Proteo. La Fundación tiene autorización de AISHub (informada por la dirección).
Un programa en la nube pide las posiciones de la región y las deja en la rama "vivo-aishub", que la página lee.

La clave va en el secreto AISHUB_USUARIO del repositorio: nunca en el código ni en la página.
AISHub admite un pedido por minuto. Crédito obligatorio: "Data: AISHub contributors" (https://www.aishub.net).

Códigos de salida: 0 foto guardada · 1 no se pudo · 2 falta la clave."""
import gzip
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# Cifras de identificación marítima (las tres primeras del MMSI) según la tabla de la UIT, leída el 1/1/2027.
# El 306 es compartido por tres territorios del Caribe neerlandés: se anota CW.
MID = dict(p.split(':') for p in (
    '201:AL 202:AD 203:AT 204:PT 205:BE 206:BY 207:BG 208:VA 209:CY 210:CY 211:DE 212:CY 213:GE 214:MD 215:MT 216:AM 218:DE '
    '219:DK 220:DK 224:ES 225:ES 226:FR 227:FR 228:FR 229:MT 230:FI 231:FO 232:GB 233:GB 234:GB 235:GB 236:GI 237:GR 238:HR '
    '239:GR 240:GR 241:GR 242:MA 243:HU 244:NL 245:NL 246:NL 247:IT 248:MT 249:MT 250:IE 251:IS 252:LI 253:LU 254:MC 255:PT '
    '256:MT 257:NO 258:NO 259:NO 261:PL 262:ME 263:PT 264:RO 265:SE 266:SE 267:SK 268:SM 269:CH 270:CZ 271:TR 272:UA 273:RU '
    '274:MK 275:LV 276:EE 277:LT 278:SI 279:RS 301:AI 303:US 304:AG 305:AG 306:CW 307:AW 308:BS 309:BS 310:BM 311:BS 312:BZ '
    '314:BB 316:CA 319:KY 321:CR 323:CU 325:DM 327:DO 329:GP 330:GD 331:GL 332:GT 334:HN 336:HT 338:US 339:JM 341:KN 343:LC '
    '345:MX 347:MQ 348:MS 350:NI 351:PA 352:PA 353:PA 354:PA 355:PA 356:PA 357:PA 358:PR 359:SV 361:PM 362:TT 364:TC 366:US '
    '367:US 368:US 369:US 370:PA 371:PA 372:PA 373:PA 374:PA 375:VC 376:VC 377:VC 378:VG 379:VI 401:AF 403:SA 405:BD 408:BH '
    '410:BT 412:CN 413:CN 414:CN 416:TW 417:LK 419:IN 422:IR 423:AZ 425:IQ 428:IL 431:JP 432:JP 434:TM 436:KZ 437:UZ 438:JO '
    '440:KR 441:KR 443:PS 445:KP 447:KW 450:LB 451:KG 453:MO 455:MV 457:MN 459:NP 461:OM 463:PK 466:QA 468:SY 470:AE 471:AE '
    '472:TJ 473:YE 475:YE 477:HK 478:BA 501:TF 503:AU 506:MM 508:BN 510:FM 511:PW 512:NZ 514:KH 515:KH 516:CX 518:CK 520:FJ '
    '523:CC 525:ID 529:KI 531:LA 533:MY 536:MP 538:MH 540:NC 542:NU 544:NR 546:PF 548:PH 550:TL 553:PG 555:PN 557:SB 559:AS '
    '561:WS 563:SG 564:SG 565:SG 566:SG 567:TH 570:TO 572:TV 574:VN 576:VU 577:VU 578:WF 601:ZA 603:AO 605:DZ 607:TF 608:SH '
    '609:BI 610:BJ 611:BW 612:CF 613:CM 615:CG 616:KM 617:CV 618:TF 619:CI 620:KM 621:DJ 622:EG 624:ET 625:ER 626:GA 627:GH '
    '629:GM 630:GW 631:GQ 632:GN 633:BF 634:KE 635:TF 636:LR 637:LR 638:SS 642:LY 644:LS 645:MU 647:MG 649:ML 650:MZ 654:MR '
    '655:MW 656:NE 657:NG 659:NA 660:RE 661:RW 662:SD 663:SN 664:SC 665:SH 666:SO 667:SL 668:ST 669:SZ 670:TD 671:TG 672:TN '
    '674:TZ 675:UG 676:CD 677:TZ 678:ZM 679:ZW 701:AR 710:BR 720:BO 725:CL 730:CO 735:EC 740:FK 745:GF 750:GY 755:PY 760:PE '
    '765:SR 770:UY 775:VE').split())

REGION = {'latmin': -65, 'latmax': 33.5, 'lonmin': -122, 'lonmax': -20}
VIGENCIA_MIN = 20


def texto(v, n=40):
    return ' '.join(str(v or '').split())[:n]


def entero(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return 0


def fila(v):
    """Una embarcación de AISHub (formato legible) como lista corta; None si no es un buque o el dato no sirve."""
    try:
        mmsi, lat, lon = int(v['MMSI']), float(v['LATITUDE']), float(v['LONGITUDE'])
        t = int(datetime.strptime(v['TIME'], '%Y-%m-%d %H:%M:%S GMT').replace(tzinfo=timezone.utc).timestamp())
        sog, cog = float(v.get('SOG', 102.3)), float(v.get('COG', 360))
    except (KeyError, TypeError, ValueError):
        return None
    if not (201000000 <= mmsi <= 775999999 and -90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    eta = texto(v.get('ETA'), 11)
    largo, manga = entero(v.get('A')) + entero(v.get('B')), entero(v.get('C')) + entero(v.get('D'))
    calado = entero(float(v.get('DRAUGHT') or 0) * 10) / 10
    return [mmsi, round(lat, 5), round(lon, 5), t, sog if 0 <= sog < 102 else None, cog if 0 <= cog < 360 else None,
            entero(v.get('TYPE')), entero(v.get('IMO')), texto(v.get('NAME')), texto(v.get('CALLSIGN'), 12),
            MID.get(str(mmsi // 1000000), ''), texto(v.get('DEST')), '' if eta.startswith('00-00') else eta,
            largo, manga, calado]


def filas(crudo):
    """El cuerpo de la respuesta: [cabecera, barcos]. Levanta RuntimeError con el mensaje de AISHub."""
    if crudo[:2] == b'\x1f\x8b':
        crudo = gzip.decompress(crudo)
    datos = json.loads(crudo.decode('utf-8', 'replace'))
    if not datos or datos[0].get('ERROR'):
        raise RuntimeError(texto(datos[0].get('ERROR_MESSAGE') if datos else 'respuesta vacía', 80))
    return [f for f in map(fila, datos[1] if len(datos) > 1 else []) if f]


def main(salida):
    clave = os.environ.get('AISHUB_USUARIO', '').strip()
    if not clave:
        print('::warning::Falta cargar el secreto AISHUB_USUARIO: no se trae la señal de AISHub.')
        return 2
    pedido = urllib.parse.urlencode({'username': clave, 'format': 1, 'output': 'json', 'compress': 0, 'interval': VIGENCIA_MIN, **REGION})
    try:
        with urllib.request.urlopen(urllib.request.Request('https://data.aishub.net/ws.php?' + pedido, headers={'User-Agent': 'Proteo'}), timeout=90) as r:
            lista = filas(r.read())
    except RuntimeError as e:
        print('::warning::AISHub contestó:', e)
        return 1
    except Exception as e:                       # sin detalle: la dirección del pedido lleva la clave
        print('::warning::AISHub no respondió:', type(e).__name__)
        return 1
    if not lista:
        print('::warning::AISHub no devolvió embarcaciones: se deja la foto anterior.')
        return 1
    with open(salida, 'w', encoding='utf-8') as f:
        json.dump({'hora': int(time.time()), 'fuente': 'Data: AISHub contributors (https://www.aishub.net)', 'filas': lista},
                  f, ensure_ascii=False, separators=(',', ':'))
    print(len(lista), 'embarcaciones de AISHub en la región')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]))
