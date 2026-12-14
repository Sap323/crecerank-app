---
title: "¿Un sitio rápido te mete en ChatGPT? Medimos 1.284 webs y salió al revés"
slug: sitio-rapido-chatgpt-experimento-8
excerpt: "Las pymes que ChatGPT más nombra en Montevideo no son las más rápidas. TTFB, PageSpeed y LCP van para el mismo lado: las recomendadas pintan peor."
date: 2026-10-02
experiment: 8
---

# ¿Un sitio rápido te mete en ChatGPT? Medimos 1.284 webs y salió al revés

Experimento GEO · Velocidad del sitio y recomendaciones de IA

Octubre 2026 · Estudio propio · 1.284 webs · TTFB + PageSpeed · Montevideo

La hipótesis era simple: si el sitio carga mejor, la IA te recomienda más. Medimos el tiempo de respuesta de 1.284 webs del censo y volvimos a pasar PageSpeed en los sitios a los que se puede entrar. Las empresas que ChatGPT, Gemini y AI Overview más nombran no son las más rápidas. En varios cortes, son las más lentas.

Lic. Sebastián Álvarez · CreceRank / Ranker Studio

## En una línea

En este censo, un Lighthouse alto no es lo que mete a una pyme en la respuesta. Las nombradas tienen peor TTFB y peor LCP que las que no entran.

## Resumen

- TTFB mediano de las nombradas: 241 ms. El de las que no: 155 ms. Muestra: 1.275 webs con tiempo.
- Los sitios bajo 400 ms aparecen el 20% de las veces. Los de 1,6 s o más, el 36%.
- PageSpeed (remeído, 578 puntajes): mediana 0,62 en las nombradas, 0,63 en las otras. Empate. LCP 7,7 s contra 7,1 s.
- Dentalessence, la clínica más nombrada (98 menciones), tiene un LCP de 46 segundos y un score de 0,71.
- Un timeout es raro: 15 sitios. No las favorece.
- CrUX de Chrome cubrió 161 orígenes. LCP p75: 3,5 s en las nombradas, 3,0 s en las otras.

## 01 Cómo lo medimos

Este artículo usa la misma recolección del Experimento 7. La unidad acá es la empresa con web, no todo el censo.

Primero medimos TTFB desde el servidor: 5 intentos con navegador y 5 con GPTBot, tope de 8 segundos. El timeout queda anotado, no se rellena. Eso cubre las 1.284 webs de Montevideo (378 dentales, 606 de estética, 300 de abogados).

PageSpeed Insights, en la corrida original sobre Render, devolvió 403. La clave de Places no pasa bien por esa IP. El 2 de octubre de 2026 volvimos a medir desde otra máquina, la misma clave, los 656 sitios a los que se puede entrar. Quedaron 578 puntajes móviles (178 dentales, 221 de estética, 179 de abogados). 78 fallaron: 31 con 400, 29 con 429, 11 con 500.

CrUX (datos de usuarios Chrome) se pidió para el mismo origen. Cubrió 161 sitios. El resto quedó como "sin cobertura", no como un cero inventado.

La mención sale de las 810 respuestas del Experimento 7. No volvimos a preguntar a los motores para este recorte.

| Pieza | Dato |
|---|---|
| Webs del censo | 1.284 |
| TTFB medido | 1.275 (con al menos un tiempo) |
| Timeouts | 15 empresas |
| PageSpeed remeído | 578 puntajes (656 intentos) |
| CrUX con datos | 161 orígenes |
| Motores de la mención | ChatGPT, Gemini, AI Overview |

## 02 El TTFB va al revés de la hipótesis

Si la velocidad empujara el GEO, las webs más rápidas deberían aparecer más. En TTFB pasa lo contrario.

| TTFB mediano | Webs | Nombradas al menos una vez |
|---|---:|---:|
| Menos de 400 ms | 981 | 19,9% |
| 400-799 ms | 126 | 34,9% |
| 800-1.599 ms | 107 | 33,6% |
| 1.600 ms o más | 61 | 36,1% |

```mermaid
xychart-beta
    title "Porcentaje nombrado según TTFB"
    x-axis ["<400 ms", "400-799", "800-1599", "1600 ms+"]
    y-axis "Nombradas (%)" 0 --> 40
    bar [19.9, 34.9, 33.6, 36.1]
```

Las más rápidas son el grupo grande y el que menos entra. Guyer & Regules, Biosmile y Dermokare entran mucho y son lentas.

Un timeout (el servidor no contestó a tiempo) apareció en 15 de 1.284 webs. Ese grupo fue nombrado el 13%. El resto, el 23%. Fallar del todo no ayuda. Ser el más rápido del barrio, en esta foto, tampoco.

## 03 PageSpeed dice lo mismo, con matices

La remedición de Lighthouse móvil, en 578 sitios a los que se pudo entrar:

| Grupo | n | PageSpeed mediano | LCP mediano |
|---|---:|---:|---:|
| Nombradas | 256 | 0,62 | 7,7 s |
| No nombradas | 322 | 0,63 | 7,1 s |

El score es un empate. El LCP de lab sigue un poco peor en las nombradas. En dentales la diferencia se ve (0,62 contra 0,68; LCP 8,0 s contra 6,0 s). En abogados no: 0,63 contra 0,62.

Dentalessence (98 menciones) saca 0,71 y un LCP de 46 s. Biosmile y Clínica Berro pasan de 17 s. No son sitios "rotos" para el motor. Son sitios que el motor ya tiene en la cabeza.

Los tramos de score no ordenan quién entra. El grupo 0,80-1,00 fue nombrado el 44%. El del medio, el 46%. El lento (bajo 0,50), el 38%. Nadie gana por ser rápido. El dato que sí corta al revés sigue siendo el TTFB de las 1.275 webs.

CrUX, donde existe, marca LCP p75 de 3,5 s en las nombradas contra 3,0 s en las otras (n = 160). Sigue siendo la minoría de orígenes.

## 04 Por qué esto no tumba a PageSpeed

Nadie debería leer este texto y apagar el trabajo de velocidad.

Un sitio que no abre queda en el Experimento 7, cohorte C: 6% de aparición. Eso sí corta. El timeout y el bloqueo son otra cosa que un LCP de 3 segundos.

Lo que no vimos es que, una vez que la home responde, bajar de 400 ms o subir el score de 0,50 a 0,90 separe a quien entra de quien no. En Montevideo, en estos tres rubros, las marcas que la IA ya recita pueden permitirse ser pesadas.

Puede que la velocidad importe para el usuario que sí hace click. Acá medimos otra cosa: si el motor te nombra.

## Qué hacer con esto

1. Primero, que la home responda. Chrome y un bot. Si no entra, el Experimento 7 te deja en el 6%-9%. Ahí sí hay un piso.
2. No uses el score de PageSpeed como KPI de GEO. En esta muestra las nombradas no son más rápidas. Si lo usás, usalo para no perder al visitante, no para "gustarle a ChatGPT".
3. Anotá los fallos. Un 403, un timeout, un challenge de Cloudflare es dato. En la corrida original de Render, PageSpeed entero se cayó por 403. Si solo guardás el puntaje, esa foto desaparece.
4. Si vas a medir velocidad para GEO, medí TTFB vos y dejá CrUX cuando Google lo tenga. El lab de Lighthouse, en pymes locales, a menudo no existe para el origen (161 de 656).
5. No gastes el mes "pasando de 0,62 a 0,80" esperando entrar en la respuesta. En este censo, ese salto no es el que separa a Dentalessence de un consultorio sin menciones.

## Preguntas frecuentes

¿La velocidad del sitio afecta al GEO?

En este censo de Montevideo, no vimos que un sitio más rápido sea más recomendado. El TTFB mediano de las nombradas es 241 ms contra 155 ms. El score de PageSpeed, en 578 webs remeídas, empata (0,62 contra 0,63). El LCP de lab es 7,7 s contra 7,1 s. Ser lento no es una ventaja que busques. Tampoco es, acá, el factor que te mete en ChatGPT.

¿Conviene seguir midiendo PageSpeed si no predice la mención?

Sí, para el visitante. No como único número de visibilidad en IA. En este estudio el score no ordenó quién entra. El corte que sí importa es si la página abre o está bloqueada.

¿Por qué las nombradas son más lentas?

No lo aislamos. Las marcas que más salen (Présage, Dentalessence, Guyer) suelen tener sitios más cargados: fotos, turnos, trackers. Eso puede explicar el TTFB y el LCP. No probamos que la lentitud cause la mención.

¿El estudio tiene PageSpeed de todos los sitios?

No de las 1.284. La corrida sobre Render falló con 403. La remediación del 2 de octubre cubre 578 puntajes en los tres rubros (656 intentos). El TTFB sí cubre las 1.275 webs con tiempo.

## Cómo citar

Álvarez, S. (2026). Experimento 8: velocidad del sitio y menciones en IA. CreceRank. TTFB de 1.275 webs de Montevideo y PageSpeed remeído en 578 orígenes, cruzado con 810 respuestas de ChatGPT, Gemini y Google AI Overview.

CreceRank · Visibilidad en IA
