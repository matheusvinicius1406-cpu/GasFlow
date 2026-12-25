import { contextBridge, ipcRenderer } from 'electron'

/**
 * Superfície mínima exposta ao renderer. Nenhum canal genérico, nenhum
 * acesso a Node, nenhuma credencial. Tudo passa por canais fixos.
 */
const api = {
  getStatus: () => ipcRenderer.invoke('server:status'),
  getOverview: () => ipcRenderer.invoke('server:overview'),
  getDiagnostics: () => ipcRenderer.invoke('server:diagnostics'),
  getConfig: () => ipcRenderer.invoke('server:config:get'),
  setConfig: (config: { baseUrl: string }) =>
    ipcRenderer.invoke('server:config:set', config),
  getAuthStatus: () => ipcRenderer.invoke('server:auth:status'),
  login: (credentials: { username: string; password: string }) =>
    ipcRenderer.invoke('server:auth:login', credentials),
  logout: () => ipcRenderer.invoke('server:auth:logout'),
  getAuditLog: (limit = 50) => ipcRenderer.invoke('server:audit:list', { limit }),
}

contextBridge.exposeInMainWorld('gasflowServer', api)

export type GasFlowServerBridge = typeof api
