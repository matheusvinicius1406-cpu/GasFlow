# Documentação Funcional

Esta pasta descreve **o que o sistema faz**, para quem, com quais regras e
quais limitações. O objetivo é que um desenvolvedor ou analista compreenda um
módulo sem ler milhares de linhas.

## Como ler

Cada módulo em [MODULES.md](MODULES.md) segue o mesmo formato:

1. **Finalidade** — problema que resolve.
2. **Público** — quem usa.
3. **Permissões** — o que o RBAC exige.
4. **Funcionalidades** — o que está implementado.
5. **Fluxo** — caminho típico.
6. **Regras de negócio** — invariantes.
7. **Dados** — entidades envolvidas.
8. **Integrações** — dependências externas.
9. **Limitações** — o que não existe ou não foi verificado.
10. **Planejado** — o que está no roadmap.

## Classificação de maturidade

| Rótulo | Significado |
|---|---|
| **Operacional** | rota + caso de uso + persistência + testes |
| **Parcial** | existe, mas com lacuna conhecida |
| **Protótipo** | tela/arquivo sem evidência de uso real |
| **Planejado** | não existe no código |

Todos os módulos abaixo são **Operacional** ou **Parcial**, com exceções
indicadas. Nenhum módulo de marketing/redes sociais existe hoje.
