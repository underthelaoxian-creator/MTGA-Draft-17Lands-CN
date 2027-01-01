"""Local PD21 ranking. Card indices never cross expansion boundaries."""
from pathlib import Path
import re
import sys
import numpy as np
from scipy.special import erf, softmax

ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
MODELS = ("N21", "JEPA-D", "JEPA-BD")


def gelu(x):
    return x * 0.5 * (1 + erf(x * 0.7071067811865476))


def network(weights, model, x, pool):
    def get(name):
        return weights[model + "." + name]

    def linear(x, name):
        return x @ get(name + ".weight").T + get(name + ".bias")

    def norm(x, name):
        centered = x - x.mean(-1, keepdims=True)
        return (centered / np.sqrt((centered**2).mean(-1, keepdims=True) + 1e-5)
                * get(name + ".weight") + get(name + ".bias"))

    def block(x, name):
        def split(y):
            return y.reshape(len(y), 4, 16).transpose(1, 0, 2)
        a = norm(x, name + ".norm")
        q = split(linear(a, name + ".query"))
        k, v = map(split, np.split(linear(a, name + ".keys"), 2, axis=1))
        attention = softmax(q @ k.transpose(0, 2, 1) / 4, axis=-1)
        z = (attention @ v).transpose(1, 0, 2).reshape(len(x), 64)
        x = x + linear(z, name + ".proj")
        a = norm(x, name + ".ff.0")
        return x + linear(gelu(linear(a, name + ".ff.1")), name + ".ff.3")

    p = np.vstack([get("cls")[0], linear(pool, "pool")])
    summary = norm(block(p, "pblock")[:1], "poolnorm")
    c = block(linear(x, "card"), "cblock")
    z = np.hstack([c, np.broadcast_to(summary, c.shape)])
    return softmax(linear(gelu(linear(z, "score.0")), "score.2").ravel())


class Engine:
    def __init__(self, code, folder=ROOT / "ai-data"):
        if not re.fullmatch("[A-Z0-9]{3,5}", code):
            raise ValueError("等待识别系列")
        with np.load(folder / "models.npz", allow_pickle=False) as w:
            self.weights = dict(w)
        with np.load(folder / (code + ".npz"), allow_pickle=False) as a:
            self.width = int(a["width"])
            self.names = a["names"].tolist()
            self.by_name = {v: i for i, v in enumerate(self.names)}
            self.by_id = {str(v): i for i, v in enumerate(a["arena"]) if v > 0}
            self.stat = a["stat"]
            self.lift, self.cond, self.inside = a["lift"], a["cond"], a["inside"]
            self.index, self.tri = a["index"], a["tri"]
        self.color = self.stat[:, 14:19]
        self.mana = self.stat[:, 19:]
        self.match = np.where(self.stat[:, 9:10] > 0, self.mana, self.color)
        self.aff = (self.match @ self.match.T > 0).astype("f")

    def features(self, prev, packs, options):
        p = np.asarray(prev, dtype=int)
        c = np.asarray(options, dtype=int)
        b, t = divmod(len(p), self.width)
        if b >= 3 or t >= 8 or len(packs) != len(p) or len(c) < 2:
            raise ValueError("仅支持每包前八抓，需完整历史和至少两种候选")
        stat, color = self.stat, self.color
        votes = color[p].sum(0)
        mask = self.match[c]
        div = mask.sum(1).clip(1)
        second = np.sort(votes)[-2]
        cost = stat[:, 7]
        feats = [np.full(len(c), b), np.full(len(c), t), (c[:, None] == p).sum(1),
                 (cost[c, None] == cost[p]).sum(1), np.full(len(c), stat[p, 8].sum()),
                 np.full(len(c), second)]
        for metric in (votes, color[p].T @ stat[p, 4], color[p].T @ stat[p, 3],
                       self.mana[p].sum(0), color[p[:3]].sum(0)):
            val = mask @ metric / div
            feats.extend([val, val / (metric.max() + .001)])
        feats.extend([np.where(mask, votes, 100).min(1), (mask * (votes >= second)).sum(1) / div,
                      (mask * votes).max(1)])
        for j in (0, 2, 3, 4):
            y = stat[c, j]
            feats.extend([y-y.max(), y-y.mean(), (y[:, None] < y).sum(1)])
        x = np.column_stack([stat[c, :14], *feats, stat[c, 14:]]).astype("f")

        def co(matrix):
            if not len(p):
                return np.zeros((len(c), 5), "f")
            z = matrix[c[:, None], p]
            return np.column_stack([z.mean(1), z.max(1), z.min(1), z[:, :3].mean(1),
                                    (z * stat[p, 2]).mean(1)])

        hist = np.zeros((len(c), 88), "f")
        for j, pack in enumerate(packs):
            passed = list(pack)
            passed.remove(p[j])
            if not passed:
                continue
            slot = j // self.width * 14 + j % self.width
            for offset, matrix in ((0, self.aff), (42, self.lift)):
                scores = matrix[c[:, None], passed] * stat[passed, 2]
                if j % self.width < 14:
                    hist[:, slot + offset] = scores.max(1).clip(min=0)
                hist[:, -4 + offset // 42] += scores.sum(1) / len(p)
            hist[:, -2] += (c[:, None] == passed).sum(1)
        hist[:, -1] = len(p)
        tri = np.zeros((len(c), 5), "f")
        if len(p) >= 2:
            i, j = np.triu_indices(len(p), 1)
            r = self.index[p[i], p[j]]
            z = self.tri[r, c[:, None]]
            n = max(1, int((r > 0).sum()))
            tri = np.column_stack([z.sum(1)/n, z.max(1), z.min(1), (z > 0).sum(1)/n,
                                   z.clip(min=0).sum(1)/n])
        return np.column_stack([x, co(self.lift), co(self.cond), hist, tri, co(self.inside)]).astype("f")

    def predict(self, prev, packs, options):
        x = self.features(prev, packs, options)
        mu, sd = self.weights["mean"], self.weights["scale"]
        cols = list(range(14)) + list(range(45, 55))
        pool = ((self.stat[list(prev)] - mu[cols]) / sd[cols]).clip(-6, 6)
        x = ((x - mu) / sd).clip(-6, 6)
        result = {k: network(self.weights, k, x, pool) for k in MODELS}
        if not all(np.isfinite(v).all() for v in result.values()):
            raise ValueError("模型输出异常")
        return result
