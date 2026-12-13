# Diagnóstico do Windows Host e Home Server — 2026-12-11

Coletado durante o build do APK 1.2.4 (sem interrompê-lo). Nenhuma alteração de
sistema foi feita.

## Host

| Item | Valor |
|---|---|
| Hostname | MARCOS-GAS |
| SO | Windows 11 Home Single Language 10.0.26300 (build 26300) |
| Fabricante/modelo | Samsung 550XCJ/550XCR (notebook) |
| CPU | Intel Core i3-10110U, 2C/4T, ~2.1 GHz (`NUMBER_OF_PROCESSORS=4`) |
| RAM | 12.103 MB total; 1.402 MB livre durante o build |
| Disco C: | 931 GB, 305 GB usados, **627 GB livres (33%)** |
| Pagefile | 20.807 MB max; 17.359 MB em uso |
| Boot | 11/12/2026 09:32:23 (uptime ~4h50 no momento da coleta) |
| Virtualização | Hipervisor detectado (Hyper-V/WSL2 ativos) |
| Rede | Wi-Fi Intel Wireless-AC 9462, IP 192.168.0.190/24, DHCP 192.168.0.1 |
| Ethernet | Realtek GbE — mídia desconectada |

## Consumo observado (top memória)

| Processo | Memória |
|---|---:|
| vmmemWSL | ~1,98 GB |
| Brave (2 processos) | ~640 MB |
| VS Code (3 processos) | ~1,1 GB |
| java.exe (Gradle) | ~415–600 MB |
| MsMpEng.exe (Defender) | ~228 MB |
| Docker Desktop/backend | ~243 MB |

Observação: a máquina operava com ~1,4 GB de RAM livre durante o build. O
gargalo real é I/O de disco (OneDrive + Defender), não CPU.

## Inicialização automática (Run keys)

- OneDrive (`/background`) e Microsoft Lists sync
- Docker Desktop
- Microsoft Edge auto-launch
- HKLM: SecurityHealth (Defender)

## Serviços

`net start` lista os serviços padrão ativos (Agendador, DHCP, DNS, WLAN,
Segurança, etc.). Nenhum serviço do GasFlow foi alterado. PostgreSQL, Redis,
Caddy, backend e frontend rodam em containers, não como serviços do Windows.

## WSL2

| Item | Valor |
|---|---|
| WSL padrão | Ubuntu-24.04, versão 2 (Stopped) |
| docker-desktop | Running, WSL2 |
| **GasFlow-HS** | **Running**, WSL2 |
| vCPU no GasFlow-HS | 3 |
| RAM no GasFlow-HS | 5,8 GiB total, ~3,5 GiB disponível |
| Disco WSL | 1007 GB, 21 GB usados (3%) |
| `/mnt/z` (GASFLOW-BACKUP) | 112 GB, 98 MB usados (1%) |
| **/dev/kvm** | **presente** (`crw-rw---- root kvm 10,232`) |

O histórico de travamento em `wsl --shutdown`/Docker Engine não se repetiu nesta
coleta: `docker version` e `docker info` responderam (lentos, por I/O).

## Docker

| Item | Valor |
|---|---|
| Contexto | desktop-linux |
| Docker Desktop | 4.97.0 (244584) |
| Engine | 29.9.2, API 1.56 |
| containerd | v2.4.2, runc 1.5.2 |
| Kernel | 6.18.33.2-microsoft-standard-WSL2 |
| Storage driver | overlayfs |
| Recursos | 3 CPUs, 5,788 GiB |
| Containers | 16 total: 12 running, 4 stopped |
| Imagens | 25 |

### Projetos Compose

- `gasflow` (e2e): `GasFlow/docker-compose.e2e.yml` — 4 running
  (frontend 8080, backend, postgres, redis)
- `gasflow-hs-lab` (Home Server): configs em `GasFlow-integration/`
  (`prod` + `homeserver` + `homeserver.lab` + `homeserver.lan`) — 4 running,
  **backend e frontend parados** (backend exit 255, frontend exit 137)
- `twenty` (CRM): 3 running (não pertence ao GasFlow; não foi tocado)

## Home Server — estado no início da missão

| Container | Estado |
|---|---|
| gasflow-hs-lab-caddy | Up (healthy) — sem portas publicadas no host |
| gasflow-hs-lab-postgres | Up (healthy) |
| gasflow-hs-lab-redis | Up (healthy) |
| gasflow-hs-lab-whatsapp | Up (healthy) |
| gasflow-hs-lab-backend | **Exited (255)** |
| gasflow-hs-lab-frontend | **Exited (137)** |

Endpoint público `https://gasflow-server.shares.zrok.io/api/v1/mobile/version`
respondia **502** (túnel sem backend). O endpoint LAN HTTPS 443 não estava
publicado. Existe um processo Node escutando em `0.0.0.0:8090` servindo
`/health` e `/api/v1/mobile/version` (versão 1.2.3), provavelmente sobra da
sessão anterior; não foi morto nem alterado.

## Backups

- O volume/montagem do SSD externo de backup (`/mnt/z`, GASFLOW-BACKUP) está
  montado no GasFlow-HS (112 GB, 98 MB usados).
- Os containers de backup e os scripts em `deploy/home-server/` não foram
  executados nem alterados nesta etapa.
- A verificação de execução/agendamento dos backups fica pendente para depois
  da homologação (evitar I/O concorrente com o build).

## Conclusões

1. Virtualização, WSL2, Docker e KVM estão funcionais; o emulador
   `budtmo/docker-android` é tecnicamente viável (KVM presente, 3 vCPU,
   5,8 GiB), mas **não foi iniciado** para não competir com o build.
2. O Home Server está parcialmente fora: backend/frontend parados e caddy sem
   portas publicadas. Restaurar é necessário para os testes reais de integração.
3. O gargalo do build é I/O (OneDrive/Defender). O Gradle leva ~28 min só para
   configurar; a correção aplicada foi `-Dorg.gradle.java.installations.auto-detect=false`
   (o probe de JDK travava indefinidamente).
4. Nenhuma otimização do optimizerDuck foi aplicada.
