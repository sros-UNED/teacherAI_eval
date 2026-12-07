# Módulo de evaluación de TeacherAI

Evalúa el bucle de tutoría de TeacherAI contra corpus de redacciones corregidas por
examinadores y anotadas por expertos, **sin pasar por el frontend y sin levantar el servidor**.
Devuelve un JSON con resultados por redacción y agregados.

No modifica ni una línea del código existente: importa la aplicación Flask del backend y
llama a sus endpoints reales.

---

## 1. Qué usa

### 1.1 Del código de TeacherAI

> Escrito contra la arquitectura **posterior al refactor del 15 de octubre de 2026**:
> `hello.py` → `app.create_app()` → blueprints de `api/`, lógica en `teaching/tasks.py`
> y llamada al modelo en `llm/client.py`.

El módulo levanta la app en el propio proceso y usa el **cliente de pruebas de Flask** para
hacer POST a los endpoints de verdad:

| Etapa del bucle | Endpoint | Tarea | Prompt de sistema |
|---|---|---|---|
| 3. Corrección | `POST /api/correction` | `tasks.correct_text` | `prompts/correction.txt` |
| 4. Generación de ejercicios | `POST /api/exercises` | `tasks.generate_exercises` | `prompts/exercises.txt` |
| 5. Corrección de ejercicios | `POST /api/exercise_correction` | `tasks.correct_exercises` | `prompts/exercise_correction.txt` |
| 6. Evaluación final | `POST /api/evaluation` | `tasks.evaluate` | `prompts/evaluation.txt` |

Esto importa: se ejercita **exactamente el mismo camino de código que usa el navegador** —
autenticación incluida, el ensamblado de prompts de `teaching.tasks.load_prompt`, el modo
JSON de `llm.client` y su reintento ante un JSON inválido. No hay una reimplementación
paralela que pueda divergir del sistema real.

**Autenticación.** Desde el refactor todas las rutas de IA llevan `@token_required`. El
módulo da de alta un usuario propio (`arnes-evaluacion@local.invalid`) en su base de datos
de trabajo, inicia sesión y manda `Authorization: Bearer <token>` en cada petición. Sin eso
los endpoints devuelven 401.

**Proveedor.** `--modelo` fija `LLM_PROVIDER` antes de importar `config.py`:
`chat_gpt`/`openai` → openai, `llama3`/`ollama` → ollama, `together` → together. Los tres
comparten el cliente de `llm/client.py`.

### 1.2 Dónde se mide la validez del JSON

`api/ai_routes._answer` serializa el resultado en el servidor con `json.dumps`, así que **lo
que sale por HTTP es siempre JSON válido** y medirlo ahí no dice nada del modelo. La pregunta
real vive dentro de `llm/client.py`, que pide `response_format: {"type": "json_object"}`,
tolera texto alrededor del objeto y reintenta una vez.

Por eso el módulo envuelve `llm.client.complete_text` —sin alterar su comportamiento— y
registra, por cada llamada, si la respuesta **cruda** era interpretable a la primera. En el
informe aparecen dos campos distintos por etapa:

- `estado_json`: lo que salió por HTTP. Siempre `valido`; está por completitud.
- `estado_json_crudo`: lo que devolvió el modelo. **Esta es la cifra que vale.**
- `reintento_del_cliente`: si saltó el reintento de `complete_json`.

### 1.3 Aislamiento

- **Base de datos.** Antes de importar el backend se apunta `DATABASE_URL` a
  `evaluacion/.cache/evaluacion.db`, de modo que no se escribe en
  `backend/instance/teacher_ai.db`. El usuario del arnés se da de alta ahí, no en la real.
- **Credenciales.** Se cargan `.env` del repositorio y de `backend/` de forma explícita, sin
  sobrescribir lo ya exportado en el entorno.
- **Sin escrituras en el repo.** Las únicas rutas donde escribe el módulo son
  `evaluacion/datasets/`, `evaluacion/resultados/` y `evaluacion/.cache/`.
- **Versión evaluada.** El informe registra `commit_evaluado` y
  `backend_con_cambios_sin_commitear`. No es un adorno: el backend se refactorizó entre dos
  tandas y las cifras de versiones distintas no son comparables.

### 1.3 Los corpus

Releases oficiales del shared task **BEA-2019** de la Universidad de Cambridge, que se
descargan a `evaluacion/datasets/`:

**FCE** (`fce_v2.1.bea19.tar.gz`, 2,8 MB) — 2.469 redacciones de examen First Certificate,
que es el nivel B2 Cambridge al que apunta TeacherAI. Por registro:

| Campo | Contenido | Uso en la evaluación |
|---|---|---|
| `text` | La redacción original del candidato | Entrada del bucle |
| `edits` | Ediciones a nivel de carácter con código de tipo de error | Verdad-terreno |
| `answer-s` | Nota del examinador para esta redacción (0 a 5,3) | Validez de criterio |
| `script-s` | Nota global del candidato (0 a 40) | Referencia secundaria |
| `l1` | Lengua materna del candidato | Filtro de población objetivo |
| `age` | Edad o rango | Caracterización de la muestra |

Contiene **398 redacciones con español como L1 y 128 con catalán**: la población exacta para
la que TeacherAI está diseñado.

**W&I+LOCNESS** (`wi+locness_v2.1.bea19.tar.gz`, 6,1 MB) — 1.100 redacciones de nivel B con
etiqueta CEFR. Es el conjunto que usa la literatura del área, así que sirve para situar las
cifras frente a lo publicado. No trae nota de examinador.

> **Licencia.** El CLC FCE se cede para uso **no comercial** de investigación y docencia.
> Obliga a citar Yannakoudakis, Briscoe y Medlock (2011), *A New Dataset and Method for
> Automatically Grading ESOL Texts*, ACL-HLT, y **limita a menos de 100 palabras** los
> extractos que se publiquen. No permite redistribución: por eso los corpus se **descargan**
> y el `.gitignore` del módulo los mantiene fuera del control de versiones.

---

## 2. Cómo se ejecuta

### 2.1 Entorno

Hace falta el entorno con las dependencias del backend. En este repositorio, `teacher/` ya
las tiene todas (Python 3.12.9):

```bash
cd /Users/salvador/GitHub/teacherai_V3
teacher/bin/python evaluacion/evaluacion.py --help
```

O con el entorno activado:

```bash
source teacher/bin/activate
python evaluacion/evaluacion.py --help
```

El módulo no añade **ninguna** dependencia: solo biblioteca estándar más lo que el backend
ya necesita. Las métricas y las correlaciones están implementadas en Python puro.

> Nota: `.venv/` en la raíz es un entorno heredado de otra máquina (su `pyvenv.cfg` apunta a
> `/home/josehenao/...`) y no funciona. Usa `teacher/`.

### 2.2 Primer paso: bajar los corpus

```bash
teacher/bin/python evaluacion/evaluacion.py --descargar
```

Descarga y descomprime los dos corpus en `evaluacion/datasets/`. Solo hace falta una vez.

### 2.3 Comprobar el arnés sin gastar llamadas

```bash
teacher/bin/python evaluacion/evaluacion.py --n 5 --dry-run
```

`--dry-run` sustituye **solo** la llamada de red al proveedor del modelo: rutas, prompts,
parseo y métricas se ejecutan de verdad. Sirve para verificar que todo el circuito funciona
antes de gastar presupuesto.

> **Las cifras de un `--dry-run` son SIMULADAS y no son resultados.** El informe lo marca en
> `meta.advertencias` y el resumen en pantalla lo avisa. No las lleves a ningún sitio.

### 2.4 Evaluación real

Necesita `OPENAI_API_KEY` en el entorno o en el `.env` del repositorio. Si falta, el módulo
avisa y no arranca.

```bash
# 20 exámenes de candidatos españoles, split de test
teacher/bin/python evaluacion/evaluacion.py --n 20 --l1 es,ca --split test

# Estabilidad de la nota: 3 puntuaciones del mismo texto
teacher/bin/python evaluacion/evaluacion.py --n 10 --repeticiones 3

# Solo la etapa de corrección, que es la más barata
teacher/bin/python evaluacion/evaluacion.py --n 50 --etapas correccion

# Reproducir el límite de 1.000 caracteres del frontend
teacher/bin/python evaluacion/evaluacion.py --n 20 --limite-caracteres 1000
```

**Coste por redacción**, con las opciones por defecto: 5 llamadas al modelo (corrección,
ejercicios, corrección de ejercicios, evaluación del texto original, evaluación del texto
corregido de contraste). Con `--repeticiones k` son `4 + k`. Con `--sin-contraste`, una
menos. Así que `--n 20` por defecto son 100 llamadas.

### 2.5 Parámetros

**Muestra**

| Parámetro | Por defecto | Qué hace |
|---|---|---|
| `-n`, `--n` | 10 | Número de redacciones a evaluar |
| `--corpus` | `fce` | `fce` o `wi` |
| `--split` | `test` | `train`, `dev`, `test`, `all` (FCE); `train`, `dev` (W&I) |
| `--nivel` | `B` | Solo con `--corpus wi`: nivel CEFR `A`, `B`, `C`, `N` |
| `--l1` | todas | Lenguas maternas separadas por coma, p. ej. `es,ca` |
| `--semilla` | 42 | Semilla de la selección aleatoria; fija la muestra entre ejecuciones |
| `--orden` | `aleatorio` | `aleatorio` o `corpus` (orden del fichero) |

**Ejecución**

| Parámetro | Por defecto | Qué hace |
|---|---|---|
| `--modelo` | `chat_gpt` | `chat_gpt`, `llama2`, `llama3`, `together` |
| `--etapas` | las cuatro | Subconjunto de `correccion,ejercicios,correccion_ejercicios,evaluacion` |
| `--repeticiones` | 1 | Veces que se puntúa cada redacción, para medir estabilidad |
| `--sin-contraste` | off | No evaluar además el texto corregido de oro (ahorra una llamada) |
| `--limite-caracteres` | sin límite | Truncar la redacción a N caracteres |
| `--tolerancia` | 5 | Tolerancia en caracteres al emparejar inserciones |

**Simulación**

| Parámetro | Por defecto | Qué hace |
|---|---|---|
| `--dry-run` | off | No llama a ningún proveedor; simula la respuesta desde la anotación |
| `--tasa-deteccion` | 0.7 | Fracción de errores de oro que el simulador declara detectar |
| `--tasa-espuria` | 0.2 | Errores inventados por el simulador |

**Salida**

| Parámetro | Por defecto | Qué hace |
|---|---|---|
| `--salida` | `resultados/evaluacion_<fecha>.json` | Ruta del JSON |
| `--guardar-crudo` | off | Incluir la respuesta textual del modelo |
| `--detalle-ejercicios` | off | Incluir el detalle por ejercicio |
| `--silencioso` | off | Sin salida en pantalla |
| `--descargar` | — | Descargar los corpus y salir |

---

## 2.6 Guía de decisión: qué opción usar y por qué

### `--split`: ¿por qué hay tres conjuntos?

Los organizadores del shared task BEA-2019 partieron el FCE en tres trozos fijos:
`train` (2.116 redacciones), `dev` (159) y `test` (194). Aquí no se entrena nada, así que
técnicamente se podrían usar las 2.469 de golpe, pero conviene respetar la partición por dos
razones:

- **Comparabilidad.** Los artículos del área publican sus cifras sobre FCE *test*. Reportar
  sobre `test` hace los números comparables con los suyos; reportar sobre una mezcla, no.
- **Higiene.** Si se afinan prompts, umbrales o la tolerancia del emparejamiento mirando los
  resultados sobre `test`, se acaba optimizando contra el conjunto que luego se presenta como
  evaluación independiente. Un revisor pregunta por esto.

**Protocolo recomendado: explorar y depurar en `dev`, y lanzar `test` una sola vez, al final,
para la cifra que va al artículo.**

### `--repeticiones`: ¿por qué repetir lo mismo?

Un LLM no es determinista: la misma redacción puntuada dos veces puede recibir un 6 y un 8.
El backend llama al modelo con `temperature=0.8`, que es alto, así que esa variación puede
ser considerable.

`--repeticiones 3` puntúa la misma redacción tres veces y reporta desviación típica y rango:
**cuánto se mueve la nota de un alumno por puro azar, sin que el alumno cambie nada.** Para
una audiencia docente es una de las cifras decisivas — una nota que oscila dos puntos no sirve
para evaluar. Solo repite la etapa de calificación, así que cada repetición extra cuesta una
llamada por redacción.

### `--sin-contraste`: qué se pierde al activarlo

Por defecto cada redacción se califica **dos veces**: tal como la escribió el candidato, y con
todas las correcciones del anotador aplicadas. Sirve para comprobar si la nota sube cuando el
texto mejora de verdad; si no sube, la calificación final no está midiendo nada.
`--sin-contraste` ahorra esa llamada y pierde esa comprobación.

### Tabla de decisión

| Objetivo | Opciones |
|---|---|
| Fijar el tamaño de la tanda | `--n` |
| Evaluar sobre la población objetivo del sistema | `--l1 es,ca` |
| Ver si el rendimiento depende de la lengua materna | dos tandas: `--l1 es,ca` y `--l1 fr,de,it` |
| Abaratar: solo calidad de detección | `--etapas correccion` (1 llamada por redacción en vez de 5) |
| Comparar modelo propietario y de pesos abiertos | `--modelo chat_gpt` y `--modelo llama3` |
| Medir el coste del límite de la interfaz | dos tandas, una con `--limite-caracteres 1000` |
| Reproducir exactamente una muestra | `--semilla` (42 por defecto) |
| Inspeccionar o valorar a mano los ejercicios | `--detalle-ejercicios --guardar-crudo` |
| Medir estabilidad de la nota | `--repeticiones 3` |

### Secuencia sugerida

```bash
# 1. Circuito, coste cero: confirma que todo enchufa
teacher/bin/python evaluacion/evaluacion.py --n 5 --dry-run

# 2. Piloto real y barato sobre dev: 15 llamadas.
#    Primera vez que se ven cifras de verdad.
teacher/bin/python evaluacion/evaluacion.py --n 15 --l1 es,ca --split dev --etapas correccion

# 3. Bucle completo sobre dev con repeticiones: ~140 llamadas.
#    Da las cuatro metricas del articulo.
teacher/bin/python evaluacion/evaluacion.py --n 20 --l1 es,ca --split dev --repeticiones 3

# 4. Solo cuando la evaluacion este cerrada: tanda definitiva sobre test
teacher/bin/python evaluacion/evaluacion.py --n 194 --split test --repeticiones 3
```

---

## 3. Métricas

### 3.1 Detección de errores (etapa 3)

La verdad-terreno da cada error como un span de caracteres `(ini, fin)` sobre el texto
original. TeacherAI devuelve los errores como **cadenas** (`error`, `correction`), sin
posición, así que el arnés localiza cada cadena por búsqueda de subcadena consumiendo las
apariciones de izquierda a derecha.

Se reportan dos criterios de emparejamiento, en asignación 1 a 1 y voraz por calidad de
solapamiento:

- **estricto** — el span detectado coincide exactamente con el de oro.
- **laxo** — los spans se solapan en al menos un carácter; para inserciones, la distancia
  entre posiciones es menor o igual que `--tolerancia`.

Para cada criterio: `tp`, `fp`, `fn`, precisión, exhaustividad y **F0.5**.

F0.5 = 1,25 · P · R / (0,25 · P + R)

Es la métrica estándar en corrección gramatical automática: pondera la precisión el doble que
la exhaustividad, porque en un tutor una corrección falsa hace más daño que una omitida.

Se dan en **micro** (agregando tp/fp/fn de toda la muestra) y en **macro** (media de las
precisiones y exhaustividades por redacción). La micro pesa más las redacciones con muchos
errores; la macro trata igual a todas.

### 3.2 Exhaustividad por código de error

Proporción de ediciones detectadas para cada uno de los 75 códigos de la taxonomía del
corpus (`RP`, `S`, `TV`, `MD`, `AGV`...), sin necesidad de mapear las categorías del sistema
—que solo son tres— a las del corpus. Responde a *qué tipos de error se le escapan al tutor*,
y es la base de la figura más informativa del artículo.

### 3.2.bis Ámbito declarado: qué errores se le exigen al sistema

`prompts/correction.txt` declara que un error solo puede ser de tres tipos: **gramatical,
ortográfico o conectores**. La puntuación y las mayúsculas no son ninguno de los tres, así
que esas ediciones del corpus son errores que al sistema **no se le han encargado**.
Contarlas como fallo lo penaliza por algo fuera de su alcance declarado.

`mapeo_codigos.json` reparte los 75 códigos del CLC/FCE entre esas tres categorías más
`fuera_de_ambito`, por una regla derivada de los ejemplos reales del corpus:

| Categoría | Ediciones | % | Códigos |
|---|---|---|---|
| gramatical | 38.568 | 72,4% | 60 códigos (`RV`, `RT`, `TV`, `MD`, `R`, `RN`, `FV`, `W`…) |
| ortográfico | 6.290 | 11,8% | `S`, `SX`, `SA`, `DY`, `IV`, `IN`, `DV`, `IJ`, `IA` |
| conectores | 737 | 1,4% | `MC`, `RC`, `UC` |
| **fuera de ámbito** | **7.663** | **14,4%** | `MP`, `RP`, `UP` |

Queda en ámbito el **85,6%** de las ediciones. Los diez códigos cuya clasificación admite
discusión están listados en `_dudosos` dentro del propio fichero, con el motivo.

`reevaluar.py` aplica ese filtro **sobre un informe ya generado, sin gastar ni una llamada**:

```bash
python evaluacion/reevaluar.py resultados/<informe>.json --sensibilidad
```

Imprime la comparación entre el oro completo y el ámbito declarado, y con `--sensibilidad`
repite el cálculo moviendo cada código dudoso, para mostrar cuánto depende el resultado del
mapeo. Cambiar la clasificación de un código es editar el JSON y volver a ejecutarlo: una
tanda real sirve para puntuarla de tantas maneras como haga falta.

### 3.3 Techo de exhaustividad

Una edición con `ini == fin` es una **inserción**: una palabra que el alumno omitió. El
esquema de `correction.txt` devuelve cada error como la cadena equivocada, y en una omisión no
hay cadena que devolver. Esas ediciones son por tanto **inalcanzables sin cambiar el contrato
de salida del sistema**, y fijan un techo a la exhaustividad.

En el bloque `corpus.inserciones` del informe: `n`, `proporcion` y
`techo_de_exhaustividad = 1 - proporcion`. En las muestras de prueba ronda el 17-20% de las
ediciones, o sea un techo del orden de 0,80-0,83.

### 3.4 Alineación de la remediación (etapa 4)

**Es la métrica original del trabajo**: mide si el ejercicio generado ataca de verdad el error
que se diagnosticó. Tres criterios que se reportan por separado porque miden cosas distintas:

| Métrica | Qué comprueba |
|---|---|
| `tasa_solucion_es_correccion_de_oro` | La solución esperada del ejercicio coincide con la corrección que puso el anotador experto |
| `tasa_enunciado_contiene_forma_erronea` | El enunciado reutiliza el fragmento que el alumno escribió mal |
| `tasa_alineacion` | Cumple alguno de los dos |
| `tasa_sobre_error_diagnosticado` | **El cruce que sostiene la contribución**: el error de oro al que apunta el ejercicio estaba entre los que el sistema detectó en la etapa 3 |

La diferencia entre `tasa_alineacion` y `tasa_sobre_error_diagnosticado` es diagnóstica: si la
primera es alta y la segunda baja, el sistema genera ejercicios sobre errores reales del texto
que **no había diagnosticado**, lo que significa que el bucle no está usando su propio informe
de errores.

También se reporta `codigos_atacados`: sobre qué tipos de la taxonomía recaen los ejercicios.

### 3.5 Corrector de ejercicios (etapa 5)

No hace falta un alumno para probar el corrector: se le dan **sondas de verdad conocida**. Por
cada ejercicio generado se construyen dos:

1. la solución que el propio sistema declaró correcta — se espera `correct`;
2. una versión corrompida de forma determinista (intercambio de las dos primeras palabras, o
   permutación de letras si es una sola) — se espera `incorrect`.

Se mide `exactitud` sobre esas sondas, la matriz `tp/fp/tn/fn`, y la coherencia de la **puerta
del 75%**: si `continue_practice` coincide con `correct_answers < 75`, que es la regla que el
prompt declara. Un fallo aquí significa que el bucle puede dejar avanzar a un alumno que no ha
alcanzado el umbral, o retenerlo cuando sí lo ha hecho.

### 3.6 Calificación final (etapa 6)

- **Validez de criterio.** Correlación de Pearson y de Spearman entre la nota 0-10 del sistema
  y la del examinador de Cambridge (`answer-s`), más el error absoluto medio tras reescalar
  linealmente la nota del examinador al rango 0-10 usando el máximo observado en la muestra.
  Se evalúa el **texto original**, que es el que el examinador calificó.
- **Discriminación.** Se puntúa además el texto con **todas** las correcciones de oro
  aplicadas, que es el límite superior de mejora, y se reporta con qué frecuencia la nota es
  mayor en ese texto que en el original (`discriminacion_original_vs_corregido`). Si no
  discrimina, la nota final no es sensible a la mejora real.
- **Estabilidad.** Con `--repeticiones k > 1`: desviación típica media y máxima, y rango medio
  y máximo de la nota del mismo texto entre repeticiones. Es la cifra que le importa a un
  docente: cuánto puede variar la nota de un alumno por puro azar del modelo.
- **Nivel CEFR estimado.** Distribución de los niveles que el sistema asigna. Todos los
  candidatos del FCE se presentaron a un examen de nivel B2, así que la distribución es
  interpretable, aunque no es una etiqueta de oro.

### 3.7 Fiabilidad de formato y coste

Por etapa: número de llamadas, `tasa_json_valido`, `tasa_json_recuperado`, fallos, segundos
medios y tokens estimados.

La distinción entre válido y recuperado es deliberada:

- **válido** — `json.loads` funciona sobre la respuesta tal como llegó. Es la tasa que mide si
  el contrato JSON del prompt se respeta de verdad.
- **recuperado** — hubo que quitar vallas markdown o recortar hasta las llaves. Mide cuánto
  trabajo de rescate hace falta en producción.

> `tokens_aprox` es una estimación por caracteres/4, **no** un recuento del proveedor. No la
> uses para facturar.

---

## 4. Estructura del JSON de salida

```
meta
  generado, duracion_segundos
  argumentos            todos los parámetros de la ejecución
  entorno               versión de Python y plataforma
  pipeline              modelo, modo, ficheros .env cargados,
                        modelo_backend y temperatura_backend leídos del código
  advertencias          aviso de simulación si es --dry-run
corpus                  perfil de la muestra: n, l1, longitudes, ediciones,
                        inserciones y techo, notas, códigos más frecuentes
agregado
  deteccion             micro y macro, laxo y estricto
  exhaustividad_por_codigo
  remediacion
  corrector_de_ejercicios
  calificacion          correlaciones, EAM, discriminación
  estabilidad_de_la_nota
  nivel_cefr_estimado
  fiabilidad_y_coste    por etapa, más _total
por_redaccion[]
  id, l1, edad, notas del examinador, longitudes, texto_truncado
  etapas{}              por etapa: ok, segundos, estado_json, error, tokens
  metricas{}            detección, remediación, corrector, notas, nivel
```

El agregado sirve para las tablas del artículo; `por_redaccion` permite rehacer cualquier
agregado y localizar casos concretos para inspección cualitativa.

---

## 5. Limitaciones del arnés

Conviene tenerlas presentes al leer los números, y declararlas en el artículo:

1. **No mide aprendizaje.** El corpus no tiene un segundo borrador del mismo candidato tras
   recibir la corrección. Todo lo que se mide aquí es comportamiento del sistema, no ganancia
   de aprendizaje.
2. **Localización por subcadena.** El sistema no emite posiciones, así que los errores se
   localizan buscando la cadena en el texto. Con cadenas repetidas se consumen las apariciones
   en orden, lo que puede desplazar algún emparejamiento. Los no localizables se cuentan
   aparte en `no_localizados_en_el_texto` y nunca como acierto.
3. **Las inserciones son inalcanzables** con el contrato de salida actual (apartado 3.3).
4. **Un solo anotador por redacción** en el FCE público: no hay acuerdo inter-anotador, así
   que el techo humano de la métrica no es medible por esta vía.
5. **Las sondas del corrector usan la solución declarada por el propio sistema** como verdad,
   no una solución de oro externa. Miden coherencia interna del corrector, que es lo que
   interesa de la puerta del 75%, no corrección pedagógica absoluta.
6. **El contraste de discriminación usa el texto corregido de oro**, que es una reescritura
   perfecta y por tanto un límite superior optimista; un alumno real mejora menos.
7. **`--dry-run` no produce resultados**, produce una comprobación de circuito.

---

## 6. Ficheros del módulo

```
evaluacion/
  evaluacion.py    programa principal y CLI
  corpus.py        descarga, carga y perfil de los corpus (solo stdlib)
  metricas.py      emparejamiento de spans y todas las métricas (solo stdlib)
  pipeline.py      adaptador a la app Flask del backend
  README.md        este fichero
  .gitignore       mantiene datasets, resultados y caché fuera de git
  datasets/        corpus descargados (no versionados, ver licencia)
  resultados/      informes JSON
  .cache/          base de datos de trabajo aislada
```

---

## 7. Cita obligatoria

Cualquier publicación que use estos resultados debe citar:

> Helen Yannakoudakis, Ted Briscoe y Ben Medlock. 2011. *A New Dataset and Method for
> Automatically Grading ESOL Texts*. En Proceedings of the 49th Annual Meeting of the
> Association for Computational Linguistics: Human Language Technologies, pp. 180–189.

Y para W&I+LOCNESS, el informe del shared task BEA-2019 (Bryant et al., 2019).
