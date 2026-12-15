import plotly.express as px
import streamlit as st

from db.database import query_df
from services import equipment as E
from ui import require_role, show_error  # noqa: F401

st.set_page_config(page_title="Thiết bị, OEE", layout="wide")
require_role("Tổ trưởng ca")
st.title("M6 Thiết bị, dừng máy và OEE")

# TODO Buổi 5: xây dựng trang theo thiết kế giao diện (Bước 5, mục 5):
# 1. Form ghi dừng máy: thiết bị, bắt đầu, kết thúc, nguyên nhân -> E.record_downtime
# 2. Khoảng thời gian mặc định E.production_window; biểu đồ cột nhóm A, P, Q, OEE theo trạm (E.oee_all)
# 3. Bảng E.downtime_summary
# Gọi hàm nghiệp vụ qua show_error(...) để lỗi quy tắc hiện thành thông báo.

st.info("Trang đang xây dựng (Buổi 5).")

with st.expander("Ghi dừng máy"):
    with st.form("dm"):
        tb = st.selectbox("Thiết bị", query_df("SELECT ma_tb FROM thiet_bi").ma_tb)
        a = st.text_input("Bắt đầu", "2026-11-10 08:00:00")
        b = st.text_input("Kết thúc", "2026-11-10 08:20:00")
        nn = st.selectbox("Nguyên nhân", query_df("SELECT ma_nguyen_nhan FROM nguyen_nhan_dung").ma_nguyen_nhan)
        if st.form_submit_button("Ghi"):
            show_error(E.record_downtime, tb, a, b, nn)

tu, den = E.production_window()
if tu is None:
    st.info("Chưa có dữ liệu sản xuất")
else:
    c1, c2 = st.columns(2)
    tu = c1.text_input("Từ", tu)
    den = c2.text_input("Đến", den)
    oee = E.oee_all(tu, den)
    st.plotly_chart(px.bar(oee, x="ma_tram", y=["A", "P", "Q", "OEE"], barmode="group"), width="stretch")
    st.dataframe(oee, width="stretch", hide_index=True)
st.subheader("Thời gian dừng theo nguyên nhân")
st.dataframe(E.downtime_summary(), width="stretch", hide_index=True)
