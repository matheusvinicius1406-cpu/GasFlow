# GasFlow Home Server — Manual de Operação

Documento para quem **usa e cuida** do servidor, não para programadores.
Tudo aqui é feito no Windows, abrindo o programa **Prompt de Comando** ou
**PowerShell** e digitando os comandos. Copie e cole exatamente como está.

> Regra de ouro: **nunca** use `docker compose down -v`, nunca apague a pasta
> de backups e nunca altere a unidade de disco. Nada neste manual pede isso.

---

## 1. Como iniciar o servidor

1. Ligue o computador e entre no Windows normalmente.
2. Espere **cerca de 2 minutos** após o login. O servidor sobe sozinho:
   o Windows abre o ambiente Linux (`GasFlow-HS`), o Docker inicia e a pilha
   de programas (banco, backend, site, WhatsApp) é ligada automaticamente.
3. Não é preciso abrir nada na tela. Se quiser acompanhar, abra o Prompt e rode:

```
wsl -d GasFlow-HS -- docker ps
```

Se aparecerem 12 linhas, o servidor está no ar.

**Se depois de 3 minutos não estiver no ar**, abra o Prompt e rode:

```
schtasks /Run /TN "GasFlow Home Server"
```

Espere mais 2 minutos e verifique de novo.

---

## 2. Como saber se está funcionando

No Prompt de Comando do Windows:

```
curl -k https://gasflow.home/health
```

- Resposta parecida com `{"status":"ok"...}` → **funcionando**.
- `curl: (7) Failed to connect` → o servidor **não está no ar** (veja o item 3).

Pelo navegador deste computador: abra `https://gasflow.home`.
O navegador pode avisar que o certificado não é reconhecido — é esperado,
porque o certificado é interno da própria casa. É seguro continuar.

---

## 3. Como identificar problemas

Rode estes três comandos, nesta ordem, e guarde a saída:

```
wsl -d GasFlow-HS -- systemctl is-active docker gasflow-lab-stack.service
wsl -d GasFlow-HS -- docker ps -a
wsl -d GasFlow-HS -- docker logs --tail 50 gasflow-hs-lab-backend
```

Como ler o resultado:

| O que aparece | O que significa | O que fazer |
|---|---|---|
| `active` e `active` | Docker e pilha ligados | Problema é outro; veja os logs |
| `inactive` | A pilha não subiu | `schtasks /Run /TN "GasFlow Home Server"` |
| Container `unhealthy` ou `Restarting` | Um programa está com defeito | Anote o nome e os logs; não apague nada |
| `Exited (0)` no `caddy-init` | Normal: é um passo único que termina | Nada a fazer |

Nunca apague containers, volumes ou pastas para "resolver". Avise quem cuida
da parte técnica com a saída dos comandos acima.

---

## 4. Como iniciar e parar com segurança

```
:: parar (o banco é desligado de forma limpa)
wsl -d GasFlow-HS -- systemctl stop gasflow-lab-stack.service

:: iniciar de novo
wsl -d GasFlow-HS -- systemctl start gasflow-lab-stack.service
```

Use **somente** esses dois comandos. Eles preservam todos os dados.
Não desligue o computador no botão enquanto o servidor estiver trabalhando.

---

## 5. Onde ficam os backups

Existem três cópias de cada backup:

1. **Dentro do servidor:** `/var/backups/gasflow-lab/daily` (últimos 7 dias)
   e `/var/backups/gasflow-lab/weekly` (últimas 4 semanas). É a cópia de
   trabalho, **sem cifra** — fica apenas no disco interno.
2. **SSD externo (principal, fora do computador):** `Z:\GasFlowBackups\lab\daily`
   — **criptografada**. É a cópia que protege contra a morte do disco interno.
3. **Disco do Windows (secundária):** `C:\GasFlowBackups\lab\daily` — também
   criptografada, mas no mesmo disco físico do item 1.

O backup roda sozinho **todos os dias às 03:15**. Se o computador estiver
desligado nesse horário, ele roda na próxima vez que o servidor ligar.

O SSD só recebe backup se for **reconhecido**: o arquivo `.gasflow-ssd-id` na
raiz do SSD precisa ser igual a `/etc/gasflow/ssd-id`. Assim um pendrive
qualquer, ou uma pasta vazia, não é confundido com o SSD. Se o SSD estiver
desconectado, o backup **continua** (cópias 1 e 3) e registra a falha da
cópia externa:

```
wsl -d GasFlow-HS -- journalctl -u gasflow-lab-backup.service -n 20 --no-pager
```

Procure por `ssd=1` (gravou no SSD) ou `ERRO-EXTERNO` (SSD ausente).

---

## 6. Como verificar o último backup

```
wsl -d GasFlow-HS -- ls -l /var/backups/gasflow-lab/daily
```

O arquivo mais recente deve ter a data de hoje (ou de ontem).
Para conferir se não está corrompido:

```
wsl -d GasFlow-HS -- bash -lc 'cd /var/backups/gasflow-lab/daily && sha256sum -c "$(ls -1t *.sha256 | head -1)"'
```

Precisa terminar com `OK`. Se terminar com `FAILED`, avise a parte técnica.

---

## 7. Como restaurar uma cópia

**Não faça isso sozinho.** Restaurar troca os dados atuais pelos do backup.
O procedimento correto é sempre restaurar primeiro em um ambiente separado
para conferir, e só depois decidir. Peça à parte técnica para rodar:

```
wsl -d GasFlow-HS -- /usr/local/sbin/gasflow-lab-restore-verify.sh <arquivo.dump.gpg>
```

Esse comando **não** toca no banco em uso: ele monta um banco descartável,
restaura e confere a contagem de tabelas e registros.

---

## 8. Onde guardar a chave dos backups

A chave fica em `/etc/gasflow/backup.key` (somente o administrador lê).
Ela é o **único** jeito de abrir os backups criptografados.

**Enquanto uma cópia dessa chave não estiver guardada fora deste computador,
os backups não protegem contra a morte do disco.** Procedimento correto:

1. Conecte o SSD e abra um terminal do WSL.
2. Rode:

   ```
   sudo /usr/local/sbin/gasflow-backup-key-export.sh
   ```

3. O programa pede uma **senha forte** (duas vezes). Essa senha **não** fica
   gravada no servidor: guarde-a na memória ou em um cofre de senhas.
4. Ele grava `Z:\GasFlowRecovery\backup.key.gpg` e confere na hora que a
   cópia abre com a senha. Se a conferência falhar, ele apaga e avisa.
5. Copie esse arquivo `.gpg` para um pendrive guardado em outro lugar físico.

Para usar a chave no futuro (em outro computador):

```
gpg --decrypt backup.key.gpg > backup.key
```

A senha será pedida. Sem ela o arquivo é inútil — por isso a senha é o item
mais importante de todos.

---

## 9. Como recuperar depois de reiniciar o Windows

1. Entre no Windows.
2. Espere 2 minutos — o servidor sobe sozinho no login
   (tarefa agendada `GasFlow Home Server`).
3. Confira com `curl -k https://gasflow.home/health`.
4. Se o SSD estiver conectado, ele é montado sozinho em `/mnt/z`; o backup
   do dia seguinte já grava a cópia externa.

Se o computador foi desligado de forma abrupta, o banco pode levar alguns
minutos para se recuperar. Espere 5 minutos antes de concluir que há problema.

---

## 10. Cuidados que só o dono pode tomar

- **Deixe o computador ligado** e conectado à energia. O servidor é este PC.
- **Não desligue no botão** com o servidor no ar; use Desligar do Windows.
- **Não mexa** na pasta `C:\GasFlowBackups`.
- **Mantenha o SSD conectado** e não o formate. Ele é a única cópia fora do
  computador. Se precisar trocar de porta/cabo, o backup avisa no log.
- **Guarde a senha da chave** (item 8) fora da máquina.
- **WhatsApp:** a conta principal está vinculada e o envio segue em modo de
  teste (`dry-run`, nada é enviado de verdade). Após reiniciar, a sessão é
  retomada automaticamente em até 10 minutos. Se aparecer pedido de QR, a
  sessão foi desvinculada no celular — peça o procedimento à parte técnica.
- **Se o servidor ficar inacessível na rede**, confira se o Windows está na
  rede da empresa como **Privada** (Configurações → Rede). Em rede marcada
  como "Pública", o Windows bloqueia o acesso externo.
- **Não instale** programas "otimizadores" nem altere drivers por conta própria.

---

## Contatos de emergência (preencher)

- Responsável técnico: ______________________
- Telefone: ______________________
- Último backup conferido em: ____ / ____ / ______
