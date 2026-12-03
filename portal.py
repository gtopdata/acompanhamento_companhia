"""Portal de consulta (Streamlit): perguntas em linguagem natural sobre os resultados da companhia.

Executar:  .venv\\Scripts\\python.exe -m streamlit run portal.py
"""
import dataclasses
import os
import time
import uuid

import anthropic
import streamlit as st

from app import config
from app.agente import agente, dados as base
from app.compradores import NOMES_DEPTO
from app.unidades import UNIDADES

st.set_page_config(page_title="Portal de consulta - Gestão de resultados", page_icon=":material/chat:", layout="centered")

SUGESTOES = {
    ":blue[:material/storefront:] Rede Top ontem": "Quanto a bandeira Rede Top vendeu ontem?",
    ":green[:material/trending_down:] Unidades abaixo da meta": "Quais as 5 unidades mais abaixo da meta no mês?",
    ":orange[:material/category:] Departamentos do ano": "Como estão os departamentos no acumulado do ano? Mostre os que mais precisam de atenção.",
    ":violet[:material/compare_arrows:] Bandeiras no mês": "Compare as bandeiras no acumulado do mês.",
}


# ------------------------------------------------------------------ acesso e dados
def _exigir_senha() -> None:
    """Se PORTAL_SENHA estiver definida, pede a senha antes de mostrar qualquer dado."""
    senha = os.environ.get("PORTAL_SENHA")
    if not senha or st.session_state.get("autenticado"):
        return
    st.title("Portal de consulta")
    with st.form("acesso"):
        digitada = st.text_input("Senha de acesso", type="password")
        entrou = st.form_submit_button("Entrar")
    if entrou and digitada == senha:
        st.session_state.autenticado = True
        st.rerun()
    if entrou:
        st.error("Senha incorreta.", icon=":material/lock:")
    st.stop()


@st.cache_resource(ttl=1800, max_entries=4)
def _carregar(ref_iso: str, assinatura: tuple):
    """Cache das bases; a assinatura (data de modificação dos arquivos) recarrega quando elas mudam."""
    from datetime import date

    return base.carregar(date.fromisoformat(ref_iso))


def _assinatura() -> tuple:
    return tuple(
        (config.INPUT_DIR / n).stat().st_mtime if (config.INPUT_DIR / n).exists() else 0
        for n in (base.ARQ_LOJA, base.ARQ_DPTO, base.ARQ_DIM)
    )


_exigir_senha()

# ------------------------------------------------------------------ barra lateral
with st.sidebar:
    st.header("Consulta de resultados")
    perfil = st.selectbox(
        "Perfil de acesso",
        ["Diretoria (acesso total)", "Departamento", "Unidade"],
        help="Restringe o que as respostas podem mostrar. No piloto é uma escolha manual; depois será "
             "definido pelo login.",
    )
    restricao = base.Restricao()
    if perfil == "Departamento":
        escolha = st.selectbox("Departamento", list(NOMES_DEPTO.values()), key="perfil_depto")
        ids = [i for i, n in NOMES_DEPTO.items() if n == escolha]
        restricao = base.Restricao(f"Departamento {escolha}", departamentos=ids)
    elif perfil == "Unidade":
        escolha = st.selectbox("Unidade", [f"{c} - {n}" for c, n in UNIDADES.items()], key="perfil_unidade")
        restricao = base.Restricao(f"Unidade {escolha}", unidades=[escolha.split(" - ")[0]])
    data_ref = st.date_input(
        "Data de referência (dia anterior)", value=base.data_referencia_padrao(), format="DD/MM/YYYY",
        help="O 'ontem' das respostas. Por padrão é o dia anterior à geração das bases.",
    )
    novo = st.button("Nova conversa", icon=":material/edit_square:", width="stretch")
    st.caption(
        "Base: dia anterior, acumulado do mês e do ano (com o mesmo período de 2025). "
        "Não há histórico de outros dias."
    )

dados = dataclasses.replace(_carregar(data_ref.isoformat(), _assinatura()), restricao=restricao)

# ------------------------------------------------------------------ conversa
if "mensagens" not in st.session_state or novo:
    st.session_state.mensagens = []

mensagens = st.session_state.mensagens
st.title("Portal de consulta")
st.caption(f"Pergunte sobre vendas, metas, margem e perdas. Referência: {data_ref:%d/%m/%Y} · {restricao.rotulo}")

for m in mensagens:
    with st.chat_message(m["role"]):
        if passos := m.get("passos"):
            with st.status(f"Consultou a base ({len(passos)})", type="compact", state="complete"):
                for p in passos:
                    with st.status(p["rotulo"], type="step", state="complete"):
                        st.code(p["detalhe"], language="json")
        st.markdown(m["content"])

prompt = st.chat_input("Ex.: Quanto a bandeira Rede Top vendeu ontem?", submit_mode="disable")
if not mensagens:
    espaco = st.empty()
    escolhida = espaco.pills("Sugestões", list(SUGESTOES), label_visibility="collapsed")
    if escolhida:
        prompt = SUGESTOES[escolhida]
    if prompt:
        espaco.empty()

if prompt:
    historico = [{"role": m["role"], "content": m["content"]} for m in mensagens]
    mensagens.append({"id": uuid.uuid4().hex, "role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        inicio = time.time()
        resposta = None
        with st.status(":shimmer[Consultando a base]", type="compact") as pensando:
            def _passo(rotulo: str, detalhe: str) -> None:
                with pensando.status(rotulo, type="step", state="complete"):
                    st.code(detalhe, language="json")

            try:
                resposta = agente.responder(prompt, dados, historico, on_passo=_passo)
                pensando.update(label=f"Consultou a base ({len(resposta.passos)}) em {time.time() - inicio:.0f} s",
                                state="complete")
            except anthropic.AuthenticationError:
                pensando.update(label="Falha de autenticação", state="error")
            except anthropic.APIError:
                pensando.update(label="Falha na consulta", state="error")
        if resposta is None:
            st.error(
                "Não consegui consultar o assistente agora. Verifique a chave da API (ANTHROPIC_API_KEY no .env) "
                "e tente novamente.",
                title="Assistente indisponível", icon=":material/error:",
            )
            mensagens.pop()  # a pergunta fica sem resposta; o usuário pode repetir
        else:
            st.markdown(resposta.texto)
            mensagens.append({
                "id": uuid.uuid4().hex, "role": "assistant", "content": resposta.texto, "passos": resposta.passos,
            })

st.caption("Respostas geradas por IA a partir da base oficial de gestão. Confira números críticos nos relatórios.")
