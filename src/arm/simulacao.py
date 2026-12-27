"""Motor de simulação da mesa ARM v0.

Determinístico com semente fixa. Fluxo de varejo simulado negocia contra
a melhor cotação entre bots da casa e AMM; o RLP pode melhorar o preço
do varejo. A cada passo: marcação a mercado pela referência do Índice
(simulada), funding do perpétuo, checagem de limites dos bots e
liquidação de quem furou a margem. Tudo rotulado SIMULAÇÃO; nenhum
número aqui é resultado esperado de operação real.
"""
import random
from dataclasses import dataclass, field

from .amm import AMM
from .bots import BotMarketMaker, RetailLiquidityProvider
from .clearing import Clearing
from .contrato import Contrato, TipoContrato
from .risco import LimitesRisco


@dataclass
class ResultadoCenario:
    nome: str
    passos: int
    negocios: int = 0
    volume_contratos: float = 0.0
    volume_rlp: float = 0.0
    spread_medio_bps: float = 0.0
    liquidacoes: int = 0
    pausas_circuit_breaker: int = 0
    bots_desligados: list[str] = field(default_factory=list)
    referencia_inicial: float = 0.0
    referencia_final: float = 0.0
    pnl_por_tipo: dict[str, float] = field(default_factory=dict)
    fundo_garantia: float = 0.0
    caixa_total_final: float = 0.0
    caixa_total_inicial: float = 0.0
    inventario_casa_final: float = 0.0


class MesaSimulada:
    def __init__(self, contrato: Contrato, semente: int = 42):
        self.contrato = contrato
        self.clearing = Clearing(contrato)
        self.amm = AMM()
        self.rlp = RetailLiquidityProvider()
        self.risco = LimitesRisco()
        self.bots: list[BotMarketMaker] = []
        self.rng = random.Random(semente)
        self._spread_acumulado = 0.0
        self._cotacoes = 0

    # -- montagem ---------------------------------------------------------
    def adicionar_bot(self, bot: BotMarketMaker, capital: float) -> None:
        bot.capital_inicial = capital
        self.bots.append(bot)
        self.clearing.abrir_conta(bot.nome, capital, tipo="bot_casa")

    def montar_padrao(self, n_varejo: int = 12, capital_varejo: float = 30_000.0,
                      capital_bot: float = 250_000.0) -> None:
        self.clearing.abrir_conta("amm", 500_000.0, tipo="amm")
        self.clearing.conta_liquidacao = "amm"
        self.clearing.abrir_conta("rlp", 200_000.0, tipo="rlp")
        self.adicionar_bot(BotMarketMaker("bot_alfa", spread_bps=60, tamanho=6,
                                          limite_inventario=70), capital_bot)
        self.adicionar_bot(BotMarketMaker("bot_beta", spread_bps=90, tamanho=10,
                                          limite_inventario=100), capital_bot)
        self.adicionar_bot(BotMarketMaker("bot_gama", spread_bps=140, tamanho=4,
                                          limite_inventario=40,
                                          limite_perda=8_000.0), capital_bot)
        for i in range(n_varejo):
            self.clearing.abrir_conta(f"varejo_{i:02d}", capital_varejo, tipo="varejo")

    # -- cotação e execução -------------------------------------------------
    def _melhor_cotacao(self, referencia: float):
        """Melhor bid/ask entre bots ativos e AMM, com o dono de cada lado."""
        contas = self.clearing.contas
        candidatos_bid, candidatos_ask = [], []
        bid, ask = self.amm.cotacao(referencia, contas["amm"].posicao)
        candidatos_bid.append((bid, "amm"))
        candidatos_ask.append((ask, "amm"))
        for bot in self.bots:
            cot = bot.cotacao(referencia, contas[bot.nome].posicao)
            if cot:
                candidatos_bid.append((cot[0], bot.nome))
                candidatos_ask.append((cot[1], bot.nome))
        melhor_bid = max(candidatos_bid)
        melhor_ask = min(candidatos_ask)
        self._spread_acumulado += (melhor_ask[0] / melhor_bid[0] - 1) * 10_000
        self._cotacoes += 1
        return melhor_bid, melhor_ask

    def _contraparte_aceita(self, nome: str, lado_varejo: str,
                            contratos: float) -> bool:
        inventario = self.clearing.contas[nome].posicao
        if nome == "amm":
            return self.amm.aceita(lado_varejo, contratos, inventario)
        bot = next(b for b in self.bots if b.nome == nome)
        return bot.aceita(lado_varejo, contratos, inventario)

    def executar_ordem_varejo(self, varejo: str, lado: str, contratos: float,
                              referencia: float) -> dict | None:
        conta = self.clearing.contas[varejo]
        permitido, _ = self.risco.ordem_permitida(contratos, conta.posicao, lado)
        if not permitido:
            return None
        sinal = contratos if lado == "compra" else -contratos
        (bid, dono_bid), (ask, dono_ask) = self._melhor_cotacao(referencia)
        # RLP primeiro: melhoria de preço para o varejo, dentro do limite dele.
        if self.rng.random() < 0.6 and self.rlp.aceita(
                lado, contratos, self.clearing.contas["rlp"].posicao):
            preco = self.rlp.preco_para_varejo(lado, bid, ask)
            contraparte, via = "rlp", "rlp"
        else:
            contraparte = dono_ask if lado == "compra" else dono_bid
            if not self._contraparte_aceita(contraparte, lado, contratos):
                return None
            if contraparte == "amm":
                preco = self.amm.preco_execucao(
                    lado, contratos, referencia,
                    self.clearing.contas["amm"].posicao)
            else:
                preco = ask if lado == "compra" else bid
            via = contraparte
        if not self.clearing.pode_abrir(varejo, sinal, preco):
            return None
        if not self.clearing.pode_abrir(contraparte, -sinal, preco):
            return None
        if lado == "compra":
            self.clearing.negociar(varejo, contraparte, contratos, preco)
        else:
            self.clearing.negociar(contraparte, varejo, contratos, preco)
        return {"preco": preco, "contraparte": contraparte, "via": via,
                "contratos": contratos, "lado": lado}

    # -- passo do dia -------------------------------------------------------
    def passo(self, referencia: float, referencia_anterior: float,
              n_ordens: int, vies_compra: float = 0.5,
              tamanho_max: float = 3.0) -> dict:
        if self.risco.verificar_salto(referencia_anterior, referencia):
            # Pausa neste passo; marcação e liquidação continuam valendo.
            self.clearing.marcar_a_mercado(referencia)
            eventos = self.clearing.liquidar_quem_furou(referencia)
            self.risco.retomar()
            return {"negocios": 0, "volume": 0.0, "volume_rlp": 0.0,
                    "pausa": True, "liquidacoes": len(eventos)}
        varejos = [n for n, c in self.clearing.contas.items() if c.tipo == "varejo"]
        negocios = volume = volume_rlp = 0.0
        for _ in range(n_ordens):
            varejo = self.rng.choice(varejos)
            lado = "compra" if self.rng.random() < vies_compra else "venda"
            contratos = float(self.rng.randint(1, int(tamanho_max)))
            resultado = self.executar_ordem_varejo(varejo, lado, contratos, referencia)
            if resultado:
                negocios += 1
                volume += contratos
                if resultado["via"] == "rlp":
                    volume_rlp += contratos
        self.clearing.marcar_a_mercado(referencia)
        if self.contrato.tipo is TipoContrato.PERPETUO:
            # Marca simulada = referência; funding só morde se houver desvio.
            self.clearing.aplicar_funding(referencia, referencia)
        for bot in self.bots:
            conta = self.clearing.contas[bot.nome]
            bot.verificar_limites(conta.posicao, conta.caixa - bot.capital_inicial)
        eventos = self.clearing.liquidar_quem_furou(referencia)
        return {"negocios": int(negocios), "volume": volume,
                "volume_rlp": volume_rlp, "pausa": False,
                "liquidacoes": len(eventos)}

    def rodar(self, nome: str, referencias: list[float], n_ordens: int = 25,
              vies_compra: float = 0.5, tamanho_max: float = 3.0) -> ResultadoCenario:
        caixa_inicial = self.clearing.caixa_total()
        capital_inicial = {n: c.caixa for n, c in self.clearing.contas.items()}
        resultado = ResultadoCenario(
            nome=nome, passos=len(referencias),
            referencia_inicial=referencias[0], referencia_final=referencias[-1],
            caixa_total_inicial=caixa_inicial)
        anterior = referencias[0]
        for referencia in referencias:
            passo = self.passo(referencia, anterior, n_ordens, vies_compra, tamanho_max)
            resultado.negocios += passo["negocios"]
            resultado.volume_contratos += passo["volume"]
            resultado.volume_rlp += passo["volume_rlp"]
            resultado.liquidacoes += passo["liquidacoes"]
            resultado.pausas_circuit_breaker += 1 if passo["pausa"] else 0
            anterior = referencia
        if self._cotacoes:
            resultado.spread_medio_bps = self._spread_acumulado / self._cotacoes
        marca = referencias[-1]
        for nome_conta, conta in self.clearing.contas.items():
            pnl = conta.patrimonio(marca, self.contrato.lote) - capital_inicial[nome_conta]
            resultado.pnl_por_tipo[conta.tipo] = \
                resultado.pnl_por_tipo.get(conta.tipo, 0.0) + pnl
        resultado.bots_desligados = [f"{b.nome} ({b.motivo_desligamento})"
                                     for b in self.bots if not b.ativo]
        resultado.fundo_garantia = self.clearing.fundo_garantia
        resultado.caixa_total_final = self.clearing.caixa_total()
        resultado.inventario_casa_final = sum(
            c.posicao for c in self.clearing.contas.values()
            if c.tipo in ("bot_casa", "amm", "rlp"))
        return resultado


def contrato_acai() -> Contrato:
    return Contrato(simbolo="ACAI-PERP", produto="acai", praca="belem-pa",
                    elo="produtor", tipo=TipoContrato.PERPETUO,
                    tick=0.01, lote=100.0)


def cenarios() -> list[ResultadoCenario]:
    """Os três cenários determinísticos da v0. Valores ilustrativos."""
    resultados = []

    # (a) Dia normal: referência estável, fluxo equilibrado.
    mesa = MesaSimulada(contrato_acai(), semente=42)
    mesa.montar_padrao()
    refs = [18.00 + 0.05 * ((i % 5) - 2) for i in range(20)]
    resultados.append(mesa.rodar("a) dia normal (açaí, referência estável)", refs))

    # (b) Choque do físico: chuva quebra oferta, referência salta.
    mesa = MesaSimulada(contrato_acai(), semente=7)
    mesa.montar_padrao(capital_varejo=15_000.0)
    # Varejo alavancado vendido antes do choque (posição semeada direto no
    # clearing, contra o AMM), para o estresse de margem/liquidação aparecer.
    for i in range(3):
        mesa.clearing.negociar("amm", f"varejo_{i:02d}", 20.0, 18.00)
    refs = [18.00, 18.40, 19.20, 21.50, 24.80, 24.20, 23.60, 23.90, 24.10, 24.00]
    resultados.append(mesa.rodar(
        "b) choque do físico (chuva, referência +33%)", refs,
        n_ordens=30, vies_compra=0.75))

    # (c) Estresse de liquidez: fluxo só comprador aperta inventário dos bots.
    mesa = MesaSimulada(contrato_acai(), semente=99)
    mesa.montar_padrao()
    for bot in mesa.bots:
        bot.limite_inventario = 25.0
        bot.limite_perda = 3_000.0
    mesa.amm.limite_inventario = 60.0
    mesa.rlp.limite_inventario = 30.0
    refs = [18.00 + 0.15 * i for i in range(15)]
    resultados.append(mesa.rodar(
        "c) estresse de liquidez (fluxo só comprador)", refs,
        n_ordens=60, vies_compra=0.95, tamanho_max=3.0))
    return resultados
