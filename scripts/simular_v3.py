#!/usr/bin/env python3
"""Roda os cenários do ARM v3 (opções/vol/hedge/cascata). SIMULAÇÃO."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from arm.simulacao_v3 import cenarios_v3  # noqa: E402


def main() -> int:
    print("=" * 72)
    print("ARM v3 — SIMULAÇÃO (opções, volatilidade, hedge dinâmico,")
    print("cascata de inadimplência, swap/barter, execução fatiada)")
    print("Valores ilustrativos, sem dinheiro real, sem promessa de proteção")
    print("=" * 72)
    for r in cenarios_v3():
        print(f"\n{r.nome}")
        for linha in r.linhas:
            print(f"  {linha}")
        for alerta in r.alertas:
            print(f"  ALERTA vigilância: {alerta}")
        print(f"  conservação de caixa (final - inicial, após marcação): "
              f"R$ {r.conservacao_caixa:,.2f}")
    print("\nSIMULAÇÃO encerrada. Prêmio/PnL simulado não é resultado "
          "esperado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
