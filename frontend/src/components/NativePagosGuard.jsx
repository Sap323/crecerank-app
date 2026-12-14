import { Navigate } from 'react-router-dom'
import { isAppleIapApp, isIosApp } from '../utils/nativeApp.js'

/** Builds iOS sin StoreKit: no hay pantalla de pagos. Con IAP, /pagos es la compra de Apple. */
export default function NativePagosGuard({ children }) {
  if (isIosApp() && !isAppleIapApp()) {
    return <Navigate to="/perfil" replace />
  }
  return children
}
