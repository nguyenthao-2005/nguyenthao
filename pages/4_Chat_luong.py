import streamlit as st
import plotly.graph_objects as go
from db.database import query_df
from services import quality as Q

from ui import require_role, show_error  # noqa: F401

st.set_page_config(page_title="Chất lượng", layout="wide")
require_role("Nhân viên QC")
st.title("M5 Quản lý chất lượng")

# TODO Buổi 4: xây dựng trang theo thiết kế giao diện (Bước 5, mục 5):
# 1. Form ghi kết quả kiểm tra: lệnh, trạm, số mẫu, số đạt, mã lỗi (lọc theo trạm), số lỗi -> Q.record_inspection
# 2. Biểu đồ Pareto: cột số lỗi + đường tỷ lệ tích lũy (Q.pareto_defects)
# 3. Bảng Q.defect_rate_by_station và cảnh báo đỏ từ Q.quality_alerts
# Gọi hàm nghiệp vụ qua show_error(...) để lỗi quy tắc hiện thành thông báo.

# 1. Form ghi kết quả kiểm tra
st.subheader("1. Ghi nhận kết quả kiểm tra chất lượng (QC)")

ds_lsx = query_df(
    "SELECT ma_lsx FROM lenh_san_xuat WHERE trang_thai IN ('Đã phát lệnh', 'Đang sản xuất', 'Hoàn thành') ORDER BY ma_lsx"
)["ma_lsx"].tolist()
ds_tram = query_df("SELECT ma_tram, ten_tram FROM tram ORDER BY ma_tram")
tram_map = {f"{r.ma_tram} - {r.ten_tram}": r.ma_tram for r in ds_tram.itertuples()}

if not ds_lsx or not tram_map:
    st.info("Chưa có lệnh sản xuất hoặc trạm sản xuất để ghi nhận kiểm tra.")
else:
    c1, c2 = st.columns(2)
    with c1:
        ma_lsx = st.selectbox("Lệnh sản xuất", ds_lsx)
        chon_tram = st.selectbox("Trạm kiểm tra", list(tram_map.keys()))
        ma_tram = tram_map[chon_tram]

        # Lọc mã lỗi theo trạm đang chọn từ bảng ma_loi
        cols_loi = [r["name"] for r in query_df("PRAGMA table_info(ma_loi)").to_dict("records")]
        col_ten_loi = next((c for c in cols_loi if "ten" in c or "mo_ta" in c), "ma_loi")
        if "ma_tram" in cols_loi:
            df_loi = query_df(
                f"SELECT ma_loi, {col_ten_loi} AS ten_loi FROM ma_loi WHERE ma_tram = ? OR ma_tram IS NULL ORDER BY ma_loi",
                (ma_tram,),
            )
        else:
            df_loi = query_df(f"SELECT ma_loi, {col_ten_loi} AS ten_loi FROM ma_loi ORDER BY ma_loi")

        loi_options = {"(Không có lỗi)": None}
        for r in df_loi.itertuples():
            loi_options[f"{r.ma_loi} - {r.ten_loi}"] = r.ma_loi

    with c2:
        so_mau = st.number_input("Số mẫu kiểm tra", min_value=1, value=20, step=1)
        so_dat = st.number_input("Số mẫu đạt", min_value=0, max_value=int(so_mau), value=int(so_mau), step=1)
        so_loi = st.number_input("Số mẫu lỗi", min_value=0, max_value=int(so_mau), value=0, step=1)
        chon_loi = st.selectbox("Mã lỗi (nếu có lỗi)", list(loi_options.keys()))

    if st.button("Lưu kết quả kiểm tra"):
        ma_loi = loi_options[chon_loi]
        res = show_error(
            Q.record_inspection,
            ma_lsx=ma_lsx,
            ma_tram=ma_tram,
            so_mau=int(so_mau),
            so_dat=int(so_dat),
            ma_loi=ma_loi,
            so_luong_loi=int(so_loi),
        )
        if res is not None:
            st.success("Đã ghi nhận phiếu kiểm tra chất lượng.")
            st.rerun()
# 2. Biểu đồ Pareto: cột số lỗi + đường tỷ lệ tích lũy
st.subheader("2. Biểu đồ Pareto phân tích nguyên nhân lỗi")
df_pareto = Q.pareto_defects()

if df_pareto.empty:
    st.info("Chưa có dữ liệu lỗi để vẽ biểu đồ Pareto.")
else:
    x_labels = df_pareto["ma_loi"] + "<br>" + df_pareto["ten_loi"]
    cum_pct = df_pareto["ty_le_tich_luy"] * 100

    fig = go.Figure()
    fig.add_bar(
        x=x_labels,
        y=df_pareto["so_luong"],
        text=df_pareto["so_luong"],
        textposition="inside",
        name="Số sản phẩm lỗi",
        yaxis="y1",
        marker_color="#1f4e96",
    )
    fig.add_scatter(
        x=x_labels,
        y=cum_pct,
        text=[f"{v:.1f}%" for v in cum_pct],
        textposition="top center",
        mode="lines+markers+text",
        name="Tích lũy (%)",
        yaxis="y2",
        line=dict(color="#f1b400", width=2.5),
    )
    fig.add_hline(y=80, line_dash="dash", line_color="gray", yref="y2")
    fig.update_layout(
        yaxis=dict(title="Số sản phẩm lỗi", range=[0, max(df_pareto["so_luong"]) * 1.15]),
        yaxis2=dict(title="Tích lũy (%)", overlaying="y", side="right", range=[0, 110]),
        legend=dict(orientation="h", y=1.12),
        margin=dict(t=30, b=20),
    )
    st.plotly_chart(fig, width="stretch")

# 3. Bảng tỷ lệ lỗi theo trạm và cảnh báo đỏ
st.subheader("3. Tỷ lệ lỗi theo trạm & Cảnh báo chất lượng")

nguong_pct = st.number_input(
    "Ngưỡng cảnh báo tỷ lệ lỗi (%)",
    min_value=0.0,
    max_value=100.0,
    value=5.0,
    step=0.5,
    key="nguong_canh_bao_qc",
)

alerts = Q.quality_alerts(threshold=nguong_pct / 100)
if not alerts.empty:
    for r in alerts.itertuples():
        st.error(
            f"Cảnh báo chất lượng tại trạm {r.ma_tram}: "
            f"tỷ lệ lỗi {r.ty_le_loi * 100:.2f}% vượt ngưỡng {nguong_pct:.1f}%!"
        )
else:
    st.success(f"Không có trạm nào vượt ngưỡng lỗi {nguong_pct:.1f}%.")

df_rate = Q.defect_rate_by_station()
if df_rate.empty:
    st.info("Chưa có nhật ký công đoạn nào hoàn thành để tính tỷ lệ lỗi theo trạm.")
else:
    df_display = df_rate.copy()
    df_display["ty_le_loi"] = (df_display["ty_le_loi"] * 100).map(lambda x: f"{x:.2f}%")
    st.dataframe(
        df_display,
        width="stretch",
        hide_index=True,
        column_config={
            "ma_tram": "Trạm",
            "dat": "Số đạt",
            "loi": "Số lỗi",
            "ty_le_loi": "Tỷ lệ lỗi (%)",
        },
    )