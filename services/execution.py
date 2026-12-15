"""M3 Theo dõi WIP, truy xuất và M4 Thu thập dữ liệu công đoạn."""
from db.database import fetch_one, query_df, transaction
from services import planning as P
from services.common import now_str


def stations_in_order(ma_san_pham):
    return list(query_df("SELECT ma_tram FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
                         (ma_san_pham,))["ma_tram"])


def next_station(ma_lsx):
    """Trạm kế tiếp lệnh phải đi qua (None nếu đã qua hết)."""
    lsx = fetch_one("SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    done = set(query_df("SELECT ma_tram FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NOT NULL",
                        (ma_lsx,))["ma_tram"])
    for s in stations_in_order(lsx["ma_san_pham"]):
        if s not in done:
            return s
    return None


def input_quantity(ma_lsx, ma_tram):
    """Số lượng vào trạm = số đạt của trạm trước; trạm đầu = số lượng kế hoạch."""
    lsx = fetch_one("SELECT ma_san_pham, so_luong_ke_hoach FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    route = stations_in_order(lsx["ma_san_pham"])
    i = route.index(ma_tram)
    if i == 0:
        return lsx["so_luong_ke_hoach"]
    prev = fetch_one("SELECT so_luong_dat FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND ma_tram = ?"
                     " AND thoi_diem_ket_thuc IS NOT NULL", (ma_lsx, route[i - 1]))
    return prev["so_luong_dat"] if prev else 0


def issue_material(ma_lsx, ts, conn):
    """Xuất vật tư theo BOM, lấy lô nhập trước xuất trước (FIFO). Trả về mã lô nguyên liệu chính."""
    # TODO Buổi 4: viết hàm issue_material theo danh mục hàm (Bước 5, mục 4).
    need = P.material_requirements(ma_lsx)                 # dùng lại hàm Buổi 3
    main_lot = None
    for r in need.itertuples():
        remain = r.can
        lots = conn.execute("SELECT ma_lo, so_luong_con FROM lo_vat_tu"
                            " WHERE ma_vat_tu = ? AND so_luong_con > 0"
                            " ORDER BY ngay_nhap, ma_lo", (r.ma_vat_tu,)).fetchall()   # FIFO
        for lot in lots:
            if remain <= 1e-9:                             # đã đủ (sai số số thực)
                break
            take = min(remain, lot["so_luong_con"])
            conn.execute("UPDATE lo_vat_tu SET so_luong_con = so_luong_con - ? WHERE ma_lo = ?",
                         (take, lot["ma_lo"]))
            conn.execute("INSERT INTO giao_dich_kho (ma_lo, loai, so_luong, ma_lsx, thoi_diem)"
                         " VALUES (?, 'xuất', ?, ?, ?)", (lot["ma_lo"], take, ma_lsx, ts))
            remain -= take
            if main_lot is None:                           # lô đầu tiên của vật tư đầu BOM
                main_lot = lot["ma_lo"]
        if remain > 1e-9:
            raise ValueError(f"Không đủ tồn kho {r.ma_vat_tu} cho lệnh {ma_lsx}")
    return main_lot

def start_operation(ma_lsx, ma_tram, ts=None, ma_nv=None):
    """Công nhân báo bắt đầu công đoạn. Kiểm tra trạng thái lệnh và thứ tự trạm."""
    # TODO Buổi 4: viết hàm start_operation theo danh mục hàm (Bước 5, mục 4).
    ts = ts or now_str()
    lsx = fetch_one("SELECT * FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if lsx is None:
        raise ValueError(f"Không có lệnh {ma_lsx}")
    if lsx["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
        raise ValueError(f"Lệnh {ma_lsx} đang '{lsx['trang_thai']}', chưa được sản xuất")
    if next_station(ma_lsx) != ma_tram:                       # KT-07: đúng thứ tự trạm
        raise ValueError(f"Lệnh {ma_lsx} phải làm ở trạm {next_station(ma_lsx)} trước")
    if fetch_one("SELECT 1 FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND ma_tram = ?"
                 " AND thoi_diem_ket_thuc IS NULL", (ma_lsx, ma_tram)):
        raise ValueError(f"Trạm {ma_tram} đang làm lệnh {ma_lsx}")
    if ma_nv is None:                                          # mặc định: người được phân công
        pc = fetch_one("SELECT ma_nv FROM phan_cong WHERE ma_lsx = ? AND ma_tram = ?", (ma_lsx, ma_tram))
        ma_nv = pc["ma_nv"] if pc else None
    with transaction() as c:
        lot = None
        if lsx["trang_thai"] == P.DA_PHAT_LENH:                # công đoạn đầu tiên
            lot = issue_material(ma_lsx, ts, c)
            P.change_status(ma_lsx, P.DANG_SX, ts, conn=c)
        cur = c.execute("""INSERT INTO nhat_ky_cong_doan
                           (ma_lsx, ma_tram, ma_nv, ma_lo_vat_tu, thoi_diem_bat_dau)
                           VALUES (?, ?, ?, ?, ?)""", (ma_lsx, ma_tram, ma_nv, lot, ts))
        return cur.lastrowid                                   # id nhật ký, dùng khi kết thúc


def finish_operation(log_id, so_dat, so_loi, ts=None):
    """Báo kết thúc công đoạn; trạm cuối thì cập nhật kết quả lệnh và chuyển Hoàn thành."""
    # TODO Buổi 4: viết hàm finish_operation theo danh mục hàm (Bước 5, mục 4).
    ts = ts or now_str()
    log = fetch_one("SELECT * FROM nhat_ky_cong_doan WHERE id = ?", (log_id,))
    if log is None or log["thoi_diem_ket_thuc"] is not None:
        raise ValueError("Nhật ký không tồn tại hoặc đã kết thúc")
    if ts < log["thoi_diem_bat_dau"]:                       # so sánh chuỗi ISO
        raise ValueError("Thời điểm kết thúc trước thời điểm bắt đầu")
    qty_in = input_quantity(log["ma_lsx"], log["ma_tram"])
    if so_dat < 0 or so_loi < 0 or so_dat + so_loi > qty_in:
        raise ValueError(f"Số đạt + số lỗi phải từ 0 đến {qty_in}")
    with transaction() as c:
        c.execute("UPDATE nhat_ky_cong_doan SET thoi_diem_ket_thuc = ?, so_luong_dat = ?,"
                  " so_luong_loi = ? WHERE id = ?", (ts, so_dat, so_loi, log_id))
    if next_station(log["ma_lsx"]) is None:                  # vừa xong trạm cuối
        with transaction() as c:
            tot_loi = c.execute("SELECT SUM(so_luong_loi) FROM nhat_ky_cong_doan WHERE ma_lsx = ?",
                                (log["ma_lsx"],)).fetchone()[0]
            c.execute("UPDATE lenh_san_xuat SET so_luong_dat = ?, so_luong_loi = ? WHERE ma_lsx = ?",
                      (so_dat, tot_loi, log["ma_lsx"]))
            P.change_status(log["ma_lsx"], P.HOAN_THANH, ts, conn=c)


def wip_status():
    """Bảng WIP: lệnh đang sản xuất, trạm hiện tại, số trạm đã qua."""
    # TODO Buổi 4: viết hàm wip_status theo danh mục hàm (Bước 5, mục 4).
    df = query_df("""SELECT l.ma_lsx, l.ma_san_pham, l.so_luong_ke_hoach, l.trang_thai,
                     (SELECT COUNT(*) FROM nhat_ky_cong_doan n WHERE n.ma_lsx = l.ma_lsx
                        AND n.thoi_diem_ket_thuc IS NOT NULL) AS so_tram_da_qua
                     FROM lenh_san_xuat l WHERE l.trang_thai IN (?, ?, ?) ORDER BY l.uu_tien""",
                  (P.DA_PHAT_LENH, P.DANG_SX, P.TAM_DUNG))
    df["tram_hien_tai"] = [next_station(m) for m in df.ma_lsx]   # cột tính bằng Python
    return df


def trace_order(ma_lsx):
    """Hồ sơ phả hệ của một lệnh: công đoạn, lô vật tư, kiểm tra, dừng máy."""
    # TODO Buổi 4: viết hàm trace_order theo danh mục hàm (Bước 5, mục 4).
    return {
        "cong_doan": query_df("SELECT * FROM nhat_ky_cong_doan WHERE ma_lsx = ?", (ma_lsx,)),
        "vat_tu": query_df("SELECT * FROM giao_dich_kho WHERE ma_lsx = ?", (ma_lsx,)),
        "kiem_tra": query_df("SELECT * FROM kiem_tra_chat_luong WHERE ma_lsx = ?", (ma_lsx,)),
        "dung_may": query_df("SELECT * FROM dung_may WHERE ma_lsx = ?", (ma_lsx,)),
        "trang_thai": query_df("SELECT * FROM lich_su_trang_thai WHERE ma_lsx = ?", (ma_lsx,)),
    }



def trace_lot(ma_lo):
    """Truy xuất ngược: lô vật tư đã dùng cho những lệnh, đơn hàng, khách hàng nào."""
    # TODO Buổi 4: viết hàm trace_lot theo danh mục hàm (Bước 5, mục 4).
    return query_df("""SELECT DISTINCT g.ma_lsx, l.ma_dh, d.ma_kh, k.ten_kh, l.trang_thai
                       FROM giao_dich_kho g JOIN lenh_san_xuat l ON l.ma_lsx = g.ma_lsx
                       JOIN don_hang d ON d.ma_dh = l.ma_dh JOIN khach_hang k ON k.ma_kh = d.ma_kh
                       WHERE g.ma_lo = ?""", (ma_lo,))