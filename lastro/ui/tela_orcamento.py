"""Tela Orçamento: limite por categoria, barras verde / amarela / vermelha."""

import flet as ft

from lastro import categorias as cat
from lastro import orcamento as orc
from lastro.datas import mes_atual, mes_extenso
from lastro.dinheiro import brl, para_centavos, para_texto_campo
from lastro.ui import tema as t
from lastro.ui.tela_lancamentos import seletor_mes

CORES_BARRA = {"verde": t.VERDE, "amarelo": t.AMARELO, "vermelho": t.VERMELHO}


class TelaOrcamento:
    mes = mes_atual()

    def __init__(self, app):
        self.app = app

    def montar(self) -> ft.Control:
        app, p, mes = self.app, self.app.p, TelaOrcamento.mes
        linhas = orc.painel(app.con, mes)
        com_limite = [l for l in linhas if l.limite]
        sem_limite = [l for l in linhas if not l.limite]
        r = orc.resumo(app.con, mes)
        usado = sum(l.usado for l in com_limite)

        topo = ft.Row([
            ft.Column([ft.Text("Orçamento", size=22, weight=ft.FontWeight.W_800, color=p.texto),
                       ft.Text("Quanto você quer gastar por categoria. Conta só a sua parte.",
                               color=p.texto_2, size=13.5)], spacing=2),
            seletor_mes(app, mes, self.trocar_mes),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

        def mini(nome_icone, cor, titulo, valor, sub):
            return t.card(p, ft.Column([t.titulo_card(p, nome_icone, cor, titulo),
                                        ft.Text(valor, size=24, weight=ft.FontWeight.W_800, color=p.texto),
                                        ft.Text(sub, size=12.5, color=p.texto_2)], spacing=6),
                          padding=20, height=136, expand=True)

        resumo = ft.Row([
            mini("TRACK_CHANGES_ROUNDED", t.AMARELO, "Total orçado", brl(r["orcado"]),
                 f"{len(com_limite)} categoria(s) com limite"),
            mini("DATA_USAGE_ROUNDED", t.AZUL, "Já usado", brl(usado),
                 f"{round(usado / r['orcado'] * 100) if r['orcado'] else 0}% do orçado (pago + previsto)"),
            mini("ARROW_UPWARD_ROUNDED", t.VERDE, "Receita prevista", brl(r["receita_prevista"]), mes_extenso(mes)),
            mini("SAVINGS_ROUNDED", "#14b8a6", "Sobra planejada", brl(r["sobra_planejada"], True),
                 "receita prevista − orçado"),
        ], spacing=16)

        partes: list[ft.Control] = [topo, resumo]
        if com_limite:
            partes.append(t.card(p, ft.Column(
                [t.titulo_card(p, "TRACK_CHANGES_ROUNDED", t.AMARELO, "Categorias com limite",
                               ft.Row([t.pilula("até 80%", t.VERDE, tamanho=11), t.pilula("80 a 100%", t.AMARELO, tamanho=11),
                                       t.pilula("passou", t.VERMELHO, tamanho=11)], spacing=6))]
                + [self.linha(l) for l in com_limite], spacing=6)))
        else:
            vazio = t.vazio(p, "TRACK_CHANGES_ROUNDED", "Nenhum limite definido",
                            "Clique em \"Definir\" numa categoria abaixo. O app sugere um valor pela média "
                            "dos últimos 3 meses.")
            vazio.expand = True
            partes.append(ft.Row([vazio]))
        partes.append(t.card(p, ft.Column(
            [t.titulo_card(p, "ADD_CHART_ROUNDED", "#64748b", "Sem limite neste mês")]
            + [self.linha(l) for l in sem_limite], spacing=6)))
        return ft.Column(partes, spacing=16)

    def linha(self, l: orc.LinhaOrcamento) -> ft.Control:
        p = self.app.p
        if not l.limite:
            return ft.Container(ft.Row([
                ft.Row([t.selo_icone(l.icone, l.cor, 34, 12),
                        ft.Text(l.nome, weight=ft.FontWeight.W_600, color=p.texto),
                        ft.Text(f"gasto no mês: {brl(l.usado)}" if l.usado else "", size=12, color=p.texto_2)],
                       spacing=10, expand=True),
                ft.TextButton("Definir", icon=ft.Icons.ADD_ROUNDED, on_click=lambda e: self.abrir_limite(l)),
            ]), bgcolor=p.suave, border_radius=999, padding=ft.Padding.symmetric(horizontal=8, vertical=2))
        cor = CORES_BARRA[l.cor_barra]
        efet_pct = min(l.efetivado / l.disponivel, 1) if l.disponivel else 0
        prov_pct = min(l.usado / l.disponivel, 1) - efet_pct if l.disponivel else 0
        resto = 1 - efet_pct - prov_pct
        barra = ft.Container(ft.Row([
            ft.Container(bgcolor=cor, expand=max(int(efet_pct * 1000), 0), height=12, border_radius=999),
            ft.Container(bgcolor=t.alfa(cor, 0.45), expand=max(int(prov_pct * 1000), 0), height=12, border_radius=999),
            ft.Container(expand=max(int(resto * 1000), 0), height=12),
        ], spacing=0), bgcolor=p.linha, border_radius=999, expand=True, height=12)
        falta = l.disponivel - l.usado
        texto_falta = f"sobram {brl(falta)}" if falta >= 0 else f"passou {brl(-falta)}"
        extra = f" (+{brl(l.sobra_anterior)} do mês passado)" if l.sobra_anterior else ""
        return ft.Container(ft.Row([
            ft.Row([t.selo_icone(l.icone, l.cor, 34, 12),
                    ft.Text(l.nome, weight=ft.FontWeight.W_700, color=p.texto)], spacing=10, width=260),
            barra,
            ft.Column([ft.Text(f"{brl(l.usado)} de {brl(l.disponivel)}", weight=ft.FontWeight.W_700, color=p.texto,
                               size=13.5, text_align=ft.TextAlign.RIGHT),
                       ft.Text(texto_falta + extra, size=11.5, color=cor if falta < 0 else p.texto_2,
                               text_align=ft.TextAlign.RIGHT)],
                      spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END, width=230),
            ft.IconButton(ft.Icons.EDIT_ROUNDED, icon_color=p.texto_2, icon_size=18,
                          on_click=lambda e: self.abrir_limite(l), tooltip="Mudar limite"),
        ], spacing=14), bgcolor=p.suave, border_radius=999, padding=ft.Padding.only(left=8, right=4, top=4, bottom=4))

    def abrir_limite(self, l: orc.LinhaOrcamento) -> None:
        app, p, mes = self.app, self.app.p, TelaOrcamento.mes
        sug = orc.sugestao(app.con, l.categoria_id, mes)
        valor = t.campo(p, "Limite por mês (R$)", para_texto_campo(l.limite) if l.limite else
                        (para_texto_campo(sug) if sug else ""), autofocus=True, text_size=22, prefix=ft.Text("R$ "))
        escopo = {"v": "sempre"}
        so_mes = ft.Switch(label=f"Só em {mes_extenso(mes)} (nos outros meses continua o normal)", value=False,
                           active_color=t.AZUL, label_text_style=ft.TextStyle(color=p.texto_2, size=13))
        acum = ft.Switch(label="A sobra passa para o mês seguinte", value=orc.acumula(app.con, l.categoria_id),
                         active_color=t.AZUL, label_text_style=ft.TextStyle(color=p.texto_2, size=13))
        erro = ft.Text("", color=t.VERMELHO, size=13, weight=ft.FontWeight.W_600)

        def salvar(e, remover=False):
            try:
                v = 0 if remover else para_centavos(valor.value or "")
                orc.definir_limite(app.con, l.categoria_id, mes, v, so_este_mes=bool(so_mes.value))
                orc.definir_acumula(app.con, l.categoria_id, bool(acum.value))
            except ValueError:
                erro.value = "Confira o valor. Exemplo: 1.500,00"
                erro.update()
                return
            app.page.pop_dialog()
            app.recarregar()
            t.aviso(app.page, "Limite removido." if remover else "Limite salvo.")

        acoes = [ft.TextButton("Cancelar", on_click=lambda e: app.page.pop_dialog())]
        if l.limite:
            acoes.insert(0, ft.TextButton("Tirar limite", on_click=lambda e: salvar(e, True),
                                          style=ft.ButtonStyle(color=t.VERMELHO)))
        acoes.append(t.botao_primario("Salvar", salvar, "CHECK_ROUNDED"))
        app.page.show_dialog(t.dialogo(p, f"Limite: {l.nome}", ft.Column([
            ft.Text(f"Sugestão pela média dos últimos 3 meses: {brl(sug)}" if sug
                    else "Ainda não há gastos dos meses anteriores para sugerir um valor.", color=p.texto_2, size=13),
            valor, so_mes, acum,
            ft.Text(f"Vale a partir de {mes_extenso(mes)} e se repete até você mudar.", color=p.texto_3, size=12),
            erro,
        ], spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), acoes, largura=500))

    def trocar_mes(self, mes: str) -> None:
        TelaOrcamento.mes = mes
        self.app.recarregar()
