"""Especificação de contratos do ARM (simulação).

Nenhum contrato aqui é oferta, token ou instrumento negociável de verdade.
É a especificação mínima para testar, em simulação, como um derivativo
liquidado contra a referência do Índice AKIN se comportaria.
"""
from dataclasses import dataclass
from enum import Enum


class TipoContrato(Enum):
    PERPETUO = "perpetuo"
    FUTURO = "futuro"


@dataclass(frozen=True)
class Contrato:
    simbolo: str
    produto: str            # slug do cadastro-mestre do Índice (ex.: "acai")
    praca: str              # praça/célula de referência
    elo: str                # elo da cadeia: produtor, atravessador, ceasa, industria, varejo
    tipo: TipoContrato
    tick: float = 0.01      # variação mínima de preço (R$/unidade canônica)
    lote: float = 100.0     # unidades canônicas por contrato (ex.: 100 kg)
    margem_inicial_pct: float = 0.20
    margem_manutencao_pct: float = 0.12
    funding_cap_pct: float = 0.005   # teto do funding por período (perpétuo)
    vencimento: str | None = None    # futuro: data de liquidação; perpétuo: None

    def __post_init__(self):
        if self.tick <= 0 or self.lote <= 0:
            raise ValueError("tick e lote precisam ser positivos")
        if not (0 < self.margem_manutencao_pct < self.margem_inicial_pct < 1):
            raise ValueError("margens inválidas: manutenção < inicial < 100%")
        if self.tipo is TipoContrato.FUTURO and not self.vencimento:
            raise ValueError("futuro precisa de vencimento")
        if self.tipo is TipoContrato.PERPETUO and self.vencimento:
            raise ValueError("perpétuo não tem vencimento")

    def arredondar_tick(self, preco: float) -> float:
        return round(round(preco / self.tick) * self.tick, 10)

    def nocional(self, preco: float, contratos: float) -> float:
        return abs(contratos) * self.lote * preco

    def margem_inicial(self, preco: float, contratos: float) -> float:
        return self.nocional(preco, contratos) * self.margem_inicial_pct

    def margem_manutencao(self, preco: float, contratos: float) -> float:
        return self.nocional(preco, contratos) * self.margem_manutencao_pct
