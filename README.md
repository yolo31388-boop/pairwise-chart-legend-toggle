# pairwise-chart-legend-toggle

## 领域

应用开发

## 主题

图表图例切换与坐标轴重算

## 说明

轴域按可见序列、动画按状态快照、导出按当前状态。

## 目录

- `web/__init__.py`
- `web/legendtoggle.py`：15 个待实现函数，当前全部抛出 `NotImplementedError`
- `tests/test_legendtoggle.py`：15 个参数化用例
- `conftest.py`：把仓库根目录加入 `sys.path`

## 运行

```bash
python -m pytest -q
```

初始状态：15 个用例全部失败。
