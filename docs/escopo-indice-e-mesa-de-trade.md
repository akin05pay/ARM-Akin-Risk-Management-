# Escopo inicial — Índice AKIN + Mesa de Trade

Registrado em 26/12/2026 a partir do áudio do Léo. Escopo aberto, para trabalhar da forma mais sofisticada possível, porém objetiva e funcional. Nada aqui foi executado; é o ponto de partida para discussão.

## As duas perspectivas

1. **Índice AKIN** — repositório exclusivo já criado pelo Léo em 26/12/2026: `akin05pay/-ndice-Akin-` (público). É a casa da discussão de metodologia; o Léo vai trazer os textos que já criou sobre o tema. O Índice é a referência de preço da realidade do agricultor (preço físico por praça/produto) que alimenta todo o resto.
2. **Mesa de trade nova / ARM** — a infraestrutura de negociação que o Léo quer trazer ao mercado. Repositório já criado por ele em 26/12/2026: `akin05pay/ARM-Akin-Risk-Management-` (público), o motor de back-end e integrações da agroderi.broker.

## Mesa de trade — o que o Léo descreveu

- Em cada smart contract / tipo de negociação aberta, **vários bots próprios operando compra e venda** (market making), com tokens e dinheiro depositados neles — infraestrutura reconhecidamente complexa de montar e capitalizar.
- Bots com comportamento variado (“aleatórios”) negociando os tokens, auxiliando uma **curva de preço saudável** (liquidez contínua, spread controlado).
- **Automated Market Maker (AMM)** como peça da arquitetura.
- **Automated Clearing** (compensação/liquidação automatizada, margem, garantias).
- **Retail Liquidity Provider (RLP)** — termo confirmado pelo Léo em 26/12/2026 (a transcrição inicial tinha ouvido “Reveal”): programa de provedor de liquidez para o varejo, ao lado de Clearing e Automated Market Makers, termos necessários para corretoras e bolsas administrarem ordens, liquidez, equilíbrio e risco.
- Arquitetura de código que **orquestra diariamente** o que o preço da realidade do agricultor (Índice) traz para um mercado “sedento por alfas, gamas e resultados” — ou seja, a mesa consome o Índice como oráculo/referência e transforma preço físico em instrumento negociável (futuros, termo, perpétuos de produtos sem mercado hoje, ex.: açaí).

## Leitura de arquitetura (proposta para discussão)

Camadas, de baixo para cima:

1. **Índice/oráculo:** preço de referência por produto/praça, com metodologia pública, calendário e trilha de correções. Sem isso, nenhum contrato liquida com credibilidade.
2. **Contratos:** especificação de cada instrumento (produto, unidade, vencimento, liquidação financeira vs. física, tick, limites).
3. **Motor de negociação:** híbrido AMM + livro de ofertas é o desenho provável — AMM garante liquidez inicial onde não há contraparte; livro permite preço descoberto por participantes reais quando o mercado amadurece.
4. **Bots de market making próprios:** inventário (tokens + caixa), regras de cotação (spread, profundidade, skew por inventário), limites de risco por bot/contrato, kill switch. Precisam ser identificados como bots da casa — liquidez própria não pode se passar por demanda orgânica.
5. **Clearing automatizado:** margem, marcação a mercado pelo Índice, chamada de margem, liquidação, fundo de garantia. É a camada que decide se a mesa sobrevive a um dia ruim de preço.
6. **Retail Liquidity Provider e provedores externos:** como o fluxo de varejo é atendido, como provedores entram, como são remunerados, como saem, e como isso se separa dos bots da casa.
7. **Risco e supervisão:** limites por participante/produto, circuit breaker, auditoria de ordens, separação entre quem opera a mesa, quem calcula o Índice e quem guarda o caixa.

## Ordem objetiva e funcional (sofisticado sem virar monstro)

1. **Simulação primeiro:** um produto, um tipo de contrato, bots operando em ambiente simulado/testnet contra o Índice em construção. Nenhum dinheiro real até a curva se comportar.
2. **Índice mínimo viável:** um produto, poucas praças, coleta e cálculo auditáveis, publicação diária — mesmo que manual no começo.
3. **Mesa mínima viável:** AMM simples + 2–3 bots com inventário simulado, clearing simplificado (margem e liquidação no papel/código), painel de risco.
4. **Só depois:** dinheiro real, mais produtos, perpétuos, provedores externos — cada passo com decisão expressa do Léo e revisão regulatória do desenho (derivativo e corretora no Brasil têm dono regulatório; o desenho precisa nascer sabendo disso, sem travar a fase de simulação).

## Riscos que o desenho precisa encarar desde o escopo

- **Capital dos bots:** market making consome caixa e inventário; bot sem limite vira prejuízo automatizado.
- **Conflito de interesse:** a casa calcula o Índice, opera os bots e faz o clearing — separação de funções e transparência são o que separa mesa de cassino.
- **Liquidez fingida:** bots negociando entre si geram volume que não é mercado; métricas públicas precisam separar volume da casa de volume de terceiros.
- **Preço físico é sujo:** praça sem negócio, unidade que varia, qualidade diferente — o Índice precisa de regra para dia sem preço antes de o contrato precisar dela.
- **Regulação:** futuros/perpétuos e intermediação são atividades reguladas; simulação e metodologia podem avançar já, operação real exige caminho jurídico próprio.

## Próximos passos

- [ ] Léo traz os textos de metodologia do Índice para o repo `akin05pay/-ndice-Akin-`.
- [x] Léo confirmou “Retail Liquidity Provider” e criou o repositório da mesa: `akin05pay/ARM-Akin-Risk-Management-` (26/12/2026).
- [ ] Escolher o primeiro produto do Índice mínimo viável (açaí foi o exemplo de foco; milho/soja/café têm dado público mais fácil para validar o método).
- [ ] Desenhar a simulação da mesa: um contrato, AMM, bots, clearing simplificado.
