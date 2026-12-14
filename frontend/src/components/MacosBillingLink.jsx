import { openWebBilling } from '../utils/macosApp.js'

/**
 * CTA de trial/plan: en macOS abre la web; en browser usa NavLink vía children render prop.
 */
export default function MacosBillingLink({ className, children, onNavigate }) {
  return (
    <button
      type="button"
      className={className}
      onClick={() => {
        onNavigate?.()
        openWebBilling()
      }}
    >
      {children}
    </button>
  )
}
