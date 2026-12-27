"""Mesa ARM v1 em simulação: livro, matching e vocabulário de ordem.

Participante simulado descobre preço com participante simulado no livro;
bots da casa, AMM e RLP cotam DENTRO do mercado, identificados, com os
limites/kill switch da v0. Clearing da v0 recebe os negócios do livro,
com checagem de margem pré-negociação e rechecagem a cada fill.

Decisões de desenho da v1 [Proposta]:
- Stop dispara pela referência do Índice e/ou pelo último negócio
  (configurável; padrão: ambos, o que vier primeiro). A referência é o
  físico falando; o último negócio é o mercado falando. Stop disparado
  vira ordem a mercado com collar de proteção contra a referência —
  em mercado magro, stop sem proteção é cascata.
- Ordem a mercado também tem collar: nunca executa além de
  referência ± collar; o resto cancela e o fato fica na trilha.
- Self-trade prevention por grupo econômico: casa (bots/AMM/RLP, grupo
  "casa") nunca negocia com casa; participante nunca casa consigo mesmo.
  A tentativa vira alerta de vigilância (wash prevenido).
- Provedor cota passivo: cotação que cruzaria o livro público é
  recortada para um tick antes do cruzamento. Provedor não agride.
- Cotação RLP só casa com varejo e aparece separada no market data
  público (profundidade pública não a inclui por padrão).
- Quantidade em contratos inteiros; preço fora do tick é rejeitado,
  não arredondado em silêncio.

SIMULAÇÃO: sem dinheiro real, sem token, sem participante real.
"""
import random
from dataclasses import dataclass, field

from .amm import AMM
from .bots import BotMarketMaker, RetailLiquidityProvider
from .clearing import Clearing
from .contrato import Contrato, TipoContrato
from .livro import LivroOfertas
from .ordens import (Lado, Negocio, Ordem, StatusOrdem, TipoOrdem, Validade)
from .risco import LimitesRisco
from .vigilancia import TrilhaAuditoria, Vigilancia

TIPOS_CASA = {"bot_casa", "amm", "rlp"}


@dataclass
class ResultadoOrdem:
    ordem: Ordem
    fills: list[Negocio] = field(default_factory=list)
    rejeitada: bool = False
    motivo: str = ""


@dataclass
class ResultadoCenarioV1:
    nome: str
    negocios: int = 0
    volume_contratos: int = 0
    volume_entre_participantes: int = 0
    volume_com_casa: int = 0
    melhor_bid: float | None = None
    melhor_ask: float | None = None
    ultimo_preco: float | None = None
    vwap_sessao: float | None = None
    preco_medio_ordem_grande: float | None = None
    impacto_bps: float | None = None
    stops_disparados: int = 0
    liquidacoes: int = 0
    alertas: list[str] = field(default_factory=list)
    bots_desligados: list[str] = field(default_factory=list)
    caixa_total_inicial: float = 0.0
    caixa_total_final: float = 0.0
    fundo_garantia: float = 0.0
    pnl_por_tipo: dict[str, float] = field(default_factory=dict)
    profundidade: dict = field(default_factory=dict)


class MesaV1:
    def __init__(self, contrato: Contrato, semente: int = 42,
                 referencia_inicial: float = 18.0,
                 max_contratos_por_ordem: int = 100,
                 max_posicao_participante: int = 500,
                 collar_pct: float = 0.10,
                 gatilho_stop: str = "ambos"):
        if gatilho_stop not in ("referencia", "ultimo_preco", "ambos"):
            raise ValueError("gatilho_stop: referencia | ultimo_preco | ambos")
        self.contrato = contrato
        self.clearing = Clearing(contrato)
        self.livro = LivroOfertas(contrato.simbolo)
        self.trilha = TrilhaAuditoria()
        self.vigilancia = Vigilancia()
        self.amm = AMM()
        self.rlp = RetailLiquidityProvider()
        self.bots: list[BotMarketMaker] = []
        self.risco = LimitesRisco(
            max_contratos_por_ordem=max_contratos_por_ordem,
            max_posicao_participante=max_posicao_participante)
        self.collar_pct = collar_pct
        self.gatilho_stop = gatilho_stop
        self.referencia = referencia_inicial
        self.passo = 0
        self.rng = random.Random(semente)
        self._proximo_id = 0
        self._processando_stops = False
        self._capital_inicial: dict[str, float] = {}

    # -- montagem -----------------------------------------------------------
    def abrir_participante(self, nome: str, capital: float, tipo: str,
                           grupo_economico: str | None = None) -> None:
        self.clearing.abrir_conta(nome, capital, tipo=tipo)
        self._capital_inicial[nome] = capital
        # Grupo econômico guardado na conta via atributo dinâmico simples:
        # contas da casa compartilham "casa"; participante é o próprio grupo
        # salvo declaração contrária (ex.: duas contas do mesmo dono).
        self.clearing.contas[nome].grupo_economico = (  # type: ignore[attr-defined]
            grupo_economico or ("casa" if tipo in TIPOS_CASA else nome))

    def adicionar_bot(self, bot: BotMarketMaker, capital: float) -> None:
        bot.capital_inicial = capital
        self.bots.append(bot)
        self.abrir_participante(bot.nome, capital, tipo="bot_casa")

    def montar_padrao(self) -> None:
        self.abrir_participante("amm", 500_000.0, tipo="amm")
        self.clearing.conta_liquidacao = "amm"
        self.abrir_participante("rlp", 200_000.0, tipo="rlp")
        self.adicionar_bot(BotMarketMaker("bot_alfa", spread_bps=60, tamanho=6,
                                          limite_inventario=70), 250_000.0)
        self.adicionar_bot(BotMarketMaker("bot_beta", spread_bps=90, tamanho=10,
                                          limite_inventario=100), 250_000.0)
        self.adicionar_bot(BotMarketMaker("bot_gama", spread_bps=140, tamanho=4,
                                          limite_inventario=40,
                                          limite_perda=8_000.0), 250_000.0)
        self.abrir_participante("produtor_01", 200_000.0, tipo="produtor")
        self.abrir_participante("cooperativa_01", 500_000.0, tipo="cooperativa")
        self.abrir_participante("industria_01", 1_000_000.0, tipo="industria")
        self.abrir_participante("especulador_01", 300_000.0, tipo="especulador")
        for i in range(1, 5):
            self.abrir_participante(f"varejo_{i:02d}", 30_000.0, tipo="varejo")

    def _grupo(self, participante: str) -> str:
        conta = self.clearing.contas[participante]
        return getattr(conta, "grupo_economico", participante)

    def _tipo(self, participante: str) -> str:
        return self.clearing.contas[participante].tipo

    # -- checagens pré-negociação -------------------------------------------
    def _no_tick(self, preco: float) -> bool:
        return abs(preco / self.contrato.tick
                   - round(preco / self.contrato.tick)) < 1e-9

    def _exposicao_aberta(self, participante: str) -> tuple[int, int]:
        compras = sum(o.restante for o in self.livro.ordens_abertas(participante)
                      if o.lado is Lado.COMPRA)
        vendas = sum(o.restante for o in self.livro.ordens_abertas(participante)
                     if o.lado is Lado.VENDA)
        return compras, vendas

    def _validar_ordem(self, ordem: Ordem) -> str:
        """Retorna '' se ok, ou o motivo da rejeição."""
        if self.risco.pausado and not ordem.provedor_casa:
            return f"mesa pausada: {self.risco.motivo_pausa}"
        if ordem.quantidade <= 0:
            return "quantidade precisa ser positiva"
        if ordem.tipo in (TipoOrdem.LIMITADA, TipoOrdem.STOP_LIMIT):
            if ordem.preco is None or ordem.preco <= 0:
                return "ordem limitada exige preço positivo"
            if not self._no_tick(ordem.preco):
                return f"preço fora do tick de {self.contrato.tick}"
        if ordem.tipo in (TipoOrdem.STOP, TipoOrdem.STOP_LIMIT):
            if ordem.preco_stop is None or ordem.preco_stop <= 0:
                return "stop exige preço de disparo positivo"
            if not self._no_tick(ordem.preco_stop):
                return f"preço de stop fora do tick de {self.contrato.tick}"
            if ordem.validade in (Validade.IOC, Validade.FOK):
                return "stop não aceita validade IOC/FOK nesta v1"
        if ordem.provedor_casa:
            return ""
        if ordem.quantidade > self.risco.max_contratos_por_ordem:
            return "quantidade acima do limite por ordem"
        conta = self.clearing.contas[ordem.participante]
        compras_abertas, vendas_abertas = self._exposicao_aberta(ordem.participante)
        if ordem.lado is Lado.COMPRA:
            pior = conta.posicao + compras_abertas + ordem.quantidade
            if pior > self.risco.max_posicao_participante:
                return "posição comprada potencial acima do limite"
            sinal_total = compras_abertas + ordem.quantidade
        else:
            pior = conta.posicao - vendas_abertas - ordem.quantidade
            if pior < -self.risco.max_posicao_participante:
                return "posição vendida potencial acima do limite"
            sinal_total = -(vendas_abertas + ordem.quantidade)
        preco_estimado = (ordem.preco or ordem.preco_stop or self.referencia)
        if not self.clearing.pode_abrir(ordem.participante, sinal_total,
                                        preco_estimado):
            return "margem inicial insuficiente para a ordem (com exposição aberta)"
        return ""

    def _limite_inventario_provedor(self, participante: str) -> float | None:
        if participante == "amm":
            return self.amm.limite_inventario
        if participante == "rlp":
            return self.rlp.limite_inventario
        for bot in self.bots:
            if bot.nome == participante:
                return bot.limite_inventario
        return None

    def _validar_fill(self, agressora: Ordem, descansando: Ordem,
                      qtd: int, preco: float) -> str:
        for ordem in (agressora, descansando):
            sinal = ordem.lado.sinal * qtd
            conta = self.clearing.contas[ordem.participante]
            limite = self._limite_inventario_provedor(ordem.participante)
            if limite is not None and abs(conta.posicao + sinal) > limite:
                return ("para" if ordem is agressora
                        else "cancela_descansando")
            bot = next((b for b in self.bots if b.nome == ordem.participante),
                       None)
            if bot is not None and not bot.ativo:
                return ("para" if ordem is agressora
                        else "cancela_descansando")
            if not self.clearing.pode_abrir(ordem.participante, sinal, preco):
                return ("para" if ordem is agressora
                        else "cancela_descansando")
        return "ok"

    def _executar_fill(self, negocio: Negocio) -> None:
        self.clearing.negociar(negocio.comprador, negocio.vendedor,
                               float(negocio.contratos), negocio.preco)
        for ordem_id, participante in (
                (negocio.ordem_compra_id, negocio.comprador),
                (negocio.ordem_venda_id, negocio.vendedor)):
            self.trilha.registrar(
                self.passo, "fill", participante, ordem_id,
                f"{negocio.contratos} contratos a R$ {negocio.preco:.2f}",
                negocio_seq=negocio.seq, preco=negocio.preco,
                contratos=negocio.contratos,
                contraparte=(negocio.vendedor if participante == negocio.comprador
                             else negocio.comprador))

    # -- entrada de ordens ----------------------------------------------------
    def enviar_ordem(self, participante: str, lado: str | Lado,
                     tipo: str | TipoOrdem, quantidade: int,
                     preco: float | None = None,
                     preco_stop: float | None = None,
                     validade: str | Validade = Validade.GTC) -> ResultadoOrdem:
        if participante not in self.clearing.contas:
            raise ValueError(f"participante não cadastrado: {participante}")
        ordem = self._nova_ordem(participante, Lado(lado), TipoOrdem(tipo),
                                 quantidade, preco, preco_stop,
                                 Validade(validade))
        return self._enviar(ordem)

    def _nova_ordem(self, participante: str, lado: Lado, tipo: TipoOrdem,
                    quantidade: int, preco: float | None,
                    preco_stop: float | None, validade: Validade,
                    apenas_varejo: bool = False,
                    provedor_casa: bool = False) -> Ordem:
        self._proximo_id += 1
        return Ordem(
            id=self._proximo_id, participante=participante,
            grupo_economico=self._grupo(participante),
            tipo_conta=self._tipo(participante), lado=lado, tipo=tipo,
            quantidade=int(quantidade), validade=validade, preco=preco,
            preco_stop=preco_stop, apenas_varejo=apenas_varejo,
            provedor_casa=provedor_casa, seq=self.livro.proxima_seq(),
            passo_criacao=self.passo)

    def _protecao_mercado(self, lado: Lado, base: float) -> float:
        if lado is Lado.COMPRA:
            return self.contrato.arredondar_tick(base * (1 + self.collar_pct))
        return self.contrato.arredondar_tick(base * (1 - self.collar_pct))

    def _enviar(self, ordem: Ordem) -> ResultadoOrdem:
        self.trilha.registrar(
            self.passo, "ordem_recebida", ordem.participante, ordem.id,
            f"{ordem.tipo.value} {ordem.lado.value} {ordem.quantidade} "
            f"validade={ordem.validade.value} preco={ordem.preco} "
            f"stop={ordem.preco_stop}")
        if float(ordem.quantidade) != int(ordem.quantidade) or ordem.quantidade <= 0:
            ordem.status = StatusOrdem.REJEITADA
            ordem.motivo = "quantidade precisa ser inteiro positivo de contratos"
            self.trilha.registrar(self.passo, "ordem_rejeitada",
                                  ordem.participante, ordem.id, ordem.motivo)
            return ResultadoOrdem(ordem, rejeitada=True, motivo=ordem.motivo)
        motivo = self._validar_ordem(ordem)
        if motivo:
            ordem.status = StatusOrdem.REJEITADA
            ordem.motivo = motivo
            self.trilha.registrar(self.passo, "ordem_rejeitada",
                                  ordem.participante, ordem.id, motivo)
            return ResultadoOrdem(ordem, rejeitada=True, motivo=motivo)
        self.trilha.registrar(self.passo, "ordem_aceita",
                              ordem.participante, ordem.id)

        if ordem.tipo in (TipoOrdem.STOP, TipoOrdem.STOP_LIMIT):
            if not self._gatilho_atingido(ordem):
                ordem.status = StatusOrdem.DORMENTE
                self.livro.stops.append(ordem)
                return ResultadoOrdem(ordem)
            return self._disparar_stop(ordem)

        if ordem.tipo is TipoOrdem.MERCADO:
            ordem.preco_protecao = self._protecao_mercado(
                ordem.lado, self.referencia)
        return self._casar(ordem)

    def _casar(self, ordem: Ordem) -> ResultadoOrdem:
        resultado = self.livro.adicionar(
            ordem, self.passo, validar_fill=self._validar_fill,
            ao_executar=self._executar_fill)
        if resultado.wash_prevenido:
            alerta = self.vigilancia.registrar_wash_prevenido(
                self.passo, ordem.participante,
                f"ordem {ordem.id} só tinha contraparte do grupo "
                f"{ordem.grupo_economico}; casamento prevenido")
            self.trilha.registrar(self.passo, "alerta_vigilancia",
                                  ordem.participante, ordem.id, alerta.detalhe)
        if ordem.status is StatusOrdem.CANCELADA and ordem.motivo:
            self.trilha.registrar(self.passo, "ordem_cancelada",
                                  ordem.participante, ordem.id, ordem.motivo)
        if resultado.fills and self.gatilho_stop in ("ultimo_preco", "ambos"):
            self._processar_stops()
        return ResultadoOrdem(ordem, fills=resultado.fills)

    # -- stops ------------------------------------------------------------------
    def _gatilho_atingido(self, ordem: Ordem) -> bool:
        precos = []
        if self.gatilho_stop in ("referencia", "ambos"):
            precos.append(self.referencia)
        if self.gatilho_stop in ("ultimo_preco", "ambos") \
                and self.livro.ultimo_preco is not None:
            precos.append(self.livro.ultimo_preco)
        return any(ordem.gatilho_atingido(p) for p in precos)

    def _disparar_stop(self, ordem: Ordem) -> ResultadoOrdem:
        if ordem in self.livro.stops:
            self.livro.stops.remove(ordem)
        self.trilha.registrar(
            self.passo, "stop_disparado", ordem.participante, ordem.id,
            f"stop {ordem.lado.value} disparado (stop={ordem.preco_stop}, "
            f"referência={self.referencia}, último={self.livro.ultimo_preco})")
        if ordem.tipo is TipoOrdem.STOP:
            base = (max(ordem.preco_stop, self.referencia)
                    if ordem.lado is Lado.COMPRA
                    else min(ordem.preco_stop, self.referencia))
            ordem.preco_protecao = self._protecao_mercado(ordem.lado, base)
        return self._casar(ordem)

    def _processar_stops(self) -> list[ResultadoOrdem]:
        if self._processando_stops:
            return []
        self._processando_stops = True
        resultados = []
        try:
            while True:
                disparaveis = [o for o in sorted(self.livro.stops,
                                                 key=lambda o: o.seq)
                               if self._gatilho_atingido(o)]
                if not disparaveis:
                    break
                resultados.append(self._disparar_stop(disparaveis[0]))
        finally:
            self._processando_stops = False
        return resultados

    # -- cancelamento e alteração ---------------------------------------------
    def cancelar_ordem(self, participante: str, ordem_id: int,
                       voluntario: bool = True) -> Ordem | None:
        ordem = self.livro.buscar(ordem_id)
        if ordem is None or ordem.participante != participante \
                or not ordem.aberta:
            return None
        estava_no_livro = ordem.status in (StatusOrdem.ABERTA,
                                           StatusOrdem.PARCIAL)
        cancelada = self.livro.cancelar(ordem_id)
        self.trilha.registrar(self.passo, "ordem_cancelada", participante,
                              ordem_id, cancelada.motivo,
                              restante=cancelada.restante)
        if voluntario and estava_no_livro and not ordem.provedor_casa:
            alerta = self.vigilancia.registrar_cancelamento(
                self.passo, participante, cancelada.restante)
            if alerta:
                self.trilha.registrar(self.passo, "alerta_vigilancia",
                                      participante, ordem_id, alerta.detalhe)
        return cancelada

    def alterar_ordem(self, participante: str, ordem_id: int,
                      novo_preco: float | None = None,
                      nova_quantidade: int | None = None) -> ResultadoOrdem:
        ordem = self.livro.buscar(ordem_id)
        if ordem is None or ordem.participante != participante \
                or ordem.status not in (StatusOrdem.ABERTA, StatusOrdem.PARCIAL):
            raise ValueError("só ordem limitada aberta pode ser alterada")
        if novo_preco is not None:
            if novo_preco <= 0 or not self._no_tick(novo_preco):
                raise ValueError("novo preço inválido ou fora do tick")
        if nova_quantidade is not None and nova_quantidade <= ordem.executada:
            raise ValueError("nova quantidade total precisa superar o executado")
        perde_prioridade = (
            (novo_preco is not None and novo_preco != ordem.preco)
            or (nova_quantidade is not None
                and nova_quantidade > ordem.quantidade))
        # Recheca margem/limite com o tamanho novo antes de mexer.
        qtd_total = nova_quantidade or ordem.quantidade
        preco_teste = novo_preco or ordem.preco
        restante_novo = qtd_total - ordem.executada
        if not ordem.provedor_casa:
            if restante_novo > self.risco.max_contratos_por_ordem:
                raise ValueError("restante acima do limite por ordem")
            if not self.clearing.pode_abrir(
                    participante, ordem.lado.sinal * restante_novo, preco_teste):
                raise ValueError("margem insuficiente para a ordem alterada")
        self.livro._remover(ordem)
        if novo_preco is not None:
            ordem.preco = novo_preco
        if nova_quantidade is not None:
            ordem.quantidade = nova_quantidade
            ordem.restante = restante_novo
        if perde_prioridade:
            ordem.seq = self.livro.proxima_seq()
        ordem.status = (StatusOrdem.PARCIAL if ordem.executada
                        else StatusOrdem.ABERTA)
        self.trilha.registrar(
            self.passo, "ordem_alterada", participante, ordem_id,
            f"preco={ordem.preco} quantidade={ordem.quantidade} "
            f"restante={ordem.restante} "
            f"prioridade={'nova' if perde_prioridade else 'mantida'}")
        # Ordem alterada pode cruzar o livro: casa como agressora.
        return self._casar(ordem)

    # -- provedores da casa no livro ---------------------------------------------
    def _cancelar_ordens_provedor(self, participante: str) -> None:
        for ordem in list(self.livro.ordens_abertas(participante)):
            self.livro.cancelar(ordem.id, motivo="refresh de cotação do provedor")
            self.trilha.registrar(self.passo, "ordem_cancelada", participante,
                                  ordem.id, "refresh de cotação do provedor")

    def _postar_cotacao(self, participante: str, bid: float, ask: float,
                        tamanho_bid: int, tamanho_ask: int,
                        apenas_varejo: bool = False) -> None:
        tick = self.contrato.tick
        melhor_bid = self.livro.melhor_bid()
        melhor_ask = self.livro.melhor_ask()
        # Provedor cota passivo: não cruza o livro público.
        if melhor_ask is not None:
            bid = min(bid, melhor_ask.preco - tick)
        if melhor_bid is not None:
            ask = max(ask, melhor_bid.preco + tick)
        bid = self.contrato.arredondar_tick(bid)
        ask = self.contrato.arredondar_tick(ask)
        conta = self.clearing.contas[participante]
        limite = self._limite_inventario_provedor(participante)
        for lado, preco, tamanho in ((Lado.COMPRA, bid, tamanho_bid),
                                     (Lado.VENDA, ask, tamanho_ask)):
            if tamanho <= 0 or preco <= 0 or bid >= ask:
                continue
            qtd = tamanho
            if limite is not None:
                espaco = (limite - conta.posicao if lado is Lado.COMPRA
                          else limite + conta.posicao)
                qtd = min(qtd, int(espaco))
            while qtd > 0 and not self.clearing.pode_abrir(
                    participante, lado.sinal * qtd, preco):
                qtd -= 1
            if qtd <= 0:
                continue
            ordem = self._nova_ordem(participante, lado, TipoOrdem.LIMITADA,
                                     qtd, preco, None, Validade.DAY,
                                     apenas_varejo=apenas_varejo,
                                     provedor_casa=True)
            self._enviar(ordem)

    def cotar_provedores(self) -> None:
        """Bots, AMM e RLP postam cotação identificada no livro."""
        if self.risco.pausado:
            return
        contas = self.clearing.contas
        # Cancela TODAS as cotações da casa antes de recotar: recotar um
        # provedor com a cotação velha de outro ainda no livro cruzaria
        # casa × casa e geraria alerta wash falso.
        for nome in [b.nome for b in self.bots] + ["amm", "rlp"]:
            self._cancelar_ordens_provedor(nome)
        for bot in self.bots:
            conta = contas[bot.nome]
            pnl = conta.patrimonio(self.referencia,
                                   self.contrato.lote) - bot.capital_inicial
            if not bot.verificar_limites(conta.posicao, pnl):
                continue
            cotacao = bot.cotacao(self.referencia, conta.posicao)
            if cotacao:
                self._postar_cotacao(bot.nome, cotacao[0], cotacao[1],
                                     int(bot.tamanho), int(bot.tamanho))
        bid, ask = self.amm.cotacao(self.referencia, contas["amm"].posicao)
        self._postar_cotacao("amm", bid, ask, 10, 10)
        if self.rlp.ativo:
            melhor_bid = self.livro.melhor_bid()
            melhor_ask = self.livro.melhor_ask()
            base_bid = melhor_bid.preco if melhor_bid else self.referencia * 0.997
            base_ask = melhor_ask.preco if melhor_ask else self.referencia * 1.003
            bid_rlp = self.rlp.preco_para_varejo("venda", base_bid, base_ask)
            ask_rlp = self.rlp.preco_para_varejo("compra", base_bid, base_ask)
            self._postar_cotacao("rlp", bid_rlp, ask_rlp,
                                 int(self.rlp.tamanho_max),
                                 int(self.rlp.tamanho_max),
                                 apenas_varejo=True)

    def kill_switch_bot(self, nome: str, motivo: str = "manual") -> None:
        bot = next(b for b in self.bots if b.nome == nome)
        bot.kill_switch(motivo)
        self._cancelar_ordens_provedor(nome)
        self.trilha.registrar(self.passo, "pausa", nome, None,
                              f"kill switch do bot: {motivo}")

    # -- relógio, referência, sessão ---------------------------------------------
    def atualizar_referencia(self, nova_referencia: float) -> dict:
        self.passo += 1
        anterior = self.referencia
        self.referencia = nova_referencia
        # Cotação da casa vale para a referência em que foi postada:
        # referência mudou, cotação velha expira (nada de arbitragem
        # contra preço morto) e provedor recota ao redor da nova.
        for nome in [b.nome for b in self.bots] + ["amm", "rlp"]:
            self._cancelar_ordens_provedor(nome)
        if self.risco.verificar_salto(anterior, nova_referencia):
            self.trilha.registrar(self.passo, "pausa", "", None,
                                  self.risco.motivo_pausa)
            self.clearing.marcar_a_mercado(nova_referencia)
            eventos = self._liquidar_e_cancelar(nova_referencia)
            self.risco.retomar()
            return {"pausa": True, "liquidacoes": len(eventos),
                    "stops_disparados": 0}
        self.cotar_provedores()
        stops = self._processar_stops()
        self.clearing.marcar_a_mercado(nova_referencia)
        if self.contrato.tipo is TipoContrato.PERPETUO:
            marca = self.livro.ultimo_preco or nova_referencia
            self.clearing.aplicar_funding(marca, nova_referencia)
        for bot in self.bots:
            conta = self.clearing.contas[bot.nome]
            pnl = conta.patrimonio(nova_referencia,
                                   self.contrato.lote) - bot.capital_inicial
            if bot.ativo and not bot.verificar_limites(conta.posicao, pnl):
                self._cancelar_ordens_provedor(bot.nome)
        eventos = self._liquidar_e_cancelar(nova_referencia)
        return {"pausa": False, "liquidacoes": len(eventos),
                "stops_disparados": len(stops)}

    def _liquidar_e_cancelar(self, marca: float):
        eventos = self.clearing.liquidar_quem_furou(marca)
        for evento in eventos:
            self.trilha.registrar(
                self.passo, "liquidacao", evento.conta, None,
                f"posição {evento.posicao_fechada} liquidada na marca "
                f"{marca}; coberto pelo fundo: R$ {evento.coberto_pelo_fundo:,.2f}")
            for ordem in list(self.livro.ordens_abertas(evento.conta)):
                self.livro.cancelar(ordem.id,
                                    motivo="cancelada após liquidação da conta")
                self.trilha.registrar(self.passo, "ordem_cancelada",
                                      evento.conta, ordem.id,
                                      "cancelada após liquidação da conta")
        return eventos

    def encerrar_sessao(self) -> dict:
        expiradas = self.livro.expirar_dia()
        for ordem in expiradas:
            self.trilha.registrar(self.passo, "ordem_cancelada",
                                  ordem.participante, ordem.id, ordem.motivo)
        self.clearing.marcar_a_mercado(self.referencia)
        eventos = self._liquidar_e_cancelar(self.referencia)
        self.trilha.registrar(self.passo, "sessao", "", None,
                              f"sessão encerrada; {len(expiradas)} ordens DAY expiradas")
        return {"expiradas": len(expiradas), "liquidacoes": len(eventos)}

    # -- relatório ----------------------------------------------------------------
    def market_data(self) -> dict:
        return self.livro.market_data()

    def resumo(self, nome: str, caixa_inicial: float) -> ResultadoCenarioV1:
        negocios = self.livro.negocios
        resultado = ResultadoCenarioV1(
            nome=nome, negocios=len(negocios),
            volume_contratos=sum(n.contratos for n in negocios),
            volume_entre_participantes=sum(
                n.contratos for n in negocios if n.entre_participantes),
            volume_com_casa=sum(n.contratos for n in negocios
                                if n.envolve_casa),
            ultimo_preco=self.livro.ultimo_preco,
            vwap_sessao=self.livro.vwap_sessao,
            liquidacoes=len(self.clearing.liquidacoes),
            alertas=[f"{a.tipo}: {a.detalhe}" for a in self.vigilancia.alertas],
            bots_desligados=[f"{b.nome} ({b.motivo_desligamento})"
                             for b in self.bots if not b.ativo],
            caixa_total_inicial=caixa_inicial,
            caixa_total_final=self.clearing.caixa_total(),
            fundo_garantia=self.clearing.fundo_garantia,
            profundidade=self.livro.profundidade())
        dados = self.market_data()
        resultado.melhor_bid = dados["melhor_bid"]
        resultado.melhor_ask = dados["melhor_ask"]
        resultado.stops_disparados = len(self.trilha.por_tipo("stop_disparado"))
        for nome_conta, conta in self.clearing.contas.items():
            pnl = (conta.patrimonio(self.referencia, self.contrato.lote)
                   - self._capital_inicial.get(nome_conta, conta.caixa))
            resultado.pnl_por_tipo[conta.tipo] = (
                resultado.pnl_por_tipo.get(conta.tipo, 0.0) + pnl)
        return resultado
