"""Mesa ARM v2 em simulação: spreads, leilões e liquidez sob demanda.

A v2 liga vários contratos (mesmo produto em elos/praças/vencimentos
diferentes, referências simuladas correlacionadas), cada um com seu
livro e clearing da v1, e adiciona por cima:

- ordem de spread atômica contra os livros das pernas (tudo ou nada),
  com margem de compensação parcial (haircut) e piso de stress;
- leilões de abertura/fechamento/volatilidade a preço único, com a
  negociação contínua pausada durante a coleta;
- RFQ com cotação firme e validade, block trade registrado dentro de
  banda da referência e publicado com atraso declarado;
- funding dinâmico com teto e transferência soma-zero;
- margem de portfólio por cenários de stress escritos;
- vigilância/trilha estendidas: spread, leilão, RFQ e block na trilha;
  alerta de block fora da banda e de RFQ sem competição.

Capital simulado é depositado por contrato (conta em cada clearing);
patrimônio e margem de portfólio agregam as contas do participante.
SIMULAÇÃO: sem dinheiro real, sem token, sem participante real.
"""
from dataclasses import dataclass

from .bots import BotMarketMaker
from .contrato import Contrato, TipoContrato
from .leilao import (ResultadoLeilao, TipoLeilao, alocar, destino_do_resto,
                     preco_de_equilibrio)
from .mesa_v1 import MesaV1, ResultadoOrdem, TIPOS_CASA
from .ordens import Lado, Negocio, StatusOrdem, TipoOrdem, Validade
from .rfq import BlockTrade, CotacaoRFQ, RFQ, StatusRFQ
from .risco_v2 import (CenarioStress, ResultadoStressConta,
                       cenarios_stress_padrao, margem_portfolio,
                       taxa_funding_dinamica)
from .spreads import (DefinicaoSpread, ResultadoSpread, TipoSpread,
                      margem_isolada_pernas, margem_spread)
from .vigilancia import TrilhaAuditoria, Vigilancia


def contratos_padrao_v2() -> list[tuple[Contrato, float, float]]:
    """(contrato, referência simulada inicial, beta ao choque comum)."""
    return [
        (Contrato("ACAI-PRODUTOR-PERP", "acai", "Belém-PA", "produtor",
                  TipoContrato.PERPETUO), 18.00, 1.0),
        (Contrato("ACAI-VAREJO-PERP", "acai", "Belém-PA", "varejo",
                  TipoContrato.PERPETUO), 25.00, 0.8),
        (Contrato("ACAI-PRODUTOR-MACAPA-PERP", "acai", "Macapá-AP",
                  "produtor", TipoContrato.PERPETUO), 16.50, 1.1),
        (Contrato("ACAI-PRODUTOR-FUT-SAFRA", "acai", "Belém-PA", "produtor",
                  TipoContrato.FUTURO, vencimento="2027-03-31"), 19.20, 0.9),
    ]


def spreads_padrao_v2() -> list[DefinicaoSpread]:
    return [
        DefinicaoSpread("ACAI-VAREJO-PRODUTOR", "ACAI-VAREJO-PERP",
                        "ACAI-PRODUTOR-PERP", TipoSpread.ENTRE_ELOS),
        DefinicaoSpread("ACAI-PRODUTOR-BELEM-MACAPA", "ACAI-PRODUTOR-PERP",
                        "ACAI-PRODUTOR-MACAPA-PERP", TipoSpread.ENTRE_PRACAS),
        DefinicaoSpread("ACAI-CALENDARIO-FUT-PERP",
                        "ACAI-PRODUTOR-FUT-SAFRA", "ACAI-PRODUTOR-PERP",
                        TipoSpread.CALENDARIO),
    ]


@dataclass
class _LeilaoAtivo:
    tipo: TipoLeilao
    ordens: list


class MesaV2:
    def __init__(self, semente: int = 42, banda_block_pct: float = 0.05,
                 min_contratos_block: int = 20,
                 atraso_publicacao_block: int = 2):
        self.semente = semente
        self.mesas: dict[str, MesaV1] = {}
        self.betas: dict[str, float] = {}
        self.spreads: dict[str, DefinicaoSpread] = {}
        self.trilha = TrilhaAuditoria()
        self.vigilancia = Vigilancia()
        self.passo = 0                       # relógio lógico da v2
        self.banda_block_pct = banda_block_pct
        self.min_contratos_block = min_contratos_block
        self.atraso_publicacao_block = atraso_publicacao_block
        self._leiloes: dict[str, _LeilaoAtivo] = {}
        self.rfqs: dict[int, RFQ] = {}
        self.blocks: list[BlockTrade] = []
        self._proximo_rfq = 0
        self._proximo_block = 0

    # -- montagem -------------------------------------------------------------
    def adicionar_contrato(self, contrato: Contrato, referencia: float,
                           beta: float = 1.0) -> MesaV1:
        mesa = MesaV1(contrato, semente=self.semente,
                      referencia_inicial=referencia)
        self.mesas[contrato.simbolo] = mesa
        self.betas[contrato.simbolo] = beta
        return mesa

    def montar_padrao(self) -> None:
        for contrato, referencia, beta in contratos_padrao_v2():
            mesa = self.adicionar_contrato(contrato, referencia, beta)
            mesa.abrir_participante("amm", 300_000.0, tipo="amm")
            mesa.clearing.conta_liquidacao = "amm"
            mesa.abrir_participante("rlp", 100_000.0, tipo="rlp")
            mesa.adicionar_bot(BotMarketMaker(
                "bot_alfa", spread_bps=60, tamanho=6, limite_inventario=70),
                150_000.0)
            mesa.adicionar_bot(BotMarketMaker(
                "bot_beta", spread_bps=90, tamanho=10, limite_inventario=100),
                150_000.0)
            mesa.adicionar_bot(BotMarketMaker(
                "bot_gama", spread_bps=140, tamanho=4, limite_inventario=40,
                limite_perda=8_000.0), 150_000.0)
            mesa.abrir_participante("produtor_01", 200_000.0, tipo="produtor")
            mesa.abrir_participante("cooperativa_01", 400_000.0,
                                    tipo="cooperativa")
            mesa.abrir_participante("industria_01", 800_000.0, tipo="industria")
            mesa.abrir_participante("especulador_01", 300_000.0,
                                    tipo="especulador")
            for i in range(1, 5):
                mesa.abrir_participante(f"varejo_{i:02d}", 30_000.0,
                                        tipo="varejo")
        for definicao in spreads_padrao_v2():
            self.spreads[definicao.nome] = definicao

    def abrir_participante_todos(self, nome: str, capital_por_contrato: float,
                                 tipo: str,
                                 grupo_economico: str | None = None) -> None:
        for mesa in self.mesas.values():
            mesa.abrir_participante(nome, capital_por_contrato, tipo=tipo,
                                    grupo_economico=grupo_economico)

    # -- utilidades -------------------------------------------------------------
    def mesa(self, simbolo: str) -> MesaV1:
        return self.mesas[simbolo]

    def referencias(self) -> dict[str, float]:
        return {s: m.referencia for s, m in self.mesas.items()}

    def caixa_total(self) -> float:
        return sum(m.clearing.caixa_total() for m in self.mesas.values())

    def posicoes(self, participante: str) -> dict[str, float]:
        return {s: m.clearing.contas[participante].posicao
                for s, m in self.mesas.items()
                if participante in m.clearing.contas}

    def patrimonio(self, participante: str) -> float:
        total = 0.0
        for mesa in self.mesas.values():
            conta = mesa.clearing.contas.get(participante)
            if conta is not None:
                total += conta.patrimonio(mesa.referencia,
                                          mesa.contrato.lote)
        return total

    def margem_isolada(self, participante: str) -> float:
        total = 0.0
        for mesa in self.mesas.values():
            conta = mesa.clearing.contas.get(participante)
            if conta is not None:
                total += mesa.contrato.margem_inicial(mesa.referencia,
                                                      conta.posicao)
        return total

    def _registrar_negocio_fora_do_livro(self, mesa: MesaV1, comprador: str,
                                         vendedor: str, contratos: int,
                                         preco: float, origem: str) -> Negocio:
        """RFQ/block/leilão: liquida no clearing e entra no market data."""
        mesa.clearing.negociar(comprador, vendedor, float(contratos), preco)
        mesa.livro._seq_negocio += 1
        negocio = Negocio(
            seq=mesa.livro._seq_negocio, comprador=comprador,
            vendedor=vendedor,
            tipo_comprador=mesa.clearing.contas[comprador].tipo,
            tipo_vendedor=mesa.clearing.contas[vendedor].tipo,
            contratos=contratos, preco=preco, ordem_compra_id=0,
            ordem_venda_id=0, passo=mesa.passo)
        mesa.livro.ultimo_preco = preco
        mesa.livro.volume_sessao += contratos
        mesa.livro._soma_preco_volume += preco * contratos
        mesa.livro.negocios.append(negocio)
        self.trilha.registrar(
            self.passo, "fill", comprador, None,
            f"{origem} {mesa.contrato.simbolo}: {contratos} contratos a "
            f"R$ {preco:.2f} (comprador {comprador}, vendedor {vendedor})",
            simbolo=mesa.contrato.simbolo, preco=preco, contratos=contratos)
        return negocio

    # -- negociação contínua delegada à v1 --------------------------------------
    def enviar_ordem(self, simbolo: str, participante: str, lado,
                     tipo, quantidade: int, preco: float | None = None,
                     preco_stop: float | None = None,
                     validade=Validade.GTC) -> ResultadoOrdem:
        mesa = self.mesa(simbolo)
        if simbolo in self._leiloes:
            ordem = mesa._nova_ordem(participante, Lado(lado), TipoOrdem(tipo),
                                     quantidade, preco, preco_stop,
                                     Validade(validade))
            ordem.status = StatusOrdem.REJEITADA
            ordem.motivo = (f"negociação contínua pausada: leilão de "
                            f"{self._leiloes[simbolo].tipo.value} em coleta")
            self.trilha.registrar(self.passo, "ordem_rejeitada", participante,
                                  ordem.id, ordem.motivo, simbolo=simbolo)
            return ResultadoOrdem(ordem, rejeitada=True, motivo=ordem.motivo)
        return mesa.enviar_ordem(participante, lado, tipo, quantidade,
                                 preco=preco, preco_stop=preco_stop,
                                 validade=validade)

    def cotar_provedores(self, simbolo: str | None = None) -> None:
        for s, mesa in self.mesas.items():
            if simbolo is None or s == simbolo:
                if s not in self._leiloes:
                    mesa.cotar_provedores()

    def atualizar_referencia(self, simbolo: str, nova: float) -> dict:
        return self.mesa(simbolo).atualizar_referencia(nova)

    def atualizar_referencias_correlacionadas(
            self, choque_comum_pct: float,
            idiossincratico: dict[str, float] | None = None) -> dict[str, float]:
        """Referências simuladas andam juntas (beta) + choque próprio."""
        idiossincratico = idiossincratico or {}
        novas = {}
        for simbolo, mesa in self.mesas.items():
            variacao = (self.betas[simbolo] * choque_comum_pct
                        + idiossincratico.get(simbolo, 0.0))
            novas[simbolo] = round(mesa.referencia * (1 + variacao), 2)
            mesa.atualizar_referencia(novas[simbolo])
        self.trilha.registrar(
            self.passo, "referencias", "", None,
            f"choque comum {choque_comum_pct:.2%}; novas referências "
            f"simuladas: {novas}")
        return novas

    def avancar_relogio(self, passos: int = 1) -> list[RFQ]:
        self.passo += passos
        expiradas = []
        for rfq in self.rfqs.values():
            if rfq.status is StatusRFQ.ABERTA and self.passo > rfq.expira_em_passo:
                rfq.status = StatusRFQ.EXPIRADA
                rfq.motivo = "prazo da RFQ vencido sem aceite"
                expiradas.append(rfq)
                self.trilha.registrar(self.passo, "rfq_expirada",
                                      rfq.solicitante, None,
                                      f"RFQ {rfq.id} expirada", rfq_id=rfq.id)
                if len(rfq.cotacoes) < 2:
                    alerta = self.vigilancia.registrar_alerta(
                        self.passo, "rfq_sem_competicao", rfq.solicitante,
                        f"RFQ {rfq.id} expirou com {len(rfq.cotacoes)} "
                        f"cotação(ões) — preço não foi testado por competição")
                    self.trilha.registrar(self.passo, "alerta_vigilancia",
                                          rfq.solicitante, None, alerta.detalhe)
        return expiradas

    # -- spread atômico -----------------------------------------------------------
    def _plano_execucao(self, mesa: MesaV1, participante: str, lado: Lado,
                        contratos: int) -> list[tuple] | None:
        """[(ordem descansando, qtd, preço)] para executar tudo, ou None."""
        mesa.livro._ordenar()
        opostas = (mesa.livro.vendas if lado is Lado.COMPRA
                   else mesa.livro.compras)
        grupo = mesa._grupo(participante)
        tipo = mesa._tipo(participante)
        plano, falta = [], contratos
        for descansando in opostas:
            if falta == 0:
                break
            if not descansando.aberta:
                continue
            if descansando.grupo_economico == grupo:
                continue
            if descansando.apenas_varejo and tipo != "varejo":
                continue
            qtd = min(falta, descansando.restante)
            plano.append((descansando, qtd, descansando.preco))
            falta -= qtd
        return plano if falta == 0 else None

    def executar_spread(self, nome_spread: str, participante: str,
                        lado: str, contratos: int,
                        preco_limite: float) -> ResultadoSpread:
        """Compra/vende o spread A−B atomicamente contra os livros das pernas.

        Tudo ou nada: liquidez, limite de preço do spread, margem de
        compensação e piso de stress são checados ANTES de qualquer
        perna executar; se algo falha, nenhuma perna anda.
        """
        definicao = self.spreads[nome_spread]
        resultado = ResultadoSpread(False, nome_spread, participante, lado,
                                    contratos)
        if lado not in ("compra", "venda") or contratos <= 0:
            resultado.motivo = "lado precisa ser compra/venda e contratos > 0"
            return resultado
        mesa_a = self.mesa(definicao.simbolo_perna_a)
        mesa_b = self.mesa(definicao.simbolo_perna_b)
        if (definicao.simbolo_perna_a in self._leiloes
                or definicao.simbolo_perna_b in self._leiloes):
            resultado.motivo = "perna em leilão: spread pausado"
            return resultado
        lado_a = Lado.COMPRA if lado == "compra" else Lado.VENDA
        lado_b = lado_a.oposto
        plano_a = self._plano_execucao(mesa_a, participante, lado_a, contratos)
        plano_b = self._plano_execucao(mesa_b, participante, lado_b, contratos)
        if plano_a is None or plano_b is None:
            falta = ("perna A" if plano_a is None else "perna B")
            resultado.motivo = (f"liquidez insuficiente na {falta} para "
                                f"{contratos} contratos — nada executou "
                                f"(atomicidade)")
            self.trilha.registrar(self.passo, "spread_rejeitado",
                                  participante, None, resultado.motivo,
                                  spread=nome_spread)
            return resultado
        vwap_a = sum(p * q for _, q, p in plano_a) / contratos
        vwap_b = sum(p * q for _, q, p in plano_b) / contratos
        preco_spread = definicao.preco_spread(vwap_a, vwap_b)
        if lado == "compra" and preco_spread > preco_limite:
            resultado.motivo = (f"spread executável R$ {preco_spread:.2f} "
                                f"acima do limite R$ {preco_limite:.2f}")
            return resultado
        if lado == "venda" and preco_spread < preco_limite:
            resultado.motivo = (f"spread executável R$ {preco_spread:.2f} "
                                f"abaixo do limite R$ {preco_limite:.2f}")
            return resultado
        # Margem: compensação parcial + piso de stress do portfólio depois.
        exigida = margem_spread(definicao, mesa_a.contrato, mesa_b.contrato,
                                vwap_a, vwap_b, contratos)
        isolada = margem_isolada_pernas(mesa_a.contrato, mesa_b.contrato,
                                        vwap_a, vwap_b, contratos)
        posicoes_depois = self.posicoes(participante)
        posicoes_depois[definicao.simbolo_perna_a] = (
            posicoes_depois.get(definicao.simbolo_perna_a, 0)
            + lado_a.sinal * contratos)
        posicoes_depois[definicao.simbolo_perna_b] = (
            posicoes_depois.get(definicao.simbolo_perna_b, 0)
            + lado_b.sinal * contratos)
        margem_port_depois, _ = margem_portfolio(
            posicoes_depois, self.referencias(),
            {s: m.contrato.lote for s, m in self.mesas.items()},
            {s: m.contrato.margem_inicial_pct for s, m in self.mesas.items()},
            self._cenarios_padrao())
        resultado.margem_exigida = exigida
        resultado.margem_isolada = isolada
        resultado.margem_portfolio_depois = margem_port_depois
        if self.patrimonio(participante) < max(exigida, margem_port_depois):
            resultado.motivo = ("patrimônio abaixo da margem do spread / "
                                "piso de stress do portfólio")
            return resultado
        # Pré-checagem por perna/contraparte: garante que o IOC das pernas
        # não falha no meio (atomicidade de verdade, não torcida).
        for mesa, lado_perna, plano in ((mesa_a, lado_a, plano_a),
                                        (mesa_b, lado_b, plano_b)):
            if contratos > mesa.risco.max_contratos_por_ordem:
                resultado.motivo = "contratos acima do limite por ordem da perna"
                return resultado
            pior_preco = (max(p for _, _, p in plano) if lado_perna is Lado.COMPRA
                          else min(p for _, _, p in plano))
            if not mesa.clearing.pode_abrir(participante,
                                            lado_perna.sinal * contratos,
                                            pior_preco):
                resultado.motivo = (f"margem da conta na perna "
                                    f"{mesa.contrato.simbolo} insuficiente")
                return resultado
            for descansando, qtd, preco in plano:
                contraparte = descansando.participante
                if not mesa.clearing.pode_abrir(
                        contraparte, descansando.lado.sinal * qtd, preco):
                    resultado.motivo = ("contraparte da perna sem margem "
                                        "para o fill")
                    return resultado
                limite_inv = mesa._limite_inventario_provedor(contraparte)
                if limite_inv is not None:
                    pos = mesa.clearing.contas[contraparte].posicao
                    if abs(pos + descansando.lado.sinal * qtd) > limite_inv:
                        resultado.motivo = ("provedor da perna no limite de "
                                            "inventário")
                        return resultado
        # Executa as duas pernas como IOC limitada no pior preço do plano.
        fills = []
        for mesa, lado_perna, plano in ((mesa_a, lado_a, plano_a),
                                        (mesa_b, lado_b, plano_b)):
            pior_preco = (max(p for _, _, p in plano)
                          if lado_perna is Lado.COMPRA
                          else min(p for _, _, p in plano))
            ordem_resultado = mesa.enviar_ordem(
                participante, lado_perna, TipoOrdem.LIMITADA, contratos,
                preco=pior_preco, validade=Validade.IOC)
            executado = sum(f.contratos for f in ordem_resultado.fills)
            if executado != contratos:  # não deveria acontecer pós-pré-checagem
                raise RuntimeError(
                    f"spread quebrou atomicidade na perna "
                    f"{mesa.contrato.simbolo}: {executado}/{contratos}")
            fills.extend(ordem_resultado.fills)
        resultado.executado = True
        resultado.preco_spread = preco_spread
        resultado.preco_perna_a = vwap_a
        resultado.preco_perna_b = vwap_b
        resultado.fills = fills
        resultado.motivo = "executado atomicamente nas duas pernas"
        self.trilha.registrar(
            self.passo, "spread_executado", participante, None,
            f"{lado} {contratos} × {nome_spread} a spread R$ "
            f"{preco_spread:.2f} (A R$ {vwap_a:.2f}, B R$ {vwap_b:.2f}); "
            f"margem R$ {exigida:,.2f} vs isolada R$ {isolada:,.2f}",
            spread=nome_spread, preco_spread=preco_spread)
        return resultado

    # -- leilões ------------------------------------------------------------------
    def abrir_leilao(self, simbolo: str, tipo: TipoLeilao | str) -> None:
        if simbolo in self._leiloes:
            raise ValueError(f"já há leilão em coleta em {simbolo}")
        mesa = self.mesa(simbolo)
        # Cotação da casa expira; ordens de participantes descansando
        # migram para a coleta (não ficam para trás no livro congelado).
        for nome in [b.nome for b in mesa.bots] + ["amm", "rlp"]:
            mesa._cancelar_ordens_provedor(nome)
        migradas = [o for o in mesa.livro.compras + mesa.livro.vendas
                    if o.aberta]
        mesa.livro.compras = []
        mesa.livro.vendas = []
        self._leiloes[simbolo] = _LeilaoAtivo(TipoLeilao(tipo), migradas)
        self.trilha.registrar(
            self.passo, "leilao_aberto", "", None,
            f"leilão de {TipoLeilao(tipo).value} em {simbolo}: contínua "
            f"pausada, {len(migradas)} ordens migradas do livro",
            simbolo=simbolo)

    def enviar_ordem_leilao(self, simbolo: str, participante: str, lado,
                            tipo, quantidade: int,
                            preco: float | None = None,
                            validade=Validade.GTC) -> ResultadoOrdem:
        if simbolo not in self._leiloes:
            raise ValueError(f"sem leilão em coleta em {simbolo}")
        mesa = self.mesa(simbolo)
        ordem = mesa._nova_ordem(participante, Lado(lado), TipoOrdem(tipo),
                                 quantidade, preco, None, Validade(validade))
        motivo = ""
        if ordem.tipo not in (TipoOrdem.LIMITADA, TipoOrdem.MERCADO):
            motivo = "leilão aceita só ordem limitada ou a mercado"
        elif ordem.validade is Validade.FOK:
            motivo = "FOK não entra no leilão nesta v2"
        elif quantidade <= 0:
            motivo = "quantidade precisa ser positiva"
        elif ordem.tipo is TipoOrdem.LIMITADA and (
                preco is None or preco <= 0 or not mesa._no_tick(preco)):
            motivo = "ordem limitada do leilão exige preço positivo no tick"
        elif quantidade > mesa.risco.max_contratos_por_ordem:
            motivo = "quantidade acima do limite por ordem"
        else:
            # Margem contando tudo que o participante já pôs na coleta.
            na_coleta = sum(o.lado.sinal * o.restante
                            for o in self._leiloes[simbolo].ordens
                            if o.participante == participante
                            and o.lado is ordem.lado)
            preco_teste = preco or mesa.referencia
            if not mesa.clearing.pode_abrir(
                    participante, ordem.lado.sinal * quantidade + na_coleta,
                    preco_teste):
                motivo = "margem inicial insuficiente para a ordem do leilão"
        if motivo:
            ordem.status = StatusOrdem.REJEITADA
            ordem.motivo = motivo
            self.trilha.registrar(self.passo, "ordem_rejeitada", participante,
                                  ordem.id, motivo, simbolo=simbolo)
            return ResultadoOrdem(ordem, rejeitada=True, motivo=motivo)
        ordem.status = StatusOrdem.ABERTA
        self._leiloes[simbolo].ordens.append(ordem)
        self.trilha.registrar(
            self.passo, "ordem_leilao", participante, ordem.id,
            f"{ordem.tipo.value} {ordem.lado.value} {quantidade} "
            f"preco={preco} no leilão de "
            f"{self._leiloes[simbolo].tipo.value}", simbolo=simbolo)
        return ResultadoOrdem(ordem)

    def executar_leilao(self, simbolo: str) -> ResultadoLeilao:
        if simbolo not in self._leiloes:
            raise ValueError(f"sem leilão em coleta em {simbolo}")
        leilao = self._leiloes.pop(simbolo)
        mesa = self.mesa(simbolo)
        preco, volume, demanda, oferta = preco_de_equilibrio(
            leilao.ordens, mesa.referencia)
        resultado = ResultadoLeilao(leilao.tipo, simbolo, preco, volume,
                                    demanda_no_equilibrio=demanda,
                                    oferta_no_equilibrio=oferta)
        if preco is None:
            resultado.motivo = ("sem cruzamento: leilão sem negócio não "
                                "produz marca")
            alerta = self.vigilancia.registrar_alerta(
                self.passo, "leilao_sem_negocio", "",
                f"leilão de {leilao.tipo.value} em {simbolo} sem "
                f"cruzamento — nenhuma marca publicada")
            self.trilha.registrar(self.passo, "alerta_vigilancia", "", None,
                                  alerta.detalhe, simbolo=simbolo)
        else:
            alocacoes = alocar(leilao.ordens, preco)
            resultado.alocacoes = alocacoes
            resultado.volume = sum(a.contratos for a in alocacoes)
            for alocacao in alocacoes:
                self._registrar_negocio_fora_do_livro(
                    mesa, alocacao.ordem_compra.participante,
                    alocacao.ordem_venda.participante, alocacao.contratos,
                    preco, f"leilão de {leilao.tipo.value}")
                for ordem in (alocacao.ordem_compra, alocacao.ordem_venda):
                    ordem.restante -= alocacao.contratos
                    ordem.executada += alocacao.contratos
            resultado.motivo = (f"preço único de equilíbrio R$ {preco:.2f}, "
                                f"volume {resultado.volume}")
        # Destino do resto: limitada GTC/DAY volta ao livro; resto expira.
        for ordem in leilao.ordens:
            if ordem.restante == 0:
                ordem.status = StatusOrdem.EXECUTADA
                continue
            resultado.nao_executadas.append(ordem)
            if destino_do_resto(ordem) == "livro":
                ordem.status = (StatusOrdem.PARCIAL if ordem.executada
                                else StatusOrdem.ABERTA)
                lista = (mesa.livro.compras if ordem.lado is Lado.COMPRA
                         else mesa.livro.vendas)
                lista.append(ordem)
            else:
                ordem.status = StatusOrdem.EXPIRADA
                ordem.motivo = "resto de ordem a mercado/IOC expira no leilão"
        mesa.livro._ordenar()
        self.trilha.registrar(self.passo, "leilao_executado", "", None,
                              f"{simbolo}: {resultado.motivo}",
                              simbolo=simbolo, preco=preco)
        return resultado

    # -- RFQ -----------------------------------------------------------------------
    def criar_rfq(self, solicitante: str, simbolo: str, lado: str,
                  contratos: int, prazo_passos: int = 3) -> RFQ:
        if lado not in ("compra", "venda") or contratos <= 0:
            raise ValueError("RFQ exige lado compra/venda e contratos > 0")
        if simbolo in self._leiloes:
            raise ValueError("contrato em leilão: RFQ pausada")
        self._proximo_rfq += 1
        rfq = RFQ(id=self._proximo_rfq, solicitante=solicitante,
                  simbolo=simbolo, lado=lado, contratos=contratos,
                  passo_criacao=self.passo,
                  expira_em_passo=self.passo + prazo_passos)
        self.rfqs[rfq.id] = rfq
        self.trilha.registrar(
            self.passo, "rfq_criada", solicitante, None,
            f"RFQ {rfq.id}: {lado} {contratos} × {simbolo}, prazo até o "
            f"passo {rfq.expira_em_passo}", rfq_id=rfq.id)
        return rfq

    def responder_rfq(self, provedor: str, rfq_id: int, preco: float,
                      validade_passos: int = 2) -> CotacaoRFQ:
        rfq = self.rfqs[rfq_id]
        mesa = self.mesa(rfq.simbolo)
        if rfq.status is not StatusRFQ.ABERTA or self.passo > rfq.expira_em_passo:
            raise ValueError("RFQ não está aberta para cotação")
        if provedor == rfq.solicitante or (
                mesa._grupo(provedor) == mesa._grupo(rfq.solicitante)):
            raise ValueError("provedor precisa ser de outro grupo econômico")
        if preco <= 0 or not mesa._no_tick(preco):
            raise ValueError("cotação RFQ exige preço positivo no tick")
        cotacao = CotacaoRFQ(
            provedor=provedor, tipo_provedor=mesa._tipo(provedor),
            preco=preco, passo=self.passo,
            valida_ate_passo=min(rfq.expira_em_passo,
                                 self.passo + validade_passos))
        rfq.cotacoes.append(cotacao)
        self.trilha.registrar(
            self.passo, "rfq_cotacao", provedor, None,
            f"RFQ {rfq.id}: {provedor} ({cotacao.tipo_provedor}) cota "
            f"R$ {preco:.2f}, válida até o passo {cotacao.valida_ate_passo}",
            rfq_id=rfq.id)
        return cotacao

    def aceitar_rfq(self, rfq_id: int,
                    provedor: str | None = None) -> dict:
        rfq = self.rfqs[rfq_id]
        mesa = self.mesa(rfq.simbolo)
        if rfq.status is not StatusRFQ.ABERTA or self.passo > rfq.expira_em_passo:
            if rfq.status is StatusRFQ.ABERTA:
                rfq.status = StatusRFQ.EXPIRADA
                rfq.motivo = "aceite depois do prazo: RFQ expirada não executa"
            self.trilha.registrar(self.passo, "rfq_expirada", rfq.solicitante,
                                  None, f"RFQ {rfq.id}: {rfq.motivo}",
                                  rfq_id=rfq.id)
            return {"executado": False, "motivo": rfq.motivo or "RFQ fechada"}
        validas = [c for c in rfq.cotacoes
                   if c.valida_ate_passo >= self.passo]
        if provedor is not None:
            cotacao = next((c for c in validas if c.provedor == provedor),
                           None)
        else:
            cotacao = rfq.melhor_cotacao(self.passo)
        if cotacao is None:
            return {"executado": False,
                    "motivo": "sem cotação válida para aceitar"}
        if len(validas) < 2:
            alerta = self.vigilancia.registrar_alerta(
                self.passo, "rfq_sem_competicao", rfq.solicitante,
                f"RFQ {rfq.id} executada com {len(validas)} cotação(ões) — "
                f"preço não testado por competição")
            self.trilha.registrar(self.passo, "alerta_vigilancia",
                                  rfq.solicitante, None, alerta.detalhe)
        sinal_solicitante = 1 if rfq.lado == "compra" else -1
        if not mesa.clearing.pode_abrir(rfq.solicitante,
                                        sinal_solicitante * rfq.contratos,
                                        cotacao.preco):
            return {"executado": False,
                    "motivo": "solicitante sem margem para a RFQ"}
        if not mesa.clearing.pode_abrir(cotacao.provedor,
                                        -sinal_solicitante * rfq.contratos,
                                        cotacao.preco):
            return {"executado": False, "motivo": "provedor sem margem"}
        limite_inv = mesa._limite_inventario_provedor(cotacao.provedor)
        if limite_inv is not None:
            pos = mesa.clearing.contas[cotacao.provedor].posicao
            if abs(pos - sinal_solicitante * rfq.contratos) > limite_inv:
                return {"executado": False,
                        "motivo": "provedor no limite de inventário"}
        comprador, vendedor = ((rfq.solicitante, cotacao.provedor)
                               if rfq.lado == "compra"
                               else (cotacao.provedor, rfq.solicitante))
        self._registrar_negocio_fora_do_livro(
            mesa, comprador, vendedor, rfq.contratos, cotacao.preco,
            f"RFQ {rfq.id}")
        rfq.status = StatusRFQ.EXECUTADA
        rfq.provedor_executado = cotacao.provedor
        rfq.preco_executado = cotacao.preco
        self.trilha.registrar(
            self.passo, "rfq_executada", rfq.solicitante, None,
            f"RFQ {rfq.id} executada com {cotacao.provedor} a "
            f"R$ {cotacao.preco:.2f}", rfq_id=rfq.id)
        return {"executado": True, "provedor": cotacao.provedor,
                "preco": cotacao.preco, "contratos": rfq.contratos,
                "cotacoes_validas": len(validas)}

    # -- block trade -----------------------------------------------------------------
    def registrar_block(self, comprador: str, vendedor: str, simbolo: str,
                        contratos: int, preco: float,
                        atraso_publicacao: int | None = None) -> BlockTrade:
        mesa = self.mesa(simbolo)
        atraso = (self.atraso_publicacao_block if atraso_publicacao is None
                  else atraso_publicacao)
        self._proximo_block += 1
        block = BlockTrade(
            id=self._proximo_block, simbolo=simbolo, comprador=comprador,
            vendedor=vendedor, contratos=contratos, preco=preco,
            referencia_no_registro=mesa.referencia,
            passo_registro=self.passo,
            publicado_em_passo=self.passo + atraso)
        motivo = ""
        if contratos < self.min_contratos_block:
            motivo = (f"block exige pelo menos {self.min_contratos_block} "
                      f"contratos (veio {contratos})")
        elif comprador == vendedor or (
                mesa._grupo(comprador) == mesa._grupo(vendedor)):
            motivo = "block entre mesmo grupo econômico não registra"
        elif preco <= 0 or not mesa._no_tick(preco):
            motivo = "preço do block fora do tick"
        elif abs(preco / mesa.referencia - 1) > self.banda_block_pct:
            motivo = (f"preço R$ {preco:.2f} fora da banda de "
                      f"±{self.banda_block_pct:.0%} da referência "
                      f"R$ {mesa.referencia:.2f}")
            alerta = self.vigilancia.registrar_alerta(
                self.passo, "block_fora_da_banda", comprador,
                f"block {block.id} em {simbolo}: {motivo} — rejeitado")
            self.trilha.registrar(self.passo, "alerta_vigilancia", comprador,
                                  None, alerta.detalhe, simbolo=simbolo)
        elif not mesa.clearing.pode_abrir(comprador, contratos, preco):
            motivo = "comprador sem margem para o block"
        elif not mesa.clearing.pode_abrir(vendedor, -contratos, preco):
            motivo = "vendedor sem margem para o block"
        if motivo:
            block.status = "rejeitado"
            block.motivo = motivo
            self.blocks.append(block)
            self.trilha.registrar(self.passo, "block_rejeitado", comprador,
                                  None, f"block {block.id}: {motivo}",
                                  simbolo=simbolo)
            return block
        self._registrar_negocio_fora_do_livro(
            mesa, comprador, vendedor, contratos, preco,
            f"block {block.id}")
        self.blocks.append(block)
        self.trilha.registrar(
            self.passo, "block_registrado", comprador, None,
            f"block {block.id} {simbolo}: {contratos} a R$ {preco:.2f}, "
            f"publicação no passo {block.publicado_em_passo} "
            f"(atraso declarado de {atraso} passos)", simbolo=simbolo)
        return block

    def blocks_publicados(self) -> list[BlockTrade]:
        return [b for b in self.blocks if b.visivel_ao_mercado(self.passo)]

    # -- funding dinâmico -------------------------------------------------------------
    def aplicar_funding_dinamico(self, simbolo: str,
                                 preco_mercado: float | None = None,
                                 dispersao_relativa: float = 0.0,
                                 cap_pct: float = 0.01) -> dict:
        mesa = self.mesa(simbolo)
        if mesa.contrato.tipo is not TipoContrato.PERPETUO:
            raise ValueError("funding só existe em perpétuo")
        marca = preco_mercado or mesa.livro.ultimo_preco or mesa.referencia
        inventario_casa = sum(
            conta.posicao for conta in mesa.clearing.contas.values()
            if conta.tipo in TIPOS_CASA)
        taxa = taxa_funding_dinamica(
            marca, mesa.referencia, dispersao_relativa=dispersao_relativa,
            inventario_casa=inventario_casa, cap_pct=cap_pct)
        lote = mesa.contrato.lote
        transferencia = 0.0
        soma_liquida = 0.0
        for conta in mesa.clearing.contas.values():
            if conta.posicao != 0:
                valor = conta.posicao * lote * marca * taxa
                conta.caixa -= valor
                soma_liquida -= valor
                if conta.posicao > 0:
                    transferencia += valor
        self.trilha.registrar(
            self.passo, "funding", "", None,
            f"{simbolo}: taxa {taxa:.4%} (marca R$ {marca:.2f}, referência "
            f"R$ {mesa.referencia:.2f}, dispersão {dispersao_relativa:.2%}); "
            f"comprados transferem R$ {transferencia:,.2f} aos vendidos",
            simbolo=simbolo, taxa=taxa)
        return {"simbolo": simbolo, "taxa": taxa, "marca": marca,
                "referencia": mesa.referencia,
                "transferencia_comprados": transferencia,
                "soma_liquida": soma_liquida}

    # -- margem de portfólio e stress ---------------------------------------------------
    def _cenarios_padrao(self) -> list[CenarioStress]:
        por_elo = {}
        for simbolo, mesa in self.mesas.items():
            if mesa.contrato.tipo is TipoContrato.PERPETUO:
                por_elo.setdefault(mesa.contrato.elo, simbolo)
        return cenarios_stress_padrao(por_elo)

    def stress(self, participante: str,
               cenarios: list[CenarioStress] | None = None
               ) -> ResultadoStressConta:
        cenarios = cenarios or self._cenarios_padrao()
        margem, perdas = margem_portfolio(
            self.posicoes(participante), self.referencias(),
            {s: m.contrato.lote for s, m in self.mesas.items()},
            {s: m.contrato.margem_inicial_pct for s, m in self.mesas.items()},
            cenarios)
        patrimonio = self.patrimonio(participante)
        pior = max(perdas, key=perdas.get) if perdas else ""
        return ResultadoStressConta(
            participante=participante, patrimonio=patrimonio,
            margem_isolada=self.margem_isolada(participante),
            margem_portfolio=margem, perda_por_cenario=perdas,
            pior_cenario=pior, folga=patrimonio - margem)
