"""Automated Market Maker simulado.

O AMM cota ao redor da referência do Índice, com spread e skew de
inventário: quanto mais comprado ele já está, mais barato vende e mais
caro compra (e vice-versa), empurrando o inventário de volta ao centro.
Execução tem impacto de preço proporcional ao tamanho/depth.
O AMM é uma conta no clearing como qualquer participante: não cria
dinheiro, só assume a posição contrária com o capital depositado.
"""
from dataclasses import dataclass


@dataclass
class AMM:
    nome: str = "amm"
    spread_bps: float = 80.0        # spread total alvo, em bps
    profundidade: float = 50.0      # contratos para impacto de ~1 spread
    limite_inventario: float = 200.0  # contratos, absoluto
    skew_max_bps: float = 150.0

    def _skew(self, inventario: float) -> float:
        fracao = max(-1.0, min(1.0, inventario / self.limite_inventario))
        return fracao * self.skew_max_bps / 10_000.0

    def cotacao(self, referencia: float, inventario: float) -> tuple[float, float]:
        """(bid, ask) ao redor da referência, deslocados pelo inventário."""
        meio_spread = self.spread_bps / 2 / 10_000.0
        centro = referencia * (1 - self._skew(inventario))
        return centro * (1 - meio_spread), centro * (1 + meio_spread)

    def preco_execucao(self, lado: str, contratos: float, referencia: float,
                       inventario: float) -> float:
        """Preço médio para o participante comprar ('compra') ou vender ('venda').

        Impacto linear simplificado: metade do caminho do impacto total.
        """
        bid, ask = self.cotacao(referencia, inventario)
        impacto = (contratos / self.profundidade) * (self.spread_bps / 10_000.0)
        if lado == "compra":
            return ask * (1 + impacto / 2)
        if lado == "venda":
            return bid * (1 - impacto / 2)
        raise ValueError("lado precisa ser 'compra' ou 'venda'")

    def aceita(self, lado: str, contratos: float, inventario: float) -> bool:
        """O AMM assume o lado contrário; respeita o limite de inventário."""
        novo = inventario - contratos if lado == "compra" else inventario + contratos
        return abs(novo) <= self.limite_inventario
