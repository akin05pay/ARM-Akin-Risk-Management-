# ARM v0 — Arquitetura da simulação da mesa de trade

Documento de desenho e implementação inicial, preparado em 27/12/2026.
**Simulação**: sem dinheiro real, sem token emitido, sem oferta de
instrumento financeiro. Números de cenário são ilustrativos e rotulados;
PnL simulado não é resultado esperado.

Marcações: **[Léo]** = visão/decisão do Léo; **[Proposta]** = desenho
desta v0 onde o escopo não fechava.

## 1. O que a v0 é

A primeira versão funcional, em simulação, do motor da mesa da
agroderi.broker: contrato derivativo liquidado financeiramente contra a
referência do Índice AKIN, AMM, bots de market making da casa, Retail
Liquidity Provider, clearing automatizado e risco — rodando cenários
determinísticos com semente fixa, em Python só com biblioteca padrão.

A ordem combinada continua valendo **[Léo]**: captação e referência
primeiro; a mesa volta em simulação sobre dado em formação, sem promessa.
**AKIN mede, AgroDeri negocia** — o ARM consome a referência, não a produz.

## 2. Contrato

- **Tipos [Proposta]**: perpétuo (sem vencimento, com funding) e futuro
  (vencimento e liquidação financeira contra a média de período/índice
  mensal oficial, nunca contra um dia magro — regra do desenho do Índice).
- **Especificação**: símbolo, produto (slug do cadastro-mestre dos 92),
  praça/célula, elo da cadeia (produtor, atravessador, CEASA, indústria,
  varejo), tick, lote em unidades canônicas (ex.: 100 kg), margem
  inicial e de manutenção em % do nocional.
- **Exemplo da v0**: `ACAI-PERP`, açaí em Belém-PA, elo produtor, lote de
  100 kg — o produto-foco sem mercado formal **[Léo]**. A arquitetura é
  genérica: manga perecível ou qualquer um dos 92 entra como
  especificação nova, não como código novo.
- **Funding do perpétuo [Proposta]**: se a marca desvia da referência,
  comprados pagam vendidos (ou o contrário), com teto por período.
  Transferência soma zero entre participantes.
- **Contingência de referência [Proposta, da crítica ao motor]**:
  referência suspensa não liquida contrato no escuro. Ordem de
  contingência a escrever antes de qualquer negociação real: média de
  período → referência parcial rotulada → adiamento com margem reforçada
  → liquidação pela última referência válida com desconto pré-definido.
  Na v0, a referência é simulada e sempre existe; a contingência é
  interface documentada, não código.
- **Token fora da v0**: nenhum direito econômico é definido aqui. Token
  de utilidade, referenciado, representativo de físico ou derivativo
  tokenizado são estruturas diferentes; oráculo sozinho não garante
  convergência entre token e físico — o contrato é que estabelece.

## 3. AMM

- Cota bid/ask ao redor da referência do Índice, com spread alvo e
  **skew de inventário**: comprado demais, vende mais barato e compra
  mais barato, empurrando o inventário de volta ao centro — a “curva
  saudável” **[Léo]** como regra explícita, não como esperança.
- Execução com impacto de preço proporcional a tamanho/profundidade.
- Limite absoluto de inventário; fora dele, o AMM simplesmente não aceita.
- O AMM é uma conta no clearing com capital depositado (simulado):
  assume a posição contrária, marca a mercado e pode perder. Não cria
  dinheiro — há teste automatizado de conservação de caixa.

## 4. Bots de market making da casa

- **Vários bots por contrato [Léo]**, com comportamentos variados
  (spread, tamanho, skew e limites diferentes: alfa/beta/gama na v0),
  cada um com capital próprio depositado (simulado) em caixa e posição.
- **Identificados como bots da casa** em toda conta, métrica e relatório:
  liquidez própria nunca se passa por demanda orgânica, e bot não
  negocia com bot na v0 — volume da casa e volume de terceiros nascem
  separados.
- Regra de cotação: centro deslocado pelo inventário (skew), spread que
  alarga conforme o inventário aperta contra o limite.
- **Limites duros**: tamanho por cotação, inventário absoluto, perda
  máxima — atingiu, o bot desliga sozinho. **Kill switch** manual a
  qualquer momento; bot desligado não cota e não aceita.

## 5. Retail Liquidity Provider (RLP)

- Atende **fluxo de varejo** com **melhoria de preço** sobre a melhor
  cotação entre bots e AMM (compra mais barato, vende mais caro, em bps
  configuráveis), até um tamanho máximo por ordem.
- Conta, capital e limite de inventário **próprios, separados dos bots
  da casa**; só entra em ordem de varejo e nem sempre (na simulação,
  probabilidade fixa com semente) — RLP não é a mesa inteira disfarçada.
- Sem inventário ou margem, não cota. Melhoria nunca piora o preço do
  varejo — há teste automatizado disso.
- O risco do RLP é real no desenho: fluxo só comprador num mercado
  subindo deixa o RLP vendido contra a tendência (o cenário de choque
  mostra isso em números simulados). Limite e skew do RLP são o próximo
  refinamento, antes de qualquer conversa de operação.

## 6. Clearing automatizado

- Contas por participante (varejo, bot da casa, RLP, AMM), posição em
  contratos com sinal, preço médio de entrada, caixa.
- **Margem inicial** barra abertura que não cabe no patrimônio;
  **margem de manutenção** é o piso para continuar aberto.
- **Marcação a mercado pela referência** a cada passo: variação vira
  caixa (variation margin) e a entrada reseta para a marca.
- **Liquidação** de quem fura a manutenção: fecha na marca, penalidade
  para o fundo de garantia simulado, posição **transferida** para a
  conta de liquidação (não desaparece — o outro lado continua existindo)
  e buraco de patrimônio coberto pelo fundo, com evento registrado.
- **Taxas** por lado vão para o fundo de garantia. Conservação de caixa
  é invariante testada: soma de caixas + fundo não muda com negociação,
  marcação, funding ou liquidação.
- Fora da v0: chamada de margem com prazo de aporte (aqui liquida
  direto), leilão de posição liquidada, segregação de garantias,
  inadimplência de contraparte além do fundo.

## 7. Risco

- Limites por ordem, por posição de participante e exposição da casa.
- **Circuit breaker**: salto da referência acima do limiar num passo
  pausa a negociação naquele passo (marcação e liquidação continuam) e
  registra a pausa. Referência que salta é o físico falando — ou dado
  errado; nos dois casos, parar e olhar é melhor que executar no escuro.
- Kill switch por bot e pausa global da mesa.
- Auditoria: todo cenário é determinístico com semente; mesma semente,
  mesmo resultado — há teste disso.

## 8. Cenários da v0 (determinísticos, ilustrativos)

`python3 scripts/simular.py` roda três cenários sobre o `ACAI-PERP`:

1. **Dia normal** — referência estável, fluxo equilibrado: spread médio
   cotado na casa de dezenas de bps, RLP atendendo parte do varejo,
   nenhum bot desligado, nenhuma liquidação.
2. **Choque do físico** — chuva quebra oferta e a referência salta
   ~33%: circuit breaker pausa um passo, varejo alavancado vendido é
   liquidado, RLP vendido contra a tendência sangra em simulação.
3. **Estresse de liquidez** — fluxo quase só comprador com referência
   subindo: inventário dos bots aperta, spread alarga, os três bots
   batem o limite de perda e desligam; a mesa degrada com honestidade
   em vez de fingir liquidez infinita.

## 9. O que fica fora da v0

- Dinheiro real, token, smart contract em rede, custódia, KYC/KYB.
- Livro de ofertas com participantes reais, matching engine de produção.
- Curva futura negociável (intenção de compra/venda é dado do Índice,
  não ordem), opções e gregas ao vivo, spread entre elos como contrato.
- Referência real do Índice plugada (hoje a referência é simulada; a
  interface é `referencia: float` por passo, pronta para receber a série
  diária de observação quando ela existir).
- Qualquer promessa regulatória: derivativo e intermediação no Brasil
  têm dono regulatório; simulação e desenho avançam, operação exige
  caminho jurídico próprio e decisão expressa do Léo.

## 10. Estrutura do código

```text
src/arm/
  contrato.py   especificação do contrato (perpétuo/futuro, tick, lote, margens)
  amm.py        AMM com spread, skew de inventário e impacto
  bots.py       bots de market making da casa + Retail Liquidity Provider
  clearing.py   contas, margem, marcação, funding, liquidação, fundo
  risco.py      limites, circuit breaker, pausa da mesa
  simulacao.py  mesa simulada determinística + os três cenários
scripts/simular.py   roda os cenários e imprime o relatório rotulado
tests/test_arm.py    13 testes (unittest, stdlib)
```

Rodar: `python3 scripts/simular.py` e
`python3 -m unittest discover -s tests -v`.
