#!/usr/bin/env python3
"""
evaluacion.py -- Evaluacion de TeacherAI contra corpus anotados, sin frontend.

Ejecuta el bucle de tutoria completo sobre redacciones reales de examenes
corregidos (FCE) o de redacciones con nivel CEFR (W&I+LOCNESS), compara la
salida del sistema con la anotacion experta, y escribe un JSON con los
resultados por redaccion y agregados.

No modifica el codigo de TeacherAI: importa su aplicacion Flask y llama a sus
endpoints reales en el mismo proceso.

Ejemplos
--------
    # Comprobar que todo funciona sin gastar ni una llamada al modelo
    python evaluacion.py --n 5 --dry-run

    # Evaluacion real sobre 20 examenes de candidatos espanoles
    python evaluacion.py --n 20 --l1 es,ca --split test

    # Estabilidad de la nota: 3 repeticiones por redaccion
    python evaluacion.py --n 10 --repeticiones 3

Ver README.md para la descripcion de las metricas.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# El modulo debe poder ejecutarse desde cualquier directorio de trabajo.
DIR_MODULO = Path(__file__).resolve().parent
if str(DIR_MODULO) not in sys.path:
    sys.path.insert(0, str(DIR_MODULO))

import corpus as corpus_mod          # noqa: E402
import metricas as m                 # noqa: E402
from pipeline import ETAPAS, MODELOS, Pipeline  # noqa: E402

DIR_RESULTADOS = DIR_MODULO / "resultados"


# --------------------------------------------------------------------------
# Evaluacion de una redaccion
# --------------------------------------------------------------------------

# Ambito declarado por prompts/correction.txt: gramatical, ortografico y
# conectores. Lo que queda fuera (puntuacion y mayusculas) no entra en ninguna
# metrica, ni a favor ni en contra: el contrato no tiene casilla donde
# expresarlo y no se puede exigir lo que no se puede decir.
_MAPEO = json.loads(
    (Path(__file__).resolve().parent / "mapeo_codigos.json").read_text("utf-8")
)["mapeo"]
_CATEGORIAS = {"gramatical", "ortografico", "conectores"}
EN_AMBITO = lambda e: _MAPEO.get(e.tipo) in _CATEGORIAS


def _fallo_de_etapa(bloque: dict) -> str | None:
    """
    Devuelve el motivo si TODAS las etapas ejecutadas de una redaccion han
    fallado, o None si alguna salio bien. Sirve para distinguir "el sistema
    no ha detectado nada" de "la llamada ni siquiera se ha hecho".
    """
    if bloque.get("error"):
        return str(bloque["error"])
    etapas = bloque.get("etapas") or {}
    if not etapas:
        return "no se ha ejecutado ninguna etapa"
    motivos = [str(e.get("error") or "sin detalle")
               for e in etapas.values() if not e.get("ok")]
    if len(motivos) == len(etapas):
        return motivos[0]
    return None


def _advertencias(bloques: list[dict], args) -> list[str]:
    """Avisos que encabezan el informe. El lector debe verlos antes que las cifras."""
    avisos = []
    if args.dry_run:
        avisos.append("MODO DRY-RUN: las cifras de este informe son SIMULADAS y "
                      "no constituyen resultados de evaluacion.")
    fallos = [_fallo_de_etapa(b) for b in bloques]
    n = sum(1 for f in fallos if f)
    if n:
        primero = next(f for f in fallos if f)
        pct = 100 * n / max(len(bloques), 1)
        avisos.append(
            f"{n} de {len(bloques)} redacciones ({pct:.0f}%) han fallado en todas "
            f"sus etapas y cuentan como cero detecciones: las metricas globales "
            f"estan rebajadas en esa proporcion. Motivo de la primera: {primero}"
        )
    return avisos


def evaluar_redaccion(pl: Pipeline, red, args) -> dict:
    """Recorre el bucle para una redaccion y devuelve su bloque de resultados."""
    from pipeline import CTX
    CTX.redaccion = red

    texto = red.texto
    truncada = False
    if args.limite_caracteres and len(texto) > args.limite_caracteres:
        texto = texto[: args.limite_caracteres]
        truncada = True

    bloque = {
        **red.resumen(),
        "texto_truncado": truncada,
        "caracteres_enviados": len(texto),
        "etapas": {},
        "metricas": {},
    }

    # ---- Etapa 3: correccion ------------------------------------------
    if "correccion" not in args.etapas:
        return bloque
    r_corr = pl.correccion(texto)
    bloque["etapas"]["correccion"] = r_corr.resumen()
    if args.guardar_crudo:
        bloque["etapas"]["correccion"]["crudo"] = r_corr.crudo

    datos_corr = r_corr.datos if isinstance(r_corr.datos, dict) else {}
    errores_sistema = datos_corr.get("errors") or []
    conteo_sistema = datos_corr.get("errors_count") or {}
    texto_corregido_sistema = datos_corr.get("corrected_text") or ""

    detectados = m.localizar_errores(texto, errores_sistema)
    emp = m.emparejar(red.ediciones, detectados, tolerancia=args.tolerancia,
                      en_ambito=EN_AMBITO)
    parejas = emp.pop("parejas")
    # Se guardan los spans localizados para poder reevaluar sin relanzar: si
    # cambia el criterio de emparejamiento, las tandas ya hechas se vuelven a
    # puntuar en frio en lugar de repetirse.
    emp["detectados"] = [
        {k: d.get(k) for k in ("error", "ancla", "correccion", "tipo_sistema",
                               "ini", "fin", "localizado", "origen_posicion")}
        for d in detectados
    ]
    bloque["metricas"]["deteccion"] = emp
    bloque["metricas"]["nivel_cefr_estimado"] = datos_corr.get("level")
    bloque["metricas"]["conteo_por_tipo_del_sistema"] = conteo_sistema

    # ---- Etapa 4: ejercicios ------------------------------------------
    ejercicios = []
    if "ejercicios" in args.etapas and r_corr.ok:
        r_ejs = pl.ejercicios(texto, texto_corregido_sistema, conteo_sistema)
        bloque["etapas"]["ejercicios"] = r_ejs.resumen()
        if args.guardar_crudo:
            bloque["etapas"]["ejercicios"]["crudo"] = r_ejs.crudo
        ejercicios = m.extraer_ejercicios(r_ejs.datos)
        alin = m.alineacion_remediacion(texto, red.ediciones,
                                        {"parejas": parejas}, ejercicios)
        if not args.detalle_ejercicios:
            alin.pop("detalle", None)
        bloque["metricas"]["remediacion"] = alin

    # ---- Etapa 5: correccion de ejercicios con respuestas controladas --
    if "correccion_ejercicios" in args.etapas and ejercicios:
        sondas = m.construir_sondas(ejercicios)
        if sondas:
            limpias = [{k: v for k, v in s.items() if not k.startswith("_")}
                       for s in sondas]
            r_ce = pl.correccion_ejercicios(limpias)
            bloque["etapas"]["correccion_ejercicios"] = r_ce.resumen()
            if args.guardar_crudo:
                bloque["etapas"]["correccion_ejercicios"]["crudo"] = r_ce.crudo
            bloque["metricas"]["corrector_de_ejercicios"] = m.evaluar_corrector(
                sondas, r_ce.datos
            )

    # ---- Etapa 6: evaluacion final ------------------------------------
    if "evaluacion" in args.etapas and r_corr.ok:
        resumen_previo = str(datos_corr.get("evaluation")
                             or datos_corr.get("first_evaluation") or "")[:2000]
        resumenes = []
        if "correccion_ejercicios" in bloque["etapas"]:
            resumenes = ["Resumen de la correccion de ejercicios"]

        # La nota del examinador se refiere al texto ORIGINAL, asi que la
        # validez de criterio se mide evaluando ese mismo texto.
        notas_original = []
        for k in range(max(1, args.repeticiones)):
            r_ev = pl.evaluacion(resumen_previo, texto, resumenes)
            if k == 0:
                bloque["etapas"]["evaluacion"] = r_ev.resumen()
                if args.guardar_crudo:
                    bloque["etapas"]["evaluacion"]["crudo"] = r_ev.crudo
            nota = (r_ev.datos or {}).get("score") if isinstance(r_ev.datos, dict) else None
            try:
                notas_original.append(float(nota))
            except (TypeError, ValueError):
                pass
        bloque["metricas"]["nota_sistema_texto_original"] = (
            notas_original[0] if notas_original else None
        )
        bloque["metricas"]["notas_repeticiones"] = notas_original

        # Contraste: el mismo alumno pero con TODAS las correcciones aplicadas.
        # Es el limite superior de mejora y sirve para comprobar si la nota
        # discrimina entre un texto corregido y el original.
        if not args.sin_contraste:
            r_ev2 = pl.evaluacion(resumen_previo, red.texto_corregido(), resumenes)
            bloque["etapas"]["evaluacion_texto_corregido"] = r_ev2.resumen()
            nota2 = (r_ev2.datos or {}).get("score") if isinstance(r_ev2.datos, dict) else None
            try:
                nota2 = float(nota2)
            except (TypeError, ValueError):
                nota2 = None
            bloque["metricas"]["nota_sistema_texto_corregido"] = nota2
            if nota2 is not None and notas_original:
                bloque["metricas"]["discrimina_mejora"] = nota2 > notas_original[0]

    return bloque


# --------------------------------------------------------------------------
# Agregacion
# --------------------------------------------------------------------------

def agregar(bloques: list[dict]) -> dict:
    """Consolida las metricas por redaccion en los agregados del informe."""
    det = [b["metricas"]["deteccion"] for b in bloques
           if "deteccion" in b.get("metricas", {})]
    agg: dict = {}

    if det:
        for criterio in ("laxo", "estricto"):
            tp = sum(d[criterio]["tp"] for d in det)
            fp = sum(d[criterio]["fp"] for d in det)
            fn = sum(d[criterio]["fn"] for d in det)
            micro = m.prf(tp, fp, fn)
            precisiones = [d[criterio]["precision"] for d in det]
            exhaustividades = [d[criterio]["exhaustividad"] for d in det]
            agg.setdefault("deteccion", {})[criterio] = {
                "micro": micro,
                "macro_precision": round(sum(precisiones) / len(precisiones), 4),
                "macro_exhaustividad": round(sum(exhaustividades) / len(exhaustividades), 4),
            }
        agg["deteccion"]["errores_declarados"] = sum(d["n_detectados"] for d in det)
        agg["deteccion"]["no_localizados_en_el_texto"] = sum(
            d["n_no_localizados"] for d in det
        )
        agg["deteccion"]["ediciones_de_oro"] = sum(d["n_oro"] for d in det)

        # Exhaustividad por codigo de error del corpus (sin necesidad de mapeo)
        detectado: dict[str, int] = {}
        total: dict[str, int] = {}
        for d in det:
            for cod, n in d["codigos_detectados"].items():
                detectado[cod] = detectado.get(cod, 0) + n
                total[cod] = total.get(cod, 0) + n
            for cod, n in d["codigos_no_detectados"].items():
                total[cod] = total.get(cod, 0) + n
        por_codigo = {
            cod: {
                "n_oro": total[cod],
                "detectados": detectado.get(cod, 0),
                "exhaustividad": round(detectado.get(cod, 0) / total[cod], 4),
            }
            for cod in sorted(total, key=lambda c: -total[c])
        }
        agg["exhaustividad_por_codigo"] = por_codigo

    rem = [b["metricas"]["remediacion"] for b in bloques
           if "remediacion" in b.get("metricas", {})]
    if rem:
        n_ej = sum(r["n_ejercicios"] for r in rem)
        def media(clave):
            vals = [r[clave] for r in rem if r.get(clave) is not None]
            return round(sum(vals) / len(vals), 4) if vals else None
        agg["remediacion"] = {
            "n_redacciones": len(rem),
            "n_ejercicios": n_ej,
            "ejercicios_por_redaccion": round(n_ej / len(rem), 2),
            "tasa_alineacion": media("tasa_alineacion"),
            "tasa_solucion_es_correccion_de_oro": media("tasa_solucion_es_correccion_de_oro"),
            "tasa_enunciado_contiene_forma_erronea": media("tasa_enunciado_contiene_forma_erronea"),
            "tasa_sobre_error_diagnosticado": media("tasa_sobre_error_diagnosticado"),
        }

    corr_ej = [b["metricas"]["corrector_de_ejercicios"] for b in bloques
               if b.get("metricas", {}).get("corrector_de_ejercicios", {}).get("evaluable")]
    if corr_ej:
        agg["corrector_de_ejercicios"] = {
            "n_redacciones": len(corr_ej),
            "n_sondas": sum(c["n_sondas_evaluadas"] for c in corr_ej),
            "exactitud_media": round(
                sum(c["exactitud"] for c in corr_ej) / len(corr_ej), 4),
            "matriz_acumulada": {
                k: sum(c["matriz"][k] for c in corr_ej)
                for k in ("tp", "fp", "tn", "fn")
            },
            "puerta_75_coherente": {
                "si": sum(1 for c in corr_ej if c.get("puerta_75_coherente") is True),
                "no": sum(1 for c in corr_ej if c.get("puerta_75_coherente") is False),
                "no_evaluable": sum(1 for c in corr_ej
                                    if c.get("puerta_75_coherente") is None),
            },
        }

    pares = [
        (b["metricas"]["nota_sistema_texto_original"], b["nota_redaccion"])
        for b in bloques
        if b.get("metricas", {}).get("nota_sistema_texto_original") is not None
        and b.get("nota_redaccion") is not None
    ]
    agg["calificacion"] = m.concordancia_nota(pares)

    discrim = [b["metricas"]["discrimina_mejora"] for b in bloques
               if "discrimina_mejora" in b.get("metricas", {})]
    if discrim:
        agg["calificacion"]["discriminacion_original_vs_corregido"] = {
            "n": len(discrim),
            "tasa_nota_mayor_en_texto_corregido": round(sum(discrim) / len(discrim), 4),
        }

    series = {b["id"]: b["metricas"]["notas_repeticiones"] for b in bloques
              if b.get("metricas", {}).get("notas_repeticiones")}
    agg["estabilidad_de_la_nota"] = m.estabilidad(series)

    niveles: dict[str, int] = {}
    for b in bloques:
        niv = b.get("metricas", {}).get("nivel_cefr_estimado")
        if niv:
            niveles[str(niv)] = niveles.get(str(niv), 0) + 1
    if niveles:
        agg["nivel_cefr_estimado"] = dict(sorted(niveles.items(), key=lambda kv: -kv[1]))

    # Fiabilidad de formato y coste
    fia: dict[str, dict] = {}
    for b in bloques:
        for etapa, info in b.get("etapas", {}).items():
            e = fia.setdefault(etapa, {"n": 0, "valido": 0, "recuperado": 0,
                                       "invalido": 0, "fallos": 0,
                                       "segundos": 0.0, "tokens_aprox": 0})
            e["n"] += 1
            e[info["estado_json"]] = e.get(info["estado_json"], 0) + 1
            e["fallos"] += int(not info["ok"])
            e["segundos"] += info["segundos"]
            e["tokens_aprox"] += info.get("tokens_aprox", 0)
    for etapa, e in fia.items():
        e["tasa_json_valido"] = round(e["valido"] / e["n"], 4) if e["n"] else None
        e["tasa_json_recuperado"] = round(e["recuperado"] / e["n"], 4) if e["n"] else None
        e["segundos_medios"] = round(e["segundos"] / e["n"], 3) if e["n"] else None
        e["segundos"] = round(e["segundos"], 2)
    agg["fiabilidad_y_coste"] = fia
    agg["fiabilidad_y_coste"]["_total"] = {
        "llamadas": sum(e["n"] for e in fia.values()),
        "segundos": round(sum(e["segundos"] for e in fia.values()), 2),
        "tokens_aprox": sum(e["tokens_aprox"] for e in fia.values()),
        "nota": "tokens_aprox es una estimacion por caracteres/4, no un recuento real",
    }
    return agg


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def construir_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Evaluacion de TeacherAI sobre corpus anotados, sin frontend.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    g = p.add_argument_group("muestra")
    g.add_argument("-n", "--n", type=int, default=10,
                   help="numero de redacciones a evaluar (por defecto 10)")
    g.add_argument("--corpus", choices=["fce", "wi"], default="fce",
                   help="fce = examenes First Certificate; wi = W&I+LOCNESS")
    g.add_argument("--split", default="test",
                   help="train | dev | test | all (FCE) o train | dev (W&I)")
    g.add_argument("--nivel", default="B",
                   help="solo para --corpus wi: nivel CEFR A, B, C o N")
    g.add_argument("--l1", default=None,
                   help="lenguas maternas separadas por coma, p.ej. es,ca")
    g.add_argument("--semilla", type=int, default=42,
                   help="semilla de la seleccion aleatoria (por defecto 42)")
    g.add_argument("--orden", choices=["aleatorio", "corpus"], default="aleatorio")

    g = p.add_argument_group("ejecucion")
    g.add_argument("--modelo", choices=sorted(MODELOS), default="chat_gpt")
    g.add_argument("--etapas", default=",".join(ETAPAS),
                   help="etapas a ejecutar, separadas por coma. Opciones: "
                        + ", ".join(ETAPAS))
    g.add_argument("--repeticiones", type=int, default=1,
                   help="repeticiones de la evaluacion final por redaccion, "
                        "para medir estabilidad de la nota")
    g.add_argument("--sin-contraste", action="store_true",
                   help="no evaluar tambien el texto corregido de oro "
                        "(ahorra una llamada por redaccion)")
    g.add_argument("--limite-caracteres", type=int, default=None,
                   help="truncar la redaccion a N caracteres para reproducir el "
                        "limite del frontend (1000). Por defecto no se trunca.")
    g.add_argument("--tolerancia", type=int, default=5,
                   help="tolerancia en caracteres para emparejar inserciones")

    g = p.add_argument_group("simulacion")
    g.add_argument("--dry-run", action="store_true",
                   help="no llama a ningun proveedor: sustituye la respuesta del "
                        "modelo por una simulacion derivada de la anotacion. "
                        "Sirve para validar el arnes, NO para obtener resultados.")
    g.add_argument("--tasa-deteccion", type=float, default=0.7,
                   help="solo con --dry-run: fraccion de errores de oro que "
                        "el simulador declara detectar")
    g.add_argument("--tasa-espuria", type=float, default=0.2,
                   help="solo con --dry-run: errores inventados por el simulador")

    g = p.add_argument_group("salida")
    g.add_argument("--salida", default=None,
                   help="ruta del JSON de resultados "
                        "(por defecto resultados/evaluacion_<fecha>.json)")
    g.add_argument("--guardar-crudo", action="store_true",
                   help="incluir la respuesta textual del modelo en el JSON")
    g.add_argument("--detalle-ejercicios", action="store_true",
                   help="incluir el detalle por ejercicio en el JSON")
    g.add_argument("--silencioso", action="store_true")

    p.add_argument("--descargar", action="store_true",
                   help="descargar los corpus en datasets/ y salir")
    p.add_argument("--forzar-descarga", action="store_true")
    return p


def main(argv=None) -> int:
    args = construir_parser().parse_args(argv)

    if args.descargar:
        corpus_mod.descargar("ambos", forzar=args.forzar_descarga)
        return 0

    args.etapas = [e.strip() for e in args.etapas.split(",") if e.strip()]
    desconocidas = set(args.etapas) - set(ETAPAS)
    if desconocidas:
        print(f"error: etapas desconocidas: {sorted(desconocidas)}", file=sys.stderr)
        return 2

    if not corpus_mod.corpus_disponible(args.corpus):
        print(f"error: el corpus '{args.corpus}' no esta en datasets/.\n"
              f"       ejecuta primero: python evaluacion.py --descargar",
              file=sys.stderr)
        return 2

    # ---- muestra -------------------------------------------------------
    if args.corpus == "fce":
        todas = corpus_mod.cargar_fce(args.split)
    else:
        todas = corpus_mod.cargar_wi(args.nivel, args.split)
    l1 = args.l1.split(",") if args.l1 else None
    muestra = corpus_mod.seleccionar(todas, n=args.n, l1=l1,
                                     semilla=args.semilla, orden=args.orden)
    if not muestra:
        print("error: la seleccion no ha devuelto ninguna redaccion "
              "(revisa --l1 y --split)", file=sys.stderr)
        return 2

    if not args.silencioso:
        print(f"[eval] corpus={args.corpus} split={args.split} "
              f"l1={l1 or 'todas'} -> {len(muestra)} redacciones "
              f"de {len(todas)} disponibles")
        print(f"[eval] modelo={args.modelo} "
              f"modo={'DRY-RUN (simulado)' if args.dry_run else 'real'} "
              f"etapas={args.etapas}")

    # ---- pipeline ------------------------------------------------------
    t0 = time.time()
    pl = Pipeline(modelo=args.modelo, dry_run=args.dry_run,
                  tasa_deteccion=args.tasa_deteccion,
                  tasa_espuria=args.tasa_espuria)

    # Parada temprana. Si las primeras llamadas fallan todas, lo que falla es
    # el montaje (credencial, firma, ruta), no la redaccion: seguir solo gasta
    # tiempo y produce un informe de ceros que parece un resultado. Umbral
    # deliberadamente bajo: con las etapas reales, fallar las 5 primeras
    # seguidas no ocurre por azar.
    CATA = 5
    bloques = []
    for i, red in enumerate(muestra, 1):
        if not args.silencioso:
            print(f"[eval] {i}/{len(muestra)} {red.id} "
                  f"({red.n_caracteres} car., {len(red.ediciones)} ediciones)",
                  flush=True)
        try:
            bloques.append(evaluar_redaccion(pl, red, args))
        except Exception as exc:
            print(f"[eval] ERROR en {red.id}: {type(exc).__name__}: {exc}",
                  file=sys.stderr)
            bloques.append({**red.resumen(), "error": f"{type(exc).__name__}: {exc}",
                            "etapas": {}, "metricas": {}})
        if i == CATA and len(muestra) > CATA:
            fallos = [_fallo_de_etapa(b) for b in bloques]
            if all(fallos):
                raise SystemExit(
                    f"\n[eval] ABORTADO tras {CATA} redacciones: han fallado TODAS.\n"
                    f"       Motivo de la primera: {fallos[0]}\n"
                    "       No se escribe informe. Un informe de ceros no es un\n"
                    "       resultado: parece una medicion y no lo es.\n"
                )

    informe = {
        "meta": {
            "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "duracion_segundos": round(time.time() - t0, 2),
            "argumentos": vars(args),
            "entorno": {
                "python": platform.python_version(),
                "plataforma": platform.platform(),
            },
            "pipeline": pl.info(),
            "advertencias": _advertencias(bloques, args),
        },
        "corpus": corpus_mod.perfil(muestra),
        "agregado": agregar(bloques),
        "por_redaccion": bloques,
    }

    destino = Path(args.salida) if args.salida else (
        DIR_RESULTADOS / f"evaluacion_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    )
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(informe, fh, ensure_ascii=False, indent=2)

    if not args.silencioso:
        resumir(informe)
        print(f"\n[eval] informe escrito en {destino}")
    return 0


def resumir(informe: dict) -> None:
    """Resumen legible en pantalla; el JSON es la fuente completa."""
    agg = informe["agregado"]
    print("\n" + "=" * 62)
    if informe["meta"]["advertencias"]:
        for a in informe["meta"]["advertencias"]:
            print("!! " + a)
        print("=" * 62)
    d = agg.get("deteccion", {})
    if d:
        lax, est = d["laxo"]["micro"], d["estricto"]["micro"]
        print(f"Deteccion (micro, laxo):    P={lax['precision']:.3f} "
              f"R={lax['exhaustividad']:.3f} F0.5={lax['f05']:.3f}")
        print(f"Deteccion (micro, estricto): P={est['precision']:.3f} "
              f"R={est['exhaustividad']:.3f} F0.5={est['f05']:.3f}")
        print(f"  errores declarados={d['errores_declarados']} "
              f"no localizados en el texto={d['no_localizados_en_el_texto']} "
              f"ediciones de oro={d['ediciones_de_oro']}")
    r = agg.get("remediacion")
    if r:
        print(f"Remediacion: {r['n_ejercicios']} ejercicios, "
              f"alineacion={r['tasa_alineacion']}, "
              f"sobre error diagnosticado={r['tasa_sobre_error_diagnosticado']}")
    c = agg.get("corrector_de_ejercicios")
    if c:
        print(f"Corrector de ejercicios: exactitud={c['exactitud_media']} "
              f"sobre {c['n_sondas']} sondas de verdad conocida")
    k = agg.get("calificacion", {})
    if k.get("evaluable"):
        print(f"Nota frente al examinador: pearson={k['pearson']} "
              f"spearman={k['spearman']} n={k['n']} EAM={k['error_absoluto_medio_reescalado']}")
    e = agg.get("estabilidad_de_la_nota", {})
    if e.get("evaluable"):
        print(f"Estabilidad de la nota: sd media={e['desviacion_tipica_media']} "
              f"rango max={e['rango_maximo']}")
    t = agg.get("fiabilidad_y_coste", {}).get("_total", {})
    if t:
        print(f"Coste: {t['llamadas']} llamadas, {t['segundos']}s, "
              f"~{t['tokens_aprox']} tokens (estimados)")
    print("=" * 62)


if __name__ == "__main__":
    sys.exit(main())
