import electronLog from "electron-log";

/**
 * Logger do main process: escreve em electron-log (arquivo em userData) e
 * espelha cada linha para o renderer via webContents (console de logs da UI).
 */

// Em execuções sem terminal (atalho, empacotado, processo pai encerrado), o
// stdout/stderr pode ser um pipe fechado. O console do Node emite EPIPE nesse
// caso e, sem tratamento, o Electron mostra "A JavaScript error occurred in
// the main process". O log em arquivo continua sendo gravado normalmente.
function silenceBrokenStream(stream: NodeJS.WriteStream | undefined): void {
  if (!stream || typeof stream.on !== "function") return;
  stream.on("error", (err: NodeJS.ErrnoException) => {
    if (err?.code === "EPIPE" || err?.code === "EIO" || err?.code === "ERR_STREAM_DESTROYED") return;
    // Erros de console nunca devem derrubar o processo principal.
  });
}
silenceBrokenStream(process.stdout);
silenceBrokenStream(process.stderr);

// Sem TTY não há console útil: desliga só o transporte de console do
// electron-log (o arquivo em userData permanece). Também protege contra uma
// exceção síncrona de console em qualquer ambiente.
const consoleTransport = electronLog.transports?.console as { writeFn?: (options: unknown) => void; level?: unknown } | undefined;
if (consoleTransport) {
  if (!process.stdout?.isTTY) consoleTransport.level = false;
  const originalWrite = consoleTransport.writeFn;
  if (typeof originalWrite === "function") {
    consoleTransport.writeFn = (options: unknown) => {
      try {
        originalWrite.call(consoleTransport, options);
      } catch {
        /* console indisponível: o arquivo de log já recebeu a linha */
      }
    };
  }
}
export type LogLevel = "info" | "warn" | "error";
type RendererSender = (channel: string, payload: { level: LogLevel; scope: string; message: string; ts: number }) => void;

let send: RendererSender | null = null;

/** Registra a função que entrega linhas ao renderer (chamado no webContents did-finish-load). */
export function setRendererSender(fn: RendererSender): void {
  send = fn;
}

export function logLine(level: LogLevel, scope: string, message: string): void {
  const text = `[${new Date().toISOString()}] [${scope}] ${message}`;
  if (level === "error") electronLog.error(text);
  else if (level === "warn") electronLog.warn(text);
  else electronLog.info(text);
  send?.("gasflow:log", { level, scope, message: text, ts: Date.now() });
}

export const logger = {
  info: (scope: string, message: string) => logLine("info", scope, message),
  warn: (scope: string, message: string) => logLine("warn", scope, message),
  error: (scope: string, message: string) => logLine("error", scope, message),
};
