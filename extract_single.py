"""
提取单回知识图谱
"""
import os
import re
import json
import sys

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from llm_client import extract_triples
from config import DATA_DIR, GRAPH_OUTPUT_DIR

# 中文数字映射
CHINESE = {
    1: '第一回', 2: '第二回', 3: '第三回', 4: '第四回', 5: '第五回',
    6: '第六回', 7: '第七回', 8: '第八回', 9: '第九回', 10: '第十回'
}

def process_chapter(chapter_num):
    """提取单回知识图谱"""
    chinese_name = CHINESE.get(chapter_num)
    if not chinese_name:
        print(f"不支持的回目: {chapter_num}")
        return None

    # 读取文本
    file_path = os.path.join(DATA_DIR, chinese_name, 'text.txt')
    if not os.path.exists(file_path):
        print(f"文件不存在: {file_path}")
        return None

    with open(file_path, 'r', encoding='utf-8') as f:
        text = f.read()

    # 清理
    text = re.sub(r'<[^>]+>', '', text)
    text = re.sub(r'^\d+\s*', '', text, flags=re.MULTILINE)
    text = text.strip()

    print(f'第{chapter_num}回 ({chinese_name})')
    print(f'文本长度: {len(text)}')

    # 分段处理
    max_len = 3000
    if len(text) > max_len:
        paras = text.split('\n')
        segments = []
        cur = ''
        for p in paras:
            p = p.strip()
            if not p: continue
            if len(cur) + len(p) + 1 <= max_len:
                cur += p + '\n'
            else:
                if cur: segments.append(cur.strip())
                cur = p + '\n'
        if cur: segments.append(cur.strip())
        print(f'分为 {len(segments)} 段')
    else:
        segments = [text]
        print('全文处理')

    all_entities = []
    all_relations = []

    for i, seg in enumerate(segments):
        print(f'处理第 {i+1}/{len(segments)} 段 (长度:{len(seg)})...')
        result = extract_triples(seg, chapter_num)

        entities = result.get('entities', [])
        relations = result.get('relations', [])
        print(f'  返回: 实体={len(entities)}, 关系={len(relations)}')

        all_entities.extend(entities)
        all_relations.extend(relations)

    # 添加回目属性
    for e in all_entities:
        if 'attributes' not in e:
            e['attributes'] = {}
        e['attributes']['first_chapter'] = chapter_num

    for r in all_relations:
        r['chapter'] = chapter_num

    # 去重
    unique_entities = []
    seen = set()
    for e in all_entities:
        name = e.get('name', '')
        if name and name not in seen:
            seen.add(name)
            unique_entities.append(e)

    unique_relations = []
    seen_rel = set()
    for r in all_relations:
        key = f"{r.get('head','')}-{r.get('relation','')}-{r.get('tail','')}"
        if key not in seen_rel:
            seen_rel.add(key)
            unique_relations.append(r)

    # 保存JSON
    os.makedirs(GRAPH_OUTPUT_DIR, exist_ok=True)
    output = {
        'chapter': chapter_num,
        'chapter_name': chinese_name,
        'entities': unique_entities,
        'relations': unique_relations
    }

    json_path = os.path.join(GRAPH_OUTPUT_DIR, f'chapter_{chapter_num:03d}.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f'完成! 实体: {len(unique_entities)}, 关系: {len(unique_relations)}')
    print(f'保存: {json_path}')

    return output

if __name__ == '__main__':
    chapter = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    process_chapter(chapter)
