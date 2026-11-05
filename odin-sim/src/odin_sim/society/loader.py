"""把 person_model.csv 装成居民。

原始列全部留在 ``Persona.raw``。初始意见、情绪和信任只在三个地方取值：
单元格里已经写了的数，或由种子抽出的分布。职业、性别、年龄、地区不参与这次抽样。
画像影响固执度和信任阈值时，必须打开 ``trait_influence.enabled`` 并给出非零系数。
"""

import csv
from pathlib import Path
from types import MappingProxyType

import numpy as np

from .behavior import Behavior
from .persona import BIG5_KEYS, REQUIRED_COLUMNS, VALUE_KEYS, Persona
from .resident import Resident
from .state import AgentState

PROFILES = ("centered", "wide", "polarized")
STREAM_NAMES = ("opinion", "affect", "network", "dynamics")


def open_streams(seed):
    """从一个种子拆出四条互不干扰的随机流。

    顺序固定为意见、情绪/信任、网络、动力学。只改其中一项配置时，
    另外三项的随机数不会跟着错位。
    """
    children = np.random.SeedSequence(int(seed)).spawn(len(STREAM_NAMES))
    return {
        name: np.random.default_rng(child)
        for name, child in zip(STREAM_NAMES, children)
    }


def _blank(value):
    return value is None or str(value).strip() == ""


def _require_columns(fieldnames):
    missing = [c for c in REQUIRED_COLUMNS if c not in fieldnames]
    if missing:
        raise ValueError(f"person_model 缺少列 {missing}")


def _as_unit(value, agent_id, column):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{agent_id} 的 {column}={value!r} 不是数字") from exc
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"{agent_id} 的 {column}={number} 不在 [0, 1]")
    return number


def _parse_vector(text, n, low, high, agent_id, column):
    parts = [p.strip() for p in str(text).replace(";", ",").split(",") if p.strip()]
    if len(parts) != n:
        raise ValueError(f"{agent_id} 的 {column} 需要 {n} 个逗号分隔的数，收到 {text!r}")
    try:
        values = np.array([float(p) for p in parts], dtype=float)
    except ValueError as exc:
        raise ValueError(f"{agent_id} 的 {column}={text!r} 含有非数字") from exc
    if np.any((values < low) | (values > high)):
        raise ValueError(f"{agent_id} 的 {column} 必须落在 [{low}, {high}]")
    return values


def sample_opinions(n, n_dims, rng, profile):
    """抽一批初始意见。调用方不传入任何人口属性。"""
    if profile not in PROFILES:
        raise ValueError(f"opinion_init.profile 必须是 {PROFILES} 之一，收到 {profile!r}")
    if profile == "centered":
        drawn = rng.normal(0.0, 0.25, size=(n, n_dims))
    elif profile == "wide":
        drawn = rng.uniform(-0.8, 0.8, size=(n, n_dims))
    else:
        signs = rng.choice(np.array([-1.0, 1.0]), size=(n, n_dims))
        drawn = signs * rng.normal(0.7, 0.08, size=(n, n_dims))
    return np.clip(drawn, -1.0, 1.0)


def _population_means(personas):
    means = {}
    for key in BIG5_KEYS:
        means[f"big5_{key}"] = float(np.mean([p.big5[key] for p in personas]))
    for key in VALUE_KEYS:
        means[f"value_{key}"] = float(np.mean([p.values[key] for p in personas]))
    return means


def derive_behavior(persona, cfg, means):
    """由配置给出行为参数。``enabled`` 为假时忽略系数，全体共用基线。"""
    dyn = cfg["dynamics"]
    trait = dyn["trait_influence"]
    stubbornness = float(trait["base_stubbornness"])
    confidence = float(trait["base_confidence"])
    epsilon = float(dyn["epsilon"])
    if trait.get("enabled"):
        stubbornness += float(trait["stubbornness_conscientiousness"]) * (
            persona.big5["C"] - means["big5_C"]
        )
        stubbornness += float(trait["stubbornness_tradition"]) * (
            persona.values["tradition"] - means["value_tradition"]
        )
        epsilon += float(trait["epsilon_openness"]) * (persona.big5["O"] - means["big5_O"])
        if "confidence_neuroticism" in trait:
            confidence += float(trait["confidence_neuroticism"]) * (
                persona.big5["N"] - means["big5_N"]
            )
    return Behavior(
        stubbornness=float(np.clip(stubbornness, 0.0, 1.0)),
        confidence=float(np.clip(confidence, 0.0, 1.0)),
        epsilon=float(np.clip(epsilon, 0.0, 2.0)),
    )


def _persona_from_row(row):
    agent_id = str(row["id"]).strip()
    if not agent_id:
        raise ValueError("存在空的 id")
    try:
        age = int(float(row["age"]))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{agent_id} 的 age={row['age']!r} 不是整数") from exc
    if not 0 < age < 120:
        raise ValueError(f"{agent_id} 的 age={age} 超出可接受范围")
    big5 = {key: _as_unit(row[f"big5_{key}"], agent_id, f"big5_{key}") for key in BIG5_KEYS}
    values = {key: _as_unit(row[f"value_{key}"], agent_id, f"value_{key}") for key in VALUE_KEYS}
    total = sum(values.values())
    if not 0.95 <= total <= 1.05:
        raise ValueError(f"{agent_id} 的十个价值观之和为 {total:.4f}，应接近 1")
    identity = str(row["identity_tag"]).strip()
    region = str(row["region"]).strip()
    if not identity or not region:
        raise ValueError(f"{agent_id} 的 identity_tag 和 region 不能为空")
    raw = MappingProxyType({k: "" if v is None else str(v) for k, v in row.items()})
    return Persona(
        agent_id=agent_id,
        age=age,
        gender=str(row["gender"]).strip(),
        education=str(row["education"]).strip(),
        occupation=str(row["occupation"]).strip(),
        region=region,
        big5=MappingProxyType(big5),
        values=MappingProxyType(values),
        identity_tag=identity,
        raw=raw,
    )


def load_person_model(path, cfg, seed):
    """读取 csv，返回按文件顺序排列的居民。``seed`` 只决定空白初始状态。"""
    path = Path(path)
    n_dims = int(cfg["dynamics"]["n_dims"])
    profile = cfg["opinion_init"]["profile"]
    emotion_low = float(cfg["affect_init"]["emotion_low"])
    emotion_high = float(cfg["affect_init"]["emotion_high"])
    trust_low = float(cfg["affect_init"]["trust_low"])
    trust_high = float(cfg["affect_init"]["trust_high"])
    if emotion_low > emotion_high or trust_low > trust_high:
        raise ValueError("affect_init 的下界不能高于上界")

    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} 没有表头")
        _require_columns(reader.fieldnames)
        rows = list(reader)
    if not rows:
        raise ValueError(f"{path} 没有任何居民")

    personas = [_persona_from_row(row) for row in rows]
    ids = [p.agent_id for p in personas]
    if len(ids) != len(set(ids)):
        raise ValueError("person_model 的 id 有重复")

    streams = open_streams(seed)
    opinion_rng = streams["opinion"]
    affect_rng = streams["affect"]
    sampled = sample_opinions(len(rows), n_dims, opinion_rng, profile)
    emotions = affect_rng.uniform(emotion_low, emotion_high, size=len(rows))
    trusts = affect_rng.uniform(trust_low, trust_high, size=len(rows))

    means = _population_means(personas)
    attention = np.full(n_dims, 1.0 / n_dims)
    residents = []
    for index, (persona, row) in enumerate(zip(personas, rows)):
        if _blank(row["init_stance"]):
            opinions = sampled[index]
        else:
            opinions = _parse_vector(row["init_stance"], n_dims, -1.0, 1.0, persona.agent_id, "init_stance")
        if _blank(row["init_emotion"]):
            emotion = float(np.clip(emotions[index], -1.0, 1.0))
        else:
            emotion = float(_parse_vector(row["init_emotion"], 1, -1.0, 1.0, persona.agent_id, "init_emotion")[0])
        if _blank(row["init_trust"]):
            trust = float(np.clip(trusts[index], 0.0, 1.0))
        else:
            trust = float(_parse_vector(row["init_trust"], 1, 0.0, 1.0, persona.agent_id, "init_trust")[0])
        state = AgentState(
            opinions=opinions,
            opinions_init=opinions,
            emotion=emotion,
            trust=trust,
            attention=attention,
        )
        residents.append(Resident(persona, state, derive_behavior(persona, cfg, means)))
    return residents
