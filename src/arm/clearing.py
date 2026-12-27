"""Clearing automatizado simulado: contas, margem, marcação e liquidação.

Regras da v0 (simulação):
- Posição é em contratos, com sinal (+ comprado, - vendido).
- Marcação a mercado pela referência do Índice: a variação vira caixa
  (variation margin) e o preço de entrada é resetado para a marca.
- Quem fura a margem de manutenção é liquidado na marca, com penalidade
  para o fundo de garantia simulado. Se o patrimônio ficar negativo,
  o fundo cobre o buraco (e o evento fica registrado).
- Taxas vão para o fundo de garantia. Nada entra ou sai do sistema:
  a soma dos caixas de todas as contas + fundo é conservada.
"""
from dataclasses import dataclass, field

from .contrato import Contrato


@dataclass
class Conta:
    nome: str
    caixa: float
    posicao: float = 0.0        # contratos, com sinal
    preco_entrada: float = 0.0  # preço médio da posição aberta
    tipo: str = "participante"  # varejo | bot_casa | rlp | amm | fundo

    def pnl_aberto(self, marca: float, lote: float) -> float:
        if self.posicao == 0:
            return 0.0
        return self.posicao * lote * (marca - self.preco_entrada)

    def patrimonio(self, marca: float, lote: float) -> float:
        return self.caixa + self.pnl_aberto(marca, lote)


@dataclass
class EventoLiquidacao:
    conta: str
    posicao_fechada: float
    marca: float
    patrimonio_antes: float
    coberto_pelo_fundo: float


@dataclass
class Clearing:
    contrato: Contrato
    contas: dict[str, Conta] = field(default_factory=dict)
    fundo_garantia: float = 0.0
    liquidacoes: list[EventoLiquidacao] = field(default_factory=list)
    taxa_pct: float = 0.0005  # por lado, sobre o nocional (simulação)
    conta_liquidacao: str | None = None  # quem assume a posição liquidada

    def abrir_conta(self, nome: str, caixa: float, tipo: str = "participante") -> Conta:
        if nome in self.contas:
            raise ValueError(f"conta já existe: {nome}")
        conta = Conta(nome=nome, caixa=caixa, tipo=tipo)
        self.contas[nome] = conta
        return conta

    # -- negociação ------------------------------------------------------
    def _aplicar(self, conta: Conta, qtd_com_sinal: float, preco: float) -> None:
        lote = self.contrato.lote
        if conta.posicao != 0 and (conta.posicao > 0) != (qtd_com_sinal > 0):
            fechamento = min(abs(conta.posicao), abs(qtd_com_sinal))
            sinal = 1 if conta.posicao > 0 else -1
            conta.caixa += sinal * fechamento * lote * (preco - conta.preco_entrada)
            restante = abs(qtd_com_sinal) - fechamento
            conta.posicao += qtd_com_sinal
            if restante > 0:
                conta.preco_entrada = preco
            elif conta.posicao == 0:
                conta.preco_entrada = 0.0
        else:
            total = conta.posicao + qtd_com_sinal
            if total != 0:
                conta.preco_entrada = (
                    conta.posicao * conta.preco_entrada + qtd_com_sinal * preco
                ) / total
            conta.posicao = total

    def negociar(self, comprador: str, vendedor: str, contratos: float,
                 preco: float, cobrar_taxa: bool = True) -> None:
        if contratos <= 0:
            raise ValueError("contratos precisa ser positivo")
        preco = self.contrato.arredondar_tick(preco)
        c, v = self.contas[comprador], self.contas[vendedor]
        self._aplicar(c, +contratos, preco)
        self._aplicar(v, -contratos, preco)
        if cobrar_taxa:
            taxa = self.contrato.nocional(preco, contratos) * self.taxa_pct
            c.caixa -= taxa
            v.caixa -= taxa
            self.fundo_garantia += 2 * taxa

    def margem_disponivel(self, nome: str, marca: float) -> float:
        conta = self.contas[nome]
        exigida = self.contrato.margem_inicial(marca, conta.posicao)
        return conta.patrimonio(marca, self.contrato.lote) - exigida

    def pode_abrir(self, nome: str, contratos_com_sinal: float, preco: float) -> bool:
        """Margem inicial precisa caber depois da operação."""
        conta = self.contas[nome]
        nova_posicao = conta.posicao + contratos_com_sinal
        exigida = self.contrato.margem_inicial(preco, nova_posicao)
        return conta.patrimonio(preco, self.contrato.lote) >= exigida

    # -- marcação, funding e liquidação -----------------------------------
    def marcar_a_mercado(self, marca: float) -> None:
        for conta in self.contas.values():
            if conta.posicao != 0:
                conta.caixa += conta.pnl_aberto(marca, self.contrato.lote)
                conta.preco_entrada = marca

    def aplicar_funding(self, marca: float, referencia: float) -> float:
        """Perpétuo: comprados pagam vendidos se marca > referência (e vice-versa).

        Retorna a taxa aplicada. Transferência soma zero entre participantes.
        """
        if referencia <= 0:
            raise ValueError("referência precisa ser positiva")
        taxa = (marca - referencia) / referencia
        taxa = max(-self.contrato.funding_cap_pct,
                   min(self.contrato.funding_cap_pct, taxa))
        for conta in self.contas.values():
            if conta.posicao != 0:
                conta.caixa -= conta.posicao * self.contrato.lote * marca * taxa
        return taxa

    def liquidar_quem_furou(self, marca: float,
                            penalidade_pct: float = 0.01) -> list[EventoLiquidacao]:
        eventos = []
        for conta in list(self.contas.values()):
            if conta.posicao == 0:
                continue
            patrimonio = conta.patrimonio(marca, self.contrato.lote)
            manutencao = self.contrato.margem_manutencao(marca, conta.posicao)
            if patrimonio >= manutencao:
                continue
            posicao = conta.posicao
            # Fecha na marca realizando o PnL; a posição é transferida para
            # a conta de liquidação (não desaparece: o outro lado continua).
            conta.caixa += conta.pnl_aberto(marca, self.contrato.lote)
            conta.posicao = 0.0
            conta.preco_entrada = 0.0
            if self.conta_liquidacao and self.conta_liquidacao != conta.nome:
                destino = self.contas[self.conta_liquidacao]
                self._aplicar(destino, posicao, marca)
            penalidade = min(max(conta.caixa, 0.0),
                             self.contrato.nocional(marca, posicao) * penalidade_pct)
            conta.caixa -= penalidade
            self.fundo_garantia += penalidade
            coberto = 0.0
            if conta.caixa < 0:
                coberto = -conta.caixa
                self.fundo_garantia -= coberto
                conta.caixa = 0.0
            evento = EventoLiquidacao(conta.nome, posicao, marca, patrimonio, coberto)
            self.liquidacoes.append(evento)
            eventos.append(evento)
        return eventos

    def caixa_total(self) -> float:
        return sum(c.caixa for c in self.contas.values()) + self.fundo_garantia
