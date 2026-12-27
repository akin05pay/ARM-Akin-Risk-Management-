# ARM — Akin Risk Management

Motor de back-end e integrações da **agroderi.broker**: a infraestrutura da mesa de trade nova da AKIN.

## O que é

A arquitetura que orquestra, todos os dias, o que o preço da realidade do agricultor — medido pelo Índice AKIN — traz para o mercado: ordens, liquidez, equilíbrio e risco.

Peças previstas:

- **Bots de market making próprios** em cada smart contract / tipo de negociação aberta, com inventário de tokens e caixa, regras de cotação, limites de risco e kill switch.
- **Automated Market Maker (AMM)** para liquidez inicial onde ainda não há contraparte.
- **Clearing automatizado**: margem, marcação a mercado pelo Índice, chamada de margem, liquidação e fundo de garantia.
- **Retail Liquidity Provider (RLP)**: atendimento do fluxo de varejo e provedores de liquidez, separados dos bots da casa.
- **Risco e supervisão**: limites por participante e produto, circuit breaker, auditoria de ordens e separação entre quem calcula o índice, quem opera a mesa e quem guarda o caixa.

## Estado

- Repositório criado em 26/12/2026, do zero. **Nada aqui opera dinheiro real.**
- Ordem objetiva e funcional: simulação primeiro — um produto, um tipo de contrato, bots em ambiente simulado contra o Índice em construção. Dinheiro real só depois que a curva se comportar e com decisão expressa.

## Comece por aqui

- [`docs/escopo-indice-e-mesa-de-trade.md`](docs/escopo-indice-e-mesa-de-trade.md) — escopo inicial das duas perspectivas (Índice AKIN + mesa de trade), camadas de arquitetura, ordem de construção e riscos do desenho.
