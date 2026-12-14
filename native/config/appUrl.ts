import {Platform} from 'react-native';

/**
 * URL que carga el WebView.
 * - Debug (__DEV__): Vite local (frontend en :5173)
 * - Release: producción
 */
const WEB_APP_ORIGIN = __DEV__
  ? 'http://localhost:5173'
  : 'https://app.crecerank.com';

function nativePlatformQuery(): string {
  if (Platform.OS === 'ios') return 'ios';
  if (Platform.OS === 'android') return 'android';
  return 'macos';
}

const nativeQuery = nativePlatformQuery();

export const WEB_APP_URL = `${WEB_APP_ORIGIN}/?crece_native=${nativeQuery}`;

/**
 * UA completo en iOS/iPad: iPadOS 13+ usa Macintosh por defecto y Review
 * puede clasificar la shell como Mac (cobro web). Forzamos iPhone/iPad + sufijo.
 */
export const WEBVIEW_USER_AGENT =
  Platform.OS === 'ios'
    ? Platform.isPad
      ? 'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 CreceRankNative-iOS/1.0'
      : 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 CreceRankNative-iOS/1.0'
    : undefined;

/** User-Agent suffix para detectar la app nativa en la SPA (fallback al query). */
export const WEBVIEW_USER_AGENT_SUFFIX =
  Platform.OS === 'ios'
    ? 'CreceRankNative-iOS/1.0'
    : Platform.OS === 'android'
      ? 'CreceRankNative-Android/1.0'
      : 'CreceRankNative/1.0';

function persistNativeKindJs(kind: 'ios' | 'android' | 'macos'): string {
  const iap = kind === 'ios' ? 'window.__CRECE_APPLE_IAP__=true;' : 'window.__CRECE_APPLE_IAP__=false;'
  if (kind === 'macos') {
    return `try{localStorage.setItem('cr_native_app_v1','macos');sessionStorage.setItem('cr_native_app_v1','macos');localStorage.setItem('cr_macos_app_v1','1');sessionStorage.setItem('cr_macos_app_v1','1');}catch(e){};window.__CRECE_NATIVE_APP__='macos';window.__CRECE_MACOS_APP__=true;${iap}true;`;
  }
  return `try{localStorage.setItem('cr_native_app_v1','${kind}');sessionStorage.setItem('cr_native_app_v1','${kind}');localStorage.removeItem('cr_macos_app_v1');sessionStorage.removeItem('cr_macos_app_v1');}catch(e){};window.__CRECE_NATIVE_APP__='${kind}';${iap}true;`;
}

/** Persistir antes del bundle SPA: evita paywall Polar si React tarda en montar. */
export const INJECTED_NATIVE_JS =
  Platform.OS === 'ios'
    ? persistNativeKindJs('ios')
    : Platform.OS === 'android'
      ? persistNativeKindJs('android')
      : persistNativeKindJs('macos');
