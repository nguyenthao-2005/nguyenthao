"""M2 Lệnh sản xuất và điều độ."""
import pandas as pd

from db.database import fetch_one, query_df, transaction
from services.common import (due_in_work_minutes, now_str, to_dt, to_str,
                             work_minutes_to_dt)

# ---------- Vòng đời trạng thái lệnh (Bước 3, mục 4.1) ----------
MOI_TAO, DA_LAP_LICH, DA_PHAT_LENH = "Mới tạo", "Đã lập lịch", "Đã phát lệnh"
DANG_SX, TAM_DUNG, HOAN_THANH, DA_DONG, DA_HUY = (
    "Đang sản xuất", "Tạm dừng", "Hoàn thành", "Đã đóng", "Đã hủy")

TRANSITIONS = {
    MOI_TAO: {DA_LAP_LICH, DA_HUY},
    DA_LAP_LICH: {DA_PHAT_LENH, DA_HUY, DA_LAP_LICH},   # được lập lịch lại
    DA_PHAT_LENH: {DANG_SX},
    DANG_SX: {TAM_DUNG, HOAN_THANH},
    TAM_DUNG: {DANG_SX},
    HOAN_THANH: {DA_DONG},
    DA_DONG: set(),
    DA_HUY: set(),
}
RULES = {"FIFO": "Đến trước làm trước (ngày đặt)",
         "EDD": "Hạn giao sớm nhất trước",
         "SPT": "Thời gian gia công ngắn nhất trước"}


def can_transition(cur, new):
    return new in TRANSITIONS.get(cur, set())


def change_status(ma_lsx, new, ts=None, conn=None):
    """Đổi trạng thái lệnh, chặn chuyển trạng thái không hợp lệ, ghi lịch sử."""
    # TODO Buổi 3: viết hàm change_status theo danh mục hàm (Bước 5, mục 4).
    def _do(c):
        row = c.execute(
            "SELECT trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Không có lệnh {ma_lsx}")
        cur = row["trang_thai"]
        if not can_transition(cur, new):
            raise ValueError(f"Không được chuyển {ma_lsx} từ '{cur}' sang '{new}'")
        c.execute(
            "UPDATE lenh_san_xuat SET trang_thai = ? WHERE ma_lsx = ?", (new, ma_lsx)
        )
        c.execute(
            "INSERT INTO lich_su_trang_thai (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem)"
            " VALUES (?, ?, ?, ?)",
            (ma_lsx, cur, new, ts or now_str())
        )

    if conn is not None:
        _do(conn)
    else:
        with transaction() as c:
            _do(c)

def new_order_code(day, conn):
    """Sinh mã LSX-yyMMdd-xx kế tiếp cho ngày day."""
    prefix = f"LSX-{to_dt(day):%y%m%d}-"
    n = conn.execute("SELECT COUNT(*) FROM lenh_san_xuat WHERE ma_lsx LIKE ?", (prefix + "%",)).fetchone()[0]
    return f"{prefix}{n + 1:02d}"


def create_work_order(ma_dh, ts=None):
    """Tạo lệnh sản xuất từ một đơn hàng 'mới'. Trả về mã lệnh."""
    # TODO Buổi 3: viết hàm create_work_order theo danh mục hàm (Bước 5, mục 4).

    ts = ts or now_str()
    with transaction() as c:
        dh = c.execute(
            "SELECT * FROM don_hang WHERE ma_dh = ?", (ma_dh,)
        ).fetchone()
        if dh is None:
            raise ValueError(f"Không có đơn hàng {ma_dh}")
        if dh["trang_thai"] != "mới":
            raise ValueError(
                f"Đơn {ma_dh} đang ở trạng thái '{dh['trang_thai']}', không lập lệnh được"
            )
        ma_lsx = new_order_code(ts, c)
        c.execute(
            """INSERT INTO lenh_san_xuat
               (ma_lsx, ma_dh, ma_san_pham, so_luong_ke_hoach, trang_thai, ngay_tao)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (ma_lsx, ma_dh, dh["ma_san_pham"], dh["so_luong"], MOI_TAO, ts)
        )
        c.execute(
            "INSERT INTO lich_su_trang_thai (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem)"
            " VALUES (?,?,?,?)",
            (ma_lsx, None, MOI_TAO, ts)
        )
        c.execute(
            "UPDATE don_hang SET trang_thai = 'đã lập lệnh' WHERE ma_dh = ?", (ma_dh,)
        )
        return ma_lsx


def get_routing(ma_san_pham):
    return query_df("SELECT * FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu", (ma_san_pham,))


def material_requirements(ma_lsx):
    """Nhu cầu vật tư của lệnh = định mức x (1 + hao hụt) x số lượng; so với tồn kho."""
    # TODO Buổi 3: viết hàm material_requirements theo danh mục hàm (Bước 5, mục 4).
    raise NotImplementedError("TODO Buổi 3: material_requirements")


def schedule_orders(rule, start_day, orders=None):
    """Lập lịch flow shop 5 trạm, chuyển cả lô giữa các trạm.

    rule: FIFO | EDD | SPT. orders: DataFrame lệnh cần xếp (mặc định: lệnh Mới tạo/Đã lập lịch).
    Trả về (plan, summary): plan = mỗi lệnh x mỗi trạm có bat_dau/ket_thuc;
    summary = mỗi lệnh có thời điểm hoàn thành, hạn giao, số phút trễ.
    """
    # TODO Buổi 3: viết hàm schedule_orders theo danh mục hàm (Bước 5, mục 4).
    if rule not in RULES:
        raise ValueError(f"Quy tắc không hợp lệ: {rule}")
    if orders is None:
        orders = query_df(
            """SELECT l.ma_lsx, l.ma_san_pham, l.so_luong_ke_hoach,
                      d.ngay_dat, d.ngay_giao
               FROM lenh_san_xuat l
               JOIN don_hang d ON d.ma_dh = l.ma_dh
               WHERE l.trang_thai IN (?, ?)""",
            (MOI_TAO, DA_LAP_LICH)
        )
    if orders.empty:
        return pd.DataFrame(), pd.DataFrame()

    routes = query_df("SELECT * FROM quy_trinh ORDER BY ma_san_pham, thu_tu")
    stations = list(
        query_df("SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")["ma_tram"]
    )

    def proc_time(r):
        rt = routes[routes.ma_san_pham == r.ma_san_pham]
        return float(
            (rt.thoi_gian_chuan_bi_phut.fillna(0) +
             rt.thoi_gian_chuan_phut * r.so_luong_ke_hoach).sum()
        )

    orders = orders.copy()
    orders["tong_phut"] = orders.apply(proc_time, axis=1)
    key = {
        "FIFO": ["ngay_dat", "ma_lsx"],
        "EDD":  ["ngay_giao", "ma_lsx"],
        "SPT":  ["tong_phut", "ma_lsx"]
    }[rule]
    orders = orders.sort_values(key).reset_index(drop=True)

    free = {s: 0.0 for s in stations}
    plan, summary = [], []

    for seq, o in enumerate(orders.itertuples(), 1):
        t = 0.0
        rt = routes[routes.ma_san_pham == o.ma_san_pham].set_index("ma_tram")
        for s in stations:
            dur = (
                float(rt.loc[s, "thoi_gian_chuan_bi_phut"] or 0) +
                float(rt.loc[s, "thoi_gian_chuan_phut"]) * o.so_luong_ke_hoach
            )
            st = max(t, free[s])
            t = st + dur
            free[s] = t
            plan.append({
                "thu_tu": seq, "ma_lsx": o.ma_lsx, "ma_tram": s,
                "start_min": st, "end_min": t,
                "bat_dau": _work_minutes_to_dt(start_day, st),
                "ket_thuc": _work_minutes_to_dt(start_day, t),
            })
        due = _due_in_work_minutes(start_day, o.ngay_giao)
        summary.append({
            "thu_tu": seq, "ma_lsx": o.ma_lsx,
            "ngay_giao": o.ngay_giao,
            "hoan_thanh": _work_minutes_to_dt(start_day, t),
            "tre_phut": max(0.0, t - due),
        })

    return pd.DataFrame(plan), pd.DataFrame(summary)



def compare_rules(start_day):
    """So sánh 3 quy tắc: makespan, tổng phút trễ, số lệnh trễ."""
    # TODO Buổi 3: viết hàm compare_rules theo danh mục hàm (Bước 5, mục 4).
    rows = []
    for rule in RULES:
        plan, summ = schedule_orders(rule, start_day)
        if plan.empty:
            continue
        rows.append({
            "quy_tac": rule,
            "makespan_phut": plan.end_min.max(),
            "tong_tre_phut": summ.tre_phut.sum(),
            "so_lenh_tre": int((summ.tre_phut > 0).sum()),
        })
    return pd.DataFrame(rows)

def save_schedule(plan):
    """Ghi thứ tự ưu tiên và thời gian kế hoạch vào lệnh, chuyển sang Đã lập lịch."""
    with transaction() as c:
        for ma_lsx, g in plan.groupby("ma_lsx"):
            c.execute(
                "UPDATE lenh_san_xuat SET uu_tien = ?, bat_dau_kh = ?, ket_thuc_kh = ?"
                " WHERE ma_lsx = ?",
                (int(g.thu_tu.iloc[0]),
                 str(g.bat_dau.min()),
                 str(g.ket_thuc.max()),
                 ma_lsx)
            )
            change_status(ma_lsx, DA_LAP_LICH, conn=c)


def eligible_workers(ma_tram, ma_ca=None):
    sql = """SELECT n.ma_nv, n.ho_ten, n.ma_ca, k.muc_thanh_thao FROM nhan_vien n
             JOIN ky_nang k ON k.ma_nv = n.ma_nv WHERE k.ma_tram = ? AND n.vai_tro = 'công nhân'"""
    params = [ma_tram]
    if ma_ca:
        sql += " AND n.ma_ca = ?"
        params.append(ma_ca)
    return query_df(sql + " ORDER BY k.muc_thanh_thao DESC, n.ma_nv", tuple(params))


def assign_worker(ma_lsx, ma_tram, ma_nv, ma_ca, ngay):
    """Phân công công nhân cho một công đoạn; chặn người không có kỹ năng ở trạm đó."""
    # TODO Buổi 3: viết hàm assign_worker theo danh mục hàm (Bước 5, mục 4).
    raise NotImplementedError("TODO Buổi 3: assign_worker")


def auto_assign(ma_lsx, ma_ca, ngay):
    """Gán cho mỗi trạm công nhân thành thạo nhất trong ca."""
    # TODO Buổi 3: viết hàm auto_assign theo danh mục hàm (Bước 5, mục 4).
    raise NotImplementedError("TODO Buổi 3: auto_assign")


def _work_minutes_to_dt(start_day, minutes):
    """Đổi từ số phút làm việc (từ 06:00 ngày start_day) sang datetime string."""
    # Lịch làm việc: 06:00–15:00 ca CA1, 900 phút/ngày
    from datetime import datetime, timedelta
    base = datetime.strptime(str(start_day), "%Y-%m-%d").replace(hour=6, minute=0)
    minutes_per_day = 900  # 15 tiếng/ngày (đơn giản hoá)
    days = int(minutes // minutes_per_day)
    rem = minutes % minutes_per_day
    dt = base + timedelta(days=days, minutes=rem)
    return dt.strftime("%Y-%m-%d %H:%M")


def _due_in_work_minutes(start_day, ngay_giao):
    """Đổi ngày giao hàng sang số phút làm việc từ start_day."""
    from datetime import datetime
    start = datetime.strptime(str(start_day), "%Y-%m-%d")
    due = datetime.strptime(str(ngay_giao), "%Y-%m-%d")
    days = (due - start).days
    return days * 900  # 900 phút/ngày

# HÀM 7: material_requirements
def material_requirements(ma_lsx):
    """Nhu cầu vật tư của lệnh = định mức × (1 + hao hụt) × số lượng; so với tồn kho."""
    return query_df(
        """SELECT b.ma_vat_tu, v.ten_vat_tu, b.don_vi,
                  ROUND(b.dinh_muc * (1 + COALESCE(b.ty_le_hao_hut_pct, 0) / 100.0)
                        * l.so_luong_ke_hoach, 3) AS can,
                  (SELECT COALESCE(SUM(so_luong_con), 0)
                   FROM lo_vat_tu x WHERE x.ma_vat_tu = b.ma_vat_tu) AS ton
           FROM lenh_san_xuat l
           JOIN bom b ON b.ma_san_pham = l.ma_san_pham
           JOIN vat_tu v ON v.ma_vat_tu = b.ma_vat_tu
           WHERE l.ma_lsx = ?""",
        (ma_lsx,)
    ).assign(thieu=lambda d: (d["can"] - d["ton"]).clip(lower=0).round(3))
# HÀM 8: eligible_workers (hàm phụ)
def eligible_workers(ma_tram, ma_ca=None):
    """Công nhân có kỹ năng tại trạm, sắp theo mức thành thạo giảm dần."""
    sql = """SELECT n.ma_nv, n.ho_ten, n.ma_ca, k.muc_thanh_thao
             FROM nhan_vien n
             JOIN ky_nang k ON k.ma_nv = n.ma_nv
             WHERE k.ma_tram = ? AND n.vai_tro = 'công nhân'"""
    params = [ma_tram]
    if ma_ca:
        sql += " AND n.ma_ca = ?"
        params.append(ma_ca)
    return query_df(sql + " ORDER BY k.muc_thanh_thao DESC, n.ma_nv", tuple(params))
    # HÀM 9: assign_worker
def assign_worker(ma_lsx, ma_tram, ma_nv, ma_ca, ngay):
    """Phân công công nhân cho một công đoạn; chặn người không có kỹ năng ở trạm đó."""
    if fetch_one(
        "SELECT 1 FROM ky_nang WHERE ma_nv = ? AND ma_tram = ?", (ma_nv, ma_tram)
    ) is None:
        raise ValueError(f"{ma_nv} chưa được đào tạo vận hành trạm {ma_tram}")
    with transaction() as c:
        c.execute(
            "INSERT OR REPLACE INTO phan_cong (ma_lsx, ma_tram, ma_nv, ma_ca, ngay)"
            " VALUES (?,?,?,?,?)",
            (ma_lsx, ma_tram, ma_nv, ma_ca, ngay))
    # HÀM 10: auto_assign
def auto_assign(ma_lsx, ma_ca, ngay):
    """Gán cho mỗi trạm công nhân thành thạo nhất trong ca."""
    for s in query_df(
        "SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen"
    )["ma_tram"]:
        w = eligible_workers(s, ma_ca)
        if w.empty:
            raise ValueError(f"Ca {ma_ca} không có công nhân cho trạm {s}")
        assign_worker(ma_lsx, s, w.ma_nv.iloc[0], ma_ca, ngay)
    # HÀM 11: release_order
def release_order(ma_lsx, ts=None):
    """Phát lệnh xuống trạm: đủ vật tư và đủ phân công 5 trạm mới được phát."""
    short = material_requirements(ma_lsx)
    short = short[short.thieu > 0]
    if not short.empty:
        raise ValueError(
            "Thiếu vật tư: " +
            ", ".join(f"{r.ma_vat_tu} thiếu {r.thieu:g}" for r in short.itertuples())
        )
    n = fetch_one(
        """SELECT COUNT(*) n FROM tram t
           WHERE NOT EXISTS (
               SELECT 1 FROM phan_cong p
               WHERE p.ma_lsx = ? AND p.ma_tram = t.ma_tram
           )""",
        (ma_lsx,)
    )["n"]
    if n:
        raise ValueError(f"Còn {n} trạm chưa phân công công nhân")
    change_status(ma_lsx, DA_PHAT_LENH, ts)