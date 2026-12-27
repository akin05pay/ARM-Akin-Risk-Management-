"""Execução fatiada TWAP/VWAP/POV e iceberg do ARM v3 — SIMULAÇÃO.
Pendência explícita da v2, integrada ao livro da v1.

Regras [Proposta]:
- TWAP: fatias iguais por passo (resto na última), ordem filha limitada
  ou a mercado conforme configuração; não executado não some: acumula
  para o passo seguinte até o fim do horizonte, e o resíduo final é
  reportado, nunca escondido.
- VWAP: fatias proporcionais ao perfil de volume esperado declarado
  (perfil é hipótese do participante; sem perfil, não há VWAP).
- POV (participation of volume): fatia = % do volume OBSERVADO no
  passo anterior, com teto por passo; volume zero = fatia zero.
- Iceberg: quantidade visível pequena descansando no livro; executou,
  repõe a fatia visível até completar o total. A parte oculta não
  aparece na profundidade pública — e a vigilância sabe que é iceberg
  declarado (regra pública), não ordem disfarçada.
Tudo passa pelo enviar_ordem da MesaV1: margem, collar, vigilância e
trilha valem para cada ordem filha.
"""
from dataclasses import dataclass, field
from enum import Enum

from .mesa_v1 import MesaV1
from .ordens import Lado, TipoOrdem, Validade


class AlgoritmoExecucao(Enum):
    TWAP = "twap"
    VWAP = "vwap"
    POV = "pov"


@dataclass
class ResultadoExecucao:
    algoritmo: str
    participante: str
    lado: str
    quantidade_total: int
    executado: int = 0
    preco_medio: float | None = None
    fatias_enviadas: list[int] = field(default_factory=list)
    residuo: int = 0
    passos: int = 0


@dataclass
class ExecutorFatiado:
    mesa: MesaV1
    participante: str
    lado: Lado
    quantidade_total: int
    algoritmo: AlgoritmoExecucao
    horizonte_passos: int = 5
    perfil_volume: tuple[float, ...] = ()   # VWAP: pesos por passo
    participacao_pct: float = 0.20          # POV: % do volume observado
    teto_por_passo: int | None = None
    preco_limite: float | None = None       # None = filha a mercado (collar)

    _executado: int = field(default=0, init=False)
    _valor_executado: float = field(default=0.0, init=False)
    _passo: int = field(default=0, init=False)
    _pendente: int = field(default=0, init=False)  # fatia não executada
    _fatias: list[int] = field(default_factory=list, init=False)

    def __post_init__(self):
        if self.quantidade_total <= 0 or self.horizonte_passos <= 0:
            raise ValueError("quantidade e horizonte positivos")
        if self.algoritmo is AlgoritmoExecucao.VWAP:
            if len(self.perfil_volume) != self.horizonte_passos or \
                    sum(self.perfil_volume) <= 0 or \
                    any(p < 0 for p in self.perfil_volume):
                raise ValueError(
                    "VWAP exige perfil de volume do tamanho do horizonte")
        if self.algoritmo is AlgoritmoExecucao.POV and not (
                0 < self.participacao_pct <= 1):
            raise ValueError("POV: participação em (0, 1]")

    @property
    def restante(self) -> int:
        return self.quantidade_total - self._executado

    def _fatia_planejada(self, volume_observado: int) -> int:
        if self.algoritmo is AlgoritmoExecucao.TWAP:
            base = self.quantidade_total // self.horizonte_passos
            if self._passo == self.horizonte_passos - 1:
                return self.quantidade_total - base * (
                    self.horizonte_passos - 1)
            return base
        if self.algoritmo is AlgoritmoExecucao.VWAP:
            total_perfil = sum(self.perfil_volume)
            if self._passo == self.horizonte_passos - 1:
                planejado_antes = sum(
                    round(self.quantidade_total * p / total_perfil)
                    for p in self.perfil_volume[:-1])
                return self.quantidade_total - planejado_antes
            return round(self.quantidade_total
                         * self.perfil_volume[self._passo] / total_perfil)
        # POV
        return int(volume_observado * self.participacao_pct)

    def passo(self, volume_observado: int = 0) -> ResultadoExecucao:
        """Executa um passo do algoritmo. `volume_observado` alimenta o POV
        (volume do mercado no passo anterior, declarado pela simulação)."""
        if self._passo >= self.horizonte_passos or self.restante <= 0:
            return self.resultado()
        fatia = self._fatia_planejada(volume_observado) + self._pendente
        self._pendente = 0
        if self.teto_por_passo is not None:
            fatia = min(fatia, self.teto_por_passo)
        fatia = min(fatia, self.restante)
        self._fatias.append(fatia)
        if fatia > 0:
            if self.preco_limite is not None:
                resultado = self.mesa.enviar_ordem(
                    self.participante, self.lado, TipoOrdem.LIMITADA,
                    fatia, preco=self.preco_limite, validade=Validade.IOC)
            else:
                resultado = self.mesa.enviar_ordem(
                    self.participante, self.lado, TipoOrdem.MERCADO, fatia)
            executado = sum(f.contratos for f in resultado.fills)
            self._executado += executado
            self._valor_executado += sum(
                f.contratos * f.preco for f in resultado.fills)
            # Não executado acumula para o próximo passo (exceto no fim,
            # onde vira resíduo reportado).
            if self._passo < self.horizonte_passos - 1:
                self._pendente = fatia - executado
            self.mesa.trilha.registrar(
                self.mesa.passo, "execucao_fatiada", self.participante,
                resultado.ordem.id,
                f"{self.algoritmo.value} passo {self._passo + 1}/"
                f"{self.horizonte_passos}: fatia {fatia}, executado "
                f"{executado}, acumulado {self._executado}/"
                f"{self.quantidade_total}")
        self._passo += 1
        return self.resultado()

    def rodar(self, volumes_observados: list[int] | None = None
              ) -> ResultadoExecucao:
        volumes = volumes_observados or [0] * self.horizonte_passos
        for volume in volumes[:self.horizonte_passos]:
            if self.restante <= 0:
                break
            self.passo(volume)
        return self.resultado()

    def resultado(self) -> ResultadoExecucao:
        return ResultadoExecucao(
            algoritmo=self.algoritmo.value,
            participante=self.participante,
            lado=self.lado.value,
            quantidade_total=self.quantidade_total,
            executado=self._executado,
            preco_medio=(self._valor_executado / self._executado
                         if self._executado else None),
            fatias_enviadas=list(self._fatias),
            residuo=self.restante,
            passos=self._passo)


@dataclass
class OrdemIceberg:
    """Iceberg declarado: visível pequeno, reposição automática da fatia
    visível a cada execução, até completar o total ou acabar a liquidez
    do outro lado dentro do preço limite."""
    mesa: MesaV1
    participante: str
    lado: Lado
    quantidade_total: int
    quantidade_visivel: int
    preco_limite: float

    def __post_init__(self):
        if self.quantidade_total <= 0 or not (
                0 < self.quantidade_visivel <= self.quantidade_total):
            raise ValueError("iceberg: 0 < visível <= total")

    def executar(self) -> ResultadoExecucao:
        executado = 0
        valor = 0.0
        fatias: list[int] = []
        reposicoes = 0
        while executado < self.quantidade_total:
            fatia = min(self.quantidade_visivel,
                        self.quantidade_total - executado)
            fatias.append(fatia)
            resultado = self.mesa.enviar_ordem(
                self.participante, self.lado, TipoOrdem.LIMITADA, fatia,
                preco=self.preco_limite, validade=Validade.IOC)
            fill = sum(f.contratos for f in resultado.fills)
            if fill == 0:
                break  # sem liquidez no preço: para e reporta resíduo
            executado += fill
            valor += sum(f.contratos * f.preco for f in resultado.fills)
            reposicoes += 1
            self.mesa.trilha.registrar(
                self.mesa.passo, "iceberg_reposicao", self.participante,
                resultado.ordem.id,
                f"iceberg declarado: fatia visível {fatia} executou "
                f"{fill}; acumulado {executado}/{self.quantidade_total}")
            if fill < fatia:
                break  # liquidez acabou no meio da fatia
        return ResultadoExecucao(
            algoritmo="iceberg", participante=self.participante,
            lado=self.lado.value, quantidade_total=self.quantidade_total,
            executado=executado,
            preco_medio=valor / executado if executado else None,
            fatias_enviadas=fatias,
            residuo=self.quantidade_total - executado, passos=reposicoes)
