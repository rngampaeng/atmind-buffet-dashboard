import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import numpy as np
import datetime
import re

#--- Time Parsing Function ---
def parse_excel_time(val, day_str):
    if pd.isna(val):
        return pd.NaT
    try:
        base_date = pd.to_datetime("2026-01-01") + datetime.timedelta(days=hash(str(day_str)) % 30)
        if isinstance(val, datetime.time):
            return pd.Timestamp.combine(base_date.date(), val)
        if isinstance(val, pd.Timestamp):
            return pd.Timestamp.combine(base_date.date(), val.time())
        res = pd.to_datetime(val, errors='coerce')
        if pd.notna(res):
            return pd.Timestamp.combine(base_date.date(), res.time())
        return pd.NaT
    except:
        return pd.NaT

#--- Config ---
st.set_page_config(page_title="Busy Buffet Dashboard", layout="wide")

#--- Load Data ---
@st.cache_data
def load_data():
    all_sheets = pd.read_excel("Data/BusyBuffetDataset.xlsx", sheet_name=None)
    df_list = []

    for sheet_name, data in all_sheets.items():
        data['day'] = sheet_name

        time_cols = ['queue_start', 'queue_end', 'meal_start', 'meal_end']
        for col in time_cols:
            data[col] = data[col].apply(lambda x: parse_excel_time(x, sheet_name))
            data[col] = pd.to_datetime(data[col])

        df_list.append(data)

    df = pd.concat(df_list, ignore_index=True)

    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    df['guest_type'] = df['guest_type'].astype(str).str.strip().str.lower()

    df['meal_duration'] = (df['meal_end'] - df['meal_start']).dt.total_seconds() / 60
    df['wait_time'] = (df['queue_end'] - df['queue_start']).dt.total_seconds() / 60

    invalid_meal = (df['meal_duration'] < 0) | (df['meal_duration'] > 300)
    df.loc[invalid_meal, 'meal_duration'] = np.nan
    
    invalid_wait = (df['wait_time'] < 0)
    df.loc[invalid_wait, 'wait_time'] = np.nan

    df = df.replace([np.inf, -np.inf], np.nan)

    def count_table_units(table_no):
        if pd.isna(table_no):
            return 0
        
        table_str = str(table_no).strip()
        
        if table_str == "99":
            return 0
        
        parts = re.split(r'[-/]', table_str)
        parts = [p.strip() for p in parts if p.strip() != ""]
        
        return len(parts)

    df['table_units'] = df['table_no.'].apply(count_table_units)

    return df

df = load_data()

#--- Sidebar ---
st.sidebar.header("Filter")

guest_options = df['guest_type'].dropna().unique().tolist()

guest_type = st.sidebar.multiselect(
    "Guest Type",
    guest_options,
    default=guest_options
)

selected_days = st.sidebar.multiselect("Select Days", df['day'].unique(), default=df['day'].unique())
filtered_df = df[(df['guest_type'].isin(guest_type)) & (df['day'].isin(selected_days))]

wait_df = filtered_df[filtered_df['queue_start'].notna()].copy()
meal_df = filtered_df[filtered_df['meal_start'].notna()].copy()
meal_df = meal_df[meal_df['table_no.'].astype(str) != "99"]

def get_max_concurrent_occupancy(target_df):
    if target_df.empty: return pd.Series()
    
    daily_results = []
    for day in target_df['day'].unique():
        day_data = target_df[target_df['day'] == day]
        events = []
        for _, row in day_data.iterrows():
            if pd.notna(row['meal_start']) and pd.notna(row['meal_end']):
                events.append((row['meal_start'], row['table_units']))
                events.append((row['meal_end'], -row['table_units']))
        
        events.sort()
        current_occ = 0
        hourly_max = {}
        for ts, delta in events:
            current_occ += delta
            h = ts.hour
            hourly_max[h] = max(hourly_max.get(h, 0), current_occ)
        daily_results.append(pd.Series(hourly_max))
    
    return pd.concat(daily_results, axis=1).mean(axis=1)

table_usage_df = get_max_concurrent_occupancy(meal_df)
TOTAL_TABLES = 29

#--- Page Mamu ---
st.sidebar.header("Pages")
page = st.sidebar.radio(
    "Select Page",
    ["Staff Comments Analysis", "Evaluate Actions", "Recommendation"]
)

if page == "Staff Comments Analysis":

    st.title("Staff Comments Analysis")

    col1, col2, col3, col4, col5 = st.columns(5)

    col1.metric("Avg Wait Time", f"{wait_df['wait_time'].mean():.1f} min")
    col2.metric("Avg Meal Duration", f"{meal_df['meal_duration'].mean():.1f} min")

    walkaway_rate = (
        wait_df.loc[wait_df['meal_start'].isna(), 'pax'].sum()
        / wait_df['pax'].sum()
    ) * 100
    col3.metric("Walk-away Rate", f"{walkaway_rate:.1f}%")

    total_customers = filtered_df['pax'].sum()
    avg_customers_per_day = filtered_df.groupby('day')['pax'].sum().mean()
    col4.metric("Total Customers", f"{int(total_customers)}", f"Avg/Day: {avg_customers_per_day:.1f}")

    total_groups = filtered_df.groupby('day')['service_no.'].nunique().sum()
    avg_groups_per_day = filtered_df.groupby('day')['service_no.'].nunique().mean()
    col5.metric("Total Groups", f"{int(total_groups)}", f"Avg/Day: {avg_groups_per_day:.1f}")
   
    st.divider()

    colA, colB, colC = st.columns(3)
    with colA:
        st.subheader("Wait Time Distribution")
        fig, ax = plt.subplots(figsize=(4,3))
        ax.hist(wait_df['wait_time'], bins=20, weights=wait_df['pax'])
        ax.set_xlabel("Wait Time (minutes)")
        ax.set_ylabel("Number of Customers")
        st.pyplot(fig)

    with colB:
        st.subheader("Meal Duration Distribution")
        fig2, ax2 = plt.subplots(figsize=(4,3))
        ax2.hist(meal_df['meal_duration'], bins=20, weights=meal_df['pax'])
        ax2.set_xlabel("Meal Duration (minutes)")
        ax2.set_ylabel("Number of Customers")
        st.pyplot(fig2)

    with colC:
        st.subheader("Walk-away Rate by Guest Type")
        walkaway = wait_df.groupby('guest_type').apply(
            lambda x: (
                x.loc[x['meal_start'].isna(), 'pax'].sum()
                / x['pax'].sum()
                * 100
            )
        )
        fig3, ax3 = plt.subplots(figsize=(4,3))
        ax3.bar(walkaway.index, walkaway.values)
        ax3.set_xlabel("Guest Type")
        ax3.set_ylabel("Walk-away Rate (%)")
        st.pyplot(fig3)

    st.divider()

    colA2, colB2 = st.columns(2)
    with colA2:
        st.subheader("Customers per Day (pax)")
        daily_customers = filtered_df.groupby('day')['pax'].sum()
        fig4, ax4 = plt.subplots(figsize=(4,3))
        ax4.bar(daily_customers.index, daily_customers.values)
        ax4.set_xlabel("Day (Dataset Sheet)")
        ax4.set_ylabel("Number of Customers")
        st.pyplot(fig4)

    with colB2:
        st.subheader("Groups per Day")
        daily_groups = filtered_df.groupby('day')['service_no.'].nunique()
        fig5, ax5 = plt.subplots(figsize=(4,3))
        ax5.bar(daily_groups.index, daily_groups.values)
        ax5.set_xlabel("Day (Dataset Sheet)")
        ax5.set_ylabel("Number of Groups")
        st.pyplot(fig5)

    st.divider()

    colA3, colB3, colC3 = st.columns(3)
    plot_df = meal_df.copy()
    with colA3:
        st.subheader("Meal Duration by Guest Type")
        fig6, ax6 = plt.subplots(figsize=(4,3))
        plot_df.boxplot(column='meal_duration', by='guest_type', ax=ax6)
        ax6.set_xlabel("Guest Type")
        ax6.set_ylabel("Meal Duration (minutes)")
        plt.suptitle("")
        st.pyplot(fig6)

    with colB3:
        st.subheader("Average Meal Duration by Guest Type")
        avg_meal = plot_df.groupby('guest_type')['meal_duration'].mean()
        fig7, ax7 = plt.subplots(figsize=(4,3))
        ax7.bar(avg_meal.index, avg_meal.values)
        ax7.set_xlabel("Guest Type")
        ax7.set_ylabel("Avg Duration (minutes)")
        st.pyplot(fig7)

    with colC3:
        st.subheader("Table Usage vs Capacity (by Hour)")
        hourly_usage = table_usage_df.sort_index()
        fig, ax = plt.subplots(figsize=(4,3))
        ax.plot(hourly_usage.index, hourly_usage.values, marker='o', label='Tables in Use')
        ax.axhline(TOTAL_TABLES, color='red', linestyle='--', label='Total Capacity')

        labels = [f"{int(h):02d}:00" for h in hourly_usage.index]
        ax.set_xticks(hourly_usage.index)
        ax.set_xticklabels(labels, rotation=45)

        ax.set_xlabel("Hour of Day")
        ax.set_ylabel("Table Units")
        ax.set_ylim(0, 35)
        ax.legend()

        st.pyplot(fig)

    st.divider()
    
elif page == "Evaluate Actions":

    st.title("Evaluate Business Actions")

    colA, colB = st.columns(2)
    with colA:
        st.subheader("Table Turnover vs Meal Duration")

        safe_df = meal_df.copy()
        safe_df = safe_df[safe_df['meal_duration'] > 0]
        safe_df['turnover'] = 60 / safe_df['meal_duration']

        fig, ax = plt.subplots(figsize=(4,3))
        ax.scatter(safe_df['meal_duration'], safe_df['turnover'], alpha=0.5)
        ax.axvline(90, linestyle='--', label='90 min')
        ax.legend()
        ax.set_xlabel("Meal Duration (minutes)")
        ax.set_ylabel("Turnover (per 1 hour)")

        st.pyplot(fig)

    with colB:
        st.subheader("Customer Stay Duration")

        short = meal_df.loc[meal_df['meal_duration'] <= 90, 'pax'].sum()
        long = meal_df.loc[meal_df['meal_duration'] > 90, 'pax'].sum()

        total = short + long
        short_pct = short / total * 100
        long_pct = long / total * 100

        fig2, ax2 = plt.subplots(figsize=(4,3))
        ax2.bar(["≤ 90 min", "> 90 min"], [short_pct, long_pct])
    
        ax2.set_ylabel("Percentage (%)")
        st.pyplot(fig2)

    st.divider()

    colA2, colB2 = st.columns(2)
    with colA2:
        st.subheader("Walk-away vs Served")
        queue_df = wait_df.copy()
        served = queue_df.loc[queue_df['meal_start'].notna(), 'pax'].sum()
        walkaway = queue_df.loc[queue_df['meal_start'].isna(), 'pax'].sum()
        fig2, ax2 = plt.subplots(figsize=(4,3))
        ax2.bar(["Served", "Walk-away"], [served, walkaway])
        ax2.set_ylabel("Number of Customers")
        st.pyplot(fig2)

    with colB2:
        st.subheader("Demand Stability")
        daily_customers = filtered_df.groupby('day')['pax'].sum()
        fig3, ax3 = plt.subplots(figsize=(4,3))
        ax3.plot(daily_customers.index, daily_customers.values, marker='o')
        ax3.set_xlabel("Day")
        ax3.set_ylabel("Number of Customers")
        ax3.set_ylim(bottom=0)
        ax3.axhline(daily_customers.mean(), linestyle='--', label="Avg Customers per Day")
        ax3.legend()
        st.pyplot(fig3)

    st.divider()

    colA3, colB3 = st.columns(2)
    with colA3:
        st.subheader("Wait Time by Guest Type")

        wait_by_type = wait_df.groupby('guest_type')['wait_time'].mean()

        fig3, ax3 = plt.subplots(figsize=(4,3))
        ax3.bar(wait_by_type.index, wait_by_type.values)

        ax3.set_ylabel("Avg Wait Time (min)")
        st.pyplot(fig3)

    with colB3:
        st.subheader("Walk-away Rate by Guest Type")

        walkaway_by_type = wait_df.groupby('guest_type').apply(
            lambda x: (
                x.loc[x['meal_start'].isna(), 'pax'].sum()
                / x['pax'].sum()
                * 100
            )
        )

        fig4, ax4 = plt.subplots(figsize=(4,3))
        ax4.bar(walkaway_by_type.index, walkaway_by_type.values)

        ax4.set_ylabel("Walk-away (%)")
        st.pyplot(fig4)

    st.divider()

elif page == "Recommendation":

    st.title("Recommendation Action")

    queue_df = wait_df.copy()
    meal_hour_df = meal_df.copy()

    queue_df['queue_hour'] = queue_df['queue_start'].dt.hour.astype(int)
    meal_hour_df['meal_hour'] = meal_hour_df['meal_start'].dt.hour.astype(int)

    queue_df = queue_df[(queue_df['queue_hour'] >= 6) & (queue_df['queue_hour'] <= 12)]
    meal_hour_df = meal_hour_df[(meal_hour_df['meal_hour'] >= 6) & (meal_hour_df['meal_hour'] <= 12)]

    queue_hourly = queue_df.groupby('queue_hour')['pax'].sum()
    meal_hourly = meal_hour_df.groupby('meal_hour')['pax'].sum()

    hours = sorted(set(queue_hourly.index).union(set(meal_hourly.index)))

    queue_vals = [queue_hourly.get(h, 0) for h in hours]
    meal_vals = [meal_hourly.get(h, 0) for h in hours]

    colA, colB = st.columns(2)
    with colA:
        st.subheader("Demand vs Table Usage by Hour")

        fig, ax = plt.subplots(figsize=(6,3))

        ax.plot(hours, queue_vals, marker='o', label='Queue')
        ax.plot(hours, meal_vals, marker='o', label='Tables in Use')

        labels = [f"{int(h):02d}:00" for h in hours]
        ax.set_xticks(hours)
        ax.set_xticklabels(labels, rotation=45)

        ax.set_xlabel("Hour of Day")
        ax.set_ylabel("Number of Customers")

        peak_hour = hours[queue_vals.index(max(queue_vals))]
        ax.axvline(peak_hour, linestyle='--', label='Peak Hour')

        ax.legend()

        st.pyplot(fig)

    with colB:
        st.subheader("Meal Duration During Peak vs Non-Peak")

        temp_df = meal_df.copy()
        temp_df['hour'] = temp_df['meal_start'].dt.hour
        peak_hour = queue_hourly.idxmax()

        temp_df = temp_df[temp_df['meal_duration'] > 0]

        temp_df['period'] = "Non-Peak"

        temp_df.loc[
            (temp_df['hour'] >= peak_hour - 1) & 
            (temp_df['hour'] <= peak_hour + 1),
            'period'
        ] = "Peak"

        avg_duration = temp_df.groupby('period')['meal_duration'].mean()

        fig, ax = plt.subplots(figsize=(6,3))
        ax.bar(avg_duration.index, avg_duration.values)

        ax.set_ylabel("Avg Meal Duration (minutes)")

        st.pyplot(fig)

    st.divider()

    colA2, colB2 = st.columns(2)
    with colA2:
        st.subheader("Demand vs Table Capacity")

        arrival_hourly = queue_df.groupby(queue_df['queue_start'].dt.hour)['service_no.'].nunique().sort_index()
        hourly_usage = table_usage_df.sort_index()

        all_hours = sorted(list(set(arrival_hourly.index) | set(hourly_usage.index)))
        arrival_values = [arrival_hourly.get(h, 0) for h in all_hours]
        usage_values = [hourly_usage.get(h, 0) for h in all_hours]

        fig, ax = plt.subplots(figsize=(6,3))

        ax.plot(all_hours, arrival_values, marker='o', label='Queue (Groups)', color='tab:blue')
        ax.plot(all_hours, usage_values, marker='o', label='Table in Use', color='tab:orange')
        ax.axhline(TOTAL_TABLES, color='red', linestyle='--', label=f'Total Capacity')

        labels = [f"{int(h):02d}:00" for h in all_hours]
        ax.set_xticks(all_hours)
        ax.set_xticklabels(labels, rotation=45)

        ax.set_xlabel("Hour of Day")
        ax.set_ylabel("Volume (Units/Groups)")
        ax.legend()

        st.pyplot(fig)

    st.divider()