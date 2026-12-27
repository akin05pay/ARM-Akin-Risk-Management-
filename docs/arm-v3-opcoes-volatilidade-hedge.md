# ARM v3 — Opções, volatilidade e hedge dinâmico (simulação)

Documento da v3 construída localmente em 27/12/2026, seguindo o
[mapa de lacunas e roadmap](mapa-de-lacunas-e-roadmap.md). Inclui a
pendência explícita da v2 (execução fatiada TWAP/VWAP/POV e iceberg).

> **SIMULAÇÃO.** Nada aqui é oferta, proteção garantida ou instrumento
> negociável. Prêmio e PnL simulados não são resultado esperado.
> Parâmetros de volatilidade e perecibilidade são ilustrativos.

## 1. O que a v3 adiciona

- **Opções europeias call/put** com liquidação financeira contra a
  **média da referência do Índice no período** (janela e mínimo de
  observações na especificação) — nunca contra um dia fino.
- **Precificação Black-76** transparente e reproduzível, gregas
  analíticas testadas por diferenças finitas, vol implícita só a partir
  de preço negociado (simulado).
- **Theta perecível**: decomposição do decaimento em financeiro +
  deterioração comercial do lote.
- **Superfície de volatilidade** por tenor × moneyness, com estrutura
  para elo/praça/regime, origem registrada (hipótese × negócios) e
  checagens básicas de não-arbitragem.
- **Hedge dinâmico** de market maker de opções no livro do subjacente
  (v1), com custo e erro reportados em caminho calmo e em salto.
- **Cascata de inadimplência** escrita e testada em stress extremo,
  com ADL/haircut dos vencedores só como último recurso registrado.
- **Swap** fixo × média e **barter** razão de troca produto × insumo
  em simulação.
- **Execução fatiada** TWAP/VWAP/POV e **iceberg** declarado,
  integrados ao livro (pendência da v2).
- Vigilância/trilha estendidas: wash em opção, margem do lançador,
  chamada de margem, contingência de referência, cascata, hedge,
  swap/barter e reposição de iceberg ficam registrados.

Código: `src/arm/opcoes.py`, `mesa_v3.py`, `cascata.py`,
`swap_barter.py`, `execucao.py`, `simulacao_v3.py`;
cenários em `scripts/simular_v3.py`; testes em `tests/test_arm_v3.py`
(25 novos; suíte completa v0+v1+v2+v3 = 80 testes).

## 2. Semântica das opções [Proposta]

- Europeia, liquidação financeira: payoff do comprador =
  `max(média − strike, 0)` (call) ou `max(strike − média, 0)` (put),
  × lote × contratos. Sem entrega física.
- **Prêmio pago na entrada** pelo comprador, transferência de caixa no
  clearing. Comprador **não recebe chamada além do prêmio** — testado.
- **Lançador** (posição vendida líquida) tem **margem por stress**:
  pior perda de recompra em choques de forward (−40%…+60%) com alta de
  vol (+20 p.p.), líquida do prêmio recebido. Sem caixa para a margem,
  o lançamento é rejeitado e alertado. Marcação recalcula a reserva;
  caixa abaixo da reserva gera **chamada de margem registrada** (alerta
  e trilha; liquidação forçada de opção lançada fica como desenho a
  decidir, não automatismo silencioso).
- Wash/self-trade em opção é prevenido por grupo econômico, como no
  livro.
- **Contingência de referência**: observações válidas abaixo do mínimo
  → se houver última referência válida declarada, a janela é completada
  com ela, fato alertado e média rotulada contingência; sem última
  válida, a liquidação é **adiada**. Nenhum contrato liquida contra dia
  magro em silêncio (critério do roadmap).

## 3. Modelo e limites

Black-76 (opção sobre forward/referência): prêmio e gregas
delta/gama/vega/theta/rho analíticos, conferidos por diferenças
finitas nos testes; paridade put-call exata no modelo.

Limites escritos, sem maquiagem:

- volatilidade constante no ponto da superfície, lognormalidade, sem
  saltos, sem custo de transação, referência tratada como negociável —
  num físico perecível e regional, cada hipótese dessas é uma
  simplificação que o preço real cobraria;
- **vol implícita só existe de preço negociado.** A superfície padrão
  da v3 é **hipótese rotulada** (`origem="hipotese"`, amostra 0):
  skew de put e estrutura a termo ilustrativos, não medição;
- **dispersão ≠ volatilidade**: dispersão contemporânea entre
  informantes do oráculo não entra na superfície como volatilidade
  temporal. Volatilidade exige série no tempo;
- interpolação bilinear em (tenor, ln moneyness), extrapolação plana
  nas bordas; checagens de não-arbitragem são básicas (variância total
  não decrescente em tenor, call decrescente e convexa em strike,
  paridade) — não são prova completa.

## 4. Theta perecível

O lote deteriora: `V(t) = Q0 × S(t,X) × P(t,q)`, com `S` a fração ainda
comercializável sob condições X (temperatura, umidade, refrigeração,
variedade, maturação, embalagem, transporte). Na simulação,
`S(t,X) = exp(−λ(X)·t)` com **λ ilustrativo** — nenhuma curva
agronômica real é afirmada; calibrar S é trabalho de campo/atuária,
fora da v3.

Valor da opção sobre o lote: `V = S(idade do lote) × V_Black76`.
Decaimento total decomposto e testado por diferença finita:

- theta financeiro: o relógio do modelo;
- **theta perecível = −λ·V**: a deterioração corrói o valor mesmo se o
  preço de referência ficar parado.

No cenário (b), put ATM 3m com lote de 30 dias e λ ilustrativo
1,20/ano: theta financeiro −R$ 2,82/kg/ano, perecível −R$ 1,54,
total −R$ 4,10. Hedge que ignora a deterioração hedgea um lote que já
não existe inteiro — delta/gama/vega também são escalados por S.

## 5. Superfície de volatilidade

`SuperficieVolatilidade` carrega elo, praça, regime, origem e amostra
de negócios; `CatalogoSuperficies` guarda uma por
(elo, praça, regime) e **não inventa** superfície para chave ausente.
Grade padrão ilustrativa (forward R$ 18): vol ATM de 38,9% (1m) a
41,0% (12m), skew de put até ~46–48% em moneyness 0,70. Zero violações
nas checagens básicas. Superfície de verdade nasce de negócios e
série — quando houver, a origem muda e a amostra aparece.

## 6. Hedge dinâmico

Market maker que lançou opções rebalanceia o **delta no livro do
subjacente** (contratos inteiros, ordem a mercado com collar da v1),
reportando custo vs referência (slippage + taxas) e delta residual.

Cenário (c), valores ilustrativos: mm lançou 20 puts ATM, delta
+9,20 contratos equivalentes, hedge inicial vendeu 9 no livro.

- Caminho calmo (18,00→18,30→17,90→18,10, rebalanceando): erro de
  hedge simulado **−R$ 184,39** (custos e gama discreto).
- Salto 18,00→14,40 (−20%) sem rebalancear no caminho: erro
  **−R$ 1.543,38**. Gama em choque não se hedgea com o preço de ontem;
  prateleira esvaziando é exatamente quando o hedge fica caro e
  atrasado. Hedge reduz exposição — nunca é promessa de neutralidade.

## 7. Cascata de inadimplência

Ordem escrita, do recurso do inadimplente ao último recurso:

1. margem/caixa do inadimplente;
2. contribuição do inadimplente ao fundo de garantia;
3. **capital da casa reservado** (skin-in-the-game: a casa perde antes
   de mutualizar);
4. fundo de garantia mutualizado dos demais (rateio proporcional);
5. **ADL/haircut dos vencedores** — último recurso, sempre registrado:
   quem tinha a receber recebe menos, proporcionalmente.

Se nem a cascata cobre, o resto é **perda descoberta explícita** no
resultado. Nunca caixa negativo escondido.

Cenário (d), choque ilustrativo extremo (média +150%): payoff devido
R$ 13.500,00; caixa do lançador R$ 8.216,90 → contribuição dele
R$ 500,00 → capital da casa R$ 1.000,00 → fundo mutualizado
R$ 2.000,00 → ADL R$ 1.783,10; pago R$ 11.716,90, descoberta R$ 0,00.
Conservação de caixa conferida transferência a transferência (contas
`casa_capital` e `fundo_garantia_v3` dentro do clearing).

## 8. Swap e barter em simulação

- **Swap** fixo × média: quem recebe fixo ganha quando a média cai e
  **paga quando ela sobe** — sem assimetria, sem prêmio, sem proteção
  gratuita. Cenário (e): fixo R$ 18,00 × média R$ 14,00, 10 contratos
  → R$ 4.000,00 simulados ao produtor.
- **Barter** razão de troca: travar sacas por tonelada de insumo.
  Exemplo ilustrativo clássico: KCl R$ 3.000→4.200/t e soja
  R$ 120→105/saca levam a razão de 25 para 40 sacas/t; trava em 25
  liquida R$ 15.750,00 simulados em 10 t — **antes** de prazo, custo
  financeiro, crédito, qualidade e logística, que a operação real
  cobraria e esta simulação não cobra (limite declarado).
- Pagador sem caixa: liquidação rejeitada e alertada; a simulação não
  cria caixa do nada.

## 9. Execução fatiada e iceberg (pendência da v2)

- **TWAP**: fatias iguais por passo, resto na última; não executado
  acumula para o passo seguinte e o resíduo final é reportado.
- **VWAP**: fatias proporcionais ao perfil de volume esperado
  declarado (perfil é hipótese do participante; sem perfil, sem VWAP).
- **POV**: fatia = % do volume observado no passo anterior, com teto
  opcional; volume zero = fatia zero.
- **Iceberg declarado**: visível pequeno descansando, reposição
  automática da fatia a cada execução até completar ou acabar a
  liquidez no preço; parte oculta fora da profundidade pública e
  reposição registrada na trilha — regra pública, não disfarce.
- Toda ordem filha passa pelo livro da v1: margem, collar, vigilância
  e trilha valem fatia a fatia. Cenário (f): TWAP de 15 em 5 fatias de
  3 executou tudo a preço médio R$ 18,0620; iceberg de 9 com visível 3
  executou em 3 reposições a R$ 18,0789 (ilustrativo).

## 10. Cenários determinísticos (`scripts/simular_v3.py`)

| Cenário | Resultado simulado (ilustrativo) |
|---|---|
| a) Put do produtor | prêmio R$ 614,23; média R$ 14,00; payoff R$ 2.000,00; líquido R$ 1.385,77 |
| b) Superfície/theta perecível | 0 violações; theta total −R$ 4,10/kg/ano (fin. −2,82, perecível −1,54) |
| c) Hedge calmo × salto | erro −R$ 184,39 calmo; −R$ 1.543,38 no salto de −20% |
| d) Cascata stress extremo | devido R$ 13.500,00; pago R$ 11.716,90; ADL R$ 1.783,10; descoberta R$ 0,00 |
| e) Swap/barter | swap R$ 4.000,00; barter razão 25→40 sacas/t, R$ 15.750,00 em 10 t |
| f) TWAP/iceberg | 15/15 e 9/9 executados, resíduo zero |

Conservação de caixa R$ 0,00 nos seis cenários, após marcação.

## 11. O que continua fora

Real só com **referência madura e regulação validada**, produto a
produto: contrato financeiro real, termo com entrega física, seguro
de perecibilidade/clima, financiamento de estoque/repo, crédito e
**token por último** (direito definido em contrato, lastro/custódia,
jurídico especializado). Também fora da v3: opções sobre spread,
exercício americano, leilão de liquidação de posição de opções,
liquidação forçada automática de lançador em chamada de margem, APIs
de market data, contas segregadas/custódia, KYC/AML/suitability e
persistência de produção — cada um com dependência escrita no mapa de
lacunas. Continua proibido: vender opção para participante real,
prometer piso/teto como garantia, margem abaixo do stress.

## 12. Perguntas para o Léo decidir

1. **Strike e janela padrão** da opção-símbolo: put ATM/OTM sobre média
   de 20 dias é o desenho certo para o produtor, ou a janela deve
   seguir o ciclo de cada produto (safra, perecibilidade)?
2. **Quem lança opção** na simulação séria: só bots/RLP da casa com
   capital próprio, ou participante simulado também lança — e qual o
   limite de perda aceitável do lançador da casa por regime?
3. **Cascata**: capital da casa antes do fundo mutualizado está certo
   para a tese de confiança, e ADL/haircut de vencedores é aceitável
   como último recurso escrito — ou prefere perda descoberta assumida
   pela casa acima de certo ponto?
4. **Barter**: a razão produto × insumo entra como contrato da mesa ou
   primeiro como índice publicado (AKIN Barter) para criar a
   referência antes do contrato?
5. **Theta perecível**: quem calibra S(t,X) de verdade — campo com
   cooperativas, literatura agronômica, ou os dois — e para quais
   produtos primeiro?
