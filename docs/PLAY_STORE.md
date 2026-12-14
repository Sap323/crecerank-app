# Publicar CreceRank en Google Play

Package name (definitivo): **`com.crecerank.app`**

## 1. Crear la app en Play Console

1. [Google Play Console](https://play.google.com/console) → **Create app**
2. **Package name:** `com.crecerank.app` (no se puede cambiar después)
3. Completar el cuestionario inicial (app, no juego; gratis; suscripción fuera de la app en app.crecerank.com)

## 2. Keystore de subida (una sola vez)

**Java:** macOS `/usr/bin/keytool` no funciona. Usá el JDK de Android Studio:

```bash
source native/android/scripts/use-java.sh
java -version   # debe mostrar OpenJDK 21
```

Guardá el keystore en un lugar seguro. Si lo perdés, no podrás actualizar la app.

```bash
mkdir -p native/android/keystores
keytool -genkeypair -v \
  -keystore native/android/keystores/crecerank-upload.jks \
  -alias crecerank-upload \
  -keyalg RSA -keysize 2048 -validity 10000 \
  -storetype JKS
```

Copiá el ejemplo y completá:

```bash
cp native/android/keystore.properties.example native/android/keystore.properties
# editar passwords y rutas
```

`keystore.properties` y `*.jks` están en `.gitignore`.

## 3. Probar en emulador o dispositivo

```bash
cd native
npm install
npm run android
```

Abrí **`native/android`** en Android Studio si falta el SDK.

## 4. Generar el AAB (Android App Bundle)

Google Play **solo acepta AAB**, no APK.

```bash
cd native/android
./gradlew bundleRelease
```

Salida:

`native/android/app/build/outputs/bundle/release/app-release.aab`

## 5. Subir el build

### Opción A — Play Console (manual, recomendada la primera vez)

1. Play Console → tu app → **Testing → Internal testing** (o Production cuando estés listo)
2. **Create new release** → subir `app-release.aab`
3. Notas de la versión → **Save** → **Review release**

### Opción B — fastlane

```bash
cd fastlane/android
bundle install
export GOOGLE_PLAY_JSON_KEY=/ruta/a/service-account.json   # opcional
bundle exec fastlane build_release
bundle exec fastlane upload_internal aab:/ruta/al/app-release.aab
```

## 6. Completar lo que Play exige para revisión

Sin esto no publican, aunque el AAB esté subido:

| Requisito | Dónde / qué poner |
|-----------|-------------------|
| **Ficha de Play Store** | Título, descripción corta y larga (es-419 + en-US en `fastlane/android/metadata/` o manual en consola) |
| **Icono 512×512** | Gráficos del listado |
| **Gráfico destacado 1024×500** | Gráficos del listado |
| **Mín. 2 capturas de teléfono** | Subir manualmente en consola (2 screenshots del dashboard bastan) |
| **Política de privacidad** | `https://crecerank.com/politicas-de-privacidad/` |
| **Clasificación de contenido** | Cuestionario en Play Console |
| **Público objetivo** | Edad / audiencia |
| **Seguridad de los datos** | Formulario Data safety (datos de cuenta, analytics, etc.) |

Metadata por fastlane (solo texto):

```bash
cd fastlane/android
bundle exec fastlane upload_metadata
```

## 7. Flujo recomendado hasta producción

1. **Internal testing** → instalá con testers
2. Verificá login, WebView y navegación
3. **Closed testing** (opcional)
4. **Production** → enviar a revisión

## Versiones

En `native/android/app/build.gradle`:

- `versionCode` — entero que **sube en cada upload** (1, 2, 3…)
- `versionName` — visible al usuario (`1.0`, `1.1`, …)

## Package name

Usá **`com.crecerank.app`** en Play Console al crear la app. Coincide con iOS y con `applicationId` del proyecto.
