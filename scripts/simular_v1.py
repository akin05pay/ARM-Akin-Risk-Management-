#!/usr/bin/env python3
"""Roda os cenários do ARM v1 (livro e matching). SIMULAÇÃO, sem dinheiro real."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.simulacao_v1 import cenarios_v1  # noqa: E402


def main() -> int:
    print("=" * 72)
    print("ARM v1 — SIMULAÇÃO (livro de ofertas e matching, sem dinheiro real)")
    print("Contrato de exemplo: ACAI-PERP, lote de 100 kg, referência simulada")
    print("=" * 72)
    for r in cenarios_v1():
        print(f"\n{r.nome}")
        print(f"  negócios: {r.negocios} | volume: {r.volume_contratos} contratos "
              f"(entre participantes: {r.volume_entre_participantes}, "
              f"com a casa: {r.volume_com_casa})")
        print(f"  melhor bid/ask público: {r.melhor_bid} / {r.melhor_ask} | "
              f"último preço: {r.ultimo_preco} | VWAP sessão: "
              f"{r.vwap_sessao:.4f}" if r.vwap_sessao else
              f"  melhor bid/ask público: {r.melhor_bid} / {r.melhor_ask}")
        if r.preco_medio_ordem_grande is not None:
            print(f"  ordem grande: preço médio R$ {r.preco_medio_ordem_grande:.4f}/kg, "
                  f"impacto {r.impacto_bps:.0f} bps sobre o melhor ask")
        print(f"  stops disparados: {r.stops_disparados} | "
              f"liquidações: {r.liquidacoes}")
        print(f"  bots desligados: {', '.join(r.bots_desligados) or 'nenhum'}")
        for alerta in r.alertas:
            print(f"  ALERTA vigilância: {alerta}")
        print(f"  fundo de garantia simulado: R$ {r.fundo_garantia:,.2f}")
        for tipo, pnl in sorted(r.pnl_por_tipo.items()):
            print(f"  PnL simulado [{tipo}]: R$ {pnl:,.2f}")
        conservacao = r.caixa_total_final - r.caixa_total_inicial
        print(f"  conservação de caixa (final - inicial): R$ {conservacao:,.2f}")
    print("\nSIMULAÇÃO encerrada. PnL simulado não é resultado esperado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
