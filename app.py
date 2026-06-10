"""
Knowledge graph web app with chapter-based filtering.
"""
from __future__ import annotations

import atexit
import glob
import json
import os
import re
from typing import Any

from flask import Flask, jsonify, render_template_string, request

from config import GRAPH_OUTPUT_DIR
from db_client import Neo4jClient
from neo4j_manager import ensure_neo4j_running

app = Flask(__name__)
db = Neo4jClient()

_json_cache: dict[str, Any] | None = None

TYPE_COLORS = {
    "人物": "#FF6B6B",
    "国家": "#4ECDC4",
    "地点": "#45B7D1",
    "官职": "#96CEB4",
    "事件": "#FFEAA7",
    "物品": "#DDA0DD",
    "组织": "#F59E0B",
    "未分类": "#CCCCCC",
    "Unknown": "#CCCCCC",
}


def get_entity_color(entity_type: str | None) -> str:
    t = normalize_entity_type(entity_type)
    if t in TYPE_COLORS:
        return TYPE_COLORS[t]
    if "人物" in t:
        return TYPE_COLORS["人物"]
    if "国家" in t or "诸侯" in t:
        return TYPE_COLORS["国家"]
    if "地点" in t:
        return TYPE_COLORS["地点"]
    if "官职" in t:
        return TYPE_COLORS["官职"]
    if "事件" in t:
        return TYPE_COLORS["事件"]
    if "物品" in t:
        return TYPE_COLORS["物品"]
    if "组织" in t:
        return TYPE_COLORS["组织"]
    return TYPE_COLORS["未分类"]


def get_base_type(entity_type: str | None) -> str:
    t = normalize_entity_type(entity_type)
    for base in ("人物", "国家", "地点", "官职", "事件", "物品", "组织"):
        if base in t:
            return base
    return "未分类"


def infer_type_from_name(name: str) -> str:
    if not name:
        return "未分类"
    # 国家/政权
    if re.search(r"(国|王朝|王室|诸侯国|政权)$", name) or ("国" in name and len(name) <= 8):
        return "国家"
    # 地点
    if re.search(r"(城|山|水|河|门|宫|关|寨|台|郊|祠|都|京|土|地|州|邑)$", name):
        return "地点"
    # 官职
    if re.search(r"(将军|大夫|上卿|太宰|宰相|司马|司徒|令尹|太师|太傅|公卿|官)$", name):
        return "官职"
    # 事件
    if re.search(r"(之战|之变|之祸|之乱|即位|被杀|战争|盟|会|伐|败|流亡|囚|死亡|结束|开始|失败)$", name):
        return "事件"
    # 物品
    if re.search(r"(剑|车|弓|矢|衣|衾|玉|宝|器)$", name):
        return "物品"
    # 人物
    if re.search(r"(公|侯|王|君|子|卿|氏)$", name) or ("公子" in name):
        return "人物"
    return "未分类"


def normalize_entity_type(entity_type: str | None, name: str | None = None) -> str:
    t = (entity_type or "").strip()
    if not t:
        return infer_type_from_name(name or "")
    alias = {
        "Unknown": "未分类",
        "unknown": "未分类",
        "event": "事件",
        "组织": "组织",
        "organization": "组织",
    }
    if t in alias:
        return alias[t]
    for c in ("人物", "国家", "地点", "官职", "事件", "物品", "组织"):
        if c in t:
            return c
    # 仍不明确时，根据名字再推断
    guessed = infer_type_from_name(name or "")
    return guessed if guessed != "未分类" else t


def load_from_json() -> dict[str, Any]:
    global _json_cache
    if _json_cache is not None:
        return _json_cache

    entities: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    entity_types: dict[str, str] = {}
    entity_attrs: dict[str, dict[str, Any]] = {}
    entity_chapters: dict[str, int | None] = {}

    for json_file in sorted(glob.glob(os.path.join(GRAPH_OUTPUT_DIR, "chapter_*.json"))):
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            chapter = data.get("chapter")
            for e in data.get("entities", []):
                name = e.get("name")
                if not name:
                    continue
                etype = e.get("type", "Unknown")
                attrs = e.get("attributes", {}) or {}
                if name not in entity_types:
                    entity_types[name] = etype
                    entity_attrs[name] = attrs
                    entity_chapters[name] = chapter
                    entities.append(
                        {
                            "name": name,
                            "type": etype,
                            "attributes": attrs,
                            "chapter": chapter,
                        }
                    )
            for r in data.get("relations", []):
                head = r.get("head")
                tail = r.get("tail")
                rel = r.get("relation")
                if not head or not tail or not rel:
                    continue
                rel_chapter = r.get("chapter", chapter)
                relations.append(
                    {
                        "head": head,
                        "relation": rel,
                        "tail": tail,
                        "chapter": rel_chapter,
                        "attributes": r.get("attributes", {}) or {},
                    }
                )
        except Exception as e:
            print(f"[JSON] Failed to load {json_file}: {e}")

    _json_cache = {
        "entities": entities,
        "relations": relations,
        "entity_types": entity_types,
        "entity_attrs": entity_attrs,
        "entity_chapters": entity_chapters,
    }
    print(f"[JSON] Loaded {len(entities)} entities, {len(relations)} relations")
    return _json_cache


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>东周列国志知识图谱</title>
  <script src="https://cdn.jsdelivr.net/npm/vis-network/standalone/umd/vis-network.min.js"></script>
  <style>
    body { font-family: "Segoe UI", Arial, sans-serif; margin: 0; background: #f5f7fb; color: #333; }
    .wrap { max-width: 1500px; margin: 0 auto; padding: 16px; }
    .page-header { margin: 4px 0 12px; padding: 4px 2px; }
    .page-title { margin: 0; font-size: 28px; line-height: 1.2; color: #1f2937; letter-spacing: 0.5px; }
    .page-subtitle { margin: 6px 0 0; font-size: 14px; color: #6b7280; }
    .panel { background: #fff; border-radius: 10px; box-shadow: 0 2px 12px rgba(0,0,0,0.08); padding: 12px; margin-bottom: 12px; }
    .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    input, select, button { font-size: 14px; padding: 8px 10px; border-radius: 6px; border: 1px solid #d9d9d9; }
    button { border: 0; background: #3f6ee8; color: #fff; cursor: pointer; }
    button.secondary { background: #6c757d; }
    .muted { color: #666; font-size: 13px; }

    .legend { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px; }
    .legend-item { display: flex; align-items: center; gap: 6px; padding: 4px 8px; border-radius: 999px; border: 1px solid #e5e7eb; cursor: pointer; user-select: none; }
    .legend-item.off { opacity: 0.35; text-decoration: line-through; }
    .legend-dot { width: 10px; height: 10px; border-radius: 50%; }

    .graph-wrap { position: relative; }
    #graph { height: 760px; background: #fff; border-radius: 10px; box-shadow: 0 2px 12px rgba(0,0,0,0.08); }

    .info-panel {
      position: absolute; right: 12px; top: 12px; width: 360px; max-height: 720px;
      background: #fff; border-radius: 10px; box-shadow: 0 4px 18px rgba(0,0,0,0.15);
      padding: 12px; overflow-y: auto; display: none; z-index: 20;
    }
    .info-panel.show { display: block; }
    .close-btn { float: right; border: 0; background: transparent; color: #666; font-size: 18px; cursor: pointer; }
    .badge { display: inline-block; font-size: 12px; border-radius: 999px; padding: 2px 8px; color: #fff; margin-right: 6px; }
    .sub-title { margin: 8px 0 4px; font-weight: 600; color: #374151; }
    .kv { font-size: 13px; margin: 2px 0; color: #4b5563; word-break: break-all; }
    .rel-item { font-size: 13px; padding: 6px 8px; margin: 4px 0; background: #f8fafc; border-radius: 6px; }

    @media (max-width: 960px) {
      .info-panel { position: fixed; right: 10px; left: 10px; width: auto; top: auto; bottom: 10px; max-height: 50vh; }
      #graph { height: 620px; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="page-header">
      <h1 class="page-title">东周列国志知识图谱</h1>
      <p class="page-subtitle">回目级人物关系网络与事件知识探索平台</p>
    </div>
    <div class="panel">
      <div class="row">
        <input id="searchInput" type="text" placeholder="关键词（留空则按回目范围）" onkeypress="if(event.key==='Enter')search()" />
        <select id="chapterSelect" onchange="selectSingleChapter()"><option value="">全部回目</option></select>
        <span class="muted">范围</span>
        <input id="chapterStart" type="number" min="1" max="108" value="1" />
        <span>-</span>
        <input id="chapterEnd" type="number" min="1" max="108" value="1" />
        <button onclick="search()">查询</button>
        <button class="secondary" onclick="loadAll()">全部</button>
      </div>
      <div class="row" style="margin-top:8px">
        <span class="muted">数据源: <b id="dataSource">-</b></span>
        <span class="muted">实体: <b id="entityCount">-</b></span>
        <span class="muted">关系: <b id="relationCount">-</b></span>
        <span class="muted">当前显示: <b id="visibleCount">-</b></span>
      </div>
      <div id="legend" class="legend"></div>
    </div>

    <div class="graph-wrap">
      <div id="graph"></div>
      <div id="infoPanel" class="info-panel">
        <button class="close-btn" onclick="closeInfoPanel()">×</button>
        <h3 id="entityName" style="margin:0 0 8px 0">节点详情</h3>
        <div id="entityMeta"></div>
        <div id="entityAttrs"></div>
        <div id="entityRels"></div>
      </div>
    </div>
  </div>

  <script>
    const BASE_TYPES = ["人物", "国家", "地点", "官职", "事件", "物品", "组织", "未分类"];
    const TYPE_COLORS = {
      "人物": "#FF6B6B",
      "国家": "#4ECDC4",
      "地点": "#45B7D1",
      "官职": "#96CEB4",
      "事件": "#FFEAA7",
      "物品": "#DDA0DD",
      "组织": "#F59E0B",
      "未分类": "#CCCCCC",
      "Unknown": "#CCCCCC"
    };

    let network = null;
    let allNodes = [];
    let allEdges = [];
    let entityTypes = {};
    let entityChapters = {};
    let activeTypes = {
      "人物": true,
      "国家": true,
      "地点": true,
      "官职": true,
      "事件": true,
      "物品": true,
      "组织": true,
      "未分类": true
    };

    function inferTypeByName(name) {
      const n = String(name || "");
      if (!n) return "未分类";
      if (/(国|王朝|王室|诸侯国|政权)$/.test(n) || (n.includes("国") && n.length <= 8)) return "国家";
      if (/(城|山|水|河|门|宫|关|寨|台|郊|祠|都|京|州|邑)$/.test(n)) return "地点";
      if (/(将军|大夫|上卿|太宰|宰相|司马|司徒|令尹|太师|太傅|公卿|官)$/.test(n)) return "官职";
      if (/(之战|之变|之祸|之乱|即位|被杀|战争|盟|会|伐|败|流亡|囚|死亡|结束|开始|失败)$/.test(n)) return "事件";
      if (/(剑|车|弓|矢|衣|衾|玉|宝|器)$/.test(n)) return "物品";
      if (/(公|侯|王|君|子|卿|氏)$/.test(n) || n.includes("公子")) return "人物";
      return "未分类";
    }

    function normalizeType(entityType, name) {
      const t = String(entityType || "").trim();
      if (!t || t === "Unknown" || t.toLowerCase() === "unknown") return inferTypeByName(name);
      if (t === "event") return "事件";
      if (t.toLowerCase() === "organization") return "组织";
      for (const c of ["人物", "国家", "地点", "官职", "事件", "物品", "组织"]) {
        if (t.includes(c)) return c;
      }
      const guessed = inferTypeByName(name);
      return guessed === "未分类" ? t : guessed;
    }

    function baseType(entityType, name) {
      const t = normalizeType(entityType, name);
      for (const b of BASE_TYPES) {
        if (String(t).includes(b)) return b;
      }
      return "未分类";
    }

    function drawLegend() {
      const container = document.getElementById("legend");
      container.innerHTML = "";
      for (const t of BASE_TYPES) {
        const item = document.createElement("div");
        item.className = "legend-item" + (activeTypes[t] ? "" : " off");
        item.onclick = () => toggleType(t);
        item.innerHTML = `<span class="legend-dot" style="background:${TYPE_COLORS[t]}"></span><span>${t}</span>`;
        container.appendChild(item);
      }
    }

    function toggleType(t) {
      activeTypes[t] = !activeTypes[t];
      drawLegend();
      applyFilters();
    }

    function renderGraph(nodes, edges) {
      const data = {
        nodes: new vis.DataSet(nodes),
        edges: new vis.DataSet(edges)
      };
      const options = {
        nodes: { shape: "dot", size: 18, font: { size: 13 }, borderWidth: 2 },
        edges: { arrows: "to", smooth: true, color: "#9aa0a6", font: { size: 10 } },
        physics: { barnesHut: { gravitationalConstant: -1400, springLength: 180 } },
        interaction: { hover: true }
      };
      if (network) network.destroy();
      network = new vis.Network(document.getElementById("graph"), data, options);
      network.on("click", function(params) {
        if (params.nodes && params.nodes.length > 0) {
          showEntityInfo(params.nodes[0]);
        }
      });
      document.getElementById("visibleCount").textContent = `${nodes.length} 节点 / ${edges.length} 边`;
    }

    function initGraphData(data) {
      const typeMap = data.entityTypes || {};
      allNodes = (data.nodes || []).map(n => {
        const rawType = typeMap[n.id] || n.type || "Unknown";
        const t = normalizeType(rawType, n.id);
        return {
          ...n,
          type: t,
          color: TYPE_COLORS[t] || TYPE_COLORS["未分类"],
          title: `${n.id} (${t})`
        };
      });
      allEdges = data.edges || [];
      entityTypes = {};
      for (const n of allNodes) entityTypes[n.id] = n.type;
      entityChapters = data.entityChapters || {};
      drawLegend();
      applyFilters();
    }

    function applyFilters() {
      const filteredNodes = allNodes.filter(n => {
        const t = entityTypes[n.id] || n.type || "未分类";
        return activeTypes[baseType(t, n.id)] !== false;
      });
      const nodeIds = new Set(filteredNodes.map(n => n.id));
      const filteredEdges = allEdges.filter(e => nodeIds.has(e.from) && nodeIds.has(e.to));
      renderGraph(filteredNodes, filteredEdges);
    }

    function renderAttrs(attrs) {
      const keyLabelMap = {
        alias: "别名",
        title: "头衔/官职",
        gender: "性别",
        family: "家族",
        faction: "派系",
        capital: "都城",
        ruler: "君主",
        location: "地点",
        significance: "意义",
        time: "时间",
        cause: "起因",
        result: "结果",
        participants: "参与者",
        rank: "等级",
        duties: "职责",
        owner: "所属",
        status: "状态",
        description: "简介",
        subtype: "子类型",
        chapter: "回目",
        first_chapter: "首次回目"
      };
      const entries = Object.entries(attrs || {}).filter(([k, v]) => v !== null && v !== undefined && v !== "");
      if (!entries.length) return "<div class='muted'>暂无属性</div>";
      return entries.map(([k, v]) => {
        const val = Array.isArray(v) ? v.join(", ") : String(v);
        const label = keyLabelMap[k] || k;
        return `<div class="kv"><b>${label}</b>: ${val}</div>`;
      }).join("");
    }

    function renderRelations(rels) {
      if (!rels || !rels.length) return "<div class='muted'>暂无关系</div>";
      return rels.slice(0, 50).map(r => {
        const target = r.direction === "out" ? r.tail : r.head;
        const arrow = r.direction === "out" ? "→" : "←";
        const chapter = r.chapter ? ` [第${r.chapter}回]` : "";
        return `<div class="rel-item">${arrow} <b>${r.relation}</b> ${target}${chapter}</div>`;
      }).join("");
    }

    function showEntityInfo(name) {
      fetch(`/api/entity/${encodeURIComponent(name)}`)
        .then(r => r.json())
        .then(data => {
          const t = normalizeType(data.type || "Unknown", data.name || name);
          const chapter = data.chapter || entityChapters[name] || "-";
          document.getElementById("entityName").textContent = data.name || name;
          document.getElementById("entityMeta").innerHTML =
            `<span class="badge" style="background:${TYPE_COLORS[baseType(t, name)] || TYPE_COLORS["未分类"]}">${t}</span>` +
            `<span class="muted">首次出现: 第${chapter}回</span>`;
          document.getElementById("entityAttrs").innerHTML = `<div class="sub-title">属性</div>${renderAttrs(data.attributes || {})}`;
          document.getElementById("entityRels").innerHTML = `<div class="sub-title">关系</div>${renderRelations(data.relations || [])}`;
          document.getElementById("infoPanel").classList.add("show");
        });
    }

    function closeInfoPanel() {
      document.getElementById("infoPanel").classList.remove("show");
    }

    function search() {
      const keyword = document.getElementById("searchInput").value.trim();
      const start = document.getElementById("chapterStart").value;
      const end = document.getElementById("chapterEnd").value;
      const endpoint = keyword
        ? `/api/search?q=${encodeURIComponent(keyword)}&start=${start}&end=${end}`
        : `/api/chapters?start=${start}&end=${end}`;
      fetch(endpoint).then(r => r.json()).then(data => {
        if (!data.nodes || data.nodes.length === 0) {
          alert("未找到结果");
          return;
        }
        initGraphData(data);
      });
    }

    function loadAll() {
      fetch("/api/all").then(r => r.json()).then(initGraphData);
    }

    function loadDefaultChapter() {
      document.getElementById("searchInput").value = "";
      document.getElementById("chapterStart").value = "1";
      document.getElementById("chapterEnd").value = "1";
      fetch("/api/chapters?start=1&end=1").then(r => r.json()).then(data => {
        if (!data.nodes || data.nodes.length === 0) return;
        initGraphData(data);
      });
    }

    function selectSingleChapter() {
      const val = document.getElementById("chapterSelect").value;
      if (!val) {
        loadDefaultChapter();
        return;
      }
      document.getElementById("chapterStart").value = val;
      document.getElementById("chapterEnd").value = val;
      search();
    }

    function loadStats() {
      fetch("/api/stats").then(r => r.json()).then(data => {
        const sourceLabel = data.source === "Neo4j" ? "Neo4j数据库" : (data.source === "JSON" ? "JSON文件" : (data.source || "-"));
        document.getElementById("dataSource").textContent = sourceLabel;
        document.getElementById("entityCount").textContent = data.entities || 0;
        document.getElementById("relationCount").textContent = data.relations || 0;
        const select = document.getElementById("chapterSelect");
        select.innerHTML = '<option value="">全部回目</option>';
        (data.chapters || []).forEach(c => {
          select.innerHTML += `<option value="${c}">第${c}回</option>`;
        });
      });
    }

    window.onload = function() {
      loadStats();
      setTimeout(loadDefaultChapter, 200);
    };
  </script>
</body>
</html>
"""


def get_db() -> Neo4jClient:
    if not db.driver:
        db.connect()
    return db


def is_neo4j_available() -> bool:
    return get_db().driver is not None


def _to_edge(rel: dict[str, Any]) -> dict[str, Any]:
    chapter = rel.get("chapter")
    label = rel.get("relation", "")
    if chapter is not None:
        label = f"{label} (第{chapter}回)"
    return {
        "from": rel.get("head", ""),
        "to": rel.get("tail", ""),
        "label": label,
        "arrows": "to",
    }


def _build_nodes(
    names: set[str],
    entity_types: dict[str, str],
    entity_chapters: dict[str, Any],
) -> list[dict[str, Any]]:
    nodes = []
    for name in sorted(names):
        etype = normalize_entity_type(entity_types.get(name, "Unknown"), name)
        nodes.append(
            {
                "id": name,
                "label": name,
                "color": get_entity_color(etype),
                "title": f"{name} ({etype})",
                "type": etype,
                "chapter": entity_chapters.get(name),
            }
        )
    return nodes


def _fetch_graph_from_neo4j(
    start: int | None = None,
    end: int | None = None,
    limit: int = 5000,
) -> dict[str, Any]:
    database = get_db()
    all_entities = database.get_all_entities(limit=limit)
    all_relations = database.get_all_relations(limit=limit, chapter_start=start, chapter_end=end)

    entity_types = {
        e.get("name"): normalize_entity_type(e.get("type", "Unknown"), e.get("name"))
        for e in all_entities
        if e.get("name")
    }
    entity_chapters = {e.get("name"): e.get("first_chapter") for e in all_entities if e.get("name")}

    node_names: set[str] = set()
    for r in all_relations:
        if r.get("head"):
            node_names.add(r["head"])
        if r.get("tail"):
            node_names.add(r["tail"])

    # Add entities first introduced in the range (may include isolated nodes)
    if start is not None and end is not None:
        intro_entities = database.get_all_entities(limit=limit, chapter_start=start, chapter_end=end)
        for e in intro_entities:
            n = e.get("name")
            if n:
                node_names.add(n)
                entity_types[n] = normalize_entity_type(
                    e.get("type", entity_types.get(n, "Unknown")),
                    n,
                )
                entity_chapters[n] = e.get("first_chapter")
    else:
        for e in all_entities:
            n = e.get("name")
            if n:
                node_names.add(n)

    nodes = _build_nodes(node_names, entity_types, entity_chapters)
    edges = [_to_edge(r) for r in all_relations]
    return {
        "nodes": nodes,
        "edges": edges,
        "entityTypes": entity_types,
        "entityChapters": entity_chapters,
    }


def _fetch_graph_from_json(
    start: int | None = None,
    end: int | None = None,
) -> dict[str, Any]:
    data = load_from_json()
    entities = data["entities"]
    relations = data["relations"]

    if start is not None and end is not None:
        entities = [e for e in entities if start <= (e.get("chapter") or 0) <= end]
        relations = [r for r in relations if start <= (r.get("chapter") or 0) <= end]

    entity_types = {
        e["name"]: normalize_entity_type(e.get("type", "Unknown"), e.get("name"))
        for e in entities
        if e.get("name")
    }
    entity_chapters = {e["name"]: e.get("chapter") for e in entities if e.get("name")}

    node_names = set(entity_types.keys())
    for r in relations:
        if r.get("head"):
            node_names.add(r["head"])
        if r.get("tail"):
            node_names.add(r["tail"])

    nodes = _build_nodes(node_names, entity_types, entity_chapters)
    edges = [_to_edge(r) for r in relations]
    return {
        "nodes": nodes,
        "edges": edges,
        "entityTypes": entity_types,
        "entityChapters": entity_chapters,
    }


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/stats")
def api_stats():
    if is_neo4j_available():
        database = get_db()
        return jsonify(
            {
                "connected": True,
                "source": "Neo4j",
                "entities": database.get_entity_count(),
                "relations": database.get_relation_count(),
                "chapters": database.get_chapters_in_db(),
            }
        )

    data = load_from_json()
    chapters = sorted({e.get("chapter") for e in data["entities"] if e.get("chapter") is not None})
    return jsonify(
        {
            "connected": True,
            "source": "JSON",
            "entities": len(data["entities"]),
            "relations": len(data["relations"]),
            "chapters": chapters,
        }
    )


@app.route("/api/chapters")
def api_chapters():
    start = request.args.get("start", type=int)
    end = request.args.get("end", type=int)
    if start is None or end is None:
        return jsonify({"nodes": [], "edges": [], "entityTypes": {}, "entityChapters": {}})
    if is_neo4j_available():
        return jsonify(_fetch_graph_from_neo4j(start=start, end=end))
    return jsonify(_fetch_graph_from_json(start=start, end=end))


@app.route("/api/all")
def api_all():
    if is_neo4j_available():
        return jsonify(_fetch_graph_from_neo4j())
    return jsonify(_fetch_graph_from_json())


@app.route("/api/search")
def api_search():
    keyword = (request.args.get("q", "") or "").strip().lower()
    start = request.args.get("start", type=int)
    end = request.args.get("end", type=int)

    # Empty keyword should behave as chapter filter, not neighbor-search mode.
    if not keyword:
        return api_chapters()

    if is_neo4j_available():
        base = _fetch_graph_from_neo4j(start=start, end=end)
    else:
        base = _fetch_graph_from_json(start=start, end=end)

    nodes = base["nodes"]
    edges = base["edges"]

    matched = {n["id"] for n in nodes if keyword in n["id"].lower()}
    if not matched:
        return jsonify({"nodes": [], "edges": [], "entityTypes": {}, "entityChapters": {}})

    neighbor = set(matched)
    filtered_edges = []
    for e in edges:
        h = e.get("from")
        t = e.get("to")
        if h in matched or t in matched:
            filtered_edges.append(e)
            if h:
                neighbor.add(h)
            if t:
                neighbor.add(t)

    filtered_nodes = [n for n in nodes if n["id"] in neighbor]
    return jsonify(
        {
            "nodes": filtered_nodes,
            "edges": filtered_edges,
            "entityTypes": {k: v for k, v in base["entityTypes"].items() if k in neighbor},
            "entityChapters": {k: v for k, v in base["entityChapters"].items() if k in neighbor},
        }
    )


@app.route("/api/entity/<name>")
def api_entity(name: str):
    if is_neo4j_available():
        detail = get_db().get_entity_detail(name)
        if not detail:
            return jsonify({"name": name, "type": "Unknown", "attributes": {}, "relations": []})

        attrs = {k: v for k, v in detail.items() if k not in ("name", "type", "out_relations", "in_relations")}
        relations = []
        for r in detail.get("out_relations", []):
            relations.append(
                {
                    "head": name,
                    "relation": r.get("relation", ""),
                    "tail": r.get("target", ""),
                    "direction": "out",
                    "chapter": r.get("chapter"),
                }
            )
        for r in detail.get("in_relations", []):
            relations.append(
                {
                    "head": r.get("source", ""),
                    "relation": r.get("relation", ""),
                    "tail": name,
                    "direction": "in",
                    "chapter": r.get("chapter"),
                }
            )
        return jsonify(
            {
                "name": name,
                "type": normalize_entity_type(detail.get("type", "Unknown"), name),
                "attributes": attrs,
                "relations": relations,
                "chapter": detail.get("first_chapter"),
            }
        )

    data = load_from_json()
    attrs = data["entity_attrs"].get(name, {})
    etype = normalize_entity_type(data["entity_types"].get(name, "Unknown"), name)
    chapter = data["entity_chapters"].get(name)
    relations = []
    for r in data["relations"]:
        if r.get("head") == name:
            relations.append({"head": r["head"], "relation": r["relation"], "tail": r["tail"], "direction": "out", "chapter": r.get("chapter")})
        elif r.get("tail") == name:
            relations.append({"head": r["head"], "relation": r["relation"], "tail": r["tail"], "direction": "in", "chapter": r.get("chapter")})

    return jsonify({"name": name, "type": etype, "attributes": attrs, "relations": relations, "chapter": chapter})


def cleanup():
    if db.driver:
        db.close()
        print("[App] Neo4j connection closed")


atexit.register(cleanup)


if __name__ == "__main__":
    print("=" * 50)
    print("东周列国志知识图谱可视化系统")
    print("=" * 50)
    if ensure_neo4j_running():
        print("[App] Neo4j ready")
    else:
        print("[App] Neo4j unavailable, fallback to JSON")
    print("[App] Start: http://localhost:5000")
    print("=" * 50)
    app.run(debug=False, host="0.0.0.0", port=5000)
