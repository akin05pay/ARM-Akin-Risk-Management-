# ARM — Mapa de lacunas e roadmap

Documento de desenho preparado em 27/12/2026, a pedido do Léo:
“Não falta mais nenhum algoritmo ou tipo de negociação? Não tem nada
que falta mesmo?” — e, em seguida, “Monta o mapa de lacunas e o
roadmap do ARM”.

Resposta curta: **falta bastante.** A v0 é o esqueleto da mesa, não a
mesa completa. Este documento inventaria o que ela prova, o que ela
explicitamente não é, todas as lacunas por família e a ordem
recomendada para fechá-las em versões — sem dinheiro real e sem
promessa em nenhuma delas.

Marcações: **[Léo]** = visão/decisão do Léo; **[Proposta]** = desenho
desta proposta, para aprovar, riscar ou ajustar. Onde houver dúvida
jurídica/regulatória, o texto diz que exige validação especializada —
nenhum enquadramento é afirmado aqui como fato.

> **SIMULAÇÃO.** Nada neste roadmap autoriza operação com dinheiro
> real, emissão de token ou oferta de instrumento financeiro. Cada
> versão só muda esse estado com decisão expressa do Léo, referência
> madura e caminho regulatório próprio validado por especialistas.

---

## 1. Inventário honesto da v0

### 1.1 O que a v0 prova

A v0, publicada em simulação em 27/12/2026, prova que as peças
centrais da mesa conversam sem criar dinheiro:

| Peça | O que está provado |
|---|---|
| Contrato | Perpétuo/futuro com liquidação financeira contra referência, tick, lote, margem inicial/manutenção, funding com teto; exemplo `ACAI-PERP` (açaí, Belém-PA, elo produtor, lote de 100 kg), arquitetura genérica para os 92 produtos do cadastro-mestre |
| AMM | Cotação ao redor da referência com spread, skew de inventário, impacto por tamanho/profundidade e limite absoluto; é conta no clearing com capital depositado simulado |
| Bots da casa | Três bots identificados (`bot_casa` alfa/beta/gama), capital próprio, cotação com skew, spread que alarga perto do limite, limite de inventário e de perda com desligamento, kill switch; bot não negocia com bot |
| RLP | Retail Liquidity Provider atende varejo com melhoria de preço, conta/limites separados dos bots, tamanho máximo por ordem; teste garante que nunca piora o preço do varejo |
| Clearing | Contas, margem inicial barrando alavancagem excessiva, marcação a mercado pela referência, variation margin, funding soma-zero, liquidação de quem fura a manutenção com penalidade e posição transferida, fundo de garantia simulado |
| Risco | Limites por ordem/participante/exposição da casa, circuit breaker em salto da referência, pausa da mesa registrada |
| Evidência | 13 testes automatizados (conservação de caixa, skew, limites, kill switch, RLP, liquidação, funding, circuit breaker, determinismo) e 3 cenários determinísticos com semente fixa: dia normal, choque do físico (+33% simulado) e estresse de liquidez |

Em uma frase: **a v0 prova conservação, limites e degradação honesta**
— spread alarga, bot desliga, mesa pausa — em vez de fingir liquidez
infinita. Isso é fundação, não produto.

### 1.2 O que a v0 explicitamente não é

- **Não é uma bolsa nem uma corretora.** Não há livro de ofertas de
  participantes, matching engine de produção, contas reais, custódia,
  KYC/KYB, suitability nem market data público.
- **Não negocia contra referência real.** A referência é simulada e
  sempre existe; a interface é um número por passo, pronta para
  receber a série diária de observação do Índice quando ela existir.
  Contingência de referência suspensa é interface documentada, não
  código.
- **Não descobre preço entre participantes.** Quem cota é AMM, bot da
  casa e RLP. Participante não coloca ordem limitada no livro, não
  faz RFQ, não negocia spread nem opção.
- **Não é a curva futura.** Intenção de compra/venda por prazo é dado
  do Índice (inteligência), não ordem executável — distinção que a
  crítica ao motor marcou como decisiva.
- **Não define token nem direito econômico.** Utilidade, referenciado,
  representativo de físico e derivativo tokenizado são estruturas
  diferentes; oráculo sozinho não garante convergência.
- **Não tem promessa regulatória.** Derivativo e intermediação no
  Brasil têm dono regulatório; o enquadramento de cada produto exige
  validação jurídica especializada antes de qualquer operação.

### 1.3 A dependência que manda no roadmap

**[Léo]** Captação e referência primeiro; a mesa volta em simulação
sobre dado em formação. **[Proposta, da resposta à crítica]** O retorno
sério ao ARM pede: série diária publicada por período contínuo
(proposta: 90 dias) nas células do contrato-símbolo, células em nível
A/B de suficiência de evidência de forma persistente, estimador
defendido por competição fora da amostra, contingência de liquidação
escrita e testada, e separação oráculo × mesa operando.

Isso não paralisa o ARM: ele pode e deve evoluir em simulação sobre a
série real em formação. Mas define o que é **construir cedo** (livro,
matching, vigilância — não dependem de referência madura) e o que é
**construir cedo demais** (opção liquidando contra célula magra,
entrega física sem especificação, token sem direito definido).

---

## 2. Mapa de lacunas

Leitura das colunas: **Dependência** = o que precisa existir antes
(referência do Índice, captação, regulação, capital, outra peça do
ARM). **Risco de cedo demais** = o dano concreto de construir antes da
dependência. A versão sugerida está na tabela-resumo da seção 4.

### 2.1 Família A — Tipos de negociação

| Lacuna | O que é | Por que importa para AgroDeri/Índice | Dependência | Risco de cedo demais |
|---|---|---|---|---|
| Livro de ofertas e matching preço-tempo | Fila de ordens de participantes casada por melhor preço e, no empate, ordem de chegada | É onde preço deixa de ser cotação da casa e vira descoberta entre participantes; sem livro, a “bolsa” é só AMM+bots | Nenhuma externa para simular; referência para marcar | Baixo em simulação; alto se abrir para participante real sem vigilância e clearing maduros |
| Ordens limitada, a mercado, stop, stop-limit, IOC, FOK, GTC e validade | Vocabulário completo de instrução do participante, com semântica de execução e expiração | Produtor protege com limitada/stop; indústria executa com IOC/FOK; sem isso só há “aceita a cotação da casa” | Livro/matching | Stop em mercado magro vira cascata de liquidação; exige regra de disparo contra referência/livro e proteção de preço |
| Leilões de abertura, fechamento e volatilidade | Coleta de ordens por janela e casamento a preço único de equilíbrio | Abertura/fechamento viram referência negociada; leilão de volatilidade absorve salto do físico sem executar no escuro | Livro; calendário de pregão | Leilão sem participante é teatro; preço de leilão vazio não pode virar marca oficial |
| RFQ (request for quote) | Participante pede cotação firme para tamanho/prazo, provedores respondem em janela | Negócio grande de indústria/cooperativa não cabe no livro fino; RFQ traz liquidez sob demanda | Bots/RLP/provedores externos; registro de cotação | Cotação indicativa disfarçada de firme destrói confiança; exige validade e obrigação claras |
| Block trade | Negócio grande negociado fora do livro e registrado na mesa com regra de preço e prazo | Cooperativa e indústria movem volume que o livro inicial não absorve | Regra de registro, limites, vigilância | Block sem regra vira mercado paralelo invisível e contamina a referência |
| Opções call/put | Direito de comprar/vender a preço e prazo definidos, com prêmio | Proteção assimétrica: piso para produtor, teto para indústria; é onde gama e volatilidade do físico viram produto | Referência madura, superfície de volatilidade, margem de portfólio, hedge dos bots | Opção sobre célula magra é aposta sobre ruído; vendedor sem hedge/margem quebra no primeiro salto |
| Spreads entre elos, praças e calendário | Contrato sobre a diferença (E3−E1, praça A−B, safra−entressafra) | **[Léo/heterodoxo]** É o instrumento central: atravessador, cooperativa e indústria vivem de margem da cadeia, não só do nível | Referências dos dois lados válidas no mesmo período; margem de spread | Spread com um lado suspenso liquida contra fantasma; exige contingência por perna |
| Swap | Troca de fluxo fixo por fluxo indexado à referência, por período | Indústria/cooperativa trava custo/receita sem rolar futuro todo mês | Referência de liquidação, crédito/contraparte, documentação | Swap sem clearing/garantia vira crédito bilateral disfarçado de derivativo |
| Termo com entrega física | Contrato com entrega de mercadoria especificada em praça e janela | Aproxima derivativo do físico e da logística real; pode ser a ponte com marketplace | Especificação/qualidade, praça de entrega, inspeção, frete, inadimplência física, regulação | Perecível entregue fora de especificação vira disputa de qualidade, perda e frete — o problema que a liquidação financeira evita |
| Barter (relação de troca) | Contrato/referência produção × insumo (ex.: sacas por tonelada de KCl) | **[Crítica]** Prioridade comercial: poder de compra do agricultor em uma razão; conecta crédito rural e margem | Células de insumo/fretes, prazo, crédito, logística | Razão bonita sem prazo/crédito/entrega não é operação; prometer barter sem lastro é promessa de crédito |
| Seguro de perecibilidade e clima | Cobertura contra deterioração, atraso logístico ou evento climático definido | O subjacente que derrete: protege valor comercial, financia estoque perecível | Função de sobrevivência comercial, dado climático, atuária, regulação de seguros (validação especializada) | Seguro sem atuária é aposta da casa; seleção adversa de quem já sabe que vai perder |
| Financiamento de estoque / repo | Caixa contra estoque/produção com recompra, margem e liquidação | Transforma produção parada em garantia e liquidez para o produtor | Custódia/penhor, avaliação pela referência, crédito, jurídico | Financiar estoque perecível sem haircut por decaimento é emprestar contra ativo que apodrece |

### 2.2 Família B — Algoritmos

| Lacuna | O que é | Por que importa | Dependência | Risco de cedo demais |
|---|---|---|---|---|
| Market making avançado (Avellaneda-Stoikov e variantes, fluxo adverso) | Cotação ótima por inventário, volatilidade, tempo e probabilidade de fluxo informado | Bots da v0 usam skew fixo; em choque, cotar bem é sobreviver sem subsidiar quem sabe mais | Série de referência e de fluxo para calibrar; limites já existem | Modelo elegante calibrado em simulação pode cotar apertado demais no físico real e sangrar capital |
| Hedge delta/gama/vega/theta perecível | Ajuste dinâmico de posição conforme preço, curvatura, volatilidade e decaimento do produto | Quem vende opção/spread precisa neutralizar risco; theta aqui é o produto apodrecendo, não só o relógio da opção | Opções/spreads, gregas, liquidez para ajustar | Hedge em mercado magro move o próprio preço e vira a manipulação que se queria evitar |
| Precificação de opções e superfície de volatilidade | Modelo de prêmio por tenor, elo, praça e regime (safra/entressafra), com dispersão ≠ volatilidade | Sem superfície, opção é chute; com ela, volatilidade do físico vira produto quantitativo | Histórico de referência, dispersão com amostra, estimador defendido | Superfície sobre série curta publica precisão falsa e margem errada |
| Execução TWAP/VWAP/iceberg/POV | Fatiar ordem grande no tempo/volume, escondendo tamanho quando permitido | Indústria/cooperativa executa sem atropelar livro fino | Livro, market data, regra de transparência | Iceberg e fatiamento sem vigilância escondem intenção e podem virar layering |
| Margem de portfólio / SPAN | Garantia pelo risco conjunto das posições, com cenários de choque por célula/elo | Spread e hedge não devem pagar margem como se fossem apostas independentes | Clearing, cenários, correlações entre células/elos | Correlação estimada em calmaria some no choque; margem “eficiente” vira subgarantia |
| Stress test, VaR e expected shortfall | Perda em cenário adverso e cauda, por participante, bot, casa e fundo | Dimensiona capital dos bots, fundo de garantia e limites antes do dia ruim | Cenários do físico (clima, quebra, salto), histórico/simulação de agentes | VaR com distribuição errada dá conforto falso; perecível salta, não passeia |
| Leilão de liquidação e cascata de inadimplência/ADL | Vender posição de quem furou margem em leilão; se não bastar, cascata pré-definida (fundo, casa, redução automática de posição vencedora) | Liquidação da v0 transfere posição; em escala, precisa absorver sem quebrar a mesa | Clearing, livro/RFQ para leilão, regra pública de cascata | ADL surpresa destrói confiança; cascata tem que estar escrita antes da primeira posição |
| Funding dinâmico | Taxa do perpétuo que responde a desvio, inventário, dispersão e regime, com teto | Funding fixo/com teto simples não ancora perpétuo quando a referência é magra ou sazonal | Referência diária robusta, marca negociada no livro | Funding agressivo vira transferência escondida e expõe oráculo fraco mais rápido |
| Vigilância anti-manipulação | Detecção e registro de wash trade, spoofing, layering, negociação consigo mesmo, tentativa de mover referência/liquidação | Mesa com bots da casa + oráculo próprio é o desenho que mais precisa provar que não se manipula | Trilha ordem a ordem, identidade/grupo econômico, separação oráculo × mesa | Vigilância depois do escândalo não recupera confiança; mas acusar sem regra publicada também não |
| Backtest e simulação de agentes | Rejogar série histórica e agentes heterogêneos (produtor, indústria, especulador, atravessador) contra regras da mesa | Testa margem, bot e liquidação antes de capital; calibra estimador e limite | Série do Índice, cenários, código determinístico (já há base) | Backtest sobre dado de terceiros/defasado prova só que o passado simulado era fácil |

### 2.3 Família C — Infraestrutura e governança

| Lacuna | O que é | Por que importa | Dependência | Risco de cedo demais |
|---|---|---|---|---|
| Contas segregadas e custódia de garantia | Caixa/garantia de participante separado do caixa da casa, com regra de uso e devolução | Sem segregação, participante financia a casa sem saber | Jurídico/custodiante, clearing, contabilidade | Custódia improvisada mistura patrimônio e inviabiliza qualquer auditoria |
| KYC/AML e suitability | Identidade, origem, perfil e adequação do participante ao risco do instrumento | Derivativo para produtor sem suitability vira venda de alavancagem para quem queria hedge | Cadastro verificado da captação, jurídico/compliance | Coletar dado sensível sem finalidade/base legal cria risco LGPD e reputacional |
| Market data e APIs (REST/WebSocket/FIX) | Preço, livro, negócios, referência e eventos em tempo real, com versão e permissão | Quant e instituição só entram com dado de máquina; é também receita potencial de licenciamento | Livro, referência publicada, controle de acesso | Publicar dado magro como feed profissional vende precisão que não existe |
| Persistência, recuperação e latência | Estado durável, replay de ordens, failover, relógio e sequência sem buraco | Mesa que perde ordem ou duplica execução perde o direito de existir | Arquitetura de produção, testes de falha | Otimizar latência antes de corretude é construir cassino rápido |
| Auditoria ordem a ordem | Trilha imutável de ordem, cotação, negócio, margem, liquidação e intervenção manual | É a prova de que bot da casa, RLP e participante jogaram com a mesma regra | Identidade, relógio, armazenamento, governança | Trilha que a própria mesa pode editar não audita nada |
| Segregação AKIN mede / AgroDeri negocia | Pessoas, sistemas, acesso e decisão separados entre referência e mesa | **[Léo/crítica]** Quem calcula não negocia; é o argumento institucional central | Governança declarada, controle de acesso, comitê | Segregação só no slide é conflito de interesse com nome bonito |
| Direitos do token, se houver | Definir se token é utilidade, referenciado, representativo de físico ou derivativo tokenizado, e o direito exato | Token sem direito definido não converge para o físico e vira promessa | Contrato, custódia/lastro, jurídico/regulatório especializado | Emitir antes de definir direito é o atalho mais caro do projeto |
| Caminho regulatório por produto | Enquadramento, autorização/parceria e limites de cada instrumento e da intermediação | Cada produto (futuro, opção, swap, seguro, crédito, token) pode ter dono regulatório diferente | Validação jurídica especializada, referência madura, governança | Desenhar produto inteiro sobre enquadramento imaginado obriga refazer contrato, margem e distribuição |

### 2.4 Lacunas transversais que não são “feature”

- **Capital dos bots e do RLP [Léo]:** market making consome caixa e
  inventário. A v0 simula capital; não dimensiona quanto capital real
  cada contrato exige por regime, nem quem aporta e com que retorno/
  risco. Sem isso, “vários bots em cada contrato” não escala para os
  92 produtos.
- **Referência negociável vs. referência de liquidação:** marcação
  diária, média de período, índice mensal oficial, referência parcial
  e contingência são objetos diferentes. Cada contrato precisa dizer
  qual usa, antes de negociar.
- **Calendário agrícola:** vencimento, rolagem, safra/entressafra e
  janela de colheita por cultura/região. Calendário financeiro
  genérico apaga o regime que o quant quer negociar.
- **Qualidade e especificação:** manga Tommy ≠ Palmer, banana prata ≠
  nanica, açaí com gradação própria. Contrato sobre especificação
  errada liquida contra produto que ninguém entregaria.
- **Concentração em relação ao físico:** limite de posição comparado
  ao volume físico reportado da célula. Derivativo muito maior que o
  físico que o liquida convida à manipulação do oráculo.

---

## 3. Roadmap em versões **[Proposta]**

Regra que atravessa todas as versões: **simulação e desenho avançam;
dinheiro real, token e promessa, não** — até decisão expressa do Léo,
referência madura nos critérios combinados e caminho regulatório
validado por especialistas. Cada versão fecha com critério verificável,
não com sensação de pronto.

### v1 — Livro, matching e vocabulário de ordem

**Objetivo:** participante simulado descobre preço com participante
simulado; AMM/bots/RLP viram provedores dentro de um mercado, não o
mercado inteiro.

**Entregas:**
- Livro de ofertas por contrato com matching preço-tempo, execução
  parcial, cancelamento e expiração.
- Ordens limitada, a mercado (com proteção de preço), stop,
  stop-limit, IOC, FOK e GTC/dia, com semântica escrita e testada.
- Market data simulado do livro (melhor compra/venda, profundidade,
  negócios) e trilha ordem a ordem determinística.
- Bots/AMM/RLP cotando **no** livro, identificados; métrica separada de
  volume da casa × terceiros.
- Vigilância básica desde o nascimento: wash/self-trade barrado,
  spoofing/layering registrados com regra publicada.
- Backtest/simulação de agentes sobre a série de observação em
  formação, sem tratar dado defasado como verdade.

**Critério de pronto:** suíte de testes prova prioridade preço-tempo,
execução parcial, IOC/FOK, stop sem cascata descontrolada em cenário
de salto, conservação de caixa com livro, e replay determinístico da
trilha. Cenário com participantes simulados forma preço sem nenhum bot
da casa e o relatório mostra isso.

**Continua proibido:** participante real, dinheiro real, token,
promessa de liquidez ou de retorno, ordem stop vendida como proteção
garantida.

**Dependência:** nenhuma externa para construir em simulação;
referência diária em formação para calibrar proteção de preço e stop.

### v2 — Spreads, leilões e liquidez sob demanda

**Objetivo:** negociar a estrutura da cadeia, não só o nível do preço —
o instrumento heterodoxo central **[Léo/heterodoxo]**.

**Entregas:**
- Contratos de spread entre elos (ex.: E3−E1), entre praças e
  calendário de safra, com margem de spread e contingência por perna
  quando um lado suspender.
- Leilões de abertura/fechamento e de volatilidade, com preço de
  equilíbrio e regra para leilão sem participante.
- RFQ com cotação firme, validade e obrigação escritas; block trade
  com registro, faixa de preço e prazo de divulgação.
- Market making avançado em simulação (Avellaneda-Stoikov e variantes)
  competindo contra o skew fixo da v0 fora da amostra; fluxo adverso
  medido.
- Funding dinâmico do perpétuo respondendo a desvio/inventário/
  dispersão, com teto e relatório de transferência.
- Margem de portfólio/SPAN em simulação, stress test e expected
  shortfall por participante/bot/casa/fundo.
- Execução fatiada TWAP/VWAP/POV para ordem grande simulada; iceberg
  só com regra de transparência e vigilância correspondente.

**Critério de pronto:** spread liquida em simulação inclusive no mês
em que uma perna suspende, pela contingência escrita; leilão sem
participante não produz marca; RFQ expirada não executa; margem de
portfólio nunca fica abaixo do piso de stress definido; bot avançado
só substitui o da v0 se vencer fora da amostra sem aumentar cauda.

**Continua proibido:** dinheiro real, spread sobre célula sem
referência dos dois lados, block fora de registro, iceberg sem regra.

**Dependência:** série por elo publicada com nível de evidência,
captação diária rodando, estimador do Índice defendido por prova.

### v3 — Opções, volatilidade e hedge dinâmico

**Objetivo:** proteção assimétrica e linguagem quantitativa completa:
delta, gama, vega e theta perecível sobre referência que aguenta.

**Entregas:**
- Opções call/put sobre índice mensal/média de período e sobre spread,
  com especificação, exercício/liquidação financeira e contingência.
- Superfície de volatilidade por tenor/elo/praça/regime, com amostra
  exibida; dispersão contemporânea separada de volatilidade temporal.
- Precificação e gregas, hedge dinâmico delta/gama/vega/theta dos
  bots/RLP com limite de impacto no próprio mercado.
- Leilão de liquidação e cascata de inadimplência/ADL escrita,
  testada em estresse com múltiplas liquidações simultâneas.
- Swap indexado em simulação, com documentação de fluxo, garantia e
  inadimplência; barter como contrato simulado com prazo/crédito/
  logística explícitos, a partir do AKIN Barter Index.
- APIs de market data (REST/WebSocket) em ambiente simulado/fechado,
  com versão, permissão e trilha; FIX só se houver demanda
  institucional concreta.

**Critério de pronto:** opção precificada reproduzível a partir da
superfície publicada; hedge reduz cauda em estresse sem mover a
referência; cascata de inadimplência absorve o cenário desenhado sem
caixa negativo escondido; nenhum contrato liquida contra dia magro.

**Continua proibido:** vender opção para participante real, prometer
piso/teto como garantia, margem “eficiente” abaixo do stress.

**Dependência:** referência madura (critérios da seção 1.3), histórico
para volatilidade, governança segregada operando, desenho regulatório
do produto validado por especialistas antes de qualquer oferta.

### Só com referência madura e regulação validada

**Objetivo:** sair da simulação apenas onde houver referência,
governança, capital e enquadramento — produto a produto, nunca a mesa
inteira de uma vez.

**Candidatos, nesta ordem de prudência:**
1. Contrato financeiro simples sobre célula/elo com nível A/B
   persistente, liquidação por média de período/índice oficial e
   contingência testada — se e como o enquadramento permitir.
2. Spread entre elos com os dois lados maduros.
3. Opções com margem de portfólio e hedge comprovados em simulação
   longa.
4. Barter/swap com crédito, garantia e documentação próprios.
5. Termo com entrega física, seguro de perecibilidade/clima,
   financiamento de estoque/repo — cada um com especificação,
   custódia/atuária/crédito e validação especializada próprios.
6. Token, apenas com direito econômico definido em contrato, lastro/
   custódia quando aplicável e caminho regulatório próprio. Token é a
   última camada, não o atalho para pular as anteriores.

**Critério de entrada (todos, não um):** referência nos critérios da
seção 1.3; segregação AKIN mede/AgroDeri negocia operando com pessoas
e sistemas; contas segregadas/custódia e KYC/AML/suitability prontos;
vigilância e auditoria ordem a ordem funcionando; capital de bots/RLP/
fundo dimensionado por stress; contingência e cascata escritas e
testadas; validação jurídica/regulatória especializada do produto
específico; decisão expressa do Léo registrada.

**Continua proibido mesmo aqui:** prometer retorno, liquidez ou
convergência token↔físico sem direito contratual; usar relato selado
do oráculo na mesa; bot da casa se passar por demanda orgânica;
liquidar contra referência suspensa fora da contingência publicada.

---

## 4. Ordem recomendada e alternativas

**Ordem recomendada [Proposta]: livro + matching e tipos de ordem →
spreads entre elos → opções.**

Justificativa: o livro é a peça que transforma cotação da casa em
mercado entre participantes e destrava leilão, RFQ, vigilância,
market data e execução fatiada. Spread vem em seguida porque é o
instrumento heterodoxo que só a AKIN pode oferecer — margem da cadeia
medida pelo próprio oráculo — e porque exige menos volatilidade
histórica que opção. Opção vem depois porque gama sem superfície de
volatilidade, margem de portfólio e hedge é risco vendido sem preço.

**Alternativas e o que muda:**

| Se o Léo priorizar… | O que antecipa | O que atrasa / risco |
|---|---|---|
| Barter como produto comercial | Células de insumo/fretes, AKIN Barter Index, contrato de troca simulado | Livro/opções; risco de virar crédito sem desenho de crédito |
| Opções para atrair quant | Superfície de volatilidade, gregas, margem de portfólio | Spread e leilão; risco de precificar cauda sem histórico |
| RFQ/block para indústria/cooperativa | Liquidez sob demanda e registro de negócio grande | Livro público fino por mais tempo; risco de mercado invisível se o registro falhar |
| Token/comunidade | Direito do token, custódia/lastro, jurídico | Tudo o resto; risco máximo de promessa antes de referência e contrato |
| Entrega física/marketplace transacional | Especificação, inspeção, logística, pagamento | Derivativo financeiro; risco operacional de perecível virar disputa |

Nenhuma alternativa elimina a dependência central: **sem captação
diária e referência com evidência, qualquer ordem constrói mercado
sobre número fraco.** A arquitetura pode andar em simulação; a
credibilidade, não.

---

## 5. Tabela-resumo: lacuna × versão × dependência

| Lacuna | Versão | Dependência principal |
|---|---|---|
| Livro de ofertas e matching preço-tempo | v1 | Nenhuma externa (simulação) |
| Ordens limitada/mercado/stop/stop-limit/IOC/FOK/GTC | v1 | Livro; regra de disparo/proteção |
| Vigilância básica (wash/self-trade, registro de spoofing/layering) | v1 | Trilha ordem a ordem, identidade/grupo |
| Market data simulado e auditoria ordem a ordem | v1 | Livro, relógio/sequência |
| Backtest e simulação de agentes | v1–v2 | Série em formação; dado histórico com rótulo |
| Spreads entre elos/praças/calendário | v2 | Referências dos dois lados, contingência por perna |
| Leilões abertura/fechamento/volatilidade | v2 | Livro, calendário, participantes simulados |
| RFQ e block trade registrado | v2 | Provedores, regra de firmeza/registro |
| Market making avançado e fluxo adverso | v2 | Fluxo/referência para calibrar fora da amostra |
| Funding dinâmico | v2 | Referência diária robusta, marca no livro |
| Margem de portfólio/SPAN, stress/VaR/ES | v2–v3 | Cenários, correlações, clearing |
| Execução TWAP/VWAP/POV; iceberg com regra | v2 | Livro, market data, vigilância |
| Opções call/put | v3 | Referência madura, volatilidade, margem/hedge |
| Superfície de volatilidade e precificação | v3 | Histórico, dispersão com amostra |
| Hedge delta/gama/vega/theta perecível | v3 | Opções/spreads, liquidez para ajustar |
| Leilão de liquidação e cascata/ADL | v3 | Clearing, livro/RFQ, regra pública |
| Swap indexado (simulação) | v3 | Referência de liquidação, garantia/documentação |
| Barter como contrato (simulação) | v3 | Insumos/fretes, prazo, crédito, logística |
| APIs REST/WebSocket fechadas; FIX sob demanda | v3 | Market data, permissão, versão |
| Contas segregadas/custódia, KYC/AML/suitability | Pré-operação | Jurídico/custodiante/compliance especializados |
| Persistência/recuperação/latência de produção | Pré-operação | Arquitetura de produção, testes de falha |
| Segregação AKIN mede/AgroDeri negocia operando | Pré-operação | Governança, pessoas, sistemas, acesso |
| Contrato financeiro real simples | Só madura/regulação | Critérios da seção 1.3 + validação especializada |
| Termo com entrega física | Só madura/regulação | Especificação, inspeção, logística, inadimplência |
| Seguro perecibilidade/clima | Só madura/regulação | Sobrevivência comercial, clima, atuária, jurídico |
| Financiamento de estoque/repo | Só madura/regulação | Custódia/penhor, haircut por decaimento, crédito |
| Token com direito definido | Só madura/regulação | Contrato, lastro/custódia, jurídico especializado |

---

## 6. Perguntas para o Léo decidir (máx. 5)

1. **Ordem do roadmap:** confirma livro+matching → spreads entre elos →
   opções, ou quer antecipar barter, RFQ/block ou opções por razão
   comercial?
2. **Contrato-símbolo da simulação séria:** continua `ACAI-PERP`
   (açaí, Belém, elo produtor) como símbolo, mesmo com arquitetura
   para os 92 — ou a v1 já nasce multi-contrato em simulação?
3. **Capital da casa:** bots e RLP serão capital próprio da AgroDeri,
   provedores externos convidados, ou híbrido — e quem define o limite
   de perda aceitável por contrato/regime?
4. **Transparência da casa:** volume, inventário agregado e PnL dos
   bots/RLP serão publicados com que atraso e granularidade para
   provar que liquidez própria não é demanda orgânica?
5. **Régua de saída da simulação:** os critérios da seção 1.3 (série
   contínua, nível A/B persistente, estimador por prova, contingência
   testada, segregação operando) são o “redondo” do Léo, ou ele põe a
   régua em outro lugar?

---

## 7. Resumo em uma frase

O ARM v0 prova que a mesa conserva caixa, respeita limite e degrada
com honestidade; o roadmap transforma cotação da casa em mercado entre
participantes (v1), negocia a estrutura da cadeia (v2), precifica
proteção assimétrica e cauda perecível (v3) — e só encosta em
dinheiro real, físico, seguro, crédito ou token quando referência,
governança, capital e regulação aguentarem juntos.
