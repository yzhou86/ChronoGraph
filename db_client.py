"""
Neo4j图数据库操作模块 - 支持增强版属性存储
"""
from neo4j import GraphDatabase
from config import NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD

class Neo4jClient:
    def __init__(self, uri=None, user=None, password=None):
        self.uri = uri or NEO4J_URI
        self.user = user or NEO4J_USER
        self.password = password or NEO4J_PASSWORD
        self.driver = None

    def connect(self):
        """连接数据库"""
        try:
            self.driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
            # 测试连接
            with self.driver.session() as session:
                session.run("RETURN 1")
            print("[OK] Neo4j连接成功")
            return True
        except Exception as e:
            print(f"[WARN] Neo4j连接失败: {e}")
            if self.driver:
                self.driver.close()
            self.driver = None
            return False

    def close(self):
        """关闭连接"""
        if self.driver:
            self.driver.close()

    def clear_database(self):
        """清空数据库"""
        with self.driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
        print("[OK] 数据库已清空")

    def create_entity_with_attributes(self, tx, entity: dict, chapter: int = None):
        """创建带有属性的实体节点"""
        name = entity.get('name', '')
        entity_type = entity.get('type', 'Unknown')
        attributes = entity.get('attributes', {})

        if not name:
            return

        # 构建属性字典（first_chapter单独处理，避免被后续回目覆盖）
        props = {}

        # 添加额外属性
        for key, value in attributes.items():
            # 避免属性覆盖节点标识字段，导致实体名称被改写
            if key in ('first_chapter', 'name'):
                continue
            if key == 'type':
                key = 'subtype'
            if value and isinstance(value, (str, int, float, bool)):
                props[key] = value
            elif value and isinstance(value, list):
                # 列表转为字符串存储
                props[key] = ', '.join(str(v) for v in value)

        chapter_value = chapter
        if chapter_value is None:
            chapter_value = attributes.get('first_chapter')
        if chapter_value is not None:
            try:
                chapter_value = int(chapter_value)
            except (TypeError, ValueError):
                chapter_value = None

        # 使用MERGE创建或更新节点：
        # 1) type仅在缺失或Unknown时更新
        # 2) first_chapter始终保留最早回目（最小值）
        query = """
        MERGE (e:Entity {name: $name})
        ON CREATE SET e.type = $entity_type
        ON MATCH SET e.type = CASE
            WHEN e.type IS NULL OR e.type = 'Unknown' THEN $entity_type
            ELSE e.type
        END
        SET e += $props
        SET e.first_chapter = CASE
            WHEN $chapter IS NULL THEN e.first_chapter
            WHEN e.first_chapter IS NULL OR $chapter < e.first_chapter THEN $chapter
            ELSE e.first_chapter
        END
        """
        tx.run(query, {
            'name': name,
            'entity_type': entity_type,
            'props': props,
            'chapter': chapter_value
        })

    def create_relation_with_attributes(self, tx, relation: dict, chapter: int = None):
        """创建带有属性的关系"""
        head = relation.get('head', '')
        tail = relation.get('tail', '')
        rel_type = relation.get('relation', '')
        attributes = relation.get('attributes', {})

        if not head or not tail or not rel_type:
            return

        rel_chapter = relation.get('chapter')
        if rel_chapter is None:
            rel_chapter = chapter
        if rel_chapter is not None:
            try:
                rel_chapter = int(rel_chapter)
            except (TypeError, ValueError):
                rel_chapter = None

        # 构建关系属性
        rel_props = {'type': rel_type}
        if rel_chapter is not None:
            rel_props['chapter'] = rel_chapter
        for key, value in attributes.items():
            if key == 'type':
                continue
            if value and isinstance(value, (str, int, float, bool)):
                rel_props[key] = value

        if rel_chapter is not None:
            # 关系唯一键: head + tail + type + chapter
            query = """
            MERGE (h:Entity {name: $head})
            ON CREATE SET h.type = 'Unknown'
            MERGE (t:Entity {name: $tail})
            ON CREATE SET t.type = 'Unknown'
            MERGE (h)-[r:RELATION {type: $rel_type, chapter: $chapter}]->(t)
            SET r += $props
            """
            tx.run(query, {
                'head': head,
                'tail': tail,
                'rel_type': rel_type,
                'chapter': rel_chapter,
                'props': rel_props
            })
        else:
            query = """
            MERGE (h:Entity {name: $head})
            ON CREATE SET h.type = 'Unknown'
            MERGE (t:Entity {name: $tail})
            ON CREATE SET t.type = 'Unknown'
            MERGE (h)-[r:RELATION {type: $rel_type}]->(t)
            SET r += $props
            """
            tx.run(query, {
                'head': head,
                'tail': tail,
                'rel_type': rel_type,
                'props': rel_props
            })

    def save_knowledge_graph(self, data: dict):
        """
        保存增强版知识图谱数据到Neo4j

        Args:
            data: 包含entities和relations的字典（带属性）
        """
        chapter = data.get('chapter')
        entities = data.get('entities', [])
        relations = data.get('relations', [])

        with self.driver.session() as session:
            # 创建实体（带属性）
            for entity in entities:
                try:
                    session.execute_write(
                        self.create_entity_with_attributes,
                        entity, chapter
                    )
                except Exception as e:
                    print(f"创建实体失败 {entity.get('name')}: {e}")

            # 创建关系（带属性）
            for rel in relations:
                try:
                    session.execute_write(
                        self.create_relation_with_attributes,
                        rel, chapter
                    )
                except Exception as e:
                    print(f"创建关系失败 ({rel.get('head')}-{rel.get('relation')}-{rel.get('tail')}): {e}")

        print(f"[OK] 已保存 {len(entities)} 个实体, {len(relations)} 条关系")

    def search_entities(self, keyword: str, limit: int = 50) -> list:
        """搜索实体（返回所有属性）"""
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (e:Entity)
                WHERE e.name CONTAINS $keyword
                RETURN e
                LIMIT $limit
                """,
                {"keyword": keyword, "limit": limit}
            )
            entities = []
            for record in result:
                e = dict(record['e'])
                entities.append(e)
            return entities

    def search_relations(self, entity_name: str, limit: int = 100) -> list:
        """搜索与实体相关的关系（返回关系属性）"""
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (e:Entity {name: $name})-[r]-(other:Entity)
                RETURN e.name as head,
                       r.type as relation,
                       other.name as tail,
                       r.chapter as chapter,
                       r.time as time,
                       r.description as description,
                       CASE WHEN startNode(r) = e THEN 'out' ELSE 'in' END as direction
                LIMIT $limit
                """,
                {"name": entity_name, "limit": limit}
            )
            return [dict(record) for record in result]

    def get_all_relations(self, limit: int = 500, chapter_start: int = None, chapter_end: int = None) -> list:
        """获取所有关系，支持按回目范围筛选"""
        with self.driver.session() as session:
            if chapter_start is not None and chapter_end is not None:
                # 按回目范围筛选
                result = session.run(
                    """
                    MATCH (h:Entity)-[r:RELATION]->(t:Entity)
                    WHERE r.chapter >= $chapter_start AND r.chapter <= $chapter_end
                    RETURN h.name as head, r.type as relation, t.name as tail, r.chapter as chapter
                    ORDER BY r.chapter
                    LIMIT $limit
                    """,
                    {"chapter_start": chapter_start, "chapter_end": chapter_end, "limit": limit}
                )
            else:
                result = session.run(
                    """
                    MATCH (h:Entity)-[r:RELATION]->(t:Entity)
                    RETURN h.name as head, r.type as relation, t.name as tail, r.chapter as chapter
                    ORDER BY r.chapter
                    LIMIT $limit
                    """,
                    {"limit": limit}
                )
            return [dict(record) for record in result]

    def get_all_entities(self, limit: int = 500, chapter_start: int = None, chapter_end: int = None) -> list:
        """获取所有实体及其属性，支持按回目范围筛选"""
        with self.driver.session() as session:
            if chapter_start is not None and chapter_end is not None:
                result = session.run(
                    """
                    MATCH (e:Entity)
                    WHERE e.first_chapter >= $chapter_start AND e.first_chapter <= $chapter_end
                    RETURN e
                    ORDER BY e.first_chapter
                    LIMIT $limit
                    """,
                    {"chapter_start": chapter_start, "chapter_end": chapter_end, "limit": limit}
                )
            else:
                result = session.run(
                    """
                    MATCH (e:Entity)
                    RETURN e
                    LIMIT $limit
                    """,
                    {"limit": limit}
                )
            entities = []
            for record in result:
                e = dict(record['e'])
                entities.append(e)
            return entities

    def get_chapters_in_db(self) -> list:
        """获取数据库中已有的回目列表"""
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (e:Entity)
                WHERE e.first_chapter IS NOT NULL
                RETURN DISTINCT e.first_chapter as chapter
                ORDER BY chapter
                """
            )
            chapters = [r['chapter'] for r in result]
            return chapters if chapters else []

    def get_entity_detail(self, name: str) -> dict:
        """获取实体详细信息（包含所有属性和关系）"""
        with self.driver.session() as session:
            # 获取实体属性
            entity_result = session.run(
                """
                MATCH (e:Entity {name: $name})
                RETURN e
                """,
                {"name": name}
            )
            entity = None
            for record in entity_result:
                entity = dict(record['e'])
                break

            if not entity:
                return None

            # 获取出关系
            out_relations = session.run(
                """
                MATCH (e:Entity {name: $name})-[r:RELATION]->(t:Entity)
                RETURN r.type as relation, t.name as target, t.type as target_type,
                       r.chapter as chapter,
                       r.time as time, r.description as description
                """,
                {"name": name}
            )
            entity['out_relations'] = [dict(r) for r in out_relations]

            # 获取入关系
            in_relations = session.run(
                """
                MATCH (s:Entity)-[r:RELATION]->(e:Entity {name: $name})
                RETURN r.type as relation, s.name as source, s.type as source_type,
                       r.chapter as chapter,
                       r.time as time, r.description as description
                """,
                {"name": name}
            )
            entity['in_relations'] = [dict(r) for r in in_relations]

            return entity

    def get_entity_count(self) -> int:
        """获取实体总数"""
        with self.driver.session() as session:
            result = session.run("MATCH (e:Entity) RETURN count(e) as count")
            return result.single()['count']

    def get_relation_count(self) -> int:
        """获取关系总数"""
        with self.driver.session() as session:
            result = session.run("MATCH ()-[r:RELATION]->() RETURN count(r) as count")
            return result.single()['count']

    def get_entities_by_type(self, entity_type: str, limit: int = 100) -> list:
        """按类型获取实体"""
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (e:Entity {type: $entity_type})
                RETURN e
                LIMIT $limit
                """,
                {"entity_type": entity_type, "limit": limit}
            )
            entities = []
            for record in result:
                entities.append(dict(record['e']))
            return entities

    def get_events_with_time(self, limit: int = 100) -> list:
        """获取有时间信息的事件"""
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (e:Entity {type: '事件'})
                WHERE e.time IS NOT NULL
                RETURN e
                ORDER BY e.time
                LIMIT $limit
                """,
                {"limit": limit}
            )
            events = []
            for record in result:
                events.append(dict(record['e']))
            return events


if __name__ == "__main__":
    # 测试连接
    client = Neo4jClient()
    if client.connect():
        print(f"实体数: {client.get_entity_count()}")
        print(f"关系数: {client.get_relation_count()}")

        # 测试获取实体详情
        detail = client.get_entity_detail("周宣王")
        if detail:
            print(f"\n周宣王详情: {json.dumps(detail, ensure_ascii=False, indent=2)}")

        client.close()
