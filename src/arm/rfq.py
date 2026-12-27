"""RFQ e block trade registrado do ARM v2 (simulação).

Liquidez sob demanda, sem virar balcão escuro:
- RFQ (request for quote): participante pede cotação firme de tamanho;
  provedores IDENTIFICADOS respondem dentro do prazo; cotação tem
  validade escrita — expirada, não executa. Aceite executa no clearing
  e fica na trilha. RFQ com menos de duas cotações gera alerta de
  vigilância (sem competição, o preço não foi testado).
- Block trade: negócio grande negociado fora do livro, mas REGISTRADO:
  preço precisa estar dentro da banda ao redor da referência do Índice
  (fora da banda = rejeitado + alerta), tamanho mínimo de block,
  grupos econômicos distintos, margem checada dos dois lados e
  publicação com atraso simulado (o mercado vê, com delay declarado —
  nunca some).
"""
from dataclasses import dataclass, field
from enum import Enum


class StatusRFQ(Enum):
    ABERTA = "aberta"
    EXECUTADA = "executada"
    EXPIRADA = "expirada"
    CANCELADA = "cancelada"


@dataclass
class CotacaoRFQ:
    provedor: str
    tipo_provedor: str        # bot_casa | amm | rlp | cooperativa | industria...
    preco: float
    passo: int
    valida_ate_passo: int


@dataclass
class RFQ:
    id: int
    solicitante: str
    simbolo: str
    lado: str                 # lado do solicitante: "compra" | "venda"
    contratos: int
    passo_criacao: int
    expira_em_passo: int
    status: StatusRFQ = StatusRFQ.ABERTA
    cotacoes: list[CotacaoRFQ] = field(default_factory=list)
    provedor_executado: str | None = None
    preco_executado: float | None = None
    motivo: str = ""

    def melhor_cotacao(self, passo_atual: int) -> CotacaoRFQ | None:
        validas = [c for c in self.cotacoes
                   if c.valida_ate_passo >= passo_atual]
        if not validas:
            return None
        if self.lado == "compra":   # solicitante compra: menor preço vence
            return min(validas, key=lambda c: (c.preco, c.passo))
        return max(validas, key=lambda c: (c.preco, -c.passo))


@dataclass
class BlockTrade:
    id: int
    simbolo: str
    comprador: str
    vendedor: str
    contratos: int
    preco: float
    referencia_no_registro: float
    passo_registro: int
    publicado_em_passo: int    # atraso de publicação simulado e declarado
    status: str = "registrado"  # registrado | rejeitado
    motivo: str = ""

    def visivel_ao_mercado(self, passo_atual: int) -> bool:
        return (self.status == "registrado"
                and passo_atual >= self.publicado_em_passo)
