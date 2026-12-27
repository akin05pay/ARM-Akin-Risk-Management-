# ARM — Akin Risk Management

Motor de back-end e integrações da **agroderi.broker**: a infraestrutura da mesa de trade nova da AKIN.

> **SIMULAÇÃO.** Nada aqui opera dinheiro real, emite token ou oferece
> instrumento financeiro. Valores de cenário são ilustrativos e PnL
> simulado não é resultado esperado.

## O que é

A arquitetura que orquestra, todos os dias, o que o preço da realidade do agricultor — medido pelo Índice AKIN — traz para o mercado: ordens, liquidez, equilíbrio e risco. **AKIN mede, AgroDeri negocia**: o ARM consome a referência do Índice, não a produz.

Peças da v0:

- **Contrato** perpétuo/futuro com liquidação financeira contra a referência do Índice (exemplo: `ACAI-PERP`, lote de 100 kg), tick, margens e funding com teto.
- **Bots de market making próprios** em cada contrato, identificados como bots da casa, com capital depositado (simulado), regra de cotação com skew de inventário, limites duros e kill switch.
- **Automated Market Maker (AMM)** para liquidez inicial onde ainda não há contraparte, com impacto de preço e limite de inventário.
- **Retail Liquidity Provider (RLP)**: atendimento do fluxo de varejo com melhoria de preço, conta e limites separados dos bots da casa.
- **Clearing automatizado**: margem inicial/manutenção, marcação a mercado pela referência, funding, liquidação de quem fura a margem e fundo de garantia simulado.
- **Risco e supervisão**: limites por ordem/participante/casa, circuit breaker em salto da referência e pausa da mesa.

Peças da v1 (livro e matching):

- **Livro de ofertas** por contrato com matching preço-tempo, fill parcial, cancelamento e alteração de ordem.
- **Vocabulário de ordem**: limitada, a mercado com collar de proteção, stop e stop-limit; validades GTC, DAY, IOC e FOK.
- **Participantes simulados** (produtor, cooperativa, indústria, varejo, especulador) descobrindo preço entre si; bots/AMM/RLP cotam dentro do livro, identificados, sem casa negociar com casa.
- **Vigilância e auditoria desde o nascimento**: wash/self-trade prevenido e alertado, cancelamento em massa como alerta para revisão, trilha ordem a ordem consultável.
- **Market data simulado**: melhor bid/ask público, profundidade, último preço e VWAP da sessão.

Peças da v2 (spreads, leilões e liquidez sob demanda):

- **Contratos ligados** do mesmo produto em elos/praças/vencimentos diferentes (açaí produtor/varejo/Macapá/futuro safra), referências simuladas correlacionadas, livro e clearing por contrato.
- **Ordem de spread atômica** entre elos, praças e calendário: as duas pernas executam ou nenhuma, margem com compensação parcial (haircut de 70%) e piso de stress.
- **Leilões** de abertura, fechamento e volatilidade a preço único que maximiza volume; leilão sem cruzamento não produz marca.
- **RFQ** com cotação firme, validade e alerta sem competição; **block trade registrado** dentro de banda da referência, publicado com atraso declarado.
- **Bot Avellaneda-Stoikov** competindo com o bot da v0 fora da amostra (perdeu na primeira semente — reportado sem maquiagem), **funding dinâmico** com teto e soma-zero, **margem de portfólio** por cenários de stress escritos.

Peças da v3 (opções, volatilidade e hedge dinâmico):

- **Opções europeias call/put** com liquidação financeira contra a média da referência no período (nunca um dia fino), prêmio pago na entrada, margem do lançador por stress e contingência de referência escrita.
- **Precificação Black-76 e gregas** testadas por diferenças finitas; **superfície de volatilidade** por tenor/moneyness com estrutura elo/praça/regime, origem registrada (hipótese × negócios) e checagens de não-arbitragem — dispersão não é volatilidade.
- **Theta perecível**: decaimento decomposto em financeiro + deterioração comercial S(t,X) do lote, parâmetros ilustrativos rotulados.
- **Hedge dinâmico** delta no livro do subjacente, com custo e erro reportados em mercado calmo e em salto; **cascata de inadimplência** na ordem margem → contribuição do inadimplente → capital da casa → fundo mutualizado → ADL por último.
- **Swap** fixo × média e **barter** razão de troca produto × insumo em simulação; **execução fatiada TWAP/VWAP/POV e iceberg** declarado (pendência da v2) integrados ao livro.

## Estado

- Repositório criado em 26/12/2026, do zero. **v0 funcional em simulação** construída em 27/12/2026: código Python só com biblioteca padrão, três cenários determinísticos (dia normal, choque do físico, estresse de liquidez) e testes automatizados.
- **v1 (livro e matching) construída localmente em 27/12/2026**, seguindo o roadmap: livro preço-tempo, tipos de ordem, participantes simulados, provedores no livro, vigilância/trilha e três cenários novos determinísticos.
- **v2 (spreads, leilões e liquidez sob demanda) construída localmente em 27/12/2026**: contratos ligados, spread atômico, leilões de preço único, RFQ/block registrado, bot avançado, funding dinâmico, margem de portfólio/stress e cinco cenários determinísticos. Pendência explícita da v2: execução fatiada TWAP/VWAP/POV e iceberg com regra.
- **v3 (opções, volatilidade e hedge dinâmico) construída localmente em 27/12/2026**: opções europeias contra média do período, Black-76/gregas, superfície de volatilidade, theta perecível, hedge dinâmico, cascata de inadimplência, swap/barter, execução fatiada/iceberg (pendência da v2 fechada) e seis cenários determinísticos; suíte completa com 80 testes.
- Ordem objetiva e funcional: simulação primeiro. Dinheiro real só depois que a referência do Índice aguentar, a curva se comportar e houver decisão expressa e caminho regulatório próprio.

## Como rodar

```sh
python3 scripts/simular.py                  # cenários v0 rotulados SIMULAÇÃO
python3 scripts/simular_v1.py               # cenários v1: livro e matching
python3 scripts/simular_v2.py               # cenários v2: spreads/leilões/RFQ
python3 scripts/simular_v3.py               # cenários v3: opções/vol/hedge/cascata
python3 -m unittest discover -s tests -v    # suíte completa v0+v1+v2+v3 (80 testes)
```

## Comece por aqui

- [`docs/arm-v3-opcoes-volatilidade-hedge.md`](docs/arm-v3-opcoes-volatilidade-hedge.md) — v3: opções contra média do período, Black-76/gregas, superfície de volatilidade, theta perecível, hedge dinâmico, cascata de inadimplência, swap/barter, execução fatiada/iceberg e o que continua fora.
- [`docs/arm-v2-spreads-leiloes-rfq.md`](docs/arm-v2-spreads-leiloes-rfq.md) — v2: contratos ligados, spread atômico e margem de compensação, leilões de preço único, RFQ/block, bot Avellaneda-Stoikov, funding dinâmico, margem de portfólio/stress e o que continua fora.
- [`docs/arm-v1-livro-e-matching.md`](docs/arm-v1-livro-e-matching.md) — v1: livro de ofertas, matching preço-tempo, semântica das ordens, provedores no livro, vigilância/trilha e o que continua fora.
- [`docs/arquitetura-arm-v0.md`](docs/arquitetura-arm-v0.md) — arquitetura da simulação: contrato, AMM, bots, RLP, clearing, risco, cenários e o que fica fora da v0.
- [`docs/mapa-de-lacunas-e-roadmap.md`](docs/mapa-de-lacunas-e-roadmap.md) — o que falta para a mesa ser completa: negociação, algoritmos e infraestrutura, com roadmap v1/v2/v3 e critérios de pronto.
- [`docs/escopo-indice-e-mesa-de-trade.md`](docs/escopo-indice-e-mesa-de-trade.md) — escopo inicial das duas perspectivas (Índice AKIN + mesa de trade), camadas de arquitetura, ordem de construção e riscos do desenho.
