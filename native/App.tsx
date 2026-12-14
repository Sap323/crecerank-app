/**
 * CreceRank native shell — full-screen WebView to the web app.
 *
 * @format
 */

import {useCallback, useRef, useState} from 'react';
import {ActivityIndicator, Linking, NativeModules, Platform, StyleSheet, Text, View} from 'react-native';
import {WebView} from 'react-native-webview';
import type {ShouldStartLoadRequest} from 'react-native-webview/lib/WebViewTypes';
import {
  INJECTED_NATIVE_JS,
  WEBVIEW_USER_AGENT,
  WEBVIEW_USER_AGENT_SUFFIX,
  WEB_APP_URL,
} from './config/appUrl';
import {shouldOpenInSystemBrowser, isBillingUrl} from './utils/externalBrowser';

type OpenExternalMessage = {
  type: 'openExternal';
  url: string;
};

type IapMessage = {
  type: 'iap';
  action?: string;
  requestId?: string;
  productId?: string;
  appAccountToken?: string;
};

const CreceRankIAP = NativeModules.CreceRankIAP as
  | {
      getProducts: () => Promise<unknown>;
      purchase: (productId: string, appAccountToken: string) => Promise<unknown>;
      restore: () => Promise<unknown>;
      currentEntitlements: () => Promise<unknown>;
      showManageSubscriptions: () => Promise<unknown>;
    }
  | undefined;

function deliverIap(webRef: {current: WebView | null}, payload: Record<string, unknown>) {
  const json = JSON.stringify(payload).replace(/</g, '\\u003c');
  webRef.current?.injectJavaScript(
    `window.dispatchEvent(new CustomEvent('crece-iap',{detail:${json}})); true;`,
  );
}

function openInBrowser(url: string) {
  void Linking.openURL(url).catch(() => {
    /* el usuario puede pegar la URL manualmente */
  });
}

function App() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const initialLoadDone = useRef(false);
  const webRef = useRef<WebView>(null);

  const handleIap = useCallback(
    async (data: IapMessage) => {
      const requestId = data.requestId;
      if (Platform.OS !== 'ios' || !CreceRankIAP) {
        deliverIap(webRef, {
          requestId,
          ok: false,
          code: 'iap_unavailable',
          message: 'In-App Purchase no está disponible en esta versión.',
        });
        return;
      }
      try {
        if (data.action === 'products') {
          const products = await CreceRankIAP.getProducts();
          deliverIap(webRef, {requestId, ok: true, products});
          return;
        }
        if (data.action === 'purchase') {
          const result = await CreceRankIAP.purchase(data.productId || '', data.appAccountToken || '');
          deliverIap(webRef, {requestId, ok: true, ...(result as Record<string, unknown>)});
          return;
        }
        if (data.action === 'restore') {
          const result = await CreceRankIAP.restore();
          deliverIap(webRef, {requestId, ok: true, ...(result as Record<string, unknown>)});
          return;
        }
        if (data.action === 'entitlements') {
          const result = await CreceRankIAP.currentEntitlements();
          deliverIap(webRef, {requestId, ok: true, ...(result as Record<string, unknown>)});
          return;
        }
        if (data.action === 'manage') {
          const result = await CreceRankIAP.showManageSubscriptions();
          deliverIap(webRef, {requestId, ok: true, ...(result as Record<string, unknown>)});
          return;
        }
        deliverIap(webRef, {requestId, ok: false, code: 'iap_unknown'});
      } catch (err) {
        const message = err instanceof Error ? err.message : 'No se pudo completar la compra.';
        deliverIap(webRef, {requestId, ok: false, code: 'iap_failed', message});
      }
    },
    [],
  );

  const hideLoadingOverlay = useCallback(() => {
    initialLoadDone.current = true;
    setLoading(false);
  }, []);

  const handleShouldStartLoad = useCallback((request: ShouldStartLoadRequest) => {
    const nextUrl = request.url || '';
    if (Platform.OS === 'ios' && isBillingUrl(nextUrl)) {
      return false;
    }
    if (shouldOpenInSystemBrowser(nextUrl, WEB_APP_URL, Platform.OS)) {
      openInBrowser(nextUrl);
      return false;
    }
    return true;
  }, []);

  const handleMessage = useCallback((event: {nativeEvent: {data: string}}) => {
    try {
      const data = JSON.parse(event.nativeEvent.data) as OpenExternalMessage & IapMessage & {type?: string};
      if (data?.type === 'webviewReady') {
        hideLoadingOverlay();
        return;
      }
      if (data?.type === 'iap') {
        void handleIap(data);
        return;
      }
      if (data?.type === 'openExternal' && typeof data.url === 'string') {
        if (Platform.OS === 'ios' && isBillingUrl(data.url)) {
          return;
        }
        openInBrowser(data.url);
      }
    } catch {
      /* mensaje no JSON o desconocido */
    }
  }, [handleIap, hideLoadingOverlay]);

  return (
    <View style={styles.container}>
      <WebView
        ref={webRef}
        source={{uri: WEB_APP_URL}}
        style={styles.webview}
        javaScriptEnabled
        domStorageEnabled
        sharedCookiesEnabled
        thirdPartyCookiesEnabled
        applicationNameForUserAgent={WEBVIEW_USER_AGENT_SUFFIX}
        {...(WEBVIEW_USER_AGENT ? {userAgent: WEBVIEW_USER_AGENT} : {})}
        setSupportMultipleWindows={false}
        {...(Platform.OS === 'ios'
          ? {contentInsetAdjustmentBehavior: 'never' as const}
          : {})}
        onShouldStartLoadWithRequest={handleShouldStartLoad}
        onMessage={handleMessage}
        injectedJavaScriptBeforeContentLoaded={INJECTED_NATIVE_JS}
        injectedJavaScript={`${INJECTED_NATIVE_JS}window.ReactNativeWebView?.postMessage(JSON.stringify({type:'webviewReady'})); true;`}
        onNavigationStateChange={navState => {
          if (!navState.loading) {
            hideLoadingOverlay();
          }
        }}
        onLoadStart={() => {
          if (!initialLoadDone.current) {
            setLoading(true);
          }
          setError(null);
        }}
        onLoadEnd={hideLoadingOverlay}
        onError={event => {
          hideLoadingOverlay();
          setError(event.nativeEvent.description || 'No se pudo cargar la app');
        }}
        onHttpError={event => {
          hideLoadingOverlay();
          setError(`HTTP ${event.nativeEvent.statusCode}`);
        }}
      />
      {loading && !error ? (
        <View style={styles.overlay}>
          <ActivityIndicator size="large" color="#2563eb" />
        </View>
      ) : null}
      {error ? (
        <View style={styles.overlay}>
          <Text style={styles.errorTitle}>Error al cargar</Text>
          <Text style={styles.errorText}>{error}</Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#ffffff',
  },
  webview: {
    flex: 1,
  },
  overlay: {
    ...StyleSheet.absoluteFillObject,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#ffffff',
    padding: 24,
  },
  errorTitle: {
    fontSize: 18,
    fontWeight: '600',
    marginBottom: 8,
    color: '#111827',
  },
  errorText: {
    fontSize: 14,
    textAlign: 'center',
    color: '#6b7280',
  },
});

export default App;
