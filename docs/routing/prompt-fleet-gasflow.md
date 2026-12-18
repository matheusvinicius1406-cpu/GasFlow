# Prompt — Usar o template Fleet (BuildIndex) no GasFlow

Quero adaptar ao GasFlow as ideias do template **Fleet**, da BuildIndex
(https://buildindex.dev/templates/fleet), sem copiar o código dele e sem
comprar o template. Recrie os conceitos com código próprio, na identidade e
nas regras do GasFlow.

## O que é o Fleet (referência)
Dashboard de despacho de frota em HTML, CSS e JavaScript, offline, com
4 telas animadas: Dispatch (mapa de ruas local com pan/zoom, seguir um
veículo, centralizar uma parada, comparar rotas do filtro), Trips (abrir
uma rota, ver as 4 paradas, editar carga, atraso, prioridade e notas),
Drivers (comparar combustível, velocidade e capacidade restante em kg,
trocar motorista entre veículos) e Performance (comparar entregas diárias
de duas semanas, mesmo dia da semana). Dados fictícios, sem GPS real, sem
backend, sem API de mapa. O voo 3D do vídeo promocional não faz parte do
template; o mapa é 2D.

## O que trazer para o GasFlow
1. **Despacho no mapa**: mapa 2D da operação com os entregadores em rota,
   seguir um entregador selecionado, centralizar a próxima parada e ver
   todas as rotas ativas do filtro. Marcador se movendo ao longo da rota,
   com a mesma coordenada na lista e no mapa.
2. **Viagens/rotas do dia**: abrir a rota de um entregador e ver as paradas
   em sequência, com horário, cliente, produto (P13, P45, galão 20 L),
   status, e edição de atraso, prioridade e observação.
3. **Capacidade antes de reatribuir**: mostrar quanto cada entregador ainda
   pode carregar (botijões P13/P45 e galões no veículo, em unidades e kg),
   estoque do veículo e espaço livre, para responder "quem tem lugar para
   mais uma entrega?" antes de passar um pedido urgente para alguém.
   Trocar entregador entre rotas/pedidos refletindo na hora no mapa e na
   agenda.
4. **Performance comparando semanas**: entregas por dia das últimas duas
   semanas, comparando o mesmo dia da semana, com atrasos, volume diário
   e disponibilidade da equipe. Selecionar um dia mostra o dia equivalente
   da semana anterior.

## Regras do GasFlow (obrigatórias)
- Operação de **1 só depósito** hoje; multi-distribuidora/SaaS é fase futura,
  agrupada separada, não misturar na operação diária.
- Três papéis no mesmo app: entregador, gestor e admin, completos.
- Funcionários com **diária fixa de R$ 65**, valor configurável pelo admin.
- Visual profissional de verdade, sem cara de app feito por IA: nada de
  pill de papel no cabeçalho, nada de seção de ações rápidas, nada de chips
  decorativos, gradientes ou sparklines de enfeite; barra inferior limpa e
  sólida; hierarquia por tipografia e espaçamento; microcopy curta e
  específica.
- Identidade oficial: laranja #FF6B00, dourado #F5B52E, obsidian #101114,
  Sora nos títulos, Inter no texto, logo flat.
- pt-BR. Alvos de toque mínimo 44px. Sem overflow horizontal em 360/390px.
  Respeitar prefers-reduced-motion (frota começa pausada).
- Dados de demonstração rotulados como ilustrativos. Nunca inventar preço
  real, telefone, cidade, prazo de entrega ou depoimento.
- Funcionar offline no protótipo, sem chave de API de mapa; deixar claro o
  que é simulação e onde entraria GPS/backend reais depois.
- Não piorar o que já existe: preservar rota do dia do entregador, oferta
  urgente fora de rota, entrega em 4 passos com swipe-to-confirm, ganhos,
  estoque, acerto no depósito, fiado/caderneta, vasilhame rastreado,
  gráficos atuais e as melhorias já implementadas.
- Para mudança grande, primeiro apresente o plano (telas, componentes,
  dados, o que muda em cada papel) e só code depois da minha aprovação.
  Se uma versão piorar, restaure a última aprovada em vez de empilhar efeito.

## Entrega esperada
Plano primeiro. Depois, código funcionando e testável, com relato do que
mudou em cada papel, o que foi preservado, o que é simulação e o limite do
que só foi conferido por código/captura e não em aparelho real.
