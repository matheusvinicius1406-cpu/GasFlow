# Execução mobile — 13/12/2026 — HUD, navegação e estados de dados

> Escopo executado nesta rodada: identidade visual, barra inferior, estados de
> dados do dashboard, tipografia. **Nenhum teste no Galaxy S10 foi executado**
> — esta execução roda em VM Linux na nuvem, sem barramento USB e sem `adb`
> (evidência na §1). Os itens de homologação física seguem **BLOQUEADOS**, não
> aprovados.

## 1. Dispositivo — o que foi medido

| Verificação | Comando | Resultado |
| --- | --- | --- |
| `adb` na máquina | `which adb` | **não encontrado** (exit 1) |
| Barramento USB | `ls /dev/bus/usb` | **não existe** |
| Dispositivo conectado | — | **impossível medir** |

Consequência: modelo, Android, API, resolução, densidade, bateria, versão
instalada, assinatura do APK instalado, screenshot e logcat do S10 **não foram
medidos nesta execução**. Nada foi inferido como se fosse medição.

Ambiente: Node v24, `npm ci` exit 0, `tsc` exit 0.

## 2. Identidade visual (§5.1)

Tokens em `mobile/src/theme/index.ts`:

| Papel | Token | Valor |
| --- | --- | --- |
| Fundo | `colors.background` | `#101114` Obsidian |
| Superfície | `colors.surface` | `#24262B` Grafite |
| Ação | `colors.brand` | `#FF6B00` Laranja Energia |
| Atenção/pendência | `colors.gold` | `#F5B52E` Dourado Confiança |
| Texto | `colors.foreground` | `#F4F4F4` |
| Títulos | `fonts.display` | `Sora` |
| Corpo | `fonts.text` | `Inter` |

- Os `rgba(249,115,22,…)` e `#fbbf24` soltos foram trocados pela paleta nova em
  13 arquivos (verificação por `grep`, zero ocorrências restantes).
- `statusTheme.PENDING` agora é **"Aguardando atribuição"** em dourado, não um
  estado neutro que parecia entrega ativa.
- Fontes empacotadas em `mobile/android/app/src/main/assets/fonts/`
  (`Sora_regular`, `Sora_bold`, `Inter_regular`, `Inter_bold`; ~800 KB no total,
  instâncias extraídas das fontes variáveis do Google Fonts). Origem e licença
  em `mobile/assets/fonts/NOTICE.md`.
- **Não verificado visualmente**: as fontes só aparecem no APK depois do build;
  não houve build nem inspeção de tela nesta execução.

## 3. Barra inferior (§5.3)

`mobile/src/components/layout/GlassTabBar.tsx`:

| Item | Antes | Agora |
| --- | --- | --- |
| Altura da barra | 62 dp | 68 dp (`layout.tabBarHeight`) |
| Alvo de toque | 48 dp (ok) | 48 dp, ícone em pílula de 34×26 |
| Rótulo | 11 px, gap 3 | 11 px, gap 5, fonte Inter, tracking 0.1 |
| Estado selecionado | traço 2 px | traço 3 px + pílula laranja + rótulo bold |
| Reserva de conteúdo | 62 + inset (curta) | `layout.tabBarReserve` 84 + inset |

`Screen.tsx` passou a reservar `tabBarReserve + insets.bottom + 16`: nenhum
card fica sob a barra ou sob a navegação do Android.

## 4. Estados de dados do dashboard (§5.2)

Novo módulo puro `mobile/src/logic/routeViewState.ts` + 7 testes em
`mobile/tests/routeViewState.test.ts`:

| Estado | Quando | Contadores | Ação |
| --- | --- | --- | --- |
| `loading` | primeira consulta em voo | **ocultos** (skeleton) | — |
| `error` | sem snapshot e consulta falhou | **ocultos** | "Tentar de novo" |
| `stale` | snapshot com falha, offline ou > 10 min | visíveis + "Dados de HH:MM" | "Atualizar" |
| `empty` | servidor respondeu sem entregas | **ocultos** | "Atualizar rota" |
| `ready` | servidor respondeu com entregas | visíveis | — |

`mobile/src/containers/wired.tsx` agora expõe `loading`, `dataError`,
`lastUpdatedAt` e `onRetry` para a tela. `RouteTodayScreen.tsx` remove "0 de 0"
do carregamento e do erro, mostra `—` nas métricas sem dado confirmado e
exibe a hora da última resposta. Nenhum estado otimista de sucesso foi
adicionado — a confirmação continua sendo a resposta 2xx do servidor.

## 5. Movimento (§11)

`motion` passou a ter `press 130`, `enter 250`, `exit 175`, `hero 500`,
`stagger 50` e `easing = cubic-bezier(0.32, 0.72, 0, 1)`.
`PressableScale` usa `motion.press` + essa curva e continua respeitando
`reduceMotion` do sistema.

## 6. Verificações executadas

| Checagem | Comando | Resultado |
| --- | --- | --- |
| Typecheck | `npm run typecheck` | **exit 0** |
| Suíte mobile | `npm test` | **301 testes, 301 pass, 0 fail** (36 arquivos) |
| IP fixo no código | `grep 192.168/10.0/localhost mobile/src` | só comentários; nenhum endpoint fixo |

> A contagem de testes do repositório hoje é 301 (o relatório M2.31 registrava
> 203). Nenhum teste foi removido ou enfraquecido; os 7 novos são os do §4.

## 7. Bloqueado / não executado

| Item | Estado | Motivo |
| --- | --- | --- |
| 15 fluxos no S10 | **BLOQUEADO** | sem USB/adb nesta VM |
| Screenshots e logcat | **BLOQUEADO** | idem |
| Leitura óptica de QR | **BLOQUEADO** | build sem biblioteca de câmera; só adapter + colar payload |
| Câmera integrada (preview/foco/flash) | **BLOQUEADO** | exige lib nativa e build; captura atual usa o app de câmera do Android |
| Upload offline de foto | **NÃO EXECUTADO** | depende de contrato multipart no backend |
| Descoberta mDNS/bootstrap | **BLOQUEADO** | depende do contrato do agente do computador |
| Renderização de fonte/cor no aparelho | **NÃO VERIFICADO** | sem build e sem tela |

## 8. Publicação

| Item | Valor |
| --- | --- |
| Branch | `freebuff/e3d7d333250fe1929730eb3f` |
| Commit desta execução | `d386281` — `feat(mobile): refine GasFlow driver HUD and visual system` |
| HEAD anterior / base | `79a32ec` (= `origin/main` no momento do push) |
| Push | normal, sem force; `main` não foi tocada |
| Arquivos | 32 (24 modificados, 8 novos) |
| Testes no commit | typecheck exit 0, 301/301 pass, `version:check` OK — 1.2.3 (6) |

## 9. Handoff para o agente principal

1. **Build release** com a keystore de produção e `adb install -r`; conferir
   `apksigner verify --print-certs`. As fontes novas entram no APK via
   `android/app/src/main/assets/fonts` (sem passo de Gradle).
2. **Contrato de comprovante**: endpoint multipart com `delivery_id`,
   `proof_type`, arquivo e hash; resposta 2xx = único sinal de "enviado".
3. **Contrato de QR**: payload `GASFLOW_DRIVER_PAIR_V1:<token temporário>` com
   TTL e uso único — o app já valida o formato e recusa reuso local.
4. **Descoberta de servidor**: definir mDNS/`/health` com `server_id` estável e
   bootstrap assinado; o app hoje resolve por candidatos + `/health`, sem IP.
5. Aprovar a contagem de testes (301) nos documentos do projeto.
