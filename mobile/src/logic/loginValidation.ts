/**
 * loginValidation — validação pura do formulário de login.
 *
 * O app não pede endereço de servidor: usuário e senha são os únicos campos.
 * A resolução do Home Server acontece em `endpoints.ts`/`connectionManager.ts`.
 *
 * IMPORTANTE: não usar `new URL()` aqui. No React Native 0.76 o `URL` global é
 * parcial e lança em `.protocol`/`.hostname`/`.host`; o parser abaixo é regex.
 */

export interface LoginFormValues {
  username: string;
  password: string;
}

export interface LoginFormErrors {
  username?: string;
  password?: string;
}

export type ConnectionModeLabel = "LAN" | "Nuvem" | "Offline" | "Verificando conexão";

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

  if (values.username.trim().length === 0) {
    errors.username = "Informe o usuário.";
  }

  if (values.password.length === 0) {
    errors.password = "Informe a senha.";
  }

  return errors;
}

export function hasLoginErrors(errors: LoginFormErrors): boolean {
  return Boolean(errors.username || errors.password);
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
