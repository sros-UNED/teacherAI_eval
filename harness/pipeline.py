"""
Adaptador al backend existente. No modifica ni una linea del codigo de TeacherAI:
lo importa y lo invoca.

Escrito contra la arquitectura posterior al refactor del 15 de octubre de 2026:
`hello.py` -> `app.create_app()` -> blueprints de `api/`, logica en
`teaching/tasks.py` y llamada al modelo en `llm/client.py`.

Como se invoca el pipeline
--------------------------
Se levanta la aplicacion Flask en el propio proceso y se usa su cliente de
pruebas para hacer POST a los endpoints reales (/api/correction,
/api/exercises, /api/exercise_correction, /api/evaluation), con un JWT valido
en la cabecera, porque desde el refactor todas las rutas de IA llevan
`@token_required`.

Ventaja sobre llamar a las tareas por separado: se ejercita exactamente el
mismo camino de codigo que usa el frontend -- autenticacion, ensamblado de
prompts de `teaching.tasks.load_prompt`, modo JSON de `llm.client` y el
reintento que hace ante un JSON invalido -- sin arrancar un servidor y sin
tocar el navegador.

Donde se mide la validez del JSON
---------------------------------
Desde el refactor, `api/ai_routes._answer` serializa el resultado en el
servidor (`json.dumps`), asi que lo que sale por HTTP es siempre JSON valido y
medirlo ahi no dice nada. La pregunta real vive dentro de `llm/client.py`: si
la respuesta CRUDA del modelo se pudo interpretar a la primera, si hubo que
recortarla hasta las llaves, y si salto el reintento. Este modulo envuelve
`llm.client.complete_text` para registrarlo, sin alterar su comportamiento.

Aislamiento
-----------
- `DATABASE_URL` se apunta a una base de datos de trabajo dentro del modulo
  antes de importar el backend, para no escribir en `backend/instance/teacher_ai.db`.
- El usuario del arnes se da de alta en esa base de datos de trabajo, no en la real.
- En modo --dry-run se sustituye SOLO la llamada al proveedor del modelo
  (`llm.client.complete_json`). Todo lo demas -- rutas, autenticacion, prompts,
  parseo -- se ejecuta de verdad.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

DIR_MODULO = Path(__file__).resolve().parent
DIR_REPO = DIR_MODULO.parent
DIR_BACKEND = DIR_REPO / "backend"

# Nombre aceptado en --modelo -> valor de LLM_PROVIDER en config.py.
# Desde el refactor los tres proveedores comparten cliente, asi que elegir
# modelo es fijar una variable de entorno antes de importar config.
MODELOS = {
    "chat_gpt": "openai",
    "openai": "openai",
    "llama3": "ollama",
    "ollama": "ollama",
    "together": "together",
    "vllm": "vllm",
}

ETAPAS = ["correccion", "ejercicios", "correccion_ejercicios", "evaluacion"]

# Credenciales del usuario que el arnes da de alta en su base de datos de
# trabajo para poder autenticarse contra las rutas protegidas.
USUARIO_ARNES = {
    "email": "arnes-evaluacion@local.invalid",
    "password": "evaluacion-local-1234",
    "username": "Arnes de evaluacion",
    "role": "student",
}

# Registro de lo que devuelve el modelo en crudo, rellenado por la envoltura de
# llm.client.complete_text. Cada entrada: {directo, recuperable, caracteres}.
REGISTRO_LLM: list[dict] = []

# `llm.client.complete_json` autentico, guardado la primera vez que se levanta
# un Pipeline. Permite deshacer el doble del dry-run cuando en el mismo proceso
# se hace despues una ejecucion real.
_COMPLETE_JSON_REAL = None


@dataclass
class Respuesta:
    """Resultado de una llamada a una etapa del pipeline."""

    etapa: str
    ok: bool
    segundos: float
    crudo: str | None = None
    datos: dict | list | None = None
    estado_json: str = "no_aplica"   # valido | recuperado | invalido | no_aplica
    error: str | None = None
    caracteres_entrada: int = 0
    caracteres_salida: int = 0
    llamadas_al_modelo: int = 0
    estado_json_crudo: str = "no_instrumentado"
    reintento: bool = False

    def resumen(self) -> dict:
        return {
            "etapa": self.etapa,
            "ok": self.ok,
            "segundos": round(self.segundos, 3),
            # Lo que sale por HTTP: desde el refactor el servidor reserializa,
            # asi que esto es siempre 'valido' y no mide nada del modelo.
            "estado_json": self.estado_json,
            # Lo que devolvio el modelo en crudo, dentro de llm/client.py.
            "estado_json_crudo": self.estado_json_crudo,
            "reintento_del_cliente": self.reintento,
            "llamadas_al_modelo": self.llamadas_al_modelo,
            "error": self.error,
            "caracteres_entrada": self.caracteres_entrada,
            "caracteres_salida": self.caracteres_salida,
            "tokens_aprox": round((self.caracteres_entrada + self.caracteres_salida) / 4),
        }


# --------------------------------------------------------------------------
# Parseo tolerante de la salida del modelo
# --------------------------------------------------------------------------

_VALLA = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)


def parsear_json(crudo: str) -> tuple[object | None, str]:
    """
    Intenta interpretar la salida del modelo como JSON.

    Devuelve (objeto, estado) con estado:
      valido     -- json.loads directo sobre la cadena tal cual llego
      recuperado -- hubo que limpiar vallas markdown o recortar hasta las llaves
      invalido   -- no se pudo interpretar

    La distincion importa: 'valido' es la tasa que mide si el contrato JSON del
    prompt se respeta de verdad, y 'recuperado' mide cuanto trabajo de rescate
    hace falta en produccion.
    """
    if crudo is None:
        return None, "invalido"
    try:
        return json.loads(crudo), "valido"
    except (ValueError, TypeError):
        pass

    candidatos = []
    m = _VALLA.search(crudo)
    if m:
        candidatos.append(m.group(1))
    for apertura, cierre in (("{", "}"), ("[", "]")):
        i, j = crudo.find(apertura), crudo.rfind(cierre)
        if i != -1 and j > i:
            candidatos.append(crudo[i : j + 1])
    for cand in candidatos:
        try:
            return json.loads(cand), "recuperado"
        except (ValueError, TypeError):
            continue
    return None, "invalido"


# --------------------------------------------------------------------------
# Sustituto del modelo para --dry-run
# --------------------------------------------------------------------------

class _ContextoSimulado:
    """Guarda la redaccion en curso para que el sustituto pueda simular."""

    redaccion = None
    tasa_deteccion = 0.7   # fraccion de errores de oro que el simulador 'detecta'
    tasa_espuria = 0.2     # errores inventados, sobre los detectados


CTX = _ContextoSimulado()


def _simular(system_prompt: str, user_prompt: str, temperature=None) -> dict:
    """
    Sustituto de `llm.client.complete_json` para el modo --dry-run.

    Acepta `temperature` porque desde la temperatura por tarea el cliente real
    la recibe siempre; el doble la ignora, pero debe admitirla en la firma.

    Devuelve un dict sintetico coherente con el esquema que pide cada prompt.
    Identifica la etapa por el contenido del prompt de sistema, que es el
    contenido real de backend/prompts/*.txt cargado por teaching.tasks.
    """
    sp = (system_prompt or "").lower()
    red = CTX.redaccion

    if "identify errors on text" in sp or "identify inaccuracies" in sp:
        errores = []
        if red is not None:
            n = int(len(red.ediciones) * CTX.tasa_deteccion)
            for ed in red.ediciones[:n]:
                errores.append(
                    {
                        "error": red.texto[ed.ini : ed.fin] or "(insercion)",
                        "type": "grammatical",
                        "correction": ed.correccion,
                        "description": "SIMULADO",
                    }
                )
            for k in range(int(n * CTX.tasa_espuria)):
                errores.append(
                    {
                        "error": f"__espurio_{k}__",
                        "type": "orthographic",
                        "correction": "x",
                        "description": "SIMULADO espurio",
                    }
                )
        cuenta = {"grammatical": 0, "orthographic": 0, "connectors": 0}
        for e in errores:
            cuenta[e["type"]] = cuenta.get(e["type"], 0) + 1
        payload = {
            "corrected_text": red.texto_corregido() if red is not None else "",
            "first_evaluation": "SIMULADO",
            "answer": "SIMULADO",
            "evaluation": "SIMULADO",
            "level": "B2",
            "level_explanation": "SIMULADO",
            "errors_count": cuenta,
            "errors": errores,
        }
    elif "targeted english exercises" in sp or "create 3 targeted" in sp:
        tareas = []
        base = []
        if red is not None:
            base = [(red.texto[e.ini : e.fin], e.correccion) for e in red.ediciones[:3]]
        for i, (mal, bien) in enumerate(base or [("in", "on")]):
            tareas.append(
                {
                    "instructions": "SIMULADO: corrige la frase",
                    "skill": "grammar",
                    "type": "fillBlank",
                    "exercises": [
                        {
                            "exercise": f"SIMULADO ___ ({mal})",
                            "solution": bien,
                            "hint": "SIMULADO",
                        }
                    ],
                }
            )
        payload = {"tasks": tareas}
    elif "definitive_correction" in sp or "correct next exercises" in sp:
        try:
            entrada = json.loads(user_prompt[: user_prompt.rfind("]") + 1])
        except Exception:
            entrada = []
        correcciones = []
        n_ok = 0
        for item in entrada if isinstance(entrada, list) else []:
            igual = str(item.get("student_answer", "")).strip().lower() == str(
                item.get("correct_answer", "")
            ).strip().lower()
            n_ok += int(igual)
            correcciones.append(
                {
                    "definitive_correction": "correct" if igual else "incorrect",
                    "correction": "SIMULADO",
                    "feedback": "SIMULADO",
                }
            )
        total = max(len(correcciones), 1)
        pct = round(100 * n_ok / total)
        payload = {
            "corrections": correcciones,
            "feedback_summary": "SIMULADO",
            "correction_summary": "SIMULADO",
            "evaluation": "SIMULADO",
            "correct_answers": pct,
            "continue_practice": pct < 75,
        }
    elif "assign a score from 0 to 10" in sp or "evaluate the student new redaction" in sp:
        nota = 5.0
        if red is not None and red.nota_redaccion is not None:
            # Se ancla en la nota del examinador con un sesgo fijo, para que la
            # correlacion simulada no sea ni perfecta ni nula.
            nota = min(10.0, round(red.nota_redaccion * 1.7 + 0.5, 1))
        payload = {
            "correction_summary": "SIMULADO",
            "evaluation": "SIMULADO",
            "score": nota,
        }
    else:
        payload = {"SIMULADO": True}

    return payload


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

class Pipeline:
    """
    Envoltura sobre la app Flask de TeacherAI.

    Uso:
        p = Pipeline(modelo="chat_gpt", dry_run=False)
        r = p.correccion(texto)
    """

    def __init__(self, modelo: str = "chat_gpt", dry_run: bool = False,
                 tasa_deteccion: float = 0.7, tasa_espuria: float = 0.2):
        if modelo not in MODELOS:
            raise ValueError(f"modelo no reconocido: {modelo}. Opciones: {list(MODELOS)}")
        self.modelo = modelo
        self.dry_run = dry_run
        CTX.tasa_deteccion = tasa_deteccion
        CTX.tasa_espuria = tasa_espuria

        # Aislar la base de datos ANTES de importar el backend.
        trabajo = DIR_MODULO / ".cache"
        trabajo.mkdir(exist_ok=True)
        os.environ.setdefault("DATABASE_URL", f"sqlite:///{trabajo / 'evaluacion.db'}")
        os.environ.setdefault("JWT_SECRET_KEY", "clave-solo-para-evaluacion-local")

        # hello.py llama a load_dotenv() sin ruta, que busca desde el directorio
        # de trabajo hacia arriba: si se lanza esto desde otro sitio, no
        # encuentra el .env del repositorio. Se cargan aqui explicitamente, sin
        # sobreescribir lo que ya venga exportado en el entorno.
        self._env_cargados = []
        for ruta_env in (DIR_REPO / ".env", DIR_BACKEND / ".env"):
            try:
                if not ruta_env.exists():
                    continue
                from dotenv import load_dotenv
                load_dotenv(ruta_env, override=False)
                self._env_cargados.append(str(ruta_env))
            except (OSError, ImportError) as exc:
                # Entornos con permisos restringidos pueden impedir hasta el
                # stat del fichero; no es motivo para abortar.
                self._env_cargados.append(f"{ruta_env} (no leido: {type(exc).__name__})")

        # El proveedor se elige por variable de entorno, que config.py lee al
        # importarse: por eso hay que fijarla ANTES de importar el backend.
        proveedor = MODELOS[modelo]
        os.environ["LLM_PROVIDER"] = proveedor

        # La credencial solo hace falta de verdad en modo real y con proveedor
        # remoto; el cliente de llm/client.py se crea de forma diferida.
        clave = os.environ.get("OPENAI_API_KEY") or os.environ.get("LLM_API_KEY")
        if dry_run:
            os.environ.setdefault("OPENAI_API_KEY", "sin-clave-modo-dry-run")
        elif not clave and proveedor in ("openai", "together"):
            raise RuntimeError(
                f"No hay credencial en el entorno y el proveedor '{proveedor}' la "
                "necesita.\n"
                "  - Para una prueba sin coste:  python evaluacion.py --dry-run\n"
                "  - Para una evaluacion real:   export OPENAI_API_KEY=...  "
                "(o definela en el .env del repositorio)"
            )

        if str(DIR_BACKEND) not in sys.path:
            sys.path.insert(0, str(DIR_BACKEND))

        import config  # noqa: E402
        import hello   # noqa: E402  (ejecuta create_app() y deja la app en hello.app)

        self._config = config
        self._hello = hello
        self._cliente = hello.app.test_client()
        self._token = self._autenticar()

        REGISTRO_LLM.clear()
        # El modo se aplica SIEMPRE en las dos direcciones, no solo al activar
        # el dry-run. Si solo se instala el doble, una ejecucion real posterior
        # en el mismo proceso (una bateria de pruebas, un cuaderno) seguiria
        # usandolo y daria cero llamadas al proveedor sin decirlo.
        import llm.client as cliente_llm      # noqa: E402
        from teaching import tasks            # noqa: E402

        global _COMPLETE_JSON_REAL
        if _COMPLETE_JSON_REAL is None:
            _COMPLETE_JSON_REAL = cliente_llm.complete_json

        if dry_run:
            # Se sustituye la unica funcion que llama al proveedor. Las tareas de
            # teaching/tasks.py la importaron por nombre, asi que hay que
            # sustituirla tambien alli.
            cliente_llm.complete_json = _simular
            tasks.complete_json = _simular
            self._nota_modelo = "SIMULADO (--dry-run): no se ha llamado a ningun proveedor"
        else:
            cliente_llm.complete_json = _COMPLETE_JSON_REAL
            tasks.complete_json = _COMPLETE_JSON_REAL
            self._instrumentar_cliente()
            self._nota_modelo = (
                f"real: proveedor={config.LLM_PROVIDER} modelo={config.LLM_MODEL} "
                f"temperatura={config.LLM_TEMPERATURE}"
            )

    def _autenticar(self) -> str | None:
        """
        Da de alta (si hace falta) e inicia sesion con el usuario del arnes.

        Desde el refactor todas las rutas de IA llevan @token_required, asi que
        sin token devuelven 401. El alta ocurre en la base de datos de trabajo
        del modulo, no en la real.
        """
        self._cliente.post("/api/auth/register", json=USUARIO_ARNES)  # idempotente
        resp = self._cliente.post("/api/auth/login", json={
            "email": USUARIO_ARNES["email"],
            "password": USUARIO_ARNES["password"],
        })
        if resp.status_code != 200:
            raise RuntimeError(
                "No se ha podido autenticar contra el backend "
                f"(HTTP {resp.status_code}: {resp.get_data(as_text=True)[:200]}). "
                "Las rutas de IA exigen JWT desde el refactor del 15/10/2026."
            )
        return (resp.get_json() or {}).get("token")

    def _instrumentar_cliente(self) -> None:
        """
        Envuelve llm.client.complete_text para registrar si la respuesta CRUDA
        del modelo era interpretable a la primera.

        No altera el comportamiento: delega siempre en la funcion original. Hace
        falta porque api/ai_routes._answer serializa el resultado en el servidor,
        de modo que por HTTP siempre sale JSON valido y la tasa medida ahi seria
        siempre 1,0.
        """
        import llm.client as cliente_llm  # noqa: E402

        original = cliente_llm.complete_text

        # La firma se deja abierta a proposito (*args, **kwargs). El envoltorio
        # solo observa; cualquier parametro que el backend anada en el futuro
        # debe atravesarlo intacto. Fijar la firma costo una tanda de 526
        # llamadas el 16/10/2026: al anadir `temperature` al cliente, las 526
        # fallaron con TypeError.
        def complete_text_instrumentado(system_prompt, user_prompt,
                                        json_mode=False, *args, **kwargs):
            crudo = original(system_prompt, user_prompt,
                             json_mode=json_mode, *args, **kwargs)
            _, estado = parsear_json(crudo)
            REGISTRO_LLM.append({
                "estado_json_crudo": estado,
                "json_mode": json_mode,
                "temperatura": kwargs.get("temperature"),
                "caracteres": len(crudo or ""),
            })
            return crudo

        cliente_llm.complete_text = complete_text_instrumentado
        self._cliente_original = original

    # ---- utilidades internas -------------------------------------------

    def _post(self, etapa: str, ruta: str, cuerpo: dict) -> Respuesta:
        entrada = json.dumps(cuerpo, ensure_ascii=False)
        cabeceras = {"Authorization": f"Bearer {self._token}"} if self._token else {}
        marca = len(REGISTRO_LLM)
        t0 = time.perf_counter()
        try:
            resp = self._cliente.post(ruta, json=cuerpo, headers=cabeceras)
            seg = time.perf_counter() - t0
            if resp.status_code != 200:
                return Respuesta(etapa, False, seg,
                                 error=f"HTTP {resp.status_code}: "
                                       f"{resp.get_data(as_text=True)[:160]}",
                                 caracteres_entrada=len(entrada))
            crudo = (resp.get_json() or {}).get("answer")
            datos, estado = parsear_json(crudo)
            # Lo que el modelo devolvio en crudo, antes de que el servidor lo
            # reserializara. Puede haber mas de una entrada si salto el reintento.
            del_modelo = REGISTRO_LLM[marca:]
            return Respuesta(
                etapa=etapa,
                ok=datos is not None,
                segundos=seg,
                crudo=crudo,
                datos=datos,
                estado_json=estado,
                error=None if datos is not None else "salida no interpretable como JSON",
                caracteres_entrada=len(entrada),
                caracteres_salida=len(crudo or ""),
                llamadas_al_modelo=len(del_modelo),
                estado_json_crudo=(del_modelo[0]["estado_json_crudo"]
                                   if del_modelo else "no_instrumentado"),
                reintento=len(del_modelo) > 1,
            )
        except Exception as exc:  # fallo de red, credencial ausente, etc.
            return Respuesta(etapa, False, time.perf_counter() - t0,
                             error=f"{type(exc).__name__}: {exc}",
                             caracteres_entrada=len(entrada))

    # ---- etapas del bucle ----------------------------------------------

    def correccion(self, texto: str) -> Respuesta:
        """Etapa 3 del bucle: corregir la redaccion del alumno."""
        return self._post("correccion", "/api/correction",
                          {"user_prompt": texto, "sys_prompt": ""})

    def ejercicios(self, texto: str, texto_corregido: str,
                   conteo_errores: dict) -> Respuesta:
        """Etapa 4: generar ejercicios dirigidos a los errores detectados."""
        return self._post("ejercicios", "/api/exercises",
                          {"original_text": texto,
                           "corrected_text": texto_corregido,
                           "errors_count": conteo_errores})

    def correccion_ejercicios(self, items: list[dict]) -> Respuesta:
        """
        Etapa 5: corregir las respuestas a los ejercicios.

        `items` es una lista de {orginal_statment, student_answer, correct_answer}
        (el nombre de campo con errata es el que espera el prompt del backend).
        """
        return self._post("correccion_ejercicios", "/api/exercise_correction",
                          {"user_prompt": json.dumps(items, ensure_ascii=False),
                           "sys_prompt": ""})

    def evaluacion(self, evaluacion_previa: str, redaccion_nueva: str,
                   resumenes_ejercicios: list[str]) -> Respuesta:
        """Etapa 6: evaluacion final con nota de 0 a 10."""
        cuerpo = {
            "previous_evaluation": evaluacion_previa,
            "redaction": redaccion_nueva,
            "exercises_evaluation": resumenes_ejercicios,
        }
        return self._post("evaluacion", "/api/evaluation",
                          {"user_prompt": json.dumps(cuerpo, ensure_ascii=False),
                           "sys_prompt": ""})

    # ---- metadatos ------------------------------------------------------

    def info(self) -> dict:
        """Datos del entorno que deben quedar registrados en el informe."""
        info = {
            "modelo_solicitado": self.modelo,
            "modo": "dry-run" if self.dry_run else "real",
            "nota": self._nota_modelo,
            "base_de_datos": os.environ.get("DATABASE_URL"),
            "ficheros_env": self._env_cargados,
            "autenticado": bool(self._token),
        }
        try:
            cfg = self._config
            info.update({
                "proveedor": cfg.LLM_PROVIDER,
                "modelo_backend": cfg.LLM_MODEL,
                "temperatura_backend": cfg.LLM_TEMPERATURE,
                "base_url": cfg.LLM_BASE_URL,
                "timeout_s": cfg.LLM_TIMEOUT_SECONDS,
            })
            # Desde que el backend admite temperatura por tarea, el valor global
            # ya no dice lo que se ejecuto: la etapa de correccion puede ir a 0
            # mientras la de ejercicios va a 0,8. El informe debe registrar la
            # temperatura real de cada etapa, no la de reserva.
            if hasattr(cfg, "temperature_for"):
                info["temperatura_por_tarea"] = {
                    tarea: cfg.temperature_for(tarea)
                    for tarea in ("correction", "exercises",
                                  "exercise_correction", "evaluation")
                }
                info["temperatura_correccion"] = cfg.temperature_for("correction")
        except Exception:
            pass
        try:
            import subprocess
            commit = subprocess.run(
                ["git", "-C", str(DIR_REPO), "rev-parse", "--short", "HEAD"],
                capture_output=True, text=True, timeout=5)
            sucio = subprocess.run(
                ["git", "-C", str(DIR_REPO), "status", "--porcelain", "backend"],
                capture_output=True, text=True, timeout=5)
            # El commit evaluado debe constar en el informe: el backend se
            # refactorizo entre dos tandas y las cifras no son comparables entre
            # versiones distintas.
            info["commit_evaluado"] = commit.stdout.strip() or None
            info["backend_con_cambios_sin_commitear"] = bool(sucio.stdout.strip())
        except Exception:
            pass
        return info
