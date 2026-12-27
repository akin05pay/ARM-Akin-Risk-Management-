"""Testes do ARM v3 (opções/vol/hedge/cascata/execução). SIMULAÇÃO."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.cascata import CascataInadimplencia  # noqa: E402
from arm.execucao import (AlgoritmoExecucao, ExecutorFatiado,  # noqa: E402
                          OrdemIceberg)
from arm.mesa_v1 import MesaV1  # noqa: E402
from arm.mesa_v3 import MesaV3  # noqa: E402
from arm.opcoes import (CatalogoSuperficies, CondicoesPerecibilidade,  # noqa: E402
                        Opcao, SuperficieVolatilidade, TipoOpcao,
                        gregas_opcao, margem_lancador_stress, preco_black76,
                        preco_opcao, volatilidade_implicita)
from arm.ordens import Lado  # noqa: E402
from arm.simulacao import contrato_acai  # noqa: E402
from arm.simulacao_v3 import cenarios_v3  # noqa: E402
from arm.swap_barter import BarterRazao, SwapPreco  # noqa: E402


def mesa_v3(capital_casa=50_000.0):
    mesa = MesaV1(contrato_acai(), semente=42)
    mesa.montar_padrao()
    v3 = MesaV3(mesa)
    v3.abrir_contas_cascata(capital_casa)
    return v3


class TestPrecificacaoGregas(unittest.TestCase):
    def test_paridade_put_call(self):
        for juros in (0.0, 0.10):
            call = preco_black76(TipoOpcao.CALL, 18, 16, 0.25, 0.4, juros)
            put = preco_black76(TipoOpcao.PUT, 18, 16, 0.25, 0.4, juros)
            esperado = math.exp(-juros * 0.25) * (18 - 16)
            self.assertAlmostEqual(call - put, esperado, places=10)

    def test_gregas_vs_diferencas_finitas(self):
        F, K, T, s, r, h = 18.0, 16.0, 0.25, 0.4, 0.10, 1e-5
        for tipo in TipoOpcao:
            g = gregas_opcao(tipo, F, K, T, s, r)
            fd_delta = (preco_black76(tipo, F + h, K, T, s, r)
                        - preco_black76(tipo, F - h, K, T, s, r)) / (2 * h)
            fd_gama = (preco_black76(tipo, F + h, K, T, s, r)
                       - 2 * preco_black76(tipo, F, K, T, s, r)
                       + preco_black76(tipo, F - h, K, T, s, r)) / h ** 2
            fd_vega = (preco_black76(tipo, F, K, T, s + h, r)
                       - preco_black76(tipo, F, K, T, s - h, r)) / (2 * h)
            fd_theta = (preco_black76(tipo, F, K, T - h, s, r)
                        - preco_black76(tipo, F, K, T + h, s, r)) / (2 * h)
            fd_rho = (preco_black76(tipo, F, K, T, s, r + h)
                      - preco_black76(tipo, F, K, T, s, r - h)) / (2 * h)
            self.assertAlmostEqual(g.delta, fd_delta, places=5)
            self.assertAlmostEqual(g.gama, fd_gama, places=4)
            self.assertAlmostEqual(g.vega, fd_vega, places=5)
            self.assertAlmostEqual(g.theta_financeiro, fd_theta, places=5)
            self.assertAlmostEqual(g.rho, fd_rho, places=5)
            self.assertEqual(g.theta_perecivel, 0.0)

    def test_theta_perecivel_decomposto_e_acelera(self):
        per = CondicoesPerecibilidade(lambda_base=0.8, multiplicador_x=1.5)
        g = gregas_opcao(TipoOpcao.PUT, 18, 18, 0.25, 0.4,
                         perecibilidade=per, idade_lote_anos=30 / 365)
        self.assertLess(g.theta_perecivel, 0)
        self.assertLess(g.theta_total, g.theta_financeiro)
        # Diferença finita: idade avança e tenor cai ao mesmo tempo.
        h = 1e-6
        fd = (preco_opcao(TipoOpcao.PUT, 18, 18, 0.25 - h, 0.4,
                          perecibilidade=per, idade_lote_anos=30 / 365 + h)
              - preco_opcao(TipoOpcao.PUT, 18, 18, 0.25 + h, 0.4,
                            perecibilidade=per,
                            idade_lote_anos=30 / 365 - h)) / (2 * h)
        self.assertAlmostEqual(g.theta_total, fd, places=5)
        # Sobrevivência cai com o tempo e com X pior.
        self.assertLess(per.sobrevivencia(90 / 365),
                        per.sobrevivencia(30 / 365))
        frio = CondicoesPerecibilidade(0.8, 0.5)
        self.assertGreater(frio.sobrevivencia(90 / 365),
                           per.sobrevivencia(90 / 365))

    def test_vol_implicita_recupera_e_rejeita_abaixo_intrinseco(self):
        preco = preco_black76(TipoOpcao.PUT, 18, 16, 0.25, 0.37)
        self.assertAlmostEqual(
            volatilidade_implicita(TipoOpcao.PUT, preco, 18, 16, 0.25),
            0.37, places=6)
        with self.assertRaises(ValueError):
            volatilidade_implicita(TipoOpcao.CALL, 0.5, 18, 16, 0.25)


class TestSuperficie(unittest.TestCase):
    def test_superficie_hipotese_sem_arbitragem_basica(self):
        sup = SuperficieVolatilidade()
        self.assertEqual(sup.origem, "hipotese")
        self.assertEqual(sup.amostra_negocios, 0)
        self.assertEqual(sup.validar_sem_arbitragem(18.0), [])
        # Skew de put: vol em strike baixo > ATM > strike alto (nesta grade).
        self.assertGreater(sup.volatilidade(0.25, 0.7 * 18, 18),
                           sup.volatilidade(0.25, 18, 18))
        self.assertGreater(sup.volatilidade(0.25, 18, 18),
                           sup.volatilidade(0.25, 1.3 * 18, 18))

    def test_superficie_detecta_violacao_e_catalogo_nao_inventa(self):
        grade_ruim = tuple(tuple(0.9 - 0.2 * i for _ in range(5))
                           for i in range(4))  # variância total pode cair
        sup = SuperficieVolatilidade(grade=grade_ruim)
        self.assertTrue(sup.validar_sem_arbitragem(18.0))
        catalogo = CatalogoSuperficies()
        catalogo.registrar(SuperficieVolatilidade())
        self.assertIsNotNone(catalogo.obter("produtor", "belem-pa", "normal"))
        with self.assertRaises(KeyError):
            catalogo.obter("varejo", "macapa-ap", "choque")


class TestOpcoesMesa(unittest.TestCase):
    def _put(self, v3):
        put = Opcao("ACAI-PUT-16-3M", "ACAI-PERP", TipoOpcao.PUT, 16.0, "3M")
        v3.registrar_opcao(put)
        return put

    def test_payoff_vencimento_media_periodo(self):
        v3 = mesa_v3()
        put = self._put(v3)
        premio = preco_opcao(TipoOpcao.PUT, 18, 16, 0.25, 0.4)
        caixa_inicial = v3.mesa.clearing.caixa_total()
        r = v3.negociar_opcao("produtor_01", "cooperativa_01", put.simbolo,
                              10, premio, 18.0, 0.25, 0.4)
        self.assertTrue(r.executado)
        venc = v3.liquidar_vencimento(put.simbolo, [14.0] * 20)
        self.assertTrue(venc.liquidado)
        self.assertEqual(venc.referencia_media, 14.0)
        self.assertAlmostEqual(venc.payoff_total_pago, 2_000.0)
        self.assertEqual(venc.haircut_vencedores, 0.0)
        v3.mesa.clearing.marcar_a_mercado(18.0)
        self.assertAlmostEqual(v3.mesa.clearing.caixa_total(),
                               caixa_inicial, places=6)

    def test_comprador_sem_chamada_alem_premio(self):
        v3 = mesa_v3()
        put = self._put(v3)
        premio = preco_opcao(TipoOpcao.PUT, 18, 16, 0.25, 0.4)
        v3.negociar_opcao("produtor_01", "cooperativa_01", put.simbolo,
                          10, premio, 18.0, 0.25, 0.4)
        caixa_apos_premio = v3.mesa.clearing.contas["produtor_01"].caixa
        # Referência sobe: put perde valor; comprador não é chamado.
        marcacao = v3.marcar_opcoes(forward=24.0, tempo_anos=0.25,
                                    volatilidade=0.4)
        self.assertNotIn("produtor_01", marcacao["chamadas_margem"])
        self.assertEqual(v3.mesa.clearing.contas["produtor_01"].caixa,
                         caixa_apos_premio)
        self.assertEqual(v3.margem_reservada.get("produtor_01", 0.0), 0.0)

    def test_lancador_margem_stress_e_rejeicao_sem_margem(self):
        v3 = mesa_v3()
        put = self._put(v3)
        margem = margem_lancador_stress(put, 10, 18.0, 0.25, 0.4, 0.6)
        self.assertGreater(margem, 0)
        v3.mesa.abrir_participante("lancador_pobre", 100.0, tipo="varejo")
        r = v3.negociar_opcao("produtor_01", "lancador_pobre", put.simbolo,
                              10, 0.6, 18.0, 0.25, 0.4)
        self.assertFalse(r.executado)
        self.assertTrue(any(a.tipo == "opcao_sem_margem_lancador"
                            for a in v3.mesa.vigilancia.alertas))

    def test_chamada_margem_lancador_quando_caixa_fura(self):
        v3 = mesa_v3()
        put = self._put(v3)
        premio = preco_opcao(TipoOpcao.PUT, 18, 16, 0.25, 0.4)
        v3.negociar_opcao("produtor_01", "cooperativa_01", put.simbolo,
                          10, premio, 18.0, 0.25, 0.4)
        # Drena caixa do lançador (simula perda em outra frente).
        v3.mesa.clearing.contas["cooperativa_01"].caixa = 10.0
        marcacao = v3.marcar_opcoes(forward=13.0, tempo_anos=0.25,
                                    volatilidade=0.6)
        self.assertIn("cooperativa_01", marcacao["chamadas_margem"])
        self.assertTrue(any(a.tipo == "chamada_margem_opcao"
                            for a in v3.mesa.vigilancia.alertas))

    def test_wash_opcao_prevenido(self):
        v3 = mesa_v3()
        put = self._put(v3)
        r = v3.negociar_opcao("produtor_01", "produtor_01", put.simbolo,
                              1, 0.6, 18.0, 0.25, 0.4)
        self.assertFalse(r.executado)

    def test_contingencia_referencia_e_adiamento(self):
        v3 = mesa_v3()
        put = self._put(v3)
        premio = preco_opcao(TipoOpcao.PUT, 18, 16, 0.25, 0.4)
        v3.negociar_opcao("produtor_01", "cooperativa_01", put.simbolo,
                          10, premio, 18.0, 0.25, 0.4)
        # Poucas observações e sem última válida: adia, posição fica.
        adiado = v3.liquidar_vencimento(put.simbolo, [14.0, 14.0, 14.0])
        self.assertFalse(adiado.liquidado)
        self.assertEqual(v3.posicao_opcao("produtor_01", put.simbolo), 10)
        # Com última válida declarada: contingência registrada e liquida.
        venc = v3.liquidar_vencimento(
            put.simbolo, [14.0] * 5, ultima_referencia_valida=14.0)
        self.assertTrue(venc.liquidado)
        self.assertTrue(venc.contingencia)
        self.assertTrue(any(a.tipo == "contingencia_referencia_opcao"
                            for a in v3.mesa.vigilancia.alertas))


class TestCascata(unittest.TestCase):
    def test_ordem_absorcao_com_adl_por_ultimo(self):
        cascata = CascataInadimplencia(capital_casa_reservado=1_000.0)
        cascata.contribuir("inadimplente", 500.0)
        cascata.contribuir("outro_a", 1_500.0)
        cascata.contribuir("outro_b", 500.0)
        r = cascata.absorver("inadimplente", perda=10_000.0,
                             margem_disponivel_inadimplente=4_000.0,
                             a_receber_vencedores=10_000.0)
        self.assertEqual(r.ordem_aplicada, [
            "margem_inadimplente", "contribuicao_inadimplente",
            "capital_casa", "fundo_mutualizado", "adl_haircut_vencedores"])
        self.assertEqual(r.margem_inadimplente, 4_000.0)
        self.assertEqual(r.contribuicao_inadimplente, 500.0)
        self.assertEqual(r.capital_casa, 1_000.0)
        self.assertEqual(r.fundo_mutualizado, 2_000.0)
        self.assertEqual(r.adl_haircut_vencedores, 2_500.0)
        self.assertEqual(r.perda_descoberta, 0.0)
        self.assertEqual(cascata.fundo_total, 0.0)
        self.assertEqual(cascata.capital_casa_reservado, 0.0)

    def test_perda_descoberta_explicita_sem_adl(self):
        cascata = CascataInadimplencia(capital_casa_reservado=100.0,
                                       adl_habilitado=False)
        r = cascata.absorver("x", perda=1_000.0,
                             margem_disponivel_inadimplente=200.0,
                             a_receber_vencedores=1_000.0)
        self.assertEqual(r.adl_haircut_vencedores, 0.0)
        self.assertEqual(r.perda_descoberta, 700.0)


class TestHedge(unittest.TestCase):
    def test_hedge_reduz_exposicao_delta(self):
        v3 = mesa_v3()
        v3.mesa.abrir_participante("mm_opcoes", 500_000.0,
                                   tipo="market_maker")
        put = Opcao("ACAI-PUT-18-3M", "ACAI-PERP", TipoOpcao.PUT, 18.0, "3M")
        v3.registrar_opcao(put)
        premio = preco_opcao(TipoOpcao.PUT, 18, 18, 0.25, 0.4)
        v3.negociar_opcao("produtor_01", "mm_opcoes", put.simbolo, 20,
                          premio, 18.0, 0.25, 0.4)
        v3.mesa.atualizar_referencia(18.0)
        delta_antes = v3.delta_opcoes("mm_opcoes", 18.0, 0.25, 0.4)
        self.assertGreater(abs(delta_antes), 5)
        hedge = v3.rebalancear_hedge("mm_opcoes", 18.0, 0.25, 0.4)
        self.assertLess(abs(hedge.delta_residual_contratos), 1.0)
        self.assertLess(abs(hedge.delta_residual_contratos),
                        abs(delta_antes))
        self.assertTrue(v3.mesa.trilha.por_tipo("hedge_dinamico"))


class TestSwapBarter(unittest.TestCase):
    def test_swap_dois_sentidos(self):
        swap = SwapPreco("S", "ACAI-PERP", preco_fixo=18.0)
        self.assertEqual(swap.liquidacao(14.0, 10), 4_000.0)
        self.assertEqual(swap.liquidacao(22.0, 10), -4_000.0)

    def test_barter_razao_e_liquidacao(self):
        self.assertEqual(BarterRazao.razao_mercado(3_000, 120), 25.0)
        self.assertEqual(BarterRazao.razao_mercado(4_200, 105), 40.0)
        barter = BarterRazao("B", "sacas soja", "t KCl", 25.0, toneladas=10)
        self.assertEqual(barter.liquidacao(4_200, 105), 15_750.0)
        # Mercado mais barato que a trava: quem travou paga.
        self.assertLess(barter.liquidacao(2_400, 120), 0)

    def test_swap_barter_mesa_conserva_caixa(self):
        v3 = mesa_v3()
        caixa = v3.mesa.clearing.caixa_total()
        swap = SwapPreco("S", "ACAI-PERP", preco_fixo=18.0)
        v3.liquidar_swap("produtor_01", "industria_01", swap, 14.0, 10)
        barter = BarterRazao("B", "sacas soja", "t KCl", 25.0, toneladas=10)
        v3.liquidar_barter("produtor_01", "cooperativa_01", barter,
                           4_200, 105)
        self.assertAlmostEqual(v3.mesa.clearing.caixa_total(), caixa,
                               places=6)


class TestExecucaoFatiada(unittest.TestCase):
    def _mesa_cotada(self):
        v3 = mesa_v3()
        v3.mesa.atualizar_referencia(18.0)
        return v3

    def test_twap_fatias_iguais_e_executa(self):
        v3 = self._mesa_cotada()
        twap = ExecutorFatiado(v3.mesa, "industria_01", Lado.COMPRA, 15,
                               AlgoritmoExecucao.TWAP, horizonte_passos=5)
        r = twap.rodar()
        self.assertEqual(r.fatias_enviadas, [3, 3, 3, 3, 3])
        self.assertEqual(r.executado, 15)
        self.assertEqual(r.residuo, 0)
        self.assertIsNotNone(r.preco_medio)

    def test_vwap_proporcional_ao_perfil(self):
        v3 = self._mesa_cotada()
        vwap = ExecutorFatiado(v3.mesa, "industria_01", Lado.COMPRA, 20,
                               AlgoritmoExecucao.VWAP, horizonte_passos=4,
                               perfil_volume=(1, 2, 3, 4))
        r = vwap.rodar()
        self.assertEqual(r.fatias_enviadas, [2, 4, 6, 8])
        self.assertEqual(r.executado, 20)

    def test_pov_participa_do_volume_observado(self):
        v3 = self._mesa_cotada()
        pov = ExecutorFatiado(v3.mesa, "industria_01", Lado.COMPRA, 20,
                              AlgoritmoExecucao.POV, horizonte_passos=3,
                              participacao_pct=0.20)
        r = pov.rodar(volumes_observados=[50, 0, 100])
        self.assertEqual(r.fatias_enviadas[0], 10)
        self.assertEqual(r.fatias_enviadas[1], 0)   # volume zero, fatia zero
        self.assertEqual(r.executado, 20)

    def test_iceberg_repoe_fatia_visivel(self):
        v3 = self._mesa_cotada()
        iceberg = OrdemIceberg(v3.mesa, "especulador_01", Lado.COMPRA, 9,
                               quantidade_visivel=3, preco_limite=18.15)
        r = iceberg.executar()
        self.assertEqual(r.fatias_enviadas, [3, 3, 3])
        self.assertEqual(r.executado, 9)
        self.assertEqual(len(v3.mesa.trilha.por_tipo("iceberg_reposicao")), 3)

    def test_iceberg_sem_liquidez_reporta_residuo(self):
        v3 = self._mesa_cotada()
        iceberg = OrdemIceberg(v3.mesa, "especulador_01", Lado.COMPRA, 9,
                               quantidade_visivel=3, preco_limite=17.00)
        r = iceberg.executar()
        self.assertEqual(r.executado, 0)
        self.assertEqual(r.residuo, 9)


class TestCenariosV3(unittest.TestCase):
    def test_cenarios_conservam_caixa_e_determinismo(self):
        resultados = cenarios_v3()
        self.assertEqual(len(resultados), 6)
        for r in resultados:
            self.assertAlmostEqual(r.conservacao_caixa, 0.0, places=6,
                                   msg=r.nome)
        de_novo = cenarios_v3()
        self.assertEqual([r.linhas for r in resultados],
                         [r.linhas for r in de_novo])

    def test_erro_hedge_salto_maior_que_calmo(self):
        cenario_c = cenarios_v3()[2]
        self.assertLess(cenario_c.dados["erro_salto"],
                        cenario_c.dados["erro_calmo"])


if __name__ == "__main__":
    unittest.main()
