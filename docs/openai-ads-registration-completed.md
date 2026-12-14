# OpenAI Ads: `registration_completed` al crear una cuenta

Fecha: 2026-10-22. Pixel ID: `NqrsnGQP2iuqYiCjzFcBP1` (el mismo que PixelYourSite en crecerank.com).

## Por qué no llegaba el evento

- El Measurement Pixel de OpenAI estaba instalado solo en el WordPress (crecerank.com) vía PixelYourSite. De ahí salían `page_viewed` y `openai::sdk_init`.
- La cuenta se crea en app.crecerank.com (React + FastAPI en Render), donde el pixel de OpenAI no existía y ningún código emitía `registration_completed`. PixelYourSite no ve ese dominio, así que no podía resolverlo.
- La conversión `lead_created` de Ads Manager no la alimentaba nadie.

## Solución (mismo patrón que Meta CAPI + pixel)

1. **Servidor (fuente de verdad):** `app/integrations/openai_capi.py` manda `registration_completed` (`data.type: customer_action`, `action_source: web`) a `POST https://bzr.openai.com/v1/events?pid=<pixel>` con `Authorization: Bearer <OPENAI_ADS_CONVERSIONS_API_KEY>`. Solo se llama cuando la cuenta quedó insertada; corre en un hilo y nunca rompe el alta.
2. **Navegador (dedupe + atribución):** `frontend/src/utils/openaiPixel.js` carga el snippet oficial una sola vez (`oaiq("init", { pixelId })`) y dispara `oaiq("measure", "registration_completed", { type: "customer_action" }, { event_id })` solo con el `event_id` que devolvió el backend. Así el pixel captura `oppref`/`obref` y OpenAI deduplica contra el evento del servidor.
3. **Event id estable:** `signup_<user_id>` en ambos lados. OpenAI deduplica por Pixel ID + nombre de evento + id y se queda con el primero, así que recargar la pantalla de éxito, reintentar el callback o volver a iniciar sesión no suma conversiones. En el navegador además hay guard en `sessionStorage`.
4. **Intentos fallidos:** token inválido o vencido, email ya registrado, contraseña corta o error de `register_user` devuelven 400 antes de llegar al envío. En el OAuth de Google solo se emite cuando `created` es `True`.
5. **Clic del anuncio:** el front lee las cookies `__oppref` y `__obref` del pixel y las manda en `complete-signup`; el backend usa esas o las del request (`oppref` a nivel de evento, `obref` dentro de `user`). Google OAuth toma las cookies del request del callback.

## Archivos

| Archivo | Cambio |
|---|---|
| `app/integrations/openai_capi.py` | Nuevo. Cliente de la Conversions API, `registration_event_id`, `schedule_registration_completed`, lectura de cookies. |
| `app/auth/routes.py` | `CompleteSignupBody` acepta `oai_oppref`/`oai_obref`; helper `_schedule_openai_registration`; se llama en `complete_signup` (devuelve `openai_event_id`) y en `auth_callback` cuando la cuenta es nueva (añade `cr_oeid` al redirect). |
| `frontend/src/utils/openaiPixel.js` | Nuevo. Init único del SDK, `trackRegistrationCompleted`, `readOpenAiCookies`. |
| `frontend/src/main.jsx` | `initOpenAiPixel()` junto a Meta y Google. |
| `frontend/src/api.js` | `completeSignup` envía `oai_oppref`/`oai_obref`. |
| `frontend/src/pages/SetPassword.jsx` | Dispara el evento con `user.openai_event_id` tras el alta por email. |
| `frontend/src/App.jsx` | Lee `cr_oeid` tras el alta con Google, dispara y limpia la URL. |
| `tests/test_openai_capi.py` | Payload oficial, id estable, sin clave no envía, errores HTTP/red, reintento con mismo id, `validate_only`. |
| `tests/test_auth_signup_openai_event.py` | Ruta `complete-signup`: alta ok = 1 evento; duplicado, token malo, contraseña corta y fallo de registro = 0; fallo de OpenAI no rompe el alta. |
| `frontend/src/utils/openaiPixel.test.js` | Init único, no dispara sin id, una vez por id, sobrevive recarga, cookies. |
| `render.yaml`, `DEPLOY_RENDER.md` | Variable `OPENAI_ADS_CONVERSIONS_API_KEY` documentada. |

`page_viewed`, el consentimiento y el resto de pixels (Meta, GA4, Google Ads, PostHog) quedan como estaban. No se tocó PixelYourSite.

## Variables de entorno (Render, Web Service)

- `OPENAI_ADS_CONVERSIONS_API_KEY` (obligatoria para el envío servidor): Ads Manager → Conversions → API keys. Nunca al build del front ni a logs.
- `OPENAI_ADS_PIXEL_ID` (opcional, default el de PixelYourSite).
- `OPENAI_ADS_VALIDATE_ONLY=1` (opcional): valida el payload sin guardar el evento. Útil para el primer deploy.

Sin la clave, el backend no envía nada pero igual devuelve el `event_id`, así que el pixel del navegador sigue registrando la conversión (sin dedupe servidor).

## Pendiente manual

1. Cargar `OPENAI_ADS_CONVERSIONS_API_KEY` en Render y desplegar el backend y el front (sin autorización no se desplegó nada).
2. Hacer un alta de prueba real y comprobar en Ads Manager → Conversions → eventos recientes (o `GET https://api.ads.openai.com/v1/conversions/events?pid=NqrsnGQP2iuqYiCjzFcBP1`) que llega `registration_completed` con `source_url` de app.crecerank.com, canal `pixel_sdk` (navegador) y `server_to_server` (CAPI), un solo evento con id `signup_<user_id>`.
3. En Ads Manager crear o elegir el conversion event setting de `registration_completed` y adjuntarlo a las campañas. `lead_created` no se alimenta desde la app: dejarlo solo si lo usa otro formulario.
4. Atribución cross-dominio: el pixel guarda `oppref` en una cookie de crecerank.com. Si esa cookie no es visible en app.crecerank.com, el clic solo se atribuye por `obref`/matching de email. Alternativa: que el CTA del sitio reenvíe `?oppref=` a la app (el pixel de la app lo captura solo).
