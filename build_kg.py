"""
知识图谱构建主程序 - 批量提取所有回目
"""
import os
import json
import re
import time
from llm_client import extract_triples, split_text
from db_client import Neo4jClient
from config import DATA_DIR, GRAPH_OUTPUT_DIR

# 中文数字映射
CHINESE_NUMS = {
    1: "第一回", 2: "第二回", 3: "第三回", 4: "第四回", 5: "第五回",
    6: "第六回", 7: "第七回", 8: "第八回", 9: "第九回", 10: "第十回",
    11: "第十一回", 12: "第十二回", 13: "第十三回", 14: "第十四回",
    15: "第十五回", 16: "第十六回", 17: "第十七回", 18: "第十八回",
    19: "第十九回", 20: "第二十回", 21: "第二十一回", 22: "第二十二回",
    23: "第二十三回", 24: "第二十四回", 25: "第二十五回", 26: "第二十六回",
    27: "第二十七回", 28: "第二十八回", 29: "第二十九回", 30: "第三十回",
    31: "第三十一回", 32: "第三十二回", 33: "第三十三回", 34: "第三十四回",
    35: "第三十五回", 36: "第三十六回", 37: "第三十七回", 38: "第三十八回",
    39: "第三十九回", 40: "第四十回", 41: "第四十一回", 42: "第四十二回",
    43: "第四十三回", 44: "第四十四回", 45: "第四十五回", 46: "第四十六回",
    47: "第四十七回", 48: "第四十八回", 49: "第四十九回", 50: "第五十回",
    51: "第五十一回", 52: "第五十二回", 53: "第五十三回", 54: "第五十四回",
    55: "第五十五回", 56: "第五十六回", 57: "第五十七回", 58: "第五十八回",
    59: "第五十九回", 60: "第六十回", 61: "第六十一回", 62: "第六十二回",
    63: "第六十三回", 64: "第六十四回", 65: "第六十五回", 66: "第六十六回",
    67: "第六十七回", 68: "第六十八回", 69: "第六十九回", 70: "第七十回",
    71: "第七十一回", 72: "第七十二回", 73: "第七十三回", 74: "第七十四回",
    75: "第七十五回", 76: "第七十六回", 77: "第七十七回", 78: "第七十八回",
    79: "第七十九回", 80: "第八十回", 81: "第八十一回", 82: "第八十二回",
    83: "第八十三回", 84: "第八十四回",
    85: "第八十五回", 86: "第八十六回", 87: "第八十七回", 88: "第八十八回",
    89: "第八十九回", 90: "第九十回", 91: "第九十一回", 92: "第九十二回",
    93: "第九十三回", 94: "第九十四回", 95: "第九十五回", 96: "第九十六回",
    97: "第九十七回", 98: "第九十八回", 99: "第九十九回", 100: "第一百回",
    101: "第一百零一回", 102: "第一百零二回", 103: "第一百零三回", 104: "第一百零四回",
    105: "第一百零五回", 106: "第一百零六回", 107: "第一百零七回", 108: "第一百零八回"
}

def read_chapter(chapter_num: int) -> str:
    """读取指定回目的文本"""
    chapter_name = CHINESE_NUMS.get(chapter_num)
    if not chapter_name:
        print(f"无效的回目编号: {chapter_num}")
        return ""

    file_path = os.path.join(DATA_DIR, chapter_name, "text.txt")
    if not os.path.exists(file_path):
        print(f"文件不存在: {file_path}")
        return ""

    with open(file_path, 'r', encoding='utf-8') as f:
        return f.read()

def clean_text(text: str) -> str:
    """清理文本"""
    text = re.sub(r'<[^>]+>', '', text)  # 移除HTML标签
    text = re.sub(r'^\d+\s*', '', text, flags=re.MULTILINE)  # 移除行号
    return text.strip()

def process_chapter(chapter_num: int, db_client: Neo4jClient):
    """处理单个回目：提取三元组并保存到数据库和JSON"""
    print(f"\n{'='*50}")
    print(f"处理第 {chapter_num} 回 ({CHINESE_NUMS.get(chapter_num, '')})...")
    print('='*50)

    text = read_chapter(chapter_num)
    if not text:
        return None

    text = clean_text(text)
    print(f"文本长度: {len(text)} 字符")

    # 分段处理（长文本）
    if len(text) > 3500:
        segments = split_text(text, max_length=3200)
        print(f"分为 {len(segments)} 段进行处理")
    else:
        segments = [text]
        print("全文处理")

    all_entities = []
    all_relations = []

    for i, segment in enumerate(segments):
        print(f"\n处理第 {i+1}/{len(segments)} 段...")
        result = extract_triples(segment, chapter_num)

        entities = result.get('entities', [])
        relations = result.get('relations', [])

        # 给关系添加回目属性
        for r in relations:
            r['chapter'] = chapter_num
            if 'attributes' not in r:
                r['attributes'] = {}
            r['attributes']['chapter'] = chapter_num

        all_entities.extend(entities)
        all_relations.extend(relations)

        print(f"  提取实体: {len(entities)} 个")
        print(f"  提取关系: {len(relations)} 条")

    # 去重实体
    unique_entities = []
    seen_names = set()
    for e in all_entities:
        name = e.get('name', '')
        if name and name not in seen_names:
            seen_names.add(name)
            # 给实体添加回目属性
            if 'attributes' not in e:
                e['attributes'] = {}
            e['attributes']['first_chapter'] = chapter_num
            unique_entities.append(e)

    # 去重关系
    unique_relations = []
    seen_rels = set()
    for r in all_relations:
        key = f"{r.get('head', '')}-{r.get('relation', '')}-{r.get('tail', '')}"
        if key not in seen_rels:
            seen_rels.add(key)
            unique_relations.append(r)

    # 合并结果
    final_result = {
        'chapter': chapter_num,
        'chapter_name': CHINESE_NUMS.get(chapter_num, ''),
        'entities': unique_entities,
        'relations': unique_relations
    }

    # 保存JSON到 data/graph 目录
    os.makedirs(GRAPH_OUTPUT_DIR, exist_ok=True)
    json_file = os.path.join(GRAPH_OUTPUT_DIR, f'chapter_{chapter_num:03d}.json')
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(final_result, f, ensure_ascii=False, indent=2)
    print(f"\n[OK] JSON已保存: {json_file}")

    # 保存到Neo4j
    if db_client and db_client.driver:
        db_client.save_knowledge_graph(final_result)

    print(f"\n第 {chapter_num} 回处理完成")
    print(f"实体数: {len(unique_entities)}, 关系数: {len(unique_relations)}")

    return final_result

def process_all_chapters(db_client: Neo4jClient, start: int = 1, end: int = 108, delay: int = 3):
    """
    批量处理所有回目

    Args:
        db_client: Neo4j客户端
        start: 起始回目
        end: 结束回目
        delay: 每回之间的延迟时间（秒），避免API过载
    """
    print("=" * 60)
    print(f"开始批量提取: 第 {start} 回 到 第 {end} 回")
    print("=" * 60)

    total_entities = 0
    total_relations = 0
    success_count = 0
    fail_count = 0

    for chapter_num in range(start, end + 1):
        try:
            result = process_chapter(chapter_num, db_client)
            if result:
                total_entities += len(result.get('entities', []))
                total_relations += len(result.get('relations', []))
                success_count += 1
            else:
                fail_count += 1

            # 延迟，避免API调用过快
            if chapter_num < end:
                print(f"\n等待 {delay} 秒后继续...")
                time.sleep(delay)

        except Exception as e:
            print(f"\n[ERROR] 第 {chapter_num} 回处理失败: {e}")
            fail_count += 1
            continue

    print("\n" + "=" * 60)
    print("批量提取完成!")
    print("=" * 60)
    print(f"成功: {success_count} 回")
    print(f"失败: {fail_count} 回")
    print(f"总实体数: {total_entities}")
    print(f"总关系数: {total_relations}")

    if db_client and db_client.driver:
        print(f"\nNeo4j数据库统计:")
        print(f"  实体数: {db_client.get_entity_count()}")
        print(f"  关系数: {db_client.get_relation_count()}")

def main():
    """主函数"""
    # 创建输出目录
    os.makedirs(GRAPH_OUTPUT_DIR, exist_ok=True)

    # 连接Neo4j
    db_client = Neo4jClient()
    connected = db_client.connect()

    if not connected:
        print("警告: Neo4j未连接，只保存JSON文件")
        db_client = None

    try:
        # 批量处理所有回目
        # 从第2回开始（第1回已经处理）
        process_all_chapters(db_client, start=2, end=108, delay=2)

    finally:
        if db_client:
            db_client.close()

    print("\n全部处理完成!")

if __name__ == "__main__":
    main()