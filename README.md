<div align="center">

# 东周列国志知识图谱

**让古籍叙事从“可读”走向“可计算”**

基于 **Qwen（DashScope）+ Neo4j + Flask + Vis.js** 的中文古籍知识图谱抽取、入库与可视化系统。  
面向《东周列国志》，提供回目级抽取、图谱检索、交互分析与工程化重试能力。

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Flask](https://img.shields.io/badge/Flask-3.x-black)
![Neo4j](https://img.shields.io/badge/Neo4j-5.x-008CC1)
![DashScope](https://img.shields.io/badge/LLM-Qwen%20DashScope-orange)
![Status](https://img.shields.io/badge/Status-Active-success)
![License](https://img.shields.io/badge/License-MIT-green)

</div>

<p align="center">
  <img src="data/page.png" alt="东周列国志知识图谱页面预览" width="92%" />
</p>
<p align="center"><em>图谱探索界面预览</em></p>

---

## 导览

- [项目定位](#项目定位)
- [能力全景](#能力全景)
- [系统架构](#系统架构)
- [3 分钟快速开始](#3-分钟快速开始)
- [生产级抽取工作流](#生产级抽取工作流)
- [Web 与 API](#web-与-api)
- [数据契约](#数据契约)
- [目录结构](#目录结构)
- [常见问题](#常见问题)
- [路线图](#路线图)
- [贡献指南](#贡献指南)
- [许可证](#许可证)

---

## 项目定位

本项目聚焦一个明确问题：把长篇中文叙事文本转换为可查询、可追溯、可视化的知识网络。

核心目标：

- 自动抽取人物、国家、地点、事件、官职、物品、组织等实体；
- 自动抽取实体间关系，并保留回目维度（`chapter`）；
- 形成 JSON 档案与 Neo4j 图数据库双存储；
- 提供中文 Web 端图谱探索与实体详情分析能力。

典型使用场景：

- 数字人文与古籍结构化研究；
- 历史叙事知识库构建；
- 知识图谱课程演示；
- LLM 信息抽取流程评估与优化。

---

## 能力全景

### 1) 抽取层

- DashScope 官方 SDK 接入 Qwen 模型；
- 长文本自动分段抽取；
- 段级空结果重试，降低长请求失败率；
- 支持指定回目批处理（`--chapters`）。

### 2) 工程层

- 断点续跑（`extract_progress.json`）；
- 失败回目自动回补；
- 质量报告输出（`extract_quality_report.json`）；
- Neo4j 不可用时自动回退 JSON 数据源。

### 3) 应用层

- 默认首屏仅加载第 1 回，避免全量卡顿；
- 回目范围查询 + 关键词查询；
- 节点类型颜色图例与点击过滤；
- 节点详情面板（属性 + 入/出关系 + 回目信息）。

---

## 系统架构

```mermaid
flowchart LR
    A[原始文本 data/东周列国志] --> B[batch_extract.py]
    B --> C[llm_client.py<br/>DashScope Qwen]
    C --> B
    B --> D[data/graph/chapter_XXX.json]
    B --> E[(Neo4j)]
    D --> F[app.py / Flask API]
    E --> F
    F --> G[Vis.js 中文图谱前端]
```

---

## 3 分钟快速开始

### 1) 安装依赖

```bash
pip install -r requirements.txt
```

### 2) 配置环境变量

Windows：

```bash
copy .env.example .env
```

Linux/macOS：

```bash
cp .env.example .env
```

编辑 `.env`：

```env
# 二选一（推荐直接使用 QWEN_API_KEY）
QWEN_API_KEY=your-qwen-api-key
# DASHSCOPE_API_KEY=your-qwen-api-key

QWEN_MODEL=qwen-plus
# 可选：国际站等网关
# DASHSCOPE_BASE_HTTP_API_URL=https://dashscope-intl.aliyuncs.com/api/v1

NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=12345678
```

### 3) 启动应用

```bash
python app.py
```

访问：`http://localhost:5000`

Windows 也可使用重启脚本：

```bash
restart_app.bat
```

---

## 生产级抽取工作流

### 推荐批处理命令

```bash
python batch_extract.py --chapters 6,7,10 --no-skip --delay 2 --max-retries 1 --segment-retries 1 --no-auto-backfill
```

### 常用参数速查

| 参数 | 说明 | 默认值 |
|---|---|---|
| `--start` | 起始回目 | `6` |
| `--end` | 结束回目 | `108` |
| `--chapters` | 指定回目列表（逗号分隔） | - |
| `--delay` | 回目间隔秒数 | `20` |
| `--no-skip` | 不跳过已完成回目 | `false` |
| `--retry-failed` | 仅重试失败回目 | `false` |
| `--max-retries` | 单回最大重试次数 | `2` |
| `--retry-delay` | 回目重试间隔秒数 | `10` |
| `--min-total` | 质量门槛（实体+关系最小值） | `1` |
| `--no-auto-backfill` | 禁用失败回补 | `false` |
| `--segment-max-len` | 单段最大字符数 | `3000` |
| `--segment-retries` | 单段空结果重试次数 | `1` |
| `--segment-retry-delay` | 段重试间隔秒数 | `5` |

### 过程产物

- 回目 JSON：`data/graph/chapter_XXX.json`
- 进度文件：`data/graph/extract_progress.json`
- 质量报告：`data/graph/extract_quality_report.json`
- 若 Neo4j 可用：抽取后自动同步写入图数据库。

### 单回调试（轻量）

```bash
python extract_single.py 6
```

说明：`extract_single.py` 用于快速调试单回流程，批量任务建议统一使用 `batch_extract.py`。

---

## Web 与 API

### 前端能力

- 中文界面；
- 回目范围检索；
- 类型图例筛选（点击开关）；
- 节点详情右侧面板；
- 默认首屏仅加载第 1 回，避免初始渲染过重。

### HTTP API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/` | 前端页面 |
| `GET` | `/api/stats` | 数据源状态、统计与可用回目 |
| `GET` | `/api/chapters?start=1&end=1` | 按回目范围获取图数据 |
| `GET` | `/api/all` | 获取全量图数据 |
| `GET` | `/api/search?q=关键词&start=1&end=34` | 关键词检索（`q` 为空时等价回目查询） |
| `GET` | `/api/entity/<name>` | 实体详情（属性 + 入/出关系） |

---

## 数据契约

为保障按回目检索准确性，所有节点与关系都应带有回目维度：

- 实体：`attributes.first_chapter`（首次出现回目）；
- 关系：顶层 `chapter`（关系出现回目）。

示例：

```json
{
  "chapter": 34,
  "chapter_name": "第三十四回",
  "entities": [
    {
      "name": "重耳",
      "type": "人物",
      "attributes": {
        "alias": "公子重耳",
        "first_chapter": 34
      }
    }
  ],
  "relations": [
    {
      "head": "重耳",
      "relation": "流亡",
      "tail": "齐国",
      "chapter": 34,
      "attributes": {
        "time": "在外流亡期间"
      }
    }
  ]
}
```

---

## 目录结构

```text
history-graph/
├── app.py                      # Flask + 可视化页面
├── batch_extract.py            # 批量抽取主脚本（推荐）
├── extract_single.py           # 单回调试脚本
├── llm_client.py               # DashScope/Qwen 调用与解析
├── db_client.py                # Neo4j 读写封装
├── neo4j_manager.py            # Neo4j 自动检查/启动
├── config.py                   # 环境变量与路径配置
├── restart_app.bat             # Windows 一键重启 app
├── .env.example                # 环境变量模板
├── requirements.txt            # 项目依赖
├── data/
│   ├── 东周列国志/             # 原始回目文本
│   └── graph/                  # 抽取产物、进度、质量报告
└── output/                     # 预留目录（历史用途）
```

---

## 常见问题

### 页面卡顿或加载慢

- 保持默认首屏第 1 回加载策略；
- 优先使用回目范围查询，而非全量加载；
- 查询时按回目逐步扩大范围。

### 抽取结果偏少或为空

- 检查 `.env` 中 API Key 是否有效；
- 调高 `--max-retries` 与 `--segment-retries`；
- 使用 `--retry-failed` 仅补跑失败回目。

### Neo4j 连接失败

- 检查 `NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD`；
- 确保本地 Neo4j 服务已启动；
- 系统会自动回退 JSON 数据源，前端仍可浏览。

---

## 路线图

- [ ] 自动化测试（抽取质量、API、前端交互）
- [ ] 跨回目实体融合与关系去重策略增强
- [ ] 图谱导出能力（CSV / GraphML / Cypher）
- [ ] 提示词模板配置化与评测基线
- [ ] Docker Compose 一键部署

---

## 贡献指南

欢迎提交 Issue 与 Pull Request。

建议流程：

1. Fork 仓库并创建功能分支；
2. 修改代码与文档，保持 UTF-8 编码；
3. 本地验证关键流程（抽取、API、前端）；
4. 提交 PR，附上变更动机、影响范围、验证结果。

---

## 许可证

本项目采用 MIT License。
