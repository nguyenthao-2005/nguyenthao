"""M5 Quản lý chất lượng."""
from db.database import execute, query_df
from services.common import now_str


def record_inspection(ma_lsx, ma_tram, so_mau, so_dat, ma_loi=None, so_luong_loi=0, ma_nv_qc=None, ts=None):
    """Ghi kết quả kiểm tra; số đạt + số lỗi không vượt số mẫu; có lỗi thì bắt buộc mã lỗi."""
    # TODO Buổi 4: viết hàm record_inspection theo danh mục hàm (Bước 5, mục 4).
    if so_mau <= 0 or so_dat < 0 or so_luong_loi < 0 or so_dat + so_luong_loi > so_mau:
        raise ValueError("Số liệu kiểm tra không hợp lệ")
    if so_luong_loi > 0 and not ma_loi:
        raise ValueError("Có sản phẩm lỗi thì phải chọn mã lỗi")
    ket_luan = "đạt" if so_luong_loi == 0 else "không đạt"
    return execute("""INSERT INTO kiem_tra_chat_luong (ma_lsx, ma_tram, thoi_diem, so_mau, so_dat,
                      ma_loi, so_luong_loi, ket_luan, ma_nv_qc) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (ma_lsx, ma_tram, ts or now_str(), so_mau, so_dat, ma_loi, so_luong_loi,
                    ket_luan, ma_nv_qc))


def pareto_defects():
    """Pareto lỗi: số lượng theo mã lỗi, sắp giảm dần, kèm tỷ lệ tích lũy."""
    # TODO Buổi 4: viết hàm pareto_defects theo danh mục hàm (Bước 5, mục 4).
    df = query_df("""SELECT k.ma_loi, m.ten_loi, SUM(k.so_luong_loi) AS so_luong
                     FROM kiem_tra_chat_luong k JOIN ma_loi m ON m.ma_loi = k.ma_loi
                     WHERE k.so_luong_loi > 0 GROUP BY k.ma_loi ORDER BY so_luong DESC""")
    if not df.empty:
        df["ty_le_tich_luy"] = (df.so_luong.cumsum() / df.so_luong.sum()).round(4)
    return df


def defect_rate_by_station():
    """Tỷ lệ lỗi theo trạm = số lỗi / (số đạt + số lỗi) từ nhật ký công đoạn."""
    # TODO Buổi 4: viết hàm defect_rate_by_station theo danh mục hàm (Bước 5, mục 4).
    df = query_df("""SELECT ma_tram, SUM(so_luong_dat) AS dat, SUM(so_luong_loi) AS loi
                     FROM nhat_ky_cong_doan WHERE thoi_diem_ket_thuc IS NOT NULL GROUP BY ma_tram""")
    df["ty_le_loi"] = (df.loi / (df.dat + df.loi)).fillna(0).round(4)
    return df


def quality_alerts(threshold=0.05):
    """Trạm có tỷ lệ lỗi vượt ngưỡng (mặc định 5%, Bước 3 mục 5.5)."""
    # TODO Buổi 4: viết hàm quality_alerts theo danh mục hàm (Bước 5, mục 4).
    df = defect_rate_by_station()
    return df[df.ty_le_loi > threshold]