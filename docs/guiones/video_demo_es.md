# Guion — Video de demostración (en español)

**Duración aproximada:** 6–7 minutos.
**Reparto:** Santiago (inicio, controles y cierre), Camilo (validación, partida y puentes),
Jerónimo (planificación, convoy y final por resistencia).

**[EN PANTALLA]** es lo que se debe mostrar mientras se habla. Conviene ensayar cada partida antes
de grabar para que salga como se describe.

---

## 1. Presentación · Santiago (≈ 40 s)

**[EN PANTALLA]** Pantalla de inicio.

> Hola. Somos Santiago Pérez, Jerónimo Jiménez y Camilo Salazar, y esta es la demostración de
> "La derrota del dictador General P. Tardo".
> Un convoy de máquinas avanza por un laberinto hacia la salida; nosotros compramos soldados,
> los movemos por una red de caminos y puentes y los subimos a torres para detenerlo.
> Ganamos si destruimos todas las máquinas o si resistimos 300 segundos; perdemos si una llega
> a la salida.

## 2. Validación del escenario · Camilo (≈ 40 s)

**[EN PANTALLA]** *Cargar escenario* → `scenarios/invalid/muchos_errores.json`.

> El escenario se carga desde un archivo JSON que se elige con este diálogo; la ruta no está fija.
> Si el archivo tiene errores, el programa no se detiene en el primero: muestra la lista completa
> y la ubicación de cada uno dentro del JSON. Aquí hay 17 problemas.
> Cerramos la lista y cargamos un escenario válido.

## 3. Planificación · Jerónimo (≈ 1 min)

**[EN PANTALLA]** Cargar `scenarios/basic.json`. Pestaña *Planificación*, capas *MST* y *Cobertura*.

> Al cargar, el programa calcula el árbol de expansión mínima con Kruskal, en verde.
> Sobre ese árbol propone las torres: cada candidato tiene una puntuación que premia cubrir
> muchos corredores del laberinto y estar cerca de la base.
> Aquí propone T1, T2 y T3, con 69 % de cobertura.
> Antes de empezar podemos editar las torres con la tecla 6, sin pasar del máximo K.
> También vemos la ruta inicial del convoy, calculada con Dijkstra.

## 4. Reclutar y mover tropas · Santiago (≈ 1 min 20 s)

**[EN PANTALLA]** Pestaña *Operaciones*. Comprar un francotirador (`W`) y dos infantes (`Q`).

> Con las teclas Q, W y E compramos infantería, francotiradores y artilleros. Aparecen en la base.
> Seleccionamos un soldado y elegimos cómo moverlo: a pie, en moto o en helicóptero.
> Los destinos válidos se iluminan en verde.

**[EN PANTALLA]** Francotirador en moto a T1; infante a pie a T3; pasar el ratón sobre una torre.

> Mandamos el francotirador en moto a T1 y un infante a pie a T3.
> Si pasamos el ratón sobre una torre, vemos qué especialidades alcanzan el laberinto desde ahí.

**[EN PANTALLA]** Helicóptero (`H`) con el soldado restante hacia una torre.

> El helicóptero lleva hasta cuatro soldados, pero cuesta dinero y tiene usos limitados.
> Si la torre se llena, reparte a los sobrantes en las torres libres más cercanas.

## 5. El combate · Camilo (≈ 1 min)

**[EN PANTALLA]** `Espacio` para iniciar. Velocidad x2. Señalar disparos y bitácora.

> Iniciamos con la barra espaciadora. Desde aquí las torres quedan fijas.
> Las torres disparan cuando el convoy pasa en su alcance; cada máquina destruida da una
> recompensa que podemos reinvertir durante la partida.
> En la bitácora queda cada evento con su causa: llegadas, ataques y decisiones del convoy.

**[EN PANTALLA]** Escenario `bridges.json`: cruzar un puente en moto hasta que colapse y luego *Reconstruir* (`4`).

> Cada moto que cruza un puente le quita resistencia. Cuando llega a cero, el puente colapsa
> y los soldados que lo necesitaban buscan otra ruta o se detienen.
> Con el modo Reconstruir enviamos la cuadrilla que pide el puente y, pasado su tiempo,
> vuelve a estar disponible.

## 6. El convoy reacciona · Jerónimo (≈ 1 min 20 s)

**[EN PANTALLA]** Cargar `scenarios/resistencia.json`. Francotiradores en moto a T1 y T2. Capas *Peligro* y *Ruta del convoy*.

> En este escenario el convoy puede ir por un desfiladero corto o por un desvío largo.
> En cada intersección calcula el peso de cada corredor: su tiempo más alfa por el peligro.
> Ponemos francotiradores en los dos extremos del desfiladero.

**[EN PANTALLA]** Iniciar a x8; mostrar en la bitácora la decisión en G1 y el final.

> Al llegar a G1, el desfiladero ahora es peligroso, así que el convoy toma el desvío.
> Ese camino dura más de 300 segundos, y por eso ganamos por resistencia.
> Si también defendemos el desvío, el convoy vuelve al desfiladero: siempre elige el camino
> que le resulte más barato.

## 7. Cierre · Santiago (≈ 30 s)

**[EN PANTALLA]** Pantalla de resultado y botón *Jugar de nuevo*.

> Al terminar, Jugar de nuevo carga el mismo escenario desde cero.
> Los detalles de instalación, controles y algoritmos están en el manual de usuario y el manual
> técnico. Gracias por ver.
