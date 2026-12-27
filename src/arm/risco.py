"""Risco da mesa simulada: limites, circuit breaker e kill switch global."""
from dataclasses import dataclass, field


@dataclass
class LimitesRisco:
    max_contratos_por_ordem: float = 20.0
    max_posicao_participante: float = 100.0
    max_exposicao_casa: float = 400.0     # bots + AMM + RLP, absoluto líquido
    circuit_breaker_pct: float = 0.15     # salto da referência num passo
    pausado: bool = False
    motivo_pausa: str | None = None
    historico_pausas: list[str] = field(default_factory=list)

    def verificar_salto(self, referencia_anterior: float,
                        referencia_nova: float) -> bool:
        """True se o salto disparou o circuit breaker (mesa pausa 1 passo)."""
        if referencia_anterior <= 0:
            return False
        salto = abs(referencia_nova / referencia_anterior - 1)
        if salto >= self.circuit_breaker_pct:
            self.pausado = True
            self.motivo_pausa = f"salto de referência de {salto:.1%}"
            self.historico_pausas.append(self.motivo_pausa)
            return True
        return False

    def retomar(self) -> None:
        self.pausado = False
        self.motivo_pausa = None

    def ordem_permitida(self, contratos: float, posicao_atual: float,
                        lado: str) -> tuple[bool, str]:
        if self.pausado:
            return False, f"mesa pausada: {self.motivo_pausa}"
        if contratos <= 0 or contratos > self.max_contratos_por_ordem:
            return False, "tamanho de ordem fora do limite"
        nova = posicao_atual + contratos if lado == "compra" \
            else posicao_atual - contratos
        if abs(nova) > self.max_posicao_participante:
            return False, "posição acima do limite do participante"
        return True, "ok"
