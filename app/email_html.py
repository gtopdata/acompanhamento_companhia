"""Corpo do e-mail diario (HTML com estilos inline, compativel com Outlook/Gmail)."""
from datetime import date
from html import escape

from app import formatters as f
from app.metrics import Periodo

NAVY, MUTED, LINE = "#08254f", "#5f6f89", "#dde4f0"
POS, NEG = "#1a7a4c", "#b83a47"
AZUL, AMBAR = "#2b6bff", "#c77d0a"


def _kpi(rotulo: str, p: Periodo) -> str:
    t = p.total
    cor = POS if (t.atingimento or 0) >= 1 else NEG
    return (
        f'<td style="width:33.33%;padding:0 4px"><div style="padding:12px 14px;border:1px solid {LINE};border-radius:10px;background:#fff">'
        f'<div style="font-size:11px;font-weight:700;color:{MUTED};letter-spacing:.3px">{rotulo}</div>'
        f'<div style="font-size:22px;font-weight:700;color:{cor};margin-top:4px">{f.percentual(t.atingimento)}</div>'
        f'<div style="font-size:12px;color:{MUTED};margin-top:2px">{f.moeda_compacta(t.saldo, True)} vs. meta</div>'
        f"</div></td>"
    )


def _item(i: dict) -> str:
    alta = i["prioridade"] == "alta"
    cor = NEG if alta else AMBAR
    tag = "PRIORIDADE ALTA" if alta else "ATENÇÃO"
    return (
        f'<div style="border:1px solid {LINE};border-left:4px solid {cor};border-radius:10px;background:#fff;'
        f'padding:14px 16px;margin-top:12px">'
        f'<div style="font-size:11px;font-weight:700;color:{cor};letter-spacing:.4px">{tag}</div>'
        f'<div style="font-size:16px;font-weight:700;color:{NAVY};margin:4px 0 8px">{escape(i["titulo"])}</div>'
        f'<div style="font-size:13px;color:#33415c;line-height:1.5"><b>O que os dados mostram:</b> {escape(i["evidencia"])}</div>'
        f'<div style="font-size:13px;color:#33415c;line-height:1.5;margin-top:6px"><b>Hipótese:</b> {escape(i["hipotese"])}</div>'
        f'<div style="font-size:13px;color:{NAVY};line-height:1.5;margin-top:8px;padding:8px 10px;'
        f'background:#e8eefb;border-radius:8px"><b>Ação sugerida:</b> {escape(i["acao"])}</div>'
        f"</div>"
    )


def montar_email(
    rel: dict[str, Periodo], data_ref: date, briefing: dict | None, logo_uri: str | None = None
) -> str:
    """logo_uri so e usado na versao em imagem (clientes de e-mail bloqueiam data URI)."""
    d = data_ref.strftime("%d/%m/%Y")
    kpis = (
        f'<table role="presentation" width="100%" cellspacing="0" style="border-collapse:separate;margin:0 -4px;width:calc(100% + 8px)">'
        f"<tr>{_kpi('DIA ANTERIOR', rel['dia'])}{_kpi('MÊS', rel['mes'])}{_kpi('ANO', rel['ano'])}</tr></table>"
    )
    if briefing:
        itens = "".join(_item(i) for i in briefing["itens"])
        if not briefing["itens"]:
            itens = (
                f'<div style="margin-top:12px;padding:14px 16px;border:1px solid {LINE};border-radius:10px;'
                f'background:#fff;font-size:13px;color:{MUTED}">Nenhum ponto exige ação específica hoje.</div>'
            )
        destaque = (
            f'<div style="margin-top:12px;padding:12px 16px;border-radius:10px;background:#e6f4ec;'
            f'font-size:13px;color:{POS};line-height:1.5"><b>Funcionando bem:</b> '
            f'{escape(briefing["destaque_positivo"])}</div>'
            if briefing.get("destaque_positivo") else ""
        )
        alertas = "".join(
            f'<li style="margin-top:4px">{escape(a)}</li>' for a in briefing.get("alertas_dados", [])
        )
        alertas = (
            f'<div style="margin-top:16px;font-size:12px;color:{MUTED}"><b>Pontos de atenção nos dados</b>'
            f'<ul style="margin:6px 0 0 18px;padding:0">{alertas}</ul></div>' if alertas else ""
        )
        corpo = (
            f'<div style="font-size:14px;color:#33415c;line-height:1.55;margin-top:18px">{escape(briefing["resumo"])}</div>'
            f"{itens}{destaque}{alertas}"
        )
    else:
        corpo = (
            f'<div style="font-size:13px;color:{MUTED};margin-top:18px">'
            f"O briefing automático não ficou disponível hoje. O relatório completo segue em anexo.</div>"
        )

    logo = (
        f'<td width="64" align="right"><img src="{logo_uri}" width="56" height="56" alt="GTOP" '
        f'style="display:block;border-radius:10px"></td>' if logo_uri else ""
    )
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>Gestão de resultados - {d}</title></head>
<body style="margin:0;background:#f3f6fb;font-family:'Segoe UI',Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:20px 12px">
<table role="presentation" width="640" cellspacing="0" cellpadding="0" style="max-width:640px;width:100%">
<tr><td style="background:{NAVY};border-radius:12px 12px 0 0;padding:20px 24px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td>
<div style="font-size:11px;font-weight:700;color:#c3cfeb;letter-spacing:.4px">GRUPO GTOP / GESTÃO DE RESULTADOS</div>
<div style="font-size:22px;font-weight:700;color:#fff;margin-top:4px">Briefing do dia · {d}</div></td>{logo}</tr></table></td></tr>
<tr><td style="padding:18px 24px 24px;background:#f3f6fb">
{kpis}
{corpo}
<div style="margin-top:22px;padding-top:12px;border-top:1px solid {LINE};font-size:11px;color:{MUTED};line-height:1.5">
O relatório completo (unidades e departamentos) segue em anexo em PDF.
Os apontamentos acima foram gerados por IA a partir dos dados do relatório; as hipóteses precisam de validação antes de virar decisão.</div>
</td></tr></table></td></tr></table></body></html>"""
