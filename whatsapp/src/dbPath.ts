import fs from 'node:fs';
import path from 'node:path';

/**
 * Seleção segura do banco SQLite do serviço WhatsApp.
 *
 * Regras (docs/compliance/04-INVENTARIO-BANCOS.md §4.2):
 * - `WA_DB_PATH` explícito manda. Se o caminho não existir, é configuração
 *   incorreta: falha com erro claro em vez de criar um banco vazio.
 * - Sem `WA_DB_PATH`: se só existe o legado `app.db`, usa-o (compatibilidade).
 *   Se só existe `gasflow_whatsapp.sqlite3`, usa-o.
 *   Se os dois existem e são idênticos, usa o canônico.
 *   Se os dois existem e diferem, interrompe — nunca escolhe nem mescla.
 * - Se nenhum existe, é instalação nova controlada: cria o canônico.
 */

export const LEGACY_DB_FILENAME = 'app.db';
export const CANONICAL_DB_FILENAME = 'gasflow_whatsapp.sqlite3';

export type DbPathSource = 'configured' | 'legacy' | 'canonical' | 'new';

export interface ResolvedDbPath {
  path: string;
  source: DbPathSource;
  existed: boolean;
  /** Decisão registrável em log, sem dados pessoais. */
  decision: string;
}

export class DbPathError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = 'DbPathError';
    this.code = code;
  }
}

type FsLike = Pick<typeof fs, 'existsSync' | 'statSync' | 'readFileSync' | 'mkdirSync'>;

function isFile(fsImpl: FsLike, filePath: string): boolean {
  try {
    return fsImpl.existsSync(filePath) && fsImpl.statSync(filePath).isFile();
  } catch {
    return false;
  }
}

function sameContent(fsImpl: FsLike, a: string, b: string): boolean {
  try {
    const sa = fsImpl.statSync(a).size;
    const sb = fsImpl.statSync(b).size;
    if (sa !== sb) return false;
    return Buffer.compare(fsImpl.readFileSync(a), fsImpl.readFileSync(b)) === 0;
  } catch {
    return false;
  }
}

export function resolveDbPath(options: {
  env?: NodeJS.ProcessEnv;
  cwd?: string;
  fsImpl?: FsLike;
} = {}): ResolvedDbPath {
  const env = options.env ?? process.env;
  const cwd = options.cwd ?? process.cwd();
  const fsImpl = options.fsImpl ?? fs;

  const configured = (env.WA_DB_PATH ?? '').trim();
  if (configured) {
    const resolved = path.resolve(configured);
    if (!fsImpl.existsSync(resolved)) {
      throw new DbPathError(
        'WA_DB_PATH_NOT_FOUND',
        `WA_DB_PATH aponta para um arquivo que nao existe: ${resolved}. ` +
          'Corrija o caminho ou remova WA_DB_PATH para uma instalacao nova. ' +
          'Nenhum banco foi criado.',
      );
    }
    let stat: fs.Stats;
    try {
      stat = fsImpl.statSync(resolved);
    } catch (err) {
      throw new DbPathError(
        'WA_DB_PATH_UNREADABLE',
        `WA_DB_PATH nao pode ser lido: ${resolved}. Detalhe: ${String(err)}`,
      );
    }
    if (!stat.isFile()) {
      throw new DbPathError(
        'WA_DB_PATH_NOT_FILE',
        `WA_DB_PATH nao aponta para um arquivo: ${resolved}. Nenhum banco foi criado.`,
      );
    }
    return {
      path: resolved,
      source: 'configured',
      existed: true,
      decision: 'banco definido explicitamente por WA_DB_PATH',
    };
  }

  const dataDir = env.DATA_DIR ? path.resolve(env.DATA_DIR) : path.join(cwd, 'data');
  const legacy = path.join(dataDir, LEGACY_DB_FILENAME);
  const canonical = path.join(dataDir, CANONICAL_DB_FILENAME);
  const hasLegacy = isFile(fsImpl, legacy);
  const hasCanonical = isFile(fsImpl, canonical);

  if (hasLegacy && hasCanonical) {
    if (sameContent(fsImpl, legacy, canonical)) {
      return {
        path: canonical,
        source: 'canonical',
        existed: true,
        decision: 'banco legado e canonico identicos; usando o canonico',
      };
    }
    throw new DbPathError(
      'AMBIGUOUS_DB',
      `Ambiguidade de banco: ${legacy} e ${canonical} existem e tem conteudo diferente. ` +
        'Interrompendo para nao abrir base vazia/desatualizada nem mesclar dados. ' +
        'Compare os dois arquivos, faca copia verificada e defina WA_DB_PATH explicitamente.',
    );
  }

  if (hasLegacy) {
    return {
      path: legacy,
      source: 'legacy',
      existed: true,
      decision: 'compatibilidade: apenas banco legado app.db encontrado',
    };
  }

  if (hasCanonical) {
    return {
      path: canonical,
      source: 'canonical',
      existed: true,
      decision: 'apenas banco canonico encontrado',
    };
  }

  // Instalação nova: só cria diretório/banco quando nada existe.
  try {
    fsImpl.mkdirSync(dataDir, { recursive: true });
  } catch (err) {
    throw new DbPathError(
      'DATA_DIR_UNWRITABLE',
      `Nao foi possivel preparar o diretorio de dados ${dataDir}: ${String(err)}`,
    );
  }
  return {
    path: canonical,
    source: 'new',
    existed: false,
    decision: 'instalacao nova: criando banco canonico',
  };
}
