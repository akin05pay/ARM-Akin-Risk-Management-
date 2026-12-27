"""Contratos/ordens de spread do ARM v2 (simulação).

Spread é a estrutura da cadeia virando objeto negociável [Léo/heterodoxo]:
comprar o spread ELO_A − ELO_B = comprar a perna A e vender a perna B,
atomicamente — as duas pernas executam ou nenhuma executa. Vale para
spread entre elos (produtor × varejo), entre praças e calendário
(vencimentos diferentes do mesmo produto/elo).

Preço do spread = preço da perna A − preço da perna B (R$/unidade).
Comprador do spread paga no máximo o limite; vendedor recebe no mínimo
o limite. A execução v2 é contra a liquidez descansando nos livros das
pernas (spread implícito, tudo ou nada); livro próprio de ordens de
spread descansando fica para depois — registrado no documento da v2.

Margem de spread: as pernas se compensam parcialmente porque os preços
dos elos/praças andam correlacionados, mas a compensação nunca é total
(o spread pode abrir — é justamente o risco negociado). Haircut
documentado: a margem exigida é o maior entre
  (a) margem inicial sobre o nocional do spread |A−B|, e
  (b) (1 − haircut) × soma das margens isoladas das pernas,
com haircut padrão de 70%. Resultado: menor que a soma das pernas,
maior que zero, e com piso explícito contra abertura do spread.
"""
from dataclasses import dataclass, field
from enum import Enum

from .contrato import Contrato

HAIRCUT_COMPENSACAO_PADRAO = 0.70


class TipoSpread(Enum):
    ENTRE_ELOS = "entre_elos"
    ENTRE_PRACAS = "entre_pracas"
    CALENDARIO = "calendario"


@dataclass(frozen=True)
class DefinicaoSpread:
    """Par de pernas negociável como spread. A − B."""
    nome: str                 # ex.: "ACAI-VAREJO-PRODUTOR"
    simbolo_perna_a: str
    simbolo_perna_b: str
    tipo: TipoSpread
    haircut_compensacao: float = HAIRCUT_COMPENSACAO_PADRAO

    def __post_init__(self):
        if self.simbolo_perna_a == self.simbolo_perna_b:
            raise ValueError("pernas do spread precisam ser contratos distintos")
        if not (0.0 <= self.haircut_compensacao < 1.0):
            raise ValueError("haircut de compensação precisa estar em [0, 1)")

    def preco_spread(self, preco_a: float, preco_b: float) -> float:
        return preco_a - preco_b


def margem_isolada_pernas(contrato_a: Contrato, contrato_b: Contrato,
                          preco_a: float, preco_b: float,
                          contratos: float) -> float:
    return (contrato_a.margem_inicial(preco_a, contratos)
            + contrato_b.margem_inicial(preco_b, contratos))


def margem_spread(definicao: DefinicaoSpread,
                  contrato_a: Contrato, contrato_b: Contrato,
                  preco_a: float, preco_b: float,
                  contratos: float) -> float:
    """Margem com compensação parcial entre pernas (haircut documentado)."""
    isolada = margem_isolada_pernas(contrato_a, contrato_b,
                                    preco_a, preco_b, contratos)
    piso_compensacao = (1.0 - definicao.haircut_compensacao) * isolada
    # Margem sobre o próprio spread: usa a maior margem inicial das pernas.
    pct = max(contrato_a.margem_inicial_pct, contrato_b.margem_inicial_pct)
    lote = max(contrato_a.lote, contrato_b.lote)
    margem_sobre_spread = abs(preco_a - preco_b) * lote * abs(contratos) * pct
    return max(piso_compensacao, margem_sobre_spread)


@dataclass
class ResultadoSpread:
    executado: bool
    definicao: str
    participante: str
    lado: str                       # "compra" | "venda" do spread
    contratos: int
    preco_spread: float | None = None
    preco_perna_a: float | None = None   # preço médio executado
    preco_perna_b: float | None = None
    margem_exigida: float = 0.0
    margem_isolada: float = 0.0
    margem_portfolio_depois: float = 0.0
    motivo: str = ""
    fills: list = field(default_factory=list)   # Negocio das duas pernas
