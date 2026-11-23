# Higiene do repositorio

Regras permanentes para impedir que dado operacional e credencial local voltem
ao historico do GasFlow. Criado na higienizacao de 2026-11-23, quando o
historico foi reescrito para remover bancos de contatos, listas de exportacao
e uma credencial padrao embutida em arquivo de Compose.

## Nunca versionar

- bancos operacionais (`.db`, `.sqlite`, `.sqlite3`, `-wal`, `-shm`, `.bak`);
- exportacoes de contatos/agenda para broadcast (`data/export-broadcast/`);
- mapas de renomeacao de contatos (`data/pendentes-renomeacao-*.json`,
  `data/renomeador-ia-*.json`) — contem nomes reais;
- arquivos de identidade/credencial de backup (`*.identity`);
- `.env.lab*`, `.env.lab.broken-*` e qualquer variante com valores reais;
- logs com conteudo de conversa ou telefone.

Os templates (`.env.example`, `.env.production.example`,
`deploy/home-server/.env.lab.example`) continuam versionados e devem conter
apenas valores obvios de exemplo (`CHANGE_ME_*`, `${VARIAVEL}`).

## Onde ficam as credenciais locais

Fora do repositorio ou em caminhos ignorados:

- `deploy/home-server/backup-ssd.identity` e `backup-internal.identity` sao
  lidos por `source` nos scripts de backup (`IDENTITY_FILE`), nunca impressos;
- `.env.lab` do laboratorio fica ao lado do `.env.lab.example`, ignorado;
- chaves privadas de CA e certificados ficam em `deploy/home-server/certs/`
  (ignorado).

Se um script precisar de um segredo, ele vem do ambiente ou de um arquivo
ignorado — nunca de um default embutido no codigo.

## Fixtures e dados de teste

- CPF, telefone, nome e endereco em testes devem ser sinteticos e claramente
  ficticios (telefones com DDD 11/91 e sequencias repetidas, CPF com digito
  verificador invalido). Nao copie registro real para fixture.
- Seed de laboratorio usa `scripts/home-server/data/synthetic.py`.

## Exportacao operacional

Exporte para fora da arvore de trabalho (por exemplo `%TEMP%` ou um diretorio
ignorado) e apague depois de usar. Nao gere `data/export-broadcast/` dentro do
repositorio.

## Antes de commitar

1. `git status` e `git diff --stat` — confira se algum `.db`, `.json` de
   contatos, `.env` real ou `.identity` entrou;
2. prefira `git add <caminho>` explicito; evite `git add -A` / `git add .`;
3. `git diff --cached` antes do commit;
4. se um arquivo sensivel ja foi commitado, nao basta apagar no commit
   seguinte: o blob continua alcancavel no historico.
