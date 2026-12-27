"""Testes do ARM v2 (spreads, leilões, RFQ/block, funding, stress).

Rodar: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.bot_avancado import BotAvellanedaStoikov
from arm.leilao import preco_de_equilibrio
from arm.mesa_v2 import MesaV2
from arm.ordens import Lado, Ordem, StatusOrdem, TipoOrdem, Validade
from arm.rfq import StatusRFQ
from arm.risco_v2 import taxa_funding_dinamica
from arm.simulacao_v2 import cenarios_v2, comparar_bots_fora_da_amostra
from arm.spreads import margem_spread


def mesa_basica():
    mesa = MesaV2(semente=42)
    mesa.montar_padrao()
    return mesa


def marcar_tudo(mesa):
    for m in mesa.mesas.values():
        m.clearing.marcar_a_mercado(m.referencia)


class TestSpreadAtomico(unittest.TestCase):
    def test_spread_executa_as_duas_pernas(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        r = mesa.executar_spread("ACAI-VAREJO-PRODUTOR", "industria_01",
                                 "compra", 10, preco_limite=7.50)
        self.assertTrue(r.executado)
        pos = mesa.posicoes("industria_01")
        self.assertEqual(pos["ACAI-VAREJO-PERP"], 10)
        self.assertEqual(pos["ACAI-PRODUTOR-PERP"], -10)
        self.assertAlmostEqual(r.preco_spread,
                               r.preco_perna_a - r.preco_perna_b)

    def test_spread_sem_liquidez_numa_perna_nao_executa_nada(self):
        mesa = mesa_basica()
        # Sem cotar provedores: livros vazios, spread não anda.
        r = mesa.executar_spread("ACAI-VAREJO-PRODUTOR", "industria_01",
                                 "compra", 10, preco_limite=99.0)
        self.assertFalse(r.executado)
        self.assertTrue(all(p == 0 for p in
                            mesa.posicoes("industria_01").values()))

    def test_spread_acima_do_limite_nao_executa(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        r = mesa.executar_spread("ACAI-VAREJO-PRODUTOR", "industria_01",
                                 "compra", 5, preco_limite=1.00)
        self.assertFalse(r.executado)
        self.assertTrue(all(p == 0 for p in
                            mesa.posicoes("industria_01").values()))

    def test_margem_spread_menor_que_isolada_maior_que_zero(self):
        mesa = mesa_basica()
        definicao = mesa.spreads["ACAI-VAREJO-PRODUTOR"]
        ca = mesa.mesa("ACAI-VAREJO-PERP").contrato
        cb = mesa.mesa("ACAI-PRODUTOR-PERP").contrato
        margem = margem_spread(definicao, ca, cb, 25.0, 18.0, 10)
        isolada = (ca.margem_inicial(25.0, 10)
                   + cb.margem_inicial(18.0, 10))
        self.assertGreater(margem, 0)
        self.assertLess(margem, isolada)

    def test_spread_calendario_e_praca_existem(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        r = mesa.executar_spread("ACAI-CALENDARIO-FUT-PERP",
                                 "especulador_01", "compra", 5,
                                 preco_limite=3.00)
        self.assertTrue(r.executado)
        pos = mesa.posicoes("especulador_01")
        self.assertEqual(pos["ACAI-PRODUTOR-FUT-SAFRA"], 5)
        self.assertEqual(pos["ACAI-PRODUTOR-PERP"], -5)


class TestLeilao(unittest.TestCase):
    def _ordem(self, oid, participante, lado, qtd, preco, seq):
        return Ordem(id=oid, participante=participante,
                     grupo_economico=participante, tipo_conta="especulador",
                     lado=lado, tipo=TipoOrdem.LIMITADA, quantidade=qtd,
                     preco=preco, seq=seq)

    def test_preco_unico_maximiza_volume(self):
        ordens = [
            self._ordem(1, "a", Lado.COMPRA, 10, 18.20, 1),
            self._ordem(2, "b", Lado.VENDA, 8, 18.00, 2),
            self._ordem(3, "c", Lado.VENDA, 4, 17.95, 3),
            self._ordem(4, "d", Lado.VENDA, 5, 18.30, 4),
        ]
        preco, volume, demanda, oferta = preco_de_equilibrio(ordens, 18.0)
        self.assertEqual(preco, 18.00)   # volume 10; desempate p/ referência
        self.assertEqual(volume, 10)

    def test_leilao_sem_cruzamento_nao_produz_marca(self):
        mesa = mesa_basica()
        mesa.abrir_leilao("ACAI-PRODUTOR-PERP", "abertura")
        mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "industria_01",
                                 "compra", TipoOrdem.LIMITADA, 5, preco=17.00)
        mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "produtor_01",
                                 "venda", TipoOrdem.LIMITADA, 5, preco=19.00)
        r = mesa.executar_leilao("ACAI-PRODUTOR-PERP")
        self.assertIsNone(r.preco_equilibrio)
        self.assertEqual(r.volume, 0)
        self.assertIsNone(mesa.mesa("ACAI-PRODUTOR-PERP").livro.ultimo_preco)
        self.assertTrue(any(a.tipo == "leilao_sem_negocio"
                            for a in mesa.vigilancia.alertas))

    def test_leilao_executa_preco_unico_e_resto_volta_ao_livro(self):
        mesa = mesa_basica()
        caixa = mesa.caixa_total()
        mesa.abrir_leilao("ACAI-PRODUTOR-PERP", "abertura")
        # Contínua pausada durante a coleta.
        rejeitada = mesa.enviar_ordem("ACAI-PRODUTOR-PERP", "varejo_01",
                                      "compra", TipoOrdem.MERCADO, 1)
        self.assertTrue(rejeitada.rejeitada)
        mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "industria_01",
                                 "compra", TipoOrdem.LIMITADA, 10, preco=18.20)
        mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "cooperativa_01",
                                 "venda", TipoOrdem.LIMITADA, 8, preco=18.00)
        mesa.enviar_ordem_leilao("ACAI-PRODUTOR-PERP", "produtor_01",
                                 "venda", TipoOrdem.LIMITADA, 4, preco=17.95)
        r = mesa.executar_leilao("ACAI-PRODUTOR-PERP")
        self.assertEqual(r.preco_equilibrio, 18.00)
        self.assertEqual(r.volume, 10)
        livro = mesa.mesa("ACAI-PRODUTOR-PERP").livro
        self.assertTrue(all(n.preco == 18.00 for n in livro.negocios))
        # Resto da cooperativa (2) descansa no livro como ask a 18,00.
        self.assertEqual(livro.melhor_ask().preco, 18.00)
        self.assertEqual(livro.melhor_ask().restante, 2)
        marcar_tudo(mesa)
        self.assertAlmostEqual(mesa.caixa_total() - caixa, 0.0, places=6)


class TestRFQEBlock(unittest.TestCase):
    def test_rfq_executa_na_melhor_cotacao(self):
        mesa = mesa_basica()
        rfq = mesa.criar_rfq("industria_01", "ACAI-VAREJO-PERP", "compra", 30)
        mesa.responder_rfq("cooperativa_01", rfq.id, 25.20)
        mesa.responder_rfq("bot_alfa", rfq.id, 25.15)
        aceite = mesa.aceitar_rfq(rfq.id)
        self.assertTrue(aceite["executado"])
        self.assertEqual(aceite["preco"], 25.15)
        self.assertEqual(mesa.posicoes("industria_01")["ACAI-VAREJO-PERP"], 30)

    def test_rfq_expira_sem_aceite_e_nao_executa(self):
        mesa = mesa_basica()
        rfq = mesa.criar_rfq("industria_01", "ACAI-VAREJO-PERP", "compra",
                             10, prazo_passos=2)
        mesa.responder_rfq("cooperativa_01", rfq.id, 25.20)
        mesa.avancar_relogio(3)
        self.assertEqual(rfq.status, StatusRFQ.EXPIRADA)
        aceite = mesa.aceitar_rfq(rfq.id)
        self.assertFalse(aceite["executado"])
        self.assertEqual(mesa.posicoes("industria_01")["ACAI-VAREJO-PERP"], 0)
        # Uma cotação só: alerta de falta de competição.
        self.assertTrue(any(a.tipo == "rfq_sem_competicao"
                            for a in mesa.vigilancia.alertas))

    def test_block_fora_da_banda_rejeitado_com_alerta(self):
        mesa = mesa_basica()
        block = mesa.registrar_block("industria_01", "cooperativa_01",
                                     "ACAI-PRODUTOR-PERP", 40, preco=20.00)
        self.assertEqual(block.status, "rejeitado")
        self.assertEqual(mesa.posicoes("industria_01")["ACAI-PRODUTOR-PERP"], 0)
        self.assertTrue(any(a.tipo == "block_fora_da_banda"
                            for a in mesa.vigilancia.alertas))

    def test_block_registrado_publica_com_atraso(self):
        mesa = mesa_basica()
        caixa = mesa.caixa_total()
        block = mesa.registrar_block("industria_01", "cooperativa_01",
                                     "ACAI-PRODUTOR-PERP", 40, preco=18.40)
        self.assertEqual(block.status, "registrado")
        self.assertEqual(mesa.blocks_publicados(), [])
        mesa.avancar_relogio(2)
        self.assertEqual(mesa.blocks_publicados(), [block])
        marcar_tudo(mesa)
        self.assertAlmostEqual(mesa.caixa_total() - caixa, 0.0, places=6)


class TestFundingEStress(unittest.TestCase):
    def test_funding_dinamico_tem_teto(self):
        taxa = taxa_funding_dinamica(30.0, 18.0, cap_pct=0.01)
        self.assertEqual(taxa, 0.01)
        taxa_baixa = taxa_funding_dinamica(10.0, 18.0, cap_pct=0.01)
        self.assertEqual(taxa_baixa, -0.01)

    def test_funding_dispersao_amortece(self):
        sem = taxa_funding_dinamica(18.36, 18.0, dispersao_relativa=0.0)
        com = taxa_funding_dinamica(18.36, 18.0, dispersao_relativa=0.10)
        self.assertLess(abs(com), abs(sem))

    def test_funding_transferencia_soma_zero(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        mesa.enviar_ordem("ACAI-PRODUTOR-PERP", "especulador_01", "compra",
                          TipoOrdem.MERCADO, 10)
        caixa = mesa.caixa_total()
        r = mesa.aplicar_funding_dinamico("ACAI-PRODUTOR-PERP",
                                          preco_mercado=18.72,
                                          dispersao_relativa=0.02)
        self.assertAlmostEqual(r["soma_liquida"], 0.0, places=6)
        self.assertAlmostEqual(mesa.caixa_total() - caixa, 0.0, places=6)

    def test_stress_spread_menor_que_isolada_e_pior_cenario(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        mesa.executar_spread("ACAI-VAREJO-PRODUTOR", "industria_01",
                             "compra", 10, preco_limite=7.50)
        s = mesa.stress("industria_01")
        self.assertGreater(s.margem_portfolio, 0)
        self.assertLess(s.margem_portfolio, s.margem_isolada)
        self.assertIn("spread", s.pior_cenario)
        self.assertGreater(s.folga, 0)

    def test_stress_direcional_calcula_perda(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        mesa.enviar_ordem("ACAI-PRODUTOR-PERP", "especulador_01", "compra",
                          TipoOrdem.MERCADO, 20)
        s = mesa.stress("especulador_01")
        # Long 20 × 100 kg × R$ 18 × −20% = perda de R$ 7.200 no choque.
        self.assertAlmostEqual(
            s.perda_por_cenario["choque_comum_queda_20"], 7_200.0)
        self.assertEqual(s.pior_cenario, "choque_comum_queda_20")


class TestBotAvancadoECenarios(unittest.TestCase):
    def test_as_centro_cai_com_inventario_comprado(self):
        bot = BotAvellanedaStoikov()
        neutro = bot.cotacao(18.0, 0, volatilidade=0.12, tempo_restante=1.0)
        comprado = bot.cotacao(18.0, 30, volatilidade=0.12,
                               tempo_restante=1.0)
        self.assertLess(comprado[0], neutro[0])
        self.assertLess(comprado[1], neutro[1])

    def test_as_spread_alarga_com_volatilidade(self):
        bot = BotAvellanedaStoikov()
        self.assertGreater(bot.spread_otimo(0.40, 1.0),
                           bot.spread_otimo(0.05, 1.0))

    def test_competicao_deterministica(self):
        a = comparar_bots_fora_da_amostra(semente=2027, passos=100)
        b = comparar_bots_fora_da_amostra(semente=2027, passos=100)
        self.assertEqual(a, b)

    def test_cenarios_v2_conservam_caixa(self):
        for resultado in cenarios_v2():
            self.assertAlmostEqual(resultado.conservacao_caixa, 0.0,
                                   places=6, msg=resultado.nome)

    def test_cenarios_v2_deterministicos(self):
        a = [(r.nome, r.linhas) for r in cenarios_v2()]
        b = [(r.nome, r.linhas) for r in cenarios_v2()]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
