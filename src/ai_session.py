"""A scanner snapshot is immutable during inference. Only local, pseudonymous logs."""
import hashlib
import json
import os
from pathlib import Path
import re
from .draft_ai import Engine, ROOT

REVIEWS = ROOT / "ai-reviews"


def snapshot(scanner):
    with scanner.lock:
        code, event = scanner.retrieve_current_limited_event()
        pk, pi = scanner.retrieve_current_pack_and_pick()
        packs = {(r["Pack"], r["Pick"]): tuple(map(str, r["Cards"]))
                 for r in scanner.retrieve_draft_history()}
        picks = tuple(map(str, scanner.taken_cards))
        uid = scanner.current_draft_id or scanner.current_transaction_id or scanner.draft_start_time
        if not uid:
            uid = repr(packs.get((1, 1)))
        token = hashlib.sha256(str(uid).encode()).hexdigest()[:16]
        kind = (event, scanner.cards_per_pick, scanner.number_of_players)
    return code, kind, pk, pi, token, packs, picks


def resolve(engine, arena, fallback):
    if arena in engine.by_id:
        return engine.by_id[arena]
    name = fallback.get(arena, "")
    if name in engine.by_name:
        return engine.by_name[name]
    raise ValueError("无法识别卡牌 " + arena + "，请检查系列数据")


def evaluate(engine, pk, pi, packs, picks, fallback):
    width = engine.width
    end = (pk - 1) * width + pi - 1
    if not (1 <= pk <= 3 and 1 <= pi <= width) or len(picks) < end:
        raise ValueError("历史选牌不完整，等待日志同步")
    if len(picks) > end:
        raise ValueError("本抓已完成，等待下一包牌")
    if pi > 8:
        raise ValueError("包尾仅记录，不推荐")
    history, prev = [], []
    for j in range(end + 1):
        b, t = divmod(j, width)
        pack = packs.get((b+1, t+1), ())
        if len(pack) != width-t:
            raise ValueError(f"第{b+1}包第{t+1}抓记录不完整")
        cards = [resolve(engine, card, fallback) for card in pack]
        if j < end:
            choice = resolve(engine, picks[j], fallback)
            if choice not in cards:
                raise ValueError("选牌与牌包不匹配，等待日志同步")
            history.append(cards)
            prev.append(choice)
    options = list(dict.fromkeys(cards))
    probs = engine.predict(prev, history, options)
    return {name: sorted([[engine.names[i], float(p)] for i, p in zip(options, values)],
                         key=lambda row: -row[1]) for name, values in probs.items()}


def write_json(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


class Session:
    def __init__(self, folder=REVIEWS):
        self.folder = folder
        self.engine = None
        self.code = None

    def update(self, state, fallback, shown):
        code, kind, pk, pi, token, packs, picks = state
        if not pk or not pi or not re.fullmatch("[A-Z0-9]{3,5}", code or ""):
            return "等待轮抽", None, None
        if kind != ("PremierDraft", 1, 8):
            return "AI 仅适用八人单抓 PremierDraft", None, None
        if self.code != code:
            self.engine = Engine(code)
            self.code = code
        engine = self.engine
        def name(v):
            return engine.names[engine.by_id[v]] if v in engine.by_id else fallback.get(v, v)
        path = self.folder / f"{code}-{token}.json"
        log = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"series": code, "turns": {}}
        log["picks"] = list(map(name, picks))
        log["packs"] = {f"{b}-{t}": list(map(name, cards)) for (b,t), cards in packs.items()}
        for key, turn in log["turns"].items():
            j = turn["position"]
            if j < len(picks):
                turn["choice"] = name(picks[j])
        key = f"{pk}-{pi}"
        try:
            result = evaluate(engine, pk, pi, packs, picks, fallback)
            log["turns"].setdefault(key, dict(position=len(picks), probabilities=result, initial_model=shown))
            message = f"{code} · 第{pk}包 第{pi}抓"
        except ValueError as exc:
            message, result = str(exc), None
        write_json(path, log)
        return message, result, path
