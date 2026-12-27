"""Testes do ARM v0 (simulação). Rodar: python3 -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.amm import AMM
from arm.bots import BotMarketMaker, RetailLiquidityProvider
from arm.clearing import Clearing
from arm.contrato import Contrato, TipoContrato
from arm.risco import LimitesRisco
from arm.simulacao import MesaSimulada, cenarios, contrato_acai


def clearing_basico():
    contrato = contrato_acai()
    clearing = Clearing(contrato)
    clearing.abrir_conta("amm", 500_000.0, tipo="amm")
    clearing.conta_liquidacao = "amm"
    clearing.abrir_conta("varejo", 30_000.0, tipo="varejo")
    return contrato, clearing


class TestAMM(unittest.TestCase):
    def test_amm_nao_cria_dinheiro(self):
        _, clearing = clearing_basico()
        antes = clearing.caixa_total()
        amm = AMM()
        preco = amm.preco_execucao("compra", 5.0, 18.0, inventario=0.0)
        clearing.negociar("varejo", "amm", 5.0, preco)
        clearing.marcar_a_mercado(19.0)
        self.assertAlmostEqual(clearing.caixa_total(), antes, places=6)

    def test_skew_empurra_inventario_para_o_centro(self):
        amm = AMM()
        bid_neutro, ask_neutro = amm.cotacao(18.0, inventario=0.0)
        bid_comprado, ask_comprado = amm.cotacao(18.0, inventario=150.0)
        # Comprado demais: vende mais barato e compra mais barato.
        self.assertLess(ask_comprado, ask_neutro)
        self.assertLess(bid_comprado, bid_neutro)

    def test_limite_de_inventario(self):
        amm = AMM(limite_inventario=10.0)
        self.assertTrue(amm.aceita("compra", 10.0, inventario=0.0))
        self.assertFalse(amm.aceita("compra", 11.0, inventario=0.0))


class TestBotsERLP(unittest.TestCase):
    def test_bot_respeita_limite_e_kill_switch(self):
        bot = BotMarketMaker("bot_x", spread_bps=60, tamanho=5,
                             limite_inventario=10.0, limite_perda=1_000.0)
        self.assertTrue(bot.aceita("compra", 5.0, inventario=-5.0))
        self.assertFalse(bot.aceita("compra", 5.0, inventario=-8.0))
        bot.kill_switch("manual")
        self.assertIsNone(bot.cotacao(18.0, 0.0))
        self.assertFalse(bot.aceita("venda", 1.0, inventario=0.0))

    def test_bot_desliga_no_limite_de_perda(self):
        bot = BotMarketMaker("bot_y", spread_bps=60, limite_perda=1_000.0)
        self.assertFalse(bot.verificar_limites(inventario=0.0, pnl_total=-1_500.0))
        self.assertFalse(bot.ativo)
        self.assertEqual(bot.motivo_desligamento, "limite de perda")

    def test_rlp_melhora_ou_iguala_preco_do_varejo(self):
        rlp = RetailLiquidityProvider(melhoria_bps=15.0)
        bid, ask = 17.90, 18.10
        self.assertLessEqual(rlp.preco_para_varejo("compra", bid, ask), ask)
        self.assertGreaterEqual(rlp.preco_para_varejo("venda", bid, ask), bid)


class TestClearing(unittest.TestCase):
    def test_marcacao_e_liquidacao_quem_fura_margem(self):
        contrato, clearing = clearing_basico()
        clearing.contas["varejo"].caixa = 15_000.0
        clearing.negociar("amm", "varejo", 20.0, 18.0)  # varejo vendido
        clearing.marcar_a_mercado(24.0)  # referência salta contra ele
        eventos = clearing.liquidar_quem_furou(24.0)
        self.assertEqual(len(eventos), 1)
        self.assertEqual(clearing.contas["varejo"].posicao, 0.0)
        # Posição transferida, não desapareceu; caixa conservado.
        self.assertAlmostEqual(clearing.caixa_total(), 515_000.0, places=6)

    def test_margem_inicial_barra_alavancagem_excessiva(self):
        _, clearing = clearing_basico()
        clearing.contas["varejo"].caixa = 1_000.0
        self.assertFalse(clearing.pode_abrir("varejo", 20.0, 18.0))
        self.assertTrue(clearing.pode_abrir("varejo", 1.0, 18.0))

    def test_funding_soma_zero(self):
        _, clearing = clearing_basico()
        clearing.negociar("varejo", "amm", 5.0, 18.0, cobrar_taxa=False)
        antes = clearing.caixa_total()
        taxa = clearing.aplicar_funding(marca=18.90, referencia=18.00)
        self.assertGreater(taxa, 0)
        self.assertAlmostEqual(clearing.caixa_total(), antes, places=6)


class TestRiscoESimulacao(unittest.TestCase):
    def test_circuit_breaker(self):
        risco = LimitesRisco(circuit_breaker_pct=0.15)
        self.assertFalse(risco.verificar_salto(18.0, 19.0))
        self.assertTrue(risco.verificar_salto(19.0, 22.5))
        permitido, _ = risco.ordem_permitida(1.0, 0.0, "compra")
        self.assertFalse(permitido)

    def test_contrato_futuro_exige_vencimento(self):
        with self.assertRaises(ValueError):
            Contrato(simbolo="MANGA-FUT", produto="manga", praca="petrolina-pe",
                     elo="ceasa", tipo=TipoContrato.FUTURO)

    def test_determinismo_com_semente(self):
        resultados_1 = cenarios()
        resultados_2 = cenarios()
        for a, b in zip(resultados_1, resultados_2):
            self.assertEqual(a.negocios, b.negocios)
            self.assertEqual(a.volume_contratos, b.volume_contratos)
            self.assertAlmostEqual(a.caixa_total_final, b.caixa_total_final, places=6)
            self.assertAlmostEqual(a.caixa_total_final, a.caixa_total_inicial,
                                   places=6)

    def test_cenarios_mostram_os_estresses(self):
        normal, choque, estresse = cenarios()
        self.assertEqual(normal.liquidacoes, 0)
        self.assertGreaterEqual(choque.liquidacoes, 1)
        self.assertGreaterEqual(choque.pausas_circuit_breaker, 1)
        self.assertTrue(estresse.bots_desligados)


if __name__ == "__main__":
    unittest.main()
