"""Cenários determinísticos do ARM v2 (spreads/leilões/RFQ). SIMULAÇÃO.

Valores ilustrativos, semente fixa, nenhum número é resultado esperado.
Conservação de caixa é conferida após marcação a mercado de todos os
contratos (PnL aberto vira caixa; a soma caixa + fundo não muda).
"""
import random
from dataclasses import dataclass, field

from .bot_avancado import BotAvellanedaStoikov
from .bots import BotMarketMaker
from .mesa_v2 import MesaV2
from .ordens import TipoOrdem


@dataclass
class ResultadoCenarioV2:
    nome: str
    linhas: list[str] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)
    conservacao_caixa: float = 0.0
    dados: dict = field(default_factory=dict)


def _mesa() -> tuple[MesaV2, float]:
    mesa = MesaV2(semente=42)
    mesa.montar_padrao()
    return mesa, mesa.caixa_total()


def _fechar(mesa: MesaV2, caixa_inicial: float,
            resultado: ResultadoCenarioV2) -> ResultadoCenarioV2:
    for m in mesa.mesas.values():
        m.clearing.marcar_a_mercado(m.referencia)
    resultado.conservacao_caixa = mesa.caixa_total() - caixa_inicial
    resultado.alertas = [f"{a.tipo}: {a.detalhe}"
                         for a in mesa.vigilancia.alertas]
    return resultado


def cenario_spread_elo() -> ResultadoCenarioV2:
    """(a) Spread produtor × varejo negociado atomicamente."""
    mesa, caixa_inicial = _mesa()
    mesa.cotar_provedores()
    mesa.enviar_ordem("ACAI-VAREJO-PERP", "cooperativa_01", "venda",
                      TipoOrdem.LIMITADA, 15, preco=25.10)
    mesa.enviar_ordem("ACAI-PRODUTOR-PERP", "produtor_01", "compra",
                      TipoOrdem.LIMITADA, 15, preco=17.90)
    r = mesa.executar_spread("ACAI-VAREJO-PRODUTOR", "industria_01",
                             "compra", 10, preco_limite=7.50)
    resultado = ResultadoCenarioV2(
        "a) spread varejo − produtor atômico (estrutura da cadeia)")
    resultado.linhas = [
        f"executado: {r.executado} | {r.motivo}",
        f"preço do spread: R$ {r.preco_spread:.2f}/kg "
        f"(varejo R$ {r.preco_perna_a:.2f} − produtor R$ {r.preco_perna_b:.2f})",
        f"margem do spread: R$ {r.margem_exigida:,.2f} vs soma isolada "
        f"R$ {r.margem_isolada:,.2f} (compensação parcial, haircut 70%)",
        f"piso de stress do portfólio depois: "
        f"R$ {r.margem_portfolio_depois:,.2f}",
        f"posições indústria: {mesa.posicoes('industria_01')}",
    ]
    # Choque correlacionado: comum +5%, varejo abre mais +3% próprio.
    novas = mesa.atualizar_referencias_correlacionadas(
        0.05, {"ACAI-VAREJO-PERP": 0.03})
    resultado.linhas.append(f"referências simuladas após choque: {novas}")
    resultado.dados = {"spread": r, "referencias": novas}
    return _fechar(mesa, caixa_inicial, resultado)


def cenario_leiloes() -> ResultadoCenarioV2:
    """(b) Leilão de abertura a preço único + leilão de volatilidade."""
    mesa, caixa_inicial = _mesa()
    resultado = ResultadoCenarioV2(
        "b) leilão de abertura e leilão de volatilidade em choque")
    mesa.abrir_leilao("ACAI-PRODUTOR-PERP", "abertura")
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "industria_01", "compra",
                             TipoOrdem.LIMITADA, 10, preco=18.20)
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "cooperativa_01", "venda",
                             TipoOrdem.LIMITADA, 8, preco=18.00)
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "produtor_01", "venda",
                             TipoOrdem.LIMITADA, 4, preco=17.95)
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "especulador_01", "venda",
                             TipoOrdem.LIMITADA, 5, preco=18.30)
    abertura = mesa.executar_leilao("ACAI-PRODUTOR-PERP")
    resultado.linhas.append(
        f"abertura: preço único R$ {abertura.preco_equilibrio:.2f}/kg, "
        f"volume {abertura.volume} contratos, "
        f"{len(abertura.nao_executadas)} ordens com resto de volta ao livro")
    # Choque do físico +12% e leilão de volatilidade para reabrir.
    mesa.atualizar_referencia("ACAI-PRODUTOR-PERP", 20.16)
    mesa.abrir_leilao("ACAI-PRODUTOR-PERP", "volatilidade")
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "especulador_01", "compra",
                             TipoOrdem.LIMITADA, 6, preco=20.40)
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "cooperativa_01", "venda",
                             TipoOrdem.LIMITADA, 6, preco=20.10)
    mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "varejo_01", "compra",
                             TipoOrdem.MERCADO, 2)
    volatilidade = mesa.executar_leilao("ACAI-PRODUTOR-PERP")
    resultado.linhas.append(
        f"volatilidade (referência simulada R$ 20.16): preço único "
        f"R$ {volatilidade.preco_equilibrio:.2f}/kg, volume "
        f"{volatilidade.volume} contratos")
    resultado.dados = {"abertura": abertura, "volatilidade": volatilidade}
    return _fechar(mesa, caixa_inicial, resultado)


def cenario_rfq_block() -> ResultadoCenarioV2:
    """(c) RFQ da indústria, block registrado e funding dinâmico."""
    mesa, caixa_inicial = _mesa()
    resultado = ResultadoCenarioV2(
        "c) RFQ com competição, block registrado e funding dinâmico")
    fora = mesa.registrar_block("industria_01", "cooperativa_01",
                                "ACAI-PRODUTOR-PERP", 40, preco=20.00)
    resultado.linhas.append(
        f"block fora da banda: {fora.status} — {fora.motivo}")
    block = mesa.registrar_block("industria_01", "cooperativa_01",
                                 "ACAI-PRODUTOR-PERP", 40, preco=18.40)
    resultado.linhas.append(
        f"block registrado: 40 contratos a R$ {block.preco:.2f}, "
        f"publicação no passo {block.publicado_em_passo} "
        f"(visível agora: {len(mesa.blocks_publicados())})")
    rfq = mesa.criar_rfq("industria_01", "ACAI-VAREJO-PERP", "compra", 30,
                         prazo_passos=3)
    mesa.responder_rfq("cooperativa_01", rfq.id, 25.20)
    mesa.responder_rfq("bot_alfa", rfq.id, 25.15)
    mesa.responder_rfq("especulador_01", rfq.id, 25.25)
    aceite = mesa.aceitar_rfq(rfq.id)
    resultado.linhas.append(
        f"RFQ: executado={aceite['executado']} com {aceite.get('provedor')} "
        f"a R$ {aceite.get('preco', 0):.2f} "
        f"({aceite.get('cotacoes_validas')} cotações competindo)")
    mesa.avancar_relogio(2)
    resultado.linhas.append(
        f"após 2 passos, blocks visíveis ao mercado: "
        f"{len(mesa.blocks_publicados())}")
    funding = mesa.aplicar_funding_dinamico(
        "ACAI-PRODUTOR-PERP", preco_mercado=18.72, dispersao_relativa=0.02)
    resultado.linhas.append(
        f"funding dinâmico: taxa {funding['taxa']:.4%} (teto), comprados "
        f"transferem R$ {funding['transferencia_comprados']:,.2f}, "
        f"soma líquida R$ {funding['soma_liquida']:,.2f}")
    resultado.dados = {"block": block, "block_fora": fora, "rfq": rfq,
                       "aceite": aceite, "funding": funding}
    return _fechar(mesa, caixa_inicial, resultado)


def cenario_stress_portfolio() -> ResultadoCenarioV2:
    """(d) Stress de portfólio: margem e perda potencial por conta."""
    mesa, caixa_inicial = _mesa()
    mesa.cotar_provedores()
    mesa.executar_spread("ACAI-VAREJO-PRODUTOR", "industria_01", "compra",
                         10, preco_limite=7.50)
    mesa.enviar_ordem("ACAI-PRODUTOR-PERP", "especulador_01", "compra",
                      TipoOrdem.MERCADO, 20)
    resultado = ResultadoCenarioV2(
        "d) margem de portfólio e stress (spread × direcional)")
    for participante in ("industria_01", "especulador_01"):
        s = mesa.stress(participante)
        resultado.linhas.append(
            f"{participante}: posições {mesa.posicoes(participante)}")
        resultado.linhas.append(
            f"  margem isolada R$ {s.margem_isolada:,.2f} | margem de "
            f"portfólio (stress) R$ {s.margem_portfolio:,.2f} | pior "
            f"cenário: {s.pior_cenario} | folga R$ {s.folga:,.2f}")
        resultado.dados[participante] = s
    return _fechar(mesa, caixa_inicial, resultado)


def comparar_bots_fora_da_amostra(semente: int = 2027,
                                  passos: int = 200) -> dict:
    """Bot v0 (skew fixo) × bot Avellaneda-Stoikov, mesmo fluxo e caminho.

    Parâmetros fixados antes; semente de avaliação distinta de qualquer
    calibração. Fluxo com seleção adversa: 30% do fluxo sabe a direção
    do próximo passo. Um cenário só não prova superioridade de ninguém.
    """
    rng = random.Random(semente)
    sigma = 0.12                      # R$/passo, conhecido a priori
    referencia = 18.0
    caminho, fluxo = [], []
    for _ in range(passos):
        passo_preco = rng.gauss(0, sigma)
        caminho.append((referencia, passo_preco))
        informado = rng.random() < 0.30
        if informado:
            lado = "compra" if passo_preco > 0 else "venda"
        else:
            lado = "compra" if rng.random() < 0.5 else "venda"
        fluxo.append((lado, rng.randint(1, 3)))
        referencia = max(1.0, referencia + passo_preco)
    referencia_final = referencia

    def rodar(bot, avancado: bool) -> dict:
        inventario, caixa, fills, volume = 0.0, 0.0, 0, 0
        pnl_minimo, spread_capturado = 0.0, 0.0
        for i, ((ref, _), (lado, qtd)) in enumerate(zip(caminho, fluxo)):
            tau = (passos - i) / passos
            if avancado:
                cotacao = bot.cotacao(ref, inventario, volatilidade=sigma,
                                      tempo_restante=tau)
            else:
                cotacao = bot.cotacao(ref, inventario)
            if cotacao is not None:
                bid, ask = cotacao
                qtd = min(qtd, int(bot.tamanho))
                if lado == "compra" and ask is not None \
                        and ask <= ref + 0.15 and bot.aceita(lado, qtd, inventario):
                    caixa += qtd * 100 * ask
                    inventario -= qtd
                    fills += 1
                    volume += qtd
                    spread_capturado += qtd * (ask - ref)
                elif lado == "venda" and bid is not None \
                        and bid >= ref - 0.15 and bot.aceita(lado, qtd, inventario):
                    caixa -= qtd * 100 * bid
                    inventario += qtd
                    fills += 1
                    volume += qtd
                    spread_capturado += qtd * (ref - bid)
            pnl_marcado = caixa + inventario * 100 * ref
            pnl_minimo = min(pnl_minimo, pnl_marcado)
        return {
            "bot": bot.nome, "fills": fills, "volume": volume,
            "inventario_final": inventario,
            "pnl_simulado": caixa + inventario * 100 * referencia_final,
            "pnl_minimo_marcado": pnl_minimo,
            "spread_medio_capturado": (spread_capturado / volume
                                       if volume else 0.0),
        }

    v0 = rodar(BotMarketMaker("bot_alfa_v0", spread_bps=60, tamanho=6,
                              limite_inventario=70), avancado=False)
    avancado = rodar(BotAvellanedaStoikov(nome="bot_as_v2", tamanho=6,
                                          limite_inventario=70),
                     avancado=True)
    return {"semente": semente, "passos": passos,
            "referencia_final": referencia_final,
            "v0": v0, "avancado": avancado}


def cenario_competicao_bots() -> ResultadoCenarioV2:
    """(e) Market making avançado competindo fora da amostra."""
    comparacao = comparar_bots_fora_da_amostra()
    resultado = ResultadoCenarioV2(
        "e) bot Avellaneda-Stoikov × bot v0 fora da amostra (1 semente)")
    for chave in ("v0", "avancado"):
        b = comparacao[chave]
        resultado.linhas.append(
            f"{b['bot']}: fills {b['fills']}, volume {b['volume']}, "
            f"inventário final {b['inventario_final']:.0f}, PnL simulado "
            f"R$ {b['pnl_simulado']:,.2f}, pior PnL marcado "
            f"R$ {b['pnl_minimo_marcado']:,.2f}, spread médio capturado "
            f"R$ {b['spread_medio_capturado']:.4f}/kg")
    resultado.linhas.append(
        "leitura honesta: uma semente não prova superioridade; o critério "
        "do roadmap é vencer fora da amostra sem aumentar a cauda, em "
        "várias sementes/regimes, antes de substituir o bot da v0")
    resultado.dados = {"comparacao": comparacao}
    return resultado


def cenarios_v2() -> list[ResultadoCenarioV2]:
    return [cenario_spread_elo(), cenario_leiloes(), cenario_rfq_block(),
            cenario_stress_portfolio(), cenario_competicao_bots()]
