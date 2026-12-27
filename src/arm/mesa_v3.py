"""Mesa ARM v3 em simulação: opções, hedge dinâmico, cascata, swap/barter.

Estende a MesaV1 (livro/clearing do subjacente) sem reescrevê-la:
- prêmio de opção é transferência de caixa entre contas do clearing;
  comprador paga na entrada e NÃO recebe chamada além do prêmio;
- lançador (posição vendida líquida) tem margem por stress reservada e
  chamada de margem registrada quando o caixa não cobre a reserva;
- vencimento liquida contra a MÉDIA da referência no período, com
  contingência escrita: observação insuficiente completa a janela com
  a última referência válida declarada (fato registrado e alertado) ou
  ADIA a liquidação — nunca liquida contra um dia fino em silêncio;
- inadimplência no vencimento passa pela cascata (margem → contribuição
  do inadimplente → capital da casa → fundo mutualizado → ADL/haircut
  dos vencedores como último recurso registrado);
- hedge dinâmico rebalanceia delta no livro do subjacente (v1), com
  custo de execução reportado; hedge reduz exposição, não a elimina —
  em salto, o erro aparece e é reportado;
- swap/barter liquidam em dinheiro simulado entre contas, com checagem
  de caixa do pagador.

SIMULAÇÃO: sem dinheiro real, sem token, sem promessa de proteção.
"""
from dataclasses import dataclass, field

from .cascata import CascataInadimplencia, ResultadoCascata
from .mesa_v1 import MesaV1
from .opcoes import (CondicoesPerecibilidade, Opcao, SuperficieVolatilidade,
                     gregas_opcao, margem_lancador_stress, preco_opcao)
from .ordens import Lado, TipoOrdem
from .swap_barter import BarterRazao, SwapPreco


@dataclass
class ResultadoNegocioOpcao:
    executado: bool
    motivo: str = ""
    premio_total: float = 0.0
    margem_lancador: float = 0.0


@dataclass
class ResultadoVencimento:
    simbolo: str
    liquidado: bool
    motivo: str = ""
    referencia_media: float | None = None
    observacoes_validas: int = 0
    contingencia: bool = False
    payoff_total_devido: float = 0.0
    payoff_total_pago: float = 0.0
    haircut_vencedores: float = 0.0
    cascatas: list[ResultadoCascata] = field(default_factory=list)


@dataclass
class ResultadoHedge:
    participante: str
    delta_opcoes_contratos: float
    posicao_subjacente_antes: float
    posicao_subjacente_depois: float
    contratos_negociados: int
    preco_medio_execucao: float | None
    custo_vs_referencia: float   # slippage + taxas estimadas (R$)
    delta_residual_contratos: float


class MesaV3:
    def __init__(self, mesa: MesaV1):
        self.mesa = mesa
        self.opcoes: dict[str, Opcao] = {}
        # (participante, simbolo) -> contratos com sinal (+ comprado)
        self.posicoes: dict[tuple[str, str], float] = {}
        self.margem_reservada: dict[str, float] = {}
        self.cascata = CascataInadimplencia()
        self._premio_medio: dict[tuple[str, str], float] = {}

    # -- montagem ---------------------------------------------------------
    def registrar_opcao(self, opcao: Opcao) -> None:
        self.opcoes[opcao.simbolo] = opcao

    def abrir_contas_cascata(self, capital_casa: float) -> None:
        """Contas reais (simuladas) das camadas da cascata, para a
        conservação de caixa ser conferível transferência a transferência."""
        self.mesa.abrir_participante("casa_capital", capital_casa,
                                     tipo="casa")
        self.mesa.abrir_participante("fundo_garantia_v3", 0.0, tipo="fundo")
        self.cascata.capital_casa_reservado = capital_casa

    def contribuir_fundo(self, participante: str, valor: float) -> None:
        conta = self.mesa.clearing.contas[participante]
        if conta.caixa < valor:
            raise ValueError("sem caixa para contribuir ao fundo")
        conta.caixa -= valor
        self.mesa.clearing.contas["fundo_garantia_v3"].caixa += valor
        self.cascata.contribuir(participante, valor)
        self.mesa.trilha.registrar(
            self.mesa.passo, "contribuicao_fundo", participante, None,
            f"contribuição ao fundo de garantia: R$ {valor:,.2f}")

    def posicao_opcao(self, participante: str, simbolo: str) -> float:
        return self.posicoes.get((participante, simbolo), 0.0)

    def _grupo(self, participante: str) -> str:
        return self.mesa._grupo(participante)

    def _margem_exigida_posicao(self, participante: str, simbolo: str,
                                posicao_resultante: float, forward: float,
                                tempo_anos: float, volatilidade: float,
                                premio_por_unidade: float) -> float:
        if posicao_resultante >= 0:
            return 0.0  # comprado: risco limitado ao prêmio já pago
        opcao = self.opcoes[simbolo]
        return margem_lancador_stress(
            opcao, abs(posicao_resultante), forward, tempo_anos,
            volatilidade, premio_por_unidade)

    # -- negociação de opções ----------------------------------------------
    def negociar_opcao(self, comprador: str, vendedor: str, simbolo: str,
                       contratos: float, premio_por_unidade: float,
                       forward: float, tempo_anos: float,
                       volatilidade: float) -> ResultadoNegocioOpcao:
        opcao = self.opcoes[simbolo]
        if contratos <= 0 or premio_por_unidade < 0:
            return ResultadoNegocioOpcao(False, "contratos/prêmio inválidos")
        if self._grupo(comprador) == self._grupo(vendedor):
            self.mesa.vigilancia.registrar_wash_prevenido(
                self.mesa.passo, comprador,
                f"opção {simbolo}: comprador e vendedor do mesmo grupo "
                f"econômico — negócio prevenido")
            return ResultadoNegocioOpcao(
                False, "wash/self-trade prevenido (mesmo grupo econômico)")
        premio_total = premio_por_unidade * opcao.lote * contratos
        conta_comprador = self.mesa.clearing.contas[comprador]
        conta_vendedor = self.mesa.clearing.contas[vendedor]
        if conta_comprador.caixa < premio_total:
            return ResultadoNegocioOpcao(
                False, "comprador sem caixa para o prêmio (pago na entrada)")
        pos_comprador = self.posicao_opcao(comprador, simbolo) + contratos
        pos_vendedor = self.posicao_opcao(vendedor, simbolo) - contratos
        margem_vendedor = self._margem_exigida_posicao(
            vendedor, simbolo, pos_vendedor, forward, tempo_anos,
            volatilidade, premio_por_unidade)
        # Caixa do vendedor após receber o prêmio precisa cobrir a reserva
        # desta posição + reservas das outras opções dele.
        outras_reservas = self.margem_reservada.get(vendedor, 0.0)
        if conta_vendedor.caixa + premio_total < \
                margem_vendedor + outras_reservas:
            self.mesa.vigilancia.registrar_alerta(
                self.mesa.passo, "opcao_sem_margem_lancador", vendedor,
                f"lançamento de {contratos} {simbolo} rejeitado: margem de "
                f"stress R$ {margem_vendedor:,.2f} não cabe no caixa")
            return ResultadoNegocioOpcao(
                False, "lançador sem margem de stress suficiente",
                margem_lancador=margem_vendedor)
        conta_comprador.caixa -= premio_total
        conta_vendedor.caixa += premio_total
        self.posicoes[(comprador, simbolo)] = pos_comprador
        self.posicoes[(vendedor, simbolo)] = pos_vendedor
        self._premio_medio[(vendedor, simbolo)] = premio_por_unidade
        self.margem_reservada[vendedor] = outras_reservas + margem_vendedor
        self.mesa.trilha.registrar(
            self.mesa.passo, "opcao_negociada", comprador, None,
            f"compra {contratos} {simbolo} de {vendedor} a prêmio "
            f"R$ {premio_por_unidade:.4f}/un (total R$ {premio_total:,.2f}); "
            f"margem do lançador R$ {margem_vendedor:,.2f}",
            simbolo=simbolo, contratos=contratos,
            premio_total=premio_total, contraparte=vendedor)
        return ResultadoNegocioOpcao(True, "executado", premio_total,
                                     margem_vendedor)

    def preco_teorico(self, simbolo: str, forward: float, tempo_anos: float,
                      superficie: SuperficieVolatilidade,
                      perecibilidade: CondicoesPerecibilidade | None = None,
                      idade_lote_anos: float = 0.0) -> tuple[float, float]:
        """(prêmio teórico por unidade, vol usada). A vol vem da superfície
        declarada — hipótese ou negócios simulados, origem registrada."""
        opcao = self.opcoes[simbolo]
        vol = superficie.volatilidade(tempo_anos, opcao.strike, forward)
        preco = preco_opcao(opcao.tipo, forward, opcao.strike, tempo_anos,
                            vol, perecibilidade=perecibilidade,
                            idade_lote_anos=idade_lote_anos)
        return preco, vol

    def marcar_opcoes(self, forward: float, tempo_anos: float,
                      volatilidade: float) -> dict:
        """Marca posições, recalcula reserva do lançador e registra chamada
        de margem quando o caixa não cobre. Comprador nunca é chamado."""
        valores: dict[tuple[str, str], float] = {}
        reservas: dict[str, float] = {}
        for (participante, simbolo), posicao in self.posicoes.items():
            if posicao == 0:
                continue
            opcao = self.opcoes[simbolo]
            preco = preco_opcao(opcao.tipo, forward, opcao.strike,
                                tempo_anos, volatilidade)
            valores[(participante, simbolo)] = (
                posicao * opcao.lote * preco)
            if posicao < 0:
                premio = self._premio_medio.get((participante, simbolo), 0.0)
                reservas[participante] = reservas.get(participante, 0.0) + \
                    self._margem_exigida_posicao(
                        participante, simbolo, posicao, forward, tempo_anos,
                        volatilidade, premio)
        self.margem_reservada = reservas
        chamadas = []
        for participante, reserva in reservas.items():
            caixa = self.mesa.clearing.contas[participante].caixa
            if caixa < reserva:
                chamadas.append(participante)
                self.mesa.vigilancia.registrar_alerta(
                    self.mesa.passo, "chamada_margem_opcao", participante,
                    f"caixa R$ {caixa:,.2f} abaixo da margem de stress "
                    f"R$ {reserva:,.2f} das opções lançadas — chamada de "
                    f"margem registrada (alerta, não liquidação automática)")
                self.mesa.trilha.registrar(
                    self.mesa.passo, "chamada_margem", participante, None,
                    f"margem exigida R$ {reserva:,.2f}, caixa "
                    f"R$ {caixa:,.2f}")
        return {"valores": valores, "reservas": reservas,
                "chamadas_margem": chamadas}

    # -- vencimento ----------------------------------------------------------
    def liquidar_vencimento(self, simbolo: str,
                            referencias_periodo: list[float],
                            ultima_referencia_valida: float | None = None
                            ) -> ResultadoVencimento:
        opcao = self.opcoes[simbolo]
        validas = [r for r in referencias_periodo if r and r > 0]
        contingencia = False
        if len(validas) < opcao.min_observacoes:
            if ultima_referencia_valida and ultima_referencia_valida > 0:
                # Contingência escrita: completa a janela com a última
                # referência válida declarada. Fato registrado e alertado;
                # a média resultante é rotulada contingência, não observação.
                faltam = opcao.janela_media_dias - len(validas)
                validas = validas + [ultima_referencia_valida] * faltam
                contingencia = True
                self.mesa.vigilancia.registrar_alerta(
                    self.mesa.passo, "contingencia_referencia_opcao", "",
                    f"{simbolo}: só {len(referencias_periodo)} observações; "
                    f"janela completada com última referência válida "
                    f"R$ {ultima_referencia_valida:.2f} (contingência "
                    f"declarada, não observação)")
            else:
                self.mesa.vigilancia.registrar_alerta(
                    self.mesa.passo, "vencimento_adiado_sem_referencia", "",
                    f"{simbolo}: {len(validas)} observações válidas < mínimo "
                    f"{opcao.min_observacoes} e sem última válida declarada "
                    f"— liquidação ADIADA, não liquida contra dia fino")
                return ResultadoVencimento(
                    simbolo, False,
                    "adiado: referência insuficiente e sem contingência "
                    "declarada", observacoes_validas=len(validas))
        janela = validas[-opcao.janela_media_dias:]
        media = sum(janela) / len(janela)
        longs = {p: q for (p, s), q in self.posicoes.items()
                 if s == simbolo and q > 0}
        shorts = {p: -q for (p, s), q in self.posicoes.items()
                  if s == simbolo and q < 0}
        devido_total = sum(opcao.payoff(media, q) for q in longs.values())
        resultado = ResultadoVencimento(
            simbolo, True, "liquidado contra média do período",
            referencia_media=media, observacoes_validas=len(janela),
            contingencia=contingencia, payoff_total_devido=devido_total)
        if devido_total <= 0:
            self._encerrar_posicoes(simbolo)
            self.mesa.trilha.registrar(
                self.mesa.passo, "opcao_vencimento", "", None,
                f"{simbolo} venceu sem payoff (média R$ {media:.2f})")
            return resultado
        total_short = sum(shorts.values())
        coletado = 0.0
        for lancador, qtd in shorts.items():
            devido = devido_total * qtd / total_short if total_short else 0.0
            conta = self.mesa.clearing.contas[lancador]
            pago_do_caixa = min(max(conta.caixa, 0.0), devido)
            conta.caixa -= pago_do_caixa
            coletado += pago_do_caixa
            falta = devido - pago_do_caixa
            if falta > 1e-9:
                # Perda total do evento = devido; a primeira camada é o
                # caixa/margem do inadimplente já pago acima.
                cascata = self.cascata.absorver(
                    lancador, devido,
                    margem_disponivel_inadimplente=pago_do_caixa,
                    a_receber_vencedores=devido_total)
                resultado.cascatas.append(cascata)
                # Transferências reais das camadas para o bolo dos vencedores.
                fundo = self.mesa.clearing.contas.get("fundo_garantia_v3")
                casa = self.mesa.clearing.contas.get("casa_capital")
                if fundo is not None:
                    fundo.caixa -= (cascata.contribuicao_inadimplente
                                    + cascata.fundo_mutualizado)
                if casa is not None:
                    casa.caixa -= cascata.capital_casa
                coletado += (cascata.contribuicao_inadimplente
                             + cascata.capital_casa
                             + cascata.fundo_mutualizado)
                self.mesa.vigilancia.registrar_alerta(
                    self.mesa.passo, "cascata_inadimplencia", lancador,
                    f"{simbolo}: devido R$ {devido:,.2f} absorvido na ordem "
                    f"{cascata.ordem_aplicada}; ADL/haircut "
                    f"R$ {cascata.adl_haircut_vencedores:,.2f}, descoberta "
                    f"R$ {cascata.perda_descoberta:,.2f}")
                self.mesa.trilha.registrar(
                    self.mesa.passo, "cascata", lancador, None,
                    f"ordem {cascata.ordem_aplicada}; coberto "
                    f"R$ {cascata.coberto:,.2f} de R$ {devido:,.2f}")
        # Vencedores recebem o coletado, rateio proporcional (haircut se
        # a cascata não cobriu tudo — ADL registrado, nunca silencioso).
        pago_total = min(coletado, devido_total)
        for comprador, qtd in longs.items():
            devido = opcao.payoff(media, qtd)
            recebe = devido * pago_total / devido_total if devido_total else 0
            self.mesa.clearing.contas[comprador].caixa += recebe
        resultado.payoff_total_pago = pago_total
        resultado.haircut_vencedores = devido_total - pago_total
        self._encerrar_posicoes(simbolo)
        self.mesa.trilha.registrar(
            self.mesa.passo, "opcao_vencimento", "", None,
            f"{simbolo}: média R$ {media:.4f} ({len(janela)} obs"
            f"{', contingência' if contingencia else ''}); payoff devido "
            f"R$ {devido_total:,.2f}, pago R$ {pago_total:,.2f}, haircut "
            f"R$ {resultado.haircut_vencedores:,.2f}")
        return resultado

    def _encerrar_posicoes(self, simbolo: str) -> None:
        for chave in [c for c in self.posicoes if c[1] == simbolo]:
            participante = chave[0]
            del self.posicoes[chave]
            self._premio_medio.pop(chave, None)
            if not any(p == participante and q < 0
                       for (p, _), q in self.posicoes.items()):
                self.margem_reservada.pop(participante, None)

    # -- hedge dinâmico -------------------------------------------------------
    def delta_opcoes(self, participante: str, forward: float,
                     tempo_anos: float, volatilidade: float,
                     perecibilidade: CondicoesPerecibilidade | None = None,
                     idade_lote_anos: float = 0.0) -> float:
        """Delta total das opções em contratos equivalentes do subjacente."""
        total = 0.0
        for (p, simbolo), posicao in self.posicoes.items():
            if p != participante or posicao == 0:
                continue
            opcao = self.opcoes[simbolo]
            g = gregas_opcao(opcao.tipo, forward, opcao.strike, tempo_anos,
                             volatilidade, perecibilidade=perecibilidade,
                             idade_lote_anos=idade_lote_anos)
            total += posicao * g.delta
        return total

    def rebalancear_hedge(self, participante: str, forward: float,
                          tempo_anos: float, volatilidade: float,
                          perecibilidade: CondicoesPerecibilidade | None = None,
                          idade_lote_anos: float = 0.0) -> ResultadoHedge:
        """Ajusta a posição no subjacente (livro v1) para neutralizar o
        delta das opções, em contratos inteiros. Custo vs referência e
        delta residual são reportados — hedge não é perfeito."""
        delta = self.delta_opcoes(participante, forward, tempo_anos,
                                  volatilidade, perecibilidade,
                                  idade_lote_anos)
        conta = self.mesa.clearing.contas[participante]
        antes = conta.posicao
        alvo = -delta
        negociar = int(round(alvo - antes))
        preco_medio = None
        custo = 0.0
        executados = 0
        if negociar != 0:
            lado = Lado.COMPRA if negociar > 0 else Lado.VENDA
            resultado = self.mesa.enviar_ordem(
                participante, lado, TipoOrdem.MERCADO, abs(negociar))
            executados = sum(f.contratos for f in resultado.fills)
            if executados:
                preco_medio = (sum(f.contratos * f.preco
                                   for f in resultado.fills) / executados)
                lote = self.mesa.contrato.lote
                # Custo: pagar acima / vender abaixo da referência + taxas.
                sinal = 1 if negociar > 0 else -1
                custo = sinal * executados * lote * (preco_medio - forward)
                custo += (self.mesa.contrato.nocional(preco_medio, executados)
                          * self.mesa.clearing.taxa_pct)
            self.mesa.trilha.registrar(
                self.mesa.passo, "hedge_dinamico", participante,
                resultado.ordem.id,
                f"delta opções {delta:+.3f} contratos; alvo subjacente "
                f"{alvo:+.3f}; negociado {negociar:+d} (executado "
                f"{executados}) a {preco_medio}; custo vs referência "
                f"R$ {custo:,.2f}")
        depois = conta.posicao
        return ResultadoHedge(
            participante=participante, delta_opcoes_contratos=delta,
            posicao_subjacente_antes=antes,
            posicao_subjacente_depois=depois,
            contratos_negociados=executados if negociar >= 0 else -executados,
            preco_medio_execucao=preco_medio, custo_vs_referencia=custo,
            delta_residual_contratos=delta + depois)

    # -- swap e barter ---------------------------------------------------------
    def liquidar_swap(self, recebedor_fixo: str, pagador_fixo: str,
                      swap: SwapPreco, referencia_media: float,
                      contratos: float) -> float:
        """Liquida swap fixo × média entre contas. Retorna valor ao
        recebedor do fixo (negativo = ele paga). Pagador sem caixa:
        rejeita e alerta, não cria caixa do nada."""
        valor = swap.liquidacao(referencia_media, contratos)
        quem_paga = pagador_fixo if valor >= 0 else recebedor_fixo
        quem_recebe = recebedor_fixo if valor >= 0 else pagador_fixo
        if self.mesa.clearing.contas[quem_paga].caixa < abs(valor):
            self.mesa.vigilancia.registrar_alerta(
                self.mesa.passo, "swap_sem_caixa", quem_paga,
                f"swap {swap.simbolo}: liquidação R$ {abs(valor):,.2f} "
                f"rejeitada, pagador sem caixa (simulação)")
            raise ValueError("pagador do swap sem caixa para liquidar")
        self.mesa.clearing.contas[quem_paga].caixa -= abs(valor)
        self.mesa.clearing.contas[quem_recebe].caixa += abs(valor)
        self.mesa.trilha.registrar(
            self.mesa.passo, "swap_liquidacao", recebedor_fixo, None,
            f"swap {swap.simbolo}: fixo R$ {swap.preco_fixo:.2f} × média "
            f"R$ {referencia_media:.2f}; valor ao recebedor do fixo "
            f"R$ {valor:,.2f} (contraparte {pagador_fixo})")
        return valor

    def liquidar_barter(self, beneficiario_trava: str, contraparte: str,
                        barter: BarterRazao, preco_insumo: float,
                        preco_produto: float) -> float:
        """Liquida barter em dinheiro simulado. Retorna valor a quem travou
        a razão (negativo = ele paga a diferença)."""
        valor = barter.liquidacao(preco_insumo, preco_produto)
        quem_paga = contraparte if valor >= 0 else beneficiario_trava
        quem_recebe = beneficiario_trava if valor >= 0 else contraparte
        if self.mesa.clearing.contas[quem_paga].caixa < abs(valor):
            self.mesa.vigilancia.registrar_alerta(
                self.mesa.passo, "barter_sem_caixa", quem_paga,
                f"barter {barter.simbolo}: liquidação R$ {abs(valor):,.2f} "
                f"rejeitada, pagador sem caixa (simulação)")
            raise ValueError("pagador do barter sem caixa para liquidar")
        self.mesa.clearing.contas[quem_paga].caixa -= abs(valor)
        self.mesa.clearing.contas[quem_recebe].caixa += abs(valor)
        razao = BarterRazao.razao_mercado(preco_insumo, preco_produto)
        self.mesa.trilha.registrar(
            self.mesa.passo, "barter_liquidacao", beneficiario_trava, None,
            f"barter {barter.simbolo}: razão travada "
            f"{barter.razao_travada:.2f} × mercado {razao:.2f} "
            f"({barter.produto} por {barter.insumo}); valor a quem travou "
            f"R$ {valor:,.2f} (contraparte {contraparte})")
        return valor
