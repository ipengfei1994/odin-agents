"""M01 配置加载与校验异常。"""


class ConfigError(Exception):
    """配置相关错误基类。"""


class ConfigFileNotFoundError(ConfigError):
    """配置文件不存在。"""


class ConfigParseError(ConfigError):
    """配置文件格式错误或无法解析。"""


class ConfigValidationError(ConfigError):
    """配置缺少必要字段或字段值非法。"""


class ConfigReferenceError(ConfigError):
    """配置之间的引用关系不一致（如维度 Schema 与意见配置不匹配）。"""
