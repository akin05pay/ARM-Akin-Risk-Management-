"""Funding dinâmico, margem de portfólio e stress do ARM v2 (simulação).

Funding dinâmico do perpétuo: a taxa por período responde ao desvio do
preço negociado contra a referência do Índice, amortecida pela
dispersão da referência (referência dispersa = evidência mais fraca,
funding não deve gritar sobre dado magro; dispersão ≠ volatilidade) e
ajustada pelo inventário líquido da casa (casa muito vendida contra
fluxo comprador encarece ficar comprado). Teto duro sempre; a
transferência entre comprados e vendidos é soma-zero.

Margem de portfólio simplificada (espírito SPAN, sem fingir SPAN):
em vez de somar margem isolada contrato a contrato, reavalia o
portfólio inteiro sob cenários de stress escritos — choque comum de
referência, abertura de spread entre elos, iliquidez com custo de
saída — e exige o maior entre a pior perda de cenário e um piso sobre
o nocional bruto. Spread produtor × varejo bem montado exige menos que
a soma das pernas, mas a abertura do spread no cenário cobra o risco
que a compensação ingênua esconderia.
"""
from dataclasses import dataclass, field


def taxa_funding_dinamica(preco_mercado: float, referencia: float,
                          dispersao_relativa: float = 0.0,
                          inventario_casa: float = 0.0,
                          limite_inventario_casa: float = 200.0,
                          cap_pct: float = 0.01,
                          sensibilidade: float = 0.5) -> float:
    """Taxa do período (fração do nocional), com teto. Positiva: comprado paga.

    taxa_bruta = sensibilidade × desvio / (1 + 10 × dispersão)
                 + 0,1 × cap × (−inventário_casa / limite)
    Casa vendida (inventário < 0) contra fluxo comprador: ajuste positivo,
    ficar comprado fica mais caro. Depois, clamp em ±cap.
    """
    if referencia <= 0 or preco_mercado <= 0:
        raise ValueError("preço e referência precisam ser positivos")
    desvio = (preco_mercado - referencia) / referencia
    amortecimento = 1.0 + 10.0 * max(0.0, dispersao_relativa)
    fracao_inv = 0.0
    if limite_inventario_casa > 0:
        fracao_inv = max(-1.0, min(1.0,
                                   inventario_casa / limite_inventario_casa))
    taxa = (sensibilidade * desvio / amortecimento
            - 0.1 * cap_pct * fracao_inv)
    return max(-cap_pct, min(cap_pct, taxa))


@dataclass
class CenarioStress:
    nome: str
    # simbolo -> variação relativa do preço de referência no cenário
    variacoes: dict[str, float] = field(default_factory=dict)
    variacao_padrao: float = 0.0     # para símbolos não listados
    custo_saida_bps: float = 0.0     # iliquidez: custo de zerar no cenário


@dataclass
class ResultadoStressConta:
    participante: str
    patrimonio: float
    margem_isolada: float
    margem_portfolio: float
    perda_por_cenario: dict[str, float] = field(default_factory=dict)
    pior_cenario: str = ""
    folga: float = 0.0               # patrimônio − margem de portfólio


def cenarios_stress_padrao(simbolos_por_elo: dict[str, str]) -> list[CenarioStress]:
    """Cenários escritos da v2. `simbolos_por_elo`: elo -> símbolo.

    Choque comum ±20%; abertura de spread (varejo sobe, produtor cai e
    vice-versa — o spread abre contra quem está montado nele);
    iliquidez com custo de saída sobre o nocional bruto.
    """
    cenarios = [
        CenarioStress("choque_comum_alta_20", variacao_padrao=0.20),
        CenarioStress("choque_comum_queda_20", variacao_padrao=-0.20),
        CenarioStress("iliquidez_saida", variacao_padrao=-0.05,
                      custo_saida_bps=150.0),
    ]
    if "varejo" in simbolos_por_elo and "produtor" in simbolos_por_elo:
        cenarios.append(CenarioStress(
            "abertura_spread_varejo_sobe_produtor_cai",
            variacoes={simbolos_por_elo["varejo"]: 0.15,
                       simbolos_por_elo["produtor"]: -0.10}))
        cenarios.append(CenarioStress(
            "fechamento_spread_varejo_cai_produtor_sobe",
            variacoes={simbolos_por_elo["varejo"]: -0.15,
                       simbolos_por_elo["produtor"]: 0.10}))
    return cenarios


def perda_no_cenario(posicoes: dict[str, float],
                     referencias: dict[str, float],
                     lotes: dict[str, float],
                     cenario: CenarioStress) -> float:
    """Perda potencial (>= 0) do portfólio no cenário, em R$ simulados."""
    pnl = 0.0
    nocional_bruto = 0.0
    for simbolo, contratos in posicoes.items():
        if contratos == 0:
            continue
        ref = referencias[simbolo]
        lote = lotes[simbolo]
        variacao = cenario.variacoes.get(simbolo, cenario.variacao_padrao)
        pnl += contratos * lote * ref * variacao
        nocional_bruto += abs(contratos) * lote * ref
    custo = nocional_bruto * cenario.custo_saida_bps / 10_000.0
    return max(0.0, -(pnl - custo))


def margem_portfolio(posicoes: dict[str, float],
                     referencias: dict[str, float],
                     lotes: dict[str, float],
                     margens_pct: dict[str, float],
                     cenarios: list[CenarioStress],
                     piso_pct_nocional_bruto: float = 0.02) -> tuple[float, dict]:
    """(margem exigida, perda por cenário). Piso evita margem zero."""
    perdas = {c.nome: perda_no_cenario(posicoes, referencias, lotes, c)
              for c in cenarios}
    nocional_bruto = sum(abs(q) * lotes[s] * referencias[s]
                         for s, q in posicoes.items() if q != 0)
    piso = piso_pct_nocional_bruto * nocional_bruto
    return max([piso, *perdas.values()]) if perdas else piso, perdas
