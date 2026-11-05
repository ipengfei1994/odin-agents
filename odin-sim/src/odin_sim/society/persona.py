"""稳定画像。加载后不随仿真步改变。

人口属性、大五人格和价值观只回答“这个人是谁”。它们不生成初始意见。
职业、性别、年龄若要影响信息处理，必须走 ``dynamics.trait_influence`` 里写明的系数；
系数默认为 0，表示先记录、不进入更新方程。这是可关闭的模型假设，不是心理学结论。
"""

from dataclasses import dataclass
from types import MappingProxyType

BIG5_KEYS = ("O", "C", "E", "A", "N")
VALUE_KEYS = (
    "self_direction",
    "stimulation",
    "hedonism",
    "achievement",
    "power",
    "security",
    "conformity",
    "tradition",
    "benevolence",
    "universalism",
)

# person_model.csv 的列名。多出来的列保留在 Persona.raw，不拒绝。
BIG5_COLUMNS = tuple(f"big5_{k}" for k in BIG5_KEYS)
VALUE_COLUMNS = tuple(f"value_{k}" for k in VALUE_KEYS)
REQUIRED_COLUMNS = (
    "id",
    "age",
    "gender",
    "education",
    "occupation",
    "region",
    *BIG5_COLUMNS,
    *VALUE_COLUMNS,
    "identity_tag",
    "init_stance",
    "init_emotion",
    "init_trust",
)


@dataclass(frozen=True)
class Persona:
    agent_id: str
    age: int
    gender: str
    education: str
    occupation: str
    region: str
    big5: MappingProxyType
    values: MappingProxyType
    identity_tag: str
    raw: MappingProxyType
