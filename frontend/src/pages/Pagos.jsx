import { Navigate, useSearchParams } from 'react-router-dom'
import { profilePaymentsPath } from '../utils/profilePaymentsNav.js'

/** Redirige /pagos al tab Pagos dentro de Perfil (compatibilidad con enlaces antiguos). */
export default function Pagos() {
  const [searchParams] = useSearchParams()
  const reason = searchParams.get('reason')
  const to = profilePaymentsPath(reason ? { reason } : {})
  return <Navigate to={to} replace />
}
