"""Opções europeias, precificação, gregas, theta perecível e superfície
de volatilidade do ARM v3 (SIMULAÇÃO).

Desenho [Proposta], sem oferta nem promessa de proteção:
- Opção europeia com liquidação financeira contra a MÉDIA da referência
  do Índice no período de liquidação — nunca contra um dia fino/magro.
- Precificação Black-76 (opção sobre futuro/referência forward), modelo
  transparente e reproduzível, com limites escritos: assume volatilidade
  constante no ponto da superfície, distribuição lognormal, sem salto,
  sem custo de transação e referência negociável — nada disso é verdade
  automática num mercado físico perecível. O modelo é régua de simulação,
  não verdade de mercado.
- Volatilidade implícita só existe a partir de preço NEGOCIADO (simulado
  aqui). Sem negócio, a superfície é HIPÓTESE rotulada, nunca observação.
  Dispersão contemporânea entre informantes NÃO é volatilidade temporal
  e não entra na superfície como se fosse.
- Theta perecível: a opção é sobre lote/produção que deteriora. O valor
  comercial segue V(t) = Q0 × S(t,X) × P(t,q), com S a fração ainda
  comercializável. Na simulação, S(t) = exp(-λ(X)·t) com λ ILUSTRATIVO
  (nenhuma curva agronômica real é afirmada). O decaimento total se
  decompõe em theta financeiro (Black-76) + theta perecível (-λ·V):
  o tempo corrói pelo relógio E pela deterioração do lote.
"""
import math
from dataclasses import dataclass, field
from enum import Enum


class TipoOpcao(Enum):
    CALL = "call"
    PUT = "put"


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


@dataclass(frozen=True)
class CondicoesPerecibilidade:
    """Parâmetros ILUSTRATIVOS de deterioração comercial S(t,X).

    lambda_base: taxa anual de perda comercial em condição neutra.
    multiplicador_x: efeito agregado de X (temperatura, umidade,
    refrigeração, variedade, maturação, embalagem, transporte) sobre λ.
    >1 deteriora mais rápido (ex.: sem refrigeração, calor); <1 mais
    devagar (ex.: cadeia do frio). Nenhum valor aqui é medição real.
    """
    lambda_base: float = 0.0
    multiplicador_x: float = 1.0

    def __post_init__(self):
        if self.lambda_base < 0 or self.multiplicador_x <= 0:
            raise ValueError("λ >= 0 e multiplicador X > 0")

    @property
    def lam(self) -> float:
        return self.lambda_base * self.multiplicador_x

    def sobrevivencia(self, t_anos: float) -> float:
        """S(t,X): fração ainda comercializável após t anos."""
        if t_anos < 0:
            raise ValueError("tempo não pode ser negativo")
        return math.exp(-self.lam * t_anos)


@dataclass(frozen=True)
class Gregas:
    delta: float          # dV/dF
    gama: float           # d²V/dF²
    vega: float           # dV/dσ (por 1,00 = 100 p.p. de vol)
    theta_financeiro: float   # dV/dtempo de calendário (por ano), Black-76
    theta_perecivel: float    # -λ·V (por ano), deterioração do lote
    rho: float            # dV/dr (por 1,00 = 100 p.p. de juros)

    @property
    def theta_total(self) -> float:
        return self.theta_financeiro + self.theta_perecivel


def preco_black76(tipo: TipoOpcao, forward: float, strike: float,
                  tempo_anos: float, volatilidade: float,
                  juros: float = 0.0) -> float:
    """Prêmio por unidade (R$/kg) no modelo Black-76. Sem perecibilidade."""
    if forward <= 0 or strike <= 0:
        raise ValueError("forward e strike precisam ser positivos")
    if tempo_anos < 0 or volatilidade < 0:
        raise ValueError("tempo e volatilidade não podem ser negativos")
    desconto = math.exp(-juros * tempo_anos)
    if tempo_anos == 0 or volatilidade == 0:
        intrinseco = (max(forward - strike, 0.0) if tipo is TipoOpcao.CALL
                      else max(strike - forward, 0.0))
        return desconto * intrinseco
    vol_t = volatilidade * math.sqrt(tempo_anos)
    d1 = (math.log(forward / strike) + 0.5 * vol_t * vol_t) / vol_t
    d2 = d1 - vol_t
    if tipo is TipoOpcao.CALL:
        return desconto * (forward * _norm_cdf(d1) - strike * _norm_cdf(d2))
    return desconto * (strike * _norm_cdf(-d2) - forward * _norm_cdf(-d1))


def gregas_black76(tipo: TipoOpcao, forward: float, strike: float,
                   tempo_anos: float, volatilidade: float,
                   juros: float = 0.0) -> Gregas:
    """Gregas analíticas Black-76 (theta_perecivel = 0 aqui)."""
    if forward <= 0 or strike <= 0 or tempo_anos <= 0 or volatilidade <= 0:
        raise ValueError("gregas exigem F, K, T e σ positivos")
    desconto = math.exp(-juros * tempo_anos)
    vol_t = volatilidade * math.sqrt(tempo_anos)
    d1 = (math.log(forward / strike) + 0.5 * vol_t * vol_t) / vol_t
    d2 = d1 - vol_t
    pdf = _norm_pdf(d1)
    gama = desconto * pdf / (forward * vol_t)
    vega = desconto * forward * pdf * math.sqrt(tempo_anos)
    # Theta de calendário (tempo passa, T cai): sinal padrão de mercado.
    termo_vol = -desconto * forward * pdf * volatilidade / (
        2.0 * math.sqrt(tempo_anos))
    if tipo is TipoOpcao.CALL:
        delta = desconto * _norm_cdf(d1)
        theta = termo_vol + juros * desconto * (
            forward * _norm_cdf(d1) - strike * _norm_cdf(d2))
        rho = -tempo_anos * desconto * (
            forward * _norm_cdf(d1) - strike * _norm_cdf(d2))
    else:
        delta = -desconto * _norm_cdf(-d1)
        theta = termo_vol + juros * desconto * (
            strike * _norm_cdf(-d2) - forward * _norm_cdf(-d1))
        rho = -tempo_anos * desconto * (
            strike * _norm_cdf(-d2) - forward * _norm_cdf(-d1))
    return Gregas(delta=delta, gama=gama, vega=vega,
                  theta_financeiro=theta, theta_perecivel=0.0, rho=rho)


def preco_opcao(tipo: TipoOpcao, forward: float, strike: float,
                tempo_anos: float, volatilidade: float,
                juros: float = 0.0,
                perecibilidade: CondicoesPerecibilidade | None = None,
                idade_lote_anos: float = 0.0) -> float:
    """Prêmio por unidade incluindo o fator de sobrevivência do lote.

    V = S(idade do lote, X) × V_Black76. Com λ=0, é Black-76 puro.
    """
    base = preco_black76(tipo, forward, strike, tempo_anos,
                         volatilidade, juros)
    if perecibilidade is None:
        return base
    return perecibilidade.sobrevivencia(idade_lote_anos) * base


def gregas_opcao(tipo: TipoOpcao, forward: float, strike: float,
                 tempo_anos: float, volatilidade: float,
                 juros: float = 0.0,
                 perecibilidade: CondicoesPerecibilidade | None = None,
                 idade_lote_anos: float = 0.0) -> Gregas:
    """Gregas com decomposição do theta: financeiro + perecível (-λ·V)."""
    g = gregas_black76(tipo, forward, strike, tempo_anos, volatilidade,
                       juros)
    if perecibilidade is None or perecibilidade.lam == 0:
        return g
    s = perecibilidade.sobrevivencia(idade_lote_anos)
    valor = s * preco_black76(tipo, forward, strike, tempo_anos,
                              volatilidade, juros)
    return Gregas(
        delta=s * g.delta, gama=s * g.gama, vega=s * g.vega,
        theta_financeiro=s * g.theta_financeiro,
        theta_perecivel=-perecibilidade.lam * valor,
        rho=s * g.rho)


def volatilidade_implicita(tipo: TipoOpcao, preco_negociado: float,
                           forward: float, strike: float,
                           tempo_anos: float, juros: float = 0.0,
                           tolerancia: float = 1e-10) -> float:
    """Vol implícita de um preço NEGOCIADO (bissecção). Sem negócio, não há
    vol implícita — superfície sem negócio é hipótese, não observação."""
    if preco_negociado < 0 or tempo_anos <= 0:
        raise ValueError("preço >= 0 e tempo > 0")
    intrinseco = preco_black76(tipo, forward, strike, tempo_anos, 0.0, juros)
    if preco_negociado < intrinseco - 1e-12:
        raise ValueError("preço abaixo do intrínseco: sem vol implícita")
    if abs(preco_negociado - intrinseco) <= 1e-12:
        return 0.0
    lo, hi = 1e-9, 5.0
    if preco_black76(tipo, forward, strike, tempo_anos, hi, juros) \
            < preco_negociado:
        raise ValueError("preço alto demais para vol até 500%")
    for _ in range(200):
        meio = 0.5 * (lo + hi)
        preco = preco_black76(tipo, forward, strike, tempo_anos, meio, juros)
        if abs(preco - preco_negociado) < tolerancia:
            return meio
        if preco < preco_negociado:
            lo = meio
        else:
            hi = meio
    return 0.5 * (lo + hi)


@dataclass
class SuperficieVolatilidade:
    """Superfície σ(tenor, moneyness K/F) HIPÓTESE rotulada ou calibrada
    de negócios simulados — a origem fica registrada, nunca escondida.

    Estrutura para elo/praça/regime: cada superfície carrega suas chaves;
    o catálogo abaixo guarda uma por (elo, praça, regime).
    Interpolação bilinear em (tenor, ln moneyness), com extrapolação
    plana nas bordas (documentada, não inventa curvatura fora da grade).
    """
    elo: str = "produtor"
    praca: str = "belem-pa"
    regime: str = "normal"        # normal | safra | entressafra | choque...
    origem: str = "hipotese"      # hipotese | negocios_simulados
    amostra_negocios: int = 0     # negócios que sustentam a superfície
    tenores_anos: tuple[float, ...] = (1 / 12, 3 / 12, 6 / 12, 1.0)
    moneyness: tuple[float, ...] = (0.7, 0.85, 1.0, 1.15, 1.3)
    # grade[tenor][moneyness] = volatilidade anual
    grade: tuple[tuple[float, ...], ...] = field(default_factory=tuple)

    def __post_init__(self):
        if not self.grade:
            # Hipótese padrão ilustrativa: skew de put (vol maior em
            # strike baixo — medo de queda do físico), smile leve e
            # estrutura a termo crescente devagar. NÃO é medição.
            linhas = []
            for t in self.tenores_anos:
                linha = []
                for m in self.moneyness:
                    ln_m = math.log(m)
                    sigma = (0.38 - 0.10 * ln_m + 0.25 * ln_m * ln_m
                             + 0.03 * math.sqrt(t))
                    linha.append(round(sigma, 6))
                linhas.append(tuple(linha))
            self.grade = tuple(linhas)
        if len(self.grade) != len(self.tenores_anos) or any(
                len(l) != len(self.moneyness) for l in self.grade):
            raise ValueError("grade incompatível com tenores × moneyness")
        if any(s <= 0 for linha in self.grade for s in linha):
            raise ValueError("volatilidade da grade precisa ser positiva")

    @staticmethod
    def _interpola(x: float, xs: tuple[float, ...],
                   ys: tuple[float, ...]) -> float:
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]
        for i in range(1, len(xs)):
            if x <= xs[i]:
                peso = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
                return ys[i - 1] + peso * (ys[i] - ys[i - 1])
        return ys[-1]

    def volatilidade(self, tenor_anos: float, strike: float,
                     forward: float) -> float:
        if tenor_anos <= 0 or strike <= 0 or forward <= 0:
            raise ValueError("tenor, strike e forward positivos")
        ln_m = math.log(strike / forward)
        ln_grade = tuple(math.log(m) for m in self.moneyness)
        por_tenor = tuple(
            self._interpola(ln_m, ln_grade, linha) for linha in self.grade)
        return self._interpola(tenor_anos, self.tenores_anos, por_tenor)

    def validar_sem_arbitragem(self, forward: float = 18.0,
                               juros: float = 0.0) -> list[str]:
        """Checagens básicas (não é prova completa de não-arbitragem):
        - variância total σ²T não decrescente em tenor, por moneyness;
        - preço da call decrescente e convexo em strike, por tenor;
        - paridade put-call no modelo, por ponto da grade.
        Retorna lista de violações (vazia = passou nas checagens)."""
        violacoes: list[str] = []
        for j, m in enumerate(self.moneyness):
            anterior = -1.0
            for i, t in enumerate(self.tenores_anos):
                total = self.grade[i][j] ** 2 * t
                if total < anterior - 1e-12:
                    violacoes.append(
                        f"variância total cai em tenor (moneyness {m})")
                anterior = total
        for i, t in enumerate(self.tenores_anos):
            precos = [preco_black76(TipoOpcao.CALL, forward, m * forward,
                                    t, self.grade[i][j], juros)
                      for j, m in enumerate(self.moneyness)]
            for j in range(1, len(precos)):
                if precos[j] > precos[j - 1] + 1e-9:
                    violacoes.append(
                        f"call sobe com strike (tenor {t:.3f})")
            for j in range(1, len(precos) - 1):
                # convexidade com strikes não uniformes: inclinações
                k0, k1, k2 = (self.moneyness[j - 1] * forward,
                              self.moneyness[j] * forward,
                              self.moneyness[j + 1] * forward)
                incl1 = (precos[j] - precos[j - 1]) / (k1 - k0)
                incl2 = (precos[j + 1] - precos[j]) / (k2 - k1)
                if incl2 < incl1 - 1e-9:
                    violacoes.append(
                        f"call não convexa em strike (tenor {t:.3f})")
            for j, m in enumerate(self.moneyness):
                k = m * forward
                call = precos[j]
                put = preco_black76(TipoOpcao.PUT, forward, k, t,
                                    self.grade[i][j], juros)
                paridade = math.exp(-juros * t) * (forward - k)
                if abs((call - put) - paridade) > 1e-8:
                    violacoes.append(
                        f"paridade put-call violada (tenor {t:.3f}, m {m})")
        return violacoes


@dataclass
class CatalogoSuperficies:
    """Uma superfície por (elo, praça, regime). Chave ausente não inventa
    superfície: quem pede precisa declarar a hipótese."""
    superficies: dict[tuple[str, str, str], SuperficieVolatilidade] = \
        field(default_factory=dict)

    def registrar(self, superficie: SuperficieVolatilidade) -> None:
        chave = (superficie.elo, superficie.praca, superficie.regime)
        self.superficies[chave] = superficie

    def obter(self, elo: str, praca: str,
              regime: str) -> SuperficieVolatilidade:
        chave = (elo, praca, regime)
        if chave not in self.superficies:
            raise KeyError(f"sem superfície declarada para {chave}")
        return self.superficies[chave]


@dataclass(frozen=True)
class Opcao:
    """Especificação de opção europeia liquidada contra média de referência."""
    simbolo: str                 # ex.: ACAI-PUT-16.00-2027-03
    subjacente: str              # ex.: ACAI-PRODUTOR-PERP / célula do Índice
    tipo: TipoOpcao
    strike: float                # R$/unidade canônica
    vencimento: str              # rótulo do vencimento (simulação)
    lote: float = 100.0          # unidades canônicas por contrato
    janela_media_dias: int = 20  # média do período de liquidação
    min_observacoes: int = 10    # mínimo p/ liquidar; abaixo, contingência

    def __post_init__(self):
        if self.strike <= 0 or self.lote <= 0:
            raise ValueError("strike e lote positivos")
        if self.janela_media_dias <= 0 or not (
                0 < self.min_observacoes <= self.janela_media_dias):
            raise ValueError("janela de média / mínimo de observações inválidos")

    def payoff_por_unidade(self, referencia_media: float) -> float:
        if self.tipo is TipoOpcao.CALL:
            return max(referencia_media - self.strike, 0.0)
        return max(self.strike - referencia_media, 0.0)

    def payoff(self, referencia_media: float, contratos: float) -> float:
        """Payoff total do COMPRADOR (contratos > 0)."""
        return self.payoff_por_unidade(referencia_media) * self.lote * contratos


def margem_lancador_stress(opcao: Opcao, contratos: float, forward: float,
                           tempo_anos: float, volatilidade: float,
                           premio_recebido_por_unidade: float,
                           choques_pct: tuple[float, ...] = (
                               -0.40, -0.25, -0.15, 0.15, 0.25, 0.40, 0.60),
                           choque_vol: float = 0.20,
                           juros: float = 0.0) -> float:
    """Margem do LANÇADOR por stress: pior perda de recompra nos cenários
    (choque de forward + alta de vol), líquida do prêmio já recebido.
    Nunca abaixo de zero; call lançada tem perda crescente no choque —
    o teto do cenário é escolha de risco declarada, não garantia."""
    if contratos <= 0:
        raise ValueError("contratos do lançador precisa ser positivo")
    pior = 0.0
    for choque in choques_pct:
        f_chocado = forward * (1.0 + choque)
        valor = preco_black76(opcao.tipo, f_chocado, opcao.strike,
                              max(tempo_anos, 1e-6),
                              volatilidade + choque_vol, juros)
        perda = (valor - premio_recebido_por_unidade) * opcao.lote * contratos
        pior = max(pior, perda)
    # Piso: payoff intrínseco no choque extremo do lado adverso.
    return max(pior, 0.0)
