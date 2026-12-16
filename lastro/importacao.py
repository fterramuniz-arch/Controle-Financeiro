"""Importação de faturas de cartão (PDF, CSV e OFX).

Fluxo:
1. `ler_arquivos` lê um ou vários arquivos (podem ser versões diferentes da mesma fatura aberta).
2. `juntar` tira as repetições entre arquivos: compras iguais contam pelo máximo de vezes que
   aparecem num mesmo arquivo (duas corridas de Uber iguais no mesmo dia continuam sendo duas).
3. `conferir` compara com o que já está no app e separa em grupos para revisão.
4. `aplicar` grava o que foi aprovado, guardando a importação para poder desfazer.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from lastro import cartoes as ct
from lastro import lancamentos as lanc
from lastro.datas import somar_meses

FORMATOS = ("pdf", "csv", "ofx")

MESES_ABREV = {"jan": 1, "fev": 2, "mar": 3, "abr": 4, "mai": 5, "jun": 6, "jul": 7, "ago": 8, "set": 9,
               "out": 10, "nov": 11, "dez": 12}

# palavras que indicam pagamento da fatura (não é compra, é só informação)
PAGAMENTO = ("pagamento recebido", "pagamento efetuado", "pagamento de fatura", "pagto", "pgto",
             "pagamento fatura", "pagamento em", "pagamento -", "pagamento debito", "pagamento")
CREDITO = {"estorno": ("estorno", "devolucao", "reembolso", "cancelamento", "chargeback"),
           "cashback": ("cashback", "cash back", "credito de pontos", "bonus")}
ENCARGO = ("juros", "encargos", "multa", "mora", "rotativo")
TARIFA = ("anuidade", "tarifa", "seguro cartao", "avaliacao emergencial")
IOF = ("iof",)
ASSINATURA = ("netflix", "spotify", "amazon prime", "prime video", "disney", "youtube premium", "youtube",
              "apple.com", "apple com", "icloud", "google one", "google storage", "hbo", "max.com",
              "globoplay", "deezer", "paramount", "crunchyroll", "chatgpt", "openai", "claude.ai", "anthropic",
              "microsoft 365", "office 365", "xbox", "playstation", "smart fit", "smartfit", "totalpass",
              "gympass", "wellhub")


# ---------------------------------------------------------------- texto

def normalizar(texto: str) -> str:
    """Minúsculas, sem acento e sem espaços repetidos, para comparar descrições."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", t).strip()


def _tem(desc_norm: str, palavras) -> bool:
    return any(p in desc_norm for p in palavras)


_RE_PARCELA = re.compile(r"(?:\s*-?\s*(?:parc(?:ela)?\.?\s*)?)\b(\d{1,2})\s*(?:/|de)\s*(\d{1,2})\s*$", re.I)


def separar_parcela(descricao: str) -> tuple[str, int, int]:
    """'LOJA X 03/10' -> ('LOJA X', 3, 10). Sem parcela -> (descricao, 0, 0)."""
    d = descricao.strip()
    m = _RE_PARCELA.search(d)
    if m:
        n, total = int(m.group(1)), int(m.group(2))
        if 1 <= n <= total <= 99 and total > 1:
            return d[:m.start()].strip(" -–·"), n, total
    return d, 0, 0


def _valor(texto: str) -> int | None:
    """'1.234,56' / '-1234.56' / 'R$ 12,30-' -> centavos (com sinal)."""
    t = (texto or "").strip().replace("R$", "").replace(" ", "").replace(" ", "")
    if not t:
        return None
    negativo = t.startswith("-") or t.endswith("-") or (t.startswith("(") and t.endswith(")"))
    t = t.strip("-+()")
    if not re.fullmatch(r"[\d.,]+", t):
        return None
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif t.count(".") > 1:
        t = t.replace(".", "")
    try:
        v = round(float(t) * 100)
    except ValueError:
        return None
    return -v if negativo else v


def _data(texto: str, mes_fatura: str | None = None) -> str | None:
    """Aceita dd/mm/aaaa, dd/mm/aa, aaaa-mm-dd, dd/mm (ano pela fatura) e '05 DEZ'."""
    t = (texto or "").strip().lower()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[t ].*)?", t)
    if m:
        a, mm, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return _iso(a, mm, d)
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", t)
    if m:
        d, mm, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return _iso(a + 2000 if a < 100 else a, mm, d)
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})", t)
    if m:
        return _com_ano(int(m.group(1)), int(m.group(2)), mes_fatura)
    m = re.fullmatch(r"(\d{1,2})\s*(?:de\s+)?([a-zç]{3})[a-zç]*\.?", t)
    if m and m.group(2)[:3] in MESES_ABREV:
        return _com_ano(int(m.group(1)), MESES_ABREV[m.group(2)[:3]], mes_fatura)
    return None


def _iso(a: int, m: int, d: int) -> str | None:
    try:
        return date(a, m, d).isoformat()
    except ValueError:
        return None


def _com_ano(d: int, m: int, mes_fatura: str | None) -> str | None:
    """Data sem ano: usa o ano da fatura; se o mês da compra é depois do mês da fatura, é do ano anterior."""
    ref = mes_fatura or date.today().isoformat()[:7]
    a, mf = int(ref[:4]), int(ref[5:7])
    if m > mf:
        a -= 1
    return _iso(a, m, d)


# ---------------------------------------------------------------- linhas lidas

@dataclass
class LinhaBanco:
    data: str
    descricao: str          # como veio do banco, sem o "03/10" da parcela
    valor: int              # centavos; positivo = cobrança, negativo = crédito/pagamento
    parcela: int = 0
    total_parcelas: int = 0
    arquivo: str = ""

    @property
    def chave(self) -> tuple:
        return (self.data, normalizar(self.descricao), self.valor, self.parcela, self.total_parcelas)

    @property
    def tipo(self) -> str:
        d = normalizar(self.descricao)
        if self.valor < 0:
            if _tem(d, PAGAMENTO) and not _tem(d, CREDITO["estorno"]):
                return "pagamento"
            if _tem(d, CREDITO["cashback"]):
                return "cashback"
            return "estorno"
        if _tem(d, IOF):
            return "iof"
        if _tem(d, ENCARGO):
            return "encargo"
        if _tem(d, TARIFA):
            return "tarifa"
        return "compra"


@dataclass
class Leitura:
    nome: str
    hash: str
    formato: str
    linhas: list[LinhaBanco] = field(default_factory=list)
    total_banco: int | None = None
    final_cartao: str = ""
    vencimento: str | None = None
    erro: str = ""


def hash_arquivo(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _decodificar(dados: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return dados.decode(enc)
        except UnicodeDecodeError:
            continue
    return dados.decode("utf-8", "ignore")


def _linha(data: str | None, desc: str, valor: int | None, arquivo: str) -> LinhaBanco | None:
    if not data or valor is None or valor == 0 or not desc.strip():
        return None
    d, n, total = separar_parcela(re.sub(r"\s+", " ", desc))
    return LinhaBanco(data, d, valor, n, total, arquivo)


# ---------------------------------------------------------------- OFX

def ler_ofx(texto: str, nome: str = "") -> list[LinhaBanco]:
    """OFX de cartão: TRNAMT negativo = compra (o banco vê como débito), positivo = pagamento/crédito."""
    saida = []
    for bloco in re.findall(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|</BANKTRANLIST>)", texto, re.S | re.I):
        def campo(tag):
            m = re.search(rf"<{tag}>([^<\r\n]*)", bloco, re.I)
            return m.group(1).strip() if m else ""
        dt = campo("DTPOSTED")[:8]
        data = _iso(int(dt[:4]), int(dt[4:6]), int(dt[6:8])) if re.fullmatch(r"\d{8}", dt) else None
        v = _valor(campo("TRNAMT").replace(",", "."))
        desc = campo("MEMO") or campo("NAME")
        if v is not None:
            v = -v
        ln = _linha(data, desc, v, nome)
        if ln:
            saida.append(ln)
    return saida


# ---------------------------------------------------------------- CSV

def ler_csv(texto: str, nome: str = "", mes_fatura: str | None = None) -> list[LinhaBanco]:
    """CSV de qualquer banco: acha sozinho as colunas de data, descrição e valor."""
    amostra = texto[:4000]
    try:
        dialeto = csv.Sniffer().sniff(amostra, delimiters=";,\t|")
        sep = dialeto.delimiter
    except csv.Error:
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
    linhas = [r for r in csv.reader(io.StringIO(texto), delimiter=sep) if any(c.strip() for c in r)]
    if not linhas:
        return []
    cab = [normalizar(c) for c in linhas[0]]
    tem_cab = not any(_data(c, mes_fatura) for c in linhas[0])

    def col(*nomes):
        for i, c in enumerate(cab):
            if any(n == c or c.startswith(n) for n in nomes):
                return i
        return None
    i_data = col("data", "date", "dt") if tem_cab else None
    i_desc = col("descricao", "lancamento", "estabelecimento", "historico", "title", "description", "titulo",
                 "memo") if tem_cab else None
    i_valor = col("valor (r$)", "valor", "amount", "value", "valor em r$") if tem_cab else None
    corpo = linhas[1:] if tem_cab else linhas

    brutas = []
    for r in corpo:
        r = [c.strip() for c in r]
        data = _data(r[i_data], mes_fatura) if i_data is not None and i_data < len(r) else None
        if data is None:
            data = next((x for x in (_data(c, mes_fatura) for c in r) if x), None)
        v = _valor(r[i_valor]) if i_valor is not None and i_valor < len(r) else None
        if v is None:
            v = next((x for x in (_valor(c) for c in reversed(r)) if x is not None), None)
        if i_desc is not None and i_desc < len(r):
            desc = r[i_desc]
        else:
            textos = [c for c in r if c and _valor(c) is None and not _data(c, mes_fatura)]
            desc = max(textos, key=len) if textos else ""
        if data and v is not None and desc:
            brutas.append((data, desc, v))
    if not brutas:
        return []
    # a maioria dos CSVs de cartão mostra compras positivas; se a maioria vier negativa, inverte
    negativos = sum(1 for _, _, v in brutas if v < 0)
    inverter = negativos > len(brutas) / 2
    saida = []
    for data, desc, v in brutas:
        ln = _linha(data, desc, -v if inverter else v, nome)
        if ln:
            saida.append(ln)
    return saida


# ---------------------------------------------------------------- PDF

_RE_LINHA_PDF = re.compile(
    r"^\s*(?P<data>\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?|\d{1,2}\s+(?:de\s+)?[A-Za-zç]{3}\.?)\s+"
    r"(?P<desc>.+?)\s+"
    r"(?P<valor>-?\s?(?:R\$\s?)?-?\s?\d{1,3}(?:\.\d{3})*,\d{2}-?|-?\s?(?:R\$\s?)?\d+\.\d{2})\s*$", re.I)
_RE_VENC = re.compile(r"venc(?:imento)?[^\d]{0,30}(\d{1,2}[/.]\d{1,2}[/.]\d{2,4})", re.I)
_RE_TOTAL = re.compile(r"(?:total\s+(?:desta|da)\s+fatura|valor\s+total|total\s+a\s+pagar|"
                       r"total\s+da\s+fatura)[^\d\-]{0,40}(-?\s?(?:R\$\s?)?\d{1,3}(?:\.\d{3})*,\d{2})", re.I)
_RE_FINAL = re.compile(r"(?:final|terminado em|\*{2,4}\s?|x{4}\s?|•{4}\s?)\s*(\d{4})\b", re.I)


def texto_pdf(dados: bytes) -> str:
    from pypdf import PdfReader
    leitor = PdfReader(io.BytesIO(dados))
    if leitor.is_encrypted:
        try:
            leitor.decrypt("")
        except Exception as ex:  # noqa: BLE001
            raise ValueError("O PDF tem senha. Abra no leitor de PDF e salve uma cópia sem senha.") from ex
    return "\n".join((pg.extract_text() or "") for pg in leitor.pages)


def ler_texto_fatura(texto: str, nome: str = "", mes_fatura: str | None = None) -> list[LinhaBanco]:
    """Linhas no formato 'data  descrição  valor' (o jeito que quase todo banco imprime a fatura)."""
    saida = []
    for bruta in texto.splitlines():
        m = _RE_LINHA_PDF.match(bruta.replace(" ", " "))
        if not m:
            continue
        desc = m.group("desc").strip()
        if normalizar(desc).startswith(("total", "saldo", "limite", "subtotal")):
            continue
        ln = _linha(_data(m.group("data"), mes_fatura), desc, _valor(m.group("valor")), nome)
        if ln:
            saida.append(ln)
    return saida


def _detalhes_texto(texto: str, leitura: Leitura) -> None:
    m = _RE_VENC.search(texto)
    if m:
        leitura.vencimento = _data(m.group(1))
    m = _RE_TOTAL.search(texto)
    if m:
        leitura.total_banco = _valor(m.group(1))
    m = _RE_FINAL.search(texto)
    if m:
        leitura.final_cartao = m.group(1)


# ---------------------------------------------------------------- leitura

def ler_arquivo(nome: str, dados: bytes, mes_fatura: str | None = None) -> Leitura:
    ext = nome.lower().rsplit(".", 1)[-1] if "." in nome else ""
    if dados[:5] == b"%PDF-":
        ext = "pdf"
    elif b"<OFX>" in dados[:4000].upper() or b"OFXHEADER" in dados[:200].upper():
        ext = "ofx"
    leitura = Leitura(nome, hash_arquivo(dados), ext)
    try:
        if ext == "pdf":
            texto = texto_pdf(dados)
            _detalhes_texto(texto, leitura)
            leitura.linhas = ler_texto_fatura(texto, nome, mes_fatura or (leitura.vencimento or "")[:7] or None)
            if not texto.strip():
                leitura.erro = "Esse PDF não tem texto (parece foto ou digitalização). Baixe a fatura no site/app do banco."
        elif ext == "ofx":
            leitura.linhas = ler_ofx(_decodificar(dados), nome)
        elif ext in ("csv", "txt"):
            leitura.formato = "csv"
            leitura.linhas = ler_csv(_decodificar(dados), nome, mes_fatura)
        else:
            leitura.erro = "Formato não aceito. Use PDF, CSV ou OFX."
            return leitura
    except ValueError as ex:
        leitura.erro = str(ex)
        return leitura
    except Exception:  # noqa: BLE001 — arquivo estranho não pode derrubar a tela
        leitura.erro = "Não consegui ler esse arquivo."
        return leitura
    if not leitura.linhas and not leitura.erro:
        leitura.erro = "Não achei nenhuma compra nesse arquivo."
    return leitura


def ja_importado(con: sqlite3.Connection, hash_: str) -> str | None:
    """Arquivo idêntico já importado (e não desfeito): devolve a data da importação."""
    r = con.execute("SELECT i.quando FROM importacao_arquivos a JOIN importacoes i ON i.id = a.importacao_id "
                    "WHERE a.hash = ? AND i.desfeita = 0", (hash_,)).fetchone()
    return r[0] if r else None


def juntar(leituras: list[Leitura]) -> list[LinhaBanco]:
    """Junta vários arquivos sem duplicar: cada compra vale o máximo de vezes que aparece num arquivo."""
    maximo: Counter = Counter()
    exemplo: dict = {}
    for le in leituras:
        cont = Counter(ln.chave for ln in le.linhas)
        for k, n in cont.items():
            maximo[k] = max(maximo[k], n)
            exemplo.setdefault(k, next(ln for ln in le.linhas if ln.chave == k))
    saida = []
    for k, n in maximo.items():
        saida.extend([exemplo[k]] * n)
    return sorted(saida, key=lambda ln: (ln.data, normalizar(ln.descricao)))


def detectar_cartao(con: sqlite3.Connection, leituras: list[Leitura]) -> int | None:
    finais = {le.final_cartao for le in leituras if le.final_cartao}
    for c in ct.listar_cartoes(con):
        if c.final and c.final in finais:
            return c.id
    return None


def detectar_mes(con: sqlite3.Connection, cartao_id: int | None, leituras: list[Leitura]) -> str | None:
    vencs = sorted(le.vencimento for le in leituras if le.vencimento)
    if vencs:
        return vencs[-1][:7]
    if cartao_id:
        datas = [ln.data for le in leituras for ln in le.linhas if ln.valor > 0 and ln.parcela <= 1]
        if datas:
            return ct.mes_da_fatura(ct.obter_cartao(con, cartao_id), max(datas))
    return None


# ---------------------------------------------------------------- conferência

@dataclass
class Item:
    """Uma linha da fatura na tela de revisão."""
    linha: LinhaBanco
    grupo: str                     # novas | ja | creditos | pagamentos | encargos
    descricao: str                 # descrição limpa sugerida
    tipo: str = "compra"
    incluir: bool = True
    dono: int | None = None        # None = Felipe
    categoria_id: int | None = None
    fixo: bool = False             # assinatura (todo mês)
    compra_id: int | None = None   # já cadastrada / compra original do estorno
    nota: str = ""                 # explicação curta para a tela
    novo_valor_fixo: int | None = None
    valor_app: int = 0             # quanto o app espera nessa fatura (já cadastradas)


def _descricao_limpa(con: sqlite3.Connection, original: str) -> str:
    r = con.execute("SELECT limpa FROM regras_descricao WHERE original = ?", (original.strip(),)).fetchone()
    if r:
        return r[0]
    d = re.sub(r"\s+", " ", original).strip()
    d = re.sub(r"^(?:pg \*|pag\*|mp \*|mercadopago\*|ifd\*|iFood \*|pp \*|paypal \*|ec \*)", "", d, flags=re.I)
    d = d.strip(" *-")
    return titulo_bonito(d) if d.isupper() else d


SIGLAS = {"iof", "pix", "ltda", "me", "epp", "sa", "s/a", "br", "sp", "rj", "mg", "pr", "sc", "rs", "go", "df",
          "ba", "pe", "ce", "es", "tv", "cpf", "cnpj", "ipva", "iptu", "nf", "atm"}
MINUSCULAS = {"de", "da", "do", "das", "dos", "e", "em", "na", "no", "com", "para", "por"}


def titulo_bonito(texto: str) -> str:
    """'LOJA DE ROUPAS' -> 'Loja de Roupas'; 'IOF COMPRA' -> 'IOF Compra'; 'NETFLIX.COM' -> 'Netflix.com'."""
    saida = []
    for i, palavra in enumerate(texto.split(" ")):
        baixa = palavra.lower()
        if baixa.strip(".,*-") in SIGLAS:
            saida.append(palavra.upper())
        elif i > 0 and baixa in MINUSCULAS:
            saida.append(baixa)
        else:
            k = next((j for j, ch in enumerate(baixa) if ch.isalpha()), 0)
            saida.append(baixa[:k] + baixa[k:k + 1].upper() + baixa[k + 1:])
    return " ".join(saida)


def _dono_sugerido(con: sqlite3.Connection, desc_norm: str) -> int | None:
    melhor = None
    for r in con.execute("SELECT palavra, pessoa_id FROM regras_dono ORDER BY length(palavra) DESC"):
        if normalizar(r["palavra"]) in desc_norm:
            melhor = r["pessoa_id"]
            break
    return melhor


def _categoria_sugerida(con: sqlite3.Connection, descricao: str, original: str) -> int | None:
    cid = lanc.categoria_por_palavra(con, original) or lanc.categoria_por_palavra(con, descricao)
    if cid:
        return cid
    r = con.execute("SELECT categoria_id FROM compras WHERE (descricao_banco = ? COLLATE NOCASE OR "
                    "descricao = ? COLLATE NOCASE) AND categoria_id IS NOT NULL ORDER BY id DESC LIMIT 1",
                    (original, descricao)).fetchone()
    return r[0] if r else None


def _categoria_sistema(con: sqlite3.Connection, chave: str) -> int | None:
    r = con.execute("SELECT id FROM categorias WHERE chave_sistema = ?", (chave,)).fetchone()
    return r[0] if r else None


def conferir(con: sqlite3.Connection, cartao_id: int, mes: str, linhas: list[LinhaBanco]) -> list[Item]:
    """Separa as linhas: já no app, novas, créditos, pagamentos e encargos, com sugestões."""
    compras = ct.listar_compras(con, cartao_id)
    # parcelas que o app já espera nessa fatura: (compra, número da parcela)
    por_id = {c.id: c for c in compras}
    somas: dict[tuple[int, int], int] = {}
    for p in ct.parcelas(con, mes, mes, cartao_id, compras=compras):
        if p.mes == mes:
            somas[(p.compra_id, p.numero)] = somas.get((p.compra_id, p.numero), 0) + abs(p.valor)
    esperadas = [(por_id[cid], numero, total) for (cid, numero), total in somas.items()]
    usadas: set = set()

    def casar(ln: LinhaBanco) -> tuple[ct.Compra, int] | None:
        dn = normalizar(ln.descricao)
        candidatas = []
        for c, numero, total in esperadas:
            if (c.id, numero) in usadas or c.credito != (ln.valor < 0):
                continue
            nomes = {normalizar(c.descricao_banco), normalizar(c.descricao)}
            mesmo_nome = dn in nomes
            if c.fixo:
                if mesmo_nome:
                    candidatas.append((0 if total == abs(ln.valor) else 1, c, numero, total))
                continue
            if ln.parcela and ln.parcela != numero:
                continue
            if total != abs(ln.valor):
                continue
            if mesmo_nome:
                candidatas.append((0, c, numero, total))
            elif c.data == ln.data:
                candidatas.append((1, c, numero, total))
        if not candidatas:
            # compra já importada antes neste mesmo cartão (mesmo texto, data e valor da parcela)
            return None
        candidatas.sort(key=lambda x: x[0])
        _, c, numero, total = candidatas[0]
        usadas.add((c.id, numero))
        return c, total

    itens: list[Item] = []
    for ln in linhas:
        tipo = ln.tipo
        dn = normalizar(ln.descricao)
        limpa = _descricao_limpa(con, ln.descricao)
        if tipo == "pagamento":
            itens.append(Item(ln, "pagamentos", limpa, tipo, incluir=False,
                              nota="Pagamento da fatura: registre em Pagar, com quem pagou."))
            continue
        achou = casar(ln)
        if achou:
            c, total = achou
            it = Item(ln, "ja", c.descricao, c.tipo, incluir=False, compra_id=c.id, fixo=c.fixo, valor_app=total)
            if c.fixo and total != abs(ln.valor):
                it.incluir, it.novo_valor_fixo = True, abs(ln.valor)
                it.nota = "Assinatura mudou de valor: vou atualizar a partir desta fatura."
            itens.append(it)
            continue
        dono = _dono_sugerido(con, dn)
        if tipo in ("estorno", "cashback"):
            original = None
            if tipo == "estorno":
                base = normalizar(re.sub(r"(?i)estorno|devolu[cç][aã]o|reembolso|cancelamento|cr[eé]dito", "",
                                         ln.descricao))
                for c in reversed(compras):
                    if not c.credito and base and (base in normalizar(c.descricao_banco) or
                                                  base in normalizar(c.descricao)):
                        original = c
                        break
            it = Item(ln, "creditos", limpa, tipo, dono=None, compra_id=original.id if original else None,
                      categoria_id=original.categoria_id if original else None)
            if original:
                it.dono = original.donos[0][0] if len(original.donos) == 1 else None
                it.nota = f"Parece estorno de \"{original.descricao}\". O crédito vai para quem fez a compra."
            itens.append(it)
            continue
        if tipo in ("encargo", "tarifa", "iof"):
            chave = "encargos_cartao" if tipo in ("encargo", "iof") else "tarifas_bancarias"
            itens.append(Item(ln, "encargos", limpa, tipo, dono=dono,
                              categoria_id=_categoria_sistema(con, chave)))
            continue
        fixo = _tem(dn, ASSINATURA) and not ln.parcela
        nota = ""
        if ln.parcela > 1:
            ultimo = somar_meses(mes, ln.total_parcelas - ln.parcela)
            nota = (f"Parcela {ln.parcela} de {ln.total_parcelas}: entram só as que faltam "
                    f"(até a fatura de {ultimo[5:]}/{ultimo[:4]}).")
        elif ln.parcela == 1:
            nota = f"Parcelada em {ln.total_parcelas}x: as próximas parcelas já entram nas faturas seguintes."
        elif fixo:
            nota = "Parece assinatura: vai repetir todo mês até você encerrar."
        itens.append(Item(ln, "novas", limpa, "compra", dono=dono,
                          categoria_id=_categoria_sugerida(con, limpa, ln.descricao), fixo=fixo, nota=nota))
    return itens


def so_no_app(con: sqlite3.Connection, cartao_id: int, mes: str, itens: list[Item]) -> list[tuple[str, int]]:
    """Parcelas que o app espera nessa fatura mas não vieram nos arquivos (para conferir)."""
    achadas = {it.compra_id for it in itens if it.grupo == "ja"}
    somas: dict[int, list] = {}
    for p in ct.parcelas(con, mes, mes, cartao_id):
        if p.mes == mes and p.compra_id not in achadas:
            somas.setdefault(p.compra_id, [f"{p.descricao} {p.rotulo}".strip(), 0])[1] += p.valor
    return [(d, v) for d, v in somas.values()]


def total_dos_arquivos(linhas: list[LinhaBanco]) -> int:
    """Soma do que o banco cobra nessa fatura (sem os pagamentos)."""
    return sum(ln.valor for ln in linhas if ln.tipo != "pagamento")


# ---------------------------------------------------------------- gravar e desfazer

def aplicar(con: sqlite3.Connection, cartao_id: int, mes: str, itens: list[Item], leituras: list[Leitura],
            total_banco: int | None = None, aprender: bool = True) -> int:
    """Grava as linhas aprovadas como compras do cartão. Devolve o número da importação."""
    ct.obter_cartao(con, cartao_id)  # confere que o cartão existe
    with con:
        imp = con.execute("INSERT INTO importacoes (cartao_id, mes, arquivos, total_banco) VALUES (?, ?, ?, ?)",
                          (cartao_id, mes, ", ".join(le.nome for le in leituras), total_banco)).lastrowid
        for le in leituras:
            con.execute("INSERT OR REPLACE INTO importacao_arquivos (hash, importacao_id, nome) VALUES (?, ?, ?)",
                        (le.hash, imp, le.nome))
    for it in itens:
        if not it.incluir:
            continue
        ln = it.linha
        if it.grupo == "ja":
            if it.novo_valor_fixo and it.compra_id:
                ct.reajustar_fixo(con, it.compra_id, mes, it.novo_valor_fixo)
            continue
        if it.grupo == "pagamentos":
            continue
        valor = abs(ln.valor)
        donos = [(it.dono, valor * (ln.total_parcelas or 1))] if it.grupo != "creditos" or it.compra_id is None \
            else None
        if it.grupo == "creditos":
            original = ct.obter_compra(con, it.compra_id) if it.compra_id else None
            if original and it.dono is None and len(original.donos) > 1:
                donos = ct._partes(valor, original.donos, original.valor)
            else:
                donos = [(it.dono, valor)]
            c = ct.Compra(None, cartao_id, it.descricao, ln.data, valor, 1, it.tipo, mes_primeira=mes,
                          categoria_id=it.categoria_id, origem_id=it.compra_id, importacao_id=imp,
                          descricao_banco=ln.descricao, donos=donos)
            ct.salvar_compra(con, c)
            continue
        if it.fixo:
            c = ct.Compra(None, cartao_id, it.descricao, ln.data, valor, 0, "compra", mes_primeira=mes,
                          categoria_id=it.categoria_id, importacao_id=imp, descricao_banco=ln.descricao,
                          donos=[(it.dono, valor)])
            ct.salvar_compra(con, c)
        elif ln.total_parcelas > 1:
            c = ct.Compra(None, cartao_id, it.descricao, ln.data, valor * ln.total_parcelas, ln.total_parcelas,
                          "compra", categoria_id=it.categoria_id, importacao_id=imp,
                          descricao_banco=ln.descricao, donos=donos)
            ct.compra_em_andamento(con, c, max(1, ln.parcela), mes)
        else:
            tipo = it.tipo if it.tipo in ct.TIPOS_COMPRA else "compra"
            c = ct.Compra(None, cartao_id, it.descricao, ln.data, valor, 1, tipo, mes_primeira=mes,
                          categoria_id=it.categoria_id, importacao_id=imp, descricao_banco=ln.descricao,
                          donos=donos)
            ct.salvar_compra(con, c)
        if aprender:
            _aprender(con, ln.descricao, it.descricao, it.dono)
    return imp


def _aprender(con: sqlite3.Connection, original: str, limpa: str, dono: int | None) -> None:
    """Guarda a descrição limpa e, se a compra é de outra pessoa, de quem costuma ser."""
    with con:
        if limpa.strip() and limpa.strip() != original.strip():
            con.execute("INSERT INTO regras_descricao (original, limpa) VALUES (?, ?) "
                        "ON CONFLICT(original) DO UPDATE SET limpa = excluded.limpa", (original.strip(), limpa.strip()))
        if dono is not None:
            con.execute("INSERT INTO regras_dono (palavra, pessoa_id) VALUES (?, ?) "
                        "ON CONFLICT(palavra) DO UPDATE SET pessoa_id = excluded.pessoa_id",
                        (normalizar(original), dono))


def listar_importacoes(con: sqlite3.Connection, cartao_id: int | None = None) -> list[sqlite3.Row]:
    sql = ("SELECT i.*, c.nome AS cartao, (SELECT count(*) FROM compras WHERE importacao_id = i.id) AS compras "
           "FROM importacoes i JOIN cartoes c ON c.id = i.cartao_id")
    args: tuple = ()
    if cartao_id:
        sql, args = sql + " WHERE i.cartao_id = ?", (cartao_id,)
    return con.execute(sql + " ORDER BY i.id DESC", args).fetchall()


def desfazer(con: sqlite3.Connection, importacao_id: int) -> int:
    """Apaga tudo o que a importação criou. Os arquivos podem ser importados de novo."""
    with con:
        n = con.execute("DELETE FROM compras WHERE importacao_id = ?", (importacao_id,)).rowcount
        con.execute("DELETE FROM importacao_arquivos WHERE importacao_id = ?", (importacao_id,))
        con.execute("UPDATE importacoes SET desfeita = 1 WHERE id = ?", (importacao_id,))
    return n
