"""Bots de market making da casa (simulação) e Retail Liquidity Provider.

Bots da casa são identificados como tal (tipo 'bot_casa' no clearing):
liquidez própria nunca se passa por demanda orgânica. Cada bot tem
capital depositado, limite de inventário, limite de perda e kill switch.
Comportamentos variados (spread/tamanho/skew diferentes) simulam a
“curva saudável” que o Léo descreveu, sem fingir volume de terceiros:
bot não negocia com bot nesta v0.
"""
from dataclasses import dataclass


@dataclass
class BotMarketMaker:
    nome: str
    spread_bps: float
    tamanho: float = 5.0                 # contratos por cotação
    limite_inventario: float = 60.0      # contratos, absoluto
    limite_perda: float = 20_000.0       # R$ simulados; atingiu, desliga
    skew_max_bps: float = 100.0
    ativo: bool = True
    capital_inicial: float = 0.0
    motivo_desligamento: str | None = None

    def kill_switch(self, motivo: str = "manual") -> None:
        self.ativo = False
        self.motivo_desligamento = motivo

    def verificar_limites(self, inventario: float, pnl_total: float) -> bool:
        if not self.ativo:
            return False
        if pnl_total <= -self.limite_perda:
            self.kill_switch("limite de perda")
            return False
        return True

    def cotacao(self, referencia: float, inventario: float) -> tuple[float, float] | None:
        if not self.ativo:
            return None
        fracao = max(-1.0, min(1.0, inventario / self.limite_inventario))
        centro = referencia * (1 - fracao * self.skew_max_bps / 10_000.0)
        meio = self.spread_bps / 2 / 10_000.0
        # Alarga o spread conforme o inventário aperta contra o limite.
        alargamento = 1 + 2 * abs(fracao) ** 2
        return centro * (1 - meio * alargamento), centro * (1 + meio * alargamento)

    def aceita(self, lado_participante: str, contratos: float,
               inventario: float) -> bool:
        if not self.ativo or contratos > self.tamanho:
            return False
        novo = inventario - contratos if lado_participante == "compra" \
            else inventario + contratos
        return abs(novo) <= self.limite_inventario


@dataclass
class RetailLiquidityProvider:
    """RLP: atende fluxo de varejo com melhoria de preço sobre a melhor cotação.

    Separado dos bots da casa: conta própria, limite próprio, e só entra
    para ordem de varejo até o tamanho máximo. Melhoria nunca piora o
    preço do varejo; sem inventário/margem, simplesmente não cota.
    """
    nome: str = "rlp"
    melhoria_bps: float = 15.0
    tamanho_max: float = 3.0
    limite_inventario: float = 80.0
    ativo: bool = True

    def preco_para_varejo(self, lado: str, melhor_bid: float,
                          melhor_ask: float) -> float:
        melhoria = self.melhoria_bps / 10_000.0
        if lado == "compra":
            return melhor_ask * (1 - melhoria)
        if lado == "venda":
            return melhor_bid * (1 + melhoria)
        raise ValueError("lado precisa ser 'compra' ou 'venda'")

    def aceita(self, lado: str, contratos: float, inventario: float) -> bool:
        if not self.ativo or contratos > self.tamanho_max:
            return False
        novo = inventario - contratos if lado == "compra" else inventario + contratos
        return abs(novo) <= self.limite_inventario
