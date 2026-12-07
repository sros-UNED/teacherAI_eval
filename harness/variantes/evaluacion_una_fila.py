#!/usr/bin/env python3
"""
evaluacion_una_fila.py -- Intervencion A5: un error por fila.

Por que existe
--------------
La intervencion 1 (`evaluacion_familias.py`) anadio la lista de familias de
error AL FINAL del prompt de correccion, detras del ejemplo de salida, en un
texto que ya tenia 3.386 caracteres. El resultado fue nulo: +1 acierto de 215,
con 17 aciertos ganados y 16 perdidos.

Ese resultado admite dos lecturas incompatibles:

  (a) la clausula no tuvo peso por ir al final, detras de un ejemplo largo;
  (b) el limite del sistema no es saber que buscar.

No se puede afirmar (b) sin descartar (a). Esta variante descarta (a): coloca
exactamente la misma clausula ANTES del ejemplo de salida, que es donde el
prompt explica la tarea, en lugar de despues.

Un solo factor
--------------
Respecto a la intervencion 1 cambia unicamente el punto de insercion. Mismo
texto de clausula, mismo modelo, misma temperatura, misma taxonomia, misma
muestra. Si tampoco mueve nada, el resultado nulo es solido.

Uso
---
    python evaluacion/variantes/evaluacion_familias_antes.py \\
        --n 15 --l1 es,ca --split dev --etapas correccion
    python evaluacion/reevaluar.py resultados/<el_json>.json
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

CLAUSULA = (DIR_VARIANTES / "clausula_una_fila.txt").read_text(encoding="utf-8")

# El prompt de produccion introduce su ejemplo con esta frase. La clausula se
# inserta justo antes, de modo que la tarea quede explicada por completo antes
# de mostrar el formato de salida.
MARCA_EJEMPLO = "Here is an example of the input:"


class PipelineUnaFila(Pipeline):
    """La clausula de un error por fila, insertada antes del ejemplo de salida."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._insercion = {}
        self._instalar_clausula()

    def _instalar_clausula(self) -> None:
        from teaching import tasks  # noqa: E402

        original = tasks.load_prompt
        clausula = CLAUSULA.strip()
        registro = self._insercion

        def load_prompt_con_una_fila(name: str) -> str:
            base = original(name)
            if name != "correction":
                return base
            pos = base.find(MARCA_EJEMPLO)
            if pos == -1:
                # Si el prompt cambia y la marca desaparece, es preferible
                # fallar de forma ruidosa a medir en silencio otra cosa.
                raise RuntimeError(
                    f"No encuentro '{MARCA_EJEMPLO}' en prompts/correction.txt: "
                    "el prompt ha cambiado y esta variante ya no inserta donde cree."
                )
            ampliado = base[:pos] + clausula + "\n\n    " + base[pos:]
            registro.update({
                "posicion_insercion": pos,
                "longitud_base": len(base),
                "longitud_ampliado": len(ampliado),
                "caracteres_despues_de_la_clausula": len(base) - pos,
            })
            return ampliado

        tasks.load_prompt = load_prompt_con_una_fila

    def info(self) -> dict:
        datos = super().info()
        datos.update({
            "variante": "una_fila",
            "intervencion": "se exige una fila por error y que el campo error "
                            "contenga el fragmento mas corto posible, en lugar "
                            "de reescribir la oracion entera",
            "factor_unico": "no se nombra ninguna familia de error ni se cambia "
                            "que es expresable: solo la granularidad de la fila",
            "clausula": "variantes/clausula_una_fila.txt",
            "insercion": self._insercion,
        })
        return datos


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ev.Pipeline = PipelineUnaFila
    if "--salida" not in argv:
        from datetime import datetime
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        argv += ["--salida",
                 str(DIR_MODULO / "resultados" / f"una_fila_{marca}.json")]
    print("[una-fila] intervencion A5: un error por fila, fragmento minimo, "
          "sin reescribir la oracion")
    return ev.main(argv)


if __name__ == "__main__":
    sys.exit(main())
