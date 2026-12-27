"""Vocabulário de ordem do ARM v1 (simulação, sem dinheiro real).

Tipos: limitada, a mercado, stop e stop-limit.
Validades: GTC (fica no livro), DAY (expira no fim da sessão simulada),
IOC (executa o que der agora e cancela o resto) e FOK (tudo ou nada).

Quantidade é em contratos inteiros na v1: o lote do contrato já carrega
o tamanho físico (ex.: 100 kg), então fração de contrato não entra ainda.
"""
from dataclasses import dataclass, field
from enum import Enum


class Lado(Enum):
    COMPRA = "compra"
    VENDA = "venda"

    @property
    def sinal(self) -> int:
        return 1 if self is Lado.COMPRA else -1

    @property
    def oposto(self) -> "Lado":
        return Lado.VENDA if self is Lado.COMPRA else Lado.COMPRA


class TipoOrdem(Enum):
    LIMITADA = "limitada"
    MERCADO = "mercado"
    STOP = "stop"              # dispara e vira ordem a mercado com proteção
    STOP_LIMIT = "stop_limit"  # dispara e vira ordem limitada


class Validade(Enum):
    GTC = "gtc"    # good-till-cancelled: fica no livro
    DAY = "day"    # expira no encerramento da sessão simulada
    IOC = "ioc"    # immediate-or-cancel: resto cancela na hora
    FOK = "fok"    # fill-or-kill: tudo ou nada


class StatusOrdem(Enum):
    RECEBIDA = "recebida"
    ABERTA = "aberta"                    # descansando no livro
    DORMENTE = "dormente"                # stop aguardando gatilho
    PARCIAL = "parcial"                  # executou parte, resto aberto
    EXECUTADA = "executada"
    CANCELADA = "cancelada"
    REJEITADA = "rejeitada"
    EXPIRADA = "expirada"


@dataclass
class Ordem:
    id: int
    participante: str
    grupo_economico: str     # quem é o dono econômico (anti wash/self-trade)
    tipo_conta: str          # produtor | industria | varejo | especulador |
                             # bot_casa | amm | rlp | cooperativa...
    lado: Lado
    tipo: TipoOrdem
    quantidade: int          # contratos inteiros
    validade: Validade = Validade.GTC
    preco: float | None = None        # limitada / stop-limit
    preco_stop: float | None = None   # stop / stop-limit
    # Preço de proteção interno para ordem a mercado/stop disparado:
    # nunca executa além dele (collar contra a referência).
    preco_protecao: float | None = None
    # Cotação RLP: só ordem de varejo pode casar com ela.
    apenas_varejo: bool = False
    # Provedor da casa (bot/AMM/RLP): identificado, nunca disfarçado.
    provedor_casa: bool = False
    seq: int = 0             # sequência de chegada (prioridade temporal)
    passo_criacao: int = 0   # relógio lógico da simulação
    restante: int = field(init=False)
    executada: int = 0
    status: StatusOrdem = StatusOrdem.RECEBIDA
    motivo: str = ""

    def __post_init__(self):
        self.restante = self.quantidade

    @property
    def aberta(self) -> bool:
        return self.status in (StatusOrdem.ABERTA, StatusOrdem.PARCIAL,
                               StatusOrdem.DORMENTE)

    @property
    def preco_limite_execucao(self) -> float | None:
        """Pior preço aceitável: limite, ou proteção da ordem a mercado."""
        if self.tipo in (TipoOrdem.LIMITADA, TipoOrdem.STOP_LIMIT):
            return self.preco
        return self.preco_protecao

    def cruza(self, preco_contraparte: float) -> bool:
        limite = self.preco_limite_execucao
        if limite is None:
            return True
        if self.lado is Lado.COMPRA:
            return preco_contraparte <= limite
        return preco_contraparte >= limite

    def gatilho_atingido(self, preco_gatilho: float) -> bool:
        if self.preco_stop is None:
            return False
        if self.lado is Lado.COMPRA:   # stop de compra: sobe até o stop
            return preco_gatilho >= self.preco_stop
        return preco_gatilho <= self.preco_stop


@dataclass
class Negocio:
    """Um casamento entre duas ordens, já liquidado no clearing."""
    seq: int
    comprador: str
    vendedor: str
    tipo_comprador: str
    tipo_vendedor: str
    contratos: int
    preco: float
    ordem_compra_id: int
    ordem_venda_id: int
    passo: int = 0

    @property
    def entre_participantes(self) -> bool:
        casa = {"bot_casa", "amm", "rlp"}
        return self.tipo_comprador not in casa and self.tipo_vendedor not in casa

    @property
    def envolve_casa(self) -> bool:
        return not self.entre_participantes
