import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import re

st.set_page_config(
    page_title="Анализ инфляции и зарплат",
    layout="wide",
    initial_sidebar_state="expanded"
)

@st.cache_data
def load_salary_data(file) -> pd.DataFrame:
    raw = pd.read_excel(file, header=None, dtype=str)
    year_row_idx = None
    for i, row in raw.iterrows():
        for val in row.values:
            if isinstance(val, str) and any(year in val for year in ["2017", "2018", "2019", "2020"]):
                year_row_idx = i
                break
        if year_row_idx is not None:
            break
    if year_row_idx is None:
        st.error("Не удалось найти строку с годами. Проверьте формат файла зарплат.")
        st.stop()

    years_raw = raw.iloc[year_row_idx, 1:].dropna().tolist()
    years = []
    for y in years_raw:
        y_digits = re.sub(r'\D', '', str(y))
        if len(y_digits) >= 4:
            years.append(int(y_digits[:4]))
    if not years:
        st.error("Не удалось извлечь годы из заголовка.")
        st.stop()

    data_rows = raw.iloc[year_row_idx + 1:, :]
    sectors = []
    values = []
    for idx, row in data_rows.iterrows():
        sector_name = str(row.iloc[0]).strip()
        if not sector_name:
            continue
        numeric_vals = []
        for j in range(1, len(years) + 1):
            if j >= len(row):
                numeric_vals.append(np.nan)
            else:
                cell = str(row.iloc[j]).replace(' ', '').replace(',', '.')
                try:
                    numeric_vals.append(float(cell))
                except ValueError:
                    numeric_vals.append(np.nan)
        if all(pd.isna(numeric_vals)):
            continue
        sectors.append(sector_name)
        values.append(numeric_vals)

    if not sectors:
        st.error("Не найдено ни одной отрасли с числовыми данными.")
        st.stop()

    df_salary = pd.DataFrame(values, index=sectors, columns=years)
    df_salary = df_salary.astype(float)
    return df_salary

@st.cache_data
def load_inflation_data(file) -> pd.DataFrame:
    raw = pd.read_excel(file, header=None, dtype=str)
    year_row_idx = None
    for i, row in raw.iterrows():
        if str(row.iloc[0]).strip().lower() == 'год':
            year_row_idx = i
            break
    if year_row_idx is None:
        st.error("Не удалось найти строку с заголовками 'Год' в файле инфляции.")
        st.stop()

    df_infl = pd.read_excel(file, skiprows=year_row_idx)
    cols = list(df_infl.columns)
    cols[0] = 'Год'
    df_infl.columns = cols
    df_infl = df_infl[pd.to_numeric(df_infl['Год'], errors='coerce').notna()]
    df_infl['Год'] = df_infl['Год'].astype(int)
    df_infl.set_index('Год', inplace=True)
    if 'Всего' in df_infl.columns:
        df_infl['Годовая инфляция'] = pd.to_numeric(df_infl['Всего'], errors='coerce')
    else:
        st.error("В файле инфляции не найден столбец 'Всего'.")
        st.stop()
    df_infl.dropna(subset=['Годовая инфляция'], inplace=True)
    return df_infl

def calculate_real_salary(nominal_series: pd.Series, inflation_rates: pd.Series, base_year: int = 2017) -> pd.Series:
    years = sorted(set(nominal_series.index) & set(inflation_rates.index))
    nominal = nominal_series[years].astype(float)
    infl = inflation_rates[years].astype(float)

    cpi = {}
    cpi_prev = 100.0
    for y in sorted(years):
        if y == base_year:
            cpi[y] = 100.0
            cpi_prev = 100.0
        elif y > base_year:
            cpi_prev = cpi_prev * (1 + infl[y] / 100.0)
            cpi[y] = cpi_prev

    real = {}
    for y in years:
        if y in cpi:
            real[y] = nominal[y] / (cpi[y] / 100.0)
    return pd.Series(real, name='Реальная зарплата')

st.title("Анализ инфляции и заработных плат")

st.sidebar.header("Загрузка данных")
salary_file = st.sidebar.file_uploader("Файл с номинальными зарплатами (xlsx)", type=["xlsx"])
inflation_file = st.sidebar.file_uploader("Файл с инфляцией (xlsx)", type=["xlsx"])

if salary_file and inflation_file:
    df_salary = load_salary_data(salary_file)
    df_inflation = load_inflation_data(inflation_file)

    st.sidebar.success("Данные успешно загружены.")

    with st.expander("Просмотр загруженных данных"):
        st.subheader("Номинальные зарплаты по отраслям")
        st.dataframe(df_salary)
        st.subheader("Инфляция (годовая, %%)")
        st.dataframe(df_inflation[['Годовая инфляция']])

    all_sectors = df_salary.index.tolist()
    selected_sectors = st.multiselect(
        "Выберите отрасли для анализа",
        options=all_sectors,
        default=all_sectors[:1] if all_sectors else []
    )

    if not selected_sectors:
        st.warning("Выберите хотя бы одну отрасль для отображения графиков.")
        st.stop()

    inflation_rates = df_inflation['Годовая инфляция']

    combined_data = []
    real_salaries = {}
    nominal_salaries = {}
    base_year = None
    for sector in selected_sectors:
        nominal = df_salary.loc[sector].dropna()
        if nominal.empty:
            continue
        if base_year is None:
            base_year = int(min(nominal.index))
        real = calculate_real_salary(nominal, inflation_rates, base_year=base_year)
        real_salaries[sector] = real
        nominal_salaries[sector] = nominal

        tmp = pd.DataFrame({
            'Год': nominal.index,
            'Отрасль': sector,
            'Номинальная зарплата': nominal.values,
            'Инфляция (%)': inflation_rates.reindex(nominal.index).values,
            'Реальная зарплата': real.values
        })
        tmp['Прирост номинальной (%)'] = tmp['Номинальная зарплата'].pct_change() * 100
        tmp['Прирост реальной (%)'] = tmp['Реальная зарплата'].pct_change() * 100
        combined_data.append(tmp)

    if not combined_data:
        st.error("Для выбранных отраслей нет данных.")
        st.stop()

    full_df = pd.concat(combined_data, ignore_index=True)
    full_df.set_index(['Отрасль', 'Год'], inplace=True)

    st.subheader("Сводная таблица показателей")
    st.dataframe(full_df.style.format({
        'Номинальная зарплата': '{:,.0f}'.format,
        'Инфляция (%)': '{:.1f}'.format,
        'Реальная зарплата': '{:,.0f}'.format,
        'Прирост номинальной (%)': '{:+.1f}'.format,
        'Прирост реальной (%)': '{:+.1f}'.format
    }))

    fig_real = make_subplots(specs=[[{"secondary_y": True}]])
    fig_real.add_trace(
        go.Bar(x=inflation_rates.index, y=inflation_rates.values,
               name="Инфляция (%)", marker_color='lightcoral', opacity=0.7),
        secondary_y=False
    )
    colors = ['royalblue', 'seagreen', 'darkorange', 'purple', 'brown', 'pink', 'gray', 'olive', 'cyan', 'magenta']
    for i, (sector, real) in enumerate(real_salaries.items()):
        fig_real.add_trace(
            go.Scatter(x=real.index, y=real.values,
                       mode='lines+markers', name=f'{sector} (реальная)',
                       line=dict(color=colors[i % len(colors)], width=3)),
            secondary_y=True
        )
    fig_real.update_layout(
        title_text="Реальная заработная плата и инфляция",
        hovermode='x unified',
        legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1)
    )
    fig_real.update_xaxes(title_text="Год")
    fig_real.update_yaxes(title_text="Инфляция (%)", secondary_y=False)
    fig_real.update_yaxes(title_text="Реальная зарплата (руб.)", secondary_y=True)
    st.plotly_chart(fig_real, use_container_width=True)

    fig_nominal = make_subplots(specs=[[{"secondary_y": True}]])
    fig_nominal.add_trace(
        go.Bar(x=inflation_rates.index, y=inflation_rates.values,
               name="Инфляция (%)", marker_color='lightcoral', opacity=0.7),
        secondary_y=False
    )
    for i, (sector, nominal) in enumerate(nominal_salaries.items()):
        fig_nominal.add_trace(
            go.Scatter(x=nominal.index, y=nominal.values,
                       mode='lines+markers', name=f'{sector} (номинальная)',
                       line=dict(color=colors[i % len(colors)], width=3)),
            secondary_y=True
        )
    fig_nominal.update_layout(
        title_text="Номинальная заработная плата и инфляция",
        hovermode='x unified',
        legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1)
    )
    fig_nominal.update_xaxes(title_text="Год")
    fig_nominal.update_yaxes(title_text="Инфляция (%)", secondary_y=False)
    fig_nominal.update_yaxes(title_text="Номинальная зарплата (руб.)", secondary_y=True)
    st.plotly_chart(fig_nominal, use_container_width=True)

    fig_growth = go.Figure()
    fig_growth.add_trace(go.Bar(x=inflation_rates.index, y=inflation_rates.values,
                                name="Инфляция (%)", marker_color='lightcoral', opacity=0.7))
    for i, (sector, real) in enumerate(real_salaries.items()):
        growth = real.pct_change() * 100
        fig_growth.add_trace(go.Scatter(x=growth.index, y=growth.values,
                                        mode='lines+markers', name=f'{sector} прирост реальной (%)',
                                        line=dict(color=colors[i % len(colors)], width=2)))
    fig_growth.update_layout(title="Годовой прирост реальной заработной платы и инфляция",
                             hovermode='x unified',
                             legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1),
                             xaxis_title="Год", yaxis_title="Проценты")
    st.plotly_chart(fig_growth, use_container_width=True)

    avg_nominal = df_salary.mean(axis=0)
    fig_ratio = go.Figure()
    fig_ratio.add_hline(y=100, line_dash="dot", line_color="gray", annotation_text="Среднее по РФ")
    for i, (sector, nominal) in enumerate(nominal_salaries.items()):
        ratio = nominal / avg_nominal * 100
        fig_ratio.add_trace(go.Scatter(x=ratio.index, y=ratio.values,
                                       mode='lines+markers', name=f'{sector}',
                                       line=dict(color=colors[i % len(colors)], width=3)))
    fig_ratio.update_layout(title="Отношение зарплаты к средней по РФ",
                            xaxis_title="Год", yaxis_title="% от средней",
                            hovermode='x unified')
    st.plotly_chart(fig_ratio, use_container_width=True)

    last_year = max(inflation_rates.index)
    if last_year in df_salary.columns:
        real_last_year = {}
        for sector in df_salary.index:
            nom = df_salary.loc[sector].dropna()
            if not nom.empty and last_year in nom.index:
                real_last_year[sector] = calculate_real_salary(nom, inflation_rates, base_year=base_year).get(last_year, np.nan)
        real_last_series = pd.Series(real_last_year).dropna().sort_values(ascending=True)
        colors_bar = ['seagreen' if s in selected_sectors else 'lightgray' for s in real_last_series.index]
        fig_bar = go.Figure(data=[go.Bar(x=real_last_series.values, y=real_last_series.index,
                                         orientation='h', marker_color=colors_bar)])
        fig_bar.update_layout(title=f"Реальная зарплата по отраслям в {last_year} году",
                              xaxis_title="Руб.", yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig_bar, use_container_width=True)

    fig_cum = go.Figure()
    cum_infl = inflation_rates.cumsum()
    fig_cum.add_trace(go.Scatter(x=cum_infl.index, y=cum_infl.values,
                                 mode='lines+markers', name='Накопленная инфляция',
                                 line=dict(color='lightcoral', width=2)))
    for i, (sector, real) in enumerate(real_salaries.items()):
        base_val = real.iloc[0]
        cum_growth = (real / base_val - 1) * 100
        fig_cum.add_trace(go.Scatter(x=cum_growth.index, y=cum_growth.values,
                                     mode='lines+markers', name=f'{sector}',
                                     line=dict(color=colors[i % len(colors)], width=2, dash='dash')))
    fig_cum.update_layout(title="Накопленный рост реальной зарплаты и инфляция",
                          xaxis_title="Год", yaxis_title="Накопленное изменение (%)",
                          legend=dict(orientation='h', yanchor='bottom', y=1.02, xanchor='right', x=1))
    st.plotly_chart(fig_cum, use_container_width=True)

else:
    st.info("Загрузите оба файла для начала анализа.")