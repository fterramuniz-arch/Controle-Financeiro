"""Lista inicial de categorias. Tudo pode ser editado depois no app."""

# (nome, ícone, cor, [subcategorias])
DESPESAS = [
    ("Moradia", "HOME_ROUNDED", "#10b981", ["Aluguel", "Condomínio", "Energia", "Água", "Internet", "Gás"]),
    ("Mercado", "SHOPPING_CART_ROUNDED", "#f59e0b", []),
    ("Alimentação fora", "RESTAURANT_ROUNDED", "#f97316", ["Restaurante", "Delivery", "Lanche"]),
    ("Transporte", "DIRECTIONS_CAR_ROUNDED", "#f43f5e", ["Combustível", "Uber e táxi", "Manutenção", "Estacionamento"]),
    ("Saúde", "MEDICAL_SERVICES_ROUNDED", "#0ea5e9", ["Farmácia", "Plano de saúde", "Consultas"]),
    ("Educação", "SCHOOL_ROUNDED", "#14b8a6", ["Escola", "Cursos", "Livros"]),
    ("Lazer", "CELEBRATION_ROUNDED", "#a855f7", ["Viagem", "Passeios"]),
    ("Assinaturas", "SUBSCRIPTIONS_ROUNDED", "#ec4899", []),
    ("Vestuário", "CHECKROOM_ROUNDED", "#8b5cf6", []),
    ("Casa", "CHAIR_ROUNDED", "#84cc16", ["Manutenção da casa", "Móveis e utensílios"]),
    ("Pets", "PETS_ROUNDED", "#fb923c", []),
    ("Presentes", "CARD_GIFTCARD_ROUNDED", "#e879f9", []),
    ("Impostos e taxas", "ACCOUNT_BALANCE_ROUNDED", "#64748b", ["IPVA", "IPTU"]),
    ("Cuidados pessoais", "SPA_ROUNDED", "#f472b6", []),
]

RECEITAS = [
    ("Salário", "WORK_ROUNDED", "#10b981", []),
    ("Renda extra", "PAYMENTS_ROUNDED", "#22c55e", []),
    ("Outras receitas", "SAVINGS_ROUNDED", "#06b6d4", []),
]

# Categorias do sistema: usadas automaticamente pelo app. Não podem ser arquivadas.
SISTEMA = [
    ("rendimentos", "Rendimentos", "receita", "TRENDING_UP_ROUNDED", "#0ea5e9"),
    ("juros_investimentos", "Juros de investimentos", "receita", "PERCENT_ROUNDED", "#10b981"),
    ("tarifas_bancarias", "Tarifas bancárias", "despesa", "RECEIPT_LONG_ROUNDED", "#64748b"),
    ("encargos_cartao", "Encargos do cartão", "despesa", "CREDIT_CARD_ROUNDED", "#ef4444"),
    ("juros_dividas", "Juros de dívidas", "despesa", "TRENDING_DOWN_ROUNDED", "#f97316"),
    ("ajuda_familia", "Ajuda à família", "despesa", "VOLUNTEER_ACTIVISM_ROUNDED", "#ec4899"),
    ("ajuste_saldo", "Ajuste de saldo", "ajuste", "TUNE_ROUNDED", "#94a3b8"),
]


def criar_categorias_iniciais(con) -> None:
    with con:
        ordem = 0
        for tipo, lista in (("despesa", DESPESAS), ("receita", RECEITAS)):
            for nome, icone, cor, subs in lista:
                ordem += 1
                cur = con.execute(
                    "INSERT INTO categorias (nome, tipo, icone, cor, ordem) VALUES (?, ?, ?, ?, ?)",
                    (nome, tipo, icone, cor, ordem),
                )
                for i, sub in enumerate(subs):
                    con.execute(
                        "INSERT INTO categorias (nome, tipo, icone, cor, pai_id, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                        (sub, tipo, icone, cor, cur.lastrowid, i),
                    )
        for chave, nome, tipo, icone, cor in SISTEMA:
            ordem += 1
            con.execute(
                "INSERT INTO categorias (nome, tipo, icone, cor, chave_sistema, ordem) VALUES (?, ?, ?, ?, ?, ?)",
                (nome, tipo, icone, cor, chave, ordem),
            )
