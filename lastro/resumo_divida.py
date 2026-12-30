"""Resumo de tudo que uma pessoa deve ao Felipe, pronto para mandar no WhatsApp.

Junta os dois lugares onde a pessoa pode dever:
- Investimentos: parcelas em aberto dos empréstimos com juros (vencida = valor de hoje, com o atraso);
- Pessoas: cartões, empréstimos sem juros e saldo antigo, já descontado o que ela pagou, mais as parcelas
  de cartão dos próximos meses (assinaturas dos meses seguintes ficam de fora: ainda podem ser canceladas).
Só lê o banco: não muda nenhum valor.
"""

import re
import sqlite3
from dataclasses import dataclass, field
from urllib.parse import quote

from lastro import emprestimos as em
from lastro import pessoas as ps
from lastro.datas import br, hoje_iso, mes_extenso
from lastro.dinheiro import brl

LIMITE_LINK = 2000


@dataclass
class ParcelaAberta:
    vencimento: str
    rotulo: str        # 2/3
    cheque: str        # de quem é o cheque, quando for
    saldo: int
    atraso: int
    dias_atraso: int


@dataclass
class ResumoDivida:
    pessoa: ps.Pessoa
    hoje: str
    parcelas: list[ParcelaAberta] = field(default_factory=list)
    saldo_pessoa: int = 0                                          # negativo = o Felipe deve a ela
    proximos: list[tuple[str, int]] = field(default_factory=list)  # (mês, parcelas de cartão)

    @property
    def nome(self) -> str:
        return self.pessoa.apelido or self.pessoa.nome

    @property
    def vencidas(self) -> list[ParcelaAberta]:
        return [p for p in self.parcelas if p.dias_atraso]

    @property
    def emprestimos(self) -> int:
        return sum(p.saldo for p in self.parcelas)

    @property
    def atraso(self) -> int:
        return sum(p.atraso for p in self.parcelas)

    @property
    def cartoes(self) -> int:
        return self.saldo_pessoa + sum(v for _, v in self.proximos)

    def total(self, com_atraso: bool = True) -> int:
        return self.emprestimos + self.cartoes + (self.atraso if com_atraso else 0)


def montar(con: sqlite3.Connection, pessoa_id: int, hoje: str | None = None) -> ResumoDivida:
    h = hoje or hoje_iso()
    r = ResumoDivida(ps.obter(con, pessoa_id), h)
    for e in em.listar(con, pessoa_id, so_ativos=True):
        for p in em.parcelas(con, e.id, so_abertas=True):
            if p.saldo > 0:
                r.parcelas.append(ParcelaAberta(
                    p.vencimento, f"{p.numero}/{p.total_parcelas}" if p.total_parcelas > 1 else "",
                    e.cheque_titular, p.saldo, em.atraso(p, e.taxa_atraso, h), p.dias_atraso(h)))
    r.parcelas.sort(key=lambda p: (p.vencimento, p.rotulo))
    mes = h[:7]
    r.saldo_pessoa = ps.saldo(con, pessoa_id, mes)
    r.proximos = ps.a_vencer_por_mes(con, pessoa_id, mes)
    return r


def texto(r: ResumoDivida, com_atraso: bool = True) -> str:
    """A mensagem. *negrito* e _itálico_ são os sinais do próprio WhatsApp."""
    partes = [f"*Resumo · {r.nome}*", f"Posição em {br(r.hoje)}"]

    def linha(p: ParcelaAberta) -> str:
        detalhes = [x for x in (p.rotulo, f"cheque de {p.cheque}" if p.cheque else "") if x]
        extra = f" ({', '.join(detalhes)})" if detalhes else ""
        if com_atraso and p.atraso:
            return (f"• {br(p.vencimento)}{extra}: {brl(p.saldo + p.atraso)} "
                    f"({brl(p.saldo)} + {brl(p.atraso)} de atraso)")
        return f"• {br(p.vencimento)}{extra}: {brl(p.saldo)}"

    a_vencer = [p for p in r.parcelas if not p.dias_atraso]
    if r.vencidas:
        partes += ["", "_Parcelas vencidas_"] + [linha(p) for p in r.vencidas]
    if a_vencer:
        partes += ["", "_Parcelas a vencer_"] + [linha(p) for p in a_vencer]
    if r.saldo_pessoa or r.proximos:
        partes += ["", "_Cartão e outros valores_"]
        if r.saldo_pessoa > 0:
            partes.append(f"• Até {mes_extenso(r.hoje[:7]).lower()}: {brl(r.saldo_pessoa)}")
        elif r.saldo_pessoa < 0:
            partes.append(f"• Seu crédito: {brl(r.saldo_pessoa)}")
        partes += [f"• {mes_extenso(m)}: {brl(v)}" for m, v in r.proximos]
    total = r.total(com_atraso)
    if len(partes) == 2:
        partes += ["", "Nada em aberto."]
    elif total < 0:
        partes += ["", f"*Crédito a seu favor: {brl(-total)}*"]
    else:
        partes += ["", f"*Total em aberto: {brl(total)}*"]
    return "\n".join(partes)


def numero_whatsapp(telefone: str) -> str:
    """'(11) 98888-7777' -> '5511988887777'. Vazio quando não dá para ter certeza (ex.: sem DDD)."""
    n = re.sub(r"\D", "", telefone or "").lstrip("0")
    if len(n) in (10, 11):
        return "55" + n
    return n if len(n) in (12, 13) and n.startswith("55") else ""


def link_whatsapp(telefone: str, mensagem: str) -> str:
    """Abre o WhatsApp com a mensagem escrita. Sem telefone, o WhatsApp pergunta para quem mandar."""
    return f"https://wa.me/{numero_whatsapp(telefone)}?text={quote(mensagem, safe='')}"


def cabe_no_link(telefone: str, mensagem: str) -> bool:
    """O Windows pode cortar links com mais de uns 2.000 caracteres; aí a mensagem precisa ser colada."""
    return len(link_whatsapp(telefone, mensagem)) <= LIMITE_LINK
