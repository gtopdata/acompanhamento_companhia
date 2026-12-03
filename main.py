"""gera o relatorio diario de gestao em PDF"""
import argparse
from datetime import date, datetime, timedelta

from app import config
from app import extract
from app import metrics
from app import render


# def main():
#     parser = argparse.ArgumentParser(description="Gera o PDF de gestão do dia, mês e ano")
#     parser.add_argument(
#         "--data",
#         help="Data de referência (dia anterior) no formato DD/MM/AAAA. Padrão: ontem.",
#     )
#     args = parser.parse_args()

#     data_ref = (
#         datetime.strptime(args.data, "%d/%m/%Y").date()
#         if args.data
#         else date.today() - timedelta(days=1)
#     )

#     df = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja.parquet")
#     arq_dpto = config.INPUT_DIR / "fato_gestao_diaria_loja_dpto.parquet"
#     df_dpto = extract.load_data(arq_dpto) if arq_dpto.exists() else None
#     rel = metrics.calcular_relatorio(df, data_ref, df_dpto)
#     html = render.renderizar_html(rel, data_ref)

#     (config.OUTPUT_DIR / "relatorio.html").write_text(html, encoding="utf-8")
#     pdf = render.gerar_pdf(html, config.OUTPUT_DIR / f"gestao_{data_ref:%Y%m%d}.pdf")
#     print(f"PDF gerado: {pdf}")



# if __name__ == "__main__":
#     main()

import pandas as pd
pd.set_option("display.max_columns", None)

df1 = extract.load_data(config.INPUT_DIR / "dim_departamento.parquet")
df2 = extract.load_data(config.INPUT_DIR / "dim_unidade.parquet")
df3 = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_dia.parquet")
df4 = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja_dpto.parquet")
df5 = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja.parquet")
    

df1.to_excel(config.OUTPUT_DIR / "df1_dim_dpto.xlsx")
df2.to_excel(config.OUTPUT_DIR / "df2_dim_uni.xlsx")
df3.to_excel(config.OUTPUT_DIR / "df3_fato_venda_diaria.xlsx")
df4.to_excel(config.OUTPUT_DIR / "df4_fato_venda_diaria_dpto.xlsx")
df5.to_excel(config.OUTPUT_DIR / "df5_fato_venda_diaria_unid.xlsx")

