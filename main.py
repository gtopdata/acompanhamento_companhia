"""gera o relatorio diario de gestao em PDF"""
import argparse
from datetime import date, datetime, timedelta

from app import config
from app import extract
from app import metrics
from app import render


def main():
    parser = argparse.ArgumentParser(description="Gera o PDF de gestão do dia, mês e ano")
    parser.add_argument(
        "--data",
        help="Data de referência (dia anterior) no formato DD/MM/AAAA. Padrão: ontem.",
    )
    args = parser.parse_args()

    data_ref = (
        datetime.strptime(args.data, "%d/%m/%Y").date()
        if args.data
        else date.today() - timedelta(days=1)
    )

    df = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja.parquet")
    arq_dpto = config.INPUT_DIR / "fato_gestao_diaria_loja_dpto.parquet"
    df_dpto = extract.load_data(arq_dpto) if arq_dpto.exists() else None
    rel = metrics.calcular_relatorio(df, data_ref, df_dpto)
    html = render.renderizar_html(rel, data_ref)

    (config.OUTPUT_DIR / "relatorio.html").write_text(html, encoding="utf-8")
    pdf = render.gerar_pdf(html, config.OUTPUT_DIR / f"gestao_{data_ref:%Y%m%d}.pdf")
    print(f"PDF gerado: {pdf}")



if __name__ == "__main__":
    main()

# import pandas as pd
# pd.set_option("display.max_columns", None)

# df1 = extract.load_data(config.INPUT_DIR / "dim_departamento.parquet")
# df2 = extract.load_data(config.INPUT_DIR / "dim_unidade.parquet")
# df3 = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja_dpto.parquet")
# df4 = extract.load_data(config.INPUT_DIR / "fato_gestao_diaria_loja.parquet")
    

# df1.to_excel(config.OUTPUT_DIR / "df1.xlsx")
# df2.to_excel(config.OUTPUT_DIR / "df2.xlsx")
# df3.to_excel(config.OUTPUT_DIR / "df3.xlsx")
# df4.to_excel(config.OUTPUT_DIR / "df4.xlsx")



# print(df1.head(10))
# print(df1.columns)


# print(df2.head(10))
# print(df2.columns)


# print(df3.head(10))
# print(df3.columns)


# print(df4.head(10))
# print(df4.columns)
