import { useEffect } from 'react'

/** Define o título da aba (e restaura o anterior ao sair) sem dependência nova. */
export function usePageTitle(title: string): void {
  useEffect(() => {
    const previous = document.title
    document.title = title ? `${title} | GasFlow` : 'GasFlow'
    return () => {
      document.title = previous
    }
  }, [title])
}
