"""
Completa los distritos sin datos de suelo en suelos_arequipa_distritos_completo.csv

Metodo: promedio ponderado por distancia inversa (IDW) de los K distritos mas
cercanos que SI tienen dato (nunca se usan distritos imputados como donantes).
Agrega dos columnas:
  - metodo          : 'soilgrids' (dato original) o 'imputado_vecinos'
  - vecinos_usados  : distritos donantes (vacio en filas originales)

Uso:
  python completar_suelos.py
  python completar_suelos.py -i entrada.csv -o salida.csv -k 3
"""
import argparse
import sys

import numpy as np
import pandas as pd

VARS = ["clay", "nitrogen", "phh2o", "sand", "silt", "soc"]


def haversine_km(lat1, lon1, lat2, lon2):
    """Distancia en km entre un punto y un arreglo de puntos."""
    r = 6371.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dlmb = np.radians(lon2) - np.radians(lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlmb / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--entrada", default="suelos_arequipa_distritos_completo.csv")
    ap.add_argument("-o", "--salida", default="suelos_arequipa_distritos_completo_imputado.csv")
    ap.add_argument("-k", "--vecinos", type=int, default=3, help="n.o de distritos donantes")
    args = ap.parse_args()

    df = pd.read_csv(args.entrada)
    faltan = [c for c in ["cod_ubigeo", "distrito", "latitud", "longitud"] + VARS if c not in df.columns]
    if faltan:
        sys.exit(f"ERROR: faltan columnas en el CSV: {faltan}")

    # Respeta una corrida previa: no pisa lo que ya estaba marcado
    if "metodo" not in df.columns:
        df["metodo"] = "soilgrids"
    if "vecinos_usados" not in df.columns:
        df["vecinos_usados"] = ""
    df["vecinos_usados"] = df["vecinos_usados"].fillna("")

    # Donantes = filas con las 6 variables completas y que no fueron imputadas
    donantes = df[df[VARS].notna().all(axis=1) & (df["metodo"] == "soilgrids")]
    if donantes.empty:
        sys.exit("ERROR: no hay distritos con datos completos para usar como donantes.")

    pendientes = df.index[df[VARS].isna().any(axis=1)]
    print(f"Filas totales: {len(df)} | con datos: {len(donantes)} | por completar: {len(pendientes)}\n")

    for idx in pendientes:
        fila = df.loc[idx]
        dist = haversine_km(fila["latitud"], fila["longitud"],
                            donantes["latitud"].values, donantes["longitud"].values)
        orden = np.argsort(dist)[: args.vecinos]
        vec = donantes.iloc[orden]
        d = np.maximum(dist[orden], 0.1)  # evita division por cero
        w = 1.0 / d
        w = w / w.sum()

        for v in VARS:
            if pd.isna(df.at[idx, v]):
                df.at[idx, v] = round(float((vec[v].values * w).sum()), 3)

        df.at[idx, "metodo"] = "imputado_vecinos"
        df.at[idx, "vecinos_usados"] = "|".join(
            f"{n} ({km:.0f} km)" for n, km in zip(vec["distrito"], dist[orden])
        )
        print(f"{int(fila['cod_ubigeo'])} {fila['distrito']:<32} <- {df.at[idx, 'vecinos_usados']}")

    # Validaciones
    restantes = int(df[VARS].isna().sum().sum())
    suma = (df["clay"] + df["sand"] + df["silt"])
    print("\n--- Validacion ---")
    print(f"Celdas vacias restantes: {restantes}")
    print(f"clay+sand+silt: min={suma.min():.1f}  max={suma.max():.1f}  (esperado ~100)")
    print(f"pH: min={df['phh2o'].min():.2f}  max={df['phh2o'].max():.2f}")
    print(df["metodo"].value_counts().to_string())

    if restantes:
        sys.exit("ERROR: quedaron celdas vacias.")

    df.to_csv(args.salida, index=False, encoding="utf-8")
    print(f"\nGuardado: {args.salida}")


if __name__ == "__main__":
    main()