"""Trilha de auditoria e vigilância básica do ARM v1 (simulação).

Vigilância desde o nascimento, como pede o roadmap: wash/self-trade é
prevenido no matching e registrado; cancelamento em massa vira ALERTA
para revisão humana — nunca acusação automática. A trilha é consultável
ordem a ordem: recebida, aceita/rejeitada com motivo, fill, cancelamento,
alteração, disparo de stop, alerta, pausa e liquidação.
"""
from dataclasses import dataclass, field


@dataclass
class EventoAuditoria:
    seq: int
    passo: int
    tipo: str            # ordem_recebida|ordem_aceita|ordem_rejeitada|fill|
                         # ordem_cancelada|ordem_alterada|stop_disparado|
                         # alerta_vigilancia|pausa|liquidacao|sessao
    participante: str = ""
    ordem_id: int | None = None
    detalhe: str = ""
    dados: dict = field(default_factory=dict)


@dataclass
class AlertaVigilancia:
    seq: int
    passo: int
    tipo: str            # wash_prevenido | cancelamento_em_massa
    participante: str
    detalhe: str


class TrilhaAuditoria:
    def __init__(self):
        self.eventos: list[EventoAuditoria] = []
        self._seq = 0

    def registrar(self, passo: int, tipo: str, participante: str = "",
                  ordem_id: int | None = None, detalhe: str = "",
                  **dados) -> EventoAuditoria:
        self._seq += 1
        evento = EventoAuditoria(self._seq, passo, tipo, participante,
                                 ordem_id, detalhe, dados)
        self.eventos.append(evento)
        return evento

    def da_ordem(self, ordem_id: int) -> list[EventoAuditoria]:
        return [e for e in self.eventos if e.ordem_id == ordem_id]

    def do_participante(self, participante: str) -> list[EventoAuditoria]:
        return [e for e in self.eventos if e.participante == participante]

    def por_tipo(self, tipo: str) -> list[EventoAuditoria]:
        return [e for e in self.eventos if e.tipo == tipo]


class Vigilancia:
    """Heurísticas simples e explicáveis. Alerta não é acusação."""

    def __init__(self, janela_passos: int = 5, max_cancelamentos: int = 5,
                 min_contratos_cancelados: int = 50):
        self.janela_passos = janela_passos
        self.max_cancelamentos = max_cancelamentos
        self.min_contratos_cancelados = min_contratos_cancelados
        self.alertas: list[AlertaVigilancia] = []
        self._seq = 0
        # participante -> lista de (passo, contratos cancelados)
        self._cancelamentos: dict[str, list[tuple[int, int]]] = {}
        self._ultimo_alerta_cancelamento: dict[str, int] = {}

    def _alertar(self, passo: int, tipo: str, participante: str,
                 detalhe: str) -> AlertaVigilancia:
        self._seq += 1
        alerta = AlertaVigilancia(self._seq, passo, tipo, participante, detalhe)
        self.alertas.append(alerta)
        return alerta

    def registrar_wash_prevenido(self, passo: int, participante: str,
                                 detalhe: str) -> AlertaVigilancia:
        return self._alertar(passo, "wash_prevenido", participante, detalhe)

    def registrar_alerta(self, passo: int, tipo: str, participante: str,
                         detalhe: str) -> AlertaVigilancia:
        """Alerta genérico da v2: block_fora_da_banda, rfq_sem_competicao,
        rfq_expirada, spread_rejeitado, leilao_sem_negocio etc.
        Alerta é registro para revisão, nunca acusação automática."""
        return self._alertar(passo, tipo, participante, detalhe)

    def registrar_cancelamento(self, passo: int, participante: str,
                               contratos: int) -> AlertaVigilancia | None:
        """Cancelamento voluntário de ordem descansando (não conta refresh
        de provedor, expiração, resto IOC/FOK nem prevenção de wash)."""
        historico = self._cancelamentos.setdefault(participante, [])
        historico.append((passo, contratos))
        recentes = [(p, q) for p, q in historico
                    if passo - p < self.janela_passos]
        self._cancelamentos[participante] = recentes
        total_qtd = sum(q for _, q in recentes)
        if (len(recentes) >= self.max_cancelamentos
                and total_qtd >= self.min_contratos_cancelados
                and passo - self._ultimo_alerta_cancelamento.get(
                    participante, -10**9) >= self.janela_passos):
            self._ultimo_alerta_cancelamento[participante] = passo
            return self._alertar(
                passo, "cancelamento_em_massa", participante,
                f"{len(recentes)} cancelamentos somando {total_qtd} contratos "
                f"em {self.janela_passos} passos — padrão compatível com "
                f"spoofing/layering, revisar (alerta, não acusação)")
        return None
