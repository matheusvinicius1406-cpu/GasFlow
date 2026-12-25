// @ts-nocheck
"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
/**
 * Preload — ponte segura entre renderer (React) e main process.
 * contextIsolation: o renderer não tem acesso a Node; só a esta API.
 *
 * A UI viva é o React servido pelo FastAPI (o main faz
 * `mainWindow.loadURL(backendUrl())`). O renderer antigo
 * (`desktop/dist/renderer`, nunca carregado) foi removido, e com ele os
 * canais IPC que só ele usava — a ponte abaixo é exatamente o que o
 * renderer vivo consome (verificado pelo guard `tests/test_app_integrity.py`).
 */
Object.defineProperty(exports, "__esModule", { value: true });
const electron_1 = require("electron");
function subscribe(channel, callback) {
    const listener = (_event, ...args) => callback(...args);
    electron_1.ipcRenderer.on(channel, listener);
    return () => electron_1.ipcRenderer.removeListener(channel, listener);
}
const api = {
    // Fluxo nativo do Desktop: sinaliza sessão segura (token no main/cofre,
    // nunca em localStorage) e permite ao renderer vivo obter/renovar/encerrar
    // a sessão sem conhecer detalhes de armazenamento.
    desktopSession: true,
    getSessionToken: () => electron_1.ipcRenderer.invoke("auth:desktop-session-token"),
    desktopRefreshSession: () => electron_1.ipcRenderer.invoke("auth:desktop-refresh"),
    desktopLogout: () => electron_1.ipcRenderer.invoke("auth:desktop-logout"),
    // Notas de compra: PDF via printToPDF em janela offscreen
    exportPdf: (html, filename) => electron_1.ipcRenderer.invoke("purchase:export-pdf", { html, filename }),
    // F9: relatórios — printToPDF da view atual (gráficos já renderizados)
    exportCurrentViewPdf: () => electron_1.ipcRenderer.invoke("reports:export-pdf"),
    // Impressão (F10.7): impressoras instaladas, escolha, estado e teste.
    // Só existem dentro do Electron — no navegador `gasflow` não é exposto.
    printerList: () => electron_1.ipcRenderer.invoke("printer:list"),
    printerSetName: (name) => electron_1.ipcRenderer.invoke("settings:setPrinterName", name),
    printerStatus: () => electron_1.ipcRenderer.invoke("printer:status"),
    printerTest: () => electron_1.ipcRenderer.invoke("printer:test"),
    // Credencial de serviço (device/print/relay) — emitida pelo administrador
    // e gravada no cofre DPAPI do main process.
    serviceKeySet: (kind, key) => electron_1.ipcRenderer.invoke("settings:setServiceKey", { kind, key }),
    // Sessão (P0 3.6): o renderer reporta o token pós-login e sinaliza
    // mudanças (logout/change-password) para o gate de permissões IPC.
    reportSessionToken: (token) => electron_1.ipcRenderer.invoke("auth:session-token", token),
    notifySessionChanged: () => electron_1.ipcRenderer.invoke("auth:session-changed"),
};
electron_1.contextBridge.exposeInMainWorld("gasflow", api);
/**
 * Auto-update — exposto separadamente (window.gasflowUpdater).
 * No navegador (dev fora do Electron) `gasflowUpdater` não existe.
 */
const updaterApi = {
    check: () => electron_1.ipcRenderer.invoke("update:check"),
    install: () => electron_1.ipcRenderer.invoke("update:install"),
    getState: () => electron_1.ipcRenderer.invoke("update:state"),
    info: () => electron_1.ipcRenderer.invoke("update:info"),
    onStateChange: (cb) => subscribe("update:state", cb),
};
electron_1.contextBridge.exposeInMainWorld("gasflowUpdater", updaterApi);
/**
 * Splash + login nativo (página local do main process). Superfície mínima e
 * allowlisted; o renderer da página local não recebe Node nem funções extras.
 */
const shellApi = {
    getState: () => electron_1.ipcRenderer.invoke("shell:state"),
    retry: () => electron_1.ipcRenderer.invoke("shell:retry"),
    login: (username, password) => electron_1.ipcRenderer.invoke("shell:login", { username, password }),
    quit: () => electron_1.ipcRenderer.invoke("shell:quit"),
    onState: (cb) => subscribe("shell:state-changed", cb),
};
electron_1.contextBridge.exposeInMainWorld("gasflowShell", shellApi);
//# sourceMappingURL=index.js.map