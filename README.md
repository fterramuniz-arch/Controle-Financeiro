# Lastro

Controle financeiro pessoal. App de computador feito em Python + Flet + SQLite.

## Como abrir

1. Dê dois cliques em **Abrir Lastro.bat**.
2. Na primeira vez ele prepara tudo sozinho (1 a 2 minutos) e baixa a parte visual do Flet.
3. Se o app não abrir, use **Lastro - modo diagnostico.bat**: ele mostra o erro numa tela preta.
4. Na primeira vez que o app abre, ele cria o atalho **Lastro** no menu Iniciar e na Área de Trabalho.
   Daí em diante abra por esse atalho. Para fixar: com o Lastro aberto, clique com o botão direito
   no ícone dele na barra de tarefas e escolha **Fixar na barra de tarefas**.

## Onde ficam os seus dados

Num arquivo só, fora desta pasta: `%LOCALAPPDATA%\Lastro\lastro.db`.
Atualizar ou apagar esta pasta **não apaga** os seus dados.
O caminho exato aparece em Configurações › Sobre.

## Para quem programa

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt pytest
python -m lastro        # abre o app
python -m pytest        # roda os testes
```

- Dinheiro sempre em centavos inteiros (`lastro/dinheiro.py`).
- Mudanças no banco entram como migração nova em `lastro/banco.py` (nunca editar as antigas).
- Regras de negócio ficam fora das telas (`lastro/contas.py`, `lastro/categorias.py`); telas em `lastro/ui/`.

## Andamento

| Passo | O que é | Situação |
|---|---|---|
| 1 | Instalar Python e Flet | pronto |
| 2 | Esqueleto: janela, menu, tema claro/escuro | pronto |
| 3 | Banco de dados | pronto |
| 4 | Contas e Categorias | pronto |
| 5 | Lançamentos, transferências, conferência e Orçamento | pronto |
| 6 | Cartões, Pessoas e importação de faturas | pronto |
| 7 | Investimentos | pronto |
| 8 | Dívidas e Patrimônio | pronto |
| 9 | Painel completo e Análise | pronto |
| 10 | Abas Despesas, Receitas e Balanço (gráficos de 12 meses) | pronto |
| 11 | Ícone, atalhos e fixar na barra de tarefas (`lastro/windows.py`) | pronto |
| 12 | Análise do cartão: este mês x mês passado (`lastro/analise_cartao.py`) | pronto |
