"""ParkSmart AI — Streamlit Full-Stack Driver & Admin Interface."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from modules.agent import WEIGHT_PRESETS, AgentResult, ParkingAgent
from modules.config import DEFAULT_CONFIG_PATH
from modules.recommendation import VALID_VEHICLE_TYPES, ScoredLot

st.set_page_config(
    page_title="ParkSmart AI | Intelligent Parking Agent",
    page_icon="🚗",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .hero-card {
        padding: 1.2rem 1.4rem;
        border-radius: 12px;
        border: 1px solid rgba(49, 51, 63, 0.2);
        background: linear-gradient(135deg, rgba(31, 119, 180, 0.08), rgba(46, 204, 113, 0.06));
        margin-bottom: 1rem;
    }
    .demand-pill {
        display: inline-block;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .demand-low { background-color: #d4edda; color: #155724; }
    .demand-medium { background-color: #fff3cd; color: #856404; }
    .demand-high { background-color: #f8d7da; color: #721c24; }
    .explain-box {
        padding: 0.65rem 0.9rem;
        border-radius: 8px;
        background-color: rgba(128, 128, 128, 0.08);
        font-family: monospace;
        font-size: 0.88rem;
        margin-top: 0.5rem;
    }
</style>
"""


@st.cache_resource
def get_agent() -> ParkingAgent:
    """Create and cache a single ParkingAgent instance for the Streamlit session."""
    return ParkingAgent.from_config(DEFAULT_CONFIG_PATH)


def _demand_badge(level: str) -> str:
    css_cls = {
        "Low": "demand-low",
        "Medium": "demand-medium",
        "High": "demand-high",
    }.get(level, "demand-medium")
    return f'<span class="demand-pill {css_cls}">{level} Demand</span>'


def _normalize_custom_weights(raw: dict[str, float]) -> dict[str, float]:
    total = sum(raw.values())
    if total <= 0:
        return dict(WEIGHT_PRESETS["Balanced"])
    return {k: round(v / total, 4) for k, v in raw.items()}


def _build_score_breakdown_chart(ranked: list[ScoredLot]) -> go.Figure:
    rows = []
    for item in ranked:
        b = item.breakdown
        rows.append(
            {
                "Lot": f"#{item.rank} {item.lot.name}",
                "Distance": b.distance,
                "Price": b.price,
                "Availability": b.availability,
                "Vehicle Match": b.vehicle_match,
                "Demand Safety": b.demand_risk,
            }
        )
    df = pd.DataFrame(rows)
    fig = px.bar(
        df,
        y="Lot",
        x=["Distance", "Price", "Availability", "Vehicle Match", "Demand Safety"],
        orientation="h",
        title="Utility Score Breakdown (Explainable Ranking)",
        labels={"value": "Weighted Contribution", "variable": "Criterion"},
    )
    fig.update_layout(
        barmode="stack",
        yaxis={"categoryorder": "total ascending"},
        height=max(260, 65 * len(ranked)),
        margin={"l": 10, "r": 10, "t": 40, "b": 10},
    )
    return fig


def _build_map_figure(ranked: list[ScoredLot]) -> go.Figure:
    rows = [
        {
            "Rank": f"#{item.rank}",
            "Name": item.lot.name,
            "Area": item.lot.area,
            "lat": item.lot.latitude,
            "lon": item.lot.longitude,
            "Score": item.score,
            "Demand": item.demand.level,
            "Free Slots": item.lot.available_slots,
            "Price/hr": f"₹{item.lot.price_per_hour:.0f}",
        }
        for item in ranked
    ]
    df = pd.DataFrame(rows)
    fig = px.scatter_map(
        df,
        lat="lat",
        lon="lon",
        size="Score",
        color="Demand",
        color_discrete_map={"Low": "#2ecc71", "Medium": "#f39c12", "High": "#e74c3c"},
        hover_name="Name",
        hover_data=["Rank", "Area", "Score", "Free Slots", "Price/hr"],
        zoom=13,
        height=380,
        title="Candidate Parking Lots Map",
    )
    fig.update_layout(map_style="open-street-map", margin={"l": 0, "r": 0, "t": 35, "b": 0})
    return fig


def _render_driver_view(agent: ParkingAgent) -> None:
    st.sidebar.header("🎯 Driver Preferences")

    areas = ["All Areas", *agent.availability.get_areas()]
    selected_area = st.sidebar.selectbox("Destination Area", areas, index=0)
    vehicle_type = st.sidebar.selectbox(
        "Vehicle Type", sorted(VALID_VEHICLE_TYPES), index=sorted(VALID_VEHICLE_TYPES).index("car")
    )

    preset_names = [*WEIGHT_PRESETS.keys(), "Custom"]
    preset = st.sidebar.selectbox("Preference Preset", preset_names, index=0)

    if preset != "Custom":
        active_weights = dict(WEIGHT_PRESETS[preset])
    else:
        st.sidebar.caption("Adjust priority weights (auto-normalized to 1.0):")
        w_d = st.sidebar.slider("Distance weight", 0.0, 1.0, 0.30, 0.05)
        w_p = st.sidebar.slider("Price weight", 0.0, 1.0, 0.25, 0.05)
        w_a = st.sidebar.slider("Availability weight", 0.0, 1.0, 0.20, 0.05)
        w_v = st.sidebar.slider("Vehicle match weight", 0.0, 1.0, 0.15, 0.05)
        w_h = st.sidebar.slider("Demand safety weight", 0.0, 1.0, 0.10, 0.05)
        raw_weights = {
            "distance": w_d,
            "price": w_p,
            "availability": w_a,
            "vehicle_match": w_v,
            "demand_risk": w_h,
        }
        active_weights = _normalize_custom_weights(raw_weights)
        # Ensure exact sum == 1.0 after rounding
        diff = round(1.0 - sum(active_weights.values()), 4)
        active_weights["distance"] = round(active_weights["distance"] + diff, 4)

    max_dist = st.sidebar.slider(
        "Max Distance (meters)",
        min_value=100,
        max_value=2000,
        value=int(agent.config.constraints.max_distance_m),
        step=50,
    )
    max_price = st.sidebar.slider(
        "Max Price (₹/hour)",
        min_value=10,
        max_value=250,
        value=int(agent.config.constraints.max_price_per_hour),
        step=5,
    )

    use_custom_time = st.sidebar.checkbox("Simulate Time of Day", value=False)
    target_time: datetime | None = None
    if use_custom_time:
        sim_hour = st.sidebar.slider("Simulated Hour (0-23)", 0, 23, 18)
        sim_day = st.sidebar.selectbox(
            "Day Type", ["Weekday (Wednesday)", "Weekend (Saturday)"], index=0
        )
        base_day = 2 if sim_day.startswith("Weekday") else 5
        # Pick deterministic date matching weekday/weekend
        target_time = datetime(2026, 6, 3 if base_day == 2 else 6, sim_hour, 0)

    if "active_lot_id" not in st.session_state:
        st.session_state["active_lot_id"] = None
    if "last_rec_id" not in st.session_state:
        st.session_state["last_rec_id"] = None

    # Only persist when user clicks Recommend or on initial load for current filter signature
    filter_sig = (
        selected_area,
        vehicle_type,
        tuple(sorted(active_weights.items())),
        max_dist,
        max_price,
    )
    should_persist = st.session_state.get("last_filter_sig") != filter_sig

    result: AgentResult = agent.recommend(
        vehicle_type=vehicle_type,
        area=selected_area,
        max_distance=float(max_dist),
        max_price=float(max_price),
        weights=active_weights,
        active_lot_id=st.session_state["active_lot_id"],
        persist=should_persist,
        target_time=target_time,
    )
    if should_persist and result.rec_id is not None:
        st.session_state["last_filter_sig"] = filter_sig
        st.session_state["last_rec_id"] = result.rec_id

    if result.replan_notice:
        st.warning(f"🔄 **Real-Time Re-Plan:** {result.replan_notice}")
        if result.best is not None:
            st.session_state["active_lot_id"] = result.best.lot.lot_id

    if result.best is None:
        st.error(
            "No parking lots currently match your constraints (all matching lots may be full, "
            "closed, or beyond your distance/price ceiling). Try relaxing the filters or updating "
            "lot availability in the Admin Dashboard."
        )
        return

    best = result.best
    st.session_state["active_lot_id"] = best.lot.lot_id

    # Hero card for top recommendation
    probs = best.demand.probabilities
    prob_text = f"Low {probs['Low']*100:.0f}% · Med {probs['Medium']*100:.0f}% · High {probs['High']*100:.0f}%"
    st.markdown(
        f"""
        <div class="hero-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap;">
                <div>
                    <h3 style="margin:0;">🏆 Recommended: {best.lot.name}</h3>
                    <p style="margin:0.2rem 0 0 0; opacity:0.85;">📍 {best.lot.area} &nbsp;|&nbsp;
                    🚶 {best.lot.distance_m:.0f} m &nbsp;|&nbsp;
                    💰 ₹{best.lot.price_per_hour:.0f}/hr &nbsp;|&nbsp;
                    🅿️ {best.lot.available_slots}/{best.lot.total_slots} total free
                    ({best.available_for_vehicle} for {vehicle_type.upper()})</p>
                </div>
                <div style="text-align:right;">
                    <div style="font-size:1.7rem; font-weight:700;">Score {best.score:.2f}</div>
                    {_demand_badge(best.demand.level)}
                    <div style="font-size:0.78rem; opacity:0.75; margin-top:0.2rem;">{prob_text}</div>
                </div>
            </div>
            <div class="explain-box">
                <strong>Why {best.lot.name}?</strong> {best.breakdown.explanation_line(best.score)}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    act_col1, act_col2, act_col3 = st.columns([1.2, 1.5, 2.3])
    with act_col1:
        if st.button("🅿️ Park Here (Occupy 1 Slot)", type="primary", width="stretch"):
            try:
                agent.availability.occupy_slot(best.lot.lot_id, vehicle_type, count=1)
                st.toast(f"Reserved 1 {vehicle_type} slot at {best.lot.name}!")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    with act_col2:
        if st.button(
            f"⚡ Simulate {best.lot.name} Becoming Full",
            width="stretch",
            help="Demonstrates automatic fallback promotion when your top lot fills up.",
        ):
            agent.availability.update_occupancy(best.lot.lot_id, best.lot.total_slots)
            st.toast(f"{best.lot.name} marked full — agent re-planning!")
            st.rerun()
    with act_col3:
        if st.button("🔄 Refresh / Re-Run Agent Cycle", width="stretch"):
            agent.invalidate_cache()
            st.rerun()

    # Ranked table & breakdown chart
    left_col, right_col = st.columns([1.15, 1.0])
    with left_col:
        st.subheader("📋 Ranked Recommendations & Fallbacks")
        table_rows = [
            {
                "Rank": item.rank,
                "Lot": item.lot.name,
                "Area": item.lot.area,
                "Score": item.score,
                "Distance (m)": int(item.lot.distance_m),
                "Price (₹/hr)": int(item.lot.price_per_hour),
                "Free / Total": f"{item.lot.available_slots}/{item.lot.total_slots}",
                f"{vehicle_type.upper()} Free": item.available_for_vehicle,
                "Demand": item.demand.level,
            }
            for item in result.ranked
        ]
        st.dataframe(pd.DataFrame(table_rows), hide_index=True, width="stretch")

        if result.alternatives:
            with st.expander("🔍 Alternative Explanations", expanded=False):
                for alt in result.alternatives:
                    st.markdown(
                        f"**#{alt.rank} {alt.lot.name}** ({alt.demand.level} demand): "
                        f"`{alt.breakdown.explanation_line(alt.score)}`"
                    )

    with right_col:
        st.plotly_chart(_build_score_breakdown_chart(result.ranked), width="stretch")

    # Interactive map
    st.plotly_chart(_build_map_figure(result.ranked), width="stretch")

    # User Feedback section (Agent Step 5)
    with st.expander("💬 Rate Recommendation & Provide Feedback", expanded=False):
        rec_id_for_fb = st.session_state.get("last_rec_id") or result.rec_id
        if rec_id_for_fb is None:
            st.info("Generate a recommendation first to submit feedback.")
        else:
            with st.form("feedback_form", clear_on_submit=True):
                fb_col1, fb_col2 = st.columns(2)
                with fb_col1:
                    rating = st.slider("Satisfaction Rating (1 = Poor, 5 = Excellent)", 1, 5, 5)
                with fb_col2:
                    accepted = st.radio(
                        "Did you accept this recommendation?",
                        options=["Yes, parked here", "No, chose another option"],
                        horizontal=True,
                    )
                comment = st.text_input("Optional comments (e.g., signage, queue, pricing)")
                submitted = st.form_submit_button("Submit Feedback")
                if submitted:
                    agent.submit_feedback(
                        rec_id=int(rec_id_for_fb),
                        rating=int(rating),
                        accepted=accepted.startswith("Yes"),
                        comment=comment,
                    )
                    st.success(
                        "Thank you! Feedback recorded in SQLite and agent preference weights refreshed."
                    )


def _render_analytics_view(agent: ParkingAgent) -> None:
    st.subheader("📈 Historical Occupancy & Demand Model Evaluation")

    history_path: Path = agent.config.data.history_csv_path
    if history_path.exists():
        hist_df = pd.read_csv(history_path)
        lots = agent.availability.get_all_lots()
        lot_names = {lot.lot_id: lot.name for lot in lots}
        hist_df["lot_name"] = hist_df["lot_id"].map(lot_names).fillna(hist_df["lot_id"].astype(str))

        filter_lot = st.selectbox(
            "Filter Analytics by Parking Lot",
            ["All Lots", *sorted(hist_df["lot_name"].unique().tolist())],
        )
        filtered = (
            hist_df if filter_lot == "All Lots" else hist_df[hist_df["lot_name"] == filter_lot]
        )

        # Hourly vs Day-of-week heatmap
        day_labels = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu", 4: "Fri", 5: "Sat", 6: "Sun"}
        heat_df = (
            filtered.groupby(["day_of_week", "hour"], as_index=False)["occupancy_rate"]
            .mean()
            .assign(day=lambda d: d["day_of_week"].map(day_labels))
        )
        pivot = heat_df.pivot(index="day", columns="hour", values="occupancy_rate").reindex(
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        )
        fig_heat = px.imshow(
            pivot,
            color_continuous_scale="YlOrRd",
            aspect="auto",
            labels={"x": "Hour of Day", "y": "Day of Week", "color": "Avg Occupancy"},
            title=f"Average Occupancy Heatmap ({filter_lot})",
        )
        st.plotly_chart(fig_heat, width="stretch")

        # Recent 7-day trend
        filtered["timestamp_dt"] = pd.to_datetime(filtered["timestamp"])
        latest_ts = filtered["timestamp_dt"].max()
        recent_7d = filtered[filtered["timestamp_dt"] >= latest_ts - pd.Timedelta(days=7)]
        daily_trend = recent_7d.groupby(["timestamp_dt", "lot_name"], as_index=False)[
            "occupancy_rate"
        ].mean()
        if filter_lot == "All Lots":
            daily_trend = recent_7d.groupby("timestamp_dt", as_index=False)["occupancy_rate"].mean()
            fig_line = px.line(
                daily_trend,
                x="timestamp_dt",
                y="occupancy_rate",
                title="Last 7 Days System-Wide Occupancy Trend",
                labels={"timestamp_dt": "Timestamp", "occupancy_rate": "Occupancy Rate"},
            )
        else:
            fig_line = px.line(
                daily_trend,
                x="timestamp_dt",
                y="occupancy_rate",
                title=f"Last 7 Days Occupancy Trend — {filter_lot}",
                labels={"timestamp_dt": "Timestamp", "occupancy_rate": "Occupancy Rate"},
            )
        st.plotly_chart(fig_line, width="stretch")
    else:
        st.info(
            "Historical dataset CSV not found. Run `python data/generate_data.py` to generate it."
        )

    st.divider()
    st.subheader("🤖 Random Forest Demand Model Metrics")
    meta = agent.predictor.metadata
    if meta:
        metrics = meta.get("metrics", {})
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Test Accuracy", f"{metrics.get('accuracy', 0)*100:.2f}%")
        m2.metric("Macro F1-Score", f"{metrics.get('macro_f1', 0):.4f}")
        m3.metric("Baseline Accuracy", f"{metrics.get('baseline_accuracy', 0)*100:.2f}%")
        m4.metric("Train / Test Rows", f"{meta.get('train_rows', 0)} / {meta.get('test_rows', 0)}")

        c1, c2 = st.columns(2)
        with c1:
            cm = meta.get("confusion_matrix", [])
            labels = meta.get("labels", ["Low", "Medium", "High"])
            if cm:
                fig_cm = px.imshow(
                    cm,
                    x=labels,
                    y=labels,
                    text_auto=True,
                    color_continuous_scale="Blues",
                    labels={"x": "Predicted", "y": "Actual", "color": "Count"},
                    title="Holdout Test Confusion Matrix",
                )
                st.plotly_chart(fig_cm, width="stretch")
        with c2:
            top_feats = meta.get("top_features", [])
            if top_feats:
                feat_df = pd.DataFrame(top_feats)
                fig_feat = px.bar(
                    feat_df,
                    x="importance",
                    y="feature",
                    orientation="h",
                    title="Top Feature Importances",
                )
                fig_feat.update_layout(yaxis={"categoryorder": "total ascending"})
                st.plotly_chart(fig_feat, width="stretch")
    else:
        st.warning(
            "Model metadata not found (`models/demand_model_meta.json`). "
            "Run `python scripts/train_model.py` to train and evaluate the Random Forest model."
        )


def _render_admin_view(agent: ParkingAgent) -> None:
    st.subheader("🛠️ Parking Lot Management & Live Operations")

    lots = agent.availability.get_all_lots()
    total_cap = sum(lot.total_slots for lot in lots)
    total_occ = sum(lot.occupied_slots for lot in lots)
    open_count = sum(1 for lot in lots if lot.is_open)
    hist_df = agent.db.get_recommendation_history(limit=500)

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Total Lots", len(lots))
    k2.metric("Open Lots", f"{open_count}/{len(lots)}")
    k3.metric("Available Slots", f"{total_cap - total_occ}/{total_cap}")
    occ_pct = (total_occ / total_cap * 100.0) if total_cap else 0.0
    k4.metric("System Occupancy", f"{occ_pct:.1f}%")
    if not hist_df.empty and hist_df["accepted"].notna().any():
        acc_rate = float(hist_df["accepted"].dropna().mean() * 100.0)
        k5.metric("Acceptance Rate", f"{acc_rate:.1f}%")
    else:
        k5.metric("Logged Recs", len(hist_df))

    st.markdown("#### Live Slot & Status Control")
    lot_map = {f"{lot.lot_id}: {lot.name} ({lot.area})": lot for lot in lots}
    if lot_map:
        chosen_label = st.selectbox("Select Parking Lot to Update", list(lot_map.keys()))
        chosen = lot_map[chosen_label]

        u_col1, u_col2, u_col3 = st.columns([2, 1, 1])
        with u_col1:
            new_occ = st.slider(
                "Occupied Slots",
                min_value=0,
                max_value=chosen.total_slots,
                value=chosen.occupied_slots,
                key=f"occ_slider_{chosen.lot_id}",
            )
        with u_col2:
            new_open = st.checkbox("Lot Open", value=chosen.is_open, key=f"open_{chosen.lot_id}")
        with u_col3:
            new_price = st.number_input(
                "Price (₹/hr)",
                min_value=0.0,
                max_value=500.0,
                value=float(chosen.price_per_hour),
                step=5.0,
                key=f"price_{chosen.lot_id}",
            )

        b1, b2, _ = st.columns([1, 1, 2])
        with b1:
            if st.button("💾 Apply Updates", type="primary"):
                agent.availability.edit_lot(
                    chosen.lot_id,
                    occupied_slots=int(new_occ),
                    is_open=bool(new_open),
                    price_per_hour=float(new_price),
                )
                st.success(f"Updated {chosen.name} and triggered agent re-planning.")
                st.rerun()
        with b2:
            if st.button("🗑️ Delete Lot"):
                agent.availability.remove_lot(chosen.lot_id)
                st.warning(f"Deleted {chosen.name}.")
                st.rerun()

        vslots = agent.availability.get_vehicle_slots(chosen.lot_id)
        if vslots:
            vdf = pd.DataFrame(
                [
                    {
                        "Vehicle Type": v.vehicle_type.upper(),
                        "Total Slots": v.total_slots,
                        "Occupied": v.occupied_slots,
                        "Available": v.available_slots,
                    }
                    for v in vslots
                ]
            )
            st.caption("Per-Vehicle Slot Breakdown")
            st.dataframe(vdf, hide_index=True, width="stretch")

    st.divider()
    st.markdown("#### All Lots Overview")
    overview_df = pd.DataFrame(
        [
            {
                "ID": lot.lot_id,
                "Name": lot.name,
                "Area": lot.area,
                "Open": lot.is_open,
                "Total": lot.total_slots,
                "Occupied": lot.occupied_slots,
                "Available": lot.available_slots,
                "Occ %": round(lot.occupancy_rate * 100, 1),
                "Price/hr": lot.price_per_hour,
                "Distance (m)": lot.distance_m,
                "Vehicles": ",".join(lot.vehicle_types),
                "Dedicated": ",".join(lot.dedicated_bays),
            }
            for lot in lots
        ]
    )
    st.dataframe(overview_df, hide_index=True, width="stretch")

    with (
        st.expander("➕ Add New Parking Lot", expanded=False),
        st.form("add_lot_form", clear_on_submit=True),
    ):
        c1, c2 = st.columns(2)
        with c1:
            name = st.text_input("Lot Name", placeholder="e.g., Central Metro Annex")
            area = st.text_input("Area", value="City Center Mall")
            total_slots = st.number_input("Total Slots", min_value=5, max_value=1000, value=80)
            occupied_slots = st.number_input(
                "Initially Occupied Slots", min_value=0, max_value=1000, value=20
            )
        with c2:
            price_per_hour = st.number_input(
                "Price per Hour (₹)", min_value=0.0, max_value=500.0, value=35.0, step=5.0
            )
            distance_m = st.number_input(
                "Distance from Destination (m)", min_value=10.0, max_value=5000.0, value=200.0
            )
            lat = st.number_input("Latitude", value=12.9720, format="%.4f")
            lon = st.number_input("Longitude", value=77.5950, format="%.4f")
        vtypes = st.multiselect(
            "Supported Vehicle Types",
            options=sorted(VALID_VEHICLE_TYPES),
            default=["car", "bike"],
        )
        dbays = st.multiselect(
            "Dedicated Bays",
            options=sorted(VALID_VEHICLE_TYPES),
            default=["car"],
        )
        add_btn = st.form_submit_button("Create Parking Lot")
        if add_btn:
            if not name.strip():
                st.error("Lot Name is required.")
            elif occupied_slots > total_slots:
                st.error("Occupied slots cannot exceed total slots.")
            elif not vtypes:
                st.error("Select at least one supported vehicle type.")
            else:
                try:
                    agent.availability.add_lot(
                        name=name,
                        area=area,
                        latitude=float(lat),
                        longitude=float(lon),
                        total_slots=int(total_slots),
                        occupied_slots=int(occupied_slots),
                        price_per_hour=float(price_per_hour),
                        distance_m=float(distance_m),
                        vehicle_types=vtypes,
                        dedicated_bays=dbays,
                    )
                    st.success(f"Added parking lot '{name}'.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Could not add lot: {exc}")


def _render_history_view(agent: ParkingAgent) -> None:
    st.subheader("📜 Recommendation History & User Feedback")
    hist_df = agent.db.get_recommendation_history(limit=200)
    if hist_df.empty:
        st.info("No recommendations have been logged yet.")
        return

    fb_ratings = hist_df["rating"].dropna()
    fb_acc = hist_df["accepted"].dropna()
    c1, c2, c3 = st.columns(3)
    c1.metric("Total Recommendations", len(hist_df))
    c2.metric(
        "Average User Rating",
        f"{fb_ratings.mean():.2f} / 5" if not fb_ratings.empty else "No ratings yet",
    )
    c3.metric(
        "Acceptance Rate",
        f"{fb_acc.mean()*100:.1f}%" if not fb_acc.empty else "No responses yet",
    )

    st.dataframe(hist_df, hide_index=True, width="stretch")
    csv_bytes = hist_df.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="⬇️ Export History & Feedback CSV",
        data=csv_bytes,
        file_name="parksmart_history_feedback.csv",
        mime="text/csv",
    )


def main() -> None:
    """Streamlit application entry point."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    agent = get_agent()

    st.title("🚗 ParkSmart AI")
    st.caption(
        "Utility-Based Intelligent Parking Agent · Demand Forecasting (Random Forest) · "
        "Event-Driven Re-Planning"
    )

    if agent.predictor.using_fallback:
        st.warning(
            "⚠️ Trained demand model (`models/demand_model.pkl`) not found. "
            "Running in **fail-safe rule-based demand mode**. "
            "Run `python scripts/train_model.py` to enable Random Forest forecasts."
        )

    tab_driver, tab_analytics, tab_admin, tab_history = st.tabs(
        [
            "🧭 Find Parking (Agent)",
            "📊 Demand Analytics",
            "🛠️ Admin Dashboard",
            "📜 History & Feedback",
        ]
    )

    with tab_driver:
        _render_driver_view(agent)
    with tab_analytics:
        _render_analytics_view(agent)
    with tab_admin:
        _render_admin_view(agent)
    with tab_history:
        _render_history_view(agent)


if __name__ == "__main__":
    main()
