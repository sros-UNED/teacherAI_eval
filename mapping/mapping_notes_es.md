# Los 75 codigos del corpus y las tres categorias del contrato

El corpus FCE anota cada error con un codigo de dos letras: la primera es la
**operacion** (que hay que hacer) y la segunda la **clase de palabra** afectada.
El contrato de TeacherAI solo tiene tres categorias, asi que hay que decidir a
cual corresponde cada codigo.

Esta tabla es esa decision. Se aplica en `evaluacion/mapeo_codigos.json` y es
la que permite puntuar el sistema contra el corpus.

## Como se lee un codigo

| Primera letra | Operacion | | Segunda letra | Clase |
|---|---|---|---|---|
| M | falta algo | | A | pronombre |
| U | sobra algo | | C | conjuncion o conector |
| R | hay que sustituir | | D | determinante |
| F | forma mal construida | | J | adjetivo |
| AG | concordancia | | N | nombre |
| D | derivacion | | P | puntuacion |
| I | flexion | | Q | cuantificador |
| S | ortografia | | T | preposicion |
| W | orden de palabras | | V | verbo |
| X | negacion | | Y | adverbio |

Asi, `MT` es *falta una preposicion* y `RV` es *verbo equivocado*.

## Criterios de asignacion

**Ortografico** es, y solo es, **como se escribe la palabra**: los codigos que
empiezan por `S`. Se decidio asi el 16/10/2026 por el autor del contrato. La
flexion (`I*`) y la derivacion (`D*`) son gramaticales, porque la palabra esta
bien escrita y mal usada.

**Conectores** son unicamente los tres codigos de conjuncion y conector (`MC`,
`RC`, `UC`). **La puntuacion NO es un conector**: los codigos `MP`, `RP` y `UP`
quedan fuera del ambito.

**Fuera de ambito** son los errores que el contrato no puede expresar, que en la
practica son los tres de puntuacion y mayusculas. No entran en el denominador de
ninguna metrica: no se puede penalizar al sistema por no declarar algo para lo
que no tiene casilla.

## La tabla completa

Recuento sobre las 526 redacciones del FCE escritas por candidatos con el
espanol o el catalan como lengua materna.

| Codigo | Significado | Categoria del contrato | Casos | Ejemplo |
|---|---|---|---|---|
| `S` | ortografia | Ortografico | 981 | `THAK` → `THANK` |
| `RP` | sustituir puntuacion | **FUERA DE AMBITO** | 797 | `,` → `.` |
| `RT` | sustituir preposicion | Gramatical | 789 | `about` → `with` |
| `RV` | sustituir verbo | Gramatical | 775 | `CONSISTS ON` → `INVOLVES` |
| `MP` | falta puntuacion | **FUERA DE AMBITO** | 648 | `(nada)` → `,` |
| `TV` | tiempo verbal | Gramatical | 613 | `SAYS` → `SAID` |
| `R` | sustituir | Gramatical | 555 | `because` → `for` |
| `RN` | sustituir nombre | Gramatical | 447 | `references` → `reviews` |
| `FV` | forma incorrecta verbo | Gramatical | 422 | `receive` → `to get` |
| `W` | orden | Gramatical | 341 | `she would` → `would she` |
| `MT` | falta preposicion | Gramatical | 324 | `(nada)` → `AT` |
| `MD` | falta determinante | Gramatical | 314 | `(nada)` → `THE` |
| `MA` | falta pronombre | Gramatical | 290 | `(nada)` → `it` |
| `UP` | sobra puntuacion | **FUERA DE AMBITO** | 235 | `I'AM` → `I AM` |
| `UD` | sobra determinante | Gramatical | 222 | `THE` → `(borrar)` |
| `UT` | sobra preposicion | Gramatical | 213 | `IN` → `(borrar)` |
| `RA` | sustituir pronombre | Gramatical | 212 | `I` → `IT` |
| `AGN` | concordancia de nombre | Gramatical | 191 | `MACHINE` → `MACHINES` |
| `RJ` | sustituir adjetivo | Gramatical | 184 | `following` → `future` |
| `M` | falta | Gramatical | 175 | `(nada)` → `I am` |
| `MV` | falta verbo | Gramatical | 174 | `(nada)` → `said` |
| `SX` | ortografia X | Ortografico | 170 | `WAIST` → `WASTE` |
| `AGV` | concordancia de verbo | Gramatical | 161 | `was` → `were` |
| `RY` | sustituir adverbio | Gramatical | 138 | `HEAVILY` → `REALLY` |
| `DJ` | derivacion adjetivo | Gramatical | 129 | `CONFORTNESSCOMFORTABLE` → `(borrar)` |
| `IV` | flexion verbo | Gramatical | 115 | `saws` → `saw` |
| `FN` | forma incorrecta nombre | Gramatical | 114 | `HOLIDAYS` → `HOLIDAY` |
| `ID` | modismo | Gramatical | 111 | `On the other hand` → `In addition` |
| `UV` | sobra verbo | Gramatical | 102 | `were` → `(borrar)` |
| `UA` | sobra pronombre | Gramatical | 100 | `it` → `(borrar)` |
| `DN` | derivacion nombre | Gramatical | 97 | `disastrous` → `disaster` |
| `U` | sobra | Gramatical | 93 | `DO THEM` → `(borrar)` |
| `RD` | sustituir determinante | Gramatical | 87 | `not` → `no` |
| `UN` | sobra nombre | Gramatical | 78 | `SCHOOL` → `(borrar)` |
| `DY` | derivacion adverbio | Gramatical | 73 | `extremly` → `extremely` |
| `UY` | sobra adverbio | Gramatical | 70 | `consequently` → `(borrar)` |
| `MC` | falta conjuncion o conector | Conectores | 68 | `(nada)` → `because` |
| `MY` | falta adverbio | Gramatical | 67 | `(nada)` → `THERE` |
| `MN` | falta nombre | Gramatical | 60 | `(nada)` → `thing` |
| `AS` | concordancia de numero | Gramatical | 55 | `Swimming I'm teach people` → `I teach people to swim` |
| `RC` | sustituir conjuncion o conector | Conectores | 54 | `so` → `and` |
| `MQ` | falta cuantificador | Gramatical | 43 | `(nada)` → `ANY` |
| `SA` | ortografia pronombre | Ortografico | 42 | `center` → `centre` |
| `IJ` | flexion adjetivo | Gramatical | 40 | `easyer` → `easier` |
| `RQ` | sustituir cuantificador | Gramatical | 40 | `a` → `one` |
| `DA` | derivacion pronombre | Gramatical | 39 | `Your` → `Yours` |
| `X` | negacion | Gramatical | 38 | `have not` → `do not have` |
| `IN` | flexion nombre | Gramatical | 34 | `sheeps` → `sheep` |
| `UC` | sobra conjuncion o conector | Conectores | 33 | `that` → `(borrar)` |
| `AGD` | concordancia de determinante | Gramatical | 32 | `that` → `those` |
| `DV` | derivacion verbo | Gramatical | 29 | `practice` → `practise` |
| `L` | registro | Gramatical | 29 | `min` → `minutes` |
| `UJ` | sobra adjetivo | Gramatical | 27 | `concerned` → `(borrar)` |
| `FD` | forma incorrecta determinante | Gramatical | 25 | `An` → `A` |
| `DD` | derivacion determinante | Gramatical | 24 | `you` → `your` |
| `AGA` | concordancia de pronombre | Gramatical | 23 | `it` → `they` |
| `CN` | contabilidad | Gramatical | 22 | `homeworks` → `homework` |
| `CE` | expresion | Gramatical | 21 | `give me the reason` → `(borrar)` |
| `FY` | forma incorrecta adverbio | Gramatical | 17 | `later` → `late` |
| `FJ` | forma incorrecta adjetivo | Gramatical | 14 | `easiest` → `easier` |
| `AGQ` | concordancia de cuantificador | Gramatical | 12 | `MUCH` → `MANY` |
| `MJ` | falta adjetivo | Gramatical | 11 | `(nada)` → `(borrar)` |
| `UQ` | sobra cuantificador | Gramatical | 11 | `pieces of` → `(borrar)` |
| `IQ` | flexion cuantificador | Gramatical | 9 | `others` → `other` |
| `CQ` | cuantificador | Gramatical | 8 | `an` → `some` |
| `CL` | colocacion | Gramatical | 3 | `out and in` → `in and out` |
| `DI` | derivacion I | Gramatical | 3 | `theses` → `these` |
| `AG` | concordancia | Gramatical | 2 | `this kind` → `these kinds` |
| `FA` | forma incorrecta pronombre | Gramatical | 2 | `me` → `I` |
| `IA` | flexion pronombre | Gramatical | 2 | `yous` → `you` |
| `DT` | derivacion preposicion | Gramatical | 1 | `In order of` → `With regard to` |
| `IY` | flexion adverbio | Gramatical | 1 | `mores` → `more` |
| `CD` | contabilidad determinante | Gramatical | 0 | — |
| `DQ` | derivacion cuantificador | Gramatical | 0 | — |
| `FQ` | forma incorrecta cuantificador | Gramatical | 0 | — |

## Resumen

| Categoria | Codigos | Casos | % del total |
|---|---|---|---|
| Gramatical | 66 | 8453 | 73.6% |
| Ortografico | 3 | 1193 | 10.4% |
| Conectores | 3 | 155 | 1.4% |
| FUERA DE AMBITO | 3 | 1680 | 14.6% |
| **Total** | **75** | **11481** | **100%** |

El **85.4%** de los errores reales cae dentro de las tres categorias
del contrato. El 14.6% restante es puntuacion, que el contrato
no puede expresar.

## Diez codigos discutibles

La asignacion de estos diez admite otra lectura. Se comprobo que mover
cualquiera de ellos cambia el F0.5 global como mucho 0,011, de modo que ninguna
conclusion del trabajo depende de esta decision. El mayor desplazamiento lo
produce reclasificar `RP` (puntuacion equivocada) como gramatical.

