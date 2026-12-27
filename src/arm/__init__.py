"""ARM — Akin Risk Management (simulação, sem dinheiro real)."""
from .amm import AMM
from .bot_avancado import BotAvellanedaStoikov
from .bots import BotMarketMaker, RetailLiquidityProvider
from .cascata import CascataInadimplencia, ResultadoCascata
from .clearing import Clearing, Conta
from .contrato import Contrato, TipoContrato
from .execucao import (AlgoritmoExecucao, ExecutorFatiado, OrdemIceberg,
                       ResultadoExecucao)
from .leilao import ResultadoLeilao, TipoLeilao
from .livro import LivroOfertas
from .mesa_v1 import MesaV1, ResultadoCenarioV1, ResultadoOrdem
from .mesa_v2 import MesaV2, contratos_padrao_v2, spreads_padrao_v2
from .mesa_v3 import (MesaV3, ResultadoHedge, ResultadoNegocioOpcao,
                      ResultadoVencimento)
from .opcoes import (CatalogoSuperficies, CondicoesPerecibilidade, Gregas,
                     Opcao, SuperficieVolatilidade, TipoOpcao, gregas_opcao,
                     margem_lancador_stress, preco_black76, preco_opcao,
                     volatilidade_implicita)
from .ordens import Lado, Negocio, Ordem, StatusOrdem, TipoOrdem, Validade
from .rfq import BlockTrade, CotacaoRFQ, RFQ, StatusRFQ
from .risco import LimitesRisco
from .risco_v2 import (CenarioStress, ResultadoStressConta,
                       cenarios_stress_padrao, taxa_funding_dinamica)
from .simulacao import MesaSimulada, ResultadoCenario, cenarios, contrato_acai
from .simulacao_v1 import cenarios_v1
from .simulacao_v2 import (ResultadoCenarioV2, cenarios_v2,
                           comparar_bots_fora_da_amostra)
from .simulacao_v3 import ResultadoCenarioV3, cenarios_v3
from .spreads import DefinicaoSpread, ResultadoSpread, TipoSpread
from .swap_barter import BarterRazao, SwapPreco
from .vigilancia import TrilhaAuditoria, Vigilancia

__all__ = [
    "AMM", "BotMarketMaker", "RetailLiquidityProvider", "Clearing", "Conta",
    "Contrato", "TipoContrato", "LimitesRisco", "MesaSimulada",
    "ResultadoCenario", "cenarios", "contrato_acai",
    # v1: livro e matching
    "LivroOfertas", "MesaV1", "ResultadoCenarioV1", "ResultadoOrdem",
    "Lado", "Negocio", "Ordem", "StatusOrdem", "TipoOrdem", "Validade",
    "cenarios_v1", "TrilhaAuditoria", "Vigilancia",
    # v2: spreads, leilões e liquidez sob demanda
    "MesaV2", "contratos_padrao_v2", "spreads_padrao_v2",
    "DefinicaoSpread", "ResultadoSpread", "TipoSpread",
    "ResultadoLeilao", "TipoLeilao",
    "RFQ", "CotacaoRFQ", "BlockTrade", "StatusRFQ",
    "BotAvellanedaStoikov", "CenarioStress", "ResultadoStressConta",
    "cenarios_stress_padrao", "taxa_funding_dinamica",
    "ResultadoCenarioV2", "cenarios_v2", "comparar_bots_fora_da_amostra",
    # v3: opções, volatilidade, hedge dinâmico, cascata, execução fatiada
    "MesaV3", "ResultadoNegocioOpcao", "ResultadoVencimento",
    "ResultadoHedge", "Opcao", "TipoOpcao", "Gregas",
    "CondicoesPerecibilidade", "SuperficieVolatilidade",
    "CatalogoSuperficies", "preco_black76", "preco_opcao", "gregas_opcao",
    "volatilidade_implicita", "margem_lancador_stress",
    "CascataInadimplencia", "ResultadoCascata",
    "SwapPreco", "BarterRazao",
    "AlgoritmoExecucao", "ExecutorFatiado", "OrdemIceberg",
    "ResultadoExecucao", "ResultadoCenarioV3", "cenarios_v3",
]
