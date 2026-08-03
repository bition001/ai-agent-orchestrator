"""内置流水线注册表。新增流水线时在这里注册即可被 CLI 发现。"""
from . import short_drama

PIPELINES = {
    short_drama.NAME: short_drama,
}