#!/usr/bin/env python3
"""Roda os cenários determinísticos do ARM v0. SIMULAÇÃO, sem dinheiro real."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.simulacao import cenarios  # noqa: E402


def main() -> int:
    print("=" * 72)
    print("ARM v0 — SIMULAÇÃO (sem dinheiro real, sem token, valores ilustrativos)")
    print("Contrato de exemplo: ACAI-PERP, lote de 100 kg, referência simulada")
    print("=" * 72)
    for r in cenarios():
        print(f"\n{r.nome}")
        print(f"  passos: {r.passos} | referência: R$ {r.referencia_inicial:.2f} "
              f"-> R$ {r.referencia_final:.2f}/kg (simulada)")
        print(f"  negócios: {r.negocios} | volume: {r.volume_contratos:.0f} contratos "
              f"(via RLP: {r.volume_rlp:.0f})")
        print(f"  spread médio cotado: {r.spread_medio_bps:.0f} bps")
        print(f"  liquidações: {r.liquidacoes} | pausas circuit breaker: "
              f"{r.pausas_circuit_breaker}")
        print(f"  bots desligados: {', '.join(r.bots_desligados) or 'nenhum'}")
        print(f"  inventário líquido da casa no fim: {r.inventario_casa_final:.0f} contratos")
        print(f"  fundo de garantia simulado: R$ {r.fundo_garantia:,.2f}")
        for tipo, pnl in sorted(r.pnl_por_tipo.items()):
            print(f"  PnL simulado [{tipo}]: R$ {pnl:,.2f}")
        conservacao = r.caixa_total_final - r.caixa_total_inicial
        print(f"  conservação de caixa (final - inicial): R$ {conservacao:,.2f}")
    print("\nSIMULAÇÃO encerrada. PnL simulado não é resultado esperado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
