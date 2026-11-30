import argparse
import json
import math
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

DEFAULT_BASELINE = Path(__file__).resolve().parent.parent / "references" / "baseline_stats.json"

# 自動配置支援繁體中文的字型
cjk_candidates = [
    "Noto Sans TC",
    "Noto Sans CJK TC",
    "PingFang TC",
    "Heiti TC",
    "Arial Unicode MS",
    "Noto Sans CJK JP",
    "Microsoft JhengHei",
    "SimHei",
    "WenQuanYi Zen Hei",
]
available_fonts = {f.name for f in fm.fontManager.ttflist}
for font in cjk_candidates:
    if font in available_fonts:
        plt.rcParams["font.sans-serif"] = [font, "DejaVu Sans"]
        break
plt.rcParams["axes.unicode_minus"] = False


def calc_att_score(att_count):
    """將出席次數（0~16）換算為總成績出席分數（0~4 分）。"""
    if att_count is None:
        return None
    return max(0.0, min(4.0, 6.0 - (16.0 - float(att_count))))


def calc_lc_score(lc_input, is_count=False):
    """將 LeetCode 完成題數或百分比換算為 0~100 分制。"""
    if lc_input is None:
        return None
    val = float(lc_input)
    if is_count:
        return 100.0 if val >= 5 else max(0.0, val * 20.0)
    return min(100.0, max(0.0, val))


def estimate_hw_from_exams(scores: dict, base: dict) -> float | None:
    """
    當學生未知作業成績時，依據已知考試成績（q1, mid, q2）與選填出席率，
    參照往年作業與考試／出席之關聯推估整體作業表現（0~100 分制）。
    """
    w = base["weights"]
    cfg = base["hw_imputation"]
    exam_keys = ["q1", "mid", "q2"]
    exam_num = 0.0
    exam_den = 0.0
    for k in exam_keys:
        if scores.get(k) is not None:
            exam_num += float(scores[k]) * w[k]
            exam_den += w[k]

    if exam_den == 0.0:
        return None

    exam_avg = exam_num / exam_den
    hw_est = cfg["base_intercept"] + cfg["exam_slope"] * exam_avg

    if scores.get("att") is not None:
        att_ratio = float(scores["att"]) / w["att_max"]
        hw_est += (att_ratio - cfg["att_baseline_ratio"]) * cfg["att_slope"]

    return round(max(cfg["min_score"], min(cfg["max_score"], hw_est)), 1)


def evaluate_student(
    scores: dict,
    baseline_path: str | Path = DEFAULT_BASELINE,
    output_img: str = "student_position.png",
    att_is_count: bool = False,
    lc_is_count: bool = False,
    impute_hw: bool = True,
):
    with open(baseline_path, "r", encoding="utf-8") as f:
        base = json.load(f)

    w = base["weights"]
    stages_cfg = base["stages"]

    normalized_scores = dict(scores)
    if normalized_scores.get("att") is not None:
        att_val = float(normalized_scores["att"])
        if att_is_count or att_val > 4.0:
            normalized_scores["att"] = calc_att_score(att_val)
    if normalized_scores.get("lc") is not None and lc_is_count:
        normalized_scores["lc"] = calc_lc_score(normalized_scores["lc"], is_count=True)

    # 1. 判定目前所處最新階段（先依實際已知項目判定；att 僅作為輔助，不單獨跳升至 Stage 3）
    if any(normalized_scores.get(k) is not None for k in ["hw4", "lc"]):
        curr_stage = "Stage 3"
    elif any(normalized_scores.get(k) is not None for k in ["q2", "hw3"]):
        curr_stage = "Stage 2"
    elif normalized_scores.get("mid") is not None:
        curr_stage = "Stage 1"
    else:
        curr_stage = "Stage 0"

    stage_order = ["Stage 0", "Stage 1", "Stage 2", "Stage 3"]
    curr_idx = stage_order.index(curr_stage)

    # 2. 處理作業整體表現（hw1~hw4 視為整體 27%，支援直接給 hw 整體平均或由考試回推）
    hw_keys = ["hw1", "hw2", "hw3", "hw4"]
    has_individual_hw = any(normalized_scores.get(k) is not None for k in hw_keys)
    has_overall_hw = normalized_scores.get("hw") is not None

    hw_imputed = False
    hw_overall_score = None
    hw_imputation_note = None

    if has_individual_hw:
        hw_num = sum(float(normalized_scores[k]) * w[k] for k in hw_keys if normalized_scores.get(k) is not None)
        hw_den = sum(w[k] for k in hw_keys if normalized_scores.get(k) is not None)
        hw_overall_score = round(hw_num / hw_den, 1)
    elif has_overall_hw:
        hw_overall_score = round(float(normalized_scores["hw"]), 1)
        for k in stages_cfg[curr_stage]["items"]:
            if k in hw_keys:
                normalized_scores[k] = hw_overall_score
    elif impute_hw:
        est_hw = estimate_hw_from_exams(normalized_scores, base)
        if est_hw is not None:
            hw_imputed = True
            hw_overall_score = est_hw
            # 僅回填目前階段以前（含）的作業項目，用以推估目前累積表現
            for k in stages_cfg[curr_stage]["items"]:
                if k in hw_keys:
                    normalized_scores[k] = est_hw
            hw_imputation_note = (
                f"未輸入作業成績，已依目前考試成績與往年同儕關聯推估整體作業表現約 {est_hw:.1f} 分"
            )

    # 3. 計算各階段累積加權分（若該階段部分項目尚未公布，依已公布項目比例換算至歷史基準滿分）
    item_weights = {
        "hw1": w["hw1"], "hw2": w["hw2"], "q1": w["q1"], "mid": w["mid"],
        "q2": w["q2"], "hw3": w["hw3"], "hw4": w["hw4"],
        "lc": w["lc"], "att": 0.04,
    }

    trajectory_x = []
    trajectory_y = []
    actual_earned = 0.0
    settled_weight = 0.0
    effective_stage_pts = 0.0
    known_only_earned = 0.0

    for idx in range(curr_idx + 1):
        st_name = stage_order[idx]
        st_items = stages_cfg[st_name]["items"]
        st_max = stages_cfg[st_name]["max_pts"]

        earned_sub = 0.0
        weight_sub = 0.0
        known_sub = 0.0
        for it in st_items:
            val = normalized_scores.get(it)
            if val is not None:
                pts = float(val) if it == "att" else float(val) * item_weights[it]
                earned_sub += pts
                weight_sub += item_weights[it] * 100.0
                if not (hw_imputed and it in hw_keys):
                    known_sub += pts

        # 等效縮放至該階段歷史滿分（維持與基準迴歸係數同尺度）
        scaled_pts = (earned_sub / weight_sub * st_max) if weight_sub > 0 else 0.0
        trajectory_x.append(idx)
        trajectory_y.append(round(scaled_pts, 2))

        if idx == curr_idx:
            actual_earned = round(earned_sub, 2)
            known_only_earned = round(known_sub, 2)
            settled_weight = round(weight_sub, 1)
            effective_stage_pts = round(scaled_pts, 2)

    # 4. 計算通過期望值 P(Pass)
    st_info = stages_cfg[curr_stage]
    if actual_earned >= 59.5:
        pass_prob = 0.99
    else:
        logit = st_info["logit_b0"] + st_info["logit_b1"] * effective_stage_pts
        pass_prob = 1.0 / (1.0 + math.exp(-max(-30, min(30, logit))))

    pass_pct = round(pass_prob * 100)
    if actual_earned >= 59.5 or pass_pct >= 75:
        status_light = "🟢 安全區"
        action_advice = "維持現有步調即可穩健過關，不需退選"
    elif pass_pct >= 30:
        status_light = "🟡 邊緣警戒區"
        action_advice = "暫不需退選，但後續關鍵項目必須達標以拉高安全邊距"
    else:
        status_light = "🔴 高風險退選警告"
        action_advice = "⚠️ 預估通過機率低於 30%，建議在期末考退選截止日前評估辦理退選"

    # 5. 反推後續尚未結算項目的安全保底目標（目標總分 >= 59.5）
    remaining_items = [k for k in item_weights if normalized_scores.get(k) is None] + ["fin"]
    needed_pts = max(0.0, 59.5 - actual_earned)

    # 6. 繪製雙面板落點對照圖
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.5), gridspec_kw={"width_ratios": [1.3, 1]})
    fig.patch.set_facecolor("white")

    # 左圖：全學期四階段累積分數軌跡
    x = np.arange(4)
    labels = [stages_cfg[s]["label"] for s in stage_order]
    p25 = [stages_cfg[s]["pass_pr25"] for s in stage_order]
    p50 = [stages_cfg[s]["pass_pr50"] for s in stage_order]
    p75 = [stages_cfg[s]["pass_pr75"] for s in stage_order]
    f50 = [stages_cfg[s]["fail_pr50"] for s in stage_order]
    drop_line = [stages_cfg[s]["withdrawal_threshold"] for s in stage_order]

    ax1.fill_between(x, drop_line, 86, color="#e8f5e9", alpha=0.55)
    ax1.fill_between(x, 0, drop_line, color="#ffebee", alpha=0.65)
    ax1.fill_between(x, p25, p75, color="#2e7d32", alpha=0.22, label="往年及格組 IQR (PR25~PR75)")

    ax1.plot(x, p50, marker="o", color="#1b5e20", linewidth=2.4, label="往年及格組中位數 (PR50)")
    ax1.plot(x, f50, marker="s", linestyle="--", color="#757575", linewidth=1.8, label="往年未及格組中位數")
    ax1.plot(x, drop_line, marker="^", linestyle=":", color="#c62828", linewidth=2.2, label="退選警戒線 (通過期望值 < 30%)")

    traj_label = f"你的累積軌跡 ({curr_stage} = {effective_stage_pts:.1f}分"
    if hw_imputed:
        traj_label += "，含作業推估"
    traj_label += ")"

    ax1.plot(
        trajectory_x,
        trajectory_y,
        marker="*",
        markersize=14,
        color="#ef6c00",
        linewidth=3.0,
        zorder=10,
        label=traj_label,
    )
    for xi, yi in zip(trajectory_x, trajectory_y):
        ax1.annotate(
            f"{yi:.1f}分",
            (xi, yi),
            textcoords="offset points",
            xytext=(0, 11),
            ha="center",
            fontsize=10,
            fontweight="bold",
            color="#e65100",
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=9.5)
    ax1.set_ylabel("等效累積加權總分（分）", fontsize=11)
    ax1.set_title("① 全學期累積分數軌跡與紅綠燈風險區間", fontsize=12, fontweight="bold", pad=12)
    ax1.set_ylim(0, 82)
    ax1.grid(axis="y", linestyle="--", alpha=0.4)
    ax1.legend(loc="upper left", fontsize=8.5, frameon=True, facecolor="white", framealpha=0.92)

    # 右圖：目前階段往年同儕落點對照
    np.random.seed(42)
    pass_pts = np.array(st_info["pass_samples"])
    fail_pts = np.array(st_info["fail_samples"])
    y_pass = np.ones(len(pass_pts)) + np.random.uniform(-0.12, 0.12, len(pass_pts))
    y_fail = np.zeros(len(fail_pts)) + np.random.uniform(-0.12, 0.12, len(fail_pts))

    w_th = st_info["withdrawal_threshold"]
    s_th = st_info["safe_threshold"]
    x_max = st_info["max_pts"] + 2

    ax2.axvspan(0, w_th, color="#ffebee", alpha=0.7, label=f"退選警戒區 (<{w_th:.1f}分)")
    ax2.axvspan(w_th, s_th, color="#fff8e1", alpha=0.75, label="邊緣警戒區")
    ax2.axvspan(s_th, x_max, color="#e8f5e9", alpha=0.6, label="穩健安全區")

    ax2.boxplot(
        [fail_pts, pass_pts],
        positions=[0, 1],
        vert=False,
        widths=0.32,
        patch_artist=True,
        showfliers=False,
        boxprops=dict(facecolor="white", edgecolor="#424242", linewidth=1.3),
        medianprops=dict(color="#1565c0", linewidth=2.2),
    )

    ax2.scatter(fail_pts, y_fail, color="#d32f2f", alpha=0.7, s=36, zorder=5)
    ax2.scatter(pass_pts, y_pass, color="#2e7d32", alpha=0.65, s=36, zorder=5)

    ax2.axvline(effective_stage_pts, color="#ef6c00", linestyle="-", linewidth=2.8, zorder=10)
    offset_x = 0.8 if effective_stage_pts < x_max * 0.72 else -x_max * 0.34
    ax2.text(
        effective_stage_pts + offset_x,
        0.5,
        f"◀ 你在這裡\n  ({effective_stage_pts:.1f} 分 / {pass_pct}%)",
        color="#e65100",
        fontsize=10,
        fontweight="bold",
        va="center",
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#fff3e0", edgecolor="#ef6c00"),
    )

    ax2.set_yticks([0, 1])
    ax2.set_yticklabels(["往年未及格組", "往年及格組"], fontsize=10.5)
    ax2.set_xlabel(f"{curr_stage} 等效累積加權分（基準滿分 {int(st_info['max_pts'])} 分）", fontsize=10.5)
    ax2.set_title(f"② 目前階段（{curr_stage}）往年同儕落點對照", fontsize=12, fontweight="bold", pad=12)
    ax2.set_xlim(0, x_max)
    ax2.set_ylim(-0.45, 1.55)
    ax2.grid(axis="x", linestyle="--", alpha=0.4)
    ax2.legend(loc="upper left", fontsize=8.3, frameon=True, facecolor="white")

    plt.tight_layout()
    plt.savefig(output_img, dpi=180, bbox_inches="tight")
    plt.close()

    return {
        "stage": st_info["short_name"],
        "actual_earned": actual_earned,
        "known_only_earned": known_only_earned,
        "settled_weight": settled_weight,
        "effective_stage_pts": effective_stage_pts,
        "hw_overall_score": hw_overall_score,
        "hw_imputed": hw_imputed,
        "hw_imputation_note": hw_imputation_note,
        "pass_pr50": st_info["pass_pr50"],
        "pass_probability_pct": pass_pct,
        "status_light": status_light,
        "action_advice": action_advice,
        "needed_pts_to_pass": round(needed_pts, 2),
        "remaining_items": remaining_items,
        "chart_path": output_img,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--scores",
        type=str,
        required=True,
        help='JSON string of scores, e.g. \'{"hw1":90,"hw2":85,"q1":70,"mid":55}\' or \'{"q1":70,"mid":55}\'',
    )
    parser.add_argument("--baseline", type=str, default=str(DEFAULT_BASELINE))
    parser.add_argument("--out", type=str, default="student_position.png")
    parser.add_argument("--att-is-count", action="store_true", help="Treat att value as attendance count (0~16)")
    parser.add_argument("--lc-is-count", action="store_true", help="Treat lc value as solved problem count (0~5+)")
    parser.add_argument("--no-impute-hw", action="store_true", help="Disable HW score imputation when HW is missing")
    args = parser.parse_args()

    res = evaluate_student(
        json.loads(args.scores),
        args.baseline,
        args.out,
        att_is_count=args.att_is_count,
        lc_is_count=args.lc_is_count,
        impute_hw=not args.no_impute_hw,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
