/**
 * loginValidation — validação pura do formulário de login.
 *
 * Não toca em autenticação: só decide se os campos têm forma suficiente para
 * chamar `doLogin`. A regra de servidor espelha `normalizeServerUrl` (http/https,
 * host obrigatório) sem alterar o valor digitado.
 *
 * IMPORTANTE: não usar `new URL()` aqui. No React Native 0.76 o `URL` global é
 * parcial e lança em `.protocol`, `.hostname` e `.host` (ver
 * `Libraries/Blob/URL.js`), o que fazia qualquer endereço válido — inclusive
 * `http://127.0.0.1:8000` — cair no erro "Informe http://IP_DO_SERVIDOR" no
 * aparelho. O parser abaixo é só regex e funciona no mesmo runtime do app.
 */

export interface LoginFormValues {
  server: string;
  username: string;
  password: string;
}

export interface LoginFormErrors {
  server?: string;
  username?: string;
  password?: string;
}

export type ConnectionModeLabel =
  | "LAN"
  | "Nuvem"
  | "Offline"
  | "Verificando conexão";

const SERVER_HINT =
  "Informe http://IP_DO_SERVIDOR (Home Server, porta 80) ou http://10.0.2.2:8000 (emulador).";

/** http(s) + host obrigatório (com porta opcional) + caminho opcional. */
const SERVER_URL_PATTERN = /^(https?):\/\/([^/?#\s]+)(?:[/?#][^\s]*)?$/i;

/**
 * Host legível de uma URL de servidor, ou `null` se a entrada não servir.
 * Substitui `new URL(value).host`, que não existe no runtime do app.
 */
export function serverHostname(raw: string): string | null {
  const match = SERVER_URL_PATTERN.exec((raw ?? "").trim());
  return match ? match[2] : null;
}

export function validateLoginForm(values: LoginFormValues): LoginFormErrors {
  const errors: LoginFormErrors = {};

  const server = values.server.trim();
  if (server.length === 0) {
    errors.server = "Informe o endereço do servidor.";
  } else if (/\s/.test(server)) {
    errors.server = "O endereço do servidor não pode conter espaços.";
  } else if (!serverHostname(server)) {
    errors.server = SERVER_HINT;
  }

  if (values.username.trim().length === 0) {
    errors.username = "Informe o usuário.";
  }

  if (values.password.length === 0) {
    errors.password = "Informe a senha.";
  }

  return errors;
}

export function hasLoginErrors(errors: LoginFormErrors): boolean {
  return Boolean(errors.server || errors.username || errors.password);
}

/** Rótulo do indicador de conexão (não inventa estado: recebe o real). */
export function connectionLabel(mode: "lan" | "cloud" | "offline" | "checking"): ConnectionModeLabel {
  switch (mode) {
    case "lan":
      return "LAN";
    case "cloud":
      return "Nuvem";
    case "offline":
      return "Offline";
    default:
      return "Verificando conexão";
  }
}
