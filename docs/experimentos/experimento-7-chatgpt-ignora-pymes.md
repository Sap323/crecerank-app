---
title: "Le preguntamos 810 veces a ChatGPT qué pyme elegir. El 83% no apareció ni una vez"
slug: chatgpt-ignora-pymes-experimento-7
excerpt: "Censo de 2.248 clínicas, centros de estética y estudios de abogados en Montevideo. Tres oleadas a ChatGPT, Gemini y AI Overview. Solo 382 empresas fueron nombradas."
date: 2026-10-02
experiment: 7
---

# Le preguntamos 810 veces a ChatGPT qué pyme elegir. El 83% no apareció ni una vez

Experimento GEO · Factores que hacen que una IA recomiende a una pyme

Octubre 2026 · Estudio propio · 2.248 empresas · 810 respuestas · Montevideo

Censamos todas las clínicas dentales, centros de medicina estética y despachos de abogados que Google Places listó en Montevideo. Después les preguntamos 810 veces a ChatGPT, Gemini y Google AI Overview a quién recomendarían. De 2.248 empresas, 1.866 no fueron nombradas ni una vez.

Lic. Sebastián Álvarez · CreceRank / Ranker Studio

## En una línea

Una IA no recorre el mercado. Recita una lista corta. En Montevideo, esa lista casi siempre incluye a quien tiene un sitio que abre, y casi nunca a quien no.

## Resumen

- El 83% del censo (1.866 de 2.248) no apareció en ninguna de las 810 respuestas.
- Una web que abre (cohortes A y B) fue nombrada el 30% de las veces. Una web bloqueada o inexistente (C y D), el 8%.
- En estética el corte es más duro: 9,6% del censo entra. En abogados, 26,7%. En dentales, 21,9%.
- Présage, Dentalessence y Guyer & Regules se quedan con el 8% al 12% de las menciones de su rubro.
- ChatGPT y Gemini nombran a alguien del censo en 252 y 255 de 270 respuestas. AI Overview no mostró recuadro en 117 de 270.
- Solo 103 de las 298 empresas nombradas con web vieron citado su propio dominio.

## 01 Cómo lo medimos

El 26, 28 de septiembre y el 1 de octubre de 2026 corrimos los mismos 30 prompts, en español, localizados en Uruguay, contra ChatGPT, Gemini y Google AI Overview.

Son 90 llamadas por oleada y por rubro. Tres oleadas. 810 respuestas de estudio. Las pruebas de un solo prompt no entran.

El censo se armó con un barrido de Google Places sobre el polígono de Montevideo y se congeló con hash sha256 antes de la primera pregunta. Quedaron 720 clínicas dentales, 1.075 centros de estética y 453 despachos de abogados.

Cada respuesta se cruzó contra el censo por nombre completo. El puesto es el orden en el que aparece el nombre en el texto. Un nombre que es solo el rubro ("Odontología", "Dentista") no cuenta.

La cohorte del sitio sale de una medición propia, sin IA: si la home responde a Chrome, a GPTBot y a un script, si hay bloqueo, o si la empresa no tiene web.

| Pieza | Dato |
|---|---|
| Ciudad | Montevideo |
| Rubros | Clínicas dentales, medicina estética, despachos de abogados |
| Empresas en el censo | 2.248 |
| Prompts por rubro | 30, congelados antes de correr |
| Motores | ChatGPT, Gemini, Google AI Overview |
| Oleadas | 3 días distintos |
| Respuestas de estudio | 810 |
| Menciones detectadas | 2.634 |

No medimos Valencia. No repetimos una celda dos semanas después. El padrón de los colegios profesionales no entró: el censo es Places.

## 02 El 83% no existe para la IA

De 2.248 empresas, 382 fueron nombradas al menos una vez. El resto, 1.866, no apareció en ninguna respuesta de ningún motor.

```mermaid
xychart-beta
    title "Porcentaje del censo que nunca fue nombrado"
    x-axis ["Dentales (720)", "Estética (1.075)", "Abogados (453)"]
    y-axis "Nunca nombrada (%)" 0 --> 100
    bar [78.1, 90.4, 73.3]
```

Estética es el mercado más cerrado: 1.001 de 1.075 centros no entran. Abogados es el más abierto, y aun así 370 de 453 quedan afuera.

Eso no es un ranking de "las mejores". Es el conjunto que el motor está dispuesto a recitar cuando un vecino de Montevideo pide una recomendación.

## 03 El corte que sí aparece: que el sitio abra

Medimos cada web del censo. A es una home que responde a los tres clientes. B es dudosa. C está bloqueada. D no tiene web.

| Cohorte | Empresas | Nombradas al menos una vez | Menciones por empresa |
|---|---:|---:|---:|
| A, web limpia | 503 | 28,8% | 2,67 |
| B, no determinable | 413 | 31,5% | 2,19 |
| C, bloqueada | 368 | 6,2% | 0,23 |
| D, sin web | 964 | 8,7% | 0,31 |
| A + B | 916 | 30,0% | 2,45 |
| C + D | 1.332 | 8,0% | 0,29 |

A y B se parecen. C y D también. Para el motor, un sitio que no deja entrar vale casi lo mismo que no tener sitio.

Cuando una empresa de cohorte A sí entra, queda más arriba. La mediana de puesto es 2. El 28% de esas menciones es el primer lugar. En D, la mediana es 3 y solo el 16% es primero.

Tener web en el censo (1.284 empresas) da un 23% de aparición. No tenerla (964), un 9%.

## 04 Una lista corta se come la respuesta

En cada rubro, tres o cinco nombres se llevan una parte desproporcionada de las menciones.

| Rubro | Más nombrada | Menciones | Del rubro | Segunda |
|---|---|---:|---:|---|
| Estética | Clínica Estética Présage | 116 | 12% | Armonización Facial, 61 |
| Dentales | Dentalessence | 98 | 11% | Biosmile, 47 |
| Abogados | Guyer & Regules | 64 | 8% | Hughes & Hughes, 41 |

Las cinco primeras de cada rubro se llevan entre el 26% y el 33% de las menciones.

162 empresas aparecen los tres días. 137 aparecen uno solo. La lista no es idéntica cada jornada, pero el núcleo se repite.

Tres nombres todavía ensucian el conteo: Implantes Dentales (32, sin web), Centro estético (31, sin web) y Armonización Facial (61, el nombre es el tratamiento). No cambian el corte A/B contra C/D. Sí inflan la sensación de "muchas marcas".

## 05 Los tres motores no hacen el mismo trabajo

| Motor | Respuestas con texto | Nombran a alguien del censo | Traen al menos un link |
|---|---:|---:|---:|
| ChatGPT | 270 / 270 | 252 / 270 | 257 / 270 |
| Gemini | 269 / 270 | 255 / 270 | 79 / 270 |
| AI Overview | 153 / 270 | 130 / 153 | 152 / 153 |

AI Overview no mostró recuadro en 117 de 270 prompts. En Uruguay eso pasa seguido. Gemini nombra casi siempre y cita poco, salvo en abogados (48 de 89).

Cuando hay links, no suelen ser la web de la pyme. De 5.018 citas, 1.676 van a google.com. Después Instagram, dentistas.uy, medicos.uy, lawzana.com y montevideo.gub.uy.

Solo 103 de las 298 empresas nombradas que tienen web vieron citado su propio dominio.

## 06 Qué no se puede decir

Esto es un cruce, no un ensayo clínico. Las marcas más conocidas suelen tener web abierta, más reseñas y más años en la ciudad. No separamos "tener sitio" de "ser conocida".

El censo incluye locales chicos, consultorios en un apartamento y nombres genéricos. El 83% que no entra no son 1.866 empresas "malas". Son el mercado real, del que la IA recita una fracción.

## Qué hacer con esto

Si tu pyme no aparece cuando alguien le pregunta a ChatGPT "un dentista en Pocitos" o "un abogado en Montevideo", el primer chequeo no es el blog ni PageSpeed. Es este, en orden:

1. Preguntale a ChatGPT, Gemini y Google (con AI Overview) lo que preguntaría un cliente. Anotá si te nombra, en qué puesto, y si cita tu dominio. Una sola vez no alcanza: en este estudio el núcleo se ve en tres días.
2. Abrí tu home en una ventana de incógnito y con un user agent de bot. Si Chrome entra y GPTBot no, para este censo quedás cerca de la cohorte C: 6% de aparición.
3. Si no tenés web, estás en el grupo del 9%. Una página que responda te pasa al grupo del 30%. No garantiza el primer lugar. Te saca del pozo.
4. No midas solo ChatGPT. Gemini te puede nombrar y no citarte. AI Overview puede no existir esa tarde. Son tres fotos, no una.
5. Si ya te nombran, mirá si citan tu dominio. En este censo, 2 de cada 3 nombradas con web no lo vieron citado. El nombre circula; el click, no.

## Preguntas frecuentes

¿Por qué ChatGPT no recomienda mi pyme?

Porque, en un mercado local, la IA recita una lista corta. En este censo de Montevideo, el 83% de las empresas no fue nombrada ni una vez en 810 respuestas. Tener un sitio que abre acompaña a entrar (30% contra 8%), pero no alcanza si el motor ya tiene tres o cinco nombres para ese rubro.

¿Tener web alcanza para aparecer en ChatGPT, Gemini o AI Overview?

No. Tener una web que responde pasa de 9% a 23% de aparición en este censo. Quedás en el grupo que el motor puede nombrar. El primer lugar se lo quedan pocas: Présage, Dentalessence, Guyer & Regules.

¿Google AI Overview sirve para medir visibilidad GEO en Uruguay?

A medias. En este estudio no mostró recuadro en 117 de 270 prompts. Cuando aparece, casi siempre cita links. Para Uruguay, ChatGPT y Gemini son la foto más estable; AI Overview hay que anotarlo como "a veces no está".

¿El estudio vale para otra ciudad?

El patrón (lista corta, web que abre vs web que no) se midió solo en Montevideo, en tres rubros. Valencia está en el diseño y no se corrió. No afirmamos que el 83% se repita en Madrid o en Buenos Aires.

## Cómo citar

Álvarez, S. (2026). Experimento 7: factores que hacen que una IA recomiende a una pyme. CreceRank. Censo de 2.248 empresas de Montevideo y 810 respuestas de ChatGPT, Gemini y Google AI Overview, 26 de septiembre a 1 de octubre de 2026.

CreceRank · Visibilidad en IA
