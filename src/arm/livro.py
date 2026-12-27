"""Livro de ofertas e matching preço-tempo do ARM v1 (simulação).

Regras do matching:
- Melhor preço primeiro; no mesmo preço, quem chegou antes (FIFO).
- Preço do negócio é o da ordem descansando (quem agride recebe a
  melhoria se o livro estava melhor que o limite dele).
- Fill parcial é normal; o resto segue a validade (GTC/DAY descansa,
  IOC cancela, FOK é tudo ou nada).
- Self-trade prevention por grupo econômico: ordem nunca casa com
  ordem do mesmo grupo — inclusive casa × casa (bot/AMM/RLP compartilham
  o grupo "casa", então liquidez da casa nunca negocia consigo mesma).
  A tentativa é reportada via callback para a vigilância registrar.
- Cotação RLP (`apenas_varejo`) só casa com ordem de varejo.
- Stop fica dormente fora do livro até o gatilho; quem decide o preço
  de gatilho (referência do Índice e/ou último negócio) é a mesa.

O livro não conhece clearing: a mesa injeta `validar_fill`, chamado
antes de cada casamento, que pode vetar o fill (margem/limite) e mandar
cancelar a ordem descansando ou parar a agressora.
"""
from dataclasses import dataclass
from typing import Callable

from .ordens import Lado, Negocio, Ordem, StatusOrdem, TipoOrdem, Validade

# validar_fill(agressora, descansando, contratos, preco) -> str
#   "ok"          executa o fill
#   "cancela_descansando"  cancela a ordem do livro e segue para a próxima
#   "para"        para de casar; resto da agressora segue a validade
ValidarFill = Callable[[Ordem, Ordem, int, float], str]


@dataclass
class ResultadoMatching:
    fills: list[Negocio]
    wash_prevenido: bool = False


class LivroOfertas:
    def __init__(self, simbolo: str):
        self.simbolo = simbolo
        self.compras: list[Ordem] = []   # bids descansando
        self.vendas: list[Ordem] = []    # asks descansando
        self.stops: list[Ordem] = []     # dormentes, fora do livro
        self._seq_ordem = 0
        self._seq_negocio = 0
        self.ultimo_preco: float | None = None
        self.volume_sessao: int = 0
        self._soma_preco_volume: float = 0.0
        self.negocios: list[Negocio] = []

    # -- utilidades --------------------------------------------------------
    def proxima_seq(self) -> int:
        self._seq_ordem += 1
        return self._seq_ordem

    def _lado_lista(self, lado: Lado) -> list[Ordem]:
        return self.compras if lado is Lado.COMPRA else self.vendas

    def _ordenar(self) -> None:
        self.compras.sort(key=lambda o: (-o.preco, o.seq))
        self.vendas.sort(key=lambda o: (o.preco, o.seq))

    def ordens_abertas(self, participante: str | None = None) -> list[Ordem]:
        todas = self.compras + self.vendas + self.stops
        if participante is not None:
            todas = [o for o in todas if o.participante == participante]
        return [o for o in todas if o.aberta]

    def buscar(self, ordem_id: int) -> Ordem | None:
        for ordem in self.compras + self.vendas + self.stops:
            if ordem.id == ordem_id:
                return ordem
        return None

    def _elegivel(self, agressora: Ordem, descansando: Ordem) -> bool:
        if descansando.grupo_economico == agressora.grupo_economico:
            return False
        if descansando.apenas_varejo and agressora.tipo_conta != "varejo":
            return False
        return True

    def quantidade_executavel(self, agressora: Ordem) -> int:
        """Quanto casaria agora, respeitando limite/proteção e elegibilidade."""
        total = 0
        for descansando in self._lado_lista(agressora.lado.oposto):
            if not self._elegivel(agressora, descansando):
                continue
            if not agressora.cruza(descansando.preco):
                continue
            total += descansando.restante
        return total

    # -- entrada e matching -------------------------------------------------
    def adicionar(self, ordem: Ordem, passo: int,
                  validar_fill: ValidarFill | None = None,
                  ao_executar: Callable[[Negocio], None] | None = None
                  ) -> ResultadoMatching:
        """Casa a ordem contra o livro e descansa/cancela o resto.

        Stop dormente não entra aqui: a mesa só chama `adicionar` depois
        do disparo (ou para ordem que já nasce disparada).
        """
        resultado = ResultadoMatching(fills=[])
        opostas = self._lado_lista(ordem.lado.oposto)
        self._ordenar()

        if ordem.validade is Validade.FOK:
            if self.quantidade_executavel(ordem) < ordem.quantidade:
                ordem.status = StatusOrdem.CANCELADA
                ordem.motivo = "FOK sem liquidez suficiente para tudo ou nada"
                return resultado

        while ordem.restante > 0:
            candidatas = [o for o in opostas
                          if o.aberta and ordem.cruza(o.preco)]
            if not candidatas:
                break
            elegiveis = [o for o in candidatas if self._elegivel(ordem, o)]
            if not elegiveis:
                # Só há contraparte do mesmo grupo (ou RLP para não-varejo):
                # wash/self-trade prevenido, resto não descansa cruzando.
                if any(o.grupo_economico == ordem.grupo_economico
                       for o in candidatas):
                    resultado.wash_prevenido = True
                break
            descansando = elegiveis[0]  # melhor preço, FIFO (lista ordenada)
            qtd = min(ordem.restante, descansando.restante)
            preco = descansando.preco
            if validar_fill is not None:
                veredito = validar_fill(ordem, descansando, qtd, preco)
                if veredito == "cancela_descansando":
                    self._remover(descansando)
                    descansando.status = StatusOrdem.CANCELADA
                    descansando.motivo = "cancelada na checagem pré-negociação"
                    continue
                if veredito == "para":
                    break
            self._seq_negocio += 1
            comprador, vendedor = ((ordem, descansando)
                                   if ordem.lado is Lado.COMPRA
                                   else (descansando, ordem))
            negocio = Negocio(
                seq=self._seq_negocio, comprador=comprador.participante,
                vendedor=vendedor.participante,
                tipo_comprador=comprador.tipo_conta,
                tipo_vendedor=vendedor.tipo_conta, contratos=qtd, preco=preco,
                ordem_compra_id=comprador.id, ordem_venda_id=vendedor.id,
                passo=passo)
            for o in (ordem, descansando):
                o.restante -= qtd
                o.executada += qtd
                o.status = (StatusOrdem.EXECUTADA if o.restante == 0
                            else StatusOrdem.PARCIAL)
            if descansando.restante == 0:
                self._remover(descansando)
            self.ultimo_preco = preco
            self.volume_sessao += qtd
            self._soma_preco_volume += preco * qtd
            self.negocios.append(negocio)
            resultado.fills.append(negocio)
            if ao_executar is not None:
                ao_executar(negocio)

        if ordem.restante > 0 and ordem.status is not StatusOrdem.CANCELADA:
            if resultado.wash_prevenido:
                # Não descansa cruzando contra o próprio grupo.
                ordem.status = StatusOrdem.CANCELADA
                ordem.motivo = "self-trade prevention: só havia contraparte do mesmo grupo"
            elif ordem.tipo is TipoOrdem.MERCADO or ordem.validade is Validade.IOC:
                ordem.status = StatusOrdem.CANCELADA
                ordem.motivo = ("resto de ordem a mercado sem liquidez dentro "
                                "da proteção" if ordem.tipo is TipoOrdem.MERCADO
                                else "resto IOC cancelado")
            elif ordem.validade is Validade.FOK:
                # Não deveria acontecer (pré-checado), mas FOK nunca descansa.
                ordem.status = StatusOrdem.CANCELADA
                ordem.motivo = "FOK não executou integralmente"
            else:  # GTC/DAY limitada ou stop disparado: descansa
                ordem.status = (StatusOrdem.PARCIAL if ordem.executada
                                else StatusOrdem.ABERTA)
                self._lado_lista(ordem.lado).append(ordem)
                self._ordenar()
        return resultado

    def _remover(self, ordem: Ordem) -> None:
        for lista in (self.compras, self.vendas, self.stops):
            if ordem in lista:
                lista.remove(ordem)
                return

    def cancelar(self, ordem_id: int, motivo: str = "cancelada pelo participante"
                 ) -> Ordem | None:
        ordem = self.buscar(ordem_id)
        if ordem is None or not ordem.aberta:
            return None
        self._remover(ordem)
        ordem.status = StatusOrdem.CANCELADA
        ordem.motivo = motivo
        return ordem

    def expirar_dia(self) -> list[Ordem]:
        expiradas = [o for o in self.ordens_abertas()
                     if o.validade is Validade.DAY]
        for ordem in expiradas:
            self._remover(ordem)
            ordem.status = StatusOrdem.EXPIRADA
            ordem.motivo = "validade DAY: fim da sessão simulada"
        return expiradas

    # -- market data simulado ----------------------------------------------
    def melhor_bid(self, incluir_rlp: bool = False) -> Ordem | None:
        self._ordenar()
        for ordem in self.compras:
            if ordem.apenas_varejo and not incluir_rlp:
                continue
            return ordem
        return None

    def melhor_ask(self, incluir_rlp: bool = False) -> Ordem | None:
        self._ordenar()
        for ordem in self.vendas:
            if ordem.apenas_varejo and not incluir_rlp:
                continue
            return ordem
        return None

    def profundidade(self, niveis: int = 5,
                     incluir_rlp: bool = False) -> dict:
        def agregar(ordens: list[Ordem]) -> list[dict]:
            por_preco: dict[float, int] = {}
            for ordem in ordens:
                if ordem.apenas_varejo and not incluir_rlp:
                    continue
                por_preco[ordem.preco] = por_preco.get(ordem.preco, 0) + ordem.restante
            return [{"preco": p, "contratos": q}
                    for p, q in list(por_preco.items())[:niveis]]

        self._ordenar()
        return {"compras": agregar(self.compras),
                "vendas": agregar(self.vendas)}

    @property
    def vwap_sessao(self) -> float | None:
        if self.volume_sessao == 0:
            return None
        return self._soma_preco_volume / self.volume_sessao

    def market_data(self) -> dict:
        bid, ask = self.melhor_bid(), self.melhor_ask()
        return {
            "simbolo": self.simbolo,
            "melhor_bid": bid.preco if bid else None,
            "melhor_ask": ask.preco if ask else None,
            "spread_bps": (round((ask.preco / bid.preco - 1) * 10_000, 1)
                           if bid and ask else None),
            "ultimo_preco": self.ultimo_preco,
            "vwap_sessao": (round(self.vwap_sessao, 4)
                            if self.vwap_sessao is not None else None),
            "volume_sessao": self.volume_sessao,
            "profundidade": self.profundidade(),
            "negocios": len(self.negocios),
        }
