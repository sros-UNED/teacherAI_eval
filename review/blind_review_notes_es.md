# Que clase de palabra toca cada correccion discutida

Reclasificacion a mano de las 40 declaraciones no anotadas que se revisaron a
ciegas (20 por contrato), por la clase linguistica de la palabra afectada. Las
40 salen de una muestra aleatoria (semilla 42) de todas las declaraciones que
el examinador no habia marcado; los veredictos A (error real no anotado),
B (ingles aceptable) y C (correccion incorrecta) son del director del trabajo,
a ciegas respecto al contrato.

## Donde estan los fallos

| Clase de palabra | n | A | B | C | % C |
|---|---|---|---|---|---|
| funcional | 21 | 7 | 7 | 7 | 33 % |
| contenido | 3 | 1 | 1 | 1 | 33 % |
| morfologia | 6 | 2 | 4 | 0 | 0 % |
| ortografia | 10 | 7 | 3 | 0 | 0 % |

Las ocho correcciones incorrectas no estan repartidas: siete de las ocho tocan
una palabra funcional (preposicion, articulo, auxiliar, relativo, conector o
pronombre). Sobre ortografia (10 casos) y morfologia (6 casos) **no hay ni un
solo fallo**: 13 de esos 16 son aciertos o variantes defendibles.

| Contraste | Tabla 2x2 | Fisher exacto |
|---|---|---|
| contrato nuevo vs original, correccion incorrecta | [[7,13],[1,19]] | p = 0,0436 |
| palabra funcional vs resto, correccion incorrecta | [[7,14],[1,18]] | p = 0,0461 |
| contrato nuevo vs original **entre declaraciones de una sola palabra** | [[6,13],[1,9]] | p = 0,3667 |

## La atribucion al contrato no sobrevive al control de granularidad

La tercera fila es la importante. El contrato nuevo declara 0,95 palabras por
ficha y el original 2,20: no juzgan las mismas cosas. Si se comparan solo las
declaraciones de una unica palabra, la diferencia entre contratos deja de ser
significativa (6/19 frente a 1/10, p = 0,37), mientras que la diferencia entre
palabra funcional y el resto se mantiene con los dos contratos juntos.

La lectura que aguanta es por tanto distinta de la que se escribio primero. No
es que el contrato nuevo razone peor: es que la regla de brevedad
(«error: the wrong fragment itself, as short as possible») le obliga a
pronunciarse sobre palabras funcionales aisladas, que es justo donde la
correccion depende del contexto y donde cualquiera de los dos contratos falla.
El contrato antiguo, al citar sintagmas de 2 a 3 palabras, o no entraba ahi o
envolvia la palabra funcional en suficiente contexto como para acertar.

Esto debilita la hipotesis de que la causa sea la clausula de familias
(WHAT TO LOOK FOR) y senala a la regla de granularidad, que es justamente la
que produce la mejora de localizacion y no se puede quitar sin perderla.

## Lo que si se puede afirmar

El sistema es fiable donde la regla es local y mecanica, y es una moneda al
aire donde depende del contexto, **y eso vale para las dos caras de la medida**:

  - ortografia: recall 0,847 y cero correcciones incorrectas de 10 revisadas;
  - morfologia: cero correcciones incorrectas de 6 revisadas;
  - palabra funcional: 7 aciertos, 7 variantes defendibles y 7 fallos de 21,
    y es la clase donde vive casi toda la perdida de recall gramatical (0,406),
    con los peores codigos en las omisiones: falta verbo 0,109, falta
    determinante 0,162, falta preposicion 0,213.

Es una sola afirmacion, no dos: lo que el sistema no sabe encontrar es lo mismo
que no sabe corregir.
