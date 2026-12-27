"""Cenários determinísticos do ARM v3 (opções/vol/hedge/cascata).
SIMULAÇÃO: valores ilustrativos, semente fixa, prêmio/PnL simulado não é
resultado esperado nem promessa de proteção. Conservação de caixa é
conferida após marcação do subjacente (soma caixa + fundo não muda)."""
from dataclasses import dataclass, field

from .execucao import (AlgoritmoExecucao, ExecutorFatiado, OrdemIceberg)
from .mesa_v1 import MesaV1
from .mesa_v3 import MesaV3
from .opcoes import (CondicoesPerecibilidade, Opcao, SuperficieVolatilidade,
                     TipoOpcao, gregas_opcao, preco_opcao,
                     volatilidade_implicita)
from .ordens import Lado
from .simulacao import contrato_acai
from .swap_barter import BarterRazao, SwapPreco


@dataclass
class ResultadoCenarioV3:
    nome: str
    linhas: list[str] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)
    conservacao_caixa: float = 0.0
    dados: dict = field(default_factory=dict)


def _mesa(capital_casa: float = 50_000.0) -> tuple[MesaV3, float]:
    mesa = MesaV1(contrato_acai(), semente=42)
    mesa.montar_padrao()
    mesa_v3 = MesaV3(mesa)
    mesa_v3.abrir_contas_cascata(capital_casa)
    return mesa_v3, mesa.clearing.caixa_total()


def _fechar(mesa_v3: MesaV3, caixa_inicial: float,
            resultado: ResultadoCenarioV3) -> ResultadoCenarioV3:
    mesa_v3.mesa.clearing.marcar_a_mercado(mesa_v3.mesa.referencia)
    resultado.conservacao_caixa = (
        mesa_v3.mesa.clearing.caixa_total() - caixa_inicial)
    resultado.alertas = [f"{a.tipo}: {a.detalhe}"
                         for a in mesa_v3.mesa.vigilancia.alertas]
    return resultado


def cenario_put_protecao_produtor() -> ResultadoCenarioV3:
    """(a) Produtor compra put; referência média cai; payoff × prêmio."""
    mesa_v3, caixa_inicial = _mesa()
    superficie = SuperficieVolatilidade()  # hipótese rotulada
    put = Opcao("ACAI-PUT-16.00-3M", "ACAI-PERP", TipoOpcao.PUT,
                strike=16.00, vencimento="3M simulado")
    mesa_v3.registrar_opcao(put)
    forward, tempo = 18.00, 0.25
    premio_un, vol = mesa_v3.preco_teorico(put.simbolo, forward, tempo,
                                           superficie)
    negocio = mesa_v3.negociar_opcao(
        "produtor_01", "cooperativa_01", put.simbolo, contratos=10,
        premio_por_unidade=premio_un, forward=forward, tempo_anos=tempo,
        volatilidade=vol)
    # Período de liquidação simulado: 20 observações, média R$ 14,00.
    referencias = [14.20, 13.90, 14.10, 13.80, 14.00] * 4
    vencimento = mesa_v3.liquidar_vencimento(put.simbolo, referencias)
    resultado = ResultadoCenarioV3(
        "a) put de proteção do produtor (referência média cai)")
    resultado.linhas = [
        f"put strike R$ 16,00, 10 contratos (1.000 kg), forward simulado "
        f"R$ 18,00, vol da superfície-hipótese {vol:.1%}",
        f"prêmio teórico R$ {premio_un:.4f}/kg, total "
        f"R$ {negocio.premio_total:,.2f} pago na entrada; margem de stress "
        f"do lançador R$ {negocio.margem_lancador:,.2f}",
        f"média do período R$ {vencimento.referencia_media:.2f}/kg "
        f"({vencimento.observacoes_validas} observações, não um dia fino)",
        f"payoff ao produtor R$ {vencimento.payoff_total_pago:,.2f}; "
        f"líquido da proteção simulada "
        f"R$ {vencimento.payoff_total_pago - negocio.premio_total:,.2f} "
        f"(antes de custos do físico; proteção não é garantia)",
        "se a média ficasse acima do strike, o payoff seria zero e o "
        "prêmio estaria perdido — é o preço da assimetria",
    ]
    resultado.dados = {"negocio": negocio, "vencimento": vencimento,
                       "premio_unidade": premio_un, "vol": vol}
    return _fechar(mesa_v3, caixa_inicial, resultado)


def cenario_superficie_theta_perecivel() -> ResultadoCenarioV3:
    """(b) Superfície, gregas e theta perecível acelerando."""
    mesa_v3, caixa_inicial = _mesa()
    superficie = SuperficieVolatilidade()
    violacoes = superficie.validar_sem_arbitragem(forward=18.0)
    # λ ilustrativo: base 0,8/ano × X 1,5 (sem refrigeração, calor).
    perecivel = CondicoesPerecibilidade(lambda_base=0.8, multiplicador_x=1.5)
    forward, strike, tempo = 18.0, 18.0, 0.25
    vol = superficie.volatilidade(tempo, strike, forward)
    g_sem = gregas_opcao(TipoOpcao.PUT, forward, strike, tempo, vol)
    g_com = gregas_opcao(TipoOpcao.PUT, forward, strike, tempo, vol,
                         perecibilidade=perecivel, idade_lote_anos=30 / 365)
    premio = preco_opcao(TipoOpcao.PUT, forward, strike, tempo, vol)
    vol_impl = volatilidade_implicita(TipoOpcao.PUT, premio, forward,
                                      strike, tempo)
    resultado = ResultadoCenarioV3(
        "b) superfície de volatilidade e theta perecível")
    linhas = [
        f"superfície origem={superficie.origem} (amostra de negócios "
        f"{superficie.amostra_negocios}) elo={superficie.elo} "
        f"praça={superficie.praca} regime={superficie.regime}; "
        f"violações de não-arbitragem básica: {len(violacoes)}",
    ]
    for tenor in (1 / 12, 3 / 12, 6 / 12, 1.0):
        vols = [superficie.volatilidade(tenor, m * forward, forward)
                for m in (0.7, 0.85, 1.0, 1.15, 1.3)]
        linhas.append(
            f"tenor {tenor * 12:.0f}m: vols por moneyness "
            f"0,70/0,85/1,00/1,15/1,30 = "
            + "/".join(f"{v:.1%}" for v in vols))
    linhas += [
        f"put ATM 3m: prêmio teórico R$ {premio:.4f}/kg a vol {vol:.1%}; "
        f"vol implícita desse preço negociado simulado: {vol_impl:.1%}",
        f"gregas sem perecibilidade: delta {g_sem.delta:+.3f}, gama "
        f"{g_sem.gama:.4f}, vega {g_sem.vega:.3f}, theta financeiro "
        f"R$ {g_sem.theta_financeiro:.3f}/kg/ano",
        f"com lote de 30 dias e λ ilustrativo {perecivel.lam:.2f}/ano: "
        f"S(30d)={perecivel.sobrevivencia(30 / 365):.3f}, "
        f"S(90d)={perecivel.sobrevivencia(90 / 365):.3f}; theta perecível "
        f"R$ {g_com.theta_perecivel:.3f}/kg/ano, theta total "
        f"R$ {g_com.theta_total:.3f}/kg/ano — o relógio e a deterioração "
        f"corroem juntos (parâmetros ilustrativos, sem curva agronômica)",
        "dispersão entre informantes não entrou na superfície: dispersão "
        "contemporânea ≠ volatilidade temporal",
    ]
    resultado.linhas = linhas
    resultado.dados = {"superficie": superficie, "violacoes": violacoes,
                       "gregas_sem": g_sem, "gregas_com": g_com,
                       "vol": vol, "vol_implicita": vol_impl}
    return _fechar(mesa_v3, caixa_inicial, resultado)


def _mesa_hedge() -> tuple[MesaV3, float, Opcao, float, float]:
    mesa_v3, caixa_inicial = _mesa()
    mesa_v3.mesa.abrir_participante("mm_opcoes", 500_000.0,
                                    tipo="market_maker")
    caixa_inicial = mesa_v3.mesa.clearing.caixa_total()  # após capital novo
    put = Opcao("ACAI-PUT-18.00-3M", "ACAI-PERP", TipoOpcao.PUT,
                strike=18.00, vencimento="3M simulado")
    mesa_v3.registrar_opcao(put)
    forward, tempo, vol = 18.0, 0.25, 0.40
    premio = preco_opcao(TipoOpcao.PUT, forward, put.strike, tempo, vol)
    mesa_v3.negociar_opcao("produtor_01", "mm_opcoes", put.simbolo,
                           contratos=20, premio_por_unidade=premio,
                           forward=forward, tempo_anos=tempo,
                           volatilidade=vol)
    mesa_v3.mesa.atualizar_referencia(forward)
    return mesa_v3, caixa_inicial, put, tempo, vol


def _valor_opcoes_mm(mesa_v3: MesaV3, put: Opcao, forward: float,
                     tempo: float, vol: float) -> float:
    posicao = mesa_v3.posicao_opcao("mm_opcoes", put.simbolo)
    return posicao * put.lote * preco_opcao(
        TipoOpcao.PUT, forward, put.strike, tempo, vol)


def cenario_hedge_dinamico() -> ResultadoCenarioV3:
    """(c) Hedge delta em mercado calmo vs salto: erro reportado."""
    # --- caminho calmo: rebalanceia a cada passo pequeno
    mesa_v3, caixa_inicial, put, tempo, vol = _mesa_hedge()
    hedge0 = mesa_v3.rebalancear_hedge("mm_opcoes", 18.0, tempo, vol)
    valor_antes = _valor_opcoes_mm(mesa_v3, put, 18.0, tempo, vol)
    caixa_antes = mesa_v3.mesa.clearing.contas["mm_opcoes"].caixa
    for novo_forward in (18.30, 17.90, 18.10):
        mesa_v3.mesa.atualizar_referencia(novo_forward)
        mesa_v3.rebalancear_hedge("mm_opcoes", novo_forward, tempo, vol)
    mesa_v3.mesa.clearing.marcar_a_mercado(18.10)
    valor_depois = _valor_opcoes_mm(mesa_v3, put, 18.10, tempo, vol)
    pnl_subjacente = (mesa_v3.mesa.clearing.contas["mm_opcoes"].caixa
                      - caixa_antes)
    erro_calmo = (valor_depois - valor_antes) + pnl_subjacente
    resultado = ResultadoCenarioV3(
        "c) hedge dinâmico do market maker de opções (calmo × salto)")
    resultado.linhas = [
        f"mm lançou 20 puts ATM; delta das opções "
        f"{hedge0.delta_opcoes_contratos:+.2f} contratos equivalentes; "
        f"hedge inicial vendeu {abs(hedge0.contratos_negociados)} contratos "
        f"do subjacente no livro a R$ {hedge0.preco_medio_execucao:.2f} "
        f"(custo vs referência R$ {hedge0.custo_vs_referencia:,.2f})",
        f"caminho calmo 18,00→18,30→17,90→18,10 rebalanceando: variação "
        f"das opções R$ {valor_depois - valor_antes:,.2f} + PnL do "
        f"subjacente R$ {pnl_subjacente:,.2f} = erro de hedge simulado "
        f"R$ {erro_calmo:,.2f} (custos e gama discreto incluídos)",
    ]
    resultado.dados = {"hedge_inicial": hedge0, "erro_calmo": erro_calmo}
    resultado = _fechar(mesa_v3, caixa_inicial, resultado)

    # --- salto: referência cai 20% antes de rebalancear (gama morde)
    mesa2, caixa2, put2, tempo2, vol2 = _mesa_hedge()
    mesa2.rebalancear_hedge("mm_opcoes", 18.0, tempo2, vol2)
    valor_antes2 = _valor_opcoes_mm(mesa2, put2, 18.0, tempo2, vol2)
    caixa_antes2 = mesa2.mesa.clearing.contas["mm_opcoes"].caixa
    mesa2.mesa.atualizar_referencia(14.40)   # salto: circuit breaker pausa
    mesa2.mesa.atualizar_referencia(14.40)   # recota provedores
    hedge_salto = mesa2.rebalancear_hedge("mm_opcoes", 14.40, tempo2, vol2)
    mesa2.mesa.clearing.marcar_a_mercado(14.40)
    valor_depois2 = _valor_opcoes_mm(mesa2, put2, 14.40, tempo2, vol2)
    pnl_sub2 = mesa2.mesa.clearing.contas["mm_opcoes"].caixa - caixa_antes2
    erro_salto = (valor_depois2 - valor_antes2) + pnl_sub2
    resultado.linhas.append(
        f"salto 18,00→14,40 (−20%) sem rebalancear no caminho: variação "
        f"das opções R$ {valor_depois2 - valor_antes2:,.2f} + PnL do "
        f"subjacente R$ {pnl_sub2:,.2f} = erro de hedge simulado "
        f"R$ {erro_salto:,.2f}; rebalanceamento pós-salto negociou "
        f"{hedge_salto.contratos_negociados:+d} contratos, delta residual "
        f"{hedge_salto.delta_residual_contratos:+.3f} — gama em choque não "
        f"se hedgea com o preço de ontem")
    resultado.dados.update({"erro_salto": erro_salto,
                            "hedge_salto": hedge_salto})
    # Conservação soma os dois subcenários independentes.
    mesa2.mesa.clearing.marcar_a_mercado(14.40)
    resultado.conservacao_caixa += (
        mesa2.mesa.clearing.caixa_total() - caixa2)
    resultado.alertas += [f"{a.tipo}: {a.detalhe}"
                          for a in mesa2.mesa.vigilancia.alertas]
    return resultado


def cenario_cascata_stress() -> ResultadoCenarioV3:
    """(d) Stress extremo: cascata absorve na ordem, ADL por último."""
    mesa_v3, caixa_inicial = _mesa(capital_casa=1_000.0)
    mesa_v3.mesa.abrir_participante("lancador_fraco", 8_000.0,
                                    tipo="especulador")
    caixa_inicial = mesa_v3.mesa.clearing.caixa_total()  # após capital novo
    mesa_v3.contribuir_fundo("lancador_fraco", 500.0)
    mesa_v3.contribuir_fundo("cooperativa_01", 1_500.0)
    mesa_v3.contribuir_fundo("produtor_01", 500.0)
    call = Opcao("ACAI-CALL-18.00-3M", "ACAI-PERP", TipoOpcao.CALL,
                 strike=18.00, vencimento="3M simulado")
    mesa_v3.registrar_opcao(call)
    forward, tempo, vol = 18.0, 0.25, 0.40
    premio = preco_opcao(TipoOpcao.CALL, forward, call.strike, tempo, vol)
    negocio = mesa_v3.negociar_opcao(
        "industria_01", "lancador_fraco", call.simbolo, contratos=5,
        premio_por_unidade=premio, forward=forward, tempo_anos=tempo,
        volatilidade=vol)
    # Choque extremo ilustrativo: média do período R$ 45,00 (+150%).
    vencimento = mesa_v3.liquidar_vencimento(call.simbolo, [45.0] * 20)
    cascata = vencimento.cascatas[0] if vencimento.cascatas else None
    resultado = ResultadoCenarioV3(
        "d) cascata de inadimplência em stress extremo")
    resultado.linhas = [
        f"lançador vendeu 5 calls ATM com margem de stress "
        f"R$ {negocio.margem_lancador:,.2f}; média do período saltou para "
        f"R$ {vencimento.referencia_media:.2f} (choque ilustrativo +150%)",
        f"payoff devido R$ {vencimento.payoff_total_devido:,.2f}; pago "
        f"R$ {vencimento.payoff_total_pago:,.2f}; haircut dos vencedores "
        f"(ADL, último recurso) R$ {vencimento.haircut_vencedores:,.2f}",
    ]
    if cascata:
        resultado.linhas.append(
            f"ordem aplicada: {' → '.join(cascata.ordem_aplicada)}; "
            f"caixa/margem do inadimplente "
            f"R$ {cascata.margem_inadimplente:,.2f}, contribuição dele "
            f"R$ {cascata.contribuicao_inadimplente:,.2f}, capital da casa "
            f"R$ {cascata.capital_casa:,.2f}, fundo mutualizado "
            f"R$ {cascata.fundo_mutualizado:,.2f}, ADL "
            f"R$ {cascata.adl_haircut_vencedores:,.2f}, descoberta "
            f"R$ {cascata.perda_descoberta:,.2f} — buraco explícito, "
            f"nunca caixa negativo escondido")
    resultado.dados = {"negocio": negocio, "vencimento": vencimento}
    return _fechar(mesa_v3, caixa_inicial, resultado)


def cenario_swap_barter() -> ResultadoCenarioV3:
    """(e) Swap fixo × média e barter razão de troca em choque de insumo."""
    mesa_v3, caixa_inicial = _mesa()
    swap = SwapPreco("ACAI-SWAP-FIXO-18", "ACAI-PERP", preco_fixo=18.00)
    valor_swap = mesa_v3.liquidar_swap(
        "produtor_01", "industria_01", swap, referencia_media=14.00,
        contratos=10)
    barter = BarterRazao("BARTER-SOJA-KCL", produto="sacas de soja 60 kg",
                         insumo="tonelada de KCl", razao_travada=25.0,
                         toneladas=10.0)
    # Choque ilustrativo do exemplo clássico: KCl R$ 3.000→4.200/t,
    # soja R$ 120→105/saca; razão 25→40 sacas/t.
    razao_antes = BarterRazao.razao_mercado(3_000.0, 120.0)
    razao_depois = BarterRazao.razao_mercado(4_200.0, 105.0)
    valor_barter = mesa_v3.liquidar_barter(
        "produtor_01", "cooperativa_01", barter, preco_insumo=4_200.0,
        preco_produto=105.0)
    resultado = ResultadoCenarioV3(
        "e) swap de preço e barter razão de troca (choque de insumo)")
    resultado.linhas = [
        f"swap: produtor recebe fixo R$ 18,00 × média R$ 14,00 em 10 "
        f"contratos → recebe R$ {valor_swap:,.2f} simulados (se a média "
        f"subisse acima do fixo, ele pagaria: swap não tem assimetria)",
        f"barter: razão travada {barter.razao_travada:.0f} sacas/t; mercado "
        f"foi de {razao_antes:.0f} para {razao_depois:.0f} sacas/t "
        f"(KCl R$ 3.000→4.200/t, soja R$ 120→105/saca, ilustrativo)",
        f"liquidação do barter a quem travou: R$ {valor_barter:,.2f} "
        f"simulados em 10 t — antes de prazo, crédito, qualidade e "
        f"logística, que a operação real cobraria e a simulação não cobra",
    ]
    resultado.dados = {"valor_swap": valor_swap,
                       "valor_barter": valor_barter,
                       "razao_depois": razao_depois}
    return _fechar(mesa_v3, caixa_inicial, resultado)


def cenario_execucao_fatiada() -> ResultadoCenarioV3:
    """(f) Pendência da v2: TWAP fatiado e iceberg declarado no livro."""
    mesa_v3, caixa_inicial = _mesa()
    mesa_v3.mesa.atualizar_referencia(18.0)
    twap = ExecutorFatiado(mesa_v3.mesa, "industria_01", Lado.COMPRA,
                           quantidade_total=15,
                           algoritmo=AlgoritmoExecucao.TWAP,
                           horizonte_passos=5)
    resultado_twap = twap.rodar()
    iceberg = OrdemIceberg(mesa_v3.mesa, "especulador_01", Lado.COMPRA,
                           quantidade_total=9, quantidade_visivel=3,
                           preco_limite=18.15)
    resultado_iceberg = iceberg.executar()
    resultado = ResultadoCenarioV3(
        "f) execução fatiada TWAP e iceberg (pendência da v2)")
    resultado.linhas = [
        f"TWAP indústria compra 15 em 5 passos: fatias "
        f"{resultado_twap.fatias_enviadas}, executado "
        f"{resultado_twap.executado}, preço médio "
        f"R$ {resultado_twap.preco_medio:.4f}, resíduo "
        f"{resultado_twap.residuo}",
        f"iceberg declarado especulador compra 9 com visível 3: fatias "
        f"{resultado_iceberg.fatias_enviadas}, executado "
        f"{resultado_iceberg.executado}, preço médio "
        f"R$ {resultado_iceberg.preco_medio:.4f}, resíduo "
        f"{resultado_iceberg.residuo} — parte oculta fora da profundidade "
        f"pública, reposição registrada na trilha",
    ]
    resultado.dados = {"twap": resultado_twap, "iceberg": resultado_iceberg}
    return _fechar(mesa_v3, caixa_inicial, resultado)


def cenarios_v3() -> list[ResultadoCenarioV3]:
    return [
        cenario_put_protecao_produtor(),
        cenario_superficie_theta_perecivel(),
        cenario_hedge_dinamico(),
        cenario_cascata_stress(),
        cenario_swap_barter(),
        cenario_execucao_fatiada(),
    ]
