#!/usr/bin/env python3
"""
evaluacion_v2.py -- La misma evaluacion, con un contrato de salida distinto.

Que cambia respecto a la version de produccion
----------------------------------------------
Exactamente dos cosas, y ninguna es el modelo:

1. **El esquema se impone, no se pide.** La llamada a la API lleva
   `response_format` de tipo `json_schema` con `strict: true`
   (`esquema_correccion_v2.json`). El modelo no puede devolver nada que no
   encaje en el esquema, asi que la validez del JSON deja de ser una metrica:
   es una garantia del decodificador. En la version de produccion el contrato
   es solo un ejemplo en prosa dentro del prompt, es decir una peticion
   educada.

2. **Se exige cita literal.** Al prompt de produccion se le anade la clausula
   de `clausula_literal.txt`, que obliga a que el campo `error` sea un
   fragmento copiado tal cual del texto del alumno. Ataca el ~10% de errores
   declarados que no se pueden localizar porque el modelo los parafrasea, y de
   paso el subrayado de la interfaz, que hoy los busca por subcadena en
   `components/correction/HighlightedText.tsx`.

Lo que NO cambia, deliberadamente, para que la diferencia sea atribuible:
  - El modelo (`gpt-4o-2024-08-06`, leido del propio backend).
  - La temperatura (la del backend, 0.8, salvo que se pase --temperatura).
  - La taxonomia: siguen siendo tres tipos, sin puntuacion.
  - El prompt base: se lee de `backend/prompts/correction.txt` y solo se le
    anade la clausula, en lugar de reescribirlo.
  - El orden de los mensajes: produccion envia el del usuario primero y el de
    sistema despues, cosa poco habitual; aqui se respeta igual.

No modifica ningun fichero del repositorio: extiende `Pipeline` por herencia y
reutiliza toda la orquestacion de `evaluacion.py`.

Uso
---
    # Linea base (contrato de produccion)
    python evaluacion/evaluacion.py     --n 15 --l1 es,ca --split dev --etapas correccion

    # Misma muestra, contrato v2
    python evaluacion/variantes/evaluacion_v2.py --n 15 --l1 es,ca --split dev --etapas correccion

Acepta los mismos parametros que evaluacion.py, mas --temperatura.
Con la misma --semilla (42 por defecto) la muestra es identica, asi que la
comparacion es directa.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

DIR_VARIANTES = Path(__file__).resolve().parent
DIR_MODULO = DIR_VARIANTES.parent
for ruta in (str(DIR_MODULO), str(DIR_VARIANTES)):
    if ruta not in sys.path:
        sys.path.insert(0, ruta)

import evaluacion as ev          # noqa: E402
from pipeline import Pipeline, DIR_BACKEND  # noqa: E402

ESQUEMA = json.loads((DIR_VARIANTES / "esquema_correccion_v2.json").read_text(encoding="utf-8"))
CLAUSULA = (DIR_VARIANTES / "clausula_literal.txt").read_text(encoding="utf-8")

# Fragmento distintivo de backend/prompts/correction.txt, para reconocer que la
# llamada en curso es la de correccion y no la de ejercicios o evaluacion.
MARCA_CORRECCION = "identify errors on text"


class _Respuesta:
    """Imita models.ollama_api.Answer (atributos .answer y .elapse)."""

    def __init__(self, answer: str, elapse: float):
        self.answer = answer
        self.elapse = elapse


class PipelineV2(Pipeline):
    """Pipeline de produccion con el contrato de salida de la variante v2."""

    def __init__(self, *args, temperatura: float | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.temperatura = temperatura
        self._prompt_v2 = None
        self._llamadas_con_esquema = 0
        if not self.dry_run:
            self._instalar_contrato_v2()

    def _instalar_contrato_v2(self) -> None:
        import models.chat_gpt_api as api_gpt
        from openai import OpenAI

        cliente = OpenAI()
        modelo = api_gpt.model
        temp = self.temperatura
        if temp is None:
            # Misma temperatura que produccion, para no confundir el efecto
            # del contrato con el del muestreo.
            import re
            fuente = Path(api_gpt.__file__).read_text(encoding="utf-8")
            m = re.search(r"temperature\s*=\s*([0-9.]+)", fuente)
            temp = float(m.group(1)) if m else 0.8
        self.temperatura = temp

        base = (DIR_BACKEND / "prompts" / "correction.txt").read_text(encoding="utf-8")
        self._prompt_v2 = base.rstrip() + "\n\n" + CLAUSULA.strip() + "\n"
        prompt_v2 = self._prompt_v2
        run_original = api_gpt.run
        contador = {"n": 0}

        def run_v2(user_prompt, sys_prompt):
            # Solo la etapa de correccion usa el esquema; las demas siguen por
            # el camino de produccion, porque el esquema es el de correccion.
            if MARCA_CORRECCION not in (sys_prompt or "").lower():
                return run_original(user_prompt, sys_prompt)
            t0 = time.time()
            resp = cliente.chat.completions.create(
                model=modelo,
                messages=[
                    {"role": "user", "content": user_prompt},
                    {"role": "system", "content": prompt_v2},
                ],
                temperature=temp,
                response_format={"type": "json_schema", "json_schema": ESQUEMA},
            )
            contador["n"] += 1
            return _Respuesta(resp.choices[0].message.content, round(time.time() - t0))

        api_gpt.run = run_v2
        self._contador = contador

    def info(self) -> dict:
        datos = super().info()
        datos.update({
            "variante": "v2",
            "cambios": [
                "response_format json_schema strict sobre la etapa de correccion",
                "clausula de cita literal anadida al prompt de produccion",
            ],
            "taxonomia": "tres tipos (sin puntuacion), igual que produccion",
            "temperatura_usada": self.temperatura,
            "esquema": ESQUEMA["name"],
            "llamadas_con_esquema": getattr(self, "_contador", {}).get("n"),
            "longitud_prompt_v2": len(self._prompt_v2 or ""),
        })
        return datos


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    # --temperatura no existe en el parser de evaluacion.py; se extrae aqui.
    temperatura = None
    if "--temperatura" in argv:
        i = argv.index("--temperatura")
        temperatura = float(argv[i + 1])
        del argv[i : i + 2]

    # Se sustituye la clase que evaluacion.main() instancia, sin tocar su codigo.
    class _PipelineV2ConTemp(PipelineV2):
        def __init__(self, *a, **kw):
            super().__init__(*a, temperatura=temperatura, **kw)

    ev.Pipeline = _PipelineV2ConTemp

    if "--salida" not in argv:
        from datetime import datetime
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        argv += ["--salida", str(DIR_MODULO / "resultados" / f"v2_{marca}.json")]

    print("[v2] contrato: esquema JSON estricto + cita literal | "
          "taxonomia de tres tipos, sin puntuacion")
    return ev.main(argv)


if __name__ == "__main__":
    sys.exit(main())
