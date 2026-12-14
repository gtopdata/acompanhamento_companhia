"""Identificacao padrao de mensagens automaticas (IA GTOP).

Modulo sem dependencias do projeto: pode ser copiado para qualquer automacao que envie e-mail.
Dois blocos, ambos em HTML com estilo inline (compativel com Outlook e Gmail):
  - etiqueta_topo(): selo curto para o cabecalho;
  - bloco_assinatura(): quadro no fim do e-mail (quem gerou, quando e origem dos dados).
Contato: opcional (parametro contato); por padrao a assinatura nao traz linha de contato.
"""
from datetime import datetime
from html import escape

SISTEMA = "IA GTOP"


def etiqueta_topo(sistema: str = SISTEMA) -> str:
    """Selo no cabecalho (fundo escuro): 'MENSAGEM AUTOMATICA . IA GTOP'."""
    return (
        '<div style="margin-bottom:10px"><span style="display:inline-block;background:#1c4a8d;color:#e4ecff;'
        'font-size:10px;font-weight:700;letter-spacing:.8px;padding:3px 9px;border-radius:10px">'
        f"MENSAGEM AUTOMÁTICA · {escape(sistema.upper())}</span></div>"
    )


def bloco_assinatura(
    origem: str = "dos dados oficiais de gestão",
    usa_ia: bool = False,
    complemento: str = "Os números completos estão no relatório em anexo.",
    sistema: str = SISTEMA,
    contato: str | None = None,  # opcional: se informado, acrescenta a linha "Dúvidas: ..."
    gerado_em: datetime | None = None,
) -> str:
    """Quadro de assinatura para o fim do e-mail."""
    agora = gerado_em or datetime.now()
    ia = "O texto de análise foi elaborado por inteligência artificial. " if usa_ia else ""
    linhas = [
        f'<div style="font-size:12.5px;font-weight:700;color:#08254f">Mensagem automática · {escape(sistema)}</div>',
        f'<div style="margin-top:3px">Gerada em {agora:%d/%m/%Y} às {agora:%H:%M} a partir {escape(origem)}.</div>',
        f'<div style="margin-top:3px">{ia}{escape(complemento)}</div>',
        *([f'<div style="margin-top:3px">Dúvidas: {escape(contato)}</div>'] if contato else []),
    ]
    return (
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin-top:14px">'
        '<tr><td style="background:#e9eff9;border-left:4px solid #2f6fd6;border-radius:6px;padding:11px 14px;'
        'font-size:11.5px;line-height:1.5;color:#33415c">' + "".join(linhas) + "</td></tr></table>"
    )
