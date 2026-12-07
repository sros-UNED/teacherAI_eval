"""
Metricas de la evaluacion. Python puro, sin dependencias externas.

Criterio de emparejamiento
--------------------------
La verdad-terreno del corpus da cada error como un span de caracteres
(ini, fin) sobre el texto original, mas su codigo de tipo.

El backend de TeacherAI devuelve los errores como CADENAS (`error`,
`correction`) sin ninguna posicion. Esa es una limitacion del sistema, no del
corpus: para poder comparar hay que localizar cada cadena en el texto por
busqueda de subcadena, consumiendo las apariciones de izquierda a derecha. Los
casos en que la cadena no aparece, o aparece mas veces que las declaradas, se
contabilizan aparte (`no_localizados`) y no se cuentan como acierto.

Se reportan dos criterios:
  estricto -- el span detectado coincide exactamente con el de oro
  laxo     -- los spans se solapan en al menos un caracter (y para las
              inserciones, la distancia entre posiciones es <= tolerancia)

F0.5 es la metrica habitual en correccion gramatical automatica: pondera la
precision el doble que la exhaustividad, porque en un tutor una correccion
falsa cuesta mas que una omitida.
"""

from __future__ import annotations

import math
import re
import unicodedata


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------

def normalizar(s: str | None) -> str:
    """Minusculas, sin acentos, sin puntuacion de borde, espacios colapsados."""
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.lower().strip()
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .,;:!?\"'()[]{}")


def prf(tp: int, fp: int, fn: int, beta: float = 0.5) -> dict:
    """Precision, exhaustividad y F-beta (por defecto F0.5)."""
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    if p == 0 and r == 0:
        f = 0.0
    else:
        b2 = beta * beta
        f = (1 + b2) * p * r / (b2 * p + r)
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(p, 4),
        "exhaustividad": round(r, 4),
        f"f{beta:g}".replace(".", ""): round(f, 4),
    }


# --------------------------------------------------------------------------
# Localizacion de los errores declarados por el sistema
# --------------------------------------------------------------------------

def localizar_errores(texto: str, errores: list[dict]) -> list[dict]:
    """
    Convierte los errores declarados por el sistema en spans sobre el texto.

    Devuelve una lista de dicts con: error, correccion, tipo_sistema, ini, fin,
    localizado (bool) y motivo cuando no se ha podido localizar.
    """
    salida = []
    cursor_por_cadena: dict[str, int] = {}
    for err in errores or []:
        if not isinstance(err, dict):
            continue
        cadena = err.get("error") or err.get("error_found") or ""
        # Campo de ancla del contrato con posicion. Cuando esta presente, la
        # busqueda se hace sobre "ancla + error", lo que desambigua un error
        # repetido (cuatro veces "mor" en el mismo texto) y permite expresar
        # una omision con `error` nulo: el span degenera al punto del hueco.
        ancla = err.get("before") or err.get("after") or ""
        registro = {
            "error": cadena,
            "ancla": ancla or None,
            "correccion": err.get("correction"),
            "tipo_sistema": err.get("type"),
            "ini": None,
            "fin": None,
            "localizado": False,
            "motivo": None,
        }
        # Si el backend ya calculo la posicion (teaching.tasks.locate_errors),
        # se usa esa y no se recalcula: lo que se mide debe ser exactamente lo
        # que la aplicacion le muestra al alumno, no una reconstruccion.
        ini_srv, fin_srv = err.get("start"), err.get("end")
        if isinstance(ini_srv, int) and isinstance(fin_srv, int):
            registro.update({"ini": ini_srv, "fin": fin_srv, "localizado": True,
                             "origen_posicion": "backend"})
            salida.append(registro)
            continue

        if ancla:
            ancla = str(ancla)
            cadena = str(cadena or "")
            clave = ancla + "\x00" + cadena
            desde = cursor_por_cadena.get(clave, 0)
            pos = texto.find(ancla + cadena, desde)
            if pos == -1:
                pos = texto.find(ancla + cadena)
            if pos == -1:
                # El ancla pudo citarse sin el espacio que la separa del error.
                pos = texto.find(ancla)
                if pos == -1:
                    registro["motivo"] = "el ancla no aparece en el texto original"
                    salida.append(registro)
                    continue
                ini = pos + len(ancla)
                while ini < len(texto) and texto[ini].isspace():
                    ini += 1
                fin = ini + len(cadena)
            else:
                ini = pos + len(ancla)
                fin = ini + len(cadena)
            cursor_por_cadena[clave] = ini + max(len(cadena), 1)
            registro.update({"ini": ini, "fin": fin, "localizado": True})
            salida.append(registro)
            continue
        if not cadena or not str(cadena).strip():
            registro["motivo"] = "cadena vacia"
            salida.append(registro)
            continue
        cadena = str(cadena)
        desde = cursor_por_cadena.get(cadena, 0)
        pos = texto.find(cadena, desde)
        if pos == -1:
            pos = texto.find(cadena)  # reintento desde el principio
            if pos == -1:
                registro["motivo"] = "no aparece en el texto original"
                salida.append(registro)
                continue
        cursor_por_cadena[cadena] = pos + max(len(cadena), 1)
        registro.update({"ini": pos, "fin": pos + len(cadena), "localizado": True})
        salida.append(registro)
    return salida


# --------------------------------------------------------------------------
# Emparejamiento con la verdad-terreno
# --------------------------------------------------------------------------

def _solapan(a_ini: int, a_fin: int, b_ini: int, b_fin: int) -> int:
    return max(0, min(a_fin, b_fin) - max(a_ini, b_ini))


_SOLO_PUNTUACION = re.compile(r"^[\W_]*$", re.UNICODE)


def _es_de_puntuacion(det: dict) -> bool:
    """
    Una declaracion es de puntuacion si lo unico que cambia entre el fragmento
    y su correccion son signos, espacios o mayusculas.

    Ejemplos que lo son:  "" -> ","   |   "How" -> "how"   |   "day" -> "day,"
    Ejemplos que NO lo son: "mor" -> "more"  |  "of" -> "on"
    """
    a = (det.get("error") or "")
    b = (det.get("correccion") or "")
    if a == b:
        return False
    # Nucleo alfanumerico de cada lado, en minusculas y sin espacios.
    na = re.sub(r"[\W_]+", "", a).lower()
    nb = re.sub(r"[\W_]+", "", b).lower()
    if na == nb:
        return True
    # Insercion o borrado puros de signos: un lado vacio y el otro solo signos.
    return (not na and _SOLO_PUNTUACION.match(b)) or \
           (not nb and _SOLO_PUNTUACION.match(a))


def emparejar(ediciones_oro: list, detectados: list[dict],
              tolerancia: int = 5, en_ambito=None) -> dict:
    """
    Empareja 1 a 1 los errores detectados con las ediciones de oro.

    Asignacion voraz: se ordenan los pares candidatos por calidad de
    solapamiento y se asignan sin reutilizar ninguno de los dos lados.
    """
    loc = [d for d in detectados if d["localizado"]]
    no_loc = [d for d in detectados if not d["localizado"]]

    candidatos = []
    for i, oro in enumerate(ediciones_oro):
        for j, det in enumerate(loc):
            exacto = (det["ini"] == oro.ini and det["fin"] == oro.fin)
            if oro.ini == oro.fin:
                # Insercion: no hay span de oro que solapar, solo un punto.
                # Se acepta de dos maneras, de mejor a peor:
                #   contencion -- el punto cae DENTRO del fragmento senalado.
                #       Es el caso de un sistema que, para expresar una omision,
                #       cita el fragmento que rodea al hueco ("waiting my" para
                #       senalar que falta "for"). Es la forma correcta de
                #       acertar una omision con un contrato basado en citas.
                #   distancia  -- el punto cae cerca pero fuera del fragmento.
                if det["ini"] <= oro.ini <= det["fin"]:
                    candidatos.append((2 if exacto else 1, 1, i, j, exacto))
                else:
                    dist = min(abs(det["ini"] - oro.ini), abs(det["fin"] - oro.ini))
                    if dist <= tolerancia:
                        candidatos.append((0, -dist, i, j, exacto))
            else:
                sol = _solapan(oro.ini, oro.fin, det["ini"], det["fin"])
                if sol > 0:
                    candidatos.append((2 if exacto else 1, sol, i, j, exacto))
    candidatos.sort(key=lambda t: (-t[0], -t[1]))

    oro_usado: set[int] = set()
    det_usado: set[int] = set()
    parejas = []
    for _, _, i, j, exacto in candidatos:
        if i in oro_usado or j in det_usado:
            continue
        oro_usado.add(i)
        det_usado.add(j)
        parejas.append({"indice_oro": i, "indice_detectado": j, "exacto": exacto,
                        "codigo_oro": ediciones_oro[i].tipo,
                        "tipo_sistema": loc[j].get("tipo_sistema")})

    # --- Ambito declarado -------------------------------------------------
    # Se emparejan TODAS las ediciones para que una deteccion correcta de algo
    # fuera de ambito no acabe contada como falso positivo, y solo despues se
    # descuenta lo que no se puntua. Tres exclusiones, todas simetricas:
    #   1. Las ediciones de oro fuera de ambito no entran en el denominador:
    #      el contrato no tiene casilla donde expresarlas.
    #   2. Una deteccion emparejada con una de ellas no es ni acierto ni fallo:
    #      el sistema encontro un error real, solo que no uno que se puntue.
    #   3. Una deteccion suelta que solo cambia signos tampoco penaliza, por el
    #      mismo motivo del punto 1.
    dentro = (lambda e: True) if en_ambito is None else en_ambito

    parejas_ambito = [p for p in parejas
                      if dentro(ediciones_oro[p["indice_oro"]])]
    fuera_acertadas = len(parejas) - len(parejas_ambito)
    tp_lax = len(parejas_ambito)
    tp_est = sum(1 for p in parejas_ambito if p["exacto"])
    n_oro = sum(1 for e in ediciones_oro if dentro(e))

    emparejados = {p["indice_detectado"] for p in parejas}
    puntuacion = [d for k, d in enumerate(loc)
                  if k not in emparejados and _es_de_puntuacion(d)]
    puntuacion += [d for d in no_loc if _es_de_puntuacion(d)]
    n_det = len(detectados) - len(puntuacion) - fuera_acertadas
    parejas = parejas_ambito

    return {
        "n_oro": n_oro,
        "n_detectados": n_det,
        "n_declaraciones_de_puntuacion_descartadas": len(puntuacion),
        "n_aciertos_fuera_de_ambito": fuera_acertadas,
        "n_localizados": len(loc),
        "n_no_localizados": len(no_loc),
        "motivos_no_localizados": _contar([d["motivo"] for d in no_loc]),
        "laxo": prf(tp_lax, n_det - tp_lax, n_oro - tp_lax),
        "estricto": prf(tp_est, n_det - tp_est, n_oro - tp_est),
        "parejas": parejas,
        "codigos_detectados": _contar(
            [ediciones_oro[p["indice_oro"]].tipo for p in parejas]
        ),
        "codigos_no_detectados": _contar(
            [e.tipo for i, e in enumerate(ediciones_oro)
             if i not in oro_usado and dentro(e)]
        ),
    }


def _contar(valores) -> dict:
    d: dict[str, int] = {}
    for v in valores:
        clave = str(v) if v is not None else "sin_codigo"
        d[clave] = d.get(clave, 0) + 1
    return dict(sorted(d.items(), key=lambda kv: -kv[1]))


# --------------------------------------------------------------------------
# Alineacion de la remediacion  (la metrica original del articulo)
# --------------------------------------------------------------------------

def extraer_ejercicios(datos_ejercicios) -> list[dict]:
    """Aplana la estructura {tasks:[{exercises:[...]}]} en una lista de items."""
    items = []
    if not isinstance(datos_ejercicios, dict):
        return items
    for t_idx, tarea in enumerate(datos_ejercicios.get("tasks") or []):
        if not isinstance(tarea, dict):
            continue
        for e_idx, ej in enumerate(tarea.get("exercises") or []):
            if not isinstance(ej, dict):
                continue
            items.append({
                "tarea": t_idx,
                "indice": e_idx,
                "tipo": tarea.get("type"),
                "destreza": tarea.get("skill"),
                "instrucciones": tarea.get("instructions"),
                "enunciado": ej.get("exercise"),
                "solucion": ej.get("solution"),
                "pista": ej.get("hint"),
                "opciones": ej.get("options"),
            })
    return items


def alineacion_remediacion(texto: str, ediciones_oro: list,
                           emparejamiento: dict, ejercicios: list[dict]) -> dict:
    """
    Mide si cada ejercicio generado ataca un error real del texto, y si ese
    error habia sido efectivamente diagnosticado en la etapa de correccion.

    Tres criterios, que se reportan por separado porque miden cosas distintas:
      solucion_es_correccion_de_oro -- la solucion esperada coincide con la
          correccion que puso el anotador experto
      enunciado_contiene_forma_erronea -- el enunciado reutiliza el fragmento
          que el alumno escribio mal
      alineado -- cumple alguno de los dos

    Y el cruce que sostiene la contribucion del articulo:
      sobre_error_diagnosticado -- el error de oro al que apunta el ejercicio
          estaba entre los que el sistema detecto
    """
    formas_oro = []
    for i, ed in enumerate(ediciones_oro):
        formas_oro.append({
            "indice": i,
            "erronea": normalizar(texto[ed.ini : ed.fin]),
            "correccion": normalizar(ed.correccion),
            "codigo": ed.tipo,
        })
    diagnosticados = {p["indice_oro"] for p in emparejamiento.get("parejas", [])}

    detalle = []
    for ej in ejercicios:
        sol = normalizar(ej.get("solucion"))
        enun = normalizar(ej.get("enunciado"))
        por_solucion = [f for f in formas_oro if f["correccion"] and f["correccion"] == sol]
        por_enunciado = [
            f for f in formas_oro
            if f["erronea"] and len(f["erronea"]) >= 2 and f["erronea"] in enun
        ]
        objetivo = (por_solucion or por_enunciado or [None])[0]
        detalle.append({
            "tarea": ej["tarea"],
            "indice": ej["indice"],
            "tipo": ej.get("tipo"),
            "destreza": ej.get("destreza"),
            "solucion_es_correccion_de_oro": bool(por_solucion),
            "enunciado_contiene_forma_erronea": bool(por_enunciado),
            "alineado": bool(por_solucion or por_enunciado),
            "indice_oro_objetivo": objetivo["indice"] if objetivo else None,
            "codigo_oro_objetivo": objetivo["codigo"] if objetivo else None,
            "sobre_error_diagnosticado": (
                objetivo["indice"] in diagnosticados if objetivo else False
            ),
        })

    n = len(detalle)
    def tasa(clave):
        return round(sum(1 for d in detalle if d[clave]) / n, 4) if n else None

    return {
        "n_ejercicios": n,
        "tipos": _contar([d["tipo"] for d in detalle]),
        "tasa_alineacion": tasa("alineado"),
        "tasa_solucion_es_correccion_de_oro": tasa("solucion_es_correccion_de_oro"),
        "tasa_enunciado_contiene_forma_erronea": tasa("enunciado_contiene_forma_erronea"),
        "tasa_sobre_error_diagnosticado": tasa("sobre_error_diagnosticado"),
        "codigos_atacados": _contar([d["codigo_oro_objetivo"] for d in detalle
                                     if d["codigo_oro_objetivo"]]),
        "detalle": detalle,
    }


# --------------------------------------------------------------------------
# Sondas de respuesta controlada para el corrector de ejercicios
# --------------------------------------------------------------------------

def corromper(solucion: str) -> str:
    """
    Genera una respuesta incorrecta de forma determinista a partir de la
    solucion esperada, para poder comprobar si el corrector la rechaza.
    """
    s = (solucion or "").strip()
    if not s:
        return "xxx"
    palabras = s.split()
    if len(palabras) >= 2:
        palabras[0], palabras[1] = palabras[1], palabras[0]
        return " ".join(palabras)
    if len(s) >= 3:
        return s[0] + s[2] + s[1] + s[3:]
    return s + "z"


def construir_sondas(ejercicios: list[dict]) -> list[dict]:
    """
    Para cada ejercicio construye dos sondas de verdad conocida:
    una con la solucion declarada (esperado: correct) y otra corrompida
    (esperado: incorrect).
    """
    sondas = []
    for ej in ejercicios:
        sol = ej.get("solucion")
        if not sol or not str(sol).strip():
            continue
        sondas.append({
            "orginal_statment": ej.get("enunciado"),
            "student_answer": str(sol),
            "correct_answer": str(sol),
            "_esperado": "correct",
            "_ref": [ej["tarea"], ej["indice"]],
        })
        sondas.append({
            "orginal_statment": ej.get("enunciado"),
            "student_answer": corromper(str(sol)),
            "correct_answer": str(sol),
            "_esperado": "incorrect",
            "_ref": [ej["tarea"], ej["indice"]],
        })
    return sondas


def evaluar_corrector(sondas: list[dict], datos_correccion) -> dict:
    """
    Compara el veredicto del corrector con la verdad conocida de cada sonda y
    comprueba la coherencia de la puerta del 75%.
    """
    if not isinstance(datos_correccion, dict):
        return {"evaluable": False, "motivo": "salida no interpretable"}
    correcciones = datos_correccion.get("corrections") or []
    n = min(len(sondas), len(correcciones))
    if n == 0:
        return {"evaluable": False, "motivo": "sin correcciones en la salida",
                "n_sondas": len(sondas), "n_correcciones": len(correcciones)}

    mat = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    aciertos = 0
    for i in range(n):
        esperado = sondas[i]["_esperado"]
        obtenido = normalizar(str(correcciones[i].get("definitive_correction")))
        obtenido = "correct" if obtenido.startswith("correct") else "incorrect"
        aciertos += int(obtenido == esperado)
        if esperado == "correct":
            mat["tp" if obtenido == "correct" else "fn"] += 1
        else:
            mat["tn" if obtenido == "incorrect" else "fp"] += 1

    declarado = datos_correccion.get("correct_answers")
    continuar = datos_correccion.get("continue_practice")
    # Con las sondas, exactamente la mitad son correctas por construccion.
    pct_real = round(100 * sum(1 for s in sondas[:n] if s["_esperado"] == "correct") / n)
    coherencia = None
    if isinstance(declarado, (int, float)) and isinstance(continuar, bool):
        coherencia = (continuar == (float(declarado) < 75))

    return {
        "evaluable": True,
        "n_sondas_evaluadas": n,
        "n_sondas_construidas": len(sondas),
        "exactitud": round(aciertos / n, 4),
        "matriz": mat,
        "porcentaje_declarado_por_el_sistema": declarado,
        "porcentaje_real_de_las_sondas": pct_real,
        "continue_practice": continuar,
        "puerta_75_coherente": coherencia,
    }


# --------------------------------------------------------------------------
# Correlaciones (Python puro)
# --------------------------------------------------------------------------

def _rangos(xs: list[float]) -> list[float]:
    orden = sorted(range(len(xs)), key=lambda i: xs[i])
    rangos = [0.0] * len(xs)
    i = 0
    while i < len(orden):
        j = i
        while j + 1 < len(orden) and xs[orden[j + 1]] == xs[orden[i]]:
            j += 1
        medio = (i + j) / 2 + 1
        for k in range(i, j + 1):
            rangos[orden[k]] = medio
        i = j + 1
    return rangos


def pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    return round(num / (dx * dy), 4) if dx and dy else None


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    return pearson(_rangos(xs), _rangos(ys))


def concordancia_nota(pares: list[tuple[float, float]]) -> dict:
    """
    Validez de criterio: nota del sistema (0-10) frente a la del examinador.

    La nota del FCE (`answer-s`) va de 0 a 5,3 aproximadamente, asi que ademas
    de las correlaciones -- que son invariantes a la escala -- se reporta el
    error absoluto medio tras reescalar linealmente la nota del examinador al
    rango 0-10 usando el maximo observado en la muestra.
    """
    if len(pares) < 3:
        return {"evaluable": False, "n": len(pares),
                "motivo": "hacen falta al menos 3 pares"}
    sistema = [p[0] for p in pares]
    examinador = [p[1] for p in pares]
    tope = max(examinador) or 1.0
    reescalada = [e * 10.0 / tope for e in examinador]
    eam = sum(abs(s - r) for s, r in zip(sistema, reescalada)) / len(pares)
    return {
        "evaluable": True,
        "n": len(pares),
        "pearson": pearson(sistema, examinador),
        "spearman": spearman(sistema, examinador),
        "media_sistema": round(sum(sistema) / len(sistema), 3),
        "media_examinador": round(sum(examinador) / len(examinador), 3),
        "tope_examinador_en_la_muestra": tope,
        "error_absoluto_medio_reescalado": round(eam, 3),
    }


def estabilidad(notas_por_texto: dict[str, list[float]]) -> dict:
    """
    Estabilidad de la calificacion al repuntuar el mismo texto varias veces.

    Devuelve la desviacion tipica media entre repeticiones y el rango maximo
    observado, que es la cifra que le importa a un docente: cuanto puede variar
    la nota de un mismo alumno por puro azar del modelo.
    """
    series = [v for v in notas_por_texto.values() if len(v) > 1]
    if not series:
        return {"evaluable": False, "motivo": "se necesita --repeticiones > 1"}
    desviaciones, rangos = [], []
    for v in series:
        m = sum(v) / len(v)
        desviaciones.append(math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)))
        rangos.append(max(v) - min(v))
    return {
        "evaluable": True,
        "n_textos": len(series),
        "repeticiones_por_texto": len(series[0]),
        "desviacion_tipica_media": round(sum(desviaciones) / len(desviaciones), 4),
        "desviacion_tipica_maxima": round(max(desviaciones), 4),
        "rango_medio": round(sum(rangos) / len(rangos), 4),
        "rango_maximo": round(max(rangos), 4),
    }
