"""
《东周列国志》知识图谱批量提取脚本
从第6回到第108回批量提取实体和关系
每回间隔20秒，支持断点续传、空结果重试、失败回补和质量告警
"""
import os
import re
import json
import time
import sys
import argparse
from datetime import datetime

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from llm_client import extract_triples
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

# 进度记录文件
PROGRESS_FILE = os.path.join(GRAPH_OUTPUT_DIR, "extract_progress.json")
QUALITY_REPORT_FILE = os.path.join(GRAPH_OUTPUT_DIR, "extract_quality_report.json")


def load_progress() -> dict:
    """加载进度记录"""
    if os.path.exists(PROGRESS_FILE):
        try:
            with open(PROGRESS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return {
        "completed_chapters": [],
        "failed_chapters": [],
        "last_update": None,
        "start_time": None
    }


def save_progress(progress: dict):
    """保存进度记录"""
    progress["last_update"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    os.makedirs(GRAPH_OUTPUT_DIR, exist_ok=True)
    with open(PROGRESS_FILE, 'w', encoding='utf-8') as f:
        json.dump(progress, f, ensure_ascii=False, indent=2)

def clean_text(text: str) -> str:
    """清理文本"""
    text = re.sub(r'<[^>]+>', '', text)  # 移除HTML标签
    text = re.sub(r'^\d+\s*', '', text, flags=re.MULTILINE)  # 移除行号
    return text.strip()

def split_long_text_by_sentence(text: str, max_len: int) -> list:
    """按中文标点切分超长文本，避免单段过大"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_len:
        return [text]

    sentences = re.split(r'(?<=[。！？；!?;])', text)
    chunks = []
    cur = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        if len(sentence) > max_len:
            if cur:
                chunks.append(cur.strip())
                cur = ""
            for i in range(0, len(sentence), max_len):
                part = sentence[i:i + max_len].strip()
                if part:
                    chunks.append(part)
            continue

        if len(cur) + len(sentence) <= max_len:
            cur += sentence
        else:
            if cur:
                chunks.append(cur.strip())
            cur = sentence

    if cur:
        chunks.append(cur.strip())
    return chunks

def split_into_segments(text: str, max_len: int = 3000) -> list:
    """将文本分段，避免超长请求导致卡住"""
    if len(text) <= max_len:
        return [text]

    paras = text.split('\n')
    segments = []
    cur = ''
    for p in paras:
        p = p.strip()
        if not p:
            continue
        if len(cur) + len(p) + 1 <= max_len:
            cur += p + '\n'
        else:
            if cur:
                segments.append(cur.strip())
            if len(p) <= max_len:
                cur = p + '\n'
            else:
                parts = split_long_text_by_sentence(p, max_len=max_len)
                if parts:
                    segments.extend(parts[:-1])
                    cur = parts[-1] + '\n'
                else:
                    cur = ''
    if cur:
        segments.append(cur.strip())

    normalized = []
    for s in segments:
        if len(s) <= max_len:
            normalized.append(s)
        else:
            normalized.extend(split_long_text_by_sentence(s, max_len=max_len))
    return normalized

def extract_segment_with_retry(segment: str, chapter_num: int, retries: int, retry_delay: int) -> tuple[dict, int]:
    """单段提取重试，返回(result, attempts)"""
    attempts = retries + 1
    last_result = {"entities": [], "relations": [], "chapter": chapter_num}

    for attempt in range(1, attempts + 1):
        if attempt > 1:
            print(f"    [分段重试] 第 {attempt}/{attempts} 次")

        result = extract_triples(segment, chapter_num)
        entities = result.get('entities', [])
        relations = result.get('relations', [])
        last_result = result

        if entities or relations:
            return result, attempt

        if attempt < attempts:
            print(f"    [WARN] 本段返回空结果，{retry_delay}秒后重试...")
            time.sleep(retry_delay)

    return last_result, attempts

def process_chapter(chapter_num: int, segment_max_len: int = 3000, segment_retries: int = 1, segment_retry_delay: int = 5) -> dict:
    """处理单个回目"""
    print(f"\n{'='*50}")
    print(f"处理第 {chapter_num} 回")
    print('='*50)

    chinese_name = CHINESE_NUMS.get(chapter_num)
    if not chinese_name:
        print(f"[错误] 不支持的回目编号: {chapter_num}")
        return None

    print(f"回目名称: {chinese_name}")

    # 读取文本
    file_path = os.path.join(DATA_DIR, chinese_name, 'text.txt')
    if not os.path.exists(file_path):
        print(f"[错误] 文件不存在: {file_path}")
        return None

    with open(file_path, 'r', encoding='utf-8') as f:
        text = f.read()

    text = clean_text(text)
    print(f"文本长度: {len(text)} 字符")

    # 分段处理：默认保守切分，减少长请求超时
    segments = split_into_segments(text, max_len=segment_max_len)
    print(f"分段数: {len(segments)}")

    all_entities = []
    all_relations = []
    empty_segment_count = 0

    for i, seg in enumerate(segments):
        print(f"\n[段落 {i+1}/{len(segments)}] 长度: {len(seg)} 字符")
        print("正在调用LLM提取...")
        result, seg_attempts = extract_segment_with_retry(
            seg,
            chapter_num,
            retries=segment_retries,
            retry_delay=segment_retry_delay
        )
        entities = result.get('entities', [])
        relations = result.get('relations', [])
        if not entities and not relations:
            empty_segment_count += 1

        # 添加回目属性
        for e in entities:
            if 'attributes' not in e:
                e['attributes'] = {}
            e['attributes']['first_chapter'] = chapter_num

        for r in relations:
            r['chapter'] = chapter_num

        all_entities.extend(entities)
        all_relations.extend(relations)
        print(f"  提取实体: {len(entities)} 个")
        print(f"  提取关系: {len(relations)} 条")
        if seg_attempts > 1:
            print(f"  本段重试次数: {seg_attempts - 1}")

    # 去重实体
    unique_entities = []
    seen = set()
    for e in all_entities:
        name = e.get('name', '')
        if name and name not in seen:
            seen.add(name)
            unique_entities.append(e)

    # 去重关系
    unique_relations = []
    seen_rel = set()
    for r in all_relations:
        key = f"{r.get('head','')}-{r.get('relation','')}-{r.get('tail','')}"
        if key not in seen_rel:
            seen_rel.add(key)
            unique_relations.append(r)

    print(f"\n[汇总] 去重后实体: {len(unique_entities)} 个")
    print(f"[汇总] 去重后关系: {len(unique_relations)} 条")
    if empty_segment_count > 0:
        print(f"[汇总] 空结果段数: {empty_segment_count}/{len(segments)}")

    return {
        'chapter': chapter_num,
        'chapter_name': chinese_name,
        'entities': unique_entities,
        'relations': unique_relations
    }

def save_to_json(data: dict) -> str:
    """保存JSON文件"""
    os.makedirs(GRAPH_OUTPUT_DIR, exist_ok=True)
    chapter = data['chapter']
    json_path = os.path.join(GRAPH_OUTPUT_DIR, f'chapter_{chapter:03d}.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return json_path

def parse_chapters_arg(chapters_arg: str) -> list:
    """解析 --chapters 参数"""
    chapters = []
    for item in chapters_arg.split(','):
        item = item.strip()
        if not item:
            continue
        chapter_num = int(item)
        if chapter_num not in CHINESE_NUMS:
            raise ValueError(f"无效回目编号: {chapter_num}")
        chapters.append(chapter_num)
    if not chapters:
        raise ValueError("未解析到任何有效回目")
    return sorted(set(chapters))

def process_chapter_with_retry(
    chapter_num: int,
    max_retries: int,
    retry_delay: int,
    min_total: int,
    segment_max_len: int,
    segment_retries: int,
    segment_retry_delay: int,
):
    """按质量门槛处理单回目，支持重试"""
    last_reason = ""
    attempts = max_retries + 1

    for attempt in range(1, attempts + 1):
        if attempt > 1:
            print(f"  [重试] 第 {attempt}/{attempts} 次")

        result = process_chapter(
            chapter_num,
            segment_max_len=segment_max_len,
            segment_retries=segment_retries,
            segment_retry_delay=segment_retry_delay,
        )
        if not result:
            last_reason = "提取返回空结果（None）"
        else:
            entities_count = len(result.get('entities', []))
            relations_count = len(result.get('relations', []))
            total_count = entities_count + relations_count
            if total_count >= min_total:
                return result, attempt, None
            last_reason = f"质量门槛未通过（实体+关系={total_count} < {min_total}）"

        if attempt < attempts:
            print(f"  [WARN] {last_reason}，{retry_delay}秒后重试...")
            time.sleep(retry_delay)

    return None, attempts, last_reason

def save_quality_report(report: dict):
    """保存抽取质量报告"""
    os.makedirs(GRAPH_OUTPUT_DIR, exist_ok=True)
    with open(QUALITY_REPORT_FILE, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

def main():
    """主函数"""
    # 解析命令行参数
    parser = argparse.ArgumentParser(description="《东周列国志》知识图谱批量提取")
    parser.add_argument("--start", type=int, default=6, help="起始回目（默认6）")
    parser.add_argument("--end", type=int, default=108, help="结束回目（默认108）")
    parser.add_argument("--chapters", type=str, help="指定回目列表，逗号分隔，如: 7,10,13")
    parser.add_argument("--delay", type=int, default=20, help="间隔秒数（默认20）")
    parser.add_argument("--no-skip", action="store_true", help="不跳过已完成的回目")
    parser.add_argument("--retry-failed", action="store_true", help="只重试失败的回目")
    parser.add_argument("--max-retries", type=int, default=2, help="单回目最大重试次数（默认2）")
    parser.add_argument("--retry-delay", type=int, default=10, help="失败重试间隔秒数（默认10）")
    parser.add_argument("--min-total", type=int, default=1, help="质量门槛：实体+关系最小总数（默认1）")
    parser.add_argument("--no-auto-backfill", action="store_true", help="禁用失败回目自动回补")
    parser.add_argument("--segment-max-len", type=int, default=3000, help="单段最大字符数（默认3000）")
    parser.add_argument("--segment-retries", type=int, default=1, help="单段空结果重试次数（默认1）")
    parser.add_argument("--segment-retry-delay", type=int, default=5, help="单段重试间隔秒数（默认5）")

    args = parser.parse_args()
    auto_backfill = not args.no_auto_backfill

    if args.start > args.end:
        raise ValueError(f"起始回目不能大于结束回目: {args.start} > {args.end}")
    if args.max_retries < 0:
        raise ValueError("--max-retries 不能小于0")
    if args.min_total < 0:
        raise ValueError("--min-total 不能小于0")
    if args.retry_delay < 0:
        raise ValueError("--retry-delay 不能小于0")
    if args.segment_max_len < 300:
        raise ValueError("--segment-max-len 不能小于300")
    if args.segment_retries < 0:
        raise ValueError("--segment-retries 不能小于0")
    if args.segment_retry_delay < 0:
        raise ValueError("--segment-retry-delay 不能小于0")

    print("=" * 60)
    print("《东周列国志》知识图谱批量提取")
    print("=" * 60)

    print(f"每回间隔: {args.delay}秒")
    print(f"质量门槛: 实体+关系 >= {args.min_total}")
    print(f"单回最大重试: {args.max_retries} 次")
    print(f"分段最大长度: {args.segment_max_len}")
    print(f"单段最大重试: {args.segment_retries} 次")
    print(f"自动回补失败回目: {'是' if auto_backfill else '否'}")
    print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    # 加载进度
    progress = load_progress()
    completed = set(progress.get("completed_chapters", []))
    failed = set(progress.get("failed_chapters", []))

    # 确定要处理的回目（修复 --chapters 被覆盖的问题）
    if args.retry_failed:
        chapters_to_process = sorted(list(failed))
        if chapters_to_process:
            print(f"\n重试失败的回目: {chapters_to_process}")
        else:
            print("\n没有失败回目可重试，任务结束。")
            return
    elif args.chapters:
        chapters_to_process = parse_chapters_arg(args.chapters)
        print(f"\n指定回目: {chapters_to_process}")
    else:
        chapters_to_process = list(range(args.start, args.end + 1))
        print(f"\n处理范围: 第{args.start}回 到 第{args.end}回")

    # 显示已完成进度
    if completed and not args.no_skip:
        print(f"\n已完成: {len(completed)} 回")
        if failed:
            print(f"失败: {sorted(failed)}")

    # 连接Neo4j（可选）
    db = Neo4jClient()
    db_connected = db.connect()
    if not db_connected:
        print("[警告] Neo4j未连接，只保存JSON文件")
    else:
        print("[OK] Neo4j已连接")

    # 统计
    total_entities = 0
    total_relations = 0
    success_count = 0
    fail_count = 0
    skip_count = 0
    recovered_count = 0
    chapter_metrics = []

    start_time = time.time()

    # 初始化进度开始时间
    if not progress.get("start_time"):
        progress["start_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_progress(progress)

    total = len(chapters_to_process)

    for idx, chapter_num in enumerate(chapters_to_process):
        try:
            chinese_name = CHINESE_NUMS.get(chapter_num)

            # 检查是否跳过已完成的回目
            if not args.no_skip and chapter_num in completed:
                print(f"\n[{idx+1}/{total}] 第{chapter_num}回 ({chinese_name}) - 跳过（已完成）")
                skip_count += 1
                continue

            print(f"\n[{idx+1}/{total}] 第{chapter_num}回 ({chinese_name})")
            print(f"时间: {datetime.now().strftime('%H:%M:%S')}")

            # 处理（含质量门槛和重试）
            result, attempts, fail_reason = process_chapter_with_retry(
                chapter_num,
                max_retries=args.max_retries,
                retry_delay=args.retry_delay,
                min_total=args.min_total,
                segment_max_len=args.segment_max_len,
                segment_retries=args.segment_retries,
                segment_retry_delay=args.segment_retry_delay,
            )

            if result:
                entities_count = len(result['entities'])
                relations_count = len(result['relations'])

                # 保存JSON
                json_path = save_to_json(result)
                print(f"  实体: {entities_count}, 关系: {relations_count}")
                print(f"  JSON: {json_path}")

                # 导入Neo4j
                if db_connected:
                    try:
                        db.save_knowledge_graph(result)
                        print("  [OK] 已保存到Neo4j")
                    except Exception as e:
                        print(f"  [WARN] Neo4j保存失败: {e}")

                total_entities += entities_count
                total_relations += relations_count
                success_count += 1
                chapter_metrics.append({
                    "chapter": chapter_num,
                    "entities": entities_count,
                    "relations": relations_count,
                    "attempts": attempts,
                    "phase": "main"
                })

                # 更新进度
                completed.add(chapter_num)
                progress["completed_chapters"] = sorted(list(completed))
                if chapter_num in failed:
                    failed.discard(chapter_num)
                    progress["failed_chapters"] = sorted(list(failed))
                save_progress(progress)
            else:
                fail_count += 1
                failed.add(chapter_num)
                progress["failed_chapters"] = sorted(list(failed))
                save_progress(progress)
                print(f"  [失败] 提取失败: {fail_reason}")

            # 等待（最后一回不需要等待）
            if idx < total - 1:
                remaining = total - idx - 1
                print(f"  等待 {args.delay} 秒... (剩余 {remaining} 回)")
                print(f"  当前进度: 成功 {success_count}, 失败 {fail_count}, 跳过 {skip_count}")
                time.sleep(args.delay)

        except KeyboardInterrupt:
            print("\n\n[中断] 用户取消，保存当前进度...")
            save_progress(progress)
            break

        except Exception as e:
            fail_count += 1
            failed.add(chapter_num)
            progress["failed_chapters"] = sorted(list(failed))
            save_progress(progress)
            print(f"  [错误] {e}")
            # 出错后等待一会再继续
            print(f"  等待 10 秒后继续...")
            time.sleep(10)

    # 自动回补失败回目
    if auto_backfill and failed:
        backfill_targets = sorted(list(failed))
        print("\n" + "=" * 60)
        print(f"开始自动回补失败回目: {backfill_targets}")
        print("=" * 60)
        for idx, chapter_num in enumerate(backfill_targets):
            chinese_name = CHINESE_NUMS.get(chapter_num)
            print(f"\n[回补 {idx+1}/{len(backfill_targets)}] 第{chapter_num}回 ({chinese_name})")
            result, attempts, fail_reason = process_chapter_with_retry(
                chapter_num,
                max_retries=args.max_retries,
                retry_delay=args.retry_delay,
                min_total=args.min_total,
                segment_max_len=args.segment_max_len,
                segment_retries=args.segment_retries,
                segment_retry_delay=args.segment_retry_delay,
            )
            if result:
                entities_count = len(result['entities'])
                relations_count = len(result['relations'])
                json_path = save_to_json(result)
                print(f"  [回补成功] 实体: {entities_count}, 关系: {relations_count}")
                print(f"  JSON: {json_path}")

                if db_connected:
                    try:
                        db.save_knowledge_graph(result)
                        print("  [OK] 已保存到Neo4j")
                    except Exception as e:
                        print(f"  [WARN] Neo4j保存失败: {e}")

                total_entities += entities_count
                total_relations += relations_count
                success_count += 1
                recovered_count += 1
                if fail_count > 0:
                    fail_count -= 1

                completed.add(chapter_num)
                failed.discard(chapter_num)
                progress["completed_chapters"] = sorted(list(completed))
                progress["failed_chapters"] = sorted(list(failed))
                save_progress(progress)
                chapter_metrics.append({
                    "chapter": chapter_num,
                    "entities": entities_count,
                    "relations": relations_count,
                    "attempts": attempts,
                    "phase": "backfill"
                })
            else:
                print(f"  [回补失败] {fail_reason}")

            if idx < len(backfill_targets) - 1 and args.retry_delay > 0:
                print(f"  回补间隔 {args.retry_delay} 秒...")
                time.sleep(args.retry_delay)

    end_time = time.time()
    elapsed = end_time - start_time

    # 关闭数据库连接
    if db_connected:
        db.close()

    # 打印总结
    print("\n" + "=" * 60)
    print("提取完成!")
    print("=" * 60)
    print(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"成功: {success_count} 回")
    print(f"失败: {fail_count} 回")
    print(f"跳过: {skip_count} 回")
    print(f"自动回补成功: {recovered_count} 回")
    print(f"总实体数: {total_entities}")
    print(f"总关系数: {total_relations}")
    print(f"耗时: {elapsed/60:.1f} 分钟")

    if failed:
        print(f"\n失败的回目: {sorted(failed)}")
        print("提示: 使用 --retry-failed 参数重新处理失败的回目")

    # 质量统计与告警
    quality_alerts = []
    quality_summary = {
        "successful_chapters": success_count,
        "failed_chapters": fail_count,
        "skipped_chapters": skip_count,
        "recovered_chapters": recovered_count,
        "avg_entities": 0.0,
        "avg_relations": 0.0,
        "low_density_chapters": [],
    }

    if chapter_metrics:
        avg_entities = sum(m["entities"] for m in chapter_metrics) / len(chapter_metrics)
        avg_relations = sum(m["relations"] for m in chapter_metrics) / len(chapter_metrics)
        low_density_chapters = [
            m["chapter"] for m in chapter_metrics
            if (m["entities"] + m["relations"]) < max(args.min_total, 10)
        ]
        quality_summary["avg_entities"] = round(avg_entities, 2)
        quality_summary["avg_relations"] = round(avg_relations, 2)
        quality_summary["low_density_chapters"] = sorted(set(low_density_chapters))

        if fail_count > 0:
            quality_alerts.append(f"仍有 {fail_count} 回提取失败")
        if avg_entities < 10:
            quality_alerts.append(f"平均实体数偏低: {avg_entities:.1f}")
        if avg_relations < 10:
            quality_alerts.append(f"平均关系数偏低: {avg_relations:.1f}")
        if len(low_density_chapters) >= max(3, len(chapter_metrics) // 3):
            quality_alerts.append(f"低密度回目较多: {sorted(set(low_density_chapters))}")

    quality_report = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": quality_summary,
        "alerts": quality_alerts,
        "chapter_metrics": chapter_metrics,
    }
    save_quality_report(quality_report)
    print(f"\n质量报告: {QUALITY_REPORT_FILE}")
    if quality_alerts:
        print("[质量告警]")
        for alert in quality_alerts:
            print(f"  - {alert}")

    if db_connected:
        print(f"\nNeo4j数据库统计:")
        try:
            db_temp = Neo4jClient()
            db_temp.connect()
            print(f"  实体: {db_temp.get_entity_count()}")
            print(f"  关系: {db_temp.get_relation_count()}")
            db_temp.close()
        except:
            print("  无法获取统计信息")

    print("\n所有数据已保存到: data/graph/")

if __name__ == '__main__':
    main()
