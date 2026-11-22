/**
 * installationId — identidade estável da instalação do app.
 *
 * O backend grava `app_installation_id` no desafio QR consumido (auditoria de
 * qual instalação vinculou o aparelho). Não é segredo: serve para distinguir
 * reinstalações. Fica no AsyncStorage; se o storage falhar, cai em memória e o
 * app continua funcionando (o vínculo não depende disso).
 *
 * Puro e testável em `node --test` (storage injetável).
 */

export const INSTALLATION_ID_KEY = "gasflow.installation_id";
export const MAX_INSTALLATION_ID = 100;

export interface InstallationStorage {
  get(): Promise<string | null>;
  set(value: string): Promise<void>;
}

/** Storage em memória — fallback quando o AsyncStorage não está disponível. */
export function createMemoryInstallationStorage(): InstallationStorage {
  let value: string | null = null;
  return {
    get: async () => value,
    set: async (next: string) => {
      value = next;
    },
  };
}

interface AsyncStorageLike {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
}

/** Adapter para o AsyncStorage do RN (mesma interface mínima). */
export function createAsyncStorageInstallationStorage(
  storage: AsyncStorageLike,
): InstallationStorage {
  return {
    get: () => storage.getItem(INSTALLATION_ID_KEY),
    set: (value) => storage.setItem(INSTALLATION_ID_KEY, value),
  };
}

let activeStorage: InstallationStorage = createMemoryInstallationStorage();

export function setInstallationStorage(storage: InstallationStorage): void {
  activeStorage = storage;
}

/** ID curto, sem PII: timestamp + entropia local. */
export function generateInstallationId(
  now: number = Date.now(),
  random: () => number = Math.random,
): string {
  const chunks: string[] = [];
  for (let i = 0; i < 3; i += 1) {
    chunks.push(Math.floor(random() * 0xffffffff).toString(36));
  }
  return `inst-${now.toString(36)}-${chunks.join("")}`.slice(0, MAX_INSTALLATION_ID);
}

/** Lê o ID persistido; gera e grava na primeira execução. */
export async function getInstallationId(): Promise<string> {
  try {
    const existing = (await activeStorage.get())?.trim();
    if (existing) return existing.slice(0, MAX_INSTALLATION_ID);
  } catch {
    // storage indisponível: segue com ID efêmero
  }

  const generated = generateInstallationId();
  try {
    await activeStorage.set(generated);
  } catch {
    // não é crítico
  }
  return generated;
}
