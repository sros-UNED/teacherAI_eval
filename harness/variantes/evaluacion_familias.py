#!/usr/bin/env python3
"""
evaluacion_familias.py -- Intervencion 1: decirle al modelo QUE buscar.

Motivacion
----------
El diagnostico de la tanda de referencia muestra que los fallos gramaticales no
estan repartidos, sino concentrados en dos familias:

    palabra equivocada (preposicion, verbo, adjetivo)   R = 0,43
    falta una palabra                                   R = 0,12

frente a lo morfologico, que va bien (tiempo verbal 0,72, flexion 1,00). Es
decir: el sistema detecta lo que PARECE mal y se le escapa lo que ESTA mal.
Y esos son justamente los errores por calco del espanol, los de la poblacion a
la que apunta TeacherAI.

`prompts/correction.txt` pide "analyze a provided text and identify errors" y a
continuacion solo nombra las tres categorias de SALIDA: nunca dice que clases de
error hay que BUSCAR. Esta variante anade esa lista.

Un solo factor
--------------
Lo unico que cambia respecto a la tanda de referencia es el texto del prompt de
correccion, al que se le anade `clausula_familias.txt`. Se mantienen identicos:

  - el modelo y la temperatura (los de config.py),
  - el orden de los mensajes y el modo JSON de llm/client.py,
  - la taxonomia de salida (tres tipos, sin puntuacion),
  - el esquema de respuesta,
  - la muestra (misma semilla, mismas redacciones).

Asi, cualquier diferencia en los resultados es atribuible a la clausula y a
nada mas. Las intervenciones siguientes (densidad esperada, omisiones
expresables, dos pasadas, temperatura) van en variantes separadas, a proposito.

Los ejemplos de la clausula son inventados, NO salen del corpus: si vinieran de
las redacciones evaluadas estariamos filtrando la verdad-terreno dentro del
prompt y la comparacion no valdria.

Uso
---
    # Referencia (lo que ya esta medido)
    python evaluacion/evaluacion.py --n 15 --l1 es,ca --split dev --etapas correccion

    # Misma muestra, diciendole que buscar
    python evaluacion/variantes/evaluacion_familias.py --n 15 --l1 es,ca --split dev --etapas correccion

    # Y despues, puntuar solo el ambito declarado
    python evaluacion/reevaluar.py resultados/<el_json>.json --sensibilidad
"""

from __future__ import annotations

import sys
from pathlib import Path

DIR_VARIANTES = Path(__file__).resolve().parent
DIR_MODULO = DIR_VARIANTES.parent
for ruta in (str(DIR_MODULO), str(DIR_VARIANTES)):
    if ruta not in sys.path:
        sys.path.insert(0, ruta)

import evaluacion as ev          # noqa: E402
from pipeline import Pipeline    # noqa: E402

CLAUSULA = (DIR_VARIANTES / "clausula_familias.txt").read_text(encoding="utf-8")


class PipelineFamilias(Pipeline):
    """Pipeline de produccion con la lista de familias anadida al prompt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._instalar_clausula()

    def _instalar_clausula(self) -> None:
        # teaching.tasks._run llama a load_prompt("correction") por nombre de
        # modulo, asi que sustituirlo aqui alcanza a la etapa de correccion y
        # deja intactas las demas.
        from teaching import tasks  # noqa: E402

        original = tasks.load_prompt
        clausula = CLAUSULA.strip()
        self._longitudes = {}

        def load_prompt_con_familias(name: str) -> str:
            base = original(name)
            if name != "correction":
                return base
            ampliado = base.rstrip() + "\n\n" + clausula + "\n"
            self._longitudes = {"base": len(base), "ampliado": len(ampliado)}
            return ampliado

        tasks.load_prompt = load_prompt_con_familias

    def info(self) -> dict:
        datos = super().info()
        datos.update({
            "variante": "familias",
            "intervencion": "lista explicita de familias de error anadida al "
                            "prompt de correccion",
            "factor_unico": "solo cambia el texto del prompt de correccion",
            "clausula": "variantes/clausula_familias.txt",
            "longitudes_prompt": self._longitudes,
        })
        return datos


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ev.Pipeline = PipelineFamilias
    if "--salida" not in argv:
        from datetime import datetime
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        argv += ["--salida", str(DIR_MODULO / "resultados" / f"familias_{marca}.json")]
    print("[familias] intervencion 1: se anade al prompt de correccion la lista "
          "de familias de error a buscar")
    return ev.main(argv)


if __name__ == "__main__":
    sys.exit(main())
