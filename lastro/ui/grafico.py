"""Gráficos de 12 meses das abas Despesas, Receitas e Balanço (desenhados à mão no canvas do Flet).

Regras visuais combinadas com o Felipe:
- meses que passaram em cor cheia; mês atual com uma faixa de destaque; meses futuros mais claros;
- valor escrito só no mês atual, no maior e no menor; os outros aparecem ao passar o mouse;
- clicar numa coluna abre aquele mês.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import flet as ft
import flet.canvas as cv

from lastro.datas import MESES, mes_atual, somar_meses
from lastro.dinheiro import brl
from lastro.ui import tema as t

ALTURA = 300
ESQ = 64          # espaço dos valores do eixo
DIR = 10
TOPO = 30         # espaço dos rótulos de valor
BASE = 30         # espaço dos nomes dos meses

AZUL_LINHA = "#2563eb"
ROXO_LINHA = "#9333ea"


def rotulo_mes(mes: str) -> str:
    return f"{MESES[int(mes[5:7]) - 1][:3]}/{mes[2:4]}"


def curto(c: int) -> str:
    """Reais sem centavos, com sinal: -157800 -> − 1.578."""
    v = f"{round(abs(c) / 100):,}".replace(",", ".")
    return f"− {v}" if c < 0 else v


def _escala(lo: float, hi: float, n: int = 5) -> list[float]:
    """Marcas "redondas" do eixo cobrindo de lo a hi."""
    lo, hi = min(lo, 0), max(hi, 0)
    if hi == lo:
        hi = lo + 100_00
    bruto = (hi - lo) / (n - 1)
    pot = 10 ** math.floor(math.log10(bruto))
    passo = next(m * pot for m in (1, 1.5, 2, 2.5, 3, 5, 10) if m * pot >= bruto)
    ini = math.floor(lo / passo) * passo
    marcas = [ini]
    while marcas[-1] < hi - 1e-9:
        marcas.append(marcas[-1] + passo)
    return marcas


@dataclass
class Coluna:
    mes: str
    fase: str                         # passado | atual | futuro
    valores: list[int] = field(default_factory=list)   # barras empilhadas (de baixo para cima)
    dica: str = ""


@dataclass
class Linha:
    valores: list[int | None]
    cor: str
    area: bool = False
    grossura: float = 2.5
    tracejada: bool = False           # a linha inteira tracejada (ex.: média de 3 meses)
    pontos: bool = True
    rotulos: bool = True              # escreve valor no atual, no maior e no menor


def _texto(x, y, valor, cor, tamanho=11, peso=ft.FontWeight.W_500, alinhamento=ft.Alignment.CENTER):
    return cv.Text(x, y, valor, style=ft.TextStyle(size=tamanho, color=cor, weight=peso), alignment=alinhamento)


def _pilula(x, y, texto, fundo, cor="#ffffff") -> list:
    largura = 9 + len(texto) * 6.6
    return [cv.Rect(x - largura / 2, y - 11, largura, 22, border_radius=999, paint=ft.Paint(color=fundo)),
            _texto(x, y, texto, cor, 11, ft.FontWeight.W_800)]


class Grafico:
    """Monta o Stack (canvas + colunas clicáveis) e redesenha quando muda de tamanho."""

    def __init__(self, app, colunas: list[Coluna], cores_barras: list[tuple[str, str]] | None = None,
                 linhas: list[Linha] | None = None, ao_clicar=None, selecionado: str | None = None,
                 altura: int = ALTURA):
        self.app, self.p = app, app.p
        self.colunas = colunas
        self.cores_barras = cores_barras or []
        self.linhas = linhas or []
        self.ao_clicar = ao_clicar
        self.selecionado = selecionado
        self.altura = altura
        self.atual = mes_atual()

    # ------------------------------------------------------------ escala
    def _limites(self) -> tuple[float, float]:
        vals: list[float] = [0]
        for c in self.colunas:
            if c.valores:
                vals.append(sum(c.valores))
        for ln in self.linhas:
            vals += [v for v in ln.valores if v is not None]
        return min(vals), max(vals)

    def desenhar(self, largura: float, altura: float) -> list:
        p = self.p
        n = len(self.colunas)
        marcas = _escala(*self._limites())
        lo, hi = marcas[0], marcas[-1]
        pw = max(largura - ESQ - DIR, 50)
        ph = max(altura - TOPO - BASE, 50)
        cw = pw / n

        def y(v: float) -> float:
            return TOPO + ph * (1 - (v - lo) / (hi - lo))

        def xc(i: int) -> float:
            return ESQ + cw * (i + 0.5)

        formas: list = []
        # faixa do mês atual e contorno do mês aberto
        for i, c in enumerate(self.colunas):
            if c.mes == self.atual:
                formas.append(cv.Rect(ESQ + cw * i + cw * 0.12, TOPO - 18, cw * 0.76, ph + 22, border_radius=14,
                                      paint=ft.Paint(color=t.alfa(t.AZUL, 0.16 if p.escuro else 0.08))))
            if c.mes == self.selecionado and c.mes != self.atual:
                formas.append(cv.Rect(ESQ + cw * i + cw * 0.12, TOPO - 18, cw * 0.76, ph + 22, border_radius=14,
                                      paint=ft.Paint(color=t.alfa(t.AZUL, 0.5), stroke_width=1.5,
                                                     style=ft.PaintingStyle.STROKE,
                                                     stroke_dash_pattern=[4, 4])))
        # grade e eixo
        for m in marcas:
            yy = y(m)
            formas.append(cv.Line(ESQ, yy, ESQ + pw, yy, paint=ft.Paint(
                color=(t.alfa(p.texto_3, 0.7) if m == 0 else p.linha), stroke_width=1.2 if m == 0 else 1)))
            formas.append(_texto(ESQ - 10, yy, curto(int(m)), p.texto_3, 11, ft.FontWeight.W_500,
                                 ft.Alignment.CENTER_RIGHT))
        formas += self._barras(xc, y, cw)
        etiquetas: list = []
        for ln in self.linhas:
            corpo, rot = self._linha(ln, xc, y, lo)
            formas += corpo
            etiquetas += rot
        return formas + etiquetas        # etiquetas por último: nenhuma linha passa por cima delas

    # ------------------------------------------------------------ barras empilhadas
    def _barras(self, xc, y, cw) -> list:
        if not self.cores_barras:
            return []
        p = self.p
        formas: list = []
        largura = min(54, cw * 0.56)
        totais = [sum(c.valores) for c in self.colunas]
        com_valor = [v for v in totais if v]
        maior = max(com_valor) if com_valor else None
        menor = min(com_valor) if com_valor else None
        ja_maior = ja_menor = False
        for i, c in enumerate(self.colunas):
            base = 0
            fator = (0.45 if p.escuro else 0.38) if c.fase == "futuro" else 1.0
            for k, v in enumerate(c.valores):
                if v <= 0:
                    continue
                topo, fundo = self.cores_barras[k]
                y1, y0 = y(base + v), y(base)
                altura = max(y0 - y1 - (2 if base else 0), 1)
                # só a ponta de cima da pilha é arredondada
                ultimo = all(w <= 0 for w in c.valores[k + 1:])
                raio = min(8, altura / 2) if ultimo else 3
                formas.append(cv.Rect(xc(i) - largura / 2, y1, largura, altura, border_radius=raio, paint=ft.Paint(
                    gradient=ft.PaintLinearGradient(begin=(0, y1), end=(0, y0),
                                                    colors=[t.alfa(topo, fator), t.alfa(fundo, fator)]))))
                base += v
            tot = totais[i]
            escrever = tot and (c.mes == self.atual or (tot == maior and not ja_maior)
                                or (tot == menor and not ja_menor))
            if tot == maior:
                ja_maior = True
            if tot == menor:
                ja_menor = True
            if escrever:
                formas.append(_texto(xc(i), y(tot) - 12, "R$ " + curto(tot), p.texto, 11.5, ft.FontWeight.W_800))
        return formas

    # ------------------------------------------------------------ linhas suaves
    def _linha(self, ln: Linha, xc, y, lo) -> tuple[list, list]:
        p = self.p
        pts = [(xc(i), y(v), v, i) for i, v in enumerate(ln.valores) if v is not None]
        if not pts:
            return [], []
        formas: list = []
        etiquetas: list = []
        i_atual = next((i for i, c in enumerate(self.colunas) if c.mes == self.atual), None)
        if i_atual is None:
            i_atual = -1 if self.colunas[0].mes > self.atual else len(self.colunas) - 1

        def curva(trecho) -> list:
            els = [cv.Path.MoveTo(trecho[0][0], trecho[0][1])]
            for k in range(1, len(trecho)):
                a = trecho[k - 2] if k >= 2 else trecho[k - 1]
                b, c_, d = trecho[k - 1], trecho[k], trecho[k + 1] if k + 1 < len(trecho) else trecho[k]
                # Catmull-Rom suavizado, sem passar muito do ponto (tensão 0,18)
                els.append(cv.Path.CubicTo(b[0] + (c_[0] - a[0]) * 0.18, b[1] + (c_[1] - a[1]) * 0.18,
                                           c_[0] - (d[0] - b[0]) * 0.18, c_[1] - (d[1] - b[1]) * 0.18,
                                           c_[0], c_[1]))
            return els

        if ln.area and len(pts) > 1:
            y0 = y(max(lo, 0))
            els = curva(pts) + [cv.Path.LineTo(pts[-1][0], y0), cv.Path.LineTo(pts[0][0], y0), cv.Path.Close()]
            topo = min(pt[1] for pt in pts)
            formas.append(cv.Path(els, paint=ft.Paint(style=ft.PaintingStyle.FILL, gradient=ft.PaintLinearGradient(
                begin=(0, topo), end=(0, y0), colors=[t.alfa(ln.cor, 0.22), t.alfa(ln.cor, 0.02)]))))

        def tinta(tracejada: bool) -> ft.Paint:
            return ft.Paint(color=ln.cor, stroke_width=ln.grossura, style=ft.PaintingStyle.STROKE,
                            stroke_cap=ft.StrokeCap.ROUND, stroke_join=ft.StrokeJoin.ROUND,
                            stroke_dash_pattern=[7, 6] if tracejada else None)

        if len(pts) > 1:
            if ln.tracejada:
                formas.append(cv.Path(curva(pts), paint=tinta(True)))
            else:
                passado = [pt for pt in pts if pt[3] <= i_atual]
                futuro = [pt for pt in pts if pt[3] >= i_atual] if i_atual >= 0 else pts
                if len(passado) > 1:
                    formas.append(cv.Path(curva(passado), paint=tinta(False)))
                if len(futuro) > 1:
                    formas.append(cv.Path(curva(futuro), paint=tinta(True)))
        if ln.pontos:
            for x, yy, v, i in pts:
                cor = t.VERMELHO if v < 0 else ln.cor
                futuro = self.colunas[i].fase == "futuro"
                raio = 5.5 if self.colunas[i].mes == self.atual else 4.5
                formas.append(cv.Circle(x, yy, raio + 2, paint=ft.Paint(color=p.card)))
                formas.append(cv.Circle(x, yy, raio, paint=ft.Paint(
                    color=cor, style=ft.PaintingStyle.STROKE if futuro else ft.PaintingStyle.FILL, stroke_width=2.2)))
        if ln.rotulos:
            vals = [pt[2] for pt in pts]
            maior, menor = max(vals), min(vals)
            feitos: set[int] = set()
            for x, yy, v, i in pts:
                if i in feitos:
                    continue
                if self.colunas[i].mes == self.atual or v in (maior, menor):
                    if v in (maior, menor) and self.colunas[i].mes != self.atual:
                        if v == maior:
                            maior = None
                        if v == menor:
                            menor = None
                    feitos.add(i)
                    fundo = t.VERMELHO if v < 0 else (t.AZUL_MARINHO if not p.escuro else "#334155")
                    dy = 20 if v < 0 else -20
                    etiquetas += _pilula(x, yy + dy, ("− R$ " if v < 0 else "R$ ") + curto(abs(v)), fundo)
        return formas, etiquetas

    # ------------------------------------------------------------ controle
    def montar(self) -> ft.Control:
        p = self.p
        largura_inicial = max((self.app.page.width or 1400) - 420, 600)
        canvas = cv.Canvas(self.desenhar(largura_inicial, self.altura), expand=True, resize_interval=40)

        def mudou(e: cv.CanvasResizeEvent):
            canvas.shapes = self.desenhar(e.width, e.height)
            canvas.update()
        canvas.on_resize = mudou

        alvos = []
        for c in self.colunas:
            ativo = c.mes == self.atual
            alvo = ft.Container(
                expand=1, tooltip=c.dica or None, border_radius=14, ink=False,
                alignment=ft.Alignment.BOTTOM_CENTER, padding=ft.Padding.only(bottom=6),
                content=ft.Text(rotulo_mes(c.mes), size=11.5,
                                weight=ft.FontWeight.W_800 if ativo or c.mes == self.selecionado
                                else ft.FontWeight.W_500,
                                color=p.texto if ativo or c.mes == self.selecionado else p.texto_3),
                on_click=(lambda e, m=c.mes: self.ao_clicar(m)) if self.ao_clicar else None,
            )

            def passar(e, alvo=alvo):
                alvo.bgcolor = t.alfa(p.texto, 0.05) if e.data in (True, "true") else None
                alvo.update()
            alvo.on_hover = passar
            alvos.append(alvo)
        return ft.Container(height=self.altura, content=ft.Stack([
            ft.Container(canvas, left=0, top=0, right=0, bottom=0),
            ft.Container(ft.Row(alvos, spacing=0), left=ESQ, right=DIR, top=0, bottom=0),
        ]))


# ---------------------------------------------------------------- peças em volta do gráfico

class Janela:
    """Os 12 meses na tela (compartilhados pelas três abas). As setas andam 1 mês; "Hoje" centraliza."""
    inicio: str | None = None

    @classmethod
    def atual(cls) -> str:
        if cls.inicio is None:
            cls.inicio = somar_meses(mes_atual(), -6)
        return cls.inicio

    @classmethod
    def mostrar(cls, mes: str) -> None:
        """Garante que o mês aberto aparece na janela."""
        ini = cls.atual()
        if not (ini <= mes <= somar_meses(ini, 11)):
            cls.inicio = somar_meses(mes, -6)


def navegacao(app, ao_mudar) -> ft.Row:
    """‹ jun/26 → mai/27 ›  Hoje"""
    p = app.p
    ini = Janela.atual()
    fim = somar_meses(ini, 11)

    def andar(n):
        Janela.inicio = somar_meses(ini, n)
        ao_mudar()

    def hoje(_):
        Janela.inicio = somar_meses(mes_atual(), -6)
        ao_mudar()

    def seta(nome_icone, n, dica):
        return ft.Container(ft.Icon(t.icone(nome_icone), size=18, color=p.texto), width=32, height=32,
                            border_radius=999, bgcolor=p.suave, alignment=ft.Alignment.CENTER, ink=True,
                            on_click=lambda e: andar(n), tooltip=dica)
    centrado = ini == somar_meses(mes_atual(), -6)
    return ft.Row([
        seta("CHEVRON_LEFT_ROUNDED", -1, "1 mês para trás"),
        ft.Text(f"{rotulo_mes(ini)} → {rotulo_mes(fim)}", size=13, weight=ft.FontWeight.W_700, color=p.texto,
                width=112, text_align=ft.TextAlign.CENTER),
        seta("CHEVRON_RIGHT_ROUNDED", 1, "1 mês para a frente"),
        ft.Container(ft.Text("Hoje", size=12.5, weight=ft.FontWeight.W_700,
                             color="#ffffff" if not centrado else p.texto_2),
                     bgcolor=t.AZUL_MARINHO_2 if not centrado else p.suave, border_radius=999, ink=True,
                     padding=ft.Padding.symmetric(horizontal=14, vertical=7), on_click=hoje,
                     tooltip="Volta para o mês atual no meio", margin=ft.Margin.only(left=4)),
    ], spacing=6, tight=True)


def legenda(p, itens: list[tuple[str, str, str]]) -> ft.Row:
    """itens: (texto, cor, forma) com forma "bola", "traco" ou "tracejado"."""
    saida = []
    for texto, cor, forma in itens:
        if forma == "bola":
            marca = ft.Container(width=11, height=11, border_radius=4, bgcolor=cor)
        elif forma == "tracejado":
            marca = ft.Row([ft.Container(width=5, height=3, bgcolor=cor, border_radius=2) for _ in range(3)],
                           spacing=2, tight=True)
        else:
            marca = ft.Container(width=18, height=3, bgcolor=cor, border_radius=2)
        saida.append(ft.Row([marca, ft.Text(texto, size=12, color=p.texto_2, weight=ft.FontWeight.W_500)],
                            spacing=6, tight=True))
    return ft.Row(saida, spacing=16, tight=True)


def alternador(p, opcoes: list[tuple[str, str]], atual: str, ao_mudar) -> ft.Container:
    """Botão de pílula com 2 ou 3 opções (ex.: Juros recebidos | Juros contratados | Os dois)."""
    return ft.Container(ft.Row([
        ft.Container(ft.Text(rot, size=12.5, weight=ft.FontWeight.W_700,
                             color="#ffffff" if v == atual else p.texto_2),
                     padding=ft.Padding.symmetric(horizontal=13, vertical=7), border_radius=999,
                     bgcolor=t.AZUL_MARINHO_2 if v == atual else None, ink=True,
                     on_click=lambda e, v=v: ao_mudar(v))
        for v, rot in opcoes], spacing=2, tight=True), bgcolor=p.suave, border_radius=999, padding=3)


def nota_fases(p) -> ft.Row:
    return legenda(p, [("meses que passaram: realizado (como fechou no último dia)", p.texto_2, "bola"),
                       ("mês atual (faixa azul): planejado", t.AZUL, "bola"),
                       ("próximos meses: planejado (mais claro)", t.alfa(p.texto_2, 0.35), "bola")])


def dica_mes(ponto, linhas: list[tuple[str, int]]) -> str:
    fase = {"passado": "realizado", "atual": "planejado (mês atual)", "futuro": "planejado"}[ponto.fase]
    corpo = "\n".join(f"{nome}: {brl(v)}" for nome, v in linhas)
    return f"{rotulo_mes(ponto.mes)} · {fase}\n{corpo}\nClique para abrir este mês"
