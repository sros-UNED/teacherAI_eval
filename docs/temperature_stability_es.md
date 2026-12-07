# Estabilidad del diagnostico frente a la temperatura

Dos ejecuciones **identicas** por condicion: mismo comando, misma semilla, las mismas 15
redacciones del FCE con L1 espanol o catalan, mismo modelo (`gpt-4o-2024-08-06`), mismo
commit. Lo unico que cambia entre las dos filas es la temperatura de la etapa de correccion.

Puntuado solo sobre el ambito declarado por `prompts/correction.txt`: gramatical, ortografico
y conectores. Sin puntuacion.

## Ruido: cuanto cambia el diagnostico entre dos ejecuciones iguales

| Temperatura | Aciertos | Ganados | Perdidos | Trasiego | % de los aciertos |
|---|---|---|---|---|---|
| **0.8** | 109 → 112 | 16 | 13 | **29** | **27%** |
| **0.0** | 116 → 113 | 3 | 6 | **9** | **8%** |

Bajar la temperatura de 0,8 a 0 reduce el trasiego de **29 a 9 aciertos**, de
27% a 8% de los errores detectados.

## Metricas de deteccion

| Temperatura | Ejecucion | Precision | Exhaustividad | F0.5 | Declarados |
|---|---|---|---|---|---|
| 0.8 | 1 | 0.712 | 0.507 | 0.659 | 166 |
| 0.8 | 2 | 0.757 | 0.521 | 0.694 | 166 |
| 0.0 | 1 | 0.778 | 0.539 | 0.715 | 165 |
| 0.0 | 2 | 0.758 | 0.526 | 0.697 | 161 |
| **0.8** | **media** | **0.735** | **0.514** | **0.676** | |
| **0.0** | **media** | **0.768** | **0.533** | **0.706** | |

La mejora de exhaustividad es del orden del propio ruido residual, asi que se reporta como
"no empeora", no como ganancia demostrada. Lo demostrado es la reduccion del ruido.

## Estabilidad de la etiqueta de nivel CEFR

| Temperatura | Redacciones que cambian de nivel entre dos ejecuciones iguales |
|---|---|
| **0.8** | **5 de 15** |
| **0.0** | **1 de 15** |

## Consecuencias

1. **Hay instrumento.** Con el suelo de ruido en 9 aciertos, una intervencion debe mover mas
   de eso para ser creible. A 0,8 el suelo era 29 y cualquier comparacion A/B era humo.
2. **Las tres intervenciones de prompt hay que repetirlas a temperatura 0.** Sus efectos
   medidos (+1, +2 y -8 aciertos) caian todos dentro del ruido de 29.
3. **Recomendacion de producto, ya aplicada:** temperatura 0 en diagnostico y calificacion,
   0,8 en generacion de ejercicios. A 0,8 el mismo alumno enviando el mismo texto recibia una
   lista de errores distinta en un 27% y la etiqueta de nivel le cambiaba en 1 de cada 3
   redacciones.

