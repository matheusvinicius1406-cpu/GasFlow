# Acesso à LAN, nome local e certificado

> **Nota M2.17 (12/11/2026):** os exemplos abaixo usam `192.168.0.211` como
> IP *pretendido* para a reserva DHCP. O IP **medido** hoje é
> `192.168.0.156` e o Caddy do LAB publica somente em `127.0.0.1:8443`
> (ver §1). Enquanto a reserva não for feita, troque `.211` pelo IP real em
> cada comando e mantenha `GASFLOW_LAN_IP` igual ao IP real.

Objetivo: abrir `https://192.168.0.211` (ou `https://gasflow.home`) no celular
e no PC da casa **sem aviso de certificado** e **sem expor nada na internet**.

## 1. IP do servidor

### 1.1 Estado real medido (M2.17, 12/11/2026)

| Item | Valor |
|---|---|
| Interface em uso | **Wi-Fi** — Intel(R) Wireless-AC 9462 |
| MAC da Wi-Fi | `B0-7D-64-51-49-9C` |
| IPv4 atual | `192.168.0.156/24` |
| Gateway (roteador) | `192.168.0.1` (MAC `E8-D2-FF-A4-FF-B6`) |
| DHCP | **habilitado** na interface |
| DNS | `181.213.132.4` / `181.213.132.5` (IPv4) |
| Interface cabeada | `Ethernet` (Realtek PCIe GbE) **desconectada**, MAC `8C-B0-E9-2A-5A-E0` |

O IP já mudou de `.152` para `.156` sem intervenção — é o sintoma do DHCP
sem reserva. **Não** foi configurado IP estático, não foi criada regra de
firewall e o roteador não foi acessado nesta missão.

### 1.2 Overlays de publicação (o que está no ar hoje)

- `docker-compose.homeserver.lab.tls.yml` → Caddy publica **somente**
  `127.0.0.1:8443`: HTTPS validável em loopback, **sem** acesso pela LAN.
- `docker-compose.homeserver.lan.yml` → Caddy publica
  `${GASFLOW_LAN_IP}:443`; exige `GASFLOW_LAN_IP` definido e estável no
  `--env-file`. Publicar na LAN é **mudança de exposição de porta** e exige
  autorização explícita do responsável (não executada aqui).

```powershell
# confirmar o bind (não deve existir 0.0.0.0:443)
docker port gasflow-hs-lab-caddy
```

### 1.3 Procedimento de reserva DHCP (executar no roteador, pelo usuário)

O roteador não é acessado pela automação. O procedimento abaixo é para o
usuário executar no painel `http://192.168.0.1`:

1. Localizar a tabela **DHCP / Clientes / Reservas** e o cliente com MAC
   `B0-7D-64-51-49-9C` (Wi-Fi) — ou `8C-B0-E9-2A-5A-E0` se o servidor passar
   a usar cabo, que é o recomendado para um servidor fixo.
2. Reservar o IP atual **`192.168.0.156`** (ou `.211`, se estiver fora do
   pool dinâmico e livre) para esse MAC.
3. Antes de salvar, confirmar que o IP escolhido não responde:
   ```powershell
   Test-NetConnection 192.168.0.211 -InformationLevel Quiet   # deve ser False
   arp -a | Select-String "192.168.0.211"                      # não deve aparecer
   ```
4. Salvar a reserva e renovar o lease no servidor:
   ```powershell
   ipconfig /release "Wi-Fi"; ipconfig /renew "Wi-Fi"
   Get-NetIPAddress -InterfaceAlias "Wi-Fi" -AddressFamily IPv4 |
     Select-Object IPAddress,PrefixLength
   ```
5. Confirmar que o IP é o reservado e repetir após um reinício planejado.
6. Só então definir `GASFLOW_LAN_IP` no arquivo de ambiente e subir o overlay
   `.lan.yml` (com autorização), recriando **apenas** o Caddy:
   ```powershell
   docker compose -p gasflow-m2-lab ... up -d --no-deps caddy
   curl.exe -k -o NUL -w "%{http_code}`n" https://192.168.0.156/
   ```

**Critério de conclusão:** IP estável após renovação e reinício, sem
conflito, com `GASFLOW_LAN_IP` igual ao IP real. Enquanto a reserva não for
feita, o marco continua **PARCIAL**.

## 2. Nome `gasflow.home`

`gasflow.home` não é um domínio público: é um nome local que precisa ser
resolvido dentro de casa. Duas opções, ambas sem custo:

**A. Entrada estática por aparelho (mais simples, mais confiável)**

- Android: não tem `/etc/hosts` sem root. Use a opção **B** ou acesse pelo IP.
- Windows (servidor e clientes): `C:\Windows\System32\drivers\etc\hosts`
  ```
  192.168.0.211  gasflow.home
  ```

**B. DNS local no roteador**

Crie um *host override* (`gasflow.home` → `192.168.0.211`) no DNS do
roteador. Todos os aparelhos passam a resolver o nome sem configuração.

> Sem DNS/hosts o nome não resolve — o acesso por IP continua funcionando
> normalmente. O verificador reporta isso como **AVISO**, não como falha.

## 3. O certificado

O Caddy usa `local_certs`: emite para `gasflow.home` (SAN DNS) e para
`192.168.0.211` (SAN IP) a partir de uma CA raiz própria.

| Item | Valor |
|---|---|
| CA raiz | `Caddy Local Authority - 2026 ECC Root` |
| Validade | até 2036 |
| Arquivo exportado | `deploy/home-server/certs/gasflow-home-ca.crt` |
| Onde vive no container | `/data/caddy/pki/authorities/local/root.crt` (volume `caddy_data`) |

O arquivo em `deploy/home-server/certs/` é **ignorado pelo Git** — é material
de instalação, não código.

Exportar de novo (se perder o arquivo):

```powershell
docker exec gasflow-hs-lab-caddy cat /data/caddy/pki/authorities/local/root.crt `
  > deploy/home-server/certs/gasflow-home-ca.crt
```

> Perder o volume `caddy_data` significa emitir uma CA nova e **reinstalar o
> certificado em todos os aparelhos**. Não remova esse volume por limpeza.

### Instalar no Android

1. Copie `gasflow-home-ca.crt` para o aparelho (USB, e-mail ou
   `https://192.168.0.211` não serve — o certificado precisa vir por fora).
2. *Configurações → Segurança → Criptografia e credenciais → Instalar um
   certificado → Certificado de CA*.
3. Confirme o aviso de "sua conexão pode ser monitorada" (é esperado para
   qualquer CA instalada manualmente).
4. Abra `https://192.168.0.211` — cadeado válido, sem tela de aviso.

### Instalar no Windows (clientes)

```powershell
Import-Certificate -FilePath deploy/home-server/certs/gasflow-home-ca.crt `
  -CertStoreLocation Cert:\LocalMachine\Root
```

(Requer PowerShell como administrador.)

## 4. Por que existe `default_sni`

Navegador e Android **não enviam SNI em conexão por IP** (RFC 6066 proíbe IP
no SNI). Com dois sites no mesmo Caddy, sem SNI ele não sabe qual
certificado entregar e **aborta o handshake** com
`TLSV1_ALERT_INTERNAL_ERROR`.

O `Caddyfile` resolve com:

```caddyfile
{
    default_sni {$GASFLOW_LAN_IP}
}
```

Resultado: quem abre `https://192.168.0.211` recebe o certificado do IP.
Quem abre `https://gasflow.home` envia SNI e recebe o do nome.

Verificação sem SNI (deve completar o handshake):

```powershell
docker run --rm --network gasflow-hs-lab_internal curlimages/curl:latest `
  -sS -o NUL -w "%{http_code}`n" https://192.168.0.211/ --insecure
```

## 5. Firewall

A porta 443 está publicada, mas o Windows Firewall ainda precisa permitir a
entrada **somente no perfil privado / sub-rede local**:

```powershell
New-NetFirewallRule -DisplayName "GasFlow Home Server 443 (LAN)" `
  -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow `
  -Profile Private -RemoteAddress 192.168.0.0/24
```

Não crie regra para o perfil Público. Não faça *port forwarding* no roteador:
o servidor não deve ser alcançável de fora.

## 6. IP do cliente e túnel

O Caddy é o único que decide qual é o IP do cliente:

* acesso pela LAN → o peer do socket (ninguém consegue forjar);
* acesso pelo túnel → `CF-Connecting-IP`, **somente** quando o peer é o
  `cloudflared` na rede `edge` (`172.30.0.0/24`).

O nginx repassa `X-GasFlow-Client-IP` e o backend só confia nele quando o peer
está em `CLIENT_IP_TRUSTED_PROXIES`. `X-Forwarded-For` não participa da
cadeia. Regras completas e testes em `SECURITY_HARDENING.md` §1.

### Túnel (Gate 2, desligado por padrão)

```powershell
docker compose ... --profile tunnel up -d cloudflared
```

* o `cloudflared` só faz conexão de **saída** e só alcança `caddy:443`;
* ingress no Cloudflare: `https://caddy:443` com **No TLS Verify** (CA
  interna), idealmente atrás de Cloudflare Access;
* sem `TUNNEL_TOKEN` no `--env-file` o `up` aborta com mensagem clara.

## 7. Ferramentas de verificação

- **Use** `python scripts/home-server/verify_lan_https.py` para validar a
  cadeia: ele respeita a CA (`ssl` + `cafile`).
- **Evite** o `curl` do Git Bash nesta máquina: ele usa o backend
  *schannel* do Windows e **ignora `--cacert`**, produzindo
  `SEC_E_INTERNAL_ERROR` mesmo com o certificado certo. Para inspeção rápida,
  `curl -k` serve; para prova de confiança, use o verificador Python.
