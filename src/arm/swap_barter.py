"""Swap de preço e barter (razão de troca) do ARM v3 — SIMULAÇÃO.

- Swap: uma ponta paga preço fixo, outra paga a referência média do
  período; liquidação financeira pela diferença. É hedge sem prêmio
  inicial e SEM assimetria: se a referência subir, quem travou o fixo
  paga a diferença. Não é proteção gratuita nem garantia.
- Barter: razão de troca produto × insumo (ex.: sacas de soja por
  tonelada de KCl), na linha do AKIN Barter Index. Travar a razão é
  travar quantas sacas o insumo custa. A simulação liquida em dinheiro
  a diferença da razão; operação real de barter exige prazo, custo
  financeiro, crédito, qualidade e logística — fora daqui, declarados.
  Valores de cenário são ilustrativos.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class SwapPreco:
    """Swap fixo × referência média, liquidação financeira (simulação)."""
    simbolo: str
    subjacente: str
    preco_fixo: float          # R$/unidade travado
    lote: float = 100.0
    janela_media_dias: int = 20
    min_observacoes: int = 10

    def __post_init__(self):
        if self.preco_fixo <= 0 or self.lote <= 0:
            raise ValueError("preço fixo e lote positivos")
        if not (0 < self.min_observacoes <= self.janela_media_dias):
            raise ValueError("janela/mínimo de observações inválidos")

    def liquidacao(self, referencia_media: float,
                   contratos: float) -> float:
        """Valor para quem RECEBE fixo e PAGA referência (produtor que
        travou preço de venda): positivo = recebe; negativo = paga."""
        return (self.preco_fixo - referencia_media) * self.lote * contratos


@dataclass(frozen=True)
class BarterRazao:
    """Razão de troca produto × insumo travada (simulação ilustrativa).

    Ex.: KCl a R$ 3.000/t e soja a R$ 120/saca → razão 25 sacas/t.
    Quem trava a razão em 25 e vê o mercado ir a 40 recebe, em dinheiro
    simulado, o equivalente às 15 sacas de diferença por tonelada —
    antes de prazo, crédito, qualidade e logística, que a operação
    real cobraria e esta simulação NÃO cobra (limite declarado)."""
    simbolo: str
    produto: str               # ex.: "soja (saca 60 kg)"
    insumo: str                # ex.: "KCl (tonelada)"
    razao_travada: float       # unidades de produto por unidade de insumo
    toneladas: float = 1.0     # quantidade de insumo do contrato

    def __post_init__(self):
        if self.razao_travada <= 0 or self.toneladas <= 0:
            raise ValueError("razão travada e quantidade positivas")

    @staticmethod
    def razao_mercado(preco_insumo: float, preco_produto: float) -> float:
        if preco_insumo <= 0 or preco_produto <= 0:
            raise ValueError("preços precisam ser positivos")
        return preco_insumo / preco_produto

    def liquidacao(self, preco_insumo: float,
                   preco_produto: float) -> float:
        """Valor para quem TRAVOU a razão (comprador do insumo pagando em
        produto): positivo = a trava protegeu; negativo = mercado ficou
        mais barato que a trava e ele paga a diferença simulada."""
        razao = self.razao_mercado(preco_insumo, preco_produto)
        return ((razao - self.razao_travada) * preco_produto
                * self.toneladas)
