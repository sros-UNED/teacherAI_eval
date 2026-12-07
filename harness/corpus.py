"""
Carga de los corpus de evaluacion (FCE y W&I+LOCNESS, release oficial BEA-2019).

Este modulo NO depende de nada del backend: solo descarga, parsea y filtra.

Formato de los datos de origen
------------------------------
FCE (fce/json/fce.{train,dev,test}.json), una redaccion por linea:
    id        identificador del examen
    l1        lengua materna del candidato (es, ca, fr, ...)
    age       edad o rango de edad
    q         numero de pregunta del examen
    answer-s  nota del examinador para esta redaccion
    script-s  nota global del candidato
    text      la redaccion tal como la escribio el candidato
    edits     [[id_anotador, [[ini, fin, correccion, tipo], ...]], ...]
              Las posiciones son offsets de CARACTER sobre 'text'.
              Un span con ini == fin es una insercion.

W&I+LOCNESS (wi+locness/json/{A,B,C,N}.{train,dev}.json):
    mismo formato, con 'cefr' en lugar de 'l1'/'answer-s', y ediciones sin
    codigo de tipo (se cargan con tipo None).
"""

from __future__ import annotations

import json
import random
import tarfile
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path

BASE_URL = "https://www.cl.cam.ac.uk/research/nl/bea2019st/data"
DESCARGAS = {
    "fce": "fce_v2.1.bea19.tar.gz",
    "wi": "wi+locness_v2.1.bea19.tar.gz",
}

DIR_MODULO = Path(__file__).resolve().parent
DIR_DATASETS = DIR_MODULO / "datasets"


@dataclass
class Edicion:
    """Una correccion anotada por un experto sobre la redaccion original."""

    ini: int
    fin: int
    correccion: str
    tipo: str | None = None

    @property
    def es_insercion(self) -> bool:
        return self.ini == self.fin


@dataclass
class Redaccion:
    """Una redaccion del corpus con su verdad-terreno."""

    # Identificador UNICO de la redaccion. En el FCE cada examen contiene dos
    # tareas de escritura que comparten el mismo identificador de examen, asi
    # que aqui se le anade el numero de tarea: "TR1*0102*2000*01#q1". Sin esto
    # 526 redacciones espanolas se reducirian a 264 identificadores y cualquier
    # recuento por redaccion mezclaria dos textos distintos.
    id: str
    texto: str
    ediciones: list[Edicion]
    corpus: str
    split: str
    # Identificador del examen (compartido por las dos tareas) y numero de
    # tarea. `nota_global` es del examen; `nota_redaccion`, de la tarea.
    id_examen: str | None = None
    tarea: str | None = None
    l1: str | None = None
    cefr: str | None = None
    edad: str | None = None
    nota_redaccion: float | None = None
    nota_global: float | None = None
    n_anotadores: int = 1

    @property
    def n_caracteres(self) -> int:
        return len(self.texto)

    @property
    def n_palabras(self) -> int:
        return len(self.texto.split())

    def texto_corregido(self) -> str:
        """Aplica las ediciones de oro para reconstruir la version corregida."""
        trozos, cursor = [], 0
        for ed in sorted(self.ediciones, key=lambda e: (e.ini, e.fin)):
            if ed.ini < cursor:  # solapamiento: se ignora la edicion posterior
                continue
            trozos.append(self.texto[cursor : ed.ini])
            trozos.append(ed.correccion)
            cursor = ed.fin
        trozos.append(self.texto[cursor:])
        return "".join(trozos)

    def resumen(self) -> dict:
        d = asdict(self)
        d.pop("ediciones")
        d.pop("texto")
        d["n_ediciones"] = len(self.ediciones)
        d["n_caracteres"] = self.n_caracteres
        d["n_palabras"] = self.n_palabras
        return d


# --------------------------------------------------------------------------
# Descarga
# --------------------------------------------------------------------------

def descargar(corpus: str = "ambos", destino: Path = DIR_DATASETS,
              forzar: bool = False) -> list[Path]:
    """
    Descarga y descomprime los corpus en <modulo>/datasets/.

    Los ficheros vienen del servidor oficial del shared task BEA-2019 de la
    Universidad de Cambridge. La licencia del FCE permite uso no comercial de
    investigacion y docencia, pero NO su redistribucion: por eso se descargan
    aqui en lugar de versionarse en el repositorio (ver .gitignore).
    """
    destino.mkdir(parents=True, exist_ok=True)
    claves = list(DESCARGAS) if corpus == "ambos" else [corpus]
    bajados = []
    for clave in claves:
        nombre = DESCARGAS[clave]
        tgz = destino / nombre
        marca = destino / ("fce" if clave == "fce" else "wi+locness")
        if marca.exists() and not forzar:
            print(f"[corpus] {clave}: ya presente en {marca}")
            bajados.append(marca)
            continue
        print(f"[corpus] descargando {nombre} ...")
        urllib.request.urlretrieve(f"{BASE_URL}/{nombre}", tgz)
        with tarfile.open(tgz) as tf:
            tf.extractall(destino)
        print(f"[corpus] {clave}: {tgz.stat().st_size:,} bytes -> {marca}")
        bajados.append(marca)
    return bajados


def corpus_disponible(corpus: str = "fce", destino: Path = DIR_DATASETS) -> bool:
    marca = destino / ("fce" if corpus == "fce" else "wi+locness")
    return marca.exists()


# --------------------------------------------------------------------------
# Carga
# --------------------------------------------------------------------------

def _leer_jsonl(ruta: Path) -> list[dict]:
    with open(ruta, encoding="utf-8") as fh:
        return [json.loads(linea) for linea in fh if linea.strip()]


def _a_float(valor) -> float | None:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _ediciones_del_primer_anotador(anotadores: list) -> list[Edicion]:
    """
    Se toma el primer anotador, que es el criterio del shared task BEA-2019.
    En el FCE publico hay exactamente un anotador por redaccion.

    Ojo: en los borrados la correccion viene como null en el JSON; se normaliza
    a cadena vacia para que el texto corregido se pueda reconstruir.
    """
    if not anotadores:
        return []
    return [
        Edicion(
            ini=e[0],
            fin=e[1],
            correccion=e[2] if e[2] is not None else "",
            tipo=e[3] if len(e) > 3 else None,
        )
        for e in anotadores[0][1]
    ]


def cargar_fce(split: str = "test", destino: Path = DIR_DATASETS) -> list[Redaccion]:
    """Carga un split del FCE. split: train | dev | test | all."""
    splits = ["train", "dev", "test"] if split == "all" else [split]
    salida = []
    for sp in splits:
        ruta = destino / "fce" / "json" / f"fce.{sp}.json"
        if not ruta.exists():
            raise FileNotFoundError(
                f"No encuentro {ruta}. Ejecuta primero: python evaluacion.py --descargar"
            )
        for reg in _leer_jsonl(ruta):
            anotadores = reg.get("edits", [])
            tarea = str(reg.get("q") or "?")
            salida.append(
                Redaccion(
                    id=f"{reg['id']}#q{tarea}",
                    texto=reg["text"],
                    ediciones=_ediciones_del_primer_anotador(anotadores),
                    corpus="fce",
                    split=sp,
                    id_examen=reg["id"],
                    tarea=tarea,
                    l1=reg.get("l1"),
                    edad=reg.get("age"),
                    nota_redaccion=_a_float(reg.get("answer-s")),
                    nota_global=_a_float(reg.get("script-s")),
                    n_anotadores=len(anotadores),
                )
            )
    return salida


def cargar_wi(nivel: str = "B", split: str = "dev",
              destino: Path = DIR_DATASETS) -> list[Redaccion]:
    """Carga un nivel CEFR de W&I+LOCNESS. nivel: A | B | C | N."""
    ruta = destino / "wi+locness" / "json" / f"{nivel}.{split}.json"
    if not ruta.exists():
        raise FileNotFoundError(
            f"No encuentro {ruta}. Ejecuta primero: python evaluacion.py --descargar"
        )
    salida = []
    for reg in _leer_jsonl(ruta):
        salida.append(
            Redaccion(
                id=reg["id"],
                texto=reg["text"],
                ediciones=_ediciones_del_primer_anotador(reg.get("edits", [])),
                corpus=f"wi-{nivel}",
                split=split,
                cefr=reg.get("cefr"),
                n_anotadores=len(reg.get("edits", [])),
            )
        )
    return salida


# --------------------------------------------------------------------------
# Seleccion de la muestra
# --------------------------------------------------------------------------

def seleccionar(redacciones: list[Redaccion], n: int | None = None,
                l1: list[str] | None = None, semilla: int = 42,
                orden: str = "aleatorio") -> list[Redaccion]:
    """
    Filtra por lengua materna y devuelve n redacciones.

    orden='aleatorio' usa una semilla fija para que la muestra sea reproducible
    entre ejecuciones; orden='corpus' respeta el orden del fichero.
    """
    sel = list(redacciones)
    if l1:
        objetivo = {x.strip().lower() for x in l1}
        sel = [r for r in sel if (r.l1 or "").lower() in objetivo]
    if orden == "aleatorio":
        random.Random(semilla).shuffle(sel)
    if n is not None:
        sel = sel[:n]
    return sel


def perfil(redacciones: list[Redaccion]) -> dict:
    """Estadisticas descriptivas de una muestra, para la cabecera del informe."""
    if not redacciones:
        return {"n": 0}
    chars = sorted(r.n_caracteres for r in redacciones)
    pals = sorted(r.n_palabras for r in redacciones)
    eds = [len(r.ediciones) for r in redacciones]
    n_ins = sum(1 for r in redacciones for e in r.ediciones if e.es_insercion)
    notas = [r.nota_redaccion for r in redacciones if r.nota_redaccion is not None]

    def mediana(xs):
        m = len(xs) // 2
        return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2

    conteo_l1: dict[str, int] = {}
    for r in redacciones:
        if r.l1:
            conteo_l1[r.l1] = conteo_l1.get(r.l1, 0) + 1
    codigos: dict[str, int] = {}
    for r in redacciones:
        for e in r.ediciones:
            if e.tipo:
                codigos[e.tipo] = codigos.get(e.tipo, 0) + 1
    return {
        "n": len(redacciones),
        "corpus": sorted({r.corpus for r in redacciones}),
        "splits": sorted({r.split for r in redacciones}),
        "l1": dict(sorted(conteo_l1.items(), key=lambda kv: -kv[1])),
        "caracteres": {"min": chars[0], "mediana": mediana(chars), "max": chars[-1]},
        "palabras": {"min": pals[0], "mediana": mediana(pals), "max": pals[-1]},
        "ediciones_por_redaccion": {
            "total": sum(eds),
            "media": round(sum(eds) / len(eds), 2),
            "min": min(eds),
            "max": max(eds),
        },
        # Una insercion (ini == fin) es una palabra omitida por el alumno. El
        # esquema de salida de correction.txt devuelve cada error como la cadena
        # equivocada, y en una omision no hay cadena que devolver: por eso estas
        # ediciones fijan un techo a la exhaustividad que el sistema puede
        # alcanzar sin cambiar su contrato de salida.
        "inserciones": {
            "n": n_ins,
            "proporcion": round(n_ins / sum(eds), 4) if sum(eds) else None,
            "techo_de_exhaustividad": round(1 - n_ins / sum(eds), 4) if sum(eds) else None,
        },
        "nota_examinador": (
            {
                "n": len(notas),
                "min": min(notas),
                "media": round(sum(notas) / len(notas), 3),
                "max": max(notas),
            }
            if notas
            else None
        ),
        "codigos_de_error_distintos": len(codigos),
        "codigos_mas_frecuentes": dict(
            sorted(codigos.items(), key=lambda kv: -kv[1])[:15]
        ),
    }
