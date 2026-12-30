"""Janela "Resumo para WhatsApp": tudo que a pessoa deve, com a mensagem pronta para mandar."""

import flet as ft

from lastro import resumo_divida as rd
from lastro.dinheiro import brl
from lastro.ui import tema as t


def abrir_resumo(app, pessoa_id: int) -> None:
    p = app.p
    r = rd.montar(app.con, pessoa_id)
    total = ft.Text("", size=26, weight=ft.FontWeight.W_800, color=p.texto)
    mensagem = t.campo(p, "Mensagem (pode mudar antes de mandar)", "", multiline=True, min_lines=6, max_lines=14,
                       text_size=13)
    com_atraso = ft.Switch(label=f"Cobrar os juros de atraso ({brl(r.atraso)})", value=True, active_color=t.AZUL,
                           label_text_style=ft.TextStyle(color=p.texto_2, size=13), visible=r.atraso > 0)

    def escrever(e=None):
        mensagem.value = rd.texto(r, bool(com_atraso.value))
        valor = r.total(bool(com_atraso.value))
        total.value = brl(abs(valor))
        rotulo.value = "você deve a essa pessoa" if valor < 0 else "total em aberto"
        if e:
            app.page.update()

    def copiar(e):
        app.page.run_task(ft.Clipboard().set, mensagem.value or "")
        t.aviso(app.page, "Copiado. É só colar no WhatsApp.")

    def abrir_whatsapp(e):
        fone, msg = r.pessoa.telefone, mensagem.value or ""
        if rd.cabe_no_link(fone, msg):
            app.page.run_task(ft.UrlLauncher().launch_url, rd.link_whatsapp(fone, msg))
            return
        # mensagem comprida: abre só a conversa e deixa o texto copiado
        numero = rd.numero_whatsapp(fone)
        app.page.run_task(ft.Clipboard().set, msg)
        app.page.run_task(ft.UrlLauncher().launch_url,
                          f"https://wa.me/{numero}" if numero else "https://web.whatsapp.com/")
        t.aviso(app.page, "Mensagem comprida: já está copiada. Na conversa, aperte Ctrl+V para colar.")

    rotulo = ft.Text("", size=12.5, color=p.texto_2)
    com_atraso.on_change = escrever
    escrever()
    partes = [("Empréstimos", r.emprestimos), ("Atraso até hoje", r.atraso), ("Cartão e outros", r.cartoes)]
    if rd.numero_whatsapp(r.pessoa.telefone):
        destino = f"O WhatsApp abre na conversa do telefone {r.pessoa.telefone}. Nada é enviado sem você apertar enviar."
    else:
        destino = ("Sem telefone com DDD no cadastro: o WhatsApp vai perguntar para quem mandar. "
                   "Nada é enviado sem você apertar enviar.")
    app.page.show_dialog(t.dialogo(p, f"Resumo de {r.nome}", ft.Column([
        ft.Row([ft.Column([total, rotulo], spacing=0),
                ft.Row([t.pilula(f"{n} {brl(v)}", t.AZUL, tamanho=11) for n, v in partes if v], spacing=6,
                       wrap=True, expand=True, alignment=ft.MainAxisAlignment.END)], spacing=12),
        com_atraso, mensagem, ft.Text(destino, size=12, color=p.texto_2)],
        spacing=12, tight=True, horizontal_alignment=ft.CrossAxisAlignment.STRETCH), [
        ft.TextButton("Fechar", on_click=lambda e: app.page.pop_dialog()),
        t.botao_secundario(p, "Copiar", copiar, "CONTENT_COPY_ROUNDED"),
        t.botao_primario("Abrir no WhatsApp", abrir_whatsapp, "SEND_ROUNDED", cor=t.VERDE)], largura=600))
