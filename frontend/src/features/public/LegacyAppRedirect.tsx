import { Navigate, useLocation } from 'react-router-dom'

/**
 * Compatibilidade da reorganização de rotas (Sprint 2.2): URLs internas
 * antigas (ex.: `/orders/123?x=1#y`) viram `/app/orders/123?x=1#y`,
 * preservando path, query e hash.
 */
export function LegacyAppRedirect() {
  const location = useLocation()
  return <Navigate to={`/app${location.pathname}${location.search}${location.hash}`} replace />
}
