"""Descarga clima diario de NASA POWER para cada distrito y lo resume por mes."""
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

DATOS = Path(__file__).resolve().parent / 'datos'
CACHE = DATOS / '_clima_cache'
URL = 'https://power.larc.nasa.gov/api/temporal/daily/point'
INICIO, FIN = '20150801', '20260531'      # mismo periodo del modelo anterior
UMBRAL_HELADA_C = 0.0                      # día con helada = temperatura mínima <= este valor


def descargar(lat, lon):
    q = urllib.parse.urlencode({'parameters': 'T2M,T2M_MAX,T2M_MIN', 'community': 'AG', 'format': 'JSON',
                                'latitude': lat, 'longitude': lon, 'start': INICIO, 'end': FIN})
    for intento in range(4):
        try:
            with urllib.request.urlopen(f'{URL}?{q}', timeout=120) as r:
                return json.load(r)['properties']['parameter']
        except Exception as exc:
            print(f'   reintento {intento + 1}: {exc}')
            time.sleep(5 * (intento + 1))
    raise SystemExit('NASA POWER no responde; vuelva a ejecutar (continúa donde quedó).')


def resumir(p):
    df = pd.DataFrame({'t': p['T2M'], 'tmax': p['T2M_MAX'], 'tmin': p['T2M_MIN']})
    df = df.replace(-999, pd.NA).dropna().astype(float)
    df.index = pd.to_datetime(df.index, format='%Y%m%d')
    df['mes'], df['anio'] = df.index.month, df.index.year
    out = []
    for mes, g in df.groupby('mes'):
        # p_helada = proporción de años en que ese mes tuvo al menos un día con helada
        anios = g.groupby('anio').tmin.min()
        out.append({'mes': int(mes), 'temp_media': g.t.mean(), 'temp_max': g.tmax.mean(),
                    'temp_min': g.tmin.mean(), 'p_helada': float((anios <= UMBRAL_HELADA_C).mean())})
    return out


def main():
    CACHE.mkdir(exist_ok=True)
    coords = pd.read_csv(DATOS / 'coordenadas_distritos.csv')
    filas = []
    for i, d in enumerate(coords.itertuples(), 1):
        f = CACHE / f'{d.cod_ubigeo}.json'
        if f.exists():
            meses = json.load(open(f))
        else:
            print(f'[{i}/{len(coords)}] {d.distrito}')
            meses = resumir(descargar(d.latitud, d.longitud))
            json.dump(meses, open(f, 'w'))
            time.sleep(1)
        filas += [{'cod_ubigeo': int(d.cod_ubigeo), **m} for m in meses]
    pd.DataFrame(filas).to_csv(DATOS / 'clima_mensual_distritos.csv', index=False)
    print('Listo: datos/clima_mensual_distritos.csv')


if __name__ == '__main__':
    main()