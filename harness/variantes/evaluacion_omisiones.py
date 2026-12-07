#!/usr/bin/env python3
"""
evaluacion_omisiones.py -- Intervencion 2: hacer expresables las omisiones.

El problema
-----------
El 16% de las ediciones de oro dentro del ambito declarado son OMISIONES: falta
una preposicion, un articulo, un pronombre sujeto, un verbo. El contrato de
salida pide que el campo `error` contenga "the incorrect text", y en una omision
no hay texto incorrecto que copiar: hay un hueco. Resultado medido: exhaustividad
0,118 en la linea base y 0,176 con la lista de familias, frente a 0,857 en
ortografia.

Por eso las omisiones fijan el techo de exhaustividad en 0,831: no son un fallo
del modelo, son un limite del formulario.

La intervencion
---------------
No cambia el esquema ni anade campos. Cambia la CONVENCION: para una omision, el
campo `error` debe contener el fragmento que rodea al hueco, citado literalmente,
y `correction` ese mismo fragmento con la palabra puesta. Asi la omision se puede
expresar dentro de los tres campos que ya existen.

    alumno:      "I am waiting my friend at the station"
    error:       "waiting my friend"
    correction:  "waiting for my friend"

Ademas de subir la exhaustividad, esto resuelve un problema de producto: con esa
convencion la interfaz puede subrayar el hueco, cosa que hoy no puede hacer
porque `components/correction/HighlightedText.tsx` busca el fragmento por
subcadena y no encuentra nada que buscar.

Requisito en la metrica
-----------------------
El emparejador original aceptaba una omision solo si el fragmento senalado
EMPEZABA a menos de `--tolerancia` caracteres del hueco. Con esta convencion el
hueco cae en MEDIO del fragmento, asi que `metricas.emparejar` se corrigio para
aceptar por contencion: el punto de insercion dentro del span senalado. Sin esa
correccion, la intervencion pareceria fracasar aunque funcionase.

Como la correccion afecta al criterio, la linea base hay que volver a puntuarla
con el mismo criterio para que la comparacion valga. Los informes nuevos guardan
los spans detectados, de modo que a partir de ahora recalcular es gratis.

Un solo factor
--------------
Respecto a la linea base cambia unicamente el texto del prompt de correccion, al
que se anade `clausula_omisiones.txt`. NO lleva la lista de familias de la
intervencion 1: se prueban por separado a proposito.

Uso
---
    python evaluacion/variantes/evaluacion_omisiones.py \\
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

CLAUSULA = (DIR_VARIANTES / "clausula_omisiones.txt").read_text(encoding="utf-8")
MARCA_EJEMPLO = "Here is an example of the input:"


class PipelineOmisiones(Pipeline):
    """Pipeline de produccion con la convencion de omisiones anadida al prompt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._insercion = {}
        self._instalar_clausula()

    def _instalar_clausula(self) -> None:
        from teaching import tasks  # noqa: E402

        original = tasks.load_prompt
        clausula = CLAUSULA.strip()
        registro = self._insercion

        def load_prompt_con_omisiones(name: str) -> str:
            base = original(name)
            if name != "correction":
                return base
            # Se inserta antes del ejemplo de salida: es donde el prompt explica
            # la tarea, y la interveccion 1 dejo la duda de si colocarlo al final
            # le restaba peso.
            pos = base.find(MARCA_EJEMPLO)
            if pos == -1:
                raise RuntimeError(
                    f"No encuentro '{MARCA_EJEMPLO}' en prompts/correction.txt: "
                    "el prompt ha cambiado y esta variante ya no inserta donde cree."
                )
            ampliado = base[:pos] + clausula + "\n\n    " + base[pos:]
            registro.update({
                "posicion_insercion": pos,
                "longitud_base": len(base),
                "longitud_ampliado": len(ampliado),
            })
            return ampliado

        tasks.load_prompt = load_prompt_con_omisiones

    def info(self) -> dict:
        datos = super().info()
        datos.update({
            "variante": "omisiones",
            "intervencion": "convencion para expresar omisiones citando el "
                            "fragmento que rodea al hueco",
            "factor_unico": "solo cambia el texto del prompt de correccion; "
                            "NO incluye la lista de familias",
            "clausula": "variantes/clausula_omisiones.txt",
            "insercion": self._insercion,
            "nota_metrica": "requiere el criterio de contencion en "
                            "metricas.emparejar (ya aplicado)",
        })
        return datos


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ev.Pipeline = PipelineOmisiones
    if "--salida" not in argv:
        from datetime import datetime
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        argv += ["--salida",
                 str(DIR_MODULO / "resultados" / f"omisiones_{marca}.json")]
    print("[omisiones] intervencion 2: convencion para expresar omisiones "
          "citando el fragmento que rodea al hueco")
    return ev.main(argv)


if __name__ == "__main__":
    sys.exit(main())
