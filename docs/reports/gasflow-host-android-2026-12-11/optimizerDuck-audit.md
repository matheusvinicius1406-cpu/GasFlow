# Auditoria — optimizerDuck v2.30.0 (somente leitura, nada aplicado)

Data: 2026-12-11
Host: MARCOS-GAS — Windows 11 Home Single Language 10.0.26300, i3-10110U, 12 GB RAM
Repositório oficial: https://github.com/itsfatduck/optimizerDuck (GPL-3.0)
Release de referência: https://github.com/itsfatduck/optimizerDuck/releases/tag/v2.30.0

## Procedência e integridade

- Releases são geradas por GitHub Actions a partir do código público; binário
  **não é assinado** (SmartScreen alerta é esperado, conforme o próprio README).
- Asset x64 (o deste host): `optimizerDuck-Windows-x64-2.30.0.exe`
  - SHA-256 publicado na release:
    `5051fcd9d0c96f9712726692ed3f2aead8f5366393cdf6e41164a537a5b08fc4`
- Asset arm64: `de43e2bd2cbd7c079a0b55df36b064ca2f9a75549985eec8237d17abc8e09c9f`
- **Nada foi baixado, executado ou aplicado nesta etapa.** A execução exige
  autorização explícita (regra 3.5 da missão) e ponto de restauração.

## Estrutura do aplicativo

- 62 tweaks em 7 categorias + 47 ajustes em 4 categorias + ferramentas
  (Startup Manager, Scheduled Tasks, Disk Cleanup, Bloatware Remover).
- Cada tweak tem risco declarado (Safe/Caution/Expert) e backup/revert
  (Registry, Service, Scheduled Task, Shell) em JSON local.
- Sem instalador; exige privilégios de administrador.

## Candidatas seguras para este host (não aplicadas)

| Otimização | Benefício esperado | Risco | Impacto GasFlow | Decisão |
|---|---|---|---|---|
| Desativar telemetria/Error Reporting/Advertising ID | Menos rede/CPU em segundo plano | Baixo | Nenhum (não usado pelo servidor) | Candidata — requer aprovação |
| Desativar sugestões/CDN do Windows/Start web search | Menos rede e ruído de UI | Baixo | Nenhum | Candidata — requer aprovação |
| Reduzir efeitos visuais/animacões | Menos GPU/CPU em desktop | Baixo | Nenhum em serviços | Candidata — requer aprovação |
| Limpeza de temporários, cache, prefetch, thumbnails | Libera disco (C: com 627 GB livres) | Baixo | Nenhum, se não tocar em volumes Docker/WSL | Candidata — requer aprovação |
| Revisar inicialização (OneDrive/Edge autostart) | Menos RAM no boot | Baixo/Médio | OneDrive sincroniza o repositório; **não desativar sem avaliar** | Candidata com ressalva |
| Desativar apps pré-instalados não usados (AppX) | Menos memória/disco | Médio | Nenhum, se não remover runtime/.NET/WebView2 | Candidata seletiva — requer aprovação |

## Proibidas / não aplicar neste host

| Otimização | Motivo |
|---|---|
| Desativar Memory Integrity (Hypervisor-protected Code Integrity) | Proibida pela missão; quebra isolamento de virtualização |
| Desativar Windows Defender / Firewall / Windows Update | Proibidas pela missão |
| Desativar Hyper-V / virtualização / WSL2 | Quebra Docker Desktop, Home Server e KVM |
| Desativar serviços de rede, armazenamento, criptografia, backup | Risco direto ao Home Server e aos backups |
| Desativar USB/ADB ou componentes de emulador | Impede homologação Android |
| "Desativar hibernação/fast startup" isoladamente | Pode afetar retomada; só com análise e aprovação |
| Desativar Search indexing | Pode degradar buscas do host; baixo ganho real |
| Tweaks de GPU (clock/power states) | Notebook Samsung; risco de instabilidade gráfica sem ganho para servidor |
| Desativar serviços via "Bloatware & Services" em lote | Vulnera PostgreSQL/Redis/Caddy/Docker/backup; somente item a item, com reversão |

## Conclusão

O optimizerDuck é tecnicamente adequado como ferramenta de auditoria e
aplicação seletiva, mas **nenhuma alteração foi aplicada**. O host está com
1,4 GB de RAM livre enquanto o build do APK roda; qualquer tweak de serviços
neste momento adicionaria risco sem medição confiável. A aplicação deve ocorrer
após o build/homologação, com ponto de restauração, uma alteração por vez e
medição antes/depois (CPU, RAM, boot, containers, endpoints e backups).
