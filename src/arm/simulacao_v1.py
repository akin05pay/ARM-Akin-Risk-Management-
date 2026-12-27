"""Cenários determinísticos do ARM v1 (livro e matching). SIMULAÇÃO.

Valores ilustrativos, semente fixa, nenhum número é resultado esperado.
"""
from .mesa_v1 import MesaV1, ResultadoCenarioV1
from .ordens import TipoOrdem, Validade
from .simulacao import contrato_acai


def _mesa(semente: int = 42) -> tuple[MesaV1, float]:
    mesa = MesaV1(contrato_acai(), semente=semente, referencia_inicial=18.0)
    mesa.montar_padrao()
    return mesa, mesa.clearing.caixa_total()


def cenario_descoberta() -> ResultadoCenarioV1:
    """(a) Participantes descobrem preço entre si ao redor da referência."""
    mesa, caixa_inicial = _mesa(semente=42)
    mesa.cotar_provedores()
    # Produtor faz hedge vendendo; cooperativa vende; indústria compra e
    # cruza com participante antes de encostar em cotação da casa.
    mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 10, preco=18.05)
    mesa.enviar_ordem("cooperativa_01", "venda", TipoOrdem.LIMITADA, 6, preco=18.02)
    mesa.enviar_ordem("industria_01", "compra", TipoOrdem.LIMITADA, 12, preco=18.10)
    mesa.enviar_ordem("especulador_01", "compra", TipoOrdem.LIMITADA, 5, preco=17.95)
    mesa.enviar_ordem("especulador_01", "venda", TipoOrdem.LIMITADA, 5, preco=18.20)
    mesa.enviar_ordem("varejo_01", "compra", TipoOrdem.MERCADO, 2)
    mesa.enviar_ordem("varejo_02", "venda", TipoOrdem.MERCADO, 1)
    # Fluxo simulado adicional, determinístico, de participantes.
    participantes = ["produtor_01", "cooperativa_01", "industria_01",
                     "especulador_01", "varejo_01", "varejo_02",
                     "varejo_03", "varejo_04"]
    for _ in range(30):
        participante = mesa.rng.choice(participantes)
        lado = "compra" if mesa.rng.random() < 0.5 else "venda"
        qtd = mesa.rng.randint(1, 3)
        desvio = mesa.rng.choice([-0.10, -0.05, 0.0, 0.05, 0.10])
        preco = round(18.0 + desvio, 2)
        mesa.enviar_ordem(participante, lado, TipoOrdem.LIMITADA, qtd,
                          preco=preco, validade=Validade.IOC)
    mesa.atualizar_referencia(18.05)
    mesa.cotar_provedores()
    return mesa.resumo(
        "a) descoberta de preço no livro (participante × participante)",
        caixa_inicial)


def cenario_ordem_grande() -> ResultadoCenarioV1:
    """(b) Ordem grande da indústria varre níveis do livro com impacto."""
    mesa, caixa_inicial = _mesa(semente=7)
    # Níveis de venda de participantes, do mais barato ao mais caro.
    mesa.enviar_ordem("cooperativa_01", "venda", TipoOrdem.LIMITADA, 15, preco=18.05)
    mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 15, preco=18.15)
    mesa.enviar_ordem("especulador_01", "venda", TipoOrdem.LIMITADA, 20, preco=18.30)
    mesa.cotar_provedores()
    melhor_ask_antes = mesa.market_data()["melhor_ask"]
    resultado_ordem = mesa.enviar_ordem(
        "industria_01", "compra", TipoOrdem.MERCADO, 60)
    resultado = mesa.resumo(
        "b) ordem grande varrendo o livro (impacto de preço)", caixa_inicial)
    fills = resultado_ordem.fills
    if fills:
        volume = sum(f.contratos for f in fills)
        preco_medio = sum(f.preco * f.contratos for f in fills) / volume
        resultado.preco_medio_ordem_grande = preco_medio
        if melhor_ask_antes:
            resultado.impacto_bps = (preco_medio / melhor_ask_antes - 1) * 10_000
    return resultado


def cenario_stop_choque() -> ResultadoCenarioV1:
    """(c) Stop dispara em choque, liquidez some, vigilância registra alerta."""
    mesa, caixa_inicial = _mesa(semente=99)
    # Tentativa de wash com livro vazio: mesma conta dos dois lados.
    # Self-trade prevention barra o casamento e a vigilância registra.
    mesa.enviar_ordem("varejo_03", "venda", TipoOrdem.LIMITADA, 3, preco=18.00)
    mesa.enviar_ordem("varejo_03", "compra", TipoOrdem.LIMITADA, 3, preco=18.10)
    for ordem in list(mesa.livro.ordens_abertas("varejo_03")):
        mesa.cancelar_ordem("varejo_03", ordem.id)
    mesa.cotar_provedores()
    # Posições iniciais: produtor comprado protege com stop de venda;
    # especulador vendido protege com stop de compra.
    mesa.enviar_ordem("produtor_01", "compra", TipoOrdem.LIMITADA, 10, preco=18.10)
    mesa.enviar_ordem("especulador_01", "venda", TipoOrdem.LIMITADA, 10, preco=17.90)
    mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.STOP, 10,
                      preco_stop=17.20, validade=Validade.GTC)
    mesa.enviar_ordem("especulador_01", "compra", TipoOrdem.STOP, 10,
                      preco_stop=19.00, validade=Validade.GTC)
    # Cancelamento em massa: ordens grandes longe do mercado, canceladas.
    for i in range(6):
        ordem = mesa.enviar_ordem(
            "especulador_01", "compra", TipoOrdem.LIMITADA, 12,
            preco=round(16.50 - i * 0.10, 2)).ordem
        mesa.cancelar_ordem("especulador_01", ordem.id)
    # Choque do físico em degraus: referência sobe, stop de compra dispara
    # contra livro fino; depois cai e o stop de venda do produtor dispara.
    mesa.atualizar_referencia(19.20)
    mesa.cotar_provedores()
    mesa.atualizar_referencia(20.50)
    # Liquidez some: bots desligados por kill switch manual da mesa.
    for bot in list(mesa.bots):
        mesa.kill_switch_bot(bot.nome, motivo="estresse simulado de liquidez")
    mesa.atualizar_referencia(18.50)
    mesa.atualizar_referencia(16.80)
    return mesa.resumo(
        "c) stop em choque, liquidez sumindo e alerta de vigilância",
        caixa_inicial)


def cenarios_v1() -> list[ResultadoCenarioV1]:
    return [cenario_descoberta(), cenario_ordem_grande(), cenario_stop_choque()]
