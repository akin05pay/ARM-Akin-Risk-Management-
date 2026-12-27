"""Testes do ARM v1 (livro e matching, simulação).

Rodar: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.mesa_v1 import MesaV1
from arm.ordens import StatusOrdem, TipoOrdem, Validade
from arm.simulacao import contrato_acai
from arm.simulacao_v1 import cenarios_v1


def mesa_basica(referencia=18.0, **kwargs):
    mesa = MesaV1(contrato_acai(), semente=42,
                  referencia_inicial=referencia, **kwargs)
    mesa.montar_padrao()
    return mesa


class TestPrioridadeEParcial(unittest.TestCase):
    def test_melhor_preco_primeiro_e_fifo_no_empate(self):
        mesa = mesa_basica()
        # Três vendas descansando: pior preço primeiro na chegada.
        mesa.enviar_ordem("especulador_01", "venda", TipoOrdem.LIMITADA, 5,
                          preco=18.20)
        primeira_barata = mesa.enviar_ordem(
            "cooperativa_01", "venda", TipoOrdem.LIMITADA, 5, preco=18.05).ordem
        segunda_barata = mesa.enviar_ordem(
            "produtor_01", "venda", TipoOrdem.LIMITADA, 5, preco=18.05).ordem
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.LIMITADA, 7, preco=18.30)
        # Melhor preço primeiro; no empate de 18,05, quem chegou antes.
        self.assertEqual([f.vendedor for f in resultado.fills],
                         ["cooperativa_01", "produtor_01"])
        self.assertEqual([f.contratos for f in resultado.fills], [5, 2])
        self.assertTrue(all(f.preco == 18.05 for f in resultado.fills))
        self.assertEqual(primeira_barata.status, StatusOrdem.EXECUTADA)
        self.assertEqual(segunda_barata.status, StatusOrdem.PARCIAL)
        self.assertEqual(segunda_barata.restante, 3)

    def test_fill_parcial_e_resto_descansa_gtc(self):
        mesa = mesa_basica()
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 4,
                          preco=18.00)
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.LIMITADA, 10, preco=18.00)
        self.assertEqual(sum(f.contratos for f in resultado.fills), 4)
        self.assertEqual(resultado.ordem.status, StatusOrdem.PARCIAL)
        self.assertEqual(resultado.ordem.restante, 6)
        self.assertEqual(mesa.market_data()["melhor_bid"], 18.00)

    def test_preco_do_negocio_e_o_da_ordem_descansando(self):
        mesa = mesa_basica()
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 5,
                          preco=17.90)
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.LIMITADA, 5, preco=18.50)
        self.assertEqual(resultado.fills[0].preco, 17.90)


class TestValidades(unittest.TestCase):
    def test_ioc_executa_o_que_da_e_cancela_resto(self):
        mesa = mesa_basica()
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 3,
                          preco=18.00)
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.LIMITADA, 10, preco=18.00,
                                      validade=Validade.IOC)
        self.assertEqual(sum(f.contratos for f in resultado.fills), 3)
        self.assertEqual(resultado.ordem.status, StatusOrdem.CANCELADA)
        self.assertEqual(mesa.livro.ordens_abertas("industria_01"), [])

    def test_fok_tudo_ou_nada(self):
        mesa = mesa_basica()
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 4,
                          preco=18.00)
        sem_liquidez = mesa.enviar_ordem("industria_01", "compra",
                                         TipoOrdem.LIMITADA, 10, preco=18.00,
                                         validade=Validade.FOK)
        self.assertEqual(sem_liquidez.fills, [])
        self.assertEqual(sem_liquidez.ordem.status, StatusOrdem.CANCELADA)
        # O livro não foi tocado pela FOK que falhou.
        self.assertEqual(mesa.market_data()["melhor_ask"], 18.00)
        com_liquidez = mesa.enviar_ordem("industria_01", "compra",
                                         TipoOrdem.LIMITADA, 4, preco=18.00,
                                         validade=Validade.FOK)
        self.assertEqual(sum(f.contratos for f in com_liquidez.fills), 4)
        self.assertEqual(com_liquidez.ordem.status, StatusOrdem.EXECUTADA)

    def test_day_expira_no_encerramento_gtc_fica(self):
        mesa = mesa_basica()
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 5,
                          preco=19.00, validade=Validade.DAY)
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 5,
                          preco=19.10, validade=Validade.GTC)
        resultado = mesa.encerrar_sessao()
        self.assertEqual(resultado["expiradas"], 1)
        abertas = mesa.livro.ordens_abertas("produtor_01")
        self.assertEqual(len(abertas), 1)
        self.assertEqual(abertas[0].preco, 19.10)


class TestStopEMercado(unittest.TestCase):
    def test_stop_nao_dispara_antes_do_gatilho_e_dispara_depois(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        stop = mesa.enviar_ordem("especulador_01", "compra", TipoOrdem.STOP,
                                 5, preco_stop=19.00).ordem
        self.assertEqual(stop.status, StatusOrdem.DORMENTE)
        mesa.atualizar_referencia(18.50)
        self.assertEqual(stop.status, StatusOrdem.DORMENTE)
        mesa.atualizar_referencia(19.10)
        self.assertEqual(stop.executada, 5)
        self.assertEqual(stop.status, StatusOrdem.EXECUTADA)
        self.assertEqual(len(mesa.trilha.por_tipo("stop_disparado")), 1)

    def test_stop_limit_descansa_no_preco_limite(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        stop = mesa.enviar_ordem("produtor_01", "venda",
                                 TipoOrdem.STOP_LIMIT, 5, preco=17.00,
                                 preco_stop=17.50).ordem
        mesa.atualizar_referencia(17.40)
        # Disparou, mas o limite de 17,00 está abaixo dos bids recotados:
        # executa contra bid melhor que o limite ou descansa como ask.
        self.assertIn(stop.status, (StatusOrdem.EXECUTADA,
                                    StatusOrdem.PARCIAL, StatusOrdem.ABERTA))
        self.assertEqual(len(mesa.trilha.por_tipo("stop_disparado")), 1)

    def test_mercado_respeita_collar_de_protecao(self):
        mesa = mesa_basica(collar_pct=0.05)
        mesa.enviar_ordem("especulador_01", "venda", TipoOrdem.LIMITADA, 5,
                          preco=20.00)  # muito acima da referência 18,00
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.MERCADO, 5)
        self.assertEqual(resultado.fills, [])
        self.assertEqual(resultado.ordem.status, StatusOrdem.CANCELADA)


class TestCancelamentoEAlteracao(unittest.TestCase):
    def test_cancelamento_remove_do_livro_e_registra_trilha(self):
        mesa = mesa_basica()
        ordem = mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA,
                                  5, preco=19.00).ordem
        cancelada = mesa.cancelar_ordem("produtor_01", ordem.id)
        self.assertEqual(cancelada.status, StatusOrdem.CANCELADA)
        self.assertIsNone(mesa.market_data()["melhor_ask"])
        tipos = [e.tipo for e in mesa.trilha.da_ordem(ordem.id)]
        self.assertEqual(tipos, ["ordem_recebida", "ordem_aceita",
                                 "ordem_cancelada"])

    def test_alterar_preco_perde_prioridade_reduzir_quantidade_mantem(self):
        mesa = mesa_basica()
        a = mesa.enviar_ordem("cooperativa_01", "venda", TipoOrdem.LIMITADA,
                              10, preco=18.05).ordem
        b = mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA,
                              10, preco=18.05).ordem
        seq_a = a.seq
        mesa.alterar_ordem("cooperativa_01", a.id, nova_quantidade=6)
        self.assertEqual(a.seq, seq_a)          # reduzir mantém fila
        self.assertEqual(a.restante, 6)
        mesa.alterar_ordem("cooperativa_01", a.id, novo_preco=18.06)
        self.assertGreater(a.seq, b.seq)        # mudar preço vai pro fim
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.LIMITADA, 10, preco=18.10)
        self.assertEqual(resultado.fills[0].vendedor, "produtor_01")


class TestRiscoMargemEVigilancia(unittest.TestCase):
    def test_ordem_sem_margem_e_rejeitada_com_motivo(self):
        mesa = mesa_basica()
        mesa.abrir_participante("pobre_01", 1_000.0, tipo="varejo")
        resultado = mesa.enviar_ordem("pobre_01", "compra",
                                      TipoOrdem.LIMITADA, 50, preco=18.00)
        self.assertTrue(resultado.rejeitada)
        self.assertIn("margem", resultado.motivo)
        self.assertEqual(mesa.livro.ordens_abertas("pobre_01"), [])

    def test_preco_fora_do_tick_e_rejeitado(self):
        mesa = mesa_basica()
        resultado = mesa.enviar_ordem("produtor_01", "venda",
                                      TipoOrdem.LIMITADA, 5, preco=18.005)
        self.assertTrue(resultado.rejeitada)
        self.assertIn("tick", resultado.motivo)

    def test_wash_prevenido_e_alertado(self):
        mesa = mesa_basica()
        mesa.enviar_ordem("varejo_01", "venda", TipoOrdem.LIMITADA, 3,
                          preco=18.00)
        resultado = mesa.enviar_ordem("varejo_01", "compra",
                                      TipoOrdem.LIMITADA, 3, preco=18.10)
        self.assertEqual(resultado.fills, [])
        self.assertEqual(mesa.clearing.contas["varejo_01"].posicao, 0.0)
        alertas = [a for a in mesa.vigilancia.alertas
                   if a.tipo == "wash_prevenido"]
        self.assertEqual(len(alertas), 1)

    def test_casa_nao_negocia_com_casa(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        mesa.atualizar_referencia(19.50)  # recota tudo ao redor da nova ref.
        negocios_casa = [n for n in mesa.livro.negocios
                         if n.tipo_comprador in ("bot_casa", "amm", "rlp")
                         and n.tipo_vendedor in ("bot_casa", "amm", "rlp")]
        self.assertEqual(negocios_casa, [])
        self.assertEqual([a for a in mesa.vigilancia.alertas
                          if a.tipo == "wash_prevenido"], [])

    def test_cancelamento_em_massa_gera_alerta_nao_acusacao(self):
        mesa = mesa_basica()
        for i in range(6):
            ordem = mesa.enviar_ordem(
                "especulador_01", "compra", TipoOrdem.LIMITADA, 12,
                preco=round(16.50 - i * 0.10, 2)).ordem
            mesa.cancelar_ordem("especulador_01", ordem.id)
        alertas = [a for a in mesa.vigilancia.alertas
                   if a.tipo == "cancelamento_em_massa"]
        self.assertEqual(len(alertas), 1)
        self.assertIn("não acusação", alertas[0].detalhe)

    def test_rlp_so_atende_varejo(self):
        mesa = mesa_basica()
        mesa.cotar_provedores()
        # Indústria comprando a mercado não pode tomar a cotação RLP:
        # executa contra livro público, nunca contra "rlp".
        resultado = mesa.enviar_ordem("industria_01", "compra",
                                      TipoOrdem.MERCADO, 3)
        self.assertTrue(resultado.fills)
        self.assertTrue(all(f.vendedor != "rlp" for f in resultado.fills))
        # Varejo pode, e com preço melhor que o ask público.
        ask_publico = mesa.market_data()["melhor_ask"]
        resultado_varejo = mesa.enviar_ordem("varejo_01", "compra",
                                             TipoOrdem.MERCADO, 2)
        self.assertTrue(any(f.vendedor == "rlp"
                            for f in resultado_varejo.fills))
        preco_rlp = next(f.preco for f in resultado_varejo.fills
                         if f.vendedor == "rlp")
        self.assertLess(preco_rlp, ask_publico)


class TestConservacaoEDeterminismo(unittest.TestCase):
    def test_conservacao_de_caixa_com_livro(self):
        mesa = mesa_basica()
        inicial = mesa.clearing.caixa_total()
        mesa.cotar_provedores()
        mesa.enviar_ordem("produtor_01", "venda", TipoOrdem.LIMITADA, 10,
                          preco=18.05)
        mesa.enviar_ordem("industria_01", "compra", TipoOrdem.MERCADO, 15)
        mesa.enviar_ordem("varejo_01", "compra", TipoOrdem.MERCADO, 2)
        mesa.atualizar_referencia(18.60)
        mesa.encerrar_sessao()
        self.assertAlmostEqual(mesa.clearing.caixa_total(), inicial, places=6)

    def test_cenarios_v1_deterministicos_e_conservam_caixa(self):
        primeira = cenarios_v1()
        segunda = cenarios_v1()
        self.assertEqual(len(primeira), 3)
        for a, b in zip(primeira, segunda):
            self.assertEqual(a.negocios, b.negocios)
            self.assertEqual(a.volume_contratos, b.volume_contratos)
            self.assertAlmostEqual(a.caixa_total_final, b.caixa_total_final,
                                   places=6)
            self.assertAlmostEqual(a.caixa_total_final,
                                   a.caixa_total_inicial, places=6)

    def test_cenario_descoberta_tem_preco_entre_participantes(self):
        descoberta, grande, choque = cenarios_v1()
        self.assertGreater(descoberta.volume_entre_participantes, 0)
        self.assertEqual(grande.volume_contratos, 60)
        self.assertIsNotNone(grande.preco_medio_ordem_grande)
        self.assertEqual(choque.stops_disparados, 2)
        self.assertTrue(choque.alertas)
        self.assertTrue(choque.bots_desligados)


if __name__ == "__main__":
    unittest.main()
