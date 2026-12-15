"""M7 Báo cáo KPI và xuất báo cáo về ERP."""
import pandas as pd
from db.database import fetch_one, query_df
from services import planning as P
from services.common import minutes_between


def order_results():
    """Mỗi lệnh đã xong: bắt đầu, kết thúc, lead time, đúng hạn."""
    done = query_df(
        "SELECT ma_lsx, ma_dh FROM lenh_san_xuat WHERE trang_thai IN (?,?)",
        (P.HOAN_THANH, "Đã đóng")
    )
    if done.empty:
        return pd.DataFrame(columns=[
            "ma_lsx", "ma_dh", "bat_dau", "ket_thuc", "lead_time_phut", "dung_han"
        ])
    rows = []
    for r in done.itertuples():
        log = fetch_one(
            "SELECT MIN(thoi_diem_bat_dau) bat_dau, MAX(thoi_diem_ket_thuc) ket_thuc"
            " FROM nhat_ky_cong_doan WHERE ma_lsx=?",
            (r.ma_lsx,)
        )
        dh = fetch_one(
            "SELECT ngay_giao FROM don_hang WHERE ma_dh=?", (r.ma_dh,)
        )
        bat_dau = log["bat_dau"] if log else None
        ket_thuc = log["ket_thuc"] if log else None
        lead = minutes_between(bat_dau, ket_thuc) if bat_dau and ket_thuc else None
        dung_han = False
        if ket_thuc and dh and dh["ngay_giao"]:
            deadline = str(dh["ngay_giao"])[:10] + " 22:00:00"
            dung_han = ket_thuc <= deadline
        rows.append({
            "ma_lsx": r.ma_lsx,
            "ma_dh": r.ma_dh,
            "bat_dau": bat_dau,
            "ket_thuc": ket_thuc,
            "lead_time_phut": lead,
            "dung_han": dung_han,
        })
    return pd.DataFrame(rows)


def kpi_summary():
    """Các chỉ số tổng hợp cho dashboard."""
    by_status = dict(query_df(
        "SELECT trang_thai, COUNT(*) n FROM lenh_san_xuat GROUP BY trang_thai"
    ).values)
    # Trạm cuối cùng trong quy trình
    last = fetch_one("SELECT ma_tram FROM quy_trinh ORDER BY thu_tu DESC LIMIT 1")
    if last:
        prod = fetch_one(
            "SELECT COALESCE(SUM(so_luong_dat),0) dat"
            " FROM nhat_ky_cong_doan WHERE ma_tram=?",
            (last["ma_tram"],)
        )
    else:
        prod = {"dat": 0}
    all_loi = fetch_one(
        "SELECT COALESCE(SUM(so_luong_loi),0) loi,"
        " COALESCE(SUM(so_luong_dat+so_luong_loi),0) tong"
        " FROM nhat_ky_cong_doan WHERE thoi_diem_ket_thuc IS NOT NULL"
    )
    res = order_results()
    return {
        "lenh_theo_trang_thai": by_status,
        "thanh_pham_dat": int(prod["dat"]),
        "ty_le_loi": round(all_loi["loi"] / all_loi["tong"], 4) if all_loi["tong"] else 0.0,
        "ty_le_dung_han": round(float(res.dung_han.mean()), 4) if not res.empty else None,
        "lead_time_tb_phut": round(float(res.lead_time_phut.mean()), 1) if not res.empty else None,
    }


def export_erp_report(path):
    """Xuất báo cáo sản lượng, tiêu hao về ERP giả lập (CSV UTF-8 BOM)."""
    df = order_results()
    use = query_df("""
        SELECT g.ma_lsx, l.ma_vat_tu, SUM(g.so_luong) AS tieu_hao
    FROM giao_dich_kho g
        JOIN lo_vat_tu l ON l.ma_lo = g.ma_lo
        WHERE g.loai = 'xuất'
        GROUP BY g.ma_lsx, l.ma_vat_tu
    """)
    if not df.empty and not use.empty:
        pivot = use.pivot(
            index="ma_lsx", columns="ma_vat_tu", values="tieu_hao"
        ).reset_index()
        df = df.merge(pivot, on="ma_lsx", how="left")
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return df