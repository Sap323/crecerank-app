export const CHATGPT_AD_CAPTURE_VERSION = '0.1.18'
export const CHATGPT_AD_CAPTURE_ZIP_ORIGIN = 'https://crecerank.onrender.com'

export function chatgptAdCaptureZipUrl(version = CHATGPT_AD_CAPTURE_VERSION) {
  const v = encodeURIComponent(String(version || CHATGPT_AD_CAPTURE_VERSION))
  return `${CHATGPT_AD_CAPTURE_ZIP_ORIGIN}/chatgpt-ad-capture.zip?v=${v}&pack=src`
}

export function chatgptAdCaptureVersionUrl() {
  return `${CHATGPT_AD_CAPTURE_ZIP_ORIGIN}/chatgpt-ad-capture/version`
}
