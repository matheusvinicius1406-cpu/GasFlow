# Relatório G — Roadmap

Detalhe completo em [marketing/ROADMAP.md](../marketing/ROADMAP.md).

## Fases, dependências e complexidade

| Fase | Objetivo | Depende de | Complexidade | Critério de conclusão |
|---|---|---|---|---|
| M1 | Organização + documentação | — | M | Docs aceitas, links válidos, suítes rodadas em dev |
| M2 | Contas conectadas + tokens | M1, app Meta | L | Conectar/desconectar conta real, token cifrado, nada exposto |
| M3 | Conteúdo + calendário + publicação | M2, aprovações Meta, storage | XL | Publicar Feed/Reels/Stories e Page com histórico |
| M4 | Tráfego pago Meta | M2, Full Access | XL | Criar campanha com teto, pausar, provar que não excede |
| M5 | IA Marketing | M3, M4 | L | Calendário de 7 dias e resumo de 30 dias com dados reais |
| M6 | Atribuição e vendas | M3, M4, CRM | XL | Funil anúncio→pedido→receita demonstrável |
| M7 | Expansão (Google/TikTok) | M4/M6 estáveis | XL | Segunda plataforma com mesmo modelo e proteções |

## Ordem

`M1 → M2 → M3 → M4 → M5 → M6 → M7`

M3 e M4 só em paralelo com times e worktrees distintas.

## Riscos por fase

| Fase | Maior risco |
|---|---|
| M2 | Vazamento de token |
| M3 | Rate limit / PPA |
| M4 | Gasto indevido |
| M5 | Alucinação de números |
| M6 | Atribuição enganosa |
| M7 | Custo de manutenção de várias APIs |

## Critérios objetivos (globais)

1. Testes automatizados das proteções antes de qualquer ação real.
2. Homologação em conta de teste, não do cliente.
3. Aprovação humana para publicar e gastar.
4. Rollback documentado para cada migration.
5. Nenhuma promessa de prazo: apenas complexidade.
