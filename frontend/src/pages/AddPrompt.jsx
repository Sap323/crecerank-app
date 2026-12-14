import { Navigate } from 'react-router-dom'

/**
 * Ruta legada /prompts/agregar: el alta de prompts vive en /prompts (modal).
 */
export default function AddPrompt() {
  return <Navigate to="/prompts?openAdd=1" replace />
}
