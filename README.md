# 私募产品筛选工具（Excel 首版）

该工具用于读取手动导出的 Excel，对私募产品进行字段自动识别、策略筛选和综合评分，并输出新的结果文件。

## 功能

- 读取 Excel 原始数据
- 自动识别字段：
  - 产品名称
  - 管理人
  - 策略类型
  - 近一年收益
  - 最大回撤
  - 夏普比率
  - 成立时间
  - 规模
- 筛选策略类型包含“量化宏观”或“宏观”的产品
- 计算综合评分（收益、回撤、夏普、成立时间）
- 输出前五产品
- 生成包含多个工作表的新 Excel：
  - 原始数据
  - 筛选后数据
  - 前五产品
  - 评分说明

## 项目结构

```
.
├── README.md
├── requirements.txt
├── src/
│   └── screener.py
└── output/
```

## 安装依赖

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## 运行方式

```bash
python src/screener.py --input /path/to/your/input.xlsx --output output/screened_products.xlsx
```

如果不指定 `--output`，默认输出到：

```text
output/screened_products.xlsx
```

## 评分逻辑（默认权重）

- 近一年收益：40%（越高越好）
- 最大回撤：25%（越低越好）
- 夏普比率：25%（越高越好）
- 存续期：10%（成立时间过短降权）

