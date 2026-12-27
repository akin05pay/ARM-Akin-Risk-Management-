"""Leilões de preço único (call auction) do ARM v2 (simulação).

Abertura, fechamento e volatilidade: a negociação contínua pausa, as
ordens são coletadas sem casar, e no fim todos os negócios do leilão
saem a UM preço de equilíbrio.

Regra de formação do preço [Proposta, documentada]:
1. Candidatos: cada preço limite presente nas ordens do leilão.
2. Para cada candidato P: demanda = compras com limite >= P (mercado
   conta sempre), oferta = vendas com limite <= P (mercado conta sempre);
   volume executável = min(demanda, oferta).
3. Vence o P que MAXIMIZA o volume executável. Desempate, nesta ordem:
   (a) menor desequilíbrio |demanda − oferta|;
   (b) preço mais próximo da referência do Índice;
   (c) menor preço (determinístico).
4. Sem cruzamento (volume máximo = 0): leilão sem negócio NÃO produz
   marca — nenhum preço é publicado como se fosse mercado.
5. Alocação no preço de equilíbrio: prioridade preço-tempo — compras
   ordenadas por limite desc/chegada, vendas por limite asc/chegada
   (mercado tem prioridade máxima de preço, FIFO entre mercados);
   self-trade do mesmo grupo econômico é pulado na alocação.
6. Resto não executado: ordem limitada GTC/DAY volta para o livro
   contínuo; ordem a mercado e validade IOC/FOK expiram no leilão.
   (Quem aplica o destino é a mesa; este módulo só calcula.)
"""
from dataclasses import dataclass, field
from enum import Enum

from .ordens import Lado, Ordem, TipoOrdem, Validade


class TipoLeilao(Enum):
    ABERTURA = "abertura"
    FECHAMENTO = "fechamento"
    VOLATILIDADE = "volatilidade"


@dataclass
class AlocacaoLeilao:
    ordem_compra: Ordem
    ordem_venda: Ordem
    contratos: int
    preco: float


@dataclass
class ResultadoLeilao:
    tipo: TipoLeilao
    simbolo: str
    preco_equilibrio: float | None     # None = sem negócio, sem marca
    volume: int = 0
    alocacoes: list[AlocacaoLeilao] = field(default_factory=list)
    nao_executadas: list[Ordem] = field(default_factory=list)
    demanda_no_equilibrio: int = 0
    oferta_no_equilibrio: int = 0
    motivo: str = ""


def _demanda_oferta(ordens: list[Ordem], preco: float) -> tuple[int, int]:
    demanda = sum(o.restante for o in ordens
                  if o.lado is Lado.COMPRA
                  and (o.tipo is TipoOrdem.MERCADO or o.preco >= preco))
    oferta = sum(o.restante for o in ordens
                 if o.lado is Lado.VENDA
                 and (o.tipo is TipoOrdem.MERCADO or o.preco <= preco))
    return demanda, oferta


def preco_de_equilibrio(ordens: list[Ordem],
                        referencia: float) -> tuple[float | None, int, int, int]:
    """(preço, volume, demanda, oferta) ou (None, 0, 0, 0) sem cruzamento."""
    candidatos = sorted({o.preco for o in ordens
                         if o.tipo is TipoOrdem.LIMITADA and o.preco})
    if not candidatos:
        # Só ordens a mercado dos dois lados: equilíbrio é a referência.
        demanda, oferta = _demanda_oferta(ordens, referencia)
        if min(demanda, oferta) > 0:
            return referencia, min(demanda, oferta), demanda, oferta
        return None, 0, demanda, oferta
    melhor = None  # (volume, -desequilibrio, -dist_referencia, -preco, preco, d, o)
    for preco in candidatos:
        demanda, oferta = _demanda_oferta(ordens, preco)
        volume = min(demanda, oferta)
        chave = (volume, -abs(demanda - oferta),
                 -abs(preco - referencia), -preco)
        if melhor is None or chave > melhor[0]:
            melhor = (chave, preco, volume, demanda, oferta)
    _, preco, volume, demanda, oferta = melhor
    if volume == 0:
        return None, 0, demanda, oferta
    return preco, volume, demanda, oferta


def _prioridade(ordem: Ordem) -> tuple:
    # Mercado primeiro; depois melhor limite; depois chegada (FIFO).
    if ordem.tipo is TipoOrdem.MERCADO:
        limite = float("inf") if ordem.lado is Lado.COMPRA else float("-inf")
    else:
        limite = ordem.preco
    if ordem.lado is Lado.COMPRA:
        return (-limite, ordem.seq)
    return (limite, ordem.seq)


def alocar(ordens: list[Ordem], preco: float) -> list[AlocacaoLeilao]:
    """Casa compras e vendas elegíveis ao preço único, preço-tempo."""
    compras = sorted(
        [o for o in ordens if o.lado is Lado.COMPRA
         and (o.tipo is TipoOrdem.MERCADO or o.preco >= preco)],
        key=_prioridade)
    vendas = sorted(
        [o for o in ordens if o.lado is Lado.VENDA
         and (o.tipo is TipoOrdem.MERCADO or o.preco <= preco)],
        key=_prioridade)
    alocacoes: list[AlocacaoLeilao] = []
    # Restante virtual: a alocação não mexe nas ordens; quem executa é a mesa.
    resto = {o.id: o.restante for o in compras + vendas}
    for compra in compras:
        for venda in vendas:
            if resto[compra.id] == 0:
                break
            if resto[venda.id] == 0:
                continue
            if compra.grupo_economico == venda.grupo_economico:
                continue  # self-trade prevention também no leilão
            qtd = min(resto[compra.id], resto[venda.id])
            resto[compra.id] -= qtd
            resto[venda.id] -= qtd
            alocacoes.append(AlocacaoLeilao(compra, venda, qtd, preco))
    return alocacoes


def destino_do_resto(ordem: Ordem) -> str:
    """'livro' volta para o contínuo; 'expira' morre no leilão."""
    if ordem.tipo is TipoOrdem.LIMITADA and ordem.validade in (
            Validade.GTC, Validade.DAY):
        return "livro"
    return "expira"
