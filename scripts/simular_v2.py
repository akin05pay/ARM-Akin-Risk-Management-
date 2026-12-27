#!/usr/bin/env python3
"""Roda os cenários do ARM v2 (spreads/leilões/RFQ). SIMULAÇÃO."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.simulacao_v2 import cenarios_v2  # noqa: E402


def main() -> int:
    print("=" * 72)
    print("ARM v2 — SIMULAÇÃO (spreads, leilões, RFQ/block, funding, stress)")
    print("Contratos ligados de açaí: produtor/varejo/Macapá/futuro safra,")
    print("referências simuladas correlacionadas, sem dinheiro real")
    print("=" * 72)
    for r in cenarios_v2():
        print(f"\n{r.nome}")
        for linha in r.linhas:
            print(f"  {linha}")
        for alerta in r.alertas:
            print(f"  ALERTA vigilância: {alerta}")
        print(f"  conservação de caixa (final - inicial, após marcação): "
              f"R$ {r.conservacao_caixa:,.2f}")
    print("\nSIMULAÇÃO encerrada. PnL simulado não é resultado esperado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
