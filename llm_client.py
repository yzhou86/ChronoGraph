"""
千问API调用模块（DashScope官方SDK）
"""
import json
import re
from http import HTTPStatus

import dashscope
from dashscope import Generation

from config import DASHSCOPE_BASE_HTTP_API_URL, QWEN_API_KEY, QWEN_MODEL

# 可选地域网关配置（官方SDK支持）
if DASHSCOPE_BASE_HTTP_API_URL:
    dashscope.base_http_api_url = DASHSCOPE_BASE_HTTP_API_URL

# 默认API Key（也可在调用时显式传入 api_key）
if QWEN_API_KEY:
    dashscope.api_key = QWEN_API_KEY


SYSTEM_PROMPT = """你是知识图谱专家，请从《东周列国志》文本中全面提取实体和关系。

## 提取要求

### 实体类型及属性
1. 人物: name, alias(别名), title(官职), gender, description(简介), family(家庭), faction(派系)
2. 国家: name, ruler(君主), capital(都城), description, status
3. 地点: name, type(类型), location(位置), description, significance(意义)
4. 事件: name, time(时间), location, participants(参与者), cause(起因), process(经过), result(结果), significance
5. 官职: name, rank(品级), duties(职责), holder(担任者)
6. 物品: name, type, description, owner, significance

### 关系类型
家庭: 父子、母子、兄弟、夫妻、祖孙
政治: 君臣、任职于、辅佐、冤杀、流放
社会: 朋友、敌对、同盟
空间: 出生于、居住于、发生于、属于
事件: 参与、导致、引发

## 输出格式
{
  "entities": [
    {"name": "名称", "type": "类型", "attributes": {"key": "value"}}
  ],
  "relations": [
    {"head": "头实体", "relation": "关系", "tail": "尾实体", "attributes": {"time": "时间", "description": "描述"}}
  ]
}

## 重要
- 仅输出JSON，不要输出任何额外解释文本
- 只抽取文本中明确出现或可直接确认的信息，不要臆造
"""


def _extract_content_from_response(response) -> str:
    """从DashScope响应中提取文本内容"""
    try:
        return response.output.choices[0].message.content or ""
    except Exception:
        return ""


def _normalize_result(result: dict) -> dict:
    if not isinstance(result, dict):
        return {"entities": [], "relations": []}

    entities = []
    for entity in result.get("entities", []):
        if not isinstance(entity, dict):
            continue
        name = str(entity.get("name", "")).strip()
        if not name:
            continue
        entity_type = str(entity.get("type", "Unknown")).strip() or "Unknown"
        attributes = entity.get("attributes", {})
        if not isinstance(attributes, dict):
            attributes = {}
        entities.append({
            "name": name,
            "type": entity_type,
            "attributes": attributes,
        })

    relations = []
    for rel in result.get("relations", []):
        if not isinstance(rel, dict):
            continue
        head = str(rel.get("head", "")).strip()
        relation = str(rel.get("relation", "")).strip()
        tail = str(rel.get("tail", "")).strip()
        if not head or not relation or not tail:
            continue
        attributes = rel.get("attributes", {})
        if not isinstance(attributes, dict):
            attributes = {}
        relations.append({
            "head": head,
            "relation": relation,
            "tail": tail,
            "attributes": attributes,
        })

    return {"entities": entities, "relations": relations}


def extract_triples(text: str, chapter_num: int = 1) -> dict:
    """
    使用DashScope官方SDK提取增强版三元组
    """
    if not QWEN_API_KEY:
        print("    [LLM] 未配置 QWEN_API_KEY/DASHSCOPE_API_KEY，请先设置 .env")
        return {"entities": [], "relations": [], "chapter": chapter_num}

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"待分析文本：\n{text}"},
    ]

    try:
        print(f"    [LLM] 调用DashScope API中... (文本长度: {len(text)})")
        response = Generation.call(
            model=QWEN_MODEL,
            messages=messages,
            temperature=0,
            result_format="message",
            api_key=QWEN_API_KEY,
        )

        if response.status_code == HTTPStatus.OK:
            content = _extract_content_from_response(response)
            print(f"    [LLM] 返回内容长度: {len(content)} 字符")
            parsed = parse_json_response(content)
            result = _normalize_result(parsed)
            result["chapter"] = chapter_num
            print(
                f"    [LLM] 解析结果: {len(result.get('entities', []))} 实体, "
                f"{len(result.get('relations', []))} 关系"
            )
            return result

        print(f"    [LLM] API调用失败: {response.code} - {response.message}")
        return {"entities": [], "relations": [], "chapter": chapter_num}

    except Exception as e:
        print(f"    [LLM] 提取出错: {e}")
        return {"entities": [], "relations": [], "chapter": chapter_num}


def parse_json_response(content: str) -> dict:
    """
    解析API返回的JSON内容
    """
    print(f"    [解析] 开始解析，内容前200字符: {content[:200]}")

    # 尝试直接解析
    try:
        result = json.loads(content)
        print("    [解析] 直接解析成功")
        return result
    except Exception as e:
        print(f"    [解析] 直接解析失败: {e}")

    # 尝试提取```json```代码块
    json_block = re.search(r"```json\s*([\s\S]*?)\s*```", content)
    if json_block:
        try:
            result = json.loads(json_block.group(1))
            print("    [解析] JSON代码块解析成功")
            return result
        except Exception as e:
            print(f"    [解析] JSON代码块解析失败: {e}")

    # 尝试提取{}块 - 从第一个{到最后一个}
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1:
        try:
            result = json.loads(content[start : end + 1])
            print("    [解析] 大括号提取解析成功")
            return result
        except Exception as e:
            print(f"    [解析] 大括号提取解析失败: {e}")

    print("    [解析] 所有解析方式都失败，返回空结果")
    return {"entities": [], "relations": []}


def split_text(text: str, max_length: int = 3000) -> list:
    """
    将长文本分段，保持语义完整性
    """
    paragraphs = text.split("\n")
    segments = []
    current_segment = ""

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        if len(current_segment) + len(para) + 1 <= max_length:
            current_segment += para + "\n"
        else:
            if current_segment:
                segments.append(current_segment.strip())
            current_segment = para + "\n"

    if current_segment:
        segments.append(current_segment.strip())

    return segments


if __name__ == "__main__":
    test_text = "宣王乃停辇而听之。宣王问曰：此语何人所造？幼儿战惧不言。"
    result = extract_triples(test_text)
    print(json.dumps(result, ensure_ascii=False, indent=2))
