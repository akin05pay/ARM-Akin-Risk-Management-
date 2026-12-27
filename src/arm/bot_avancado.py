"""Market making avançado do ARM v2: bot tipo Avellaneda-Stoikov (simulação).

O bot da v0 cota com skew fixo em bps. O bot avançado deriva a cotação
de um problema de controle: maximizar utilidade com aversão a risco
gamma, inventário q, volatilidade sigma do preço (R$/√passo) e tempo
restante tau até o fim da sessão:

  preço de reserva  r = s − q · gamma · sigma² · tau
  spread total      δ = gamma · sigma² · tau + (2/gamma) · ln(1 + gamma/k)

onde s é a referência e k mede a intensidade de chegada de fluxo
sensível a preço (quanto maior k, mais o fluxo foge de preço ruim e
mais apertado o spread ótimo). Comprado demais (q > 0), o centro cai
para vender e parar de comprar; volatilidade alta ou sessão longa
alargam o spread; perto do fim (tau → 0), o centro volta à referência
para zerar inventário.

Parâmetros são fixados ANTES do cenário de competição (fora da amostra):
o bot só substitui o da v0 se vencer fora da amostra sem aumentar a
cauda — critério do roadmap, não promessa deste módulo.
"""
import math
from dataclasses import dataclass


@dataclass
class BotAvellanedaStoikov:
    nome: str = "bot_as"
    gamma: float = 0.5          # aversão a risco (1/R$)
    k: float = 20.0               # sensibilidade do fluxo a preço (1/R$)
    tamanho: float = 6.0         # contratos por cotação
    limite_inventario: float = 70.0
    limite_perda: float = 20_000.0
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

    def preco_reserva(self, referencia: float, inventario: float,
                      volatilidade: float, tempo_restante: float) -> float:
        return (referencia
                - inventario * self.gamma * volatilidade ** 2 * tempo_restante)

    def spread_otimo(self, volatilidade: float,
                     tempo_restante: float) -> float:
        """Spread total em R$ (não bps): cresce com sigma, tau e gamma."""
        return (self.gamma * volatilidade ** 2 * tempo_restante
                + (2.0 / self.gamma) * math.log(1.0 + self.gamma / self.k))

    def cotacao(self, referencia: float, inventario: float,
                volatilidade: float = 0.10,
                tempo_restante: float = 1.0) -> tuple[float, float] | None:
        if not self.ativo:
            return None
        if abs(inventario) >= self.limite_inventario:
            # No limite, só cota o lado que reduz inventário.
            centro = self.preco_reserva(referencia, inventario,
                                        volatilidade, tempo_restante)
            meio = self.spread_otimo(volatilidade, tempo_restante) / 2
            if inventario > 0:
                return None, centro + meio  # type: ignore[return-value]
            return centro - meio, None  # type: ignore[return-value]
        centro = self.preco_reserva(referencia, inventario,
                                    volatilidade, tempo_restante)
        meio = self.spread_otimo(volatilidade, tempo_restante) / 2
        bid, ask = centro - meio, centro + meio
        if bid <= 0:
            return None
        return bid, ask

    def aceita(self, lado_participante: str, contratos: float,
               inventario: float) -> bool:
        if not self.ativo or contratos > self.tamanho:
            return False
        novo = inventario - contratos if lado_participante == "compra" \
            else inventario + contratos
        return abs(novo) <= self.limite_inventario
