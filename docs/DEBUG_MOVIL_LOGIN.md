# Ver errores de login en el celular (Chrome / producción)

## 1. Mirá la URL después de volver de Google

Si el login falla, el backend suele redirigir al front con query, por ejemplo:

- `?error=access_denied`
- `?error=schema`
- `?error=callback`
- `?error=database`

Anotá **toda** la barra de direcciones al volver a la app.

## 2. Android + Chrome en la PC (depuración remota)

1. En el **celular**: Ajustes → Opciones de desarrollador → **Depuración USB** (activada).
2. Conectá el celular por USB a la PC.
3. En **Chrome de la PC**: abrí `chrome://inspect` → **Inspect** en la pestaña del celular.
4. Ahí tenés **Console**, **Network** (filtrá por `auth`, `fetch`) y podés ver **401**, **CORS**, cookies bloqueadas, etc.

## 3. iPhone + Safari en Mac

1. **iPhone**: Ajustes → Safari → Avanzado → **Inspector web** (activado).
2. **Mac**: Safari → Preferencias → Avanzado → “Mostrar menú Desarrollo”.
3. Conectá por USB o misma red; en el Mac: menú **Desarrollo** → [tu iPhone] → elegí la pestaña.

## 4. Sin cable: captura en el celular

- **Chrome Android**: menú → **Compartir** no sirve para logs; usá **chrome://inspect** o una app tipo **Eruda** (solo dev).
- **Screenshots** de pantalla de error + **hora aproximada** → buscá la misma hora en **Logs** del backend en Render.

## 5. Logs del backend (Render)

En **CreceRank-Backend** → **Logs**, filtrá por:

- `/auth/callback`
- `/auth/login`
- `OAuth`, `401`, `session`

Si usás **front y API en dominios distintos**, en **incógnito** o en algunos móviles las cookies cross-site pueden bloquearse; la solución estable es **mismo origen** (API sirviendo el `dist` con `SERVE_SPA_DIR`). Ver `docs/DEPLOY_RENDER.md`.

## 6. Probar el API desde la PC

```bash
curl -sS "https://crecerank.onrender.com/health"
```

Login requiere cookie de sesión; el diagnóstico móvil casi siempre es **Network + URL con `?error=`** o **Remote debugging**.
