#!/usr/bin/env python3
"""
reevaluar.py -- Recalcula las metricas de deteccion de un informe ya generado,
restringiendo la verdad-terreno al ambito que el contrato del sistema declara.

Por que existe
--------------
`backend/prompts/correction.txt` declara que un error solo puede ser de tres
tipos: gramatical, ortografico o conectores. La puntuacion y las mayusculas no
son ninguno de los tres, asi que esas ediciones del corpus son errores que al
sistema **no se le han encargado**. Contarlas como fallo lo penaliza por algo
fuera de su alcance declarado.

Este programa vuelve a puntuar un informe existente excluyendo del denominador
los codigos fuera de ambito. No llama al modelo: trabaja sobre el JSON ya
guardado, asi que cuesta cero y se puede repetir con distintos mapeos.

Criterio
--------
Solo recalcula el criterio **laxo**, que es el defendible para este sistema:
el informe guarda las coincidencias por codigo de error, pero no si cada una
fue de frontera exacta. Para el criterio estricto hace falta relanzar la tanda.

Formulas, con 'dentro' = codigos en ambito:
    TP  = coincidencias con ediciones de oro dentro de ambito
    FN  = ediciones de oro dentro de ambito no detectadas
    declarados_en_ambito = declarados por el sistema - coincidencias fuera de ambito
    FP  = declarados_en_ambito - TP

Las coincidencias con ediciones fuera de ambito no se cuentan como falso
positivo: el sistema encontro un error real, simplemente no uno que estemos
puntuando.

Uso
---
    python reevaluar.py resultados/evaluacion_20260926_085458.json
    python reevaluar.py <informe> --sensibilidad
    python reevaluar.py <informe> --mapeo otro_mapeo.json --salida rescored.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DIR_MODULO = Path(__file__).resolve().parent
if str(DIR_MODULO) not in sys.path:
    sys.path.insert(0, str(DIR_MODULO))

from metricas import prf  # noqa: E402

EN_AMBITO_POR_DEFECTO = ("gramatical", "ortografico", "conectores")


def cargar_mapeo(ruta: Path) -> dict:
    with open(ruta, encoding="utf-8") as fh:
        d = json.load(fh)
    return d["mapeo"] if "mapeo" in d else d


def repuntuar(informe: dict, mapeo: dict,
              en_ambito: tuple = EN_AMBITO_POR_DEFECTO) -> dict:
    """Recalcula deteccion (criterio laxo) restringida al ambito declarado."""
    dentro = set(en_ambito)
    tp = fp = fn = 0
    tp_fuera = fn_fuera = 0
    declarados = 0
    sin_mapear: dict[str, int] = {}
    por_redaccion = []

    for b in informe.get("por_redaccion", []):
        det = b.get("metricas", {}).get("deteccion")
        if not det:
            continue
        d_tp = d_fn = d_tp_fuera = d_fn_fuera = 0
        for cod, n in (det.get("codigos_detectados") or {}).items():
            cat = mapeo.get(cod)
            if cat is None:
                sin_mapear[cod] = sin_mapear.get(cod, 0) + n
                cat = "gramatical"
            if cat in dentro:
                d_tp += n
            else:
                d_tp_fuera += n
        for cod, n in (det.get("codigos_no_detectados") or {}).items():
            cat = mapeo.get(cod)
            if cat is None:
                sin_mapear[cod] = sin_mapear.get(cod, 0) + n
                cat = "gramatical"
            if cat in dentro:
                d_fn += n
            else:
                d_fn_fuera += n

        d_declarados = det.get("n_detectados", 0)
        d_declarados_dentro = max(d_declarados - d_tp_fuera, 0)
        d_fp = max(d_declarados_dentro - d_tp, 0)

        tp += d_tp; fn += d_fn; fp += d_fp
        tp_fuera += d_tp_fuera; fn_fuera += d_fn_fuera
        declarados += d_declarados

        por_redaccion.append({
            "id": b.get("id"),
            "l1": b.get("l1"),
            "nota_examinador": b.get("nota_redaccion"),
            "oro_en_ambito": d_tp + d_fn,
            "oro_fuera_de_ambito": d_tp_fuera + d_fn_fuera,
            "declarados": d_declarados,
            "en_ambito": prf(d_tp, d_fp, d_fn),
        })

    return {
        "criterio": "laxo (el informe no guarda la exactitud de frontera por codigo)",
        "categorias_en_ambito": list(en_ambito),
        "micro_en_ambito": prf(tp, fp, fn),
        "recuentos": {
            "oro_en_ambito": tp + fn,
            "oro_fuera_de_ambito": tp_fuera + fn_fuera,
            "declarados_por_el_sistema": declarados,
            "coincidencias_dentro": tp,
            "coincidencias_fuera": tp_fuera,
        },
        "codigos_sin_mapear": sin_mapear,
        "por_redaccion": por_redaccion,
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("informe", help="ruta del JSON generado por evaluacion.py")
    p.add_argument("--mapeo", default=str(DIR_MODULO / "mapeo_codigos.json"))
    p.add_argument("--en-ambito", default=",".join(EN_AMBITO_POR_DEFECTO),
                   help="categorias que se consideran exigibles, separadas por coma")
    p.add_argument("--sensibilidad", action="store_true",
                   help="repetir el calculo moviendo cada codigo dudoso, para ver "
                        "cuanto depende el resultado del mapeo")
    p.add_argument("--salida", default=None)
    args = p.parse_args(argv)

    informe = json.load(open(args.informe, encoding="utf-8"))
    if informe["meta"]["pipeline"]["modo"] != "real":
        print("AVISO: este informe es de una tanda simulada (--dry-run). "
              "Las cifras no son resultados.\n", file=sys.stderr)
    with open(args.mapeo, encoding="utf-8") as fh:
        doc_mapeo = json.load(fh)
    mapeo = doc_mapeo.get("mapeo", doc_mapeo)
    dudosos = doc_mapeo.get("_dudosos", {})

    ambito = tuple(x.strip() for x in args.en_ambito.split(",") if x.strip())
    res = repuntuar(informe, mapeo, ambito)

    original = informe["agregado"]["deteccion"]["laxo"]["micro"]
    nuevo = res["micro_en_ambito"]
    rc = res["recuentos"]

    print("=" * 66)
    print(f"Informe: {Path(args.informe).name}")
    print(f"Muestra: {informe['corpus']['n']} redacciones | "
          f"modelo: {informe['meta']['pipeline'].get('modelo_backend')} | "
          f"temperatura: {informe['meta']['pipeline'].get('temperatura_backend')}")
    print("=" * 66)
    print(f"{'':28s} {'P':>8s} {'R':>8s} {'F0.5':>8s}")
    print(f"{'Oro completo':28s} {original['precision']:8.3f} "
          f"{original['exhaustividad']:8.3f} {original['f05']:8.3f}")
    print(f"{'Solo ambito declarado':28s} {nuevo['precision']:8.3f} "
          f"{nuevo['exhaustividad']:8.3f} {nuevo['f05']:8.3f}")
    print("-" * 66)
    print(f"  ediciones de oro en ambito : {rc['oro_en_ambito']}")
    print(f"  ediciones fuera de ambito  : {rc['oro_fuera_de_ambito']} "
          f"(puntuacion y mayusculas, excluidas del denominador)")
    print(f"  declarados por el sistema  : {rc['declarados_por_el_sistema']}")
    print(f"  aciertos dentro / fuera    : {rc['coincidencias_dentro']} / "
          f"{rc['coincidencias_fuera']}")
    if res["codigos_sin_mapear"]:
        print(f"  AVISO codigos sin mapear   : {res['codigos_sin_mapear']}")

    if args.sensibilidad and dudosos:
        print("\n--- Sensibilidad al mapeo de los codigos dudosos ---")
        print(f"  {'codigo':8s} {'movido a':16s} {'P':>7s} {'R':>7s} {'F0.5':>7s}")
        for cod in dudosos:
            if cod not in mapeo:
                continue
            actual = mapeo[cod]
            destino = "gramatical" if actual == "fuera_de_ambito" else "fuera_de_ambito"
            alt = dict(mapeo); alt[cod] = destino
            m = repuntuar(informe, alt, ambito)["micro_en_ambito"]
            print(f"  {cod:8s} {destino:16s} {m['precision']:7.3f} "
                  f"{m['exhaustividad']:7.3f} {m['f05']:7.3f}")

    destino = Path(args.salida) if args.salida else Path(args.informe).with_name(
        Path(args.informe).stem + "_ambito.json")
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump({"informe_origen": str(args.informe), "mapeo": args.mapeo,
                   "resultado": res}, fh, ensure_ascii=False, indent=2)
    print(f"\nEscrito {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
