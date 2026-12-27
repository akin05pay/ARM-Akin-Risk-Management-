"""Cascata de inadimplência (default waterfall) do ARM v3 — SIMULAÇÃO.

Ordem de absorção escrita e testada [Proposta], do recurso do próprio
inadimplente ao último recurso:
1. margem/caixa do inadimplente;
2. contribuição do inadimplente ao fundo de garantia;
3. capital da casa reservado (skin-in-the-game) — a casa perde antes
   de mutualizar;
4. fundo de garantia mutualizado dos demais participantes;
5. ADL / haircut dos vencedores — ÚLTIMO recurso, sempre registrado:
   quem tinha a receber recebe menos, proporcionalmente. Nunca é
   silencioso e nunca vira "caixa negativo escondido".

Se nem a cascata inteira cobre, o resto é perda descoberta EXPLÍCITA
no resultado — a simulação mostra o buraco em vez de maquiá-lo.
"""
from dataclasses import dataclass, field


@dataclass
class ResultadoCascata:
    perda_total: float
    margem_inadimplente: float = 0.0
    contribuicao_inadimplente: float = 0.0
    capital_casa: float = 0.0
    fundo_mutualizado: float = 0.0
    adl_haircut_vencedores: float = 0.0
    perda_descoberta: float = 0.0
    ordem_aplicada: list[str] = field(default_factory=list)

    @property
    def coberto(self) -> float:
        return (self.margem_inadimplente + self.contribuicao_inadimplente
                + self.capital_casa + self.fundo_mutualizado
                + self.adl_haircut_vencedores)


@dataclass
class CascataInadimplencia:
    """Saldos simulados das camadas. ADL é capacidade máxima de haircut
    sobre valores a receber dos vencedores no evento (declarada)."""
    contribuicoes: dict[str, float] = field(default_factory=dict)
    capital_casa_reservado: float = 0.0
    adl_habilitado: bool = True

    def contribuir(self, participante: str, valor: float) -> None:
        if valor <= 0:
            raise ValueError("contribuição precisa ser positiva")
        self.contribuicoes[participante] = (
            self.contribuicoes.get(participante, 0.0) + valor)

    @property
    def fundo_total(self) -> float:
        return sum(self.contribuicoes.values())

    def absorver(self, inadimplente: str, perda: float,
                 margem_disponivel_inadimplente: float,
                 a_receber_vencedores: float = 0.0) -> ResultadoCascata:
        """Absorve `perda` na ordem escrita, debitando as camadas.
        `margem_disponivel_inadimplente` é o caixa/margem dele já
        apurado pelo clearing (a cascata não inventa saldo)."""
        if perda < 0 or margem_disponivel_inadimplente < 0 \
                or a_receber_vencedores < 0:
            raise ValueError("valores da cascata não podem ser negativos")
        resultado = ResultadoCascata(perda_total=perda)
        restante = perda

        def consumir(camada: str, disponivel: float) -> float:
            nonlocal restante
            uso = min(restante, max(disponivel, 0.0))
            if uso > 0:
                resultado.ordem_aplicada.append(camada)
                restante -= uso
            return uso

        resultado.margem_inadimplente = consumir(
            "margem_inadimplente", margem_disponivel_inadimplente)
        contribuicao = self.contribuicoes.get(inadimplente, 0.0)
        resultado.contribuicao_inadimplente = consumir(
            "contribuicao_inadimplente", contribuicao)
        self.contribuicoes[inadimplente] = (
            contribuicao - resultado.contribuicao_inadimplente)
        resultado.capital_casa = consumir(
            "capital_casa", self.capital_casa_reservado)
        self.capital_casa_reservado -= resultado.capital_casa
        # Mutualizado: contribuições dos DEMAIS, rateio proporcional.
        demais = {p: v for p, v in self.contribuicoes.items()
                  if p != inadimplente and v > 0}
        total_demais = sum(demais.values())
        resultado.fundo_mutualizado = consumir(
            "fundo_mutualizado", total_demais)
        if resultado.fundo_mutualizado > 0 and total_demais > 0:
            for participante, saldo in demais.items():
                self.contribuicoes[participante] = saldo - (
                    resultado.fundo_mutualizado * saldo / total_demais)
        if self.adl_habilitado:
            resultado.adl_haircut_vencedores = consumir(
                "adl_haircut_vencedores", a_receber_vencedores)
        resultado.perda_descoberta = restante
        return resultado
