# ARM v1 — Livro de ofertas, matching e vocabulário de ordem

Documento de implementação preparado em 27/12/2026, seguindo o roadmap
(`docs/mapa-de-lacunas-e-roadmap.md`, v1) após o “Segue” do Léo.
**Simulação**: sem dinheiro real, sem token, sem participante real, sem
oferta de instrumento financeiro. Números de cenário são ilustrativos e
rotulados; PnL simulado não é resultado esperado.

Marcações: **[Léo]** = visão/decisão do Léo; **[Proposta]** = desenho
desta v1 onde o roadmap não fechava a semântica.

## 1. O que a v1 adiciona

A v0 provava conservação, limites e degradação honesta com cotação da
casa. A v1 adiciona o que transforma cotação em **mercado**: participante
simulado descobre preço com participante simulado num livro de ofertas,
e AMM/bots/RLP viram provedores **dentro** desse mercado, identificados.

| Peça | v1 |
|---|---|
| Livro | Por contrato, matching preço-tempo, fill parcial, cancelamento, alteração, profundidade e market data simulado |
| Ordens | Limitada, a mercado com collar, stop, stop-limit; validades GTC, DAY, IOC, FOK |
| Participantes simulados | Produtor (hedge), cooperativa, indústria, varejo, especulador — contas e grupos econômicos distintos |
| Provedores | Bots alfa/beta/gama, AMM e RLP postam cotação identificada no livro, passiva, com limites/kill switch da v0 |
| Clearing | O mesmo da v0, recebendo os negócios do livro; margem checada antes da ordem e de novo a cada fill |
| Vigilância | Wash/self-trade prevenido e alertado; cancelamento em massa vira alerta para revisão, não acusação |
| Auditoria | Trilha ordem a ordem consultável: recebida, aceita/rejeitada com motivo, fill, cancelamento, alteração, stop, alerta, pausa, liquidação |

## 2. Semântica das ordens **[Proposta]**

- **Prioridade preço-tempo**: melhor preço primeiro; no empate, quem
  chegou antes. Preço do negócio é o da ordem descansando.
- **Limitada**: executa até o preço limite; resto descansa (GTC/DAY),
  cancela (IOC) ou nem começa (FOK).
- **A mercado com collar**: executa contra o livro até
  referência ± collar (padrão 10%); resto cancela. Em mercado magro,
  ordem a mercado sem proteção é cheque em branco.
- **Stop**: dormente fora do livro. Dispara pela **referência do Índice
  e/ou pelo último negócio** (configurável; padrão: ambos, o que vier
  primeiro) e vira ordem a mercado com collar ao redor do disparo.
  Stop-limit dispara e vira limitada no preço declarado — pode não
  executar, e isso fica visível no status.
- **IOC**: executa o que der agora, cancela o resto na hora.
- **FOK**: pré-checa liquidez elegível; sem tudo, nada executa e o
  livro não é tocado.
- **DAY** expira no encerramento da sessão simulada; **GTC** fica.
- **Cancelamento** só pelo dono; **alteração** de preço ou aumento de
  quantidade perde prioridade temporal, reduzir quantidade mantém.
- Quantidade em **contratos inteiros**; preço fora do tick é rejeitado
  com motivo, nunca arredondado em silêncio.

## 3. Como bots, AMM e RLP entram no livro

- Todos postam **ordem limitada identificada** (`bot_casa`, `amm`, `rlp`),
  validade DAY, grupo econômico **“casa”**.
- **Casa não negocia com casa**: self-trade prevention por grupo
  econômico barra bot × bot, bot × AMM e qualquer casamento interno —
  liquidez própria nunca vira volume disfarçado. A tentativa gera
  alerta de wash prevenido.
- **Provedor cota passivo**: cotação que cruzaria o livro público é
  recortada para um tick antes do cruzamento. Provedor não agride
  participante; participante agride a cotação se quiser.
- **Cotação expira com a referência**: referência mudou, cotação velha
  da casa é cancelada e recotada ao redor da nova. Nada de arbitragem
  contra preço morto.
- **RLP segmentado**: cotação RLP só casa com ordem de varejo, com
  melhoria sobre o melhor preço público, e **não entra** na
  profundidade pública por padrão — market data não vende liquidez que
  só o varejo pode tomar como se fosse de todos.
- Limites da v0 continuam valendo dentro do livro: inventário, perda
  com desligamento, kill switch (que cancela as ordens do bot), margem
  no clearing. Volume da casa × volume entre participantes é métrica
  separada em todo relatório.

## 4. Risco pré-negociação e clearing

- Ordem de participante é checada antes de entrar: tamanho, posição
  potencial **incluindo ordens abertas** e margem inicial sobre a
  exposição total do mesmo lado. Sem margem, rejeitada com motivo
  registrado na trilha.
- A cada fill, os dois lados são rechecados (margem, inventário do
  provedor, bot ativo). Descansando que não aguenta mais é cancelada;
  agressora que não aguenta para de casar.
- Negócio do livro liquida no clearing da v0: margem, marcação pela
  referência, funding, liquidação de quem fura a manutenção — com
  cancelamento das ordens abertas da conta liquidada.
- Circuit breaker em salto da referência pausa o passo, cancela
  cotação da casa, marca e liquida; stop dormente espera a retomada.

## 5. Vigilância e trilha

- **Wash/self-trade**: prevenido no matching por grupo econômico
  (duas contas do mesmo dono também não casam entre si) e alertado.
- **Cancelamento em massa**: heurística simples e explicável (ex.: 5+
  cancelamentos somando 50+ contratos em 5 passos) gera **alerta para
  revisão**, rotulado como padrão compatível com spoofing/layering —
  nunca acusação automática. Refresh de provedor, expiração e resto
  IOC/FOK não contam.
- **Trilha ordem a ordem**: todo evento com sequência, passo lógico,
  participante, ordem e motivo; consultável por ordem, participante
  ou tipo. Determinística com a semente do cenário.

## 6. Market data simulado

Melhor bid/ask público, spread em bps, profundidade agregada por nível
(sem RLP por padrão), último preço, VWAP da sessão e volume. É dado de
simulação para desenhar a interface — não é feed profissional nem
preço de mercado real.

## 7. Cenários e testes

`python3 scripts/simular_v1.py` roda três cenários determinísticos
sobre o `ACAI-PERP` (valores ilustrativos):

1. **Descoberta de preço**: produtor, cooperativa, indústria,
   especulador e varejo negociando entre si e com a casa; relatório
   separa volume entre participantes × volume com a casa.
2. **Ordem grande varrendo o livro**: indústria compra 60 contratos a
   mercado contra níveis de participantes e provedores; preço médio e
   impacto em bps sobre o melhor ask aparecem no relatório.
3. **Stop em choque**: referência sobe e cai em degraus, dois stops
   disparam, bots são desligados por kill switch no estresse, tentativa
   de wash é prevenida e cancelamento em massa gera alerta.

Testes: `python3 -m unittest discover -s tests -v` — suíte completa
v0+v1 (prioridade preço-tempo, parcial, IOC, FOK, DAY/GTC, stop que
dispara e que não dispara, collar, cancelamento, alteração com e sem
perda de prioridade, margem rejeitando, tick, wash, casa × casa,
cancelamento em massa, RLP só para varejo, conservação de caixa com
livro, determinismo).

## 8. O que continua fora (v2/v3 e além)

- Leilões de abertura/fechamento/volatilidade, RFQ, block trade — v2.
- Spreads entre elos/praças/calendário como contrato — v2.
- Market making avançado (Avellaneda-Stoikov), funding dinâmico,
  margem de portfólio/SPAN, stress/VaR — v2.
- Opções, superfície de volatilidade, hedge delta/gama/vega/theta,
  cascata de inadimplência/ADL, swap/barter em simulação — v3.
- Referência real do Índice plugada, participante real, dinheiro real,
  token, custódia, KYC/AML, API pública — só com referência madura,
  governança segregada e caminho regulatório validado por
  especialistas, com decisão expressa do Léo.
- Persistência/recuperação de produção: a trilha é em memória e
  determinística para simulação; mesa de verdade exige estado durável
  e replay sem buraco.

## 9. Perguntas para o Léo

1. Stop disparando por referência **e** último negócio está certo, ou
   a casa prefere só referência (oráculo) para o físico mandar?
2. Collar de 10% para ordem a mercado/stop é proteção ou freio demais
   para produto que salta 30% numa chuva?
3. Cotação RLP invisível na profundidade pública: transparência
   correta ou o varejo deveria ver o livro inteiro com selo?
4. Alerta de cancelamento em massa com 5 ordens/50 contratos em 5
   passos: régua boa para começar a calibrar?
5. Próximo degrau é v2 (spreads entre elos) ou plugar a série de
   observação do Índice como referência desta mesa simulada primeiro?
