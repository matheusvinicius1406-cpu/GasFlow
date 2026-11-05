/**
 * loginValidation — validação pura do formulário de login.
 *
 * Não toca em autenticação: só decide se os campos têm forma suficiente para
 * chamar `doLogin`. A regra de servidor espelha `normalizeServerUrl` (http/https,
 * host obrigatório) sem alterar o valor digitado.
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

export function validateLoginForm(values: LoginFormValues): LoginFormErrors {
  const errors: LoginFormErrors = {};

  const server = values.server.trim();
  if (server.length === 0) {
    errors.server = "Informe o endereço do servidor.";
  } else if (/\s/.test(server)) {
    errors.server = "O endereço do servidor não pode conter espaços.";
  } else {
    try {
      const url = new URL(server);
      if (url.protocol !== "http:" && url.protocol !== "https:") {
        errors.server = SERVER_HINT;
      } else if (!url.hostname) {
        errors.server = SERVER_HINT;
      }
    } catch {
      errors.server = SERVER_HINT;
    }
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
