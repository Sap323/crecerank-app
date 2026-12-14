---
title: "Tener 200 páginas no te hace aparecer en ChatGPT. Contamos 362 sitemaps"
slug: doscientas-paginas-chatgpt-experimento-9
excerpt: "El tramo que más entra es 10 a 49 URLs, casi todas landings de servicio. En los sitemaps de 200+, solo el 14% es blog. El resto es CMS, turnos y tienda."
date: 2026-10-02
experiment: 9
---

# Tener 200 páginas no te hace aparecer en ChatGPT. Contamos 362 sitemaps

Experimento GEO · Cantidad de páginas, blogs y menciones en IA

Octubre 2026 · Estudio propio · 362 sitemaps leídos · Montevideo

La hipótesis del Experimento 9 era que más páginas (sobre todo más blog) te hacen más visible en ChatGPT, Gemini y AI Overview. Contamos las URLs del sitemap de las empresas con web y después abrimos 362 sitemaps para ver qué eran esas URLs. El tramo que más entra tiene entre 10 y 49 direcciones. Pasar de 200 no suma. Y la mayoría de esas 200 no son artículos.

Lic. Sebastián Álvarez · CreceRank / Ranker Studio

## En una línea

Un sitio chico con landings de servicio entra más que un sitemap inflado. "200 páginas" en este censo suele ser turnos, productos y rutas de CMS, no 200 posts.

## Resumen

- Sitemap en 0 URLs: 11% nombradas (407 sitios). De 10 a 49 URLs: 39% (117 sitios).
- De 50 a 199: 29%. De 200 para arriba: 29% (38 sitios en el conteo original; 32% en los 44 sitemaps que pudimos releer).
- Mediana de URLs: 10 en las nombradas, 0 en las que no.
- En los sitemaps de 200+, el 14% de las URLs es blog o noticia. El 34% es una landing de un segmento. El 40% es otra ruta de CMS, agenda o tienda.
- Tener al menos un post: 39% de aparición contra 31% sin blog. 80 posts o más llega al 73%, pero son 15 marcas grandes.
- 8 o más landings de servicio: 56% nombradas (27 sitios). Cero landings de servicio: 32%.

## 01 Cómo lo medimos

Misma recolección que los Experimentos 7 y 8. Acá la unidad es la empresa con web.

En la ronda 1 de sitios el servidor pidió `/sitemap.xml`. Si era un índice, bajó hasta 8 hijos. Guardamos el número de URLs, no el tipo.

Eso deja un hueco: 568 de 1.284 webs no expusieron sitemap. El conteo "0 URLs" es "el archivo no listó páginas", no "el sitio no tiene contenido".

El 2 de octubre releímos 1.180 orígenes y clasificamos las URLs de 362 sitemaps que devolvieron locs. Las reglas son de ruta, no de lectura humana:

- blog o noticia: `/blog`, `/nota`, `/noticias`, `/articulo`, `/prensa`, o fecha tipo `/2024/06/`
- servicio o tratamiento: `/servicios`, `/implantes`, `/ortodoncia`, `/familia`, y equivalentes
- landing de un segmento: una sola carpeta (`/brackets`, `/divorcio`)
- tienda, contacto, equipo, legal, taxonomía, otra ruta de CMS

El tope por sitio fue 800 URLs. Un Weibook o un WooCommerce grande se corta ahí.

La mención es la de las 810 respuestas del Experimento 7.

| Pieza | Dato |
|---|---|
| Empresas con web | 1.284 |
| Con sitemap numérico en ronda 1 | 716 (0 o más URLs) |
| Sin sitemap legible | 568 |
| Sitemaps releídos y clasificados | 362 |
| Menciones | las 2.634 del Experimento 7 |

## 02 El salto está entre cero y unas pocas decenas

| URLs en el sitemap (ronda 1) | Sitios | Nombradas al menos una vez | Menciones por empresa |
|---|---:|---:|---:|
| Sin sitemap | 568 | 27,6% | 2,23 |
| 0 | 407 | 10,6% | 0,50 |
| 1-9 | 106 | 25,5% | 1,49 |
| 10-49 | 117 | 39,3% | 4,30 |
| 50-199 | 48 | 29,2% | 1,69 |
| 200+ | 38 | 28,9% | 3,13 |

```mermaid
xychart-beta
    title "Porcentaje nombrado según URLs del sitemap"
    x-axis ["Sin sitemap", "0", "1-9", "10-49", "50-199", "200+"]
    y-axis "Nombradas (%)" 0 --> 45
    bar [27.6, 10.6, 25.5, 39.3, 29.2, 28.9]
```

El pozo es el 0. El techo, en esta foto, es 10-49. Después el porcentaje baja y no vuelve a subir.

Adentro de la cohorte A (web que abre) el mismo corte se sostiene: sitemap en 0 da 18% de aparición; 10-49 da 40%.

"Sin sitemap" no es un desastre. Muchas nombradas no publican el XML y igual entran. El archivo es un proxy, no el contenido.

## 03 Qué hay dentro de esas 200 URLs

En los 44 sitemaps de 200+ que pudimos clasificar, la mezcla no es un blog:

| Tipo de URL | En 10-49 | En 200+ |
|---|---:|---:|
| Blog o noticia | 12% | 14% |
| Landing de un segmento | 41% | 34% |
| Otra ruta de CMS | 25% | 40% |
| Tienda | 1% | 7% |
| Home, equipo, contacto | el resto | el resto |

Los 200+ que no entran se ven así:

- MiVet: 401 productos (es una veterinaria que cayó en el censo dental)
- Agendas Weibook y AgendaPro: 800 turnos o slots
- Vev: 800 landings de un segmento, sin blog
- Maru Beauty: 800 rutas de CMS

Los 200+ que sí entran a veces tienen un blog de verdad (Avril, 215 posts; Pérez del Castillo, 395). A veces no: Biosmile entra 47 veces con 373 URLs y 0 posts. Son landings repetidas. El Colegio de Abogados entra con 678 noticias de colegio, no de un estudio.

## 04 El blog ayuda un poco. Las landings de servicio, más

| Señal en el sitemap | Sitios | Nombradas |
|---|---:|---:|
| Al menos 1 URL de blog | 145 | 38,6% |
| Sin blog | 217 | 30,9% |
| 80+ posts | 15 | 73,3% |
| 0 landings de servicio | 238 | 31,5% |
| 8 o más landings de servicio | 27 | 55,6% |

Tener un post no te cambia la liga. Tener 80 sí se asocia a entrar, y el grupo es chico y famoso: colegios, estudios grandes, clínicas que ya son marca.

Ocho páginas de servicio (`/implantes`, `/ortodoncia`, `/laboral`) cortan más limpio que inflar el XML. El n es 27, no una ley. Va en la misma dirección que el tramo 10-49.

Los hijos del sitemap que ya habíamos guardado en septiembre dicen lo mismo: un `post-sitemap.xml` aparece en el 43% de las nombradas de ese recorte; solo `page-sitemap.xml`, en el 27%.

## 05 Lo que estábamos contando, con nombre

El número del experimento es "locs del sitemap.xml". No es "artículos que escribió un humano este año".

Cemei Estética entra 55 veces con 14 URLs y 2 posts. Punto Odontológico Cordón, 26 veces con 20 URLs y 0 posts. Odontoplace, 17 veces con 22 URLs y 9 de servicio.

Eso es un sitio de pyme: home, servicios, contacto, a lo sumo un par de notas. Es el perfil que más se parece al 39% del tramo 10-49.

Un sitemap de 800 líneas de Weibook no es "autoridad temática". Es un calendario.

## Qué hacer con esto

1. Publicá las páginas que un cliente buscaría por servicio, con URL propia. Ortodoncia, implantes, divorcio, medicina estética facial. En este censo, 8 o más de esas landings se asocian al 56% de aparición.
2. No persigas 200 URLs. El tramo 10-49 es el más alto. El 200+ no lo pasa, y buena parte es ruido.
3. Si vas a tener blog, que sean notas de verdad, no un índice de turnos. El salto grande aparece en 80+ posts, y esas son marcas que ya existen fuera del sitemap.
4. Si tu sitemap lista productos, slots o tags, no lo uses como KPI de GEO. Contá a mano las URLs que son página de servicio o artículo.
5. No te asustes si no tenés sitemap. 568 sitios no lo expusieron y el 28% igual fue nombrado. Primero que la home abra (Experimento 7). Después, unas decenas de landings.

## Preguntas frecuentes

¿Tener más páginas mejora el GEO?

En este censo, no de forma lineal. 0 URLs en el sitemap se asocia al 11% de aparición. 10 a 49 URLs, al 39%. 200 o más, al 29%. Más cantidad, después de un puñado de landings, no empuja la mención.

¿Importa más el blog o las páginas de servicio?

Las páginas de servicio cortan más limpio en esta muestra: 8 o más landings, 56% nombradas. Tener blog pasa de 31% a 39%. Un blog enorme (80+ posts) llega al 73%, con solo 15 sitios, casi todos marcas grandes.

¿Qué estábamos contando cuando decíamos "páginas"?

URLs del sitemap.xml. En los sitios de 200+, el 14% era blog o noticia. El resto era landing corta, CMS, tienda o agenda. No eran 200 artículos.

¿Sirve inflar el sitemap con tags y fichas?

No vimos que eso ayude. Los 200+ que no entran están llenos de productos, turnos y rutas profundas. Los que sí entran con pocas URLs (Cemei, Punto Odontológico, Odontoplace) parecen un sitio de pyme, no un catálogo.

## Cómo citar

Álvarez, S. (2026). Experimento 9: cantidad de páginas, tipo de URL y menciones en IA. CreceRank. Conteos de sitemap de 1.284 webs de Montevideo y clasificación de 362 sitemaps, cruzados con 810 respuestas de ChatGPT, Gemini y Google AI Overview.

CreceRank · Visibilidad en IA
