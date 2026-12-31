"""Read-only Chinese explanations of the already evaluated recommendation."""
from dataclasses import dataclass
from src.advisor.schema import Recommendation
from src.card_utils import PAIR_RATE_GAMES


@dataclass(frozen=True)
class Step:
    title: str
    amount: str
    reason: str


def _delta(n):
    if not n:
        return "0.00"
    if abs(n) < .005:
        return f"{n:+.2g}"
    return f"{n:+.2f}"


def _pair(rec, t):
    if t.used_rate is None:
        return "胜率数据异常，色组修正后按 0 分处理。"
    group = rec.archetype
    if group == "All Decks":
        reason = "尚未确定双主色，沿用全样本胜率"
    elif not t.pair_rate:
        reason = f"{group} 没有本牌实测胜率，沿用全样本值"
    else:
        reason = f"{group} 实测 {t.pair_rate:.2f}%"
        if not t.overall:
            reason += "，缺少全样本基准，直接采用色组胜率"
        elif t.samples is None:
            reason += "，样本量未知，直接采用色组胜率"
        else:
            n = t.samples
            weight = n / (n + PAIR_RATE_GAMES)
            reason += (f"（{n:,} 局）。保留与全样本差值的 {weight:.1%}"
                       f"〔{n:,} ÷ ({n:,} + {PAIR_RATE_GAMES:g})〕")
    if t.used_rate:
        reason += f"，计分胜率 {t.used_rate:.2f}%"
    reason += f"。修正后 {t.adjusted_points:.2f} 分。"
    return reason


def _cast(rec, t, subtotal):
    if t.pack == 1:
        why = "第 1 包不罚非主色"
    elif not t.pips:
        why = "没有主色以外的必付色费"
    elif t.guessed_cost:
        why = "缺少印刷费用，非主色按 1 个色费估计"
    elif t.pips >= 2:
        why = f"非主色费 {t.pips} 个，调色牌 {t.fixing} 张" + ("，不足 2 张" if t.fixing < 2 else "，已达 2 张")
    else:
        why = "有 1 个非主色费"
    return f"{why}。{subtotal:.3f} × {rec.cast_factor:g} = {subtotal * rec.cast_factor:.3f} 分。"


def _deck(rec, t):
    change = ""
    if t.raw_deck_value is not None:
        if t.raw_deck_value < 0:
            change = f"快速构筑原始增量 {t.raw_deck_value:.4g}。本牌可不入套，按 0 参与比较。"
        else:
            change = f"最佳快速构筑评分增量 {t.deck_value:+.4f}。"
    if t.deck_status:
        return change + t.deck_status + "，不加减分。"
    if t.deck_value is None:
        return "没有可用的套牌比较记录。"
    direction = "高于" if rec.deck_shift > 0 else "低于" if rec.deck_shift < 0 else "等于"
    step = (f"{t.deck_step:.3f}（初分标准差）" if t.score_spread
            else f"{t.deck_step:g}（初分相同，按 1 计算）")
    return (f"{change}该值{direction}包内 {t.deck_count} 种牌的平均增量 {t.deck_mean:+.4f}。"
            f"增量差 ÷ {t.deck_spread:.4g}（增量标准差）× {step}。")


def score_steps(rec: Recommendation) -> list[Step]:
    """Amounts come from the recommendation. Never infer an initial score by subtraction."""
    t = rec.score_trace
    result = f"{rec.contextual_score:.1f}"
    if t.initial is None:
        return [Step("最终推荐分", result, "这条推荐没有计算记录，无法还原各项加减分。")]
    if t.basic:
        why = "包内仅此一张，仍按基本地处理。" if "唯一可选项" in rec.reasoning else "本牌为基本地。"
        return [
            Step("基本地", "跳过", why + "直接将初分置零，基础分、色组、强牌和施放均不计入。"),
            Step("舍入后初分", f"{t.initial:.1f}", "基本地固定为 0 分。"),
            Step("套牌相对修正", _delta(rec.deck_shift), _deck(rec, t)),
            Step("最终推荐分", result, "基本地不参与套牌比较。"),
        ]

    source = "按平均选取顺位估算" if t.estimated else "全样本实测"
    wr = f"{source} {t.overall:.2f}%" if t.overall else "没有实测或估算值，按 0% 换算"
    unit = max(.1, t.global_std)
    base = (f"{wr}。环境均值 {t.global_mean:.2f}% 对应 50 分，"
            f"每相差 {unit:.2f} 个百分点增减 15 分，最低 0 分。")
    power = (f"相对包内均值 {t.pack_mean:.2f}%，本牌为 {t.z:+.6g} 个标准差"
             f"（{'沿用环境' if t.pack_fallback else '包内'}标准差 {t.pack_std:.2f}）。")
    power += "超过 0.5，按倍数 × 10 加分。" if rec.power_bonus else "未超过 0.5，不加分。"
    subtotal = t.adjusted_points + rec.power_bonus
    after = subtotal * rec.cast_factor
    initial = f"{t.initial:.1f}"
    combined = t.initial + rec.deck_shift
    sign = "−" if rec.deck_shift < 0 else "+"
    final = f"初分 {initial} {sign} {abs(rec.deck_shift):.4f} = {combined:.4f}，再舍入到一位小数。"
    if rec.contextual_score < 0:
        final += "套牌扣分超过初分，最终分可以为负。"
    elif rec.contextual_score > 100:
        final += "推荐分不设 100 分上限。"
    else:
        final += "推荐分不是胜率。"
    return [
        Step("全局基础分", f"{rec.base_points:.2f}", base),
        Step("色组与样本修正", _delta(rec.pair_delta), _pair(rec, t)),
        Step("包内强牌奖励", _delta(rec.power_bonus), power),
        Step(f"施放倍率  ×{rec.cast_factor:g}", _delta(after - subtotal), _cast(rec, t, subtotal)),
        Step("舍入后初分", initial, f"施放后 {after:.4f} 分，最低取 0，先舍入到一位小数。"),
        Step("套牌相对修正", _delta(rec.deck_shift), _deck(rec, t)),
        Step("最终推荐分", result, final),
    ]
