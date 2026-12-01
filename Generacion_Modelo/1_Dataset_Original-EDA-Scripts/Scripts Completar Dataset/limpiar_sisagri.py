#!/usr/bin/env python3
"""
Limpia sisagri_arequipa_completo.csv:
  - completa celdas vacias en COSECHA, PRODUCCION, VERDE_ACTUAL y PRECIO_CHACRA
  - corrige VERDE_ACTUAL negativo
Solo toca las celdas problematicas; el resto del archivo queda igual.
Genera ademas un log (una fila por cada celda cambiada) para poder auditar.

Reglas (en este orden, usando la serie mensual del mismo distrito y producto):
  COSECHA vacia   : 0 si PRODUCCION = 0; si no, mediana de COSECHA de +-2 meses.
  PRODUCCION vacia: 0 si COSECHA = 0; si no, COSECHA x rendimiento mediano local
                    (+-2 meses; si no hay, el de toda la serie; si no, el del producto).
  VERDE_ACTUAL    : negativo -> 0. Vacio -> VERDE del mes anterior + SIEMBRA - COSECHA,
                    siempre que cuadre con el mes siguiente (en cultivos perennes no
                    cuadra y se arrastra el valor anterior); si no hay mes anterior,
                    se usa el ultimo valor conocido de la serie.
  PRECIO_CHACRA   : 0 si PRODUCCION = 0; si no, mediana de precios > 0 de +-2 meses
                    (si no hay, de toda la serie; si no, del producto en ese anio).

Uso:
  python limpiar_sisagri.py
  python limpiar_sisagri.py -i entrada.csv -o salida.csv -l log.csv
"""
import argparse
import sys

import numpy as np
import pandas as pd

COLS_NUM = ["COSECHA", "PRODUCCION", "VERDE_ACTUAL", "PRECIO_CHACRA"]
VENTANA = 2  # meses a cada lado para estimar valores locales


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--entrada", default="sisagri_arequipa_completo.csv")
    ap.add_argument("-o", "--salida", default="sisagri_arequipa_completo_limpio.csv")
    ap.add_argument("-l", "--log", default="sisagri_correcciones_log.csv")
    args = ap.parse_args()

    df = pd.read_csv(args.entrada)
    req = ["AÑO", "MES", "COD_UBIGEO", "COD_PRODUCTO", "DISTRITO", "PRODUCTO", "SIEMBRA"] + COLS_NUM
    faltan = [c for c in req if c not in df.columns]
    if faltan:
        sys.exit(f"ERROR: faltan columnas: {faltan}")
    if df.duplicated(["COD_UBIGEO", "COD_PRODUCTO", "AÑO", "MES"]).any():
        sys.exit("ERROR: hay filas duplicadas por (ubigeo, producto, anio, mes).")

    original = df.copy()
    df["_m"] = df["AÑO"] * 12 + df["MES"] - 1  # indice de mes

    # Filas con problema: vacios en las 4 columnas o VERDE negativo
    prob = df[df[COLS_NUM].isna().any(axis=1) | (df["VERDE_ACTUAL"] < 0)].sort_values("_m")
    print(f"Filas totales: {len(df)} | filas con problema: {len(prob)}")

    series = {k: g.sort_values("_m") for k, g in df.groupby(["COD_UBIGEO", "COD_PRODUCTO"])}
    log, sin_resolver = [], []

    def vecinos(g, m):
        return g[(g["_m"] != m) & ((g["_m"] - m).abs() <= VENTANA)]

    def cambiar(idx, col, nuevo, regla):
        viejo = df.at[idx, col]
        df.at[idx, col] = nuevo
        r = df.loc[idx]
        log.append({
            "linea_csv": int(idx) + 2, "AÑO": int(r["AÑO"]), "MES": int(r["MES"]),
            "DISTRITO": r["DISTRITO"], "PRODUCTO": r["PRODUCTO"], "columna": col,
            "valor_anterior": viejo, "valor_nuevo": nuevo, "regla": regla,
        })

    def mediana_rend(g_ref):
        x = g_ref[(g_ref["COSECHA"] > 0) & (g_ref["PRODUCCION"] > 0)]
        return (x["PRODUCCION"] / x["COSECHA"]).median() if len(x) else np.nan

    for idx in prob.index:
        r = df.loc[idx]
        g = series[(r["COD_UBIGEO"], r["COD_PRODUCTO"])]
        m = r["_m"]
        vec = vecinos(g, m)

        # ---- COSECHA ----
        if pd.isna(df.at[idx, "COSECHA"]):
            if df.at[idx, "PRODUCCION"] == 0:
                cambiar(idx, "COSECHA", 0.0, "produccion=0 -> cosecha=0")
            elif pd.notna(df.at[idx, "PRODUCCION"]):
                x = vec["COSECHA"].dropna()
                if len(x):
                    cambiar(idx, "COSECHA", float(x.median()), "mediana de +-2 meses (serie)")
                else:
                    sin_resolver.append((idx, "COSECHA"))

        # ---- PRODUCCION ----
        if pd.isna(df.at[idx, "PRODUCCION"]):
            cos = df.at[idx, "COSECHA"]
            if cos == 0:
                cambiar(idx, "PRODUCCION", 0.0, "cosecha=0 -> produccion=0")
            elif pd.notna(cos):
                rend = mediana_rend(vec)
                regla = "cosecha x rendimiento mediano de +-2 meses"
                if pd.isna(rend):
                    rend, regla = mediana_rend(g), "cosecha x rendimiento mediano de la serie"
                if pd.isna(rend):
                    rend = mediana_rend(df[df["COD_PRODUCTO"] == r["COD_PRODUCTO"]])
                    regla = "cosecha x rendimiento mediano del producto"
                if pd.notna(rend):
                    cambiar(idx, "PRODUCCION", round(float(cos * rend), 2), regla)
                else:
                    sin_resolver.append((idx, "PRODUCCION"))

        # ---- VERDE_ACTUAL ----
        v = df.at[idx, "VERDE_ACTUAL"]
        if pd.notna(v) and v < 0:
            cambiar(idx, "VERDE_ACTUAL", 0.0, "negativo -> 0")
        elif pd.isna(v):
            previos = g[(g["_m"] < m) & g["VERDE_ACTUAL"].notna() & (g["VERDE_ACTUAL"] >= 0)]
            ant = previos.iloc[-1] if len(previos) else None
            sieb, cos = df.at[idx, "SIEMBRA"], df.at[idx, "COSECHA"]
            if ant is not None:
                arrastre = float(ant["VERDE_ACTUAL"])
                balance = None
                if ant["_m"] == m - 1 and pd.notna(sieb) and pd.notna(cos):
                    balance = float(max(0.0, arrastre + sieb - cos))
                # Comprobacion contra el mes siguiente: next = cand + siembra - cosecha
                sig = g[(g["_m"] == m + 1)]
                def coherente(cand):
                    if not len(sig) or sig.iloc[0][["VERDE_ACTUAL", "SIEMBRA", "COSECHA"]].isna().any():
                        return None  # no se puede comprobar
                    s_ = sig.iloc[0]
                    return bool(abs(max(0.0, cand + s_["SIEMBRA"] - s_["COSECHA"]) - s_["VERDE_ACTUAL"]) < 1e-6)
                if balance is not None and coherente(balance) is not False:
                    cambiar(idx, "VERDE_ACTUAL", balance, "balance: verde mes anterior + siembra - cosecha")
                else:
                    cambiar(idx, "VERDE_ACTUAL", arrastre,
                            "arrastre del mes anterior (el balance no cuadra con el mes siguiente)"
                            if balance is not None else "arrastre del ultimo valor conocido")
            else:
                sig = g[(g["_m"] > m) & g["VERDE_ACTUAL"].notna() & (g["VERDE_ACTUAL"] >= 0)]
                if len(sig):
                    cambiar(idx, "VERDE_ACTUAL", float(sig.iloc[0]["VERDE_ACTUAL"]), "valor conocido siguiente")
                else:
                    sin_resolver.append((idx, "VERDE_ACTUAL"))

        # ---- PRECIO_CHACRA ----
        if pd.isna(df.at[idx, "PRECIO_CHACRA"]):
            if df.at[idx, "PRODUCCION"] == 0:
                cambiar(idx, "PRECIO_CHACRA", 0.0, "produccion=0 -> precio=0")
            else:
                x = vec["PRECIO_CHACRA"][vec["PRECIO_CHACRA"] > 0]
                regla = "mediana de precios > 0 de +-2 meses"
                if not len(x):
                    x, regla = g["PRECIO_CHACRA"][g["PRECIO_CHACRA"] > 0], "mediana de precios > 0 de la serie"
                if not len(x):
                    mismo = df[(df["COD_PRODUCTO"] == r["COD_PRODUCTO"]) & (df["AÑO"] == r["AÑO"])]
                    x, regla = mismo["PRECIO_CHACRA"][mismo["PRECIO_CHACRA"] > 0], "mediana de precios > 0 del producto en el anio"
                if len(x):
                    cambiar(idx, "PRECIO_CHACRA", round(float(x.median()), 2), regla)
                else:
                    sin_resolver.append((idx, "PRECIO_CHACRA"))

    # ---- Validaciones ----
    df = df.drop(columns="_m")
    nulos = int(df[COLS_NUM].isna().sum().sum())
    neg = int((df[COLS_NUM] < 0).sum().sum())

    # Solo deben haber cambiado las celdas registradas en el log
    cambiadas = 0
    for c in COLS_NUM:
        a, b = original[c], df[c]
        cambiadas += int((~((a == b) | (a.isna() & b.isna()))).sum())
    print("\n--- Validacion ---")
    print(f"Celdas cambiadas: {cambiadas} | registradas en el log: {len(log)}")
    print(f"Nulos restantes: {nulos} | negativos restantes: {neg}")
    if cambiadas != len(log):
        sys.exit("ERROR: se modificaron celdas que no estan en el log.")
    if sin_resolver:
        for i, c in sin_resolver:
            print(f"  SIN RESOLVER: linea {i + 2}, columna {c}")
        sys.exit("ERROR: hay celdas que ninguna regla pudo completar.")

    df.to_csv(args.salida, index=False, encoding="utf-8")
    pd.DataFrame(log).to_csv(args.log, index=False, encoding="utf-8")
    print(f"\nGuardado: {args.salida}\nLog:      {args.log}")


if __name__ == "__main__":
    main()