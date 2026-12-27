# ARM v2 — Spreads, leilões e liquidez sob demanda (simulação)

Documento da v2 construída localmente em 27/12/2026, seguindo o
[mapa de lacunas e roadmap](mapa-de-lacunas-e-roadmap.md): negociar a
estrutura da cadeia, não só o nível do preço.

> **SIMULAÇÃO.** Sem dinheiro real, sem token, sem participante real.
> Referências são simuladas e correlacionadas por construção; valores
> de cenário são ilustrativos e PnL simulado não é resultado esperado.

## 1. Contratos ligados

Quatro contratos de açaí, cada um com livro e clearing próprios da v1,
referências simuladas que andam juntas (beta ao choque comum + choque
idiossincrático por contrato):

| Símbolo | Elo | Praça | Tipo | Referência inicial simulada |
|---|---|---|---|---|
| `ACAI-PRODUTOR-PERP` | produtor | Belém-PA | perpétuo | R$ 18,00/kg |
| `ACAI-VAREJO-PERP` | varejo | Belém-PA | perpétuo | R$ 25,00/kg |
| `ACAI-PRODUTOR-MACAPA-PERP` | produtor | Macapá-AP | perpétuo | R$ 16,50/kg |
| `ACAI-PRODUTOR-FUT-SAFRA` | produtor | Belém-PA | futuro 2027-03-31 | R$ 19,20/kg |

Capital simulado é depositado por contrato (conta em cada clearing);
patrimônio, posições e margem de portfólio agregam as contas do
participante. A arquitetura é genérica para qualquer produto do
cadastro de 92 — açaí continua o símbolo de exemplo **[Léo]**.

## 2. Spread atômico

Spreads definidos: entre elos (`ACAI-VAREJO-PRODUTOR`), entre praças
(`ACAI-PRODUTOR-BELEM-MACAPA`) e calendário
(`ACAI-CALENDARIO-FUT-PERP`). Comprar o spread A−B = comprar a perna A
e vender a perna B; preço do spread = preço A − preço B.

Semântica **[Proposta]**:

- **Tudo ou nada contra os livros das pernas** (spread implícito):
  liquidez das duas pernas, limite de preço do spread, margem e piso
  de stress são checados **antes** de qualquer perna executar, incluindo
  margem/inventário das contrapartes descansando. Se algo falha,
  nenhuma perna anda — atomicidade testada, não torcida.
- Livro próprio de ordens de spread descansando **não** entra na v2;
  a ordem de spread é imediata (executa ou rejeita com motivo).
- **Margem com compensação parcial**: maior entre a margem inicial
  sobre o nocional do spread |A−B| e (1 − haircut) × soma das margens
  isoladas, haircut padrão de **70%**. Menor que a soma das pernas,
  maior que zero — e o patrimônio ainda precisa cobrir a margem de
  portfólio de stress depois da operação (piso do roadmap: margem de
  portfólio nunca abaixo do piso de stress).
- Marcação e liquidação continuam por perna, contra a referência de
  cada elo/praça/vencimento. Contingência quando uma perna suspender
  (referência sem evidência) é desenho do Índice/contrato, ainda não
  código: spread sobre célula sem referência dos dois lados continua
  proibido pelo roadmap.

## 3. Leilões de preço único

Abertura, fechamento e volatilidade: a negociação contínua **pausa**,
ordens descansando de participantes migram para a coleta (cotação da
casa expira), e todos os negócios saem a **um preço de equilíbrio**.

Regra de formação **[Proposta, documentada em `src/arm/leilao.py`]**:

1. Candidatos = preços limite presentes na coleta.
2. Vence o preço que **maximiza o volume executável**; desempate por
   menor desequilíbrio, depois proximidade da referência do Índice,
   depois menor preço (determinístico).
3. Alocação preço-tempo no preço único, com self-trade prevention por
   grupo econômico também no leilão.
4. **Sem cruzamento, sem marca**: leilão sem negócio não publica preço
   como se fosse mercado (critério do roadmap) e gera alerta.
5. Resto: limitada GTC/DAY volta ao livro contínuo; mercado/IOC expira
   no leilão. FOK não entra no leilão nesta v2; stop também não.

## 4. RFQ e block trade registrado

Liquidez sob demanda sem balcão escuro:

- **RFQ**: solicitante pede cotação firme de tamanho; provedores
  identificados (bot da casa, cooperativa, indústria, especulador…)
  respondem com validade escrita. Aceite executa no clearing na melhor
  cotação ou na escolhida, com margem/inventário checados. **Expirada,
  não executa.** Menos de duas cotações válidas gera alerta
  `rfq_sem_competicao` — preço não testado por competição fica marcado.
- **Block**: tamanho mínimo (20 contratos), grupos econômicos
  distintos, preço dentro da banda de ±5% da referência (fora =
  rejeitado + alerta `block_fora_da_banda`), margem dos dois lados e
  **publicação com atraso declarado** (2 passos simulados): o mercado
  vê, com delay escrito — nunca some.

RFQ, block, leilão e spread entram na trilha de auditoria e no market
data (último preço/volume/VWAP) do contrato.

## 5. Market making avançado

Bot tipo **Avellaneda-Stoikov**: preço de reserva
`r = s − q·γ·σ²·τ` e spread
`δ = γ·σ²·τ + (2/γ)·ln(1 + γ/k)`, com inventário q, aversão a risco
γ, volatilidade σ, tempo restante τ e sensibilidade do fluxo k.
Comprado demais, o centro cai; volatilidade alta alarga; perto do fim
da sessão o centro volta à referência para zerar inventário.

Competição fora da amostra (parâmetros fixados antes, semente de
avaliação distinta, fluxo com 30% de seleção adversa, 200 passos):
nesta semente o bot avançado **perdeu** para o bot v0 de skew fixo em
PnL simulado (R$ 3.514 vs R$ 4.255) com cauda parecida (pior PnL
marcado −R$ 1.039 vs −R$ 1.003) — reportado sem maquiagem. Uma semente
não prova superioridade de ninguém; pelo critério do roadmap, o bot
avançado só substitui o da v0 se vencer fora da amostra sem aumentar a
cauda, em várias sementes/regimes. Ele ainda **não** cota no livro da
mesa v2 — competição isolada primeiro.

## 6. Funding dinâmico

Taxa do período responde ao desvio preço × referência, amortecida
pela dispersão da referência (evidência mais fraca, funding mais
contido — dispersão ≠ volatilidade) e ajustada pelo inventário líquido
da casa. Teto duro de ±1% por período nesta v2; transferência entre
comprados e vendidos **soma-zero**, registrada na trilha com taxa,
marca, referência e dispersão.

## 7. Margem de portfólio e stress

Espírito SPAN sem fingir SPAN: reavalia o portfólio inteiro sob
cenários escritos — choque comum ±20%, abertura/fechamento do spread
varejo × produtor, iliquidez com custo de saída — e exige o maior
entre a pior perda de cenário e piso de 2% do nocional bruto. No
cenário (d), o spread da indústria exige R$ 5.550 de margem de
portfólio contra R$ 8.600 da soma isolada, e o pior cenário é o
fechamento do spread — exatamente o risco que a compensação ingênua
esconderia. Posição direcional não ganha desconto: choque de −20%
cobra os mesmos R$ 7.200 da margem isolada.

## 8. Cenários e testes

`python3 scripts/simular_v2.py` roda cinco cenários determinísticos
rotulados SIMULAÇÃO: (a) spread varejo−produtor atômico com choque
correlacionado; (b) leilão de abertura e de volatilidade; (c) RFQ com
competição, block fora da banda rejeitado, block registrado com atraso
e funding no teto; (d) stress spread × direcional; (e) competição de
bots fora da amostra. Conservação de caixa conferida após marcação a
mercado em todos: **R$ 0,00**.

Suíte completa: **55 testes** (13 v0 + 20 v1 + 22 v2), incluindo
atomicidade do spread, margem menor que isolada e maior que zero,
preço único maximizando volume, leilão sem marca, RFQ expirada,
block fora da banda, funding com teto/soma-zero/amortecimento por
dispersão, perda de stress calculada, determinismo.

## 9. O que continua fora (v3 e depois)

Opções call/put, superfície de volatilidade, hedge dinâmico
delta/gama/vega/theta perecível, leilão de liquidação e cascata de
inadimplência/ADL, swap e barter simulados, APIs de market data —
tudo v3 pelo roadmap. Execução fatiada TWAP/VWAP/POV e iceberg com
regra estavam no mapa da v2 e **não** entraram nesta entrega: ficam
registrados como pendência explícita, não como esquecimento. Dinheiro
real, físico, seguro, crédito e token continuam proibidos até
referência madura, governança, capital e regulação juntos.

## 10. Perguntas para o Léo

1. Haircut de compensação do spread em 70% e banda de block em ±5%
   são réguas aceitáveis para a simulação, ou quer mais/menos folga?
2. RFQ com cotação de provedor externo (cooperativa/indústria) além
   dos bots da casa: é o desenho certo, ou RFQ deveria ser só casa?
3. Atraso de publicação do block: 2 passos simulados traduz para
   quanto tempo real no desenho — minutos, fim do dia?
4. Bot avançado perdeu na primeira semente: quer competição em várias
   sementes/regimes agora, ou calibração de γ/k antes?
5. Próximo degrau: v3 (opções/volatilidade) ou fechar a pendência
   TWAP/VWAP/iceberg da v2 antes?
